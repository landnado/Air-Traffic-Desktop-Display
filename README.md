# Air Traffic Desktop Display

<img src="static/icon.png" width="128" alt="App icon">

An air traffic display for Raspberry Pi 4 and 5, Windows and Linux: live planes around any
airport or address, tap to follow, airport weather in plain English, radar,
airspace, favorite tail numbers and emergency squawk alerts.

**Not for navigation or traffic avoidance.**

## Hardware requirements
The figures are estimates, not benchmarks. All systems need an internet connection.

### Raspberry Pi
| | Minimum | Recommended |
|---|---|---|
| Model | Pi 3 Model B (not yet tested) | Pi 4 or Pi 5 |
| RAM | 1 GB | 2 GB or more |
| microSD card | 8 GB | 16 GB or more |
| OS | Raspberry Pi OS 64-bit with desktop | Same |

On a Pi 3, expect it to be slower. Leaving radar animation, rain and snow effects
and trails for all planes off should help. The Pi 2, the original Pi, the Zero
models and the 3A+ are not supported: they lack the memory or power for a desktop
and browser, and most Pi 2 and older boards can't run the 64-bit OS.

### Windows
| | Minimum | Recommended |
|---|---|---|
| Version | Windows 10 (1809 or later), 64-bit | Windows 11 |
| Processor | 64-bit dual-core | Quad-core |
| RAM | 4 GB | 8 GB |
| Free space | 500 MB | 1 GB |

The app window uses Microsoft's WebView2, included with Windows 11 and most
Windows 10 PCs. Without it, the app opens in a browser.

### Linux
| | Minimum | Recommended |
|---|---|---|
| Distribution | Uses apt, dnf or pacman; Python 3.8 or newer | Recent Ubuntu or Debian |
| Processor | 64-bit dual-core | Quad-core |
| RAM | 2 GB | 4 GB or more |
| Free space | 500 MB | 1 GB |
| Browser | Any modern browser | Chrome or Chromium, for an app window |

## Windows
Download `AirTrafficDisplay.exe` from the
[latest release](https://github.com/landnado/Air-Traffic-Desktop-Display/releases/latest)
and run it. It opens in its own window; closing the window quits. You can switch
to your default browser under **Settings**. The program is
not code-signed, so Windows may warn you: choose **More info**, then **Run anyway**.
Keep it in a folder you can write to, such as Downloads, so it can update itself.

## Linux PC
Download `air-traffic-display-installer-linux.sh` from the latest release, then:

    bash ~/Downloads/air-traffic-display-installer-linux.sh

Open **Air Traffic Desktop Display** from your apps menu.

# Raspberry Pi

## What you need
- Raspberry Pi 3 or newer (see hardware requirements)
- Any HDMI monitor. It scales to the resolution, landscape or portrait
- Raspberry Pi OS (64-bit) **with desktop**, and an internet connection

## Install
**Easiest:** download the installer (`air-traffic-display-installer-v1.2.sh` or newer) from the
[latest release](https://github.com/landnado/Air-Traffic-Desktop-Display/releases/latest),
then on the Pi run:

    bash ~/Downloads/air-traffic-display-installer-v1.2.sh
    sudo reboot

**Or by hand:** open a terminal on the Pi (or connect with SSH) and run:

    sudo apt-get install -y git
    git clone https://github.com/landnado/Air-Traffic-Desktop-Display.git ~/flightdisplay
    cd ~/flightdisplay
    bash install.sh
    sudo reboot

The display starts by itself after the reboot. Tap **Settings** to choose your
airport or address, time zone and everything else.

## Update
Tap **Settings**, then **Check for updates**, on any device. It installs the newest
release made for that device. If an update on a Pi says it needs the installer,
also run `cd ~/flightdisplay && bash install.sh`.

## Troubleshooting
- Logs: `journalctl -u flightdisplay -n 50`
- Leave full screen: Alt+F4 with a keyboard

## Touchscreen and display mode
With a touchscreen, mouse or keyboard connected, everything is controlled on the
screen. With none of them, a QR code appears so you can change settings from a
phone on the same network. Display mode has no password, so anyone on that
network can change display settings. Wi-Fi, restart, shut down and updates are
only available on the Pi itself.

On a PC, choose **Display** as the screen mode for the same QR code. Windows may
ask to allow network access; phones need it.

## Data sources and credits
Each service has its own terms; the license below covers only this code.
- Flight data (personal, non-commercial use): [adsb.fi](https://adsb.fi), backup [adsb.lol](https://adsb.lol)
- Photos: planespotters.net. Routes: adsbdb.com. Weather: aviationweather.gov
- Radar: Iowa Environmental Mesonet. Airspace and sectional charts: FAA
- Airports: OurAirports. Maps: OpenStreetMap, Esri
- Map library: Leaflet 1.9.4 (license in `static/leaflet`)

## License
GNU General Public License v3.0. See [LICENSE](LICENSE).
