#!/bin/bash
# Run as your normal user (not with sudo) from inside this folder.
set -e
[ "$EUID" -ne 0 ] || { echo "Run without sudo."; exit 1; }
grep -qa "Raspberry Pi" /proc/device-tree/model 2>/dev/null ||
  { echo "This installer is for the Raspberry Pi. On a PC use air-traffic-display-installer-linux.sh."; exit 1; }
DIR="$(cd "$(dirname "$0")" && pwd)"

sudo apt-get update
sudo apt-get install -y chromium curl wtype network-manager git qrencode
curl -fL -o "$DIR/airports.csv" https://davidmegginson.github.io/ourairports-data/airports.csv

# Let the display's user join Wi-Fi, restart and shut down from the Settings page.
sudo mkdir -p /etc/polkit-1/rules.d
sudo tee /etc/polkit-1/rules.d/50-flightdisplay-wifi.rules >/dev/null <<RULE
polkit.addRule(function(action, subject) {
  var allowed = ["org.freedesktop.NetworkManager.network-control",
                 "org.freedesktop.NetworkManager.wifi.scan",
                 "org.freedesktop.NetworkManager.settings.modify.system",
                 "org.freedesktop.login1.reboot",
                 "org.freedesktop.login1.reboot-multiple-sessions",
                 "org.freedesktop.login1.power-off",
                 "org.freedesktop.login1.power-off-multiple-sessions"];
  if (subject.user == "$USER" && allowed.indexOf(action.id) >= 0) return polkit.Result.YES;
});
RULE

sudo tee /etc/systemd/system/flightdisplay.service >/dev/null <<UNIT
[Unit]
Description=Flight display
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
ExecStart=/usr/bin/python3 "$DIR/server.py"
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable flightdisplay
sudo systemctl restart flightdisplay

cat > "$DIR/kiosk.sh" <<'KIOSK'
#!/bin/sh
until curl -sf http://localhost:8080/api/config >/dev/null; do sleep 2; done
# Park the pointer in the corner and hide it, now and every 30 seconds.
( sleep 8
  while true; do
    # Leave the pointer alone when a real mouse is in use.
    curl -s http://localhost:8080/api/config | grep -q '"mouse": true' ||
      wtype -M alt -M logo -P h -m alt -m logo -p h
    sleep 30
  done ) &
exec chromium --kiosk --noerrdialogs --disable-infobars --password-store=basic http://localhost:8080/
KIOSK
chmod +x "$DIR/kiosk.sh"

mkdir -p "$HOME/.config/labwc"
python3 "$DIR/hide_cursor.py"
grep -qF "$DIR/kiosk.sh" "$HOME/.config/labwc/autostart" 2>/dev/null ||
  echo "\"$DIR/kiosk.sh\" &" >> "$HOME/.config/labwc/autostart"

sudo raspi-config nonint do_boot_behaviour B4   # desktop auto-login
sudo raspi-config nonint do_blanking 1          # never blank the screen

echo "Done. Reboot with: sudo reboot"
