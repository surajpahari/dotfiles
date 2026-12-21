#!/usr/bin/env python3
"""Window overview / switcher (like macOS Mission Control, in list form).

Lists every open window grouped by workspace, using wofi (same theme as the app
search). Type to filter, Enter to jump to that window. Run again to close.
Bound to: four-finger swipe up, Super+Tab.
"""
import html
import json
import subprocess
import sys

# opened while already open: close it (toggle)
if subprocess.run(["pkill", "-x", "wofi"]).returncode == 0:
    sys.exit(0)

ICONS = [            # (substring of window class, Nerd Font icon)
    ("kitty", "\ue795"), ("alacritty", "\ue795"), ("terminal", "\ue795"), ("ptyxis", "\ue795"),
    ("firefox", "\U000f0239"),
    ("nautilus", "\U000f024b"), ("files", "\U000f024b"),
]
DEFAULT_ICON = "\U000f05af"
VIM_ICON = "\ue7c5"


def hypr(*args):
    return json.loads(subprocess.run(["hyprctl", "-j", *args], capture_output=True, text=True).stdout)


def icon_for(cls, title):
    if "nvim" in title.lower() or "neovim" in title.lower():
        return VIM_ICON
    c = cls.lower()
    return next((i for key, i in ICONS if key in c), DEFAULT_ICON)


def pretty_class(cls):
    name = cls.split(".")[-1].split("_")[0]        # org.gnome.Nautilus -> Nautilus, firefox_firefox -> firefox
    return name[:1].upper() + name[1:]


# skip hidden special workspaces (special:K, special:magic); keep numbered AND lettered ones
clients = [c for c in hypr("clients")
           if c.get("mapped") and not c["workspace"]["name"].startswith("special:")]
if not clients:
    subprocess.run(["notify-send", "Windows", "No open windows"])
    sys.exit(0)

active = hypr("activewindow").get("address")
LETTERS = "ASDFG"   # MSI monitor workspaces, listed after the laptop's 1-5


def ws_label(ws):
    name = ws["name"]
    return f"{int(name):02d}" if name.isdigit() else name


def ws_order(ws):
    name = ws["name"]
    if name.isdigit():
        return (0, int(name))
    return (1, LETTERS.index(name) if name in LETTERS else len(LETTERS), name)


clients.sort(key=lambda c: (ws_order(c["workspace"]), c["at"][1], c["at"][0]))

lines, addresses = [], []
for c in clients:
    title = c["title"].strip() or pretty_class(c["class"])
    if len(title) > 60:
        title = title[:59] + "…"
    mark = "▸" if c["address"] == active else " "
    line = (f"<b>{html.escape(ws_label(c['workspace'])):>2}</b>  {mark} {icon_for(c['class'], c['title'])}  "
            f"<b>{html.escape(pretty_class(c['class']))}</b>  {html.escape(title)}")
    lines.append(line)
    addresses.append(c["address"])

choice = subprocess.run(
    ["wofi", "--dmenu", "--allow-markup", "--insensitive", "--prompt", "windows",
     "--width", "720", "--lines", str(min(len(lines), 10) + 1), "--cache-file", "/dev/null"],
    input="\n".join(lines), capture_output=True, text=True,
).stdout.rstrip("\n")

if choice in lines:
    subprocess.run(["hyprctl", "dispatch", "focuswindow", f"address:{addresses[lines.index(choice)]}"],
                   capture_output=True)
