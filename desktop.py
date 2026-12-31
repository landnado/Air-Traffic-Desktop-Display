#!/usr/bin/env python3
"""Air Traffic Desktop Display as an app on a Windows or Linux PC."""
import os, shutil, subprocess, sys, threading, time, urllib.request, webbrowser

FROZEN = getattr(sys, "frozen", False)
NAME = "Air Traffic Desktop Display"

if FROZEN and sys.stdout is None:  # no console: keep messages in a log file
    folder = os.environ.get("DATA_DIR") or os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "AirTrafficDisplay")
    os.makedirs(folder, exist_ok=True)
    sys.stdout = sys.stderr = open(os.path.join(folder, "log.txt"), "w", encoding="utf-8", buffering=1)

import server as app

URL = f"http://127.0.0.1:{app.PORT}/"
AIRPORT_LIST = "https://davidmegginson.github.io/ourairports-data/airports.csv"
current = None  # the running server

def find_browser():
    """Edge or a Chrome-family browser, which can show a page as a plain window."""
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for part in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in filter(None, roots):
                if os.path.isfile(os.path.join(root, part)):
                    return os.path.join(root, part)
        return None
    names = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
             "microsoft-edge", "brave-browser")
    return next(filter(None, map(shutil.which, names)), None)

def open_window():
    browser = os.environ.get("BROWSER_PATH") or find_browser()
    if not browser:
        webbrowser.open(URL)
        return
    profile = os.path.join(app.DATA, "browser")
    if browser.startswith("/snap/"):  # snaps can only write to their own folder
        profile = os.path.expanduser("~/snap/chromium/common/air-traffic-display")
    args = [browser, f"--app={URL}", f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--window-size=1280,800"]
    if app.load()["fullscreen"]:
        args.append("--start-fullscreen")
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def running():
    """Is a copy of this app already answering?"""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(URL + "api/version", timeout=2) as r:
            return b'"version"' in r.read()
    except OSError:
        return False

def get_airports():
    """The airport list, so codes such as KDAB can be searched. Refreshed monthly."""
    try:
        if time.time() - os.path.getmtime(app.AIRPORTS) < 30 * 86400:
            return
    except OSError:
        pass
    try:
        req = urllib.request.Request(AIRPORT_LIST, headers={"User-Agent": app.AGENT})
        with urllib.request.urlopen(req, timeout=60) as r, open(app.AIRPORTS + ".tmp", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(app.AIRPORTS + ".tmp", app.AIRPORTS)
    except OSError as e:
        print("airport list:", e)

def watch():
    """Quit when the window has been closed."""
    tick = time.monotonic()
    while True:
        time.sleep(1)
        now, server = time.monotonic(), current
        slept, tick = now - tick > 30, now
        if slept and server.last_seen:  # the PC was asleep: start counting again
            server.seen()
        elif server.left and now - server.left > 8:
            server.stop()
        elif server.last_seen and now - server.last_seen > 600:
            server.stop()

def started(server):
    global current
    current = server

def fail(message):
    print(message)
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, NAME, 0x10)
    sys.exit(1)

def relaunch():
    """Start the newly installed version. The open window reloads itself."""
    if app.PLATFORM == "windows":
        # Without this the new copy would reuse this one's temporary files.
        subprocess.Popen([sys.executable, "--updated"], close_fds=True,
                         env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    else:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "--updated"])

def main():
    updated = "--updated" in sys.argv
    window = not updated and "--no-window" not in sys.argv
    if not updated and running():
        if window:
            open_window()
        return
    if FROZEN:
        try:
            os.remove(sys.executable + ".old")  # left by the last update
        except OSError:
            pass
    threading.Thread(target=get_airports, daemon=True).start()
    opened = []
    def ready(server):
        started(server)
        if not opened:  # not again when only the listening address changes
            opened.append(True)
            if window:
                open_window()
            elif updated:
                server.seen()
            threading.Thread(target=watch, daemon=True).start()
    for attempt in range(30):  # after an update the old copy may still be closing
        try:
            server = app.serve(ready)
            break
        except OSError as e:
            if not updated or attempt == 29:
                fail(f"Could not start: port {app.PORT} is in use or blocked.\n\n{e}")
            time.sleep(1)
    if server.restarting:
        relaunch()

if __name__ == "__main__":
    main()
