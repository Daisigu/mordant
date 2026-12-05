"""Palette roles, Deep Slate reference, validation."""
from __future__ import annotations

from .. import branding as B
from ..color import contrast, delta_e

# --------------------------------------------------------------- palette
ROLES = ["bg0", "bg2", "bg", "bg3", "raise1", "raise2", "slate", "plum", "mineral",
         "fg", "fg2", "cursor", "yellow", "red", "coral", "green", "cobalt", "blue",
         "salvia", "magenta", "laelia", "cyan", "calamine", "white",
         "accent", "accent_light", "accent_hover", "accent_dark", "accent_dark2"]

FAMILIES = {   # ansi family -> (hue centre, half-width)
    "red": (0, 22), "yellow": (46, 20), "green": (130, 40),
    "cyan": (186, 20), "blue": (222, 34), "magenta": (308, 42),
}

DEEP_SLATE = {
    "bg0": "#0b221f", "bg2": "#0e2724", "bg": "#112f2c", "bg3": "#163b37",
    "raise1": "#1c4440", "raise2": "#2a524d", "slate": "#34454c", "plum": "#70727c",
    "mineral": "#a2b0ad", "fg": "#f5ecc2", "fg2": "#e9dfb4", "cursor": "#fdbf68",
    "yellow": "#e2b540", "red": "#da525d", "coral": "#f58e84", "green": "#489b6e",
    "cobalt": "#96d1aa", "blue": "#5a82b3", "salvia": "#97acc8", "magenta": "#a36aa5",
    "laelia": "#ca92a8", "cyan": "#099197", "calamine": "#78cdd0", "white": "#b6bfc1",
    "accent": "#099197", "accent_light": "#78cdd0", "accent_hover": "#0aa3a9",
    "accent_dark": "#087f84", "accent_dark2": "#087c81",
}
DEEP_SLATE_NAMES = {
    "bg": "Deep Slate Green", "slate": "Slate Color", "plum": "Deep Violet / Plumbeous",
    "mineral": "Mineral Gray", "fg": "Sulpher Yellow", "cursor": "Cream Yellow",
    "yellow": "Yellow Ocher", "red": "Eugenia Red | B", "coral": "Coral Red",
    "green": "Green", "cobalt": "Cobalt Green", "blue": "Olympic Blue",
    "salvia": "Salvia Blue", "magenta": "Aconite Violet", "laelia": "Laelia Pink",
    "cyan": "Green Blue", "calamine": "Calamine BLue", "white": "Neutral Gray",
}


def deep_slate_palette():
    return {"slug": "deep-slate", "label": "Wada Deep Slate", "shell_dir": B.SHELL_PREFIX + "Deep-Slate",
            "combo": None, "combo_names": ["Deep Slate Green", "Sulpher Yellow", "Cream Yellow"],
            "seed": 0, "hex": dict(DEEP_SLATE), "names": dict(DEEP_SLATE_NAMES)}


def validate_palette(p):
    """Return list of contrast problems (empty = ok)."""
    h, bad = p["hex"], []

    def need(label, a, b, t):
        if contrast(a, b) < t:
            bad.append("%s %.2f<%.1f" % (label, contrast(a, b), t))
    need("fg/bg", h["fg"], h["bg"], 7)
    need("fg/bg3", h["fg"], h["bg3"], 7)
    need("accent/bg", h["accent"], h["bg"], 3)
    need("fg/accent", h["fg"], h["accent"], 3)
    need("accent_light/bg", h["accent_light"], h["bg"], 6)
    for r in ("red", "green", "yellow", "blue", "magenta", "cyan"):
        need(r + "/bg", h[r], h["bg"], 2.5)
    for r in ("coral", "cobalt", "cursor", "salvia", "laelia", "calamine"):
        need(r + "/bg", h[r], h["bg"], 5)
    need("plum/bg", h["plum"], h["bg"], 3)
    need("white/bg", h["white"], h["bg"], 7)
    return bad


def too_similar(p, history):
    """Reject palettes close to the recent ones (bg or accent)."""
    for e in history[-5:]:
        if delta_e(p["hex"]["bg"], e["bg"]) < 10:
            return "bg close to " + e.get("slug", "?")
    for e in history[-3:]:
        if delta_e(p["hex"]["accent"], e["accent"]) < 35:
            return "accent close to " + e.get("slug", "?")
    return None
