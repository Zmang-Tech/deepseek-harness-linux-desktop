#!/usr/bin/env bash
# Build the lightweight (CLI-only) DeepSeek Harness .deb package.
# Sources the shared base build script; see ./build.sh --help.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=build.sh
source "$ROOT/build.sh"
build_light "$@"
