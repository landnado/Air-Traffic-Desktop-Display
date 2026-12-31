#!/usr/bin/env python3
"""Adds a labwc shortcut (Alt+Win+H) that moves the pointer to the
bottom-right corner and hides it. Safe to run more than once."""
import os, re

path = os.path.expanduser("~/.config/labwc/rc.xml")
BIND = """  <keybind key="A-W-h">
    <action name="WarpCursor" to="output" x="-1" y="-1"/>
    <action name="HideCursor"/>
  </keybind>
"""
try:
    with open(path) as f:
        xml = f.read()
except FileNotFoundError:
    xml = '<?xml version="1.0"?>\n<openbox_config xmlns="http://openbox.org/3.4/rc">\n</openbox_config>\n'

before = xml
# Pinch zoom needs real multitouch; Raspberry Pi OS defaults to imitating a mouse.
try:
    with open("/etc/xdg/labwc/rc.xml") as f:
        system = f.read()
except OSError:
    system = ""
touch = [t for t in re.findall(r"<touch\b[^>]*/>", system) if t.replace('"yes"', '"no"') not in xml]
if "<touch" not in xml:
    touch = touch or ['<touch mouseEmulation="no"/>']
    xml = re.sub(r"<(openbox_config|labwc_config)([^>]*?)/>\s*$", r"<\1\2>\n</\1>\n", xml)
    lines = "".join("  " + t.replace('"yes"', '"no"') + "\n" for t in touch)
    xml = re.sub(r"</(openbox_config|labwc_config)>", lambda m: lines + m.group(0), xml)
xml = xml.replace('mouseEmulation="yes"', 'mouseEmulation="no"')

if 'key="A-W-h"' not in xml:
    xml = re.sub(r"<keyboard\s*/>", "<keyboard></keyboard>", xml)
    xml = re.sub(r"<(openbox_config|labwc_config)([^>]*?)/>\s*$", r"<\1\2>\n</\1>\n", xml)
    if "</keyboard>" in xml:
        xml = xml.replace("</keyboard>", BIND + "</keyboard>", 1)
    else:
        new, count = re.subn(r"</(openbox_config|labwc_config)>",
                             lambda m: "<keyboard>\n  <default/>\n" + BIND + "</keyboard>\n" + m.group(0), xml)
        if not count:
            raise SystemExit(f"Could not edit {path}; send its contents for help.")
        xml = new

if xml != before or not os.path.exists(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(xml)
