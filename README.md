# Air Traffic Desktop Display

A touchscreen air traffic display for Raspberry Pi 4 and 5: live planes around any
airport or address, tap to follow, airport weather in plain English, radar,
airspace, favorite tail numbers and emergency squawk alerts.

**Not for navigation or traffic avoidance.**

## What you need
- Raspberry Pi 4 or 5
- A monitor, ideally a touchscreen (built around 1920x1080)
- Raspberry Pi OS (64-bit) **with desktop**, and an internet connection

## Install
Open a terminal on the Pi (or connect with SSH) and run:

    sudo apt-get install -y git
    git clone https://github.com/landnado/Air-Traffic-Desktop-Display.git ~/flightdisplay
    cd ~/flightdisplay
    bash install.sh
    sudo reboot

The display starts by itself after the reboot. Tap **Settings** to choose your
airport or address, time zone and everything else.

## Update
Tap **Settings**, then **Check for updates**. If an update says it needs the
installer, also run `cd ~/flightdisplay && bash install.sh`.

## Troubleshooting
- Logs: `journalctl -u flightdisplay -n 50`
- Leave full screen: Alt+F4 with a keyboard
- Settings are only reachable on the Pi itself, not over the network.

## Data sources and credits
Each service has its own terms; the license below covers only this code.
- Flight data (personal, non-commercial use): [adsb.fi](https://adsb.fi), backup [adsb.lol](https://adsb.lol)
- Photos: planespotters.net. Routes: adsbdb.com. Weather: aviationweather.gov
- Radar: Iowa Environmental Mesonet. Airspace and sectional charts: FAA
- Airports: OurAirports. Maps: OpenStreetMap, Esri
- Map library: Leaflet 1.9.4 (license in `static/leaflet`)

## License
GNU General Public License v3.0. See [LICENSE](LICENSE).
