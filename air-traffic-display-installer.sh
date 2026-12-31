#!/bin/bash
# Installs Air Traffic Desktop Display on a Raspberry Pi 4 or 5.
# Run as your normal user: bash air-traffic-display-installer.sh
set -e
REPO="${REPO:-https://github.com/landnado/Air-Traffic-Desktop-Display.git}"
DIR="$HOME/flightdisplay"

main() {
  [ "$EUID" -ne 0 ] || { echo "Run without sudo."; exit 1; }
  if ! command -v git >/dev/null; then
    sudo apt-get update
    sudo apt-get install -y git
  fi
  if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --ff-only
  else
    old=""
    if [ -e "$DIR" ]; then
      old="$DIR-old-$(date +%Y%m%d-%H%M%S)"
      mv "$DIR" "$old"
      echo "Moved your existing folder to $old"
    fi
    git clone "$REPO" "$DIR"
    if [ -n "$old" ] && [ -f "$old/config.json" ]; then
      cp "$old/config.json" "$DIR/"
      echo "Kept your settings."
    fi
  fi
  bash "$DIR/install.sh"
}

main "$@"
