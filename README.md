# deepseek-harness-linux-desktop

**English** | [简体中文](README.zh-CN.md)

Ubuntu 24.04 amd64 packaging for [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness).
The upstream source is tracked as the `origin/deepseek-harness` submodule; CI
syncs it to the latest upstream source on default builds, so pushing to this
repository builds the current upstream version without manually updating the
submodule (tag pushes and explicit refs build the selected commit). This
repository builds it from source into two installable `.deb` packages and an
offline release bundle.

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

`<version>` is read from `origin/deepseek-harness/package.json`; no version is
hardcoded here. CI resolves the latest upstream source (by default the upstream
default branch `master`; `latest-tag` or an explicit ref can be selected for
manual runs), updates the submodule (and commits the pointer bump to `main` on
branch pushes), builds that version and creates
`deepseek-harness-linux-<version>` when it has not been released yet.

## Layout

```text
assets/                  demo screenshot and screen recording used in the READMEs
build.sh                 base build library + CLI entry point
build_desktop.sh         sources build.sh, builds the desktop .deb
build_light.sh           sources build.sh, builds the light .deb
configs/light/           light wrappers, line-mode terminal UI, runtime assembler
configs/desktop/         desktop entry, launcher, icons and update-feed config template
configs/archive/         offline install.sh + README template rendered into the release zip
configs/deps/            apt dependency package list and manifests
configs/scripts/         upstream sync, update-feed publisher, primary-runtime prefetch and apt dependency fetcher
nodejs/                  Node.js 24.24.0 linux-x64 tarball (build runtime)
deps/                    Node.js .deb + Ubuntu 24.04 runtime dependency .debs
origin/deepseek-harness/ upstream source submodule (built in place)
.github/workflows/       CI: sync upstream, build, test, archive, release and update feed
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

`deepseek-harness tui` is a line-oriented interactive terminal front-end over
the supported `dsh headless --json` runner and keeps a persisted Session
between turns; the light launcher always routes `tui` to this wrapper. The Web
UI profile and headless mode are upstream features.

The desktop package installs `/opt/deepseek-harness-desktop`, the launcher
`/usr/bin/deepseek-harness-desktop`, and
`/usr/share/applications/deepseek-harness.desktop` (icon
`deepseek-harness`). Launch it from the application menu or with
`deepseek-harness-desktop`.

### Desktop in-app updates

The desktop `.deb` embeds `resources/app-update.yml` and
`resources/package-type` (`deb`), so DeepSeek Harness uses electron-updater's
Linux `DebUpdater`. The update feed is published as `stable-linux.yml` (plus
`develop-linux.yml` / `nightly-linux.yml` aliases) on the dedicated
[`update-feed`](https://github.com/Zmang-Tech/deepseek-harness-linux-desktop/releases/tag/update-feed)
release, and the app reads it through a `generic` provider. The embedded URL is
derived from `GITHUB_REPOSITORY` in CI (builds in a fork point at that fork;
pull-request builds point at the base repository). Local builds default to this
repository and can override `DSH_LINUX_UPDATE_REPO`,
`DSH_LINUX_UPDATE_FEED_TAG`, `DSH_LINUX_UPDATE_CHANNEL` or
`DSH_LINUX_UPDATE_FEED_URL`. All three channels receive the same feed content;
because the updater enables prerelease comparison, the stable feed may offer
`-rc`/`-alpha` versions too.

Each published release attaches standalone desktop and light `.deb` assets.
When the feed advertises a newer version, the desktop client downloads the
desktop `.deb`, verifies the SHA-512 from the feed, asks for confirmation and
installs it with `dpkg -i` through `pkexec` or another available sudo helper (a
polkit password prompt may appear), then restarts. If `dpkg` reports missing
dependencies, electron-updater's fallback runs `apt-get install -f -y` through
the same helper, which needs apt network access. Automatic checks never prompt
or download; use
**Check for Updates** in the application menu or the sidebar update control.
In-app updates require network access to GitHub and a working polkit/sudo
helper. The light CLI package is still upgraded by installing a newer `.deb`.

Updater support was added after the original `0.4.0-rc.1` assets. Packages built
before this change (including a previously installed `0.4.0-rc.1` desktop
package) have no `app-update.yml`, so install a refreshed or newer desktop
`.deb` once before in-app updates become available. A push to `main` whose
release already exists only refreshes assets, notes and the feed when the
release tag already points at that same build commit; to bootstrap or repair an
older release, force-move its tag to a commit containing updater support (or
dispatch on a tag that contains it), which rebuilds that commit and refreshes
the release assets, notes and feed.

In-app updates install an unsigned desktop `.deb` as root from the feed; write
access to releases (especially `update-feed`) is therefore root-equivalent for
users. Protect the repository and CI credentials accordingly (for example with
rulesets or a protected release environment). The feed update is monotonic, and
same-version refreshes re-upload every channel alias so a partial upload is
repaired on the next run.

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
`deepseek-harness-linux-*` tags, and via `workflow_dispatch`.

- Every non-tag build syncs `origin/deepseek-harness` to the latest upstream
  source (default branch `master`; `latest-tag` selects the highest `dsh-v*`
  semantic version, including `-rc`/`-alpha` pre-releases) and reads the version
  and release tag from the synced `package.json`. Because the default branch is
  followed, fixes merged upstream after a tag are built too; if `package.json`
  still names an already released version, the existing release is left
  unchanged unless its tag already points at this exact build commit (which
  allows a retry to refresh assets, notes and feed). If `package.json` names a
  new version before upstream tags it, the
  release is created from that commit and its notes link the commit rather than
  an upstream release.
- On pushes to `main` (and manual runs on `main` with the default
  `upstream_ref: latest` or `latest-tag`), CI first fast-forwards to
  `origin/main`, then commits and pushes the submodule pointer bump as
  `github-actions[bot]`. Pushes made with `GITHUB_TOKEN` do not trigger another
  workflow run, and the repository always records the upstream commit that was
  built. Automatic `latest` tracking refuses backwards updates and same-version
  non-descendant replacements; explicit refs such as `latest-tag` may
  intentionally re-pin.
- CI then installs the build prerequisites and dependencies, builds the light
  and desktop packages, creates the archive, installs the offline bundle, runs
  the smoke tests and uploads the workflow artifact.
- After the smoke tests pass, a push to `main` automatically creates the
  lightweight tag `deepseek-harness-linux-<version>` on the built commit and
  publishes a GitHub Release with
  `deepseek-harness-linux-<version>.zip` when that version has no Linux release
  yet (the release is marked pre-release for `-rc`/`-alpha` versions). If the
  release already exists at the same build commit, the run refreshes its assets,
  notes and update feed; if the release belongs to another commit, the run still
  builds and tests the latest version but does not republish it.
- Each published release attaches the offline zip plus standalone desktop and
  light `.deb` assets, and updates the monotonic desktop update feed
  (`stable-linux.yml`, with `develop-linux.yml` / `nightly-linux.yml` aliases)
  on the dedicated `update-feed` release. Older versions never replace a newer
  feed version; `update-feed` is machine-readable metadata, not an installer.
- Pushing a new `deepseek-harness-linux-<version>` tag builds the commit the tag
  points to, validates that the tag matches the submodule's
  `package.json` version, and refreshes that release's archive, standalone
  `.deb` assets and update feed. On tag pushes (and tag dispatches with
  `create_release: true`), if the tag commit is a fast-forward descendant of
  `main`, contains no `.github/workflows` changes, and `main` is still an
  ancestor when the step runs, the tag run also fast-forwards `main` to that
  commit after publication (with `GITHUB_TOKEN`, so no second workflow run
  starts); otherwise `main` is left unchanged and a warning is emitted. Tags
  created before this step existed do not fast-forward `main`; a rejected push
  fails the run after the release and feed were already published. A release
  asset is only ever published for its own tag commit; re-pushing an unchanged
  tag does nothing, so use `workflow_dispatch` on the tag to refresh it.
- `workflow_dispatch` accepts `upstream_ref` (`latest` for the default branch,
  `latest-tag` for the newest `dsh-v*` release tag, `pinned` for the submodule
  commit, or an explicit tag/branch/commit) and `create_release`. Manual runs
  on `main` with a specific upstream ref build that ref without updating
  `main`; dispatching on a release tag with `create_release: true` may
  fast-forward `main` as described above;
  `create_release` is supported on `main` with `upstream_ref` `latest`,
  `latest-tag` or `pinned`, and on a `deepseek-harness-linux-*` tag (which
  always builds the pinned tag commit). Refreshing an existing release is only
  possible from its tag commit, by pushing a new tag for that commit or
  dispatching on the tag.

Manual tag-based publishing is no longer required for a new upstream version.
Re-pushing an unchanged tag is a no-op and does not trigger a run; to rebuild
and refresh an existing release, run `workflow_dispatch` on the tag with
`create_release: true` (or force-move the tag to a new commit). The archive is
always built from the tag commit. To publish a version from a specific commit
that has no tag yet:

```bash
git tag deepseek-harness-linux-<version> <commit>
git push origin deepseek-harness-linux-<version>
```

To release a specific upstream release instead of the current default branch
(for example when `master` already carries a newer alpha than the rc you want),
pin the submodule to that upstream tag in a commit and push only its Linux tag;
the tag run publishes that commit and fast-forwards `main` to it provided `main`
is still an ancestor of the tag commit:

```bash
git -C origin/deepseek-harness checkout --detach dsh-v<upstream-version>
git add origin/deepseek-harness
git commit -m "chore: sync upstream to dsh-v<upstream-version>"
git tag deepseek-harness-linux-<version>
git push origin deepseek-harness-linux-<version>
```

Do not push `main` for this case: a `main` push follows the default branch
again, which would select the newer upstream alpha. Later pushes to `main`
continue to follow the default `latest` behaviour unless another tag or ref is
chosen. Start from an up-to-date `origin/main` so the new commit is a
fast-forward descendant, and avoid pushing/merging to `main` until the tag run
finishes; otherwise the fast-forward is skipped with a warning. If the commit
changes files under `.github/workflows`, `GITHUB_TOKEN` cannot push it to
`main`: the fast-forward is skipped after publication, so sync `main` with a
maintainer token (for example `git push` the commit to `main` with `[skip ci]`)
and re-run the tag workflow with `workflow_dispatch` if a green run is needed.
The fast-forward itself does not trigger another run. Release tags are trusted
like `main`: anyone who can push `deepseek-harness-linux-*` tags can cause a
publication (and, for tag runs, a fast-forward of `main`), so protect tag
creation with rulesets or a protected release environment where possible.
