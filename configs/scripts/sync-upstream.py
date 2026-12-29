#!/usr/bin/env python3
"""Sync origin/deepseek-harness to the latest upstream source or a chosen ref.

Used by the CI workflow before building. By default (`--ref latest`) it follows
the upstream default branch (`master`, as configured by `.gitmodules`), checks
out its latest commit in the submodule, and reports the version and release tag
derived from the submodule's package.json. `--ref latest-tag` selects the
newest upstream `dsh-v*` tag by semantic version instead (pre-releases such as
`-rc.N` are included), and any tag, branch or commit can be passed explicitly.

When run on main with `--advance-main --commit-main`, it first fast-forwards
the packaging checkout to origin/main, then commits and pushes the updated
submodule pointer so the repository records the upstream commit that was built.
The push uses the workflow's `GITHUB_TOKEN`, which does not trigger another
workflow run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SUBMODULE = "origin/deepseek-harness"
UPSTREAM_TAG_PREFIX = "dsh-v"
LINUX_TAG_PREFIX = "deepseek-harness-linux-"
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?$")
EXPLICIT_REF_RE = re.compile(r"^[A-Za-z0-9._/@-]+$")
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
BOT_ENV = {
    "GIT_AUTHOR_NAME": BOT_NAME,
    "GIT_AUTHOR_EMAIL": BOT_EMAIL,
    "GIT_COMMITTER_NAME": BOT_NAME,
    "GIT_COMMITTER_EMAIL": BOT_EMAIL,
}


class SyncError(RuntimeError):
    """A recoverable sync failure with a user-facing message."""


def log(message: str) -> None:
    print(f"[sync-upstream] {message}", flush=True)


def git(path: Path, *args: str, check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged_env = {**os.environ, **env} if env is not None else None
    return subprocess.run(["git", "-C", str(path), *args], text=True, capture_output=True, check=check, env=merged_env)


def git_out(path: Path, *args: str) -> str:
    return git(path, *args).stdout.strip()


def semver_key(version: str):
    """Return a sortable semantic-version key, or None for non-semver versions."""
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


def upstream_tags(repo: Path) -> list[tuple[object, str, str]]:
    names = [line.strip() for line in git_out(repo, "tag", "-l", f"{UPSTREAM_TAG_PREFIX}*").splitlines() if line.strip()]
    tags = []
    for tag in names:
        version = tag[len(UPSTREAM_TAG_PREFIX):]
        key = semver_key(version)
        if key is not None:
            tags.append((key, tag, version))
    return tags


def fetch_upstream(repo: Path, fetch: bool) -> None:
    if not fetch:
        return
    log("fetching upstream branches and tags ...")
    result = git(repo, "fetch", "--tags", "--force", "origin", check=False)
    if result.returncode != 0:
        raise SyncError(f"git fetch upstream failed: {result.stderr.strip() or result.stdout.strip()}")


def ensure_commit(repo: Path, sha: str) -> None:
    if git(repo, "cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode == 0:
        return
    if git_out(repo, "rev-parse", "--is-shallow-repository") == "true":
        log("upstream submodule is shallow; fetching full history for the selected commit ...")
        git(repo, "fetch", "--unshallow", "--tags", "--force", "origin", check=False)
    if git(repo, "cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode != 0:
        raise SyncError(f"upstream commit {sha} is not available after fetching; check the ref and network access")


def resolve_tag_commit(repo: Path, tag: str) -> str:
    result = git(repo, "rev-list", "-n", "1", f"refs/tags/{tag}", check=False)
    if result.returncode != 0 or not result.stdout.strip():
        raise SyncError(f"upstream tag {tag} cannot be resolved")
    sha = result.stdout.strip()
    ensure_commit(repo, sha)
    return sha


def validate_explicit_ref(ref: str) -> None:
    if (
        not EXPLICIT_REF_RE.match(ref)
        or ref.startswith(("-", "/"))
        or ref.endswith(("/", ".lock"))
        or ".." in ref
        or "@{" in ref
    ):
        raise SyncError(f"invalid upstream ref {ref!r}; pass a tag, branch, or commit")


def resolve_explicit_ref(repo: Path, ref: str) -> tuple[str, str | None, str]:
    """Resolve an explicit tag/branch/commit; return (sha, tag_if_any, mode)."""
    validate_explicit_ref(ref)
    tag_candidate = ref[len("refs/tags/"):] if ref.startswith("refs/tags/") else ref
    # Prefer upstream tags, then upstream-tracking branches, so a stale local
    # branch such as `master` never shadows `origin/master`.
    for candidate in (f"refs/tags/{tag_candidate}", f"refs/remotes/origin/{ref}", ref, f"refs/tags/{ref}"):
        result = git(repo, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}", check=False)
        if result.returncode == 0 and result.stdout.strip():
            sha = result.stdout.strip()
            ensure_commit(repo, sha)
            tag = None
            if tag_candidate.startswith(UPSTREAM_TAG_PREFIX) and git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{tag_candidate}^{{commit}}", check=False).returncode == 0:
                tag = tag_candidate
            return sha, tag, "tag" if tag else "ref"
    log(f"fetching upstream ref {ref} ...")
    result = git(repo, "fetch", "origin", ref, check=False)
    if result.returncode != 0:
        raise SyncError(f"cannot resolve upstream ref {ref!r}: {result.stderr.strip() or result.stdout.strip()}")
    sha = git_out(repo, "rev-parse", "--verify", "FETCH_HEAD^0")
    ensure_commit(repo, sha)
    tag = tag_candidate if tag_candidate.startswith(UPSTREAM_TAG_PREFIX) else None
    return sha, tag, "tag" if tag else "ref"


def upstream_default_branch(root: Path, repo: Path) -> str:
    """Name the upstream default branch from origin/HEAD or .gitmodules."""
    symbolic = git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
    if symbolic.returncode == 0 and symbolic.stdout.strip():
        name = symbolic.stdout.strip()
        return name.split("/", 1)[1] if name.startswith("origin/") else name
    configured = git(root, "config", "-f", ".gitmodules", "--get", f"submodule.{SUBMODULE}.branch", check=False)
    if configured.returncode == 0 and configured.stdout.strip():
        return configured.stdout.strip()
    return "master"


def resolve_latest_branch(root: Path, repo: Path) -> tuple[str, str]:
    branch = upstream_default_branch(root, repo)
    for candidate in (f"refs/remotes/origin/{branch}", branch):
        result = git(repo, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}", check=False)
        if result.returncode == 0 and result.stdout.strip():
            sha = result.stdout.strip()
            ensure_commit(repo, sha)
            return sha, branch
    log(f"fetching upstream branch {branch} ...")
    result = git(repo, "fetch", "origin", branch, check=False)
    if result.returncode != 0:
        raise SyncError(f"cannot resolve upstream default branch {branch!r}: {result.stderr.strip() or result.stdout.strip()}")
    sha = git_out(repo, "rev-parse", "--verify", "FETCH_HEAD^0")
    ensure_commit(repo, sha)
    return sha, branch


def fetch_main(root: Path) -> None:
    result = git(root, "fetch", "origin", "main", check=False)
    if result.returncode != 0:
        raise SyncError(f"git fetch origin main failed: {result.stderr.strip() or result.stdout.strip()}")


def advance_main(root: Path) -> None:
    log("fast-forwarding packaging checkout to origin/main ...")
    fetch_main(root)
    git(root, "reset", "--hard", "origin/main")
    result = git(root, "submodule", "update", "--init", "--recursive", "--checkout", check=False)
    if result.returncode != 0:
        raise SyncError(f"git submodule update failed: {result.stderr.strip() or result.stdout.strip()}")


def guard_forward_update(root: Path, repo: Path, relative_submodule: str, new_sha: str, new_version: str) -> None:
    """Reject silent downgrades or non-fast-forward rewrites of the pinned source."""
    pinned_result = git(root, "rev-parse", "--verify", f"HEAD:{relative_submodule}", check=False)
    if pinned_result.returncode != 0 or not pinned_result.stdout.strip():
        return
    pinned = pinned_result.stdout.strip()
    if pinned == new_sha:
        return
    old_manifest = git(repo, "show", f"{pinned}:package.json", check=False)
    if old_manifest.returncode != 0:
        raise SyncError(
            f"cannot verify the currently pinned origin/deepseek-harness commit {pinned[:12]}; "
            "fetching it before updating (refusing to overwrite an unknown pin)"
        )
    try:
        old_version = str(json.loads(old_manifest.stdout)["version"])
    except (KeyError, json.JSONDecodeError) as error:
        raise SyncError(f"cannot read package.json version at pinned commit {pinned[:12]}: {error}") from error
    new_key = semver_key(new_version)
    old_key = semver_key(old_version)
    if new_key is not None and old_key is not None:
        if new_key < old_key:
            raise SyncError(
                f"refusing to move origin/deepseek-harness backwards: pinned {old_version} ({pinned[:12]}) "
                f"-> {new_version} ({new_sha[:12]}); use an explicit upstream_ref to re-pin intentionally"
            )
        if new_key > old_key:
            return
        if git(repo, "merge-base", "--is-ancestor", pinned, new_sha, check=False).returncode != 0:
            raise SyncError(
                f"refusing to replace origin/deepseek-harness at version {new_version}: new commit {new_sha[:12]} "
                f"is not a descendant of pinned commit {pinned[:12]}"
            )
        return
    # Non-semver versions cannot be compared; require a fast-forward history.
    if git(repo, "merge-base", "--is-ancestor", pinned, new_sha, check=False).returncode != 0:
        raise SyncError(
            f"refusing to replace origin/deepseek-harness: new commit {new_sha[:12]} "
            f"is not a descendant of pinned commit {pinned[:12]}"
        )


def commit_sync(
    root: Path,
    relative_submodule: str,
    sha: str,
    version: str,
    upstream_tag: str,
    push: bool,
    enforce_forward: bool,
) -> bool:
    """Commit the submodule pointer bump (if any) and push it to main.

    Returns True when a commit was created or pushed, False when origin/main
    already pinned the synced upstream commit.
    """
    message = f"chore: sync upstream to {upstream_tag or version} ({sha[:12]})"
    repo = root / relative_submodule
    for attempt in range(1, 4):
        git(root, "add", "--", relative_submodule)
        if git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
            log("submodule already pins the synced upstream commit; nothing to commit")
            return False
        if enforce_forward:
            guard_forward_update(root, repo, relative_submodule, sha, version)
        git(root, "commit", "-m", message, env=BOT_ENV)
        if not push:
            log(f"created local sync commit {git_out(root, 'rev-parse', '--short', 'HEAD')} (--no-push)")
            return True
        result = git(root, "push", "origin", "HEAD:main", check=False)
        if result.returncode == 0:
            log(f"pushed sync commit {git_out(root, 'rev-parse', '--short', 'HEAD')} to main")
            return True
        log(f"push attempt {attempt} failed: {result.stderr.strip() or result.stdout.strip()}")
        if attempt == 3:
            break
        time.sleep(attempt * 5)
        fetch_main(root)
        git(root, "reset", "--hard", "origin/main")
        update = git(root, "submodule", "update", "--init", "--recursive", "--checkout", check=False)
        if update.returncode != 0:
            raise SyncError(f"git submodule update failed while retrying push: {update.stderr.strip() or update.stdout.strip()}")
        git(repo, "checkout", "--detach", sha)
    raise SyncError("failed to push the upstream sync commit to main after 3 attempts")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path("."), help="packaging repository checkout")
    parser.add_argument("--ref", default="latest", help="latest (default branch), latest-tag, pinned, or an upstream tag/branch/commit")
    parser.add_argument("--no-fetch", dest="fetch", action="store_false", help="use already fetched upstream tags")
    parser.add_argument("--advance-main", action="store_true", help="fast-forward the packaging checkout to origin/main first")
    parser.add_argument("--commit-main", action="store_true", help="commit/push the submodule pointer bump to main")
    parser.add_argument("--no-push", action="store_true", help="with --commit-main, create the commit locally only")
    parser.add_argument("--github-output", type=Path, help="append key=value outputs for GitHub Actions")
    args = parser.parse_args()

    root = args.root.resolve()
    submodule = root / SUBMODULE
    if not submodule.exists() or git(submodule, "rev-parse", "--git-dir", check=False).returncode != 0:
        raise SyncError(f"upstream submodule {SUBMODULE} is missing; run git submodule update --init --recursive")
    if args.commit_main and args.ref not in ("", "latest", "latest-tag"):
        raise SyncError("--commit-main only supports --ref latest or latest-tag")
    if args.commit_main:
        args.advance_main = True
    if args.advance_main and args.ref not in ("", "latest", "latest-tag"):
        raise SyncError("--advance-main only supports --ref latest or latest-tag")

    if args.advance_main:
        advance_main(root)

    ref = args.ref.strip()
    if ref not in ("", "latest", "latest-tag", "pinned"):
        # Validate before fetching so option-like or malformed dispatch inputs fail fast.
        validate_explicit_ref(ref)
    if ref == "pinned":
        try:
            fetch_upstream(submodule, args.fetch)
        except SyncError as error:
            log(f"warning: {error}; continuing with the existing upstream tags")
    else:
        fetch_upstream(submodule, args.fetch)
    previous_commit = git_out(submodule, "rev-parse", "HEAD")
    if ref in ("", "latest"):
        sha, branch = resolve_latest_branch(root, submodule)
        selected_tag = None
        mode = "latest"
    elif ref == "latest-tag":
        tags = upstream_tags(submodule)
        if not tags:
            raise SyncError("no upstream dsh-v* tags found; fetch tags or pass an explicit --ref")
        _, selected_tag, _ = max(tags, key=lambda item: item[0])
        sha = resolve_tag_commit(submodule, selected_tag)
        mode = "latest-tag"
    elif ref == "pinned":
        sha = previous_commit
        selected_tag = None
        mode = "pinned"
    else:
        sha, selected_tag, mode = resolve_explicit_ref(submodule, ref)

    if sha != previous_commit:
        result = git(submodule, "checkout", "--detach", sha, check=False)
        if result.returncode != 0:
            raise SyncError(f"cannot check out upstream commit {sha}: {result.stderr.strip() or result.stdout.strip()}")
    else:
        log(f"submodule already at {sha[:12]}")

    try:
        manifest = json.loads(git_out(submodule, "show", f"{sha}:package.json"))
        version = str(manifest["version"])
        cli_manifest_result = git(submodule, "show", f"{sha}:apps/cli/package.json", check=False)
        if cli_manifest_result.returncode == 0:
            cli_manifest = json.loads(cli_manifest_result.stdout)
            if cli_manifest.get("version") != version:
                raise SyncError(f"upstream version mismatch: package.json={version}, apps/cli/package.json={cli_manifest.get('version')}")
    except (KeyError, json.JSONDecodeError) as error:
        raise SyncError(f"cannot read upstream version at {sha}: {error}") from error

    expected_tag = f"{UPSTREAM_TAG_PREFIX}{version}"
    tags_at_commit = [tag for tag in git_out(submodule, "tag", "--points-at", sha, "-l", f"{UPSTREAM_TAG_PREFIX}*").splitlines() if tag]
    matching_tag = expected_tag if expected_tag in tags_at_commit else None
    if mode in ("latest-tag", "tag"):
        if selected_tag != expected_tag:
            raise SyncError(f"upstream tag {selected_tag!r} points at package.json version {version!r}; expected {expected_tag!r}")
        upstream_tag = selected_tag
    elif matching_tag is not None:
        upstream_tag = matching_tag
    elif tags_at_commit:
        raise SyncError(f"upstream commit {sha} has tag(s) {tags_at_commit} that do not match package.json version {version!r}")
    else:
        upstream_tag = ""

    linux_tag = f"{LINUX_TAG_PREFIX}{version}"
    changed = sha != previous_commit
    committed = False
    if args.commit_main:
        committed = commit_sync(
            root,
            SUBMODULE,
            sha,
            version,
            upstream_tag,
            push=not args.no_push,
            enforce_forward=mode == "latest",
        )

    target_sha = git_out(root, "rev-parse", "HEAD")
    outputs = {
        "version": version,
        "tag": linux_tag,
        "upstream_tag": upstream_tag,
        "upstream_commit": sha,
        "previous_commit": previous_commit,
        "changed": "true" if changed else "false",
        "committed": "true" if committed else "false",
        "target_sha": target_sha,
        "ref": ref or "latest",
        "mode": mode,
    }
    log(f"upstream {mode} = {upstream_tag or sha} ({sha[:12]})")
    log(f"version {version} -> release tag {linux_tag}")
    log(f"submodule {previous_commit[:12]} -> {sha[:12]} (changed={outputs['changed']})")
    log(f"target commit {target_sha[:12]} (committed={outputs['committed']})")
    if args.github_output is not None:
        with args.github_output.open("a", encoding="utf-8") as handle:
            for key, value in outputs.items():
                handle.write(f"{key}={value}\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SyncError as error:
        print(f"[sync-upstream] error: {error}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()
        print(f"[sync-upstream] error: {' '.join(error.cmd)} failed: {detail}", file=sys.stderr)
        sys.exit(1)
