# deepseek-harness-linux-desktop

**English** | [简体中文](README.zh-CN.md)

Ubuntu 24.04 amd64 packaging for [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness).
The upstream source is tracked as the `origin/deepseek-harness` submodule (version
`0.4.0-rc.1`); this repository builds it from source into two installable `.deb`
packages and an offline release bundle.

## Demo

<p align="center">
  <video controls muted playsinline width="100%" src="https://github.com/user-attachments/assets/fa026944-8dbf-428c-9966-6377c3a64a0c"></video>
</p>

*Desktop walkthrough (~70 seconds): sign-in, plugin installation, and an agent generating a PPT.*

[▶ Watch/download the demo video (WebM, ~70 seconds)](https://github.com/user-attachments/assets/fa026944-8dbf-428c-9966-6377c3a64a0c) · [local copy](assets/video.webm)

![DeepSeek Harness desktop client generating a one-page DeepSeek Harness overview PPT](assets/image.png)

*Screenshot of the desktop client: DeepSeek Harness turns the installed docs into a one-page overview PPT.*

## Deliverables

| Artifact | Purpose |
| --- | --- |
| `dist/deepseek-harness-desktop_<version>_amd64.deb` | Electron desktop client (`deepseek-harness-desktop`, desktop entry, icons) |
| `dist/deepseek-harness-light_<version>_amd64.deb` | CLI-only runtime (`deepseek-harness` / `dsh`): Web UI or interactive terminal UI |
| `dist/deepseek-harness-linux-<version>.zip` | Archive bundle with both `.deb`s, Node.js `.deb` + tarball and the complete `deps/*.deb` closure |

`<version>` is read from `origin/deepseek-harness/package.json` (currently
`0.4.0-rc.1`, which is also the version of the upstream commit `a27af8b272`
pinned by the `origin/deepseek-harness` submodule).

## Layout

```text
assets/                  demo screenshot and screen recording used in the READMEs
build.sh                 base build library + CLI entry point
build_desktop.sh         sources build.sh, builds the desktop .deb
build_light.sh           sources build.sh, builds the light .deb
configs/light/           light wrappers, line-mode terminal UI, runtime assembler
configs/desktop/         desktop entry, launcher and icons
configs/archive/         offline install.sh + README placed in the release zip
configs/deps/            apt dependency package list and manifests
configs/scripts/         primary-runtime prefetch and apt dependency fetcher
nodejs/                  Node.js 24.24.0 linux-x64 tarball (build runtime)
deps/                    Node.js .deb + Ubuntu 24.04 runtime dependency .debs
origin/deepseek-harness/ upstream source submodule (built in place)
.github/workflows/       CI: build, test, archive and release the tag bundle
```

`nodejs/` and `deps/` are populated by the build (or `./build.sh deps`); the
downloaded binaries are git-ignored so a clone can fetch the same manifests from
the configured apt mirror and nodejs.org. The release zip includes the verified
files for offline installation.

## Quick start

Requirements: Ubuntu 24.04 amd64, `bash`, `python3`, `curl`, `dpkg-deb`, `zip`,
`xz-utils`, `git`, `npm`/`corepack` (from the downloaded Node.js tarball) and
common build tools (`gcc`, `make`, `python3`, `pkg-config`) for native modules.

```bash
# 1. Fetch Node.js + apt dependency .debs if not already present
./build.sh deps

# 2. Build both packages (web/desktop build of origin/deepseek-harness)
./build_light.sh
./build_desktop.sh

# 3. Create the release archive
./build.sh archive

# 4. Install the locally built packages and run the smoke tests
sudo ./build.sh install
./build.sh test

# Or build the two packages, archive and then install/test:
./build.sh all
sudo ./build.sh install
./build.sh test
```

`./build_desktop.sh` runs the upstream unsigned Linux Desktop preparation
(`package:linux:x64:local -- --dir`) and wraps the resulting `linux-unpacked`
application into a Debian package. It downloads the Electron distribution via
`ELECTRON_MIRROR` (defaults to the npmmirror Electron mirror; override with
`ELECTRON_MIRROR=https://github.com/electron/electron/releases/download/` if
needed) and prefetches the locked Node/Python/wheels into
`origin/deepseek-harness/apps/desktop/.desktop-build/downloads` before invoking
upstream preparation.

`./build_light.sh` runs the upstream complete official build, packs the
workspace tarballs, installs the `@deepseek-ai/dsh` production closure into an
isolated runtime directory, and wraps it with a Node.js dependency (`nodejs >=
24.22.3`). The test runner can also be used directly against an already
installed package: `./build.sh test-light` / `./build.sh test-desktop`.

## Runtime commands

After installing the light package (and the bundled `nodejs` .deb):

```bash
deepseek-harness --version
deepseek-harness web --no-open --port 3080   # Web UI; prints a tokenized URL
deepseek-harness tui                         # interactive terminal UI
deepseek-harness headless "task"             # one-shot task
dsh --help                                   # raw upstream CLI
```

Upstream 0.4.0-rc.1 has no built-in full-screen `tui` profile, so
`deepseek-harness tui` is a line-oriented interactive terminal front-end over
the supported `dsh headless --json` runner and keeps a persisted Session
between turns. The Web UI profile and headless mode are upstream features.

The desktop package installs `/opt/deepseek-harness-desktop`, the launcher
`/usr/bin/deepseek-harness-desktop`, and
`/usr/share/applications/deepseek-harness.desktop` (icon
`deepseek-harness`). Launch it from the application menu or with
`deepseek-harness-desktop`.

## Dependency closure

`configs/deps/direct-desktop-packages.txt` lists the shared-library packages
required by the Electron binary and its bundled libraries (computed with
`dpkg-shlibdeps`, plus `xdg-utils`, `libnotify4`, `libsecret-1-0`, `libxss1`,
`libxtst6`, `libuuid1`). `configs/deps/packages.txt` is the complete transitive
closure (217 Ubuntu packages) including the dependencies of the Node.js 24
`.deb` (`python3`, `ca-certificates`, ...). `deps/nodejs_24.24.0-1nodesource1_amd64.deb`
is the official NodeSource Node.js 24 package whereas `nodejs/node-v24.24.0-linux-x64.tar.xz`
is the official upstream tarball used to run the build and packaged into the
zip too. `configs/scripts/fetch-deps.py` rebuilds `deps/` from the configured
Ubuntu apt sources and NodeSource.

## CI and release

`.github/workflows/build-linux-desktop.yml` runs on pushes/PRs to `main`, on
`deepseek-harness-linux-*` tags, and via `workflow_dispatch`. It installs the
build prerequisites, runs `./build.sh deps`, builds the light and desktop
packages, creates the archive, runs the smoke tests, uploads the bundle, and on
a `deepseek-harness-linux-<version>` tag (or workflow dispatch with
`create_release: true`) publishes the GitHub Release with
`deepseek-harness-linux-<version>.zip`.

To publish manually:

```bash
git tag deepseek-harness-linux-0.4.0-rc.1
git push origin deepseek-harness-linux-0.4.0-rc.1
```
