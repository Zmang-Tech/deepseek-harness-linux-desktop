#!/usr/bin/env python3
"""Prefetch and verify Desktop primary-runtime archives into the upstream cache.

Upstream's `prepare:runtime` fetches Node.js from nodejs.org, the Python
build-standalone archive from github.com and locked wheels from
files.pythonhosted.org.  This helper only fills the same SHA-256-addressed cache
that upstream later reuses, with retries and a github proxy fallback so a
flaky GitHub network does not abort the Desktop build.  Files are verified
before they are moved into place; any upstream download function will verify
them again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

GITHUB_PROXY = "https://gh-proxy.com/"


def fetch(url: str, expected_sha256: str, destination: Path) -> None:
    if destination.exists() and destination.stat().st_size > 0:
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        if digest == expected_sha256:
            print(f"cached {destination.name}", flush=True)
            return
        destination.unlink()
    candidates = [url]
    if "github.com/" in url:
        candidates.append(GITHUB_PROXY + url)
    for candidate in candidates:
        for attempt in range(1, 4):
            fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", dir=destination.parent)
            Path(temporary).unlink(missing_ok=True)
            try:
                print(f"download {candidate} (attempt {attempt})", flush=True)
                result = subprocess.run([
                    "curl", "-fsSL", "--connect-timeout", "20", "--max-time", "300",
                    "--retry", "2", "--retry-delay", "2", "-o", temporary, candidate,
                ])
                if result.returncode != 0:
                    raise RuntimeError(f"curl exited {result.returncode}")
                digest = hashlib.sha256(Path(temporary).read_bytes()).hexdigest()
                if digest != expected_sha256:
                    raise RuntimeError(f"sha256 mismatch: {digest} != {expected_sha256}")
                destination.parent.mkdir(parents=True, exist_ok=True)
                Path(temporary).replace(destination)
                print(f"ok {destination.name} ({destination.stat().st_size} bytes)", flush=True)
                return
            except Exception as error:  # noqa: BLE001 - try next mirror / attempt
                print(f"  {error}", flush=True)
            finally:
                Path(temporary).unlink(missing_ok=True)
            time.sleep(2)
    raise SystemExit(f"failed to fetch {url}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", default="origin/deepseek-harness", type=Path)
    args = parser.parse_args()
    upstream = args.upstream.resolve()
    lock = json.loads((upstream / "scripts/primary-runtime/lock.json").read_text())
    target = lock["targets"]["linux-x64"]
    cache = upstream / "apps/desktop/.desktop-build/downloads"
    cache.mkdir(parents=True, exist_ok=True)

    node_name = f"node-v{lock['nodeVersion']}-{target['nodeArchive']}"
    node_url = f"https://nodejs.org/dist/v{lock['nodeVersion']}/{node_name}"
    assets = [(node_url, target["nodeSha256"])]

    python_name = (
        f"cpython-{lock['pythonVersion']}+{lock['pythonRelease']}-"
        f"{target['pythonTarget']}-install_only_stripped.tar.gz"
    )
    python_url = (
        f"https://github.com/astral-sh/python-build-standalone/releases/download/"
        f"{lock['pythonRelease']}/{urllib.parse.quote(python_name, safe='')}"
    )
    assets.append((python_url, target["pythonSha256"]))
    for wheel in [*target["wheels"], *lock["wheels"]]:
        assets.append((wheel["url"], wheel["sha256"]))

    for url, sha in assets:
        fetch(url, sha, cache / sha)
    print(f"primary runtime assets ready in {cache}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
