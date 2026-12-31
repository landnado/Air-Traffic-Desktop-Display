#!/usr/bin/env python3
"""Flight display server. Python standard library only."""
import copy, csv, ctypes, hashlib, io, json, math, os, re, socket, subprocess, sys, threading, time
import urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FROZEN = getattr(sys, "frozen", False)  # running as the packaged Windows program
BASE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))

def detect_platform():
    """"pi" (runs the whole screen), "windows" or "linux" (an app in a window)."""
    forced = os.environ.get("FLIGHTDISPLAY_PLATFORM")
    if forced:
        return forced
    if os.name == "nt":
        return "windows"
    try:
        with open("/proc/device-tree/model", "rb") as f:
            if b"Raspberry Pi" in f.read():
                return "pi"
    except OSError:
        pass
    return "pi" if os.path.exists(os.path.join(BASE, "kiosk.sh")) else "linux"

PLATFORM = detect_platform()
PC = PLATFORM != "pi"
# Settings and downloads. The packaged program can't write inside itself.
DATA = os.environ.get("DATA_DIR") or (os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "AirTrafficDisplay") if FROZEN else BASE)
os.makedirs(DATA, exist_ok=True)
STATIC = os.path.join(BASE, "static")
CONFIG = os.path.join(DATA, "config.json")
AIRPORTS = os.path.join(DATA, "airports.csv")
PORT = int(os.environ.get("PORT", 8080))
with open(os.path.join(BASE, "release.json"), encoding="utf-8") as f:
    RELEASE = json.load(f)  # version number and what changed
AGENT = f"AirTrafficDesktopDisplay/{RELEASE['version']} (+https://github.com/landnado/Air-Traffic-Desktop-Display)"

DEFAULTS = {
    "location": {"name": "KDAB", "lat": 29.1799, "lon": -81.0581},
    "saved": [], "radius": 25, "style": "dark", "min_alt": 0, "max_alt": 60000,
    "show_ground": True, "labels": True, "feature": "nearest", "pinned": "",
    "cycle_seconds": 30, "icon_size": 24, "follow": "",
    "airports": True, "as_b": True, "as_c": True, "as_d": True, "as_e": False,
    "as_sua": False, "metar_mode": "simple", "metar_size": 20,
    "panel_theme": "dark", "radar": False, "radar_loop": False, "effects": "off",
    "screen_mode": "auto", "fullscreen": False, "open_in": "window", "timezone": "", "trails": "followed", "favorites": [],
    "emergency": True, "alert_7500": True, "alert_7600": True, "alert_7700": True,
}
lock = threading.Lock()
follow_lock = threading.Lock()
track = {}  # progress of the current followed flight
recent = {}  # hex -> (time, aircraft) from the latest area search
notice = {"text": "", "until": 0}
cache = {}
last_call = {}

def load():
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(CONFIG) as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg

def save(cfg):
    with open(CONFIG + ".tmp", "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(CONFIG + ".tmp", CONFIG)

def fetch(url, ttl, min_gap=1.1, timeout=10):
    """Cached GET returning parsed JSON, spaced out per host."""
    with lock:
        hit = cache.get(url)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        host = urllib.parse.urlparse(url).netloc
        slot = max(time.time(), last_call.get(host, 0) + min_gap)
        last_call[host] = slot
    time.sleep(max(0, slot - time.time()))
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    data = json.loads(body) if body.strip() else []  # empty reply: nothing found
    with lock:
        if len(cache) > 1000:
            cache.clear()
        cache[url] = (time.time(), data)
    return data

def number(v, lo, hi):
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("not a number")
    return min(hi, max(lo, v))

def apply(cfg, new):
    if new.get("restore_defaults"):
        # Keep what the user typed in: saved locations and favorite planes.
        keep = {k: cfg.get(k, []) for k in ("saved", "favorites")}
        cfg.clear()
        cfg.update(copy.deepcopy(DEFAULTS), **keep)
        return cfg
    if "location" in new:
        l = new["location"]
        cfg["location"] = {"name": str(l["name"])[:80],
                           "lat": number(l["lat"], -90, 90), "lon": number(l["lon"], -180, 180)}
    if "saved" in new:
        cfg["saved"] = [{"name": str(l["name"])[:80], "lat": number(l["lat"], -90, 90),
                         "lon": number(l["lon"], -180, 180)} for l in new["saved"][:20]]
    for key, lo, hi in (("radius", 1, 250), ("min_alt", 0, 60000), ("max_alt", 0, 60000),
                        ("cycle_seconds", 5, 3600), ("icon_size", 12, 64), ("metar_size", 14, 32)):
        if key in new:
            cfg[key] = number(new[key], lo, hi)
    for key, allowed in (("style", ("dark", "street", "satellite", "sectional")), ("feature", ("nearest", "cycle")),
                         ("metar_mode", ("simple", "raw")),
                         ("panel_theme", ("dark", "light")),
                         ("effects", ("off", "auto", "rain", "snow")),
                         ("trails", ("off", "followed", "all")),
                         ("screen_mode", ("auto", "touch", "display")),
                         ("open_in", ("window", "browser"))):
        if new.get(key) in allowed:
            cfg[key] = new[key]
    for key in ("show_ground", "labels", "airports", "as_b", "as_c", "as_d", "as_e", "as_sua", "radar", "radar_loop",
                "emergency", "alert_7500", "alert_7600", "alert_7700", "fullscreen"):
        if key in new:
            cfg[key] = bool(new[key])
    if "timezone" in new:
        zone = str(new["timezone"])
        if zone and not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}", zone):
            raise ValueError("unknown time zone")
        cfg["timezone"] = zone
    if "favorites" in new:
        tails = [str(v).strip().upper() for v in list(new["favorites"])[:30]]
        if any(v and not (len(v) <= 10 and v.replace("-", "").isalnum()) for v in tails):
            raise ValueError("tail number may use letters, numbers and dashes")
        cfg["favorites"] = [v for v in dict.fromkeys(tails) if v]
    if "pinned" in new:
        cfg["pinned"] = str(new["pinned"])[:8]
    if "follow" in new:
        reg = str(new["follow"]).strip().upper()
        # "#A1B2C3" is a plane tapped on the screen, followed by its hex address.
        tapped = re.fullmatch(r"#~?[0-9A-F]{6}", reg)
        if reg and not tapped and not (len(reg) <= 10 and reg.replace("-", "").isalnum()):
            raise ValueError("tail number may use letters, numbers and dashes")
        cfg["follow"] = reg
    return cfg

def find_place(q):
    q = q.strip()
    code = q.upper()
    if 3 <= len(code) <= 4 and code.isalnum() and os.path.exists(AIRPORTS):
        with open(AIRPORTS, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for field in ("icao_code", "ident", "gps_code", "iata_code", "local_code"):
            for a in rows:
                if a.get(field) == code:
                    return {"name": f"{code} {a['name']}", "lat": float(a["latitude_deg"]),
                            "lon": float(a["longitude_deg"])}
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": q, "format": "json", "limit": 1})
    hits = fetch(url, 3600)
    if not hits:
        return None
    return {"name": q[:80], "lat": float(hits[0]["lat"]), "lon": float(hits[0]["lon"])}

FEEDS = (
    ("adsb.fi", "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{dist}",
     "https://opendata.adsb.fi/api/v2/registration/{reg}",
     "https://opendata.adsb.fi/api/v2/hex/{hex}"),
    ("adsb.lol", "https://api.adsb.lol/v2/point/{lat}/{lon}/{dist}",
     "https://api.adsb.lol/v2/reg/{reg}",
     "https://api.adsb.lol/v2/hex/{hex}"),
)

def query(kind, **values):
    """Ask each feed in turn. kind 1 = around a point, 2 = by tail number, 3 = by hex address."""
    errors = []
    for feed in FEEDS:
        try:
            data = fetch(feed[kind].format(**values), 2.5)
            found = data.get("ac", data.get("aircraft"))
            if not isinstance(found, list):
                raise ValueError("unexpected reply")
            return found, feed[0]
        except Exception as e:
            errors.append(f"{feed[0]}: {e}")
    print("feeds failed:", "; ".join(errors))
    raise RuntimeError("; ".join(errors))

def landed(plane, now):
    """True once a flight that was seen airborne has finished.

    plane is the latest position report, or None when there is no signal."""
    if plane:
        on_ground = plane.get("alt_baro") == "ground"
        if not on_ground:
            track.update(airborne=True, ground_since=None)
        elif track.get("airborne") and plane.get("gs", 0) < 40:
            track["ground_since"] = track.get("ground_since") or now
        else:
            track["ground_since"] = None  # fast on the runway: maybe a touch-and-go
        track.update(seen=now, last=plane)
        # Two minutes slow on the ground counts as landed.
        return bool(track.get("ground_since")) and now - track["ground_since"] >= 120
    if not track.get("airborne"):
        return False
    last, gone = track["last"], now - track["seen"]
    alt = last.get("alt_baro")
    low = alt == "ground" or (isinstance(alt, (int, float)) and alt < 2500
                              and last.get("baro_rate", 0) <= 0)
    # Signal often drops near the ground; allow much longer if it was up high.
    return gone >= (300 if low else 1800)

def plane_name(reg, plane):
    """What to call a followed aircraft on screen."""
    if not reg.startswith("#"):
        return reg
    plane = plane or {}
    return (plane.get("flight") or "").strip() or plane.get("r") or reg[1:]

def follow_state(reg):
    """Returns (state, aircraft or None)."""
    backup = None
    if reg.startswith("#"):
        # If the lookup by hex fails, use the same plane from the area search.
        try:
            found, _ = query(3, hex=urllib.parse.quote(reg[1:].lower()))
        except RuntimeError:
            found = []
        seen, last = recent.get(reg[1:], (0, None))
        if time.time() - seen < 20:
            backup = last
    else:
        found, _ = query(2, reg=urllib.parse.quote(reg))
    now = time.time()
    plane = next((a for a in found if "lat" in a and a.get("seen_pos", 0) < 60), backup)
    with follow_lock:
        if track.get("reg") != reg:
            track.clear()
            track["reg"] = reg
        if landed(plane, now):
            with lock:
                cfg = load()
                if cfg["follow"] == reg:
                    cfg["follow"] = ""
                    save(cfg)
            name = plane_name(reg, plane or track.get("last"))
            track.clear()
            notice.update(text=f"{name} has landed", until=now + 60)
            return "landed", None
        if plane:
            return "tracking", plane
        if track.get("airborne"):
            return "lost", {k: v for k, v in track["last"].items() if k != "gs"}
        return "waiting", None

def aircraft():
    cfg = load()
    center, follow, plane = cfg["location"], None, None
    if cfg["follow"]:
        state, plane = follow_state(cfg["follow"])
        name = plane_name(cfg["follow"], plane or track.get("last"))
        follow = {"reg": cfg["follow"], "name": name, "state": state,
                  "hex": plane["hex"] if plane else ""}
        if plane:
            center = {"name": name, "lat": plane["lat"], "lon": plane["lon"]}
    else:
        with follow_lock:
            track.clear()
    found, source = query(1, lat=f"{center['lat']:.4f}", lon=f"{center['lon']:.4f}",
                          dist=math.ceil(cfg["radius"]))
    now = time.time()
    for a in found:
        if "lat" in a and a.get("seen_pos", 0) < 60:
            recent[str(a.get("hex", "")).upper()] = (now, a)
    for key in [k for k, (seen, _) in list(recent.items()) if now - seen > 60]:
        recent.pop(key, None)
    if plane:
        found = [a for a in found if a.get("hex") != plane["hex"]] + [plane]
    return {"ac": found, "source": source, "center": center, "follow": follow,
            "notice": notice["text"] if time.time() < notice["until"] else ""}

def distance_nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2 +
         math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 3440.065 * math.asin(min(1, math.sqrt(a)))

airport_rows = []

def all_airports():
    if not airport_rows and os.path.exists(AIRPORTS):
        with open(AIRPORTS, newline="", encoding="utf-8") as f:
            airport_rows.extend(csv.DictReader(f))
    return airport_rows

def airports(lat, lon, radius):
    """Airports to draw on the map. Small fields are dropped on wide views."""
    kinds = ["large_airport"]
    if radius <= 150: kinds.append("medium_airport")
    if radius <= 60: kinds.append("small_airport")
    out = []
    for a in all_airports():
        if a.get("type") not in kinds:
            continue
        alat, alon = float(a["latitude_deg"]), float(a["longitude_deg"])
        if abs(alat - lat) * 60 > radius * 1.5:
            continue  # quick reject
        d = distance_nm(lat, lon, alat, alon)
        if d <= radius * 1.5:
            out.append({"id": a.get("icao_code") or a.get("gps_code") or a.get("local_code") or a["ident"],
                        "lat": alat, "lon": alon, "kind": a["type"].split("_")[0], "nm": d})
    return sorted(out, key=lambda a: a["nm"])[:250]

FAA = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services/"

def bounds(lat, lon, radius):
    dlat = radius / 60
    dlon = dlat / max(0.1, math.cos(math.radians(lat)))
    return (math.floor((lon - dlon) * 4) / 4, math.floor((lat - dlat) * 4) / 4,
            math.ceil((lon + dlon) * 4) / 4, math.ceil((lat + dlat) * 4) / 4)

def arcgis(layer, where, fields, lat, lon, radius):
    url = FAA + layer + "/FeatureServer/0/query?" + urllib.parse.urlencode({
        "where": where, "outFields": fields, "f": "geojson", "outSR": 4326, "inSR": 4326,
        "geometry": ",".join(str(v) for v in bounds(lat, lon, radius)),
        "geometryType": "esriGeometryEnvelope", "spatialRel": "esriSpatialRelIntersects",
        "maxAllowableOffset": round(max(0.0005, radius / 60000), 5), "geometryPrecision": 4})
    data = fetch(url, 86400, timeout=25)
    if "features" not in data:
        raise ValueError(str(data.get("error", "unexpected reply"))[:200])
    return data["features"]

def airspace(lat, lon, radius, wanted):
    out, errors = [], []
    classes = [c for c in "BCDE" if c.lower() in wanted]
    jobs = []
    if classes:
        where = "CLASS IN (" + ",".join(f"'{c}'" for c in classes if c != "E") + ")" if classes != ["E"] else "1=0"
        if "E" in classes:  # only Class E that starts at the surface or 700/1200 ft
            where += " OR LOCAL_TYPE IN ('CLASS_E2','CLASS_E3','CLASS_E4','CLASS_E5')"
        jobs.append(("Class_Airspace", where, "NAME,CLASS,LOCAL_TYPE"))
    if "s" in wanted:
        jobs.append(("Special_Use_Airspace", "1=1", "NAME,TYPE_CODE"))
    for layer, where, fields in jobs:
        try:
            for f in arcgis(layer, where, fields, lat, lon, radius):
                p = f.get("properties", {})
                if layer == "Special_Use_Airspace":
                    kind = "R" if p.get("TYPE_CODE") in ("R", "P") else "SUA"
                elif str(p.get("LOCAL_TYPE", "")).startswith("CLASS_E"):
                    kind = "E"
                else:
                    kind = p.get("CLASS")
                out.append({"type": "Feature", "geometry": f.get("geometry"),
                            "properties": {"kind": kind}})
        except Exception as e:
            print("airspace:", layer, e)
            errors.append(layer)
    return {"features": out, "errors": errors}

COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]
COVER = {"FEW": "A few clouds", "SCT": "Scattered clouds", "BKN": "Mostly cloudy",
         "OVC": "Overcast", "OVX": "Sky hidden"}
WEATHER = {"RA": "rain", "SN": "snow", "DZ": "drizzle", "FG": "fog", "BR": "mist",
           "HZ": "haze", "FU": "smoke", "GR": "hail", "GS": "small hail", "PL": "ice pellets",
           "SG": "snow grains", "UP": "unknown precipitation", "DU": "dust", "SA": "sand",
           "SQ": "squalls", "FC": "funnel cloud", "IC": "ice crystals", "VA": "volcanic ash"}
MODS = {"MI": "shallow", "BC": "patchy", "PR": "partial", "DR": "drifting", "BL": "blowing",
        "SH": "showers of", "FZ": "freezing"}
RATING = {"VFR": "Good", "MVFR": "Fair", "IFR": "Poor", "LIFR": "Very poor"}

def weather_words(text):
    """Turns codes such as '-SHRA BR' into words."""
    out = []
    for code in (text or "").split():
        words, rest = [], code
        if rest[0] in "+-":
            words.append("light" if rest[0] == "-" else "heavy")
            rest = rest[1:]
        near = rest.startswith("VC")
        rest = rest[2:] if near else rest
        storm = rest.startswith("TS")
        rest = rest[2:] if storm else rest
        if storm:
            words.append("thunderstorm" + (" with" if rest else ""))
        for i in range(0, len(rest), 2):
            part = rest[i:i + 2]
            words.append(MODS.get(part) or WEATHER.get(part) or part)
        phrase = " ".join(words).replace("showers of", "showers of" if len(rest) > 2 else "showers")
        out.append((phrase + (" nearby" if near else "")).capitalize())
    return ", ".join(out)

def plain(m):
    lines = []
    wx = weather_words(m.get("wxString"))
    if wx:
        lines.append(wx)
    speed, direction, gust = m.get("wspd"), m.get("wdir"), m.get("wgst")
    if speed is not None:
        if speed == 0:
            wind = "Calm"
        else:
            where = ""
            if isinstance(direction, (int, float)) and direction > 0:
                where = f"from the {COMPASS[int((direction + 22.5) // 45) % 8]} "
            elif direction == "VRB":
                where = "changing direction, "
            wind = f"{where}{round(speed * 1.15078)} mph".capitalize()
            if gust:
                wind += f", gusting to {round(gust * 1.15078)} mph"
        lines.append("Wind: " + wind)
    vis = m.get("visib")
    if vis not in (None, ""):
        text = str(vis)
        more = text.endswith("+")
        lines.append(f"Visibility: {text.rstrip('+')}{' or more' if more else ''} miles")
    clouds = [f"{COVER[c['cover']]} at {int(c['base']):,} ft" for c in m.get("clouds") or []
              if c.get("cover") in COVER and c.get("base") is not None]
    if clouds:
        lines.append("Sky: " + ", ".join(clouds).capitalize())
    elif re.search(r"\b(CLR|SKC|CAVOK)\b", m.get("rawOb", "")):
        lines.append("Sky: Clear")
    f = lambda c: round(c * 9 / 5 + 32)
    if m.get("temp") is not None:
        text = f"Temperature: {f(m['temp'])}\u00b0F"
        if m.get("dewp") is not None:
            text += f" (dew point {f(m['dewp'])}\u00b0F)"
        lines.append(text)
    if m.get("altim"):
        lines.append(f"Pressure: {m['altim'] * 0.02953:.2f} inHg")
    return lines

def metars(lat, lon, radius):
    """Latest METAR for each reporting airport within the radius, nearest first."""
    dlat = radius / 60
    dlon = dlat / max(0.1, math.cos(math.radians(lat)))
    # Rounded so that a moving (followed) center can still use the cache.
    box = (math.floor((lat - dlat) * 2) / 2, math.floor((lon - dlon) * 2) / 2,
           math.ceil((lat + dlat) * 2) / 2, math.ceil((lon + dlon) * 2) / 2)
    url = ("https://aviationweather.gov/api/data/metar?format=json&bbox=" +
           ",".join(str(v) for v in box))
    out = []
    for m in fetch(url, 300):
        try:
            d = distance_nm(lat, lon, float(m["lat"]), float(m["lon"]))
            if d <= radius:
                out.append({"id": m["icaoId"], "raw": m["rawOb"],
                            "cat": m.get("fltCat") or "", "nm": round(d, 1),
                            "name": str(m.get("name") or "").split(",")[0],
                            "rating": RATING.get(m.get("fltCat"), ""),
                            "lines": plain(m), "time": m.get("obsTime")})
        except (KeyError, TypeError, ValueError, IndexError):
            pass
    return sorted(out, key=lambda m: m["nm"])[:40]

# Wi-Fi setup, through NetworkManager's command line tool.
wifi_lock = threading.Lock()

def nmcli(*args, timeout=20):
    try:
        return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        # The default message would repeat the command, password included.
        raise RuntimeError("Wi-Fi took too long to answer") from None

def fields(line):
    """Split one line of nmcli's terse output, where ':' inside a value is escaped."""
    return [re.sub(r"\\(.)", r"\1", f) for f in re.split(r"(?<!\\):", line)]

def wifi_list():
    r = nmcli("-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", "yes")
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "could not scan for Wi-Fi")
    found, current = {}, ""
    for line in r.stdout.splitlines():
        parts = fields(line)
        if len(parts) != 4 or not parts[3]:
            continue
        used, signal, security, ssid = parts
        if used == "*":
            current = ssid
        best = found.get(ssid)
        if not best or int(signal or 0) > best["signal"]:
            found[ssid] = {"ssid": ssid, "signal": int(signal or 0), "locked": security not in ("", "--")}
    return {"current": current, "networks": sorted(found.values(), key=lambda n: -n["signal"])}

def saved_connections():
    """Names of saved connections, mapped to whether each is in use."""
    r = nmcli("-t", "-f", "NAME,TYPE,ACTIVE", "connection", "show")
    rows = (fields(line) for line in r.stdout.splitlines())
    return {row[0]: row[2] == "yes" for row in rows if len(row) == 3 and "wireless" in row[1]}

def wifi_connect(ssid, password):
    if not 0 < len(ssid.encode()) <= 32 or "\0" in ssid:
        raise ValueError("enter the network name")
    if password and not 8 <= len(password) <= 64:
        raise ValueError("Wi-Fi passwords are 8 to 64 characters")
    if not wifi_lock.acquire(blocking=False):
        raise ValueError("already connecting")
    try:
        before = saved_connections()
        listed = any(n["ssid"] == ssid for n in wifi_list()["networks"])
        args = ["-w", "30", "device", "wifi", "connect", ssid]
        if password:
            args += ["password", password]
        if not listed:
            args += ["hidden", "yes"]
        r = nmcli(*args, timeout=45)
        if r.returncode == 0:
            return {"connected": ssid}
        # Don't keep a half-made entry, and go back to the old network.
        if ssid not in before and ssid in saved_connections():
            nmcli("connection", "delete", "id", ssid)
        for name, active in before.items():
            if active:
                nmcli("-w", "20", "connection", "up", "id", name, timeout=30)
        why = r.stderr.strip()
        if "ecrets" in why or "802-11-wireless-security" in why:
            why = "check the password"
        elif "not authorized" in why.lower() or "privileges" in why.lower():
            why = "permission missing: run ./install.sh again"
        raise RuntimeError(why or "could not connect")
    finally:
        wifi_lock.release()

# Touchscreen or display mode, from what is plugged in.
INPUTS = os.environ.get("INPUT_DEVICES", "/proc/bus/input/devices")
LONG_DIGITS = 2 * ctypes.sizeof(ctypes.c_long)  # width of each word in the key bitmap

def bitmap(words):
    return int("".join(w.zfill(LONG_DIGITS) for w in words.split()) or "0", 16)

def input_devices():
    """Which kinds of input are connected: touchscreen, mouse, keyboard."""
    with open(INPUTS) as f:
        blocks = f.read().split("\n\n")
    found = {"touch": False, "mouse": False, "keyboard": False}
    for block in blocks:
        name = re.search(r'N: Name="(.*)"', block)
        if not name or re.search(r"hdmi|cec", name.group(1), re.I):
            continue  # the HDMI ports report themselves as remote controls
        bits = {key: bitmap(value) for key, value in re.findall(r"B: (\w+)=([0-9a-f ]+)", block)}
        if bits.get("PROP", 0) & 2 and bits.get("ABS"):  # "direct": you touch the picture
            found["touch"] = True
        if bits.get("REL", 0) & 3 == 3 and re.search(r"Handlers=.*\bmouse\d", block):
            found["mouse"] = True
        keys = bits.get("KEY", 0)
        if keys >> 30 & 1 and keys >> 44 & 1:  # has the letters A and Z
            found["keyboard"] = True
    return found

def screen(cfg):
    """("touch" or "display", whether to show a mouse pointer)."""
    if PC:  # a PC always has something to click with, so only the setting counts
        return ("display", False) if cfg["screen_mode"] == "display" else ("touch", True)
    try:
        found = input_devices()
    except OSError:
        return "touch", False
    pointer = found["mouse"] and not found["touch"]
    plugged = found["mouse"] or found["keyboard"]
    if cfg["screen_mode"] == "touch":
        return "touch", pointer
    # A mouse or keyboard brings the buttons back even if display mode was forced.
    if plugged or (found["touch"] and cfg["screen_mode"] == "auto"):
        return "touch", pointer
    return "display", False

def settings_url():
    """The address a phone on the same network can open, or "" when offline."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # picks the outgoing address; sends nothing
            ip = s.getsockname()[0]
        except OSError:
            return ""
    return "" if ip.startswith("127.") else f"http://{ip}:{PORT}/settings"

def qr_svg():
    url = settings_url()
    if not url:
        raise RuntimeError("no network")
    try:
        import segno  # bundled with the Windows program
    except ImportError:
        pass
    else:
        out = io.BytesIO()
        segno.make(url).save(out, kind="svg", scale=4, border=2)
        return out.getvalue()
    return subprocess.run(["qrencode", "-t", "SVG", "-o", "-", url], capture_output=True,
                          check=True, timeout=10).stdout

def public(cfg):
    """The settings as sent to the screen, with facts about this computer added."""
    mode, pointer = screen(cfg)
    return {**cfg, "version": RELEASE["version"], "platform": PLATFORM, "mode": mode, "mouse": pointer,
            "url": settings_url() if mode == "display" else ""}

# A phone may only reach these, and only in display mode. Wi-Fi, power and
# updates stay on the Pi itself.
REMOTE_GET = ("/settings", "/api/config", "/api/aircraft", "/api/find")
REMOTE_POST = ("/api/config",)

# Updates: every kind of install follows the newest release on GitHub.
RELEASES = os.environ.get("UPDATE_API") or \
    "https://api.github.com/repos/landnado/Air-Traffic-Desktop-Display/releases/latest"
WINDOWS_ASSET = "AirTrafficDisplay.exe"
update_lock = threading.Lock()

def git(*args):
    try:
        r = subprocess.run(["git", "-C", BASE, *args], capture_output=True, text=True,
                           timeout=60, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        raise RuntimeError("the update server took too long") from None
    if r.returncode:
        raise RuntimeError((r.stderr.strip().splitlines() or ["git failed"])[-1])
    return r.stdout.strip()

def version_tuple(v):
    return tuple(int(n) for n in str(v).split("."))

def latest_release():
    req = urllib.request.Request(RELEASES, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            release = json.load(r)
        tag = str(release["tag_name"])
        if not re.fullmatch(r"v\d+(\.\d+)*", tag):
            raise RuntimeError(f"unexpected release name {tag[:20]}")
        return tag, release.get("assets") or []
    except (OSError, ValueError, KeyError) as e:
        raise RuntimeError(f"could not reach GitHub ({getattr(e, 'code', None) or 'no connection'})") from None

def update(install):
    if PLATFORM == "windows" and not FROZEN:
        raise RuntimeError("download the Windows program from the Releases page")
    if PLATFORM != "windows" and not os.path.isdir(os.path.join(BASE, ".git")):
        raise RuntimeError("install with git clone (see the README) to get updates")
    if not update_lock.acquire(blocking=False):
        raise RuntimeError("already checking")
    try:
        tag, assets = latest_release()
        out = {"current": RELEASE["version"], "latest": tag[1:], "platform": PLATFORM,
               "available": version_tuple(tag[1:]) > version_tuple(RELEASE["version"]),
               "installer": False, "installed": False}
        if not out["available"]:
            return out
        if PLATFORM == "windows":
            asset = next((a for a in assets if a.get("name") == WINDOWS_ASSET), None)
            if not asset:
                raise RuntimeError(f"version {tag[1:]} has no Windows download yet, try again later")
            if install:
                swap_program(asset)
                out["installed"] = True
            return out
        git("fetch", "--quiet", "--force", "--tags", "origin")
        notes = json.loads(git("show", f"{tag}:release.json"))
        since = notes.get("installer_since", {}).get(PLATFORM)
        out["installer"] = bool(since) and version_tuple(RELEASE["version"]) < version_tuple(since)
        if install:
            before = git("rev-parse", "HEAD")
            git("merge", "--ff-only", tag)
            # Don't restart into a server that can't start.
            try:
                for name in ("server.py", "desktop.py"):
                    with open(os.path.join(BASE, name), encoding="utf-8") as f:
                        compile(f.read(), name, "exec")
            except SyntaxError:
                git("reset", "--keep", before)
                raise RuntimeError("the update was broken, so nothing changed") from None
            out["installed"] = True
        return out
    finally:
        update_lock.release()

def swap_program(asset):
    """Replace the Windows program with the downloaded one. It runs after a restart."""
    exe = sys.executable
    new, old = exe + ".new", exe + ".old"
    url = str(asset["browser_download_url"])
    if not url.startswith(os.environ.get("UPDATE_DOWNLOADS") or "https://github.com/landnado/"):
        raise RuntimeError("unexpected download address")
    try:
        digest = hashlib.sha256()
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=60) as r, open(new, "wb") as f:
            while block := r.read(1 << 20):
                digest.update(block)
                f.write(block)
        expected = str(asset.get("digest") or "")
        if os.path.getsize(new) != asset["size"] or (expected and expected != "sha256:" + digest.hexdigest()):
            raise RuntimeError("the download was damaged, so nothing changed")
        os.chmod(new, 0o755)
        # A running program can be renamed, but not overwritten.
        os.replace(exe, old)
        try:
            os.replace(new, exe)
        except OSError:
            os.replace(old, exe)
            raise
    except PermissionError:
        raise RuntimeError("move the program to a folder you can write to, such as Downloads") from None
    finally:
        if os.path.exists(new):
            os.remove(new)

def power(action):
    command = {"restart": "reboot", "shutdown": "poweroff"}.get(action)
    if not command:
        raise ValueError("unknown action")
    r = subprocess.run(["systemctl", command], capture_output=True, text=True, timeout=20)
    if r.returncode:
        raise RuntimeError("permission missing: run bash install.sh again")
    return {"ok": True}

def details(hexid, callsign):
    out = {"photo": None, "route": None}
    if hexid.isalnum():
        try:
            p = fetch(f"https://api.planespotters.net/pub/photos/hex/{hexid}", 3600)["photos"]
            if p:
                thumb = p[0].get("thumbnail_large") or p[0]["thumbnail"]
                out["photo"] = {"src": thumb["src"], "link": p[0]["link"],
                                "by": p[0]["photographer"]}
        except Exception as e:
            print("photo:", e)
    if callsign.isalnum():
        try:
            r = fetch(f"https://api.adsbdb.com/v0/callsign/{callsign}", 3600)
            fr = r["response"]["flightroute"]
            code = lambda a: a.get("iata_code") or a.get("icao_code")
            out["route"] = f"{code(fr['origin'])} \u2192 {code(fr['destination'])}"
        except Exception:
            pass  # no route on file
    return out

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def refused(self, path, allowed):
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return False
        if path in allowed and screen(load())[0] == "display":
            return False
        self.send(403, {"error": "not available from another device"})
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if self.refused(u.path, REMOTE_GET):
            return
        if self.client_address[0] == "127.0.0.1" and u.path == "/api/config":
            self.server.seen()
        q = dict(urllib.parse.parse_qsl(u.query))
        pages = {"/": "index.html", "/settings": "settings.html"}
        try:
            if u.path in pages:
                with open(os.path.join(STATIC, pages[u.path]), "rb") as f:
                    self.send(200, f.read(), "text/html; charset=utf-8")
            elif u.path == "/icon.png":
                with open(os.path.join(STATIC, "icon.png"), "rb") as f:
                    self.send(200, f.read(), "image/png")
            elif u.path.startswith("/icons/") and u.path.endswith(".png"):
                with open(os.path.join(STATIC, "icons", os.path.basename(u.path)), "rb") as f:
                    self.send(200, f.read(), "image/png")
            elif u.path.startswith("/leaflet/"):
                name = u.path[len("/leaflet/"):]
                if not re.fullmatch(r"(images/)?[\w-]+(\.[\w-]+)*\.(js|css|png)", name):
                    return self.send(404, {"error": "not found"})
                kind = {"js": "text/javascript", "css": "text/css", "png": "image/png"}[name.rsplit(".", 1)[1]]
                with open(os.path.join(STATIC, "leaflet", name), "rb") as f:
                    self.send(200, f.read(), kind)
            elif u.path == "/api/wifi" and not PC:
                self.send(200, wifi_list())
            elif u.path == "/qr.svg":
                try:
                    self.send(200, qr_svg(), "image/svg+xml")
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    self.send(503, {"error": str(e)})
            elif u.path == "/api/version":
                self.send(200, RELEASE)
            elif u.path == "/api/config":
                self.send(200, public(load()))
            elif u.path == "/api/aircraft":
                self.send(200, aircraft())
            elif u.path == "/api/metars":
                self.send(200, metars(number(q["lat"], -90, 90), number(q["lon"], -180, 180),
                                      number(q["radius"], 1, 250)))
            elif u.path in ("/api/airports", "/api/airspace"):
                where = (number(q["lat"], -90, 90), number(q["lon"], -180, 180),
                         number(q["radius"], 1, 250))
                if u.path == "/api/airports":
                    self.send(200, airports(*where))
                else:
                    self.send(200, airspace(*where, q.get("types", "")))
            elif u.path == "/api/details":
                self.send(200, details(q.get("hex", ""), q.get("callsign", "")))
            elif u.path == "/api/find":
                place = find_place(q.get("q", ""))
                self.send(200 if place else 404, place or {"error": "not found"})
            else:
                self.send(404, {"error": "not found"})
        except Exception as e:
            self.send(502, {"error": str(e)})

    def do_POST(self):
        if self.refused(self.path, REMOTE_POST):
            return
        # Requiring JSON stops other websites from silently posting here.
        allowed = ("/api/config", "/api/update") + (("/api/quit", "/api/bye", "/api/show") if PC else ("/api/wifi", "/api/power"))
        if self.path not in allowed or self.headers.get("Content-Type") != "application/json":
            return self.send(400, {"error": "bad request"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size < 20000:
                raise ValueError("bad size")
            new = json.loads(self.rfile.read(size))
            if self.path == "/api/show":  # the app was started a second time
                self.send(200, {"ok": True})
                return self.server.show()
            if self.path == "/api/quit":
                self.send(200, {"ok": True})
                return self.server.stop()
            if self.path == "/api/bye":  # the window is closing
                self.send(200, {"ok": True})
                return self.server.bye()
            if self.path == "/api/wifi":
                try:
                    return self.send(200, wifi_connect(str(new.get("ssid", "")), str(new.get("password", ""))))
                except (RuntimeError, OSError) as e:
                    return self.send(502, {"error": str(e)})
            if self.path == "/api/power":
                try:
                    return self.send(200, power(new.get("action")))
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                    return self.send(502, {"error": str(e)})
            if self.path == "/api/update":
                try:
                    result = update(new.get("action") == "install")
                except (RuntimeError, OSError, KeyError) as e:
                    return self.send(502, {"error": str(e)})
                self.send(200, result)
                if result["installed"]:
                    threading.Timer(1, self.server.restart).start()
                return
            with lock:
                cfg = apply(load(), new)
                save(cfg)
            self.send(200, public(cfg))
            self.server.settings_changed()
        except (ValueError, KeyError, TypeError) as e:
            self.send(400, {"error": str(e)})

def listen_address():
    # The Pi always listens so display mode works; refused() limits what others can
    # do. A PC only opens itself to the network while display mode is chosen.
    return "0.0.0.0" if not PC or screen(load())[0] == "display" else "127.0.0.1"

class Server(ThreadingHTTPServer):
    # On Windows, address reuse would let two copies share one port.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    again = False      # reopen on a new address
    stopping = False
    restarting = False
    last_seen = left = None
    show = staticmethod(lambda: None)  # set by desktop.py

    def seen(self):
        self.last_seen, self.left = time.monotonic(), None

    def bye(self):
        self.left = time.monotonic()

    def stop(self):
        self.stopping = True
        threading.Thread(target=self.shutdown, daemon=True).start()

    def restart(self):
        if not PC:
            os._exit(0)  # systemd starts the new version
        self.restarting = True
        self.stop()

    def settings_changed(self):
        if self.server_address[0] != listen_address():
            self.again = True
            threading.Thread(target=self.shutdown, daemon=True).start()

def serve(started=lambda server: None):
    """Run until stopped, reopening if the listening address changes."""
    while True:
        server = Server((listen_address(), PORT), Handler)
        started(server)
        server.serve_forever()
        server.server_close()
        if not server.again:
            return server

if __name__ == "__main__":
    serve()
