#!/usr/bin/env bash
# DeepSeek Harness Linux packaging - base build script.
#
# This file is both the base build library sourced by build_light.sh and
# build_desktop.sh and a CLI entry point:
#
#   ./build.sh [all|deps|prepare|light|desktop|archive|install|test|test-light|test-desktop]
#
# It builds origin/deepseek-harness from source, wraps the two artifacts as
# Ubuntu 24.04 amd64 .deb packages, assembles the offline release zip with all
# runtime dependency .deb files (including Node.js) and can install/smoke-test
# the resulting packages.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPSTREAM="$ROOT/origin/deepseek-harness"
NODE_VERSION="${DSH_NODE_VERSION:-24.24.0}"
NODE_DIST="node-v${NODE_VERSION}-linux-x64"
NODE_TARBALL="$ROOT/nodejs/${NODE_DIST}.tar.xz"
NODE_SHA256="e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17"
NODEJS_DEB_NAME="nodejs_24.24.0-1nodesource1_amd64.deb"
NODEJS_DEB_URL="https://deb.nodesource.com/node_24.x/pool/main/n/nodejs/${NODEJS_DEB_NAME}"
NODEJS_DEB_SHA256="28d07d81200ecd8f237c8e9e5aa118906a05ae58f3f1d6a93224069a62944918"
BUILD_DIR="$ROOT/.build"
TOOLCHAIN_DIR="$BUILD_DIR/toolchain"
DIST_DIR="$ROOT/dist"
DEPS_DIR="$ROOT/deps"
CONFIGS_DIR="$ROOT/configs"
DESKTOP_UNPACKED="$UPSTREAM/apps/desktop/.desktop-build/targets/linux-x64/unsigned-artifacts/linux-unpacked"

# Desktop in-app update feed (generic electron-updater provider). CI overrides
# the repository from GITHUB_REPOSITORY; forks and local builds can override
# any of these through the environment.
UPDATE_REPO="${DSH_LINUX_UPDATE_REPO:-${GITHUB_REPOSITORY:-Zmang-Tech/deepseek-harness-linux-desktop}}"
UPDATE_FEED_TAG="${DSH_LINUX_UPDATE_FEED_TAG:-update-feed}"
UPDATE_CHANNEL="${DSH_LINUX_UPDATE_CHANNEL:-stable}"
UPDATE_FEED_URL="${DSH_LINUX_UPDATE_FEED_URL:-https://github.com/${UPDATE_REPO}/releases/download/${UPDATE_FEED_TAG}/}"
UPDATE_FEED_URL="${UPDATE_FEED_URL%/}/"

log() { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[build] warning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31m[build] error:\033[0m %s\n' "$*" >&2; exit 1; }

git_root() {
  git -c safe.directory="$ROOT" -C "$ROOT" "$@"
}

upstream_version() {
  [ -f "$UPSTREAM/package.json" ] || die "missing $UPSTREAM/package.json (run: git submodule update --init --recursive)"
  python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' "$UPSTREAM/package.json"
}

resolve_version() {
  local version="${DSH_VERSION:-$(upstream_version)}"
  [ -n "$version" ] || die "could not determine upstream version"
  printf '%s\n' "$version"
}

ensure_node() {
  local tool="$TOOLCHAIN_DIR/$NODE_DIST"
  if [ ! -x "$tool/bin/node" ]; then
    if [ ! -f "$NODE_TARBALL" ]; then
      log "Downloading Node.js ${NODE_VERSION} linux-x64 to nodejs/ ..."
      mkdir -p "$ROOT/nodejs"
      curl -fL --connect-timeout 20 --max-time 300 --retry 3 --retry-delay 2 \
        -o "$NODE_TARBALL.part" "https://nodejs.org/dist/v${NODE_VERSION}/${NODE_DIST}.tar.xz"
      mv "$NODE_TARBALL.part" "$NODE_TARBALL"
    fi
    local actual
    actual="$(sha256sum "$NODE_TARBALL" | awk '{print $1}')"
    [ "$actual" = "$NODE_SHA256" ] || die "Node.js tarball checksum mismatch: $actual != $NODE_SHA256"
    mkdir -p "$TOOLCHAIN_DIR"
    tar -xJf "$NODE_TARBALL" -C "$TOOLCHAIN_DIR"
  fi
  export PATH="$tool/bin:$PATH"
  export COREPACK_ENABLE_DOWNLOAD_PROMPT=0
  export CI="${CI:-true}"
  node --version >/dev/null
}

prepare_upstream() {
  ensure_node
  [ -f "$UPSTREAM/package.json" ] || die "origin/deepseek-harness submodule is missing; run git submodule update --init --recursive"
  log "Installing origin/deepseek-harness workspace dependencies (pnpm 11.28.5)..."
  (cd "$UPSTREAM" && CI=true corepack pnpm install --frozen-lockfile --reporter=append-only)
}

build_upstream_light() {
  prepare_upstream
  log "Building origin/deepseek-harness artifacts (build:official)..."
  (cd "$UPSTREAM" && CI=true corepack pnpm run build:official)
  log "Packing workspace tarballs for the production runtime..."
  rm -rf "$UPSTREAM/dist/npm" "$UPSTREAM/dist/npm-vendor" "$UPSTREAM/dist/npm-landlock"
  (cd "$UPSTREAM" && CI=true corepack pnpm run release:pack --family dsh --out dist/npm --concurrency 8)
  (cd "$UPSTREAM" && CI=true corepack pnpm run release:pack --family vendor --out dist/npm-vendor --concurrency 8)
  (cd "$UPSTREAM" && CI=true corepack pnpm --dir native/system run build:ts)
  (cd "$UPSTREAM" && CI=true corepack pnpm --dir native/system/packages/entry pack \
    --pack-destination "$UPSTREAM/dist/npm-landlock")
}

prepare_light_runtime() {
  local version="$1"
  local runtime="$BUILD_DIR/light-runtime"
  log "Installing the @deepseek-ai/dsh production runtime closure..."
  rm -rf "$runtime"
  python3 "$CONFIGS_DIR/light/prepare-runtime.py" \
    --upstream "$UPSTREAM" --output "$runtime" --version "$version"
  (cd "$runtime" && npm install --no-audit --no-fund --package-lock=false --ignore-scripts --loglevel=warn)
  (cd "$runtime" && node node_modules/@deepseek-ai/dsh-subprocess-local/scripts/ensure-spawn-helper.mjs)
  local got
  got="$(node "$runtime/node_modules/@deepseek-ai/dsh/lib/bin.js" --version)"
  [ "$got" = "$version" ] || die "light runtime reports version $got, expected $version"
}

build_light_deb() {
  local version="$1"
  local runtime="$BUILD_DIR/light-runtime"
  local stage="$BUILD_DIR/deb/light"
  local output="$DIST_DIR/deepseek-harness-light_${version}_amd64.deb"
  [ -f "$runtime/node_modules/@deepseek-ai/dsh/lib/bin.js" ] || die "light runtime is missing; run prepare_light_runtime first"
  mkdir -p "$DIST_DIR"
  rm -rf "$stage"
  mkdir -p "$stage/DEBIAN" "$stage/opt/deepseek-harness/app" "$stage/opt/deepseek-harness/lib" \
    "$stage/usr/bin" "$stage/usr/share/doc/deepseek-harness-light"
  cp -a "$runtime/." "$stage/opt/deepseek-harness/app/"
  install -m 0755 "$CONFIGS_DIR/light/dsh-tui.mjs" "$stage/opt/deepseek-harness/lib/dsh-tui.mjs"
  install -m 0755 "$CONFIGS_DIR/light/dsh" "$stage/usr/bin/dsh"
  install -m 0755 "$CONFIGS_DIR/light/deepseek-harness" "$stage/usr/bin/deepseek-harness"
  cp "$ROOT/LICENSE" "$stage/usr/share/doc/deepseek-harness-light/copyright"
  cat > "$stage/usr/share/doc/deepseek-harness-light/README.md" <<'EOF'
# DeepSeek Harness lightweight CLI

Commands:
  deepseek-harness web [--no-open] [--port 3080]   start the Web UI
  deepseek-harness tui                             interactive terminal UI
  deepseek-harness headless "task"                 one-shot task
  dsh --help                                       raw upstream CLI

The package needs Node.js >= 24.22.3 (the release bundle ships the matching
nodejs_24.24.0-1nodesource1_amd64.deb).
EOF
  local size
  size="$(du -sk "$stage/opt" "$stage/usr" | awk '{s+=$1} END{print s}')"
  cat > "$stage/DEBIAN/control" <<EOF
Package: deepseek-harness-light
Version: $version
Section: devel
Priority: optional
Architecture: amd64
Maintainer: Xiao Teng <xiaoteng@kyland.com>
Installed-Size: $size
Depends: nodejs (>= 24.22.3)
Homepage: https://github.com/Zmang-Tech/deepseek-harness-linux-desktop
Description: DeepSeek Harness lightweight CLI (Web UI / terminal UI)
 DeepSeek Harness is an open-source agent harness built on an
 everything-is-a-plugin architecture. This package contains the command line
 runtime only (no Electron shell): start the Web UI with
 "deepseek-harness web", or the interactive terminal UI with
 "deepseek-harness tui". It requires the Node.js runtime provided by the
 nodejs dependency.
EOF
  cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
EOF
  chmod 0755 "$stage/DEBIAN/postinst"
  log "Building $output ..."
  dpkg-deb --root-owner-group -Zzstd -z19 -b "$stage" "$output"
  log "Built $(du -h "$output" | cut -f1): $output"
}

build_light() {
  local version
  version="$(resolve_version)"
  log "Light package version: $version"
  build_upstream_light
  prepare_light_runtime "$version"
  build_light_deb "$version"
}

prefetch_primary_runtime() {
  python3 "$CONFIGS_DIR/scripts/prefetch-primary-runtime.py" --upstream "$UPSTREAM"
}

build_desktop_deb() {
  local version="$1"
  local stage="$BUILD_DIR/deb/desktop"
  local output="$DIST_DIR/deepseek-harness-desktop_${version}_amd64.deb"
  [ -x "$DESKTOP_UNPACKED/deepseek-harness" ] || die "desktop app was not prepared at $DESKTOP_UNPACKED"
  mkdir -p "$DIST_DIR"
  rm -rf "$stage"
  mkdir -p "$stage/DEBIAN" "$stage/opt/deepseek-harness-desktop" "$stage/usr/bin" \
    "$stage/usr/share/applications" "$stage/usr/share/icons/hicolor/1024x1024/apps" \
    "$stage/usr/share/icons/hicolor/512x512/apps" "$stage/usr/share/doc/deepseek-harness-desktop"
  cp -a "$DESKTOP_UNPACKED/." "$stage/opt/deepseek-harness-desktop/"
  chmod 4755 "$stage/opt/deepseek-harness-desktop/chrome-sandbox"
  # electron-updater uses DebUpdater on Linux when package-type is "deb" and
  # reads the generic feed URL from app-update.yml at runtime.
  local resources="$stage/opt/deepseek-harness-desktop/resources"
  printf 'deb' > "$resources/package-type"
  sed -e "s|@UPDATE_FEED_URL@|${UPDATE_FEED_URL}|g" \
      -e "s|@UPDATE_CHANNEL@|${UPDATE_CHANNEL}|g" \
      "$CONFIGS_DIR/desktop/app-update.yml" > "$resources/app-update.yml"
  chmod 0644 "$resources/package-type" "$resources/app-update.yml"
  grep -q '@[A-Z][A-Z_]*@' "$resources/app-update.yml" && die "app-update.yml has unrendered placeholders"
  install -m 0755 "$CONFIGS_DIR/desktop/deepseek-harness-desktop" "$stage/usr/bin/deepseek-harness-desktop"
  install -m 0644 "$CONFIGS_DIR/desktop/deepseek-harness.desktop" "$stage/usr/share/applications/deepseek-harness.desktop"
  install -m 0644 "$CONFIGS_DIR/desktop/deepseek-harness-1024.png" "$stage/usr/share/icons/hicolor/1024x1024/apps/deepseek-harness.png"
  install -m 0644 "$CONFIGS_DIR/desktop/deepseek-harness-512.png" "$stage/usr/share/icons/hicolor/512x512/apps/deepseek-harness.png"
  cp "$ROOT/LICENSE" "$stage/usr/share/doc/deepseek-harness-desktop/copyright"
  cat > "$stage/usr/share/doc/deepseek-harness-desktop/README.md" <<'EOF'
# DeepSeek Harness Desktop

Launch from the application menu ("DeepSeek Harness") or run:

  deepseek-harness-desktop

The application and its dsh runtime are installed under
/opt/deepseek-harness-desktop. A desktop entry and icons are registered in
/usr/share/applications and /usr/share/icons/hicolor.

In-app updates: the desktop client checks its configured update feed and can
download and install a newer desktop .deb package from the release page after
confirmation (using pkexec/dpkg). Run "Check for Updates" from the application
menu or use the update indicator in the sidebar.
EOF
  local depends=""
  local tmp
  tmp="$(mktemp -d)"
  mkdir -p "$tmp/debian"
  printf 'Source: deepseek-harness-desktop\n\nPackage: deepseek-harness-desktop\nArchitecture: amd64\n' > "$tmp/debian/control"
  if command -v dpkg-shlibdeps >/dev/null 2>&1; then
    depends="$(cd "$tmp" && dpkg-shlibdeps -O \
      "$DESKTOP_UNPACKED/deepseek-harness" \
      "$DESKTOP_UNPACKED/chrome_crashpad_handler" \
      "$DESKTOP_UNPACKED/libffmpeg.so" \
      "$DESKTOP_UNPACKED/libvk_swiftshader.so" \
      "$DESKTOP_UNPACKED/libvulkan.so.1" 2>/dev/null \
      | sed -n 's/^shlibs:Depends=//p' | head -1 || true)"
  fi
  rm -rf "$tmp"
  if [ -z "$depends" ]; then
    warn "dpkg-shlibdeps unavailable; using the static direct dependency list"
    depends="$(paste -sd ', ' < <(sed '/^$/d' "$CONFIGS_DIR/deps/direct-desktop-packages.txt"))"
  fi
  depends="${depends}, libnotify4, libsecret-1-0, libuuid1, libxss1, libxtst6, xdg-utils"
  local size
  size="$(du -sk "$stage/opt" "$stage/usr" | awk '{s+=$1} END{print s}')"
  cat > "$stage/DEBIAN/control" <<EOF
Package: deepseek-harness-desktop
Version: $version
Section: devel
Priority: optional
Architecture: amd64
Maintainer: Xiao Teng <xiaoteng@kyland.com>
Installed-Size: $size
Depends: $depends
Homepage: https://github.com/Zmang-Tech/deepseek-harness-linux-desktop
Description: DeepSeek Harness desktop client for Ubuntu
 DeepSeek Harness is an open-source agent harness built on an
 everything-is-a-plugin architecture. This package contains the Electron
 desktop client with its embedded dsh runtime and bundled toolchain, packaged
 from the origin/deepseek-harness source in this repository.
EOF
  cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q /usr/share/icons/hicolor || true
fi
EOF
  chmod 0755 "$stage/DEBIAN/postinst"
  log "Building $output ..."
  dpkg-deb --root-owner-group -Zzstd -z19 -b "$stage" "$output"
  log "Built $(du -h "$output" | cut -f1): $output"
}

build_desktop() {
  local version
  version="$(resolve_version)"
  log "Desktop package version: $version"
  ensure_node
  prepare_upstream
  export ELECTRON_MIRROR="${ELECTRON_MIRROR:-https://npmmirror.com/mirrors/electron/}"
  prefetch_primary_runtime
  log "Preparing upstream Desktop runtime and unpacked application (unsigned)..."
  (cd "$UPSTREAM" && corepack pnpm --filter @deepseek-ai/dsh-desktop run package:linux:x64:local -- --dir)
  build_desktop_deb "$version"
}

fetch_deps() {
  log "Ensuring runtime dependency .deb closure in deps/ ..."
  python3 "$CONFIGS_DIR/scripts/fetch-deps.py" --root "$ROOT"
}

build_archive() {
  local version
  version="$(resolve_version)"
  ensure_node
  fetch_deps
  local light_deb="$DIST_DIR/deepseek-harness-light_${version}_amd64.deb"
  local desktop_deb="$DIST_DIR/deepseek-harness-desktop_${version}_amd64.deb"
  [ -f "$light_deb" ] || die "missing $light_deb (run ./build_light.sh)"
  [ -f "$desktop_deb" ] || die "missing $desktop_deb (run ./build_desktop.sh)"
  [ -f "$DEPS_DIR/$NODEJS_DEB_NAME" ] || die "missing deps/$NODEJS_DEB_NAME"
  [ -f "$NODE_TARBALL" ] || die "missing nodejs/$NODE_DIST.tar.xz"
  local archive_name="deepseek-harness-linux-${version}"
  local stage="$BUILD_DIR/archive/$archive_name"
  rm -rf "$BUILD_DIR/archive"
  mkdir -p "$stage/deps" "$stage/nodejs"
  cp "$desktop_deb" "$stage/"
  cp "$light_deb" "$stage/"
  cp "$DEPS_DIR/$NODEJS_DEB_NAME" "$stage/"
  local f
  for f in "$DEPS_DIR"/*.deb; do
    # The current Node.js .deb is copied explicitly above; skip any cached
    # nodejs_*.deb (including stale versions) so the archive stays consistent.
    case "$(basename "$f")" in nodejs_*.deb) continue ;; esac
    cp "$f" "$stage/deps/"
  done
  cp "$NODE_TARBALL" "$stage/nodejs/"
  install -m 0755 "$CONFIGS_DIR/archive/install.sh" "$stage/install.sh"
  # The archive README carries the version and Node.js artifact names that the
  # release actually ships; render them instead of hardcoding a version.
  sed -e "s|@VERSION@|$version|g" \
      -e "s|@NODEJS_DEB_NAME@|$NODEJS_DEB_NAME|g" \
      -e "s|@NODE_TARBALL_NAME@|${NODE_DIST}.tar.xz|g" \
      -e "s|@UPDATE_FEED_URL@|${UPDATE_FEED_URL}|g" \
      "$CONFIGS_DIR/archive/README.md" > "$stage/README.md"
  chmod 0644 "$stage/README.md"
  grep -q '@[A-Z][A-Z_]*@' "$stage/README.md" && die "archive README has unrendered placeholders"
  local commit="unknown"
  commit="$(git -c safe.directory="$UPSTREAM" -C "$UPSTREAM" rev-parse HEAD 2>/dev/null || true)"
  [ -n "$commit" ] || commit="unknown"
  cat > "$stage/BUILD-INFO.txt" <<EOF
version=$version
upstream_commit=$commit
built_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)
nodejs_version=${NODE_VERSION}
nodejs_deb=${NODEJS_DEB_NAME}
update_feed=${UPDATE_FEED_URL}
target=ubuntu-24.04-amd64
EOF
  log "Generating SHA256SUMS and release zip ..."
  (cd "$stage" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
  local zip="$DIST_DIR/${archive_name}.zip"
  rm -f "$zip"
  (cd "$BUILD_DIR/archive" && zip -0 -qr "$zip" "$archive_name")
  log "Built $(du -h "$zip" | cut -f1): $zip"
}

install_local_packages() {
  local version
  version="$(resolve_version)"
  [ "$(id -u)" -eq 0 ] || die "installing packages requires root (sudo ./build.sh install)"
  fetch_deps
  local light_deb="$DIST_DIR/deepseek-harness-light_${version}_amd64.deb"
  local desktop_deb="$DIST_DIR/deepseek-harness-desktop_${version}_amd64.deb"
  [ -f "$light_deb" ] || die "missing $light_deb (run ./build_light.sh)"
  [ -f "$desktop_deb" ] || die "missing $desktop_deb (run ./build_desktop.sh)"
  log "Installing local .deb packages offline (dependencies come from deps/)..."
  local debs=("$DEPS_DIR"/*.deb "$light_deb" "$desktop_deb")
  local logfile
  logfile="$(mktemp)"
  local pass installed=0
  for pass in 1 2 3 4 5; do
    if dpkg -i "${debs[@]}" >>"$logfile" 2>&1 && dpkg --configure -a >>"$logfile" 2>&1; then
      installed=1
      break
    fi
    dpkg --configure -a >>"$logfile" 2>&1 || true
  done
  if [ "$installed" -ne 1 ]; then
    tail -40 "$logfile" >&2 || true
    rm -f "$logfile"
    die "offline dpkg installation failed"
  fi
  rm -f "$logfile"
  if [ -n "$(dpkg --audit)" ]; then
    dpkg --audit >&2 || true
    die "dpkg --audit reports unfinished packages"
  fi
  log "Local packages installed."
}

test_light() {
  local version
  version="$(resolve_version)"
  command -v deepseek-harness >/dev/null 2>&1 || die "deepseek-harness is not installed"
  command -v dsh >/dev/null 2>&1 || die "dsh is not installed"
  local got
  got="$(deepseek-harness --version)"
  [ "$got" = "$version" ] || die "deepseek-harness --version returned $got, expected $version"
  local tui_help tui_out
  tui_help="$(deepseek-harness tui --help 2>&1)"
  printf '%s\n' "$tui_help" | grep -q 'interactive terminal UI' || die "tui help is missing"
  tui_out="$(printf '/exit\n' | deepseek-harness tui 2>&1 || true)"
  printf '%s\n' "$tui_out" | grep -q 'DeepSeek Harness TUI' || die "tui did not start"
  log "Light CLI: version=$got, TUI help/exit OK"

  local tmp
  tmp="$(mktemp -d)"
  local logfile="$tmp/web.log" jar="$tmp/cookies.txt" html="$tmp/index.html"
  DSH_HOME="$tmp/home" DSH_TELEMETRY_DISABLED=1 \
    deepseek-harness web --no-open --port 0 >"$logfile" 2>&1 &
  local web_pid=$!
  local url=""
  local i
  for i in $(seq 1 40); do
    sleep 0.5
    url="$(grep -o 'http://[^ ]*' "$logfile" 2>/dev/null | head -1 || true)"
    [ -n "$url" ] && break
    if ! kill -0 "$web_pid" 2>/dev/null; then
      cat "$logfile" >&2 || true
      die "deepseek-harness web exited before printing a URL"
    fi
  done
  if [ -z "$url" ]; then
    cat "$logfile" >&2 || true
    kill "$web_pid" 2>/dev/null || true
    wait "$web_pid" 2>/dev/null || true
    rm -rf "$tmp"
    die "deepseek-harness web did not print a URL"
  fi
  local code
  code="$(curl -sS -m 10 -c "$jar" -b "$jar" -L -o "$html" -w '%{http_code}' "$url" 2>/dev/null || true)"
  if [ "$code" != "200" ]; then
    cat "$logfile" >&2 || true
    kill "$web_pid" 2>/dev/null || true
    wait "$web_pid" 2>/dev/null || true
    rm -rf "$tmp"
    die "Web UI returned HTTP $code for $url"
  fi
  grep -qi 'DeepSeek' "$html" || {
    kill "$web_pid" 2>/dev/null || true
    wait "$web_pid" 2>/dev/null || true
    rm -rf "$tmp"
    die "Web UI HTML did not contain DeepSeek"
  }
  kill "$web_pid" 2>/dev/null || true
  wait "$web_pid" 2>/dev/null || true
  rm -rf "$tmp"
  log "Light CLI: Web UI OK (HTTP 200, authenticated page)"
}

test_desktop() {
  dpkg -s deepseek-harness-desktop >/dev/null 2>&1 || die "deepseek-harness-desktop is not installed"
  [ -x /opt/deepseek-harness-desktop/deepseek-harness ] || die "desktop executable missing"
  [ -x /usr/bin/deepseek-harness-desktop ] || die "desktop launcher missing"
  [ -f /usr/share/applications/deepseek-harness.desktop ] || die "desktop entry missing"
  grep -q '^Exec=/opt/deepseek-harness-desktop/deepseek-harness' /usr/share/applications/deepseek-harness.desktop || die "desktop Exec entry mismatch"
  [ -f /opt/deepseek-harness-desktop/resources/app-update.yml ] || die "desktop update configuration missing"
  [ "$(cat /opt/deepseek-harness-desktop/resources/package-type 2>/dev/null)" = "deb" ] || die "desktop updater package-type is not deb"
  local update_yml=/opt/deepseek-harness-desktop/resources/app-update.yml
  grep -q '^provider: generic$' "$update_yml" || die "desktop update provider is not generic"
  grep -qF "url: ${UPDATE_FEED_URL}" "$update_yml" || die "desktop update feed URL mismatch (expected ${UPDATE_FEED_URL})"
  grep -q "^channel: ${UPDATE_CHANNEL}$" "$update_yml" || die "desktop update channel mismatch"
  grep -q '^updaterCacheDirName: deepseek-harness-desktop-updater$' "$update_yml" || die "desktop updater cache directory missing"
  command -v xvfb-run >/dev/null 2>&1 || { warn "xvfb-run not available; skipping live Electron smoke"; return 0; }
  local tmp logfile
  tmp="$(mktemp -d)"
  logfile="$tmp/desktop.log"
  local args=(--no-sandbox)
  if [ "$(id -u)" -ne 0 ]; then args=(); fi
  DSH_HOME="$tmp/dsh-home" DSH_TELEMETRY_DISABLED=1 \
    XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache" XDG_DATA_HOME="$tmp/data" \
    timeout 30s xvfb-run -a -s '-screen 0 1280x800x24' deepseek-harness-desktop "${args[@]}" >"$logfile" 2>&1 &
  local pid=$!
  local url="" i
  for i in $(seq 1 50); do
    sleep 0.5
    url="$(grep -o 'http://[^ ]*' "$logfile" 2>/dev/null | head -1 || true)"
    [ -n "$url" ] && break
    kill -0 "$pid" 2>/dev/null || break
  done
  if [ -z "$url" ]; then
    cat "$logfile" >&2 || true
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    pkill -f '^/opt/deepseek-harness-desktop/deepseek-harness' 2>/dev/null || true
    rm -rf "$tmp"
    die "desktop app did not print a Web UI URL under Xvfb"
  fi
  local code
  code="$(curl -sS -m 10 -c "$tmp/cookies" -b "$tmp/cookies" -L -o "$tmp/page.html" -w '%{http_code}' "$url" 2>/dev/null || true)"
  local page_ok=0
  if [ "$code" = "200" ] && grep -qiE 'DeepSeek|DSH' "$tmp/page.html"; then page_ok=1; fi
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  pkill -f '^/opt/deepseek-harness-desktop/deepseek-harness' 2>/dev/null || true
  if [ "$page_ok" -ne 1 ]; then
    cat "$logfile" >&2 || true
    rm -rf "$tmp"
    die "desktop Web UI check failed (HTTP $code)"
  fi
  if grep -qiE 'FATAL|Failed to start|Cannot find module|ERR_MODULE_NOT_FOUND|missing private Host' "$logfile"; then
    cat "$logfile" >&2 || true
    rm -rf "$tmp"
    die "desktop log contains a fatal startup error"
  fi
  log "Desktop: Electron app booted under Xvfb, Web UI HTTP 200 ($url)"
  rm -rf "$tmp"
}

test_packages() {
  test_light
  test_desktop
  log "All smoke tests passed."
}

usage() {
  cat <<'EOF'
Usage: ./build.sh [command]

Commands:
  all           fetch deps; build light and desktop .deb; build release zip
  deps          populate deps/ with the Ubuntu dependency closure + Node.js .deb
  prepare       install origin/deepseek-harness workspace dependencies
  light         build dist/deepseek-harness-light_<version>_amd64.deb
  desktop       build dist/deepseek-harness-desktop_<version>_amd64.deb
  archive       build dist/deepseek-harness-linux-<version>.zip
  install       install deps/ + both dist .debs locally (needs root)
  test          run light + desktop smoke tests against installed packages
  test-light    run only the light package smoke test
  test-desktop  run only the desktop package smoke test

build_light.sh and build_desktop.sh source this file and call build_light /
build_desktop.  DSH_VERSION overrides the version read from
origin/deepseek-harness/package.json.
EOF
}

main() {
  local command="${1:-all}"
  case "$command" in
    all) build_light; build_desktop; build_archive ;;
    deps) fetch_deps ;;
    prepare) prepare_upstream ;;
    light) build_light ;;
    desktop) build_desktop ;;
    archive) build_archive ;;
    install) install_local_packages ;;
    test) test_packages ;;
    test-light) test_light ;;
    test-desktop) test_desktop ;;
    help|-h|--help) usage ;;
    *) usage >&2; exit 2 ;;
  esac
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
