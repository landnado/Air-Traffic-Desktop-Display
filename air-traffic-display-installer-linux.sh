#!/bin/bash
# Installs Air Traffic Desktop Display as an app on a Linux PC (not a Raspberry Pi).
# Run as your normal user: bash air-traffic-display-installer-linux.sh
set -e
REPO="${REPO:-https://github.com/landnado/Air-Traffic-Desktop-Display.git}"
DIR="${DIR:-$HOME/air-traffic-display}"
VERSION="${VERSION:-}"   # a release tag such as v1.2; empty means newest

main() {
  [ "$EUID" -ne 0 ] || { echo "Run without sudo."; exit 1; }
  if ! command -v git >/dev/null || ! command -v python3 >/dev/null || ! command -v qrencode >/dev/null; then
    if command -v apt-get >/dev/null; then
      sudo apt-get update
      sudo apt-get install -y git python3 qrencode
    elif command -v dnf >/dev/null; then
      sudo dnf install -y git python3 qrencode
    elif command -v pacman >/dev/null; then
      sudo pacman -S --needed --noconfirm git python qrencode
    else
      echo "Install git, python3 and qrencode, then run this again."; exit 1
    fi
  fi
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' ||
    { echo "Python 3.8 or newer is needed."; exit 1; }

  if [ -d "$DIR/.git" ]; then
    git -C "$DIR" fetch --tags origin
    [ -n "$VERSION" ] || git -C "$DIR" merge --ff-only '@{u}'
  else
    git clone "$REPO" "$DIR"
  fi
  [ -z "$VERSION" ] || git -C "$DIR" reset --keep "$VERSION"

  apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$apps"
  cat > "$apps/air-traffic-display.desktop" <<ENTRY
[Desktop Entry]
Type=Application
Name=Air Traffic Desktop Display
Comment=Live planes around any airport
Exec=python3 "$DIR/desktop.py"
Icon=$DIR/static/icon.png
Terminal=false
Categories=Utility;
StartupWMClass=air-traffic-display
ENTRY

  command -v chromium chromium-browser google-chrome google-chrome-stable microsoft-edge brave-browser >/dev/null ||
    echo "Tip: install Chrome or Chromium to get the app in its own window."
  echo "Done. Open Air Traffic Desktop Display from your apps menu."
}

main "$@"
