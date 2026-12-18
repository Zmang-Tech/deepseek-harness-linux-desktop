# DeepSeek Harness for Linux

Offline Ubuntu 24.04 amd64 bundle assembled from the `origin/deepseek-harness`
source submodule (version `0.3.0-rc.4`).

## Contents

- `deepseek-harness-desktop_0.3.0-rc.4_amd64.deb` — Electron desktop client
  (`DeepSeek Harness` application menu entry and `deepseek-harness-desktop` launcher).
- `deepseek-harness-light_0.3.0-rc.4_amd64.deb` — command-line-only runtime
  (`deepseek-harness` / `dsh`), starts the Web UI or a line-oriented terminal UI.
- `nodejs_24.24.0-1nodesource1_amd64.deb` — Node.js 24 runtime required by the light package.
- `nodejs/node-v24.24.0-linux-x64.tar.xz` — upstream Node.js distribution used to build and
  kept for reference.
- `deps/*.deb` — complete Ubuntu runtime dependency closure of both packages
  (Electron GTK/NSS/X11/GBM/ALSA libraries, `xdg-utils`, fonts, Python runtime
  required by Node.js, etc.).
- `SHA256SUMS` — checksums for the bundled installers.

## Install (offline)

```sh
unzip deepseek-harness-linux-0.3.0-rc.4.zip
cd deepseek-harness-linux-0.3.0-rc.4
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

The light package uses upstream 0.3.0-rc.4, which does not ship a full-screen
`tui` profile. `deepseek-harness tui` therefore provides an interactive
line-oriented terminal UI on top of the supported `dsh headless --json` runner
and keeps one Session across turns. Use `/help`, `/new`, `/session`, `/exit`
inside it; it uses the same API-key configuration as `dsh headless`.

`deps/` and `nodejs/` were downloaded during packaging from the configured
Ubuntu apt sources and the official Node.js distribution; package versions are
the current Ubuntu 24.04 candidates at build time.
