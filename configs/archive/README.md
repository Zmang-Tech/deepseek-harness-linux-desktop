# DeepSeek Harness for Linux

Offline Ubuntu 24.04 amd64 bundle assembled from the `origin/deepseek-harness`
source submodule (version `@VERSION@`).

## Contents

- `deepseek-harness-desktop_@VERSION@_amd64.deb` — Electron desktop client
  (`DeepSeek Harness` application menu entry and `deepseek-harness-desktop` launcher).
- `deepseek-harness-light_@VERSION@_amd64.deb` — command-line-only runtime
  (`deepseek-harness` / `dsh`), starts the Web UI or a line-oriented terminal UI.
- `@NODEJS_DEB_NAME@` — Node.js 24 runtime required by the light package.
- `nodejs/@NODE_TARBALL_NAME@` — upstream Node.js distribution used to build and
  kept for reference.
- `deps/*.deb` — complete Ubuntu runtime dependency closure of both packages
  (Electron GTK/NSS/X11/GBM/ALSA libraries, `xdg-utils`, fonts, Python runtime
  required by Node.js, etc.).
- `BUILD-INFO.txt` — build metadata (version, upstream commit, Node.js version and target).
- `SHA256SUMS` — checksums for the bundled installers.

## Install (offline)

```sh
unzip deepseek-harness-linux-@VERSION@.zip
cd deepseek-harness-linux-@VERSION@
sudo ./install.sh              # both packages
sudo ./install.sh light        # only the command-line package (plus Node.js)
sudo ./install.sh desktop      # only the desktop package
```

`install.sh` installs the local `.deb` files offline with `dpkg -i` (repeating
the local set until order-dependent Pre-Depends settle), so it does not need
network access or `apt-get update` when the shipped dependency closure is used.

## Use

```sh
deepseek-harness --version
deepseek-harness web --no-open --port 3080   # Web UI (prints a tokenized URL)
deepseek-harness tui                         # interactive terminal UI
deepseek-harness headless "run the tests"    # one-shot terminal task
deepseek-harness-desktop                     # Electron desktop client
dsh --help                                   # raw upstream CLI
```

The Web UI prints `http://127.0.0.1:<port>/?token=...`; open that URL in a
browser. `deepseek-harness web` uses the upstream Web profile and needs a model
API key configured in the UI or through `DEEPSEEK_API_KEY` in the environment
or workspace `.env`.

The light package's `deepseek-harness tui` command provides an interactive
line-oriented terminal UI on top of the supported `dsh headless --json` runner
and keeps one Session across turns; the launcher always routes `tui` to this
wrapper. Use `/help`, `/new`, `/session`, `/exit` inside it; it uses the same
API-key configuration as `dsh headless`.

## In-app updates

The desktop package includes `resources/app-update.yml` and
`resources/package-type` (`deb`) so DeepSeek Harness can check its update feed
and install a newer desktop package in place. The stable feed is:

`@UPDATE_FEED_URL@stable-linux.yml`

When a newer version is offered, the client downloads the matching
`deepseek-harness-desktop_<version>_amd64.deb`, verifies its SHA-512 from the
feed, asks for confirmation and installs it with `dpkg -i` through `pkexec` or
another available sudo helper (a polkit password prompt may appear); the
application then restarts. If `dpkg` reports missing dependencies, the updater
may run `apt-get install -f -y` through the same helper, which needs apt network
access. In-app updates require network access to GitHub and a working
polkit/sudo helper. Updates install an unsigned package as root, so only use
the configured feed and protect release write access. The light CLI package is
updated by installing a newer release package, not by the desktop updater.

`deps/` and `nodejs/` were downloaded during packaging from the configured
Ubuntu apt sources and the official Node.js distribution; package versions are
the current Ubuntu 24.04 candidates at build time.
