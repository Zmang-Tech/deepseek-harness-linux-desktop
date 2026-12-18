#!/usr/bin/env bash
# Offline installer for the DeepSeek Harness Linux release bundle.
# Usage: sudo ./install.sh [all|light|desktop]
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
mode="${1:-all}"
case "$mode" in
  all|light|desktop) ;;
  *) echo "usage: $0 [all|light|desktop]" >&2; exit 2 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
  echo "This installer needs root; run it with sudo." >&2
  exit 1
fi

case "$mode" in
  all) debs=(./deps/*.deb ./nodejs_*.deb ./deepseek-harness-light_*.deb ./deepseek-harness-desktop_*.deb) ;;
  light) debs=(./deps/*.deb ./nodejs_*.deb ./deepseek-harness-light_*.deb) ;;
  desktop) debs=(./deps/*.deb ./deepseek-harness-desktop_*.deb) ;;
esac

echo "Installing ${#debs[@]} local Debian packages offline (mode: $mode)..."
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
installed=0
# dpkg processes pre-depends in argument order; repeat the same local set a
# few times so ordering-dependent Pre-Depends (systemd-sysv -> systemd,
# python3-minimal -> python3.12-minimal) settle without network access.
for pass in 1 2 3 4 5; do
  if dpkg -i "${debs[@]}" >>"$log" 2>&1 && dpkg --configure -a >>"$log" 2>&1; then
    installed=1
    break
  fi
  dpkg --configure -a >>"$log" 2>&1 || true
done
if [ "$installed" -ne 1 ]; then
  echo "dpkg could not finish the offline installation; last log lines:" >&2
  tail -40 "$log" >&2 || true
  dpkg --audit >&2 || true
  exit 1
fi
if [ -n "$(dpkg --audit)" ]; then
  echo "dpkg --audit reports unfinished packages:" >&2
  dpkg --audit >&2 || true
  exit 1
fi

echo
echo "Installed. Try:"
if [ "$mode" != "desktop" ]; then
  echo "  deepseek-harness --version"
  echo "  deepseek-harness web --no-open --port 3080"
  echo "  deepseek-harness tui"
fi
if [ "$mode" != "light" ]; then
  echo "  deepseek-harness-desktop"
fi
