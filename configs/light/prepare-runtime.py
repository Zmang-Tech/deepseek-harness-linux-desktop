#!/usr/bin/env python3
"""Generate the package.json for a production DeepSeek Harness runtime.

Reads the tarball families produced by upstream `release:pack` and selects
either the dependency closure rooted at `@deepseek-ai/dsh` (default, keeps the
light package small) or every packed package (`--all`).  The generated
package.json is installed by `build.sh` with npm using the workspace tarballs
directly; no registry publication is required for the patched workspace
packages.
"""

from __future__ import annotations

import argparse
import json
import sys
import tarfile
from pathlib import Path


def accepts(value: object, current: str) -> bool:
    """Match npm's `os`/`cpu` package-field rules for one platform value."""
    if value is None:
        return True
    if not isinstance(value, list):
        raise SystemExit(f"invalid platform constraint: {value!r}")
    tags = [str(item) for item in value]
    accepted = all(tag.startswith("!") for tag in tags)
    for tag in tags:
        if tag == f"!{current}":
            return False
        if tag == current or (tag == "any" and len(tags) == 1):
            accepted = True
    return accepted


def packed_manifests(directories: list[Path]) -> tuple[dict[str, dict], dict[str, Path]]:
    manifests: dict[str, dict] = {}
    tarballs: dict[str, Path] = {}
    for directory in directories:
        for tarball in sorted(directory.glob("*.tgz")):
            with tarfile.open(tarball, "r:gz") as archive:
                member = archive.extractfile("package/package.json")
                if member is None:
                    raise SystemExit(f"{tarball}: missing package/package.json")
                manifest = json.load(member)
            name = manifest.get("name")
            if not isinstance(name, str) or not name:
                raise SystemExit(f"{tarball}: manifest has no package name")
            if name in manifests:
                raise SystemExit(f"duplicate packed package {name}: {tarball} and {tarballs[name]}")
            manifests[name] = manifest
            tarballs[name] = tarball.resolve()
    if "@deepseek-ai/dsh" not in manifests:
        raise SystemExit("packed inputs do not contain @deepseek-ai/dsh")
    return manifests, tarballs


def select_closure(manifests: dict[str, dict]) -> set[str]:
    selected: set[str] = set()
    pending = ["@deepseek-ai/dsh"]
    while pending:
        name = pending.pop()
        if name in selected or name not in manifests:
            continue
        selected.add(name)
        manifest = manifests[name]
        for section in ("dependencies", "peerDependencies"):
            for dependency in (manifest.get(section) or {}):
                if dependency in manifests:
                    pending.append(dependency)
        for dependency in (manifest.get("optionalDependencies") or {}):
            candidate = manifests.get(dependency)
            if candidate is None:
                continue
            if accepts(candidate.get("os"), "linux") and accepts(candidate.get("cpu"), "x64"):
                pending.append(dependency)
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="origin/deepseek-harness checkout")
    parser.add_argument("--output", required=True, type=Path, help="runtime directory to prepare")
    parser.add_argument("--all", action="store_true", help="include every packed package instead of the dsh closure")
    parser.add_argument("--version", help="override the package version written to package.json")
    args = parser.parse_args()

    upstream = args.upstream.resolve()
    directories = [
        upstream / "dist" / "npm",
        upstream / "dist" / "npm-vendor",
        upstream / "dist" / "npm-landlock",
    ]
    manifests, tarballs = packed_manifests(directories)
    selected = set(manifests) if args.all else select_closure(manifests)

    dependencies: dict[str, str] = {}
    optional_dependencies: dict[str, str] = {}
    for name in sorted(selected):
        manifest = manifests[name]
        compatible = accepts(manifest.get("os"), "linux") and accepts(manifest.get("cpu"), "x64")
        url = tarballs[name].as_uri()
        (dependencies if compatible else optional_dependencies)[name] = url

    version = args.version or manifests["@deepseek-ai/dsh"].get("version")
    package = {
        "name": "deepseek-harness-linux-runtime",
        "version": version,
        "private": True,
        "description": "Production runtime assembled from source-packed DeepSeek Harness packages",
        "dependencies": dependencies,
        "optionalDependencies": optional_dependencies,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "package.json").write_text(json.dumps(package, indent=2) + "\n")
    print(f"prepared {len(dependencies)} dependencies and {len(optional_dependencies)} platform optionals "
          f"for {version} in {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
