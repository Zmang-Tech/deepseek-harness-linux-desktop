#!/usr/bin/env python3
"""Generate and publish the Linux desktop in-app update feed.

electron-updater on Linux reads `<channel>-linux.yml` from the generic feed
URL embedded in the desktop package resources/app-update.yml. This script
builds that YAML from the built desktop .deb (absolute GitHub Release asset
URL, base64 SHA-512 and size), then publishes it to the dedicated `update-feed`
release so installed desktop packages can update themselves.

The feed is monotonic: an older version never replaces a newer feed version.
All supported channels (stable, develop, nightly) receive the same feed content
because this repository publishes one desktop artifact stream. Same-version
refreshes re-upload every channel file so a partial upload is repaired.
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
import time
from datetime import datetime, timezone
from pathlib import Path

CHANNELS = ("stable", "develop", "nightly")
FEED_FILENAMES = tuple(f"{channel}-linux.yml" for channel in CHANNELS)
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
    print(f"[update-feed] {message}", file=sys.stderr, flush=True)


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


def validate_desktop_deb(deb: Path, version: str) -> None:
    expected = f"deepseek-harness-desktop_{version}_amd64.deb"
    if deb.name != expected:
        raise FeedError(f"expected desktop package filename {expected}, got {deb.name}")
    try:
        result = subprocess.run(["dpkg-deb", "-f", str(deb), "Package", "Version"], text=True, capture_output=True)
    except FileNotFoundError as error:
        raise FeedError("dpkg-deb is required to validate the desktop package") from error
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise FeedError(f"cannot read dpkg metadata from {deb}: {detail}")
    fields = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip()
    package = fields.get("Package")
    if package != "deepseek-harness-desktop":
        raise FeedError(f"expected package deepseek-harness-desktop, got {package!r}")
    package_version = fields.get("Version")
    if package_version != version:
        raise FeedError(f"package version {package_version!r} does not match --version {version!r}")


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


def run_gh(*args: str, check: bool = True, attempts: int = 1) -> subprocess.CompletedProcess[str]:
    last: subprocess.CompletedProcess[str] | None = None
    for attempt in range(1, attempts + 1):
        last = subprocess.run(["gh", *args], text=True, capture_output=True)
        if last.returncode == 0:
            return last
        if attempt < attempts:
            log(f"gh {' '.join(args[:2])} attempt {attempt} failed; retrying ...")
            time.sleep(attempt * 2)
    assert last is not None
    if check:
        detail = (last.stderr or last.stdout or "").strip()
        raise FeedError(f"gh {' '.join(args[:2])} failed: {detail}")
    return last


def is_not_found(result: subprocess.CompletedProcess[str]) -> bool:
    detail = f"{result.stderr} {result.stdout}"
    return re.search(r"release not found|HTTP 404|404 Not Found", detail, re.IGNORECASE) is not None


def get_feed_release(repo: str, feed_tag: str) -> list[str] | None:
    result: subprocess.CompletedProcess[str] | None = None
    for attempt in (1, 2, 3):
        result = run_gh("release", "view", feed_tag, "--repo", repo, "--json", "assets", check=False)
        if result.returncode == 0:
            break
        if is_not_found(result):
            return None
        if attempt < 3:
            log(f"gh release view attempt {attempt} failed; retrying ...")
            time.sleep(attempt * 2)
    assert result is not None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise FeedError(f"cannot inspect update feed release {feed_tag}: {detail}")
    try:
        assets = json.loads(result.stdout).get("assets", [])
    except json.JSONDecodeError as error:
        raise FeedError(f"could not parse assets of update feed release {feed_tag}: {error}") from error
    return [str(asset.get("name", "")) for asset in assets]


def extract_sha512(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("sha512:"):
            return stripped.split(":", 1)[1].strip().strip(chr(34)).strip(chr(39))
    return ""


def download_current_feed(repo: str, feed_tag: str, directory: Path) -> tuple[str, str]:
    result = run_gh("release", "download", feed_tag, "--repo", repo,
                    "--pattern", "stable-linux.yml", "--dir", str(directory), "--clobber",
                    attempts=3, check=False)
    current = directory / "stable-linux.yml"
    if result.returncode != 0 or not current.exists():
        detail = (result.stderr or result.stdout or "").strip()
        raise FeedError(f"cannot download stable-linux.yml from {feed_tag}: {detail}")
    content = current.read_text(encoding="utf-8")
    version_match = re.search(r"^version:\s*(\S+)", content, re.MULTILINE)
    if version_match is None:
        raise FeedError(f"existing feed {feed_tag} has no version field")
    return version_match.group(1).strip(), extract_sha512(content)


def upload_feed_files(feed_files: list[Path], repo: str, feed_tag: str) -> None:
    names = ", ".join(path.name for path in feed_files)
    log(f"uploading {names} to {feed_tag} release ...")
    run_gh("release", "upload", feed_tag, *[str(path) for path in feed_files],
           "--repo", repo, "--clobber", attempts=3)


def publish_feed(feed_files: list[Path], repo: str, feed_tag: str, version: str, sha512: str) -> None:
    assets = get_feed_release(repo, feed_tag)
    if assets is None:
        names = ", ".join(path.name for path in feed_files)
        log(f"creating {feed_tag} release with {names} ...")
        result = run_gh("release", "create", feed_tag, *[str(path) for path in feed_files],
                        "--repo", repo, "--prerelease", "--title", FEED_RELEASE_TITLE,
                        "--notes", FEED_RELEASE_NOTES, attempts=3, check=False)
        if result.returncode == 0:
            log(f"published {version} update feed to {feed_tag} release")
            return
        assets = get_feed_release(repo, feed_tag)
        if assets is None:
            detail = (result.stderr or result.stdout or "").strip()
            raise FeedError(f"gh release create {feed_tag} failed: {detail}")
        log("feed release appeared concurrently; checking monotonicity before uploading ...")

    if "stable-linux.yml" in assets:
        with tempfile.TemporaryDirectory(prefix="dsh-feed-current-") as tmp:
            current_version, current_sha512 = download_current_feed(repo, feed_tag, Path(tmp))
        current_key = semver_key(current_version)
        new_key = semver_key(version)
        if current_key is not None and new_key is not None and current_key > new_key:
            log(f"feed already points at newer version {current_version}; keeping it (not downgrading to {version})")
            return
        if current_key == new_key and current_sha512 == sha512:
            log(f"feed already points at {version} with the same checksum; refreshing channel aliases ...")

    upload_feed_files(feed_files, repo, feed_tag)
    log(f"published {version} update feed to {feed_tag} release")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--deb", required=True, type=Path, help="built desktop .deb package")
    parser.add_argument("--version", required=True, help="desktop package version (semver)")
    parser.add_argument("--release-tag", required=True, help="GitHub Release tag containing the desktop .deb asset")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "Zmang-Tech/deepseek-harness-linux-desktop"))
    parser.add_argument("--feed-tag", default=os.environ.get("DSH_LINUX_UPDATE_FEED_TAG", "update-feed"))
    parser.add_argument("--output", type=Path, default=Path("dist/stable-linux.yml"), help="primary generated channel feed file")
    parser.add_argument("--dry-run", action="store_true", help="validate and write feed files only; do not call GitHub")
    args = parser.parse_args()

    if semver_key(args.version) is None:
        raise FeedError(f"invalid semver version: {args.version!r}")
    if args.output.name not in FEED_FILENAMES:
        allowed_outputs = ", ".join(FEED_FILENAMES)
        raise FeedError(f"--output must be one of {allowed_outputs}, got {args.output.name}")
    deb = args.deb.resolve()
    if not deb.is_file():
        raise FeedError(f"missing desktop package: {deb}")
    validate_desktop_deb(deb, args.version)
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
