#!/usr/bin/env python3
"""Generate and publish the Linux desktop in-app update feed.

electron-updater on Linux reads `<channel>-linux.yml` from the generic feed
URL embedded in the desktop package resources/app-update.yml. This script
builds that YAML from the built desktop .deb (absolute GitHub Release asset
URL, base64 SHA-512 and size), then publishes it to the dedicated `update-feed`
release so installed desktop packages can update themselves.

The feed is monotonic: an older version never replaces a newer feed version.
All supported channels (stable, develop, nightly) receive the same feed content
because this repository publishes one desktop artifact stream.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

CHANNELS = ("stable", "develop", "nightly")
FEED_RELEASE_TITLE = "Linux desktop update feed"
FEED_RELEASE_NOTES = (
    "Machine-readable update feed for DeepSeek Harness desktop packages on Ubuntu. "
    "This release is maintained automatically by CI and is not an installer; "
    "download a DeepSeek Harness Linux release instead."
)
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?$")


class FeedError(RuntimeError):
    """A user-facing feed generation or publication failure."""


def log(message: str) -> None:
    print(f"[update-feed] {message}", flush=True)


def semver_key(version: str):
    match = SEMVER_RE.match(version)
    if match is None:
        return None
    core = tuple(int(part) for part in match.group(1, 2, 3))
    prerelease = match.group(4)
    if prerelease is None:
        return (core, 1, ())
    identifiers = []
    for part in prerelease.split("."):
        if part.isdigit():
            identifiers.append((0, int(part), ""))
        else:
            identifiers.append((1, 0, part))
    return (core, 0, tuple(identifiers))


def sha512_base64(path: Path) -> str:
    digest = hashlib.sha512()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return base64.b64encode(digest.digest()).decode("ascii")


def render_feed(version: str, deb: Path, release_tag: str, repo: str) -> str:
    asset_url = f"https://github.com/{repo}/releases/download/{release_tag}/{deb.name}"
    sha512 = sha512_base64(deb)
    release_date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return (
        f"version: {version}\n"
        "files:\n"
        f"  - url: {json.dumps(asset_url)}\n"
        f"    sha512: {json.dumps(sha512)}\n"
        f"    size: {deb.stat().st_size}\n"
        f"path: {json.dumps(deb.name)}\n"
        f"sha512: {json.dumps(sha512)}\n"
        f"releaseDate: {json.dumps(release_date)}\n"
    )


def run_gh(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["gh", *args], text=True, capture_output=True)
    if check and result.returncode != 0:
        raise FeedError(f"gh {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result


def feed_release_exists(repo: str, feed_tag: str) -> bool:
    result = run_gh("release", "view", feed_tag, "--repo", repo, "--json", "id", check=False)
    if result.returncode == 0:
        return True
    detail = f"{result.stderr} {result.stdout}"
    if re.search(r"release not found|HTTP 404|404 Not Found", detail, re.IGNORECASE):
        return False
    raise FeedError(f"cannot inspect update feed release {feed_tag}: {detail.strip()}")


def extract_sha512(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("sha512:"):
            return stripped.split(":", 1)[1].strip().strip(chr(34)).strip(chr(39))
    return ""


def download_current_feed(repo: str, feed_tag: str, directory: Path) -> tuple[str, str] | None:
    result = run_gh("release", "download", feed_tag, "--repo", repo,
                    "--pattern", "stable-linux.yml", "--dir", str(directory), "--clobber", check=False)
    current = directory / "stable-linux.yml"
    if result.returncode != 0 or not current.exists():
        return None
    content = current.read_text(encoding="utf-8")
    version_match = re.search(r"^version:\s*(\S+)", content, re.MULTILINE)
    if version_match is None:
        raise FeedError(f"existing feed {feed_tag} has no version field")
    return version_match.group(1).strip(), extract_sha512(content)


def release_asset_names(repo: str, feed_tag: str) -> list[str]:
    result = run_gh("release", "view", feed_tag, "--repo", repo, "--json", "assets")
    try:
        assets = json.loads(result.stdout).get("assets", [])
    except json.JSONDecodeError as error:
        raise FeedError(f"could not parse assets of update feed release {feed_tag}: {error}") from error
    return [str(asset.get("name", "")) for asset in assets]


def publish_feed(feed_files: list[Path], repo: str, feed_tag: str, version: str, sha512: str) -> None:
    exists = feed_release_exists(repo, feed_tag)
    if exists:
        assets = release_asset_names(repo, feed_tag)
        if "stable-linux.yml" in assets:
            current = None
            for attempt in (1, 2):
                with tempfile.TemporaryDirectory(prefix="dsh-feed-current-") as tmp:
                    current = download_current_feed(repo, feed_tag, Path(tmp))
                if current is not None:
                    break
                log(f"could not download current feed (attempt {attempt}); retrying ...")
            if current is None:
                raise FeedError("update feed release has stable-linux.yml but it could not be downloaded; refusing to risk a downgrade")
            current_version, current_sha512 = current
            current_key = semver_key(current_version)
            new_key = semver_key(version)
            if current_key is not None and new_key is not None and current_key > new_key:
                log(f"feed already points at newer version {current_version}; keeping it (not downgrading to {version})")
                return
            if current_key == new_key and current_sha512 == sha512:
                log(f"feed already points at {version} with the same checksum; nothing to upload")
                return
        names = ", ".join(path.name for path in feed_files)
        log(f"uploading {names} to existing {feed_tag} release ...")
        result = run_gh("release", "upload", feed_tag, *[str(path) for path in feed_files], "--repo", repo, "--clobber", check=False)
        if result.returncode != 0:
            log("feed upload failed; retrying once ...")
            run_gh("release", "upload", feed_tag, *[str(path) for path in feed_files], "--repo", repo, "--clobber")
    else:
        names = ", ".join(path.name for path in feed_files)
        log(f"creating {feed_tag} release with {names} ...")
        result = run_gh("release", "create", feed_tag, *[str(path) for path in feed_files],
                        "--repo", repo, "--prerelease", "--title", FEED_RELEASE_TITLE,
                        "--notes", FEED_RELEASE_NOTES, check=False)
        if result.returncode != 0:
            if feed_release_exists(repo, feed_tag):
                log("feed release appeared concurrently; uploading assets instead ...")
                run_gh("release", "upload", feed_tag, *[str(path) for path in feed_files], "--repo", repo, "--clobber")
            else:
                detail = result.stderr.strip() or result.stdout.strip()
                raise FeedError(f"gh release create {feed_tag} failed: {detail}")
    log(f"published {version} update feed to {feed_tag} release")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--deb", required=True, type=Path, help="built desktop .deb package")
    parser.add_argument("--version", required=True, help="desktop package version (semver)")
    parser.add_argument("--release-tag", required=True, help="GitHub Release tag containing the desktop .deb asset")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "Zmang-Tech/deepseek-harness-linux-desktop"))
    parser.add_argument("--feed-tag", default=os.environ.get("DSH_LINUX_UPDATE_FEED_TAG", "update-feed"))
    parser.add_argument("--output", type=Path, default=Path("dist/stable-linux.yml"), help="primary generated feed file")
    parser.add_argument("--dry-run", action="store_true", help="write feed files only; do not call GitHub")
    args = parser.parse_args()

    if semver_key(args.version) is None:
        raise FeedError(f"invalid semver version: {args.version!r}")
    deb = args.deb.resolve()
    if not deb.is_file():
        raise FeedError(f"missing desktop package: {deb}")
    release_tag = args.release_tag
    if release_tag != f"deepseek-harness-linux-{args.version}":
        raise FeedError(f"release tag {release_tag!r} does not match version {args.version!r}")

    content = render_feed(args.version, deb, release_tag, args.repo)
    output_dir = args.output.resolve().parent
    output_dir.mkdir(parents=True, exist_ok=True)
    feed_files = []
    for channel in CHANNELS:
        path = output_dir / f"{channel}-linux.yml"
        path.write_text(content, encoding="utf-8")
        feed_files.append(path)
    primary = output_dir / "stable-linux.yml"
    log(f"generated {primary} for {args.version} ({deb.name})")
    if args.dry_run:
        print(content, end="")
        return 0

    publish_feed(feed_files, args.repo, args.feed_tag, args.version, extract_sha512(content))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FeedError as error:
        print(f"[update-feed] error: {error}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()
        cmd = " ".join(error.cmd)
        print(f"[update-feed] error: {cmd} failed: {detail}", file=sys.stderr)
        sys.exit(1)
