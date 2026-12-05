"""XDG / install paths and shared constants."""
from __future__ import annotations

from pathlib import Path

from . import branding as B
from . import detect as D

VERSION = "1.0.0"
COLORS_URL = (
    "https://raw.githubusercontent.com/mattdesl/"
    "dictionary-of-colour-combinations/master/colors.json"
)
TERMINAL_TARGETS = list(D.TERMINALS)
EDITOR_TARGETS = list(D.EDITORS)
TARGETS = TERMINAL_TARGETS + EDITOR_TARGETS + [
    "wallpaper", "gtk", "shell", "accent", "icons", "telegram",
]
OPT_IN_TARGETS = ("icons",)
DESKTOP_TARGETS = [t for t in TARGETS if t not in ("icons", "telegram")]
PACKAGE_DIR = Path(__file__).resolve().parent
SCRIPT_DIR = PACKAGE_DIR.parent  # repo root or $XDG_DATA_HOME/mordant/app
EXT_ID = B.EXT_ID
EXT_CAP = 20
HISTORY_CAP = 60
GNOME_ACCENTS = {
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a",
    "yellow": "#c88800", "orange": "#ed5b00", "red": "#e62d42",
    "pink": "#d56199", "purple": "#9141ac", "slate": "#6f8396",
}


def home():
    return D.home()


def data_dir():
    return D.xdg_data_home() / B.APP_NAME


def log(msg=""):
    print(msg, flush=True)


def tilde(path):
    import os
    path = str(path)
    h = str(home())
    return "~" + path[len(h):] if path.startswith(h + os.sep) else path
