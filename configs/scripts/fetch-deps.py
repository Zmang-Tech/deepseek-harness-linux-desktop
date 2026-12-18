#!/usr/bin/env python3
"""Populate deps/ with the Ubuntu runtime dependency closure of both packages.

The package list in configs/deps/packages.txt is the complete transitive
closure of the Desktop package's shared-library dependencies plus the runtime
dependencies of the Node.js .deb.  Packages are downloaded with the exact
version currently offered by the configured Ubuntu apt sources, keeping the
offline bundle self-consistent for the Ubuntu 24.04 family.  Existing files are
kept so a pre-populated deps/ directory works without network access.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NODEJS_DEB_NAME = "nodejs_24.24.0-1nodesource1_amd64.deb"
NODEJS_DEB_URL = "https://deb.nodesource.com/node_24.x/pool/main/n/nodejs/" + NODEJS_DEB_NAME
NODEJS_DEB_SHA256 = "28d07d81200ecd8f237c8e9e5aa118906a05ae58f3f1d6a93224069a62944918"


def curl(url: str, destination: Path, expected_size: int | None = None, expected_sha256: str | None = None) -> bool:
    for attempt in range(1, 4):
        fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", dir=destination.parent)
        os.close(fd)
        try:
            result = subprocess.run([
                "curl", "-fsSL", "--connect-timeout", "20", "--max-time", "180",
                "--retry", "2", "--retry-delay", "2", "-o", temporary, url,
            ])
            if result.returncode != 0:
                raise RuntimeError(f"curl exited {result.returncode}")
            path = Path(temporary)
            if expected_size is not None and path.stat().st_size != expected_size:
                raise RuntimeError(f"size mismatch: {path.stat().st_size} != {expected_size}")
            if expected_sha256 is not None:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest != expected_sha256:
                    raise RuntimeError(f"sha256 mismatch: {digest} != {expected_sha256}")
            path.replace(destination)
            return True
        except Exception as error:  # noqa: BLE001 - retry with next attempt
            print(f"  {error}", flush=True)
        finally:
            Path(temporary).unlink(missing_ok=True)
        time.sleep(1)
    return False


def ensure_nodejs_deb(deps: Path) -> bool:
    destination = deps / NODEJS_DEB_NAME
    if destination.exists() and destination.stat().st_size > 0:
        return True
    print(f"fetching {NODEJS_DEB_NAME}", flush=True)
    return curl(NODEJS_DEB_URL, destination, expected_sha256=NODEJS_DEB_SHA256)


def ensure_package(deps: Path, name: str) -> bool:
    if any(deps.glob(f"{name}_*.deb")):
        return True
    probe = subprocess.run(["apt-get", "download", "--print-uris", name], capture_output=True, text=True)
    if probe.returncode != 0 or not probe.stdout.strip():
        print(f"no apt candidate for {name}: {probe.stderr.strip()[:200]}", flush=True)
        return False
    match = re.match(r"^'([^']+)' (\S+) (\d+) ", probe.stdout.strip())
    if match is None:
        print(f"unexpected apt output for {name}: {probe.stdout.strip()[:200]}", flush=True)
        return False
    url, filename, size = match.group(1), match.group(2), int(match.group(3))
    if not url.startswith(("http://", "https://")):
        # GitHub-hosted Ubuntu runners use an apt `mirror+file:` source, which
        # libcurl cannot fetch directly.  apt-get understands it, so let apt
        # download those packages itself.
        print(f"fetching {name} via apt-get download ({url.split(':', 1)[0]})", flush=True)
        for attempt in range(1, 4):
            try:
                result = subprocess.run(["apt-get", "download", name], cwd=str(deps), capture_output=True, text=True, timeout=240)
            except subprocess.TimeoutExpired:
                print("  apt-get download timed out", flush=True)
                continue
            if result.returncode == 0 and any(deps.glob(f"{name}_*.deb")):
                return True
            print(f"  apt-get download failed: {(result.stderr or result.stdout).strip()[:200]}", flush=True)
            time.sleep(1)
        return False
    print(f"fetching {name} -> {filename}", flush=True)
    return curl(url, deps / filename, expected_size=size)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--only-missing", action="store_true", help="accepted for compatibility; existing files are always kept")
    args = parser.parse_args()
    root = args.root.resolve()
    deps = root / "deps"
    deps.mkdir(parents=True, exist_ok=True)
    manifest = root / "configs/deps/packages.txt"
    packages = [line.strip() for line in manifest.read_text().splitlines() if line.strip() and not line.startswith("#")]
    print(f"dependency closure: {len(packages)} Ubuntu packages + Node.js .deb", flush=True)

    failures: list[str] = []
    if not ensure_nodejs_deb(deps):
        failures.append(NODEJS_DEB_NAME)
    for index, name in enumerate(packages, 1):
        if not ensure_package(deps, name):
            failures.append(name)
        elif index % 25 == 0:
            print(f"progress: {index}/{len(packages)}", flush=True)
    if failures:
        print(f"failed to fetch {len(failures)} package(s): {', '.join(failures)}", flush=True)
        return 1
    print(f"deps ready: {len(list(deps.glob('*.deb')))} .deb files in {deps}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
