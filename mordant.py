#!/usr/bin/env python3
"""mordant: fixes colour on your whole GNOME desktop.

One palette -- a Sanzo Wada combination or an algorithm run on one main colour -- becomes
terminal, editor, wallpaper, GTK3/GTK4, GNOME Shell, accent, icon and Telegram themes.
Python 3 stdlib only; Pillow is optional (PNG wallpapers, tinted bitmap icons).
Names, prefixes and ids live in branding.py; environment probing lives in detect.py.
"""
import argparse
import colorsys
import datetime
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import branding as B   # noqa: E402
import detect as D     # noqa: E402

VERSION = "2.0"
COLORS_URL = ("https://raw.githubusercontent.com/mattdesl/"
              "dictionary-of-colour-combinations/master/colors.json")
TERMINAL_TARGETS = list(D.TERMINALS)             # alacritty, kitty, foot, gnome-terminal
EDITOR_TARGETS = list(D.EDITORS)                 # cursor, code, vscodium, code-oss, code-insiders, windsurf
TARGETS = TERMINAL_TARGETS + EDITOR_TARGETS + ["wallpaper", "gtk", "shell", "accent", "icons", "telegram"]
OPT_IN_TARGETS = ("icons",)      # not part of a plain run: --icons, --only icons, [icons] enabled = true
DESKTOP_TARGETS = [t for t in TARGETS if t not in ("icons", "telegram")]
SCRIPT_DIR = Path(__file__).resolve().parent
EXT_ID = B.EXT_ID
EXT_CAP = 20          # themes kept inside the generic editor extension
HISTORY_CAP = 60
GNOME_ACCENTS = {     # libadwaita named accents
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a",
    "yellow": "#c88800", "orange": "#ed5b00", "red": "#e62d42",
    "pink": "#d56199", "purple": "#9141ac", "slate": "#6f8396",
}


# ----------------------------------------------------------------- paths
def home():
    return D.home()


def data_dir():
    return D.xdg_data_home() / B.APP_NAME


def log(msg=""):
    print(msg, flush=True)


# ------------------------------------------------------------ colour math
def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(h):
    r, g, b = (_lin(c) for c in hex2rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def lab(h):
    r, g, b = (_lin(c) for c in hex2rgb(h))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a, b):
    return math.dist(lab(a), lab(b))


def chroma(h):
    _, a, b = lab(h)
    return math.hypot(a, b)


def hsl(h):
    r, g, b = (c / 255 for c in hex2rgb(h))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return hh * 360.0, ss, ll


def from_hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, max(0, min(1, l)), max(0, min(1, s)))
    return rgb2hex((r * 255, g * 255, b * 255))


def hue_dist(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def shade(h, dl=0.0, sm=1.0):
    hh, s, l = hsl(h)
    return from_hsl(hh, min(1.0, s * sm), l + dl)


def mix(a, b, t):
    ra, rb = hex2rgb(a), hex2rgb(b)
    return rgb2hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def nearest_accent_name(h):
    return min(GNOME_ACCENTS, key=lambda n: delta_e(h, GNOME_ACCENTS[n]))


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ------------------------------------------------------------------ data
def load_colors():
    cache = data_dir() / "colors.json"
    for p in (cache, SCRIPT_DIR / "data/colors.json"):
        if p.exists():
            return json.loads(p.read_text())
    log("downloading Wada colour data ...")
    with urllib.request.urlopen(COLORS_URL, timeout=30) as r:
        raw = r.read()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(raw)
    return json.loads(raw)


def build_combos(colors):
    combos = {}
    for c in colors:
        for n in c["combinations"]:
            combos.setdefault(n, []).append({"name": c["name"], "hex": c["hex"].lower()})
    return dict(sorted(combos.items()))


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


class Chooser:
    """Picks Wada colours for roles under contrast constraints."""

    def __init__(self, allc, combo_hex, rng):
        self.allc = [{"name": c["name"], "hex": c["hex"].lower()} for c in allc]
        self.combo_hex = set(combo_hex)
        self.rng = rng

    def pick(self, bg, pred, score):
        cands = [c for c in self.allc if pred(c["hex"])]
        if not cands:
            return None
        return min(cands, key=lambda c: score(c["hex"]) + self.rng.uniform(0, 4)
                   - (9 if c["hex"] in self.combo_hex else 0))


def _family_ok(h, fam, cmin=22):
    centre, half = FAMILIES[fam]
    hh, s, _ = hsl(h)
    return hue_dist(hh, centre) <= half and chroma(h) >= cmin and s >= 0.12


def derive_palette(combo_no, combo_colors, allc, seed):
    rng = random.Random(seed)
    names, hx = {}, {}
    combo_hex = [c["hex"] for c in combo_colors]
    # --- base hue
    darkest = min(combo_colors, key=lambda c: lab(c["hex"])[0])
    base = darkest if chroma(darkest["hex"]) >= 12 else max(combo_colors, key=lambda c: chroma(c["hex"]))
    bh, bs, _ = hsl(base["hex"])
    bs = 0.12 if chroma(base["hex"]) < 8 else max(0.22, min(0.55, bs))
    bg = from_hsl(bh, bs, 0.125)
    hx["bg"] = bg
    names["bg"] = base["name"]
    hx["bg0"] = shade(bg, -0.037, 1.09)
    hx["bg2"] = shade(bg, -0.021, 1.0)
    hx["bg3"] = shade(bg, 0.034, 0.975)
    hx["raise1"] = shade(bg, 0.063, 0.89)
    hx["raise2"] = shade(bg, 0.118, 0.69)
    ch = Chooser(allc, combo_hex, rng)
    tone_l = rng.uniform(-8, 8)       # per-palette taste: lighter/darker, muted/vivid, warm/cool drift
    tone_c = rng.uniform(22, 62)
    drift = rng.uniform(-14, 14)

    def put(role, found, fallback):
        if found:
            hx[role], names[role] = found["hex"], found["name"]
        else:
            hx[role], names[role] = fallback, "derived"

    # --- foreground: light warm Wada colour, >= 7:1 on bg and bg3
    put("fg", ch.pick(
        bg, lambda h: lab(h)[0] >= 82 and contrast(h, bg) >= 7 and contrast(h, hx["bg3"]) >= 7,
        lambda h: abs(hsl(h)[0] - 48) / 20 + hue_dist(hsl(h)[0], bh) / 40 + (100 - lab(h)[0]) / 5),
        from_hsl(48, 0.6, 0.85))
    hh, s, l = hsl(hx["fg"])
    hx["fg2"] = from_hsl(hh, s * 0.76, l - 0.05)
    # --- slate (dark neutral surface) and plum (comments / bright black)
    put("slate", ch.pick(
        bg, lambda h: 22 <= lab(h)[0] <= 40 and chroma(h) <= 22 and contrast(h, bg) >= 1.3,
        lambda h: hue_dist(hsl(h)[0], bh) / 20 + chroma(h) / 10),
        from_hsl(bh, 0.2, 0.25))
    put("plum", ch.pick(
        bg, lambda h: chroma(h) <= 22 and 3.0 <= contrast(h, bg) <= 5.5,
        lambda h: hue_dist(hsl(h)[0], bh) / 20 + chroma(h) / 8),
        mix(bg, hx["fg"], 0.4))
    put("mineral", ch.pick(
        bg, lambda h: chroma(h) <= 18 and 62 <= lab(h)[0] <= 78 and contrast(h, bg) >= 5,
        lambda h: hue_dist(hsl(h)[0], bh) / 20 + chroma(h) / 6),
        mix(bg, hx["fg"], 0.65))
    put("white", ch.pick(
        bg, lambda h: chroma(h) <= 16 and lab(h)[0] >= 70 and contrast(h, bg) >= 7 and h != hx["fg"],
        lambda h: abs(lab(h)[0] - 76) / 6 + hue_dist(hsl(h)[0], bh) / 30),
        mix(bg, hx["fg"], 0.8))
    # --- accent: fill needs >= 3:1 vs bg and fg text >= 3:1 on it
    def acc_ok(h, cmin=25, cfg=3.0):
        return contrast(h, bg) >= 3.0 and contrast(hx["fg"], h) >= cfg and chroma(h) >= cmin

    chromatic = [c for c in combo_colors if chroma(c["hex"]) >= 20]
    chosen = None
    rng.shuffle(chromatic)
    for c in sorted(chromatic, key=lambda c: -chroma(c["hex"]) * rng.uniform(0.8, 1.2)):
        if acc_ok(c["hex"]):
            chosen = (c["hex"], c["name"])
            break
    if not chosen:
        for c in sorted(chromatic, key=lambda c: -chroma(c["hex"])):
            ah, as_, al = hsl(c["hex"])
            for step in range(0, 40):
                for sign in (1, -1):
                    cand = from_hsl(ah, max(as_, 0.35), al + sign * step * 0.01)
                    if acc_ok(cand):
                        chosen = (cand, c["name"] + " (adjusted)")
                        break
                if chosen:
                    break
            if chosen:
                break
    if not chosen:
        for cmin, cfg in ((25, 3.0), (15, 3.0), (0, 3.0), (0, 2.5), (0, 2.0)):
            for l in [x / 100 for x in range(20, 70)]:
                cand = from_hsl(bh, 0.55, l)
                if acc_ok(cand, cmin, cfg):
                    chosen = (cand, "derived")
                    break
            if chosen:
                break
    hx["accent"], names["accent"] = chosen
    if contrast(hx["fg"], hx["accent"]) < 3.0:      # lighten fg until text on the accent is readable
        fh, fs, fl = hsl(hx["fg"])
        for l in [fl + x / 100 for x in range(1, 20)]:
            cand = from_hsl(fh, fs, min(l, 0.97))
            if contrast(cand, hx["accent"]) >= 3.0:
                break
        hx["fg"], names["fg"] = cand, "derived"
        hx["fg2"] = from_hsl(fh, fs * 0.76, hsl(cand)[2] - 0.05)
    ah, as_, al = hsl(hx["accent"])
    hx["accent_hover"] = from_hsl(ah, as_, al + 0.037)
    hx["accent_dark"] = from_hsl(ah, as_, al - 0.039)
    hx["accent_dark2"] = from_hsl(ah, as_, al - 0.043)
    cand = ch.pick(
        bg, lambda h: hue_dist(hsl(h)[0], ah) <= 18 and chroma(h) >= 20 and contrast(h, bg) >= 6
        and lab(h)[0] > lab(hx["accent"])[0] + 8,
        lambda h: hue_dist(hsl(h)[0], ah) / 6 + abs(lab(h)[0] - 78) / 8)
    if cand:
        hx["accent_light"], names["accent_light"] = cand["hex"], cand["name"]
    else:
        for l in [al + x / 100 for x in range(8, 60)]:
            c2 = from_hsl(ah, as_, l)
            if contrast(c2, bg) >= 6:
                break
        hx["accent_light"], names["accent_light"] = c2, "derived"
    # --- ANSI families: normal (>=3.5:1) and bright (>=5:1, lighter).  Wada colours that are
    # the right hue but too dark are lightened (marked "(lightened)").
    fam_roles = {"red": ("red", "coral"), "yellow": ("yellow", "cursor"),
                 "green": ("green", "cobalt"), "cyan": ("cyan", "calamine"),
                 "blue": ("blue", "salvia"), "magenta": ("magenta", "laelia")}

    def pick_family(fam, thr, cmin, lt, min_l, taken):
        centre = FAMILIES[fam][0] + drift
        best, best_score = None, None
        for c in ch.allc:
            h = c["hex"]
            if not _family_ok(h, fam, cmin):
                continue
            name, pen = c["name"], 0
            hh, ss, ll = hsl(h)
            if contrast(h, bg) < thr or lab(h)[0] < min_l:
                for l in [ll + x / 100 for x in range(1, 70)]:
                    h2 = from_hsl(hh, ss, min(l, 0.9))
                    if contrast(h2, bg) >= thr and lab(h2)[0] >= min_l:
                        h, name, pen = h2, c["name"] + " (lightened)", 3
                        break
                else:
                    continue
            if h in taken:
                continue
            sc = (hue_dist(hsl(h)[0], centre) / 6 + abs(lab(h)[0] - lt - tone_l) / 8
                  + abs(chroma(h) - tone_c) / 9 + pen + rng.uniform(0, 3)
                  - (9 if c["hex"] in ch.combo_hex else 0))
            if best_score is None or sc < best_score:
                best, best_score = (h, name), sc
        return best

    for fam, (nr, br) in fam_roles.items():
        taken = {hx["fg"]}
        n = None
        for thr, cmin in ((3.5, 22), (3.0, 18), (2.5, 14)):
            n = pick_family(fam, thr, cmin, 58, 0, taken)
            if n:
                break
        if n:
            hx[nr], names[nr] = n
        else:
            hx[nr], names[nr] = from_hsl(FAMILIES[fam][0], 0.5, 0.55), "derived"
        nl = lab(hx[nr])[0]
        b = pick_family(fam, 5.0, 14, 76, nl + 7, taken | {hx[nr]})
        if b:
            hx[br], names[br] = b
        else:
            hhh, sss, lll = hsl(hx[nr])
            for l in [lll + x / 100 for x in range(8, 50)]:
                c2 = from_hsl(hhh, sss, l)
                if contrast(c2, bg) >= 5.0:
                    break
            hx[br], names[br] = c2, "derived"
    base_slug = slugify(base["name"])
    slug = "c%d-%s" % (combo_no, base_slug)
    return {"slug": slug, "label": "Wada C%d %s" % (combo_no, base["name"]),
            "shell_dir": B.SHELL_PREFIX + "C%d-%s" % (combo_no, "-".join(w.capitalize() for w in base_slug.split("-"))),
            "combo": combo_no, "combo_names": [c["name"] for c in combo_colors],
            "seed": seed, "hex": hx, "names": names}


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


# ------------------------------------------------- seed-colour generator
# One main colour -> a full dark palette, built from OKLCH tonal ramps
# (OKLab, Bjorn Ottosson; the same idea as Material You's HCT tones).
def _gamma(x):
    x = max(0.0, min(1.0, x))
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def oklab(h):
    r, g, b = (_lin(c) for c in hex2rgb(h))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklch(h):
    L, a, b = oklab(h)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def _oklab_rgb(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def from_oklch(L, C, h):
    """OKLCH -> hex; chroma is reduced until the colour fits in sRGB."""
    L = max(0.0, min(1.0, L))
    hr = math.radians(h)

    def inside(c):
        return all(-1e-4 <= v <= 1 + 1e-4 for v in _oklab_rgb(L, c * math.cos(hr), c * math.sin(hr)))
    if not inside(0.0):                       # lightness itself clips: only near 0/1
        C = 0.0
    elif not inside(C):
        lo, hi = 0.0, C
        for _ in range(24):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if inside(mid) else (lo, mid)
        C = lo
    rgb = _oklab_rgb(L, C * math.cos(hr), C * math.sin(hr))
    return rgb2hex(tuple(_gamma(v) * 255 for v in rgb))


def normalize_hex(s):
    """'#e85c0c' | 'e85c0c' | '#e50' -> '#e85c0c'; ValueError otherwise."""
    t = str(s).strip().lstrip("#").lower()
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if not re.fullmatch(r"[0-9a-f]{6}", t):
        raise ValueError("not a hex colour: %r (use e.g. '#e85c0c')" % s)
    return "#" + t


def _hue_diff(a, b):
    """Signed shortest rotation from a to b, degrees."""
    return (b - a + 180) % 360 - 180


# ANSI families: (normal role, bright role, fixed OKLCH hue)
_ANSI = (("red", "coral", 27), ("green", "cobalt", 142), ("yellow", "cursor", 100),
         ("blue", "salvia", 258), ("magenta", "laelia", 330), ("cyan", "calamine", 195))


def _fit(h, c, l0, ok, step=0.01, span=0.3):
    """Nudge OKLCH lightness from l0 (alternating up/down) until ok(hex) holds."""
    best = from_oklch(l0, c, h)
    for i in range(int(span / step) + 1):
        for sgn in ((1,) if i == 0 else (1, -1)):
            hx_ = from_oklch(l0 + sgn * i * step, c, h)
            if ok(hx_):
                return hx_
    return best


def derive_color_palette(seed_hex, allc=None):
    """Full dark desktop palette from one main colour.  Deterministic: same
    seed colour -> same palette (and the same wallpaper layout)."""
    seed = normalize_hex(seed_hex)
    sL, sC, sh = oklch(seed)
    neutral = sC < 0.012
    if neutral:
        sh = 250.0
    tint = 0.012 if neutral else max(0.018, min(0.05, sC * 0.30))
    hx, names = {}, {}

    # surfaces: the seed hue at low chroma, one lightness ramp
    for role, L, k in (("bg0", .20, 1.0), ("bg2", .23, 1.0), ("bg", .26, 1.0), ("bg3", .30, 1.0),
                       ("raise1", .34, .95), ("raise2", .41, .85), ("slate", .43, 1.1)):
        hx[role] = from_oklch(L, tint * k, sh)
    bg, bg3 = hx["bg"], hx["bg3"]
    # text: near-neutral, tinted towards a warm cream (hue 85) halfway from the seed hue
    fh = (sh + 0.5 * _hue_diff(sh, 85.0)) % 360
    ft = 0.01 if neutral else 0.04
    hx["fg"] = _fit(fh, ft, 0.95, lambda c: contrast(c, bg3) >= 8, span=0.1)
    hx["fg2"] = _fit(fh, ft * 0.8, 0.88, lambda c: contrast(c, bg3) >= 7, span=0.1)
    hx["white"] = _fit(sh, tint * 0.6, 0.84, lambda c: contrast(c, bg) >= 8, span=0.1)
    hx["mineral"] = _fit(sh, tint * 0.7, 0.76, lambda c: contrast(c, bg) >= 6, span=0.1)
    hx["plum"] = _fit(sh, tint * 0.9, 0.58, lambda c: contrast(c, bg) >= 3.4, span=0.1)

    # accent: seed hue/chroma; lightness slid into the window where it reads
    # on bg (>=3) and carries fg on top of it (>=3)
    ac = 0.03 if neutral else max(0.10, min(0.19, sC))
    fg = hx["fg"]
    acc = _fit(sh, ac, max(0.54, min(0.62, sL)),
               lambda c: contrast(c, bg) >= 3.2 and contrast(fg, c) >= 3.2, span=0.12)
    aL = oklch(acc)[0]
    hx["accent"] = acc
    hx["accent_light"] = _fit(sh, ac * 0.75, max(0.74, aL + 0.16), lambda c: contrast(c, bg) >= 6.5, span=0.12)
    hx["accent_hover"] = from_oklch(aL + 0.04, ac, sh)
    hx["accent_dark"] = from_oklch(aL - 0.04, ac, sh)
    hx["accent_dark2"] = from_oklch(aL - 0.07, ac, sh)
    # secondary / tertiary accents: the accent rotated around the hue wheel
    for role, rot in (("secondary", -35), ("tertiary", 65)):
        hx[role] = _fit((sh + rot) % 360, ac * 0.85, aL,
                        lambda c: contrast(c, bg) >= 3.2 and contrast(fg, c) >= 3.2, span=0.12)

    # 16 ANSI colours: fixed hues pulled up to 14 degrees toward the seed hue
    cn = 0.09 + 0.07 * min(1.0, sC / 0.15)
    for nr, br, base_h in _ANSI:
        shift = 0.0 if neutral else max(-14.0, min(14.0, _hue_diff(base_h, sh) * 0.25))
        hh = (base_h + shift) % 360
        hx[nr] = _fit(hh, cn, 0.66, lambda c: contrast(c, bg) >= 3.6, span=0.15)
        nl = oklch(hx[nr])[0]
        hx[br] = _fit(hh, cn * 0.7, max(0.83, nl + 0.14),
                      lambda c: contrast(c, bg) >= 5.5 and oklch(c)[0] >= nl + 0.06, span=0.12)

    if allc:                         # readable names: nearest Wada colour
        def near(hexv):
            return "~ " + min(allc, key=lambda c: delta_e(hexv, c["hex"]))["name"]
        for r in hx:
            names[r] = near(hx[r])
        names["bg"] = names["bg"] + " (seed hue)"
    code = seed[1:]
    seed_name = near(seed)[2:] if allc else seed
    slug = "color-" + code
    return {"slug": slug, "label": "%s Color %s" % (B.LABEL_PREFIX, code.upper()),
            "shell_dir": B.SHELL_PREFIX + "Color-%s" % code.upper(),
            "combo": None, "combo_names": ["seed %s" % seed, "nearest Wada: " + seed_name],
            "seed": int(code, 16), "hex": hx, "names": names, "source": "color", "seed_hex": seed}


def random_seed_color(rng):
    return from_oklch(rng.uniform(0.45, 0.72), rng.uniform(0.08, 0.20), rng.uniform(0, 360))


# ------------------------------------------------------------- recolouring
# Deep Slate reference hex -> role.  Templates in templates/ carry the
# reference colours; recolor() swaps them for the target palette.
REF_ROLE = {}
for _r, _h in DEEP_SLATE.items():
    REF_ROLE.setdefault(_h, _r)
REF_ROLE["#099197"] = "accent"
REF_ROLE["#78cdd0"] = "accent_light"

# Yaru-dark grays/reds/whites -> role (reverse-engineered from the approved theme)
YARU_ROLE = {
    "#131313": "bg0", "#202020": "bg2", "#222222": "bg", "#2f2f2f": "bg3",
    "#333333": "raise1", "#36363a": "raise1", "#373737": "raise1",
    "#424247": "raise2", "#47474c": "raise2", "#4a4a4f": "raise2", "#4d4d4d": "raise2",
    "#56565c": "raise2", "#54545a": "slate", "#9b9b9d": "mineral", "#b2b2b4": "white",
    "#c7162b": "red", "#de1930": "red", "#e7243b": "red", "#e82d43": "red",
    "#cccccc": "fg2", "#d8d8d8": "fg2", "#f2f2f2": "fg", "#ffffff": "fg",
    "#fea320": "cursor",
}
_TOK = re.compile(r"#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]*\)")


def _expand3(h):
    return "#" + "".join(c * 2 for c in h[1:]) if len(h) == 4 else h


def _gray_fallback(hexv):
    """Unknown near-gray Yaru colour -> role of the closest known gray by lightness."""
    if chroma(hexv) > 12:
        return None
    ln = lab(hexv)[0]
    known = [(abs(lab(k)[0] - ln), r) for k, r in YARU_ROLE.items() if chroma(k) <= 12]
    return min(known)[1]


def recolor(text, ref_roles, palette, yaru=False, unknown=None):
    hx = palette["hex"]

    def repl(m):
        tok = m.group(0)
        if tok.startswith("rgb"):
            nums = re.findall(r"[\d.]+", tok)
            r, g, b = (int(float(x)) for x in nums[:3])
            alpha = nums[3] if len(nums) > 3 else None
            if yaru:
                if min(r, g, b) >= 236 and max(r, g, b) - min(r, g, b) <= 2:
                    role = "fg"
                else:
                    return tok
            else:
                role = ref_roles.get(rgb2hex((r, g, b)))
                if not role:
                    return tok
            nr, ng, nb = hex2rgb(hx[role])
            return ("rgba(%d, %d, %d, %s)" % (nr, ng, nb, alpha) if alpha is not None
                    else "rgb(%d, %d, %d)" % (nr, ng, nb))
        t = _expand3(tok.lower())
        alpha = t[7:] if len(t) == 9 else ""
        key = t[:7]
        role = ref_roles.get(key)
        if role is None and yaru:
            role = _gray_fallback(key)
            if role is None and unknown is not None:
                unknown.add(key)
        return (hx[role] + alpha) if role else tok
    return _TOK.sub(repl, text)


# --------------------------------------------------------------- renderers
def render_alacritty(p):
    h, n = p["hex"], p["names"]

    def c(role):
        return '"%s"  # %s' % (h[role], n.get(role, "derived"))
    return "\n".join([
        "# %s-%s: generated by %s" % (B.FILE_PREFIX, p["slug"], B.APP_NAME),
        "[colors.primary]",
        "background = " + c("bg"),
        "foreground = " + c("fg"),
        "", "[colors.cursor]",
        "cursor = " + c("cursor"),
        'text = "%s"' % h["bg"],
        "", "[colors.selection]",
        "background = " + c("salvia"),
        'text = "%s"' % h["bg"],
        "", "[colors.search.matches]",
        "background = " + c("mineral"),
        'foreground = "%s"' % h["bg"],
        "", "[colors.search.focused_match]",
        "background = " + c("cobalt"),
        'foreground = "%s"' % h["bg"],
        "", "[colors.normal]",
        "black = " + c("slate"), "red = " + c("red"), "green = " + c("green"),
        "yellow = " + c("yellow"), "blue = " + c("blue"), "magenta = " + c("magenta"),
        "cyan = " + c("cyan"), "white = " + c("white"),
        "", "[colors.bright]",
        "black = " + c("plum"), "red = " + c("coral"), "green = " + c("cobalt"),
        "yellow = " + c("cursor"), "blue = " + c("salvia"), "magenta = " + c("laelia"),
        "cyan = " + c("calamine"), "white = " + c("fg"), ""])


def ansi16(p):
    h = p["hex"]
    return ([h[k] for k in ("slate", "red", "green", "yellow", "blue", "magenta", "cyan", "white")]
            + [h[k] for k in ("plum", "coral", "cobalt", "cursor", "salvia", "laelia", "calamine", "fg")])


def render_kitty(p):
    h = p["hex"]
    lines = ["# %s-%s: generated by %s" % (B.FILE_PREFIX, p["slug"], B.APP_NAME),
             "foreground " + h["fg"], "background " + h["bg"],
             "cursor " + h["cursor"], "cursor_text_color " + h["bg"],
             "selection_foreground " + h["bg"], "selection_background " + h["salvia"],
             "url_color " + h["salvia"]]
    lines += ["color%d %s" % (i, c) for i, c in enumerate(ansi16(p))]
    return "\n".join(lines) + "\n"


def render_foot(p):
    h = p["hex"]

    def nh(c):
        return c.lstrip("#")
    cols = ansi16(p)
    lines = ["# %s-%s: generated by %s" % (B.FILE_PREFIX, p["slug"], B.APP_NAME), "[colors]",
             "foreground=" + nh(h["fg"]), "background=" + nh(h["bg"]),
             "selection-foreground=" + nh(h["bg"]), "selection-background=" + nh(h["salvia"]),
             "cursor=%s %s" % (nh(h["bg"]), nh(h["cursor"]))]
    lines += ["regular%d=%s" % (i, nh(c)) for i, c in enumerate(cols[:8])]
    lines += ["bright%d=%s" % (i, nh(c)) for i, c in enumerate(cols[8:])]
    return "\n".join(lines) + "\n"


def gnome_terminal_settings(p):
    """(key, gsettings value) pairs for one GNOME Terminal profile."""
    h = p["hex"]
    q = lambda c: "'%s'" % c
    return [("use-theme-colors", "false"), ("background-color", q(h["bg"])),
            ("foreground-color", q(h["fg"])), ("bold-color-same-as-fg", "true"),
            ("cursor-colors-set", "true"), ("cursor-background-color", q(h["cursor"])),
            ("cursor-foreground-color", q(h["bg"])), ("highlight-colors-set", "true"),
            ("highlight-background-color", q(h["salvia"])), ("highlight-foreground-color", q(h["bg"])),
            ("palette", "[%s]" % ", ".join(q(c) for c in ansi16(p)))]


def _rgba(hexv, a):
    r, g, b = hex2rgb(hexv)
    return "rgba(%d, %d, %d, %s)" % (r, g, b, a)


def _adw_colors(p):
    h = p["hex"]
    return [
        ("accent_color", h["accent_light"]), ("accent_bg_color", h["accent"]),
        ("accent_fg_color", h["fg"]), ("destructive_color", h["coral"]),
        ("destructive_bg_color", h["red"]), ("success_color", h["cobalt"]),
        ("success_bg_color", h["green"]), ("warning_color", h["cursor"]),
        ("warning_bg_color", h["yellow"]), ("error_color", h["coral"]),
        ("error_bg_color", h["red"]), ("window_bg_color", h["bg"]),
        ("window_fg_color", h["fg"]), ("view_bg_color", h["bg2"]),
        ("view_fg_color", h["fg"]), ("headerbar_bg_color", h["bg2"]),
        ("headerbar_fg_color", h["fg"]), ("headerbar_backdrop_color", h["bg"]),
        ("sidebar_bg_color", h["bg2"]), ("sidebar_fg_color", h["fg"]),
        ("sidebar_backdrop_color", h["bg"]), ("secondary_sidebar_bg_color", h["bg"]),
        ("secondary_sidebar_fg_color", h["fg"]), ("card_bg_color", _rgba(h["slate"], "0.45")),
        ("card_fg_color", h["fg"]), ("dialog_bg_color", h["bg3"]),
        ("dialog_fg_color", h["fg"]), ("popover_bg_color", h["bg3"]),
        ("popover_fg_color", h["fg"]), ("thumbnail_bg_color", h["bg3"]),
        ("thumbnail_fg_color", h["fg"]),
    ]


def render_gtk(p, version):
    title = p["label"]
    kind = "libadwaita overrides (Sanzo Wada palette)" if version == 4 else "adw-gtk3 overrides"
    lines = ["/* %s \u2014 %s */" % (title, kind)]
    cols = _adw_colors(p)
    lines += ["@define-color %s %s;" % kv for kv in cols]
    if version == 4:
        wanted = {"accent_color", "accent_bg_color", "accent_fg_color", "destructive_bg_color",
                  "success_bg_color", "warning_bg_color", "error_bg_color", "window_bg_color",
                  "window_fg_color", "view_bg_color", "view_fg_color", "headerbar_bg_color",
                  "headerbar_fg_color", "headerbar_backdrop_color", "sidebar_bg_color",
                  "sidebar_fg_color", "sidebar_backdrop_color", "secondary_sidebar_bg_color",
                  "card_bg_color", "card_fg_color", "dialog_bg_color", "dialog_fg_color",
                  "popover_bg_color", "popover_fg_color"}
        lines += ["", ":root {"]
        lines += ["  --%s: %s;" % (k.replace("_", "-"), v) for k, v in cols if k in wanted]
        lines += ["}"]
    return "\n".join(lines) + "\n"


SHELL_THEME_PREFIX = "/org/gnome/shell/theme/"
SHELL_CSS = ("gnome-shell.css", "gnome-shell-high-contrast.css")


def materialize_shell_base(dest=None):
    """Base GNOME Shell theme from a theme dir (Yaru-dark) or gnome-shell-theme.gresource.
    Returns its gnome-shell.css text and, when dest is given, copies the other assets there.
    None when the machine has no usable base (see `mordant doctor`)."""
    item = D.detect_shell_base(get_config())
    if item.status != "ok":
        return None
    kind, path = item.data["kind"], Path(item.data["path"])
    if kind == "dir":
        if dest is not None:
            for f in path.iterdir():
                if f.is_file() and f.name not in SHELL_CSS:
                    shutil.copy(f, Path(dest) / f.name)
        return (path / "gnome-shell.css").read_text()
    r = subprocess.run(["gresource", "list", str(path)], capture_output=True, text=True)
    names = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith(SHELL_THEME_PREFIX)]
    css, root = None, Path(dest) if dest is not None else None
    for n in names:
        rel = n[len(SHELL_THEME_PREFIX):]
        if not rel or ".." in rel.split("/"):
            continue
        got = subprocess.run(["gresource", "extract", str(path), n], capture_output=True)
        if got.returncode:
            continue
        if rel == "gnome-shell.css":
            css = got.stdout.decode("utf-8", "replace")
        elif root is not None and rel not in SHELL_CSS:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(got.stdout)
    return css


def render_shell_css(p, yaru_css=None, unknown=None):
    base = yaru_css if yaru_css is not None else materialize_shell_base()
    if base is None:
        raise RuntimeError("no GNOME Shell base theme found (mordant doctor)")
    out = recolor(base, YARU_ROLE, p, yaru=True, unknown=unknown)
    tail = (SCRIPT_DIR / "templates/shell-overrides.css").read_text()
    return out + recolor(tail, REF_ROLE, p)


def render_cursor_theme(p):
    t = (SCRIPT_DIR / "templates/cursor-theme.json").read_text()
    out = recolor(t, REF_ROLE, p)
    hx = p["hex"]
    out = re.sub(r'("terminal\.ansiCyan":\s*")#[0-9a-fA-F]{6}', lambda m: m.group(1) + hx["cyan"], out)
    out = re.sub(r'("terminal\.ansiBrightCyan":\s*")#[0-9a-fA-F]{6}', lambda m: m.group(1) + hx["calamine"], out)
    out = out.replace('"name": "Wada Deep Slate"', '"name": %s' % json.dumps(p["label"]), 1)
    return out


def capsule_colors(p, n, rng):
    """fg first, then a hue-ordered run of the palette's chromatic colours, slate last."""
    h = p["hex"]
    pool = []
    for r in ("cursor", "yellow", "coral", "red", "laelia", "magenta", "salvia", "blue",
              "calamine", "cyan", "cobalt", "green", "accent", "accent_light"):
        if h[r] not in pool and h[r] != h["fg"]:
            pool.append(h[r])
    start = rng.uniform(0, 360)
    pool.sort(key=lambda x: (hsl(x)[0] - start) % 360)
    mid = n - 2
    if len(pool) > mid:
        idx = sorted(rng.sample(range(len(pool)), mid))
        pool = [pool[i] for i in idx]
    while len(pool) < mid:
        pool.append(mix(pool[-1], h["slate"], 0.35))
    return [h["fg"]] + pool + [h["slate"]]


def wallpaper_layout(p, seed, size):
    """Deterministic list of capsules (x0, y0, x1, y1, colour), draw order last->first."""
    rng = random.Random(seed)
    W, H = size
    n = rng.randint(8, 12)
    horizontal = rng.random() < 0.3
    cols = capsule_colors(p, n, rng)
    if horizontal:
        W, H = H, W
    cap_w = rng.uniform(0.075, 0.12) * W
    span = rng.uniform(0.62, 0.8) * W
    step = min(rng.uniform(0.55, 0.8) * cap_w, (span - cap_w) / (n - 1))
    total = cap_w + step * (n - 1)
    x0 = (W - total) / 2
    height = rng.uniform(0.42, 0.68) * H
    wobble = rng.choice([0, 0, 0.04, 0.09]) * H
    jitter = rng.choice([0, 0, 0.05, 0.12]) * H
    phase = rng.uniform(0, 6.28)
    caps = []
    for i in range(n):
        hh = height + rng.uniform(-jitter, jitter)
        cy = H / 2 + wobble * math.sin(phase + i * 0.7)
        a = (x0 + i * step, cy - hh / 2, x0 + i * step + cap_w, cy + hh / 2, cols[i])
        if horizontal:
            a = (a[1], a[0], a[3], a[2], a[4])
        caps.append(a)
    return caps


def render_wallpaper(p, path, seed, size=(3120, 2080)):
    """Write the wallpaper; returns the final path (PNG with Pillow, else SVG)."""
    caps = wallpaper_layout(p, seed, size)
    bg = p["hex"]["bg2"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        W, H = size
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
                 % (W, H, W, H), '<rect width="100%%" height="100%%" fill="%s"/>' % bg]
        for x0, y0, x1, y1, c in reversed(caps):
            r = min(x1 - x0, y1 - y0) / 2
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s"/>'
                         % (x0, y0, x1 - x0, y1 - y0, r, c))
        parts.append("</svg>")
        path = path.with_suffix(".svg")
        path.write_text("\n".join(parts))
        return path
    S = 2
    im = Image.new("RGB", (size[0] * S, size[1] * S), bg)
    d = ImageDraw.Draw(im)
    for x0, y0, x1, y1, c in reversed(caps):
        d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S],
                            radius=min(x1 - x0, y1 - y0) * S / 2, fill=c)
    im = im.resize(size, Image.LANCZOS)
    path = path.with_suffix(".png")
    im.save(path, optimize=True)
    return path


# --------------------------------------------------------- cursor extension
def vsix_bytes(ext_name, version, display, themes):
    """themes: list of (label, filename, json_text). Returns vsix zip bytes."""
    import io
    pkg = {"name": ext_name, "displayName": display,
           "description": "Dark themes generated by %s" % B.APP_NAME,
           "version": version, "publisher": B.EXT_PUBLISHER, "engines": {"vscode": "^1.70.0"},
           "categories": ["Themes"],
           "contributes": {"themes": [{"label": l, "uiTheme": "vs-dark", "path": "./themes/" + f}
                                      for l, f, _ in themes]}}
    manifest = ('<?xml version="1.0" encoding="utf-8"?>\n<PackageManifest Version="2.0.0" '
                'xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"><Metadata>'
                '<Identity Language="en-US" Id="%s" Version="%s" Publisher="%s"/>'
                '<DisplayName>%s</DisplayName><Description xml:space="preserve">Dark themes generated by mordant'
                '</Description><Categories>Themes</Categories><Properties><Property '
                'Id="Microsoft.VisualStudio.Code.Engine" Value="^1.70.0"/></Properties></Metadata>'
                '<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>'
                '<Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" '
                'Path="extension/package.json" Addressable="true"/></Assets></PackageManifest>'
                % (ext_name, version, B.EXT_PUBLISHER, display))
    ctypes = ('<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/'
              'package/2006/content-types"><Default Extension=".json" ContentType="application/json"/>'
              '<Default Extension=".vsixmanifest" ContentType="text/xml"/></Types>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("extension.vsixmanifest", manifest)
        z.writestr("extension/package.json", json.dumps(pkg, indent=2))
        for _, f, text in themes:
            z.writestr("extension/themes/" + f, text)
    return buf.getvalue()


# ------------------------------------------------------- config file edits
def set_json_string(text, key, value):
    """Set a top-level string key in a (possibly JSONC) settings file, keeping everything else."""
    val = json.dumps(value)
    pat = re.compile(r'("%s"\s*:\s*)"(?:[^"\\]|\\.)*"' % re.escape(key))
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + val, text, count=1)
    i = text.find("{")
    if i < 0:
        return '{\n    "%s": %s\n}\n' % (key, val)
    rest = re.sub(r"(//[^\n]*|/\*.*?\*/|\s)+", "", text[i + 1:], count=0, flags=re.S)
    comma = "" if rest.startswith("}") else ","
    return text[:i + 1] + '\n    "%s": %s%s' % (key, val, comma) + text[i + 1:]


def set_alacritty_import(text, theme_path):
    new = '"%s"' % theme_path
    m = re.search(r"^(\s*import\s*=\s*)\[(.*?)\]\s*$", text, re.M)
    if m:
        items = [i for i in re.findall(r'"([^"]*)"', m.group(2)) if "/themes/" not in i]
        items.append(theme_path)
        return text[:m.start()] + m.group(1) + "[" + ", ".join('"%s"' % i for i in items) + "]" + text[m.end():]
    g = re.search(r"^\[general\]\s*$", text, re.M)
    if g:
        return text[:g.end()] + "\nimport = [%s]" % new + text[g.end():]
    return "[general]\nimport = [%s]\n\n" % new + text


_OWN_THEME_FILE = r"(?:%s)-[^\s\"']*" % "|".join([B.FILE_PREFIX] + B.LEGACY_FILE_PREFIXES)


def set_kitty_include(text, rel):
    """Keep exactly one `include themes/<ours>` line, last, so it wins over earlier colour lines."""
    kept = [l for l in text.splitlines() if not re.match(r"^\s*include\s+themes/" + _OWN_THEME_FILE + r"\s*$", l)]
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept + (["" ] if kept else []) + ["include " + rel]) + "\n"


def set_foot_include(text, path):
    """foot wants include= in the main section, i.e. before the first [section]."""
    kept = [l for l in text.splitlines() if not re.match(r"^\s*include\s*=.*/" + _OWN_THEME_FILE + r"\s*$", l)]
    return "include=%s\n%s" % (path, "\n".join(kept) + ("\n" if kept else ""))


def tilde(path):
    path = str(path)
    h = str(home())
    return "~" + path[len(h):] if path.startswith(h + os.sep) else path


# ------------------------------------------------------------- state / env
def state_path():
    return data_dir() / "state.json"


def load_state():
    p = state_path()
    if p.exists():
        return json.loads(p.read_text())
    return {"current": None, "history": [], "seen": [], "ext": {"counter": 0, "themes": []}}


def save_state(st):
    state_path().parent.mkdir(parents=True, exist_ok=True)
    state_path().write_text(json.dumps(st, indent=1))


# ----------------------------------------------------------------- config
# ~/.config/mordant/config.toml  (CLI flags always win)

EXAMPLE_CONFIG = """# mordant configuration
# CLI flags override every value in this file.
#   mordant setup               detect this machine and write a config with explicit paths
#   mordant doctor              what was found, what is missing, how to fix it
#   mordant --init-config       write this example (use --force to overwrite)
#   mordant --list-targets      show which targets a run would apply

# Targets applied by a plain run.  Terminals: alacritty, kitty, foot, gnome-terminal.
# Editors: cursor, code, vscodium, code-oss, code-insiders, windsurf.
# Others: wallpaper, gtk, shell, accent, icons (opt-in), telegram.
# Targets that are not installed are skipped, never an error.
# enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent", "telegram"]
# disabled = ["kitty"]

# Where a plain run gets its palette: "wada" (default), "color" (random main colour), "mixed".
# --color HEX / --combo / --name always pin the source themselves.
# source = "wada"

# If set, `mordant --preset` with no name applies this snapshot.
# default_preset = "deep-slate"

# ---- paths: anything detected can be overridden --------------------------------
# [paths]
# pictures = "~/Pictures"          # default: XDG_PICTURES_DIR
# presets_dir = "~/src/mordant/presets"   # extra place `--save` also writes to

# [wallpaper]
# dir = "~/Pictures/Wallpapers"    # full path wins over pictures + subfolder
# subfolder = "Wallpapers"
# width = 3120
# height = 2080

# [terminal.alacritty]
# config = "~/.config/alacritty/alacritty.toml"
# [terminal.kitty]
# config = "~/.config/kitty/kitty.conf"
# [terminal.foot]
# config = "~/.config/foot/foot.ini"
# [terminal.gnome-terminal]
# profile = "<profile uuid>"       # default: the default profile

# [editor.cursor]                  # same keys for code, vscodium, code-oss, code-insiders, windsurf
# cli = "cursor"
# config_dir = "~/.config/Cursor"
# profiles = "auto"                # default profile + every named profile, or ["default", "Work"]

# [telegram]
# path = "~/Apps/Telegram/Telegram"   # or "flatpak:org.telegram.desktop"
# auto_open = true                 # false = do not launch the client (same as --no-open)

# [shell]
# base = "auto"                    # "auto" | "yaru" | "gresource" | "/path/to/theme-dir-or.gresource"
# enabled = true

# [gtk]
# enabled = true

# [icons]                          # opt-in: recolour the icon theme to the palette
# enabled = false                  # true = plain runs include the icons target (or use --icons)
# base = "auto"                    # theme to recolour: "auto" = the one in use, or e.g. "Papirus-Dark"
"""


class Config:
    def __init__(self):
        self.enabled = None          # None = all TARGETS
        self.disabled = []
        self.gtk = True
        self.shell = True
        self.default_preset = None
        self.source = "wada"
        self.icons_enabled = False
        self.icons_base = None
        self.data = {}               # the parsed TOML, for the per-target sections (see detect.cfg_get)
        self.telegram_auto_open = True
        self.cursor_profiles = "auto"
        self.wallpaper_dir = None
        self.wallpaper_size = (3120, 2080)


_CONFIG = None


def config_path():
    return D.xdg_config_home() / B.APP_NAME / "config.toml"


def get_config():
    return _CONFIG if _CONFIG is not None else Config()


def load_config(path=None):
    """Read the user config (or defaults).  Invalid TOML or unknown targets raise SystemExit."""
    global _CONFIG
    cfg = Config()
    p = Path(path) if path else config_path()
    if p.exists():
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib  # type: ignore
        try:
            data = tomllib.loads(p.read_text())
        except Exception as e:
            raise SystemExit("cannot read %s: %s" % (p, e))
        if not isinstance(data, dict):
            raise SystemExit("%s: expected a TOML table" % p)

        def _list(val, key):
            if val is None:
                return []
            if isinstance(val, str):
                return [x.strip() for x in val.split(",") if x.strip()]
            if isinstance(val, list) and all(isinstance(x, str) for x in val):
                return list(val)
            raise SystemExit("%s: %s must be a list of strings" % (p, key))

        if "enabled" in data:
            cfg.enabled = _list(data["enabled"], "enabled")
        if "disabled" in data:
            cfg.disabled = _list(data["disabled"], "disabled")
        cfg.data = data
        for key in ("gtk", "shell"):
            if key in data:
                v = data[key]
                setattr(cfg, key, bool(v.get("enabled", True)) if isinstance(v, dict) else bool(v))
        if "source" in data:
            if data["source"] not in SOURCES:
                raise SystemExit("%s: source must be one of %s" % (p, ", ".join(SOURCES)))
            cfg.source = data["source"]
        if data.get("default_preset"):
            cfg.default_preset = str(data["default_preset"])
        ic = data.get("icons") or {}
        if "enabled" in ic:
            cfg.icons_enabled = bool(ic["enabled"])
        if ic.get("base") and str(ic["base"]).lower() != "auto":
            cfg.icons_base = str(ic["base"])
        tg = data.get("telegram") or {}
        if "auto_open" in tg:
            cfg.telegram_auto_open = bool(tg["auto_open"])
        cur = data.get("cursor") or {}
        if "profiles" in cur:
            pr = cur["profiles"]
            if pr == "auto" or pr is None:
                cfg.cursor_profiles = "auto"
            elif isinstance(pr, list) and all(isinstance(x, str) for x in pr):
                cfg.cursor_profiles = list(pr)
            elif isinstance(pr, str) and pr != "auto":
                cfg.cursor_profiles = [pr]
            else:
                raise SystemExit("%s: cursor.profiles must be 'auto' or a list of names" % p)
        wp = data.get("wallpaper") or {}
        if wp.get("dir"):
            cfg.wallpaper_dir = str(wp["dir"])
        w, h = wp.get("width"), wp.get("height")
        if w or h:
            try:
                w = int(w or cfg.wallpaper_size[0])
                h = int(h or cfg.wallpaper_size[1])
                if w < 16 or h < 16:
                    raise ValueError
            except (TypeError, ValueError):
                raise SystemExit("%s: wallpaper width/height must be integers >= 16" % p)
            cfg.wallpaper_size = (w, h)
        unknown = [t for t in (cfg.enabled or []) + cfg.disabled if t not in TARGETS]
        if unknown:
            print("warning: %s: ignoring unknown target(s): %s (valid: %s)"
                  % (p, ", ".join(unknown), ", ".join(TARGETS)), file=sys.stderr)
            cfg.enabled = [t for t in (cfg.enabled or []) if t in TARGETS] if cfg.enabled is not None else None
            cfg.disabled = [t for t in cfg.disabled if t in TARGETS]
    _CONFIG = cfg
    return cfg


def init_config(force=False, dest=None):
    dest = Path(dest) if dest else config_path()
    if dest.exists() and not force:
        log("config already exists at %s (pass --force to overwrite)" % dest)
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(EXAMPLE_CONFIG)
    log("wrote " + str(dest))
    return 0


def parse_target_list(s):
    return [t.strip() for t in s.split(",") if t.strip()]


def icons_follow_palette():
    """True while a generated icon theme is the active one (icons were turned on)."""
    r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"],
                       capture_output=True, text=True)
    return r.returncode == 0 and B.is_our_icon_theme(r.stdout)


def resolve_targets(args, cfg=None, icons_follow=False):
    """Final target list: config, then --only / --skip (CLI wins).  Canonical TARGETS order.

    icons_follow: a generated icon theme is active, so a plain run re-tints it (like --icons);
    --only and --skip icons still win.
    """
    cfg = cfg or get_config()
    if getattr(args, "only", None):
        chosen = parse_target_list(args.only)
        skip = []                                    # --only replaces the config set
    elif cfg.enabled is not None:
        chosen = list(cfg.enabled)
        skip = list(cfg.disabled)
        if not cfg.gtk:
            skip.append("gtk")
        if not cfg.shell:
            skip.append("shell")
    else:
        chosen = [t for t in TARGETS if t not in OPT_IN_TARGETS or cfg.icons_enabled]
        skip = list(cfg.disabled)
        if not cfg.gtk:
            skip.append("gtk")
        if not cfg.shell:
            skip.append("shell")
    if getattr(args, "icons", False) and "icons" not in chosen:
        chosen.append("icons")
    if (cfg.icons_enabled or icons_follow) and not getattr(args, "only", None) and "icons" not in chosen:
        chosen.append("icons")
    if getattr(args, "skip", None):
        skip.extend(parse_target_list(args.skip))
    bad = [t for t in chosen + skip if t not in TARGETS]
    if bad:
        raise SystemExit("unknown target(s): %s (valid: %s)" % (", ".join(bad), ", ".join(TARGETS)))
    skipset = set(skip)
    out = [t for t in TARGETS if t in chosen and t not in skipset]
    if not out:
        raise SystemExit("no targets left to apply (check --only / --skip / config)")
    return out


def format_target_status(args, cfg):
    """Text for --list-targets (what a run would apply)."""
    try:
        active = resolve_targets(args, cfg)
        err = None
    except SystemExit as e:
        active, err = [], str(e)
    lines = ["targets (config + flags):"]
    for t in TARGETS:
        lines.append("  %-10s  %s%s" % (t, "on" if t in active else "off",
                                       "   (opt-in: --icons / --only icons / [icons] enabled)" if t in OPT_IN_TARGETS else ""))
    if cfg.default_preset:
        lines.append("default preset: " + cfg.default_preset)
    auto = cfg.telegram_auto_open and not getattr(args, "no_open", False)
    lines.append("icons base: %s" % (cfg.icons_base or "auto (the icon theme in use)"))
    lines.append("palette source: %s" % (getattr(args, "source", None) or cfg.source))
    lines.append("telegram auto-open: %s" % ("yes" if auto else "no"))
    lines.append("cursor profiles: %s" % (cfg.cursor_profiles if cfg.cursor_profiles != "auto" else "auto"))
    if err:
        lines.append("note: " + err)
    return "\n".join(lines)


def shell_themes_dir():
    """Where the shell theme dirs go: [shell] themes_dir, else ~/.themes if it exists, else $XDG_DATA_HOME/themes."""
    want = D.cfg_get(get_config(), "shell", "themes_dir")
    if want:
        return D.expand(want)
    legacy = home() / ".themes"
    return legacy if legacy.is_dir() else D.xdg_data_home() / "themes"


def wall_dir():
    return Path(D.detect_wallpaper(get_config()).data["dir"])


def editor_info(eid, cfg=None):
    return D.detect_editor(eid, cfg or get_config())


def editor_user_dir(eid, cfg=None):
    return Path(editor_info(eid, cfg).data["config_root"]) / "User"


def editor_profiles(eid, cfg=None):
    """Named user-data profiles of an editor as (name, location) from storage.json."""
    p = editor_user_dir(eid, cfg) / "globalStorage/storage.json"
    try:
        return [(x["name"], x["location"]) for x in json.loads(p.read_text()).get("userDataProfiles", [])]
    except (OSError, ValueError):
        return []


def _wanted_profiles(eid, cfg):
    sect = D.cfg_get(cfg, "editor", eid, "profiles")
    if sect is not None:
        return sect
    return cfg.cursor_profiles if eid == "cursor" else "auto"


def selected_editor_profiles(eid, cfg=None):
    """Profile keys to touch: None means the default profile.  config: "auto" or a list of names ("default")."""
    cfg = cfg or get_config()
    known = editor_profiles(eid, cfg)
    loc = dict(known)
    wanted = _wanted_profiles(eid, cfg)
    if wanted is None or wanted == "auto":
        return [None] + [n for n, _ in known]
    names = wanted if isinstance(wanted, list) else [wanted]
    out, seen = [], set()
    for n in names:
        key = None if str(n).lower() in ("default", "", "none") else str(n)
        if key in seen:
            continue
        if key is not None and key not in loc:
            log("  ! unknown %s profile %r (known: %s)" % (D.EDITORS[eid]["label"], n, ", ".join(loc) or "none"))
            continue
        seen.add(key)
        out.append(key)
    return out


def editor_settings_files(eid, cfg=None):
    base = editor_user_dir(eid, cfg)
    loc = dict(editor_profiles(eid, cfg))
    files = []
    for n in selected_editor_profiles(eid, cfg):
        files.append(base / "settings.json" if n is None else base / "profiles" / loc[n] / "settings.json")
    return files


def cursor_profiles():
    return editor_profiles("cursor")


def selected_cursor_profiles(cfg=None):
    return selected_editor_profiles("cursor", cfg)


def cursor_settings_files(cfg=None):
    return editor_settings_files("cursor", cfg)


def preset_dirs():
    return [data_dir() / "presets", SCRIPT_DIR / "presets", data_dir() / "palettes"]


def find_artifact(name):
    for d in preset_dirs():
        if (d / name / "preset.json").exists():
            return d / name
    hits = [n for n in list_presets() if name.lower() in n]     # e.g. "violet-blue"
    if len(hits) == 1:
        return find_artifact(hits[0])
    return None


def list_presets():
    names = set()
    for d in preset_dirs():
        if d.is_dir():
            names |= {x.name for x in d.iterdir() if (x / "preset.json").exists()}
    return sorted(names)


# ---------------------------------------------------------- artifact build
def build_artifact(p, out_dir, seed=None):
    """Render every file for palette p into out_dir (same layout as presets/<name>/)."""
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "alacritty.toml").write_text(render_alacritty(p))
    (out / "gtk3.css").write_text(render_gtk(p, 3))
    (out / "gtk4.css").write_text(render_gtk(p, 4))
    sh = out / "shell-theme/gnome-shell"
    sh.mkdir(parents=True)
    base_css = materialize_shell_base(sh)
    if base_css is None:
        shutil.rmtree(out / "shell-theme")
        log("  note: no GNOME Shell base theme found: the shell part of this palette is skipped (mordant doctor)")
    else:
        (sh / "gnome-shell.css").write_text(render_shell_css(p, yaru_css=base_css))
    (out / "cursor-theme.json").write_text(render_cursor_theme(p))
    wp = render_wallpaper(p, out / "wallpaper", p["seed"] if seed is None else seed,
                          size=get_config().wallpaper_size)
    render_telegram_theme(p, out / "telegram.tdesktop-theme", wallpaper=wp)
    accent = nearest_accent_name(p["hex"]["accent"])
    meta = {"slug": p["slug"], "label": p["label"], "shell_dir": p["shell_dir"],
            "accent": accent, "gtk_theme": "adw-gtk3-dark", "wallpaper": wp.name,
            "wallpaper_name": "%s-%s-capsules%s" % (B.FILE_PREFIX, p["slug"], wp.suffix),
            "cursor": {"ext_id": EXT_ID, "label": p["label"], "theme_file": "cursor-theme.json"},
            "telegram": "telegram.tdesktop-theme",
            "combo": p["combo"], "combo_names": p["combo_names"], "seed": p["seed"],
            "hex": p["hex"], "names": p["names"]}
    (out / "preset.json").write_text(json.dumps(meta, indent=1))
    return out


# ------------------------------------------------------------------ applier
class Applier:
    def __init__(self, dry=False):
        self.dry = dry
        self.ts = time.strftime("%Y%m%d-%H%M%S")
        self.bdir = data_dir() / "backups" / self.ts
        self.files = {}      # abs path -> backup relpath or None
        self.settings = {}
        self.targets = []
        self.t0 = datetime.datetime.now()
        self.no_open = False
        self.st = {}

    # --- primitives
    READONLY = {("gsettings", "get"), ("dconf", "read"), ("gnome-extensions", "list"),
                ("journalctl", "--user")}

    def run(self, cmd, check=False):
        if self.dry and (cmd[0], cmd[1]) not in self.READONLY:
            log("  [dry-run] " + " ".join(map(str, cmd)))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if check and r.returncode:
            raise RuntimeError("%s failed: %s" % (" ".join(map(str, cmd)), r.stderr.strip()))
        return r

    def backup_file(self, path):
        path = Path(path)
        key = str(path)
        if key in self.files:
            return
        if path.exists():
            rel = "files/%d_%s" % (len(self.files), path.name)
            if not self.dry:
                (self.bdir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, self.bdir / rel)
            self.files[key] = rel
        else:
            self.files[key] = None

    def write(self, path, text):
        self.backup_file(path)
        log("  write " + str(path))
        if not self.dry:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text)

    def copy(self, src, dst):
        self.backup_file(dst)
        log("  copy  %s -> %s" % (Path(src).name, dst))
        if not self.dry:
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)

    def gget(self, schema, key):
        return self.run(["gsettings", "get", schema, key]).stdout.strip()

    def gset(self, schema, key, value):
        self.settings.setdefault("%s %s" % (schema, key), self.gget(schema, key))
        log("  gsettings %s %s = %s" % (schema.split(".")[-1], key, value))
        self.run(["gsettings", "set", schema, key, value])

    def shell_theme_name(self):
        return self.run(["dconf", "read", "/org/gnome/shell/extensions/user-theme/name"]).stdout.strip()

    def set_shell_theme(self, dirname, reload=True):
        self.settings.setdefault("shell-theme", self.shell_theme_name())
        log("  dconf user-theme/name = %s" % (dirname or "''"))
        if reload:
            self.run(["dconf", "write", "/org/gnome/shell/extensions/user-theme/name", "''"])
            if not self.dry:
                time.sleep(1.0)
        self.run(["dconf", "write", "/org/gnome/shell/extensions/user-theme/name", "'%s'" % dirname])

    # --- targets
    def alacritty(self, art, meta):
        item = D.detect_terminal("alacritty", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".toml")
        tdir = cfg.parent / "themes"
        self.write(tdir / name, (art / "alacritty.toml").read_text())
        text = cfg.read_text() if cfg.exists() else ""
        self.write(cfg, set_alacritty_import(text, tilde(tdir / name)))

    def kitty(self, art, meta):
        item = D.detect_terminal("kitty", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".conf")
        self.write(cfg.parent / "themes" / name, render_kitty(palette_from_meta(meta)))
        self.write(cfg, set_kitty_include(cfg.read_text() if cfg.exists() else "", "themes/" + name))
        if shutil.which("pkill"):
            self.run(["pkill", "-USR1", "-x", "kitty"])      # kitty reloads its config on SIGUSR1

    def foot(self, art, meta):
        item = D.detect_terminal("foot", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".ini")
        tpath = cfg.parent / "themes" / name
        self.write(tpath, render_foot(palette_from_meta(meta)))
        self.write(cfg, set_foot_include(cfg.read_text() if cfg.exists() else "", tilde(tpath)))

    def gnome_terminal(self, art, meta):
        item = D.detect_terminal("gnome-terminal", get_config())
        prof = item.data.get("profile")
        if not prof:
            log("  ! no GNOME Terminal profile found, skipping")
            return
        schema = "org.gnome.Terminal.Legacy.Profile:/org/gnome/terminal/legacy/profiles:/:%s/" % prof
        for key, val in gnome_terminal_settings(palette_from_meta(meta)):
            self.gset(schema, key, val)

    def editor(self, eid, art, meta, st):
        label = meta["label"]
        info = editor_info(eid)
        cli = info.data["cli"]
        if not cli:
            log("  %s CLI not found, skipping" % D.EDITORS[eid]["label"])
            return
        c = meta["cursor"]
        if "vsix" in c:
            vsix = art / c["vsix"]
        else:
            vsix = self.build_palette_vsix(art, meta, st)
        profiles = selected_editor_profiles(eid)
        installed = False
        for prof in profiles:
            cmd = list(cli) + ["--install-extension", str(vsix), "--force"]
            if prof:
                cmd += ["--profile", prof]
            log("  %s install (%s): %s" % (eid, prof or "default", Path(vsix).name))
            r = self.run(cmd)
            if r.returncode:
                log("    ! install failed: " + (r.stderr or r.stdout).strip()[:200])
            else:
                installed = True
                self.drop_legacy_extensions(cli, prof)
        for f in editor_settings_files(eid):
            self.backup_file(f)
            text = f.read_text() if f.exists() else "{}\n"
            text = set_json_string(text, "workbench.colorTheme", label)
            text = set_json_string(text, "workbench.preferredDarkColorTheme", label)
            log("  write " + str(f))
            if not self.dry:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text)

    def drop_legacy_extensions(self, cli, prof):
        """After the new extension is in, remove the pre-rename one (legacy ids) from that profile."""
        extra = ["--profile", prof] if prof else []
        r = self.run(list(cli) + ["--list-extensions"] + extra)
        have = {x.strip().lower() for x in (r.stdout or "").split() if x.strip()}
        for old in B.LEGACY_EXT_IDS:
            if old.lower() in have:
                log("  uninstall old extension %s (%s)" % (old, prof or "default"))
                self.run(list(cli) + ["--uninstall-extension", old] + extra)

    def build_palette_vsix(self, art, meta, st):
        ext = json.loads(json.dumps(st["ext"])) if self.dry else st["ext"]
        d = data_dir() / "editor-ext"
        if self.dry:
            return d / ("%s-1.0.%d.vsix" % (B.EXT_NAME, ext["counter"] + 1))
        (d / "themes").mkdir(parents=True, exist_ok=True)
        slug = meta["slug"]
        (d / "themes" / (slug + ".json")).write_text((art / meta["cursor"]["theme_file"]).read_text())
        themes = [t for t in ext["themes"] if t["slug"] != slug] + [{"slug": slug, "label": meta["label"]}]
        for old in themes[:-EXT_CAP]:
            (d / "themes" / (old["slug"] + ".json")).unlink(missing_ok=True)
        themes = themes[-EXT_CAP:]
        ext["themes"] = themes
        ext["counter"] += 1
        ver = "1.0.%d" % ext["counter"]
        data = vsix_bytes(B.EXT_NAME, ver, B.EXT_DISPLAY,
                          [(t["label"], t["slug"] + ".json", (d / "themes" / (t["slug"] + ".json")).read_text())
                           for t in themes])
        path = d / ("%s-%s.vsix" % (B.EXT_NAME, ver))
        for old in list(d.glob(B.EXT_NAME + "-*.vsix")) + list(d.glob("wada-palette-*.vsix")):
            old.unlink()
        path.write_bytes(data)
        return path

    def wallpaper(self, art, meta):
        dst = wall_dir() / meta["wallpaper_name"]
        self.copy(art / meta["wallpaper"], dst)
        uri = "file://" + str(dst)
        for key in ("picture-uri", "picture-uri-dark"):
            self.gset("org.gnome.desktop.background", key, "'%s'" % uri)

    def gtk(self, art, meta):
        self.copy(art / "gtk4.css", D.xdg_config_home() / "gtk-4.0/gtk.css")
        self.copy(art / "gtk3.css", D.xdg_config_home() / "gtk-3.0/gtk.css")
        theme = meta["gtk_theme"]
        if D.find_gtk_theme(theme) is None:
            log("  ! GTK theme %s not installed: keeping the current GTK3 theme (libadwaita/GTK4 apps are themed anyway)"
                % theme)
            log("    install it with: %s --install-adw-gtk3   (see `%s doctor`)" % (B.APP_NAME, B.APP_NAME))
            return
        self.gset("org.gnome.desktop.interface", "gtk-theme", "'%s'" % theme)

    def shell(self, art, meta):
        if not (art / "shell-theme/gnome-shell").is_dir():
            log("  ! this palette has no shell theme (no base theme on this machine), skipping")
            return
        dst = shell_themes_dir() / meta["shell_dir"] / "gnome-shell"
        self.backup_file(dst / "gnome-shell.css")
        log("  install shell theme -> %s" % dst)
        if not self.dry:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(art / "shell-theme/gnome-shell", dst)
        ut = D.detect_user_theme()
        if ut.status != "ok":
            log("  ! user-theme extension: %s.  %s" % (ut.detail, ut.fix))
        self.set_shell_theme(meta["shell_dir"])

    def accent(self, art, meta):
        item = D.detect_accent()
        if item.status != "ok":
            log("  accent colour skipped: %s" % item.detail)
            return
        self.gset("org.gnome.desktop.interface", "accent-color", "'%s'" % meta["accent"])

    def icons(self, art, meta):
        cfg, st = get_config(), self.st
        cur = self.gget("org.gnome.desktop.interface", "icon-theme")
        cur_name = cur.strip("'")
        rec = meta.get("icons") or {}
        rec_theme = (rec.get("theme") or "").strip("'")
        if rec_theme and not B.is_our_icon_theme(rec_theme):
            log("  preset records icon theme %s: restoring it" % rec_theme)
            self.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % rec_theme)
            remove_all_overrides(st, self.dry)
            return
        if "hex" not in meta:
            log("  ! this preset has no palette colours: skipping icons")
            return
        base = current_icon_base(cur, st, cfg)
        if not find_icon_theme(base):
            log("  ! icon theme %r not found (looked in %s): skipping icons"
                % (base, ", ".join(str(d) for d in icon_theme_dirs())))
            return
        if not _HAVE_PIL:
            log("  note: Pillow is missing, icons with embedded bitmaps stay as in %s" % base)
        try:
            name, dest, status = generate_icon_theme(
                meta["hex"], meta["slug"], base, dry=self.dry, force=getattr(self, "force", False))
        except (OSError, RuntimeError) as e:
            log("  ! icon generation failed: %s" % e)
            return
        nfb = 0
        if not self.dry:
            try:
                nfb = int(json.loads((dest / ICON_STAMP).read_text()).get("fallbacks") or 0)
            except (OSError, ValueError):
                nfb = 0
        log("  %s %s (base %s)%s %s" % (status, name, base,
                                        " +%d app icon(s) from hicolor/pixmaps" % nfb if nfb else "", dest))
        # Regenerating the theme that is already active must not make --revert a no-op:
        # fall back to the original theme.  A different Wada theme is a fine revert target.
        if cur_name == name:
            self.settings.setdefault("org.gnome.desktop.interface icon-theme", "'%s'" % base)
        self.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % name)
        if not self.dry and cur_name == name and status != "cached":
            # same theme name: toggle so the shell/dock reloads the new files
            self.run(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme", "'%s'" % base])
            self.run(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme", "'%s'" % name])
        abs_items, _ = collect_abs_icons()
        sync_overrides(abs_items, st, cfg, dry=self.dry)
        if not self.dry:
            st["icons"] = {"base": base, "theme": name}
            prune_icon_themes({name, cur_name})
            log_audit(audit_icons(name, meta["hex"]))
            log("  roll back: %s --revert   (or: %s --icons-off)" % (B.APP_NAME, B.APP_NAME))

    def telegram(self, art, meta):
        src = Path(art) / meta.get("telegram", "telegram.tdesktop-theme")
        dst = data_dir() / "telegram" / B.file_name(meta["slug"], ".tdesktop-theme")
        if src.exists():
            self.copy(src, dst)
        else:
            log("  generate " + str(dst))
            if not self.dry:
                self.backup_file(dst)
                wp = Path(art) / meta.get("wallpaper", "wallpaper.png")
                render_telegram_theme(palette_from_meta(meta), dst,
                                      wallpaper=wp if wp.exists() else None)
            else:
                log("  [dry-run] generate + write " + str(dst))
        if self.no_open:
            log("  (not opening Telegram, --no-open)")
            return
        if self.dry:
            exe = detect_telegram()
            log("  [dry-run] open %s -- %s" % (exe or "xdg-open", dst))
            return
        open_telegram_theme(dst)

    # --- orchestration
    def apply(self, art, targets, st):
        meta = json.loads((art / "preset.json").read_text())
        self.st = st
        log("Applying %s -> %s" % (meta["label"], ", ".join(targets)))
        st_before = json.dumps(st)
        for name in TARGETS:
            if name in targets:
                log("[%s]" % name)
                if name in EDITOR_TARGETS:
                    self.editor(name, art, meta, st)
                else:
                    getattr(self, name.replace("-", "_"))(art, meta)
                self.targets.append(name)
        if not self.dry:
            self.bdir.mkdir(parents=True, exist_ok=True)
            (self.bdir / "manifest.json").write_text(json.dumps(
                {"ts": self.ts, "label": meta["label"], "targets": self.targets, "files": self.files,
                 "settings": self.settings, "state_before": json.loads(st_before),
                 "reverted": False}, indent=1))
        return meta

    def verify_shell(self):
        since = self.t0.strftime("%Y-%m-%d %H:%M:%S")
        r = self.run(["journalctl", "--user", "--since", since, "--no-pager", "-o", "cat", "/usr/bin/gnome-shell"])
        bad = [l for l in r.stdout.splitlines() if re.search(r"(CSS|stylesheet|Stylesheet|theme).*(error|Error|failed|Failed)|(error|Error).*(CSS|stylesheet)", l)]
        if bad:
            log("! gnome-shell reported CSS problems:")
            for l in bad[:8]:
                log("   " + l[:200])
        else:
            log("gnome-shell: no CSS errors in the journal since %s" % since)
        return bad


def icons_off(dry=False):
    """Back from a generated icon theme to the theme it was generated from."""
    cfg, st = get_config(), load_state()
    ap = Applier(dry)
    cur = ap.gget("org.gnome.desktop.interface", "icon-theme").strip("'")
    if not B.is_our_icon_theme(cur):
        log("icon theme is %r, not a generated %s theme: nothing to do" % (cur, B.APP_NAME))
        return 0
    base = cfg.icons_base or (st.get("icons") or {}).get("base")
    if not base:
        sys.exit("original icon theme unknown; run: gsettings set org.gnome.desktop.interface icon-theme <name>")
    ap.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % base)
    remove_all_overrides(st, dry)
    if not dry:
        st["icons"] = {"base": base, "theme": None}
        save_state(st)
    return 0


def restore_entries(ap, files, settings, dry, base_of):
    """files: path -> backup rel (or None = did not exist); base_of(path) -> backup dir for that entry."""
    for path, rel in files.items():
        if rel:
            log("  restore " + path)
            if not dry:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(base_of(path) / rel, path)
        elif Path(path).exists():
            log("  remove  %s (did not exist before)" % path)
            if not dry:
                Path(path).unlink()
    for k, v in settings.items():
        if k == "shell-theme":
            ap.set_shell_theme(v.strip("'") if v else "")
        elif v:
            schema, key = k.rsplit(" ", 1)
            log("  gsettings %s = %s" % (k, v))
            ap.run(["gsettings", "set", schema, key, v])


def revert(dry=False):
    bdir = data_dir() / "backups"
    cands = sorted(p for p in bdir.glob("*/manifest.json") if not json.loads(p.read_text()).get("reverted"))
    if not cands:
        log("nothing to revert")
        return 1
    mp = cands[-1]
    man = json.loads(mp.read_text())
    ap = Applier(dry)
    log("Reverting %s (backup %s)" % (man["label"], man["ts"]))
    restore_entries(ap, man["files"], man["settings"], dry, lambda path: mp.parent)
    ikey = "org.gnome.desktop.interface icon-theme"
    drop_overrides = ikey in man["settings"] and not theme_has_overrides(man["settings"][ikey])
    if not dry:
        st = load_state()
        if drop_overrides:
            remove_all_overrides(st)
        before = man["state_before"]
        st["current"], st["history"] = before["current"], before["history"]
        if not drop_overrides and "overrides" in before:
            st["overrides"] = before["overrides"]
        if before.get("icons") is not None:
            st["icons"] = before["icons"]
        else:
            st.pop("icons", None)
        save_state(st)
        man["reverted"] = True
        mp.write_text(json.dumps(man, indent=1))
    ap.verify_shell() if "shell" in man["targets"] else None
    return 0


def restore_original(dry=False):
    """Everything as it was before the first run: for each file / setting, the oldest recorded value wins."""
    mans = sorted((p for p in (data_dir() / "backups").glob("*/manifest.json")), key=lambda p: p.parent.name)
    if not mans:
        log("no backups found: nothing to restore")
        return 1
    files, owner, settings = {}, {}, {}
    for mp in mans:
        man = json.loads(mp.read_text())
        for path, rel in man["files"].items():
            if path not in files:
                files[path], owner[path] = rel, mp.parent
        for k, v in man["settings"].items():
            settings.setdefault(k, v)
    ap = Applier(dry)
    log("Restoring the original state from %d backup(s)" % len(mans))
    restore_entries(ap, files, settings, dry, lambda path: owner[path])
    if not dry:
        st = load_state()
        remove_all_overrides(st)
        st.update({"current": None, "history": [], "icons": {"base": None, "theme": None}})
        st.pop("overrides", None)
        save_state(st)
    return 0


# ------------------------------------------------------------------ preview
def sw(hexv, width=4):
    r, g, b = hex2rgb(hexv)
    return "\x1b[48;2;%d;%d;%dm%s\x1b[0m" % (r, g, b, " " * width)


def print_palette(meta, verbose=True):
    h = meta["hex"]
    names = meta.get("names", {})
    combo = meta.get("combo")
    log("%s%s: %s" % (meta["label"], "" if combo is None else "  (combination #%d)" % combo,
                      ", ".join(meta.get("combo_names", []))))
    if verbose:
        for r in list(ROLES) + [x for x in ("secondary", "tertiary") if x in h]:
            if r in h:
                c = contrast(h[r], h["bg"])
                log("  %s %-13s %s  %-26s %5.2f:1" % (sw(h[r], 6), r, h[r], names.get(r, ""), c))
    row = lambda roles: " ".join(sw(h[r], 3) for r in roles)
    log("  bg     " + row(["bg0", "bg2", "bg", "bg3", "raise1", "raise2", "slate", "plum"]) + "   fg " + sw(h["fg"], 3) + " accent " + sw(h["accent"], 3) + sw(h["accent_light"], 3))
    log("  normal " + row(["slate", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]))
    log("  bright " + row(["plum", "coral", "cobalt", "cursor", "salvia", "laelia", "calamine", "fg"]))


def meta_for_palette(p):
    return {"label": p["label"], "combo": p["combo"], "combo_names": p["combo_names"],
            "hex": p["hex"], "names": p["names"]}


# -------------------------------------------------------------- icon theme
# Opt-in "icons" target: take the icon theme in use (WhiteSur, Papirus, ...),
# map every colour in its SVGs (and embedded / plain PNGs, with Pillow) onto a
# duotone ramp of the palette, and write the result as ~/.local/share/icons/
# Wada-Icons-<slug>.  Symbolic icons are left alone (GTK recolours those itself).
# The generated theme holds the recoloured base files plus tinted copies of
# app icons that the base theme does not provide (looked up from installed
# .desktop files via hicolor and /usr/share/pixmaps).  Everything else, and
# any leftover hicolor overrides, resolves through Inherits=<base>,hicolor.
ICON_PREFIX = B.ICON_PREFIX
ICON_KEEP = 3               # generated themes kept on disk (newest first)
ICON_STAMP = ".%s-icons.json" % B.APP_NAME
ICON_VERSION = 3
_ICON_NAMED = {"white": "#ffffff", "black": "#000000", "gray": "#808080", "grey": "#808080",
               "silver": "#c0c0c0", "red": "#ff0000", "maroon": "#800000", "purple": "#800080",
               "teal": "#008080", "gold": "#ffd700", "orange": "#ffa500", "yellow": "#ffff00",
               "green": "#008000", "lime": "#00ff00", "blue": "#0000ff", "navy": "#000080",
               "aqua": "#00ffff", "cyan": "#00ffff", "fuchsia": "#ff00ff", "magenta": "#ff00ff",
               "olive": "#808000", "pink": "#ffc0cb", "brown": "#a52a2a"}
_RE_HEX = re.compile(r"(?<!url\()(?<!url\(')(?<!url\(\")(?<!href=\")(?<!href=')"
                     r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])")
_RE_RGB = re.compile(r"rgb(a?)\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
_RE_NAMED = re.compile(r"((?:fill|stroke|stop-color|flood-color|(?<![-\w])color)\s*[=:]\s*[\"']?\s*)("
                       + "|".join(_ICON_NAMED) + r")\b")
_RE_PNG = re.compile(r"((?:xlink:)?href=[\"'])data:image/png;base64,([^\"']+)([\"'])")


def icon_ramp(h):
    """Luminance (0..1) -> palette colour stops: shadows, accent in the middle, fg on top."""
    return [(0.00, h["raise1"]), (0.22, h["raise2"]), (0.38, h["accent_dark"]),
            (0.52, h["accent"]), (0.74, h["accent_light"]), (0.93, h["fg"]), (1.00, h["fg"])]


def icon_lut(h):
    """256 (r, g, b) entries indexed by luma byte."""
    stops = [(x, hex2rgb(c)) for x, c in icon_ramp(h)]
    lut = []
    for i in range(256):
        t, k = i / 255.0, 0
        while k < len(stops) - 2 and t > stops[k + 1][0]:
            k += 1
        (t0, c0), (t1, c1) = stops[k], stops[k + 1]
        f = 0.0 if t1 == t0 else max(0.0, min(1.0, (t - t0) / (t1 - t0)))
        lut.append(tuple(int(round(a + (b - a) * f)) for a, b in zip(c0, c1)))
    return lut


def _luma(r, g, b):
    return int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))


def tint_svg_text(text, lut, png_tint=None):
    """Recolour every colour literal in an SVG string; embedded PNGs through png_tint(bytes)."""
    def hex_sub(m):
        v = m.group(1)
        if len(v) == 3:
            v = "".join(c * 2 for c in v)
        r, g, b = lut[_luma(int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))]
        return "#%02x%02x%02x%s" % (r, g, b, v[6:])

    def rgb_sub(m):
        r, g, b = lut[_luma(*(min(255, int(x)) for x in m.group(2, 3, 4)))]
        return "rgb%s(%d,%d,%d" % (m.group(1), r, g, b)

    def named_sub(m):
        v = _ICON_NAMED[m.group(2)]
        r, g, b = lut[_luma(int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))]
        return "%s#%02x%02x%02x" % (m.group(1), r, g, b)

    def png_sub(m):
        import base64
        raw = base64.b64decode(re.sub(r"\s+", "", m.group(2)))
        out = png_tint(raw)
        return "%sdata:image/png;base64,%s%s" % (m.group(1), base64.b64encode(out).decode(), m.group(3))

    if png_tint:
        text = _RE_PNG.sub(png_sub, text)
    text = _RE_HEX.sub(hex_sub, text)
    text = _RE_RGB.sub(rgb_sub, text)
    return _RE_NAMED.sub(named_sub, text)


def tint_png_bytes(raw, lut):
    """Gradient-map a PNG through the ramp (alpha kept).  Needs Pillow."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    grey = im.convert("L")
    chans = [grey.point([c[k] for c in lut]) for k in range(3)]
    out = Image.merge("RGBA", chans + [im.getchannel("A")])
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def _is_symbolic(rel):
    parts = rel.replace("\\", "/").split("/")
    return "symbolic" in parts[:-1] or parts[-1].lower().rsplit(".", 1)[0].endswith("-symbolic") \
        or ".symbolic." in parts[-1].lower()


def _icon_job(job):
    src, dst, lut = job
    lut = [tuple(c) for c in lut]
    try:
        if src.endswith((".svg", ".svgz")):
            png = (lambda raw: tint_png_bytes(raw, lut)) if _HAVE_PIL else None
            if src.endswith(".svgz"):
                import gzip
                text = gzip.decompress(Path(src).read_bytes()).decode("utf-8", "surrogateescape")
            else:
                text = Path(src).read_text(encoding="utf-8", errors="surrogateescape")
            if png is None and _RE_PNG.search(text):
                return 0                                   # embedded raster, no Pillow: inherit base
            out = tint_svg_text(text, lut, png)
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_text(out, encoding="utf-8", errors="surrogateescape")
        else:
            if not _HAVE_PIL:
                return 0
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_bytes(tint_png_bytes(Path(src).read_bytes(), lut))
        return 1
    except Exception:
        return 0                                           # a broken file just falls back to the base


try:
    import PIL  # noqa: F401
    _HAVE_PIL = True
except ImportError:
    _HAVE_PIL = False


def icon_theme_dirs():
    out = [D.xdg_data_home() / "icons", home() / ".icons"] + [d / "icons" for d in D.system_data_dirs()]
    seen, res = set(), []
    for d in out:
        if str(d) not in seen:
            seen.add(str(d))
            res.append(d)
    return res


def find_icon_theme(name):
    for d in icon_theme_dirs():
        if (d / name / "index.theme").exists():
            return d / name
    return None


def icon_palette_hash(h, base, base_dir, abs_sig=None):
    import hashlib
    try:
        stamp = int((Path(base_dir) / "index.theme").stat().st_mtime)
    except OSError:
        stamp = 0
    return hashlib.sha1(json.dumps([ICON_VERSION, base, stamp, icon_ramp(h), _HAVE_PIL, abs_sig or []]).encode()).hexdigest()[:16]


def make_index_theme(base_index, base, slug):
    """Copy the base's directory layout; point Inherits at the base and hicolor."""
    out, seen_hdr = [], False
    for line in base_index.splitlines():
        key = line.split("=", 1)[0].strip()
        if line.strip() == "[Icon Theme]":
            seen_hdr = True
        elif line.startswith("[") and seen_hdr:
            seen_hdr = False
        if seen_hdr and key in ("Name", "Comment", "Inherits", "Example"):
            if key == "Example":
                out.append(line)
            continue
        out.append(line)
        if seen_hdr and line.strip() == "[Icon Theme]":
            out += ["Name=%s Icons (%s)" % (B.LABEL_PREFIX, slug),
                    "Comment=%s recoloured to the %s palette %s" % (base, B.APP_NAME, slug),
                    "Inherits=%s,hicolor" % base]
    return "\n".join(out) + "\n"



EXTRA_DATA_DIRS = ("/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop")


def xdg_data_dirs():
    """XDG data dirs (user first) plus the flatpak / snap export dirs even when the session env lacks them."""
    out, seen = [], set()
    extra = [D.xdg_data_home() / "flatpak/exports/share"] if EXTRA_DATA_DIRS else []
    for d in D.xdg_data_dirs() + extra + [Path(x) for x in EXTRA_DATA_DIRS]:
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def desktop_application_dirs():
    dirs = [d / "applications" for d in xdg_data_dirs()]
    extra = [D.xdg_data_home() / "applications"]
    out, seen = [], set()
    for d in dirs + extra:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def desktop_entry_icon(text):
    """Icon= from the [Desktop Entry] group (absolute paths included; localization keys ignored)."""
    in_entry = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_entry = s == "[Desktop Entry]"
            continue
        if in_entry and s.startswith("Icon=") and not s.startswith("Icon["):
            return s.split("=", 1)[1].strip() or None
    return None


def installed_desktop_icons():
    """Unique Icon names from installed .desktop files.  Absolute Icon= paths are skipped."""
    names, seen = [], set()
    for d in desktop_application_dirs():
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            icon = desktop_entry_icon(text)
            if not icon or icon.startswith("/") or icon.startswith("file:"):
                continue
            icon = re.sub(r"\.(png|svg|svgz|xpm)$", "", icon, flags=re.I)
            if icon and icon not in seen:
                seen.add(icon)
                names.append(icon)
    return names


def hicolor_roots():
    roots = [D.xdg_data_home() / "icons/hicolor", home() / ".icons/hicolor"]
    for d in xdg_data_dirs():
        roots.append(d / "icons" / "hicolor")
    out, seen = [], set()
    for r in roots:
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def pixmap_dirs():
    dirs = [D.xdg_data_home() / "pixmaps", home() / ".pixmaps"]
    for d in xdg_data_dirs():
        dirs.append(d / "pixmaps")
    out, seen = [], set()
    for r in dirs:
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def base_theme_icon_names(base_dir):
    """Icon names the base theme itself provides (non-symbolic svg/png, including symlinks)."""
    names = set()
    base_dir = Path(base_dir)
    for p in base_dir.rglob("*"):
        if not p.suffix.lower() in (".svg", ".png", ".svgz"):
            continue
        rel = str(p.relative_to(base_dir))
        if _is_symbolic(rel):
            continue
        names.add(p.stem)
    return names


def _pixmap_dest_rel(name, src):
    ext = Path(src).suffix.lower()
    if ext == ".svg":
        return "scalable/apps/%s.svg" % name
    size = None
    if _HAVE_PIL:
        try:
            from PIL import Image
            with Image.open(src) as im:
                w, h = im.size
            if w == h and w > 0:
                size = w
        except Exception:
            size = None
    if size:
        return "%dx%d/apps/%s.png" % (size, size, name)
    return "scalable/apps/%s.png" % name


def theme_parents(base_dir):
    """Inherits= chain of an icon theme as dirs (hicolor excluded), nearest first."""
    out, seen, todo = [], {Path(base_dir).name}, [Path(base_dir)]
    while todo:
        cur = todo.pop(0)
        try:
            text = (cur / "index.theme").read_text(errors="replace")
        except OSError:
            continue
        m = re.search(r"^Inherits\s*=\s*(.+)$", text, re.M)
        for n in (m.group(1).split(",") if m else []):
            n = n.strip()
            if n and n not in seen and n.lower() != "hicolor":
                seen.add(n)
                d = find_icon_theme(n)
                if d:
                    out.append(d)
                    todo.append(d)
    return out


_ICON_EXTS = (".png", ".svg", ".svgz")


def index_icon_files(roots, wanted):
    """One walk per root: {name: [(rel, src), ...]} for the wanted names.  The same relative path
    in several roots resolves to the first root (so a user hicolor file beats the system one)."""
    found, seen = {}, set()
    for root in roots:
        if not Path(root).is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for fn in files:
                stem, ext = os.path.splitext(fn)
                if stem not in wanted or ext.lower() not in _ICON_EXTS:
                    continue
                src = os.path.join(dirpath, fn)
                rel = os.path.relpath(src, root).replace("\\", "/")
                if _is_symbolic(rel) or (stem, rel) in seen:
                    continue
                seen.add((stem, rel))
                found.setdefault(stem, []).append((rel, src))
    return found


def find_fallback_icons(name, have_base=None, extra_roots=()):
    """Locations of an icon the base theme lacks: parent themes, hicolor (user first), then pixmaps.

    Returns a list of (dest_relative_path, source_path).  The first root that has the icon wins,
    so a user hicolor override beats the system one.
    """
    if have_base is not None and name in have_base:
        return []
    got = index_icon_files(list(extra_roots), {name}).get(name) or index_icon_files(hicolor_roots(), {name}).get(name)
    if got:
        return got
    for d in pixmap_dirs():
        for ext in (".svg", ".png"):
            src = d / (name + ext)
            if src.is_file():
                return [(_pixmap_dest_rel(name, src), str(src))]
    return []


_ICON_CONTEXT = {
    "apps": "Applications", "places": "Places", "actions": "Actions",
    "mimes": "MimeTypes", "devices": "Devices", "categories": "Categories",
    "status": "Status", "emblems": "Emblems", "emotes": "Emotes",
    "animations": "Animations", "preferences": "Applications",
}


def icon_dir_spec(rel):
    """index.theme section for a directory such as 128x128/apps or scalable/apps."""
    rel = rel.replace("\\", "/").strip("/")
    context, size_tok = "Applications", None
    for p in rel.split("/"):
        if p in _ICON_CONTEXT:
            context = _ICON_CONTEXT[p]
        elif p == "scalable" or re.match(r"^\d", p):
            size_tok = p
    header = "[%s]\n" % rel
    if size_tok == "scalable" or size_tok is None:
        return header + "Size=64\nContext=%s\nType=Scalable\nMinSize=8\nMaxSize=512\n" % context
    m = re.match(r"^(\d+)(?:x(\d+))?(?:@(\d+)x)?$", size_tok or "")
    size = int(m.group(1)) if m else 64
    scale = int(m.group(3) or 1) if m else 1
    out = header + "Size=%d\nContext=%s\nType=Fixed\n" % (size, context)
    if scale > 1:
        out += "Scale=%d\n" % scale
    return out


def add_theme_directories(index_text, rel_dirs):
    """Append newly used icon directories to Directories= and add their sections."""
    rel_dirs = [d.replace("\\", "/").strip("/") for d in rel_dirs if d]
    listed = set()
    for line in index_text.splitlines():
        if line.startswith("Directories=") or line.startswith("ScaledDirectories="):
            listed.update(x.strip() for x in line.split("=", 1)[1].split(",") if x.strip())
    fresh, seen = [], set()
    for d in rel_dirs:
        if d not in listed and d not in seen:
            seen.add(d)
            fresh.append(d)
    if not fresh:
        return index_text
    scaled = [d for d in fresh if "@" in d.split("/")[0]]
    fixed = [d for d in fresh if d not in scaled]
    lines = index_text.splitlines()

    def append_csv(key, items):
        if not items:
            return
        for i, line in enumerate(lines):
            if line.startswith(key + "="):
                sep = "" if line.endswith("=") or line.endswith(",") else ","
                lines[i] = line + sep + ",".join(items)
                return
        lines.append("%s=%s" % (key, ",".join(items)))

    append_csv("Directories", fixed)
    append_csv("ScaledDirectories", scaled)
    body = "\n".join(lines).rstrip() + "\n\n"
    for d in fresh:
        body += icon_dir_spec(d) + "\n"
    return body


def collect_fallback_jobs(base_dir, dest_root, lut):
    """Jobs and destination directories for app icons the base theme itself lacks: they come from the
    base's parent themes, hicolor (also flatpak/snap exports) or pixmaps -- never left to resolve untinted."""
    have = base_theme_icon_names(base_dir)
    wanted = {n for n in installed_desktop_icons() if n not in have}
    jobs, dirs = [], set()
    found = index_icon_files(theme_parents(base_dir), wanted)       # parent themes beat hicolor, as in GTK
    found.update(index_icon_files(hicolor_roots(), wanted - set(found)))
    for name in sorted(wanted):
        got = found.get(name)
        if not got:
            for d in pixmap_dirs():
                for ext in (".svg", ".png"):
                    src = d / (name + ext)
                    if src.is_file() and not got:
                        got = [(_pixmap_dest_rel(name, src), str(src))]
        for rel, src in got or []:
            rel = _svgz_rel(rel)
            jobs.append((src, str(Path(dest_root) / rel), lut))
            dirs.add(str(Path(rel).parent).replace("\\", "/"))
    return jobs, dirs


# ------------------------------------------- desktop entries, absolute Icon= paths
OVERRIDE_MARK = "X-%s-Override=true" % B.LABEL_PREFIX


def parse_desktop_entry(text):
    """Unlocalised keys of the [Desktop Entry] group."""
    out, inside = {}, False
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            inside = t == "[Desktop Entry]"
            continue
        if inside and "=" in t and not t.startswith("#"):
            k, v = t.split("=", 1)
            if "[" not in k:
                out.setdefault(k.strip(), v.strip())
    return out


def desktop_visible(entry):
    if entry.get("Type", "Application") != "Application":
        return False
    if entry.get("NoDisplay", "").lower() == "true" or entry.get("Hidden", "").lower() == "true":
        return False
    only = [x for x in entry.get("OnlyShowIn", "").split(";") if x]
    not_in = [x for x in entry.get("NotShowIn", "").split(";") if x]
    return (not only or "GNOME" in only) and "GNOME" not in not_in


def scan_desktop_entries():
    """(effective, originals): {desktop id: {path, text, entry}}.  effective = what the shell sees
    (user dir first); originals skips our own overrides, i.e. the entry as the app shipped it."""
    effective, originals = {}, {}
    for d in desktop_application_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            try:
                text = f.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            rec = {"path": f, "text": text, "entry": parse_desktop_entry(text)}
            effective.setdefault(f.name, rec)
            if OVERRIDE_MARK not in text:
                originals.setdefault(f.name, rec)
    return effective, originals


def abs_icon_path(icon):
    if icon.startswith("file://"):
        return icon[7:]
    return icon if icon.startswith("/") else None


def override_icon_name(desktop_id):
    return "%s-app-%s" % (B.FILE_PREFIX, re.sub(r"[^A-Za-z0-9_.-]", "-", desktop_id[:-8] if desktop_id.endswith(".desktop") else desktop_id))


def collect_abs_icons():
    """Visible apps whose Icon= is an absolute path: [{id, name, src, rel, path}] plus leftovers [(id, reason)]."""
    _, originals = scan_desktop_entries()
    todo, left = [], []
    for did, rec in sorted(originals.items()):
        e = rec["entry"]
        ap = abs_icon_path(e.get("Icon", ""))
        if not ap or not desktop_visible(e):
            continue
        try:
            src = os.path.realpath(ap)
        except OSError:
            src = ap
        ext = os.path.splitext(src)[1].lower()
        if not os.path.isfile(src):
            left.append((did, "icon file %s does not exist" % ap))
        elif ext not in _ICON_EXTS:
            left.append((did, "unsupported icon format %s" % (ext or "?")))
        else:
            name = override_icon_name(did)
            rel = "scalable/apps/%s.svg" % name if ext in (".svg", ".svgz") else _pixmap_dest_rel(name, src)
            todo.append({"id": did, "name": name, "src": src, "rel": rel, "path": str(rec["path"])})
    return todo, left


def desktop_override_text(text, new_icon, orig_path):
    """The original .desktop text with only Icon= changed, plus a marker line."""
    out, inside, done = [], False, False
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            if inside and not done:
                out.append("Icon=" + new_icon)
                done = True
            inside = t == "[Desktop Entry]"
            out.append(line)
            if inside:
                out.append(OVERRIDE_MARK)
            continue
        if inside and re.match(r"^Icon\s*=", line):
            if not done:
                out.append("Icon=" + new_icon)
                done = True
            continue
        out.append(line)
    if inside and not done:
        out.append("Icon=" + new_icon)
    head = "# %s: icon recoloured by %s (original: %s). Removed by `%s --icons-off` / --revert.\n" % (
        B.APP_NAME, B.APP_NAME, orig_path, B.APP_NAME)
    return head + "\n".join(out) + "\n"


def remove_override(entry, dry=False):
    """entry: {"path", "orig"} (or a plain path).  Restores a backed-up user file, else deletes ours."""
    if not isinstance(entry, dict):
        entry = {"path": entry, "orig": None}
    path = Path(entry["path"])
    if not path.exists():
        return
    try:
        if OVERRIDE_MARK not in path.read_text(encoding="utf-8", errors="surrogateescape"):
            return                                   # not ours any more: never touch it
    except OSError:
        return
    if entry.get("orig") and Path(entry["orig"]).exists():
        log("  restore " + str(path))
        if not dry:
            shutil.copy2(entry["orig"], path)
    else:
        log("  remove  %s (icon override)" % path)
        if not dry:
            path.unlink()


def sync_overrides(abs_items, st, cfg, dry=False):
    """Write user-local .desktop overrides for apps with absolute icon paths (tracked in st["overrides"]).
    Returns (written, skipped[(id, reason)])."""
    user_apps = D.xdg_data_home() / "applications"
    edit_user = bool(D.cfg_get(cfg, "icons", "edit_user_desktop", default=False))
    tracked = {e["path"]: e for e in known_overrides(st)}
    wanted, written, skipped = {}, [], []
    for it in abs_items:
        target = user_apps / it["id"]
        orig = Path(it["path"])
        entry = {"path": str(target), "orig": None}
        if target.exists() and OVERRIDE_MARK not in target.read_text(encoding="utf-8", errors="surrogateescape"):
            if not edit_user:
                skipped.append((it["id"], "your own %s with an absolute icon path (set [icons] edit_user_desktop = true to allow a backed-up edit)" % target))
                continue
            keep = data_dir() / "desktop-backups" / it["id"]
            if not keep.exists() and not dry:
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, keep)
            entry["orig"] = str(keep)
        elif str(target) in tracked:
            entry["orig"] = tracked[str(target)].get("orig")
        text = orig.read_text(encoding="utf-8", errors="surrogateescape")
        new = desktop_override_text(text, it["name"], orig)
        log("  override %s -> Icon=%s" % (target, it["name"]))
        if not dry:
            user_apps.mkdir(parents=True, exist_ok=True)
            target.write_text(new, encoding="utf-8", errors="surrogateescape")
        wanted[str(target)] = entry
        written.append(it["id"])
    for path, entry in tracked.items():
        if path not in wanted:
            remove_override(entry, dry)
    if not dry:
        st["overrides"] = list(wanted.values())
    return written, skipped


def abs_icons_signature(items):
    sig = []
    for it in items:
        try:
            stt = os.stat(it["src"])
            sig.append([it["name"], it["src"], stt.st_size, int(stt.st_mtime)])
        except OSError:
            sig.append([it["name"], it["src"], 0, 0])
    return sig


def generate_icon_theme(palette_hex, slug, base, dry=False, force=False):
    """Build (or reuse) $XDG_DATA_HOME/icons/<Prefix>Icons-<slug>.  Returns (name, dir, status)."""
    base_dir = find_icon_theme(base)
    if not base_dir:
        raise FileNotFoundError("icon theme %r not found in %s" % (base, ", ".join(map(str, icon_theme_dirs()))))
    name = ICON_PREFIX + slug
    dest = D.xdg_data_home() / "icons" / name
    abs_items, _ = collect_abs_icons()
    sig = icon_palette_hash(palette_hex, base, base_dir, abs_icons_signature(abs_items))
    stamp = dest / ICON_STAMP
    if not force and stamp.exists():
        try:
            if json.loads(stamp.read_text()).get("sig") == sig:
                return name, dest, "cached"
        except ValueError:
            pass
    if dry:
        return name, dest, "would-generate"
    tmp = dest.with_name(name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    lut = icon_lut(palette_hex)
    jobs, links, made = [], [], 0
    for d, dirs, files in os.walk(base_dir):
        rel_d = os.path.relpath(d, base_dir)
        rel_d = "" if rel_d == "." else rel_d
        for dn in list(dirs):
            full = os.path.join(d, dn)
            rel = os.path.join(rel_d, dn)
            if os.path.islink(full):
                dirs.remove(dn)
                if not _is_symbolic(rel + "/x"):
                    links.append((rel, os.readlink(full), True))
            elif _is_symbolic(rel + "/x"):
                dirs.remove(dn)
            else:
                (tmp / rel).mkdir(parents=True, exist_ok=True)
        for fn in files:
            rel = os.path.join(rel_d, fn)
            full = os.path.join(d, fn)
            low = fn.lower()
            if _is_symbolic(rel) or not low.endswith(_ICON_EXTS):
                continue
            if os.path.islink(full):
                links.append((rel, os.readlink(full), False))
            else:
                jobs.append((full, str(tmp / _svgz_rel(rel)), lut))
    fb_jobs, fb_dirs = collect_fallback_jobs(base_dir, tmp, lut)
    jobs.extend(fb_jobs)
    for it in abs_items:
        jobs.append((it["src"], str(tmp / it["rel"]), lut))
        fb_dirs.add(str(Path(it["rel"]).parent).replace("\\", "/"))
    import multiprocessing
    nproc = max(1, min(8, os.cpu_count() or 1))
    if len(jobs) > 200 and nproc > 1:
        with multiprocessing.get_context("fork").Pool(nproc) as pool:
            made = sum(pool.imap_unordered(_icon_job, jobs, chunksize=64))
    else:
        made = sum(_icon_job(j) for j in jobs)
    # symlinks: keep relative ones whose target we generated; anything else (absolute, svgz, dangling)
    # becomes a tinted copy of the file it resolves to, so it can never fall through to the base untinted
    kept, extra = 0, []
    for rel, target, is_dir in links:
        link = tmp / _svgz_rel(rel)
        link.parent.mkdir(parents=True, exist_ok=True)
        real = os.path.realpath(os.path.join(base_dir, rel))
        if is_dir and not os.path.isabs(target):
            try:
                link.symlink_to(target)
                kept += 1
            except OSError:
                pass
            continue
        if not is_dir and not os.path.isabs(target) and not target.lower().endswith(".svgz"):
            tgt = os.path.normpath(os.path.join(os.path.dirname(link), target))
            if os.path.exists(tgt) and os.path.commonpath([tgt, str(tmp)]) == str(tmp):
                try:
                    link.symlink_to(target)
                    kept += 1
                    continue
                except OSError:
                    pass
        if not is_dir and os.path.isfile(real) and real.lower().endswith(_ICON_EXTS) and not _is_symbolic(rel):
            extra.append((real, str(link), lut))
    made += sum(_icon_job(j) for j in extra)
    index = make_index_theme((base_dir / "index.theme").read_text(), base, slug)
    (tmp / "index.theme").write_text(add_theme_directories(index, fb_dirs))
    stamp_t = tmp / ICON_STAMP
    stamp_t.write_text(json.dumps({"sig": sig, "base": base, "slug": slug, "files": made, "links": kept,
                                   "fallbacks": len(fb_jobs), "overrides": len(abs_items),
                                   "ts": time.strftime("%Y-%m-%d %H:%M:%S")}))
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    cache_tool = D.detect_icon_cache_tool().data.get("bin")
    if cache_tool:
        subprocess.run([cache_tool, "-q", "-f", "-t", str(dest)], capture_output=True, timeout=300)
    return name, dest, "generated"


def _svgz_rel(rel):
    return rel[:-5] + ".svg" if rel.lower().endswith(".svgz") else rel


def theme_has_overrides(name):
    d = find_icon_theme((name or "").strip("'"))
    try:
        return bool(d and int(json.loads((d / ICON_STAMP).read_text()).get("overrides") or 0))
    except (OSError, ValueError):
        return False


def known_overrides(st):
    """Tracked overrides plus any marker file in the user applications dir (self-healing if the state was lost)."""
    out = {e["path"]: e for e in st.get("overrides", []) if isinstance(e, dict)}
    d = D.xdg_data_home() / "applications"
    for f in sorted(d.glob("*.desktop")) if d.is_dir() else []:
        if str(f) in out:
            continue
        try:
            if OVERRIDE_MARK in f.read_text(encoding="utf-8", errors="surrogateescape"):
                keep = data_dir() / "desktop-backups" / f.name
                out[str(f)] = {"path": str(f), "orig": str(keep) if keep.exists() else None}
        except OSError:
            pass
    return list(out.values())


def remove_all_overrides(st, dry=False):
    for e in known_overrides(st):
        remove_override(e, dry)
    if not dry:
        st["overrides"] = []


def _ramp_buckets(lut):
    b = set()
    for r, g, bl in lut:
        for dr in (-1, 0, 1):
            for dg in (-1, 0, 1):
                for db in (-1, 0, 1):
                    b.add(((r >> 4) + dr, (g >> 4) + dg, (bl >> 4) + db))
    return b


def off_ramp_fraction(path, buckets):
    """Share of opaque pixels whose colour is not on the palette ramp (None when it cannot be rendered)."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), 48, 48)
    except Exception:
        return None
    px, n, rs, w_, h_ = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride(), pb.get_width(), pb.get_height()
    tot = off = 0
    for y in range(h_):
        row = y * rs
        for x in range(w_):
            i = row + x * n
            if n == 4 and px[i + 3] < 200:
                continue
            tot += 1
            if ((px[i] >> 4), (px[i + 1] >> 4), (px[i + 2] >> 4)) not in buckets:
                off += 1
    return off / tot if tot else 0.0


OFF_RAMP_LIMIT = 0.15


def audit_icons(theme, palette_hex=None):
    """Resolve the icon of every visible app through GTK against `theme`.  Rows: (id, name, icon, resolved, status)
    with status tinted | off-ramp | base | missing | absolute (+ reason).  None when GTK bindings are missing."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except Exception:
        return None
    theme = (theme or "").strip("'")
    gen = find_icon_theme(theme)
    t = Gtk.IconTheme()
    t.set_search_path([str(d) for d in icon_theme_dirs()])
    t.set_custom_theme(theme)
    buckets = _ramp_buckets(icon_lut(palette_hex)) if palette_hex else None
    _, left = collect_abs_icons()
    reasons = dict(left)
    effective, originals = scan_desktop_entries()
    rows = []
    for did, rec in sorted(effective.items()):
        e = rec["entry"]
        if not desktop_visible(e):
            continue
        icon, name = e.get("Icon", ""), e.get("Name", did)
        if not icon:
            rows.append((did, name, icon, None, "missing: no Icon= key"))
            continue
        ap = abs_icon_path(icon)
        if ap:
            why = reasons.get(did) or ("user-owned .desktop, left alone" if str(rec["path"]).startswith(str(D.xdg_data_home()))
                                       else "no override written")
            rows.append((did, name, icon, ap, "absolute: " + why))
            continue
        info = t.lookup_icon(icon, 64, 0)
        path = info.get_filename() if info else None
        if not path:
            rows.append((did, name, icon, None, "missing: not found in the theme chain"))
        elif gen and Path(path).resolve().is_relative_to(gen.resolve()):
            frac = off_ramp_fraction(path, buckets) if buckets else None
            if frac is not None and frac > OFF_RAMP_LIMIT:
                rows.append((did, name, icon, path, "off-ramp: %d%% of pixels outside the palette ramp" % round(frac * 100)))
            else:
                rows.append((did, name, icon, path, "tinted"))
        else:
            rows.append((did, name, icon, path, "base: resolved outside the generated theme"))
    return rows


def log_audit(rows, limit=25):
    if rows is None:
        log("  icon audit skipped: python3 GTK bindings (gi) not available")
        return
    ok = sum(1 for r in rows if r[4] == "tinted")
    log("  icon audit: %d of %d visible apps resolve to tinted icons" % (ok, len(rows)))
    for r in [r for r in rows if r[4] != "tinted"][:limit]:
        log("    - %-34s Icon=%s -> %s" % (r[0], r[2][:40], r[4]))


def prune_icon_themes(keep_names, limit=ICON_KEEP):
    base = D.xdg_data_home() / "icons"
    gen = sorted((p for pre in [ICON_PREFIX] + B.LEGACY_ICON_PREFIXES for p in base.glob(pre + "*")
                  if p.is_dir() and not p.name.endswith(".tmp")),
                 key=lambda p: p.stat().st_mtime, reverse=True)
    kept = 0
    for p in gen:
        if p.name in keep_names or kept < limit:
            kept += 1 if p.name not in keep_names else 0
            continue
        shutil.rmtree(p, ignore_errors=True)


def current_icon_base(cur_theme, st, cfg):
    """The theme to recolour: config.icons_base, else the theme in use (never one of ours)."""
    if cfg.icons_base:
        return cfg.icons_base
    cur = (cur_theme or "").strip().strip("'")
    if B.is_our_icon_theme(cur):
        return (st.get("icons") or {}).get("base") or "Adwaita"
    return cur or "Adwaita"


# --------------------------------------------------------------- selection
class WadaSource:
    """Sanzo Wada combinations (348)."""
    name = "wada"

    def __init__(self, colors, combos):
        self.colors, self.combos = colors, combos

    def pick(self, args, st, rng):
        combos, colors = self.combos, self.colors
        if args.combo is not None:
            if args.combo not in combos:
                sys.exit("no such combination: %s (1..%d)" % (args.combo, max(combos)))
            return derive_palette(args.combo, combos[args.combo], colors, rng.randrange(1 << 31))
        nums = list(combos)
        if args.name:
            q = args.name.lower()
            nums = [n for n in nums if any(q in c["name"].lower() for c in combos[n])]
            if not nums:
                sys.exit("no combination has a colour matching %r" % args.name)
        seen = set(st.get("seen", []))
        fresh = [n for n in nums if n not in seen] or nums
        rng.shuffle(fresh)
        fallback = None
        for n in fresh[:600]:
            p = derive_palette(n, combos[n], colors, rng.randrange(1 << 31))
            if validate_palette(p):
                continue
            if too_similar(p, st.get("history", [])):
                fallback = fallback or p
                continue
            return p
        if fallback:
            return fallback
        sys.exit("could not derive a valid palette")


class ColorSource:
    """One main colour (--color HEX, or random) -> algorithmic palette."""
    name = "color"

    def __init__(self, colors):
        self.colors = colors

    def pick(self, args, st, rng):
        want = getattr(args, "color", None)
        if want and str(want).lower() != "random":
            try:
                return derive_color_palette(want, self.colors)
            except ValueError as e:
                sys.exit(str(e))
        fallback = None
        for _ in range(400):
            p = derive_color_palette(random_seed_color(rng), self.colors)
            if validate_palette(p):
                continue
            if too_similar(p, st.get("history", [])):
                fallback = fallback or p
                continue
            return p
        if fallback:
            return fallback
        sys.exit("could not derive a valid palette")


SOURCES = ("wada", "color", "mixed")


def choose_source(args, cfg, rng):
    """'wada' or 'color'.  --color/--random-color and --combo/--name pin the
    source; otherwise --source, then config.source, then wada."""
    if getattr(args, "color", None):
        return "color"
    if args.combo is not None or args.name:
        return "wada"
    src = getattr(args, "source", None) or (cfg.source if cfg else "wada") or "wada"
    if src == "mixed":
        return rng.choice(["wada", "color"])
    return src


def pick_palette(args, colors, combos, st, cfg=None):
    if getattr(args, "random_color", False) and not getattr(args, "color", None):
        args.color = "random"
    rng = random.Random(args.seed) if args.seed is not None else random.SystemRandom()
    src = choose_source(args, cfg or get_config(), rng)
    if src == "color":
        return ColorSource(colors).pick(args, st, rng)
    return WadaSource(colors, combos).pick(args, st, rng)


# ----------------------------------------------------------- telegram theme
TD_COLOR = re.compile(r"^([A-Za-z0-9_]+)\s*:\s*([^;]+);", re.M)
# Official night.tdesktop-theme reference colours (used only to classify tokens).
_NIGHT_BG, _NIGHT_FG, _NIGHT_ACCENT = "#17212b", "#f5f5f5", "#5288c1"

# Keys whose value should be a specific palette role (overrides hex remapping).
TELEGRAM_KEY_ROLE = {
    "windowBg": "bg", "windowFg": "fg", "windowFgOver": "fg",
    "windowBoldFg": "fg", "windowBoldFgOver": "fg",
    "windowBgActive": "accent", "windowFgActive": "fg",
    "windowActiveTextFg": "accent_light", "windowShadowFgFallback": "bg",
    "activeButtonBg": "accent", "activeButtonBgOver": "accent_hover",
    "activeButtonBgRipple": "accent_dark", "activeButtonFg": "fg",
    "activeButtonFgOver": "fg", "activeButtonSecondaryFg": "accent_light",
    "activeLineFg": "accent_light", "activeLineFgError": "red",
    "lightButtonBg": "bg", "lightButtonFg": "accent_light",
    "attentionButtonFg": "red", "attentionButtonFgOver": "coral",
    "menuBg": "bg", "menuBgOver": "raise1", "menuBgRipple": "bg3",
    "menuIconFg": "plum", "menuIconFgOver": "fg",
    "titleBg": "bg2", "titleBgActive": "bg2", "titleFg": "fg", "titleFgActive": "fg",
    "boxBg": "bg", "boxTextFg": "fg", "boxTitleFg": "fg", "boxSearchBg": "bg3",
    "dialogsBg": "bg", "dialogsBgOver": "bg3", "dialogsBgActive": "accent",
    "dialogsNameFg": "fg", "dialogsNameFgOver": "fg", "dialogsNameFgActive": "fg",
    "dialogsTextFg": "mineral", "dialogsTextFgOver": "mineral", "dialogsTextFgActive": "fg",
    "dialogsDateFg": "plum", "dialogsUnreadBg": "accent", "dialogsUnreadFg": "fg",
    "dialogsOnlineBadgeFg": "accent_light",
    "topBarBg": "bg2", "emojiPanBg": "bg", "emojiPanHeaderBg": "bg2",
    "msgInBg": "bg3", "msgInBgSelected": "raise2",
    "msgOutBg": "raise2", "msgOutBgSelected": "slate",
    "historyTextInFg": "fg", "historyTextOutFg": "fg",
    "historyTextInFgSelected": "fg", "historyTextOutFgSelected": "fg",
    "historyLinkInFg": "accent_light", "historyLinkOutFg": "accent_light",
    "historyComposeAreaBg": "bg2", "historyComposeAreaFg": "fg",
    "historyComposeIconFg": "plum", "historySendIconFg": "accent_light",
    "historyReplyBg": "bg2", "historyPinnedBg": "bg2",
    "sideBarBg": "bg2", "sideBarBgActive": "raise1", "sideBarBgRipple": "bg3",
    "sideBarTextFg": "fg", "sideBarTextFgActive": "fg",
    "sideBarIconFg": "plum", "sideBarIconFgActive": "accent_light",
    "sideBarBadgeBg": "accent",
    "mainMenuBg": "bg", "mainMenuCoverBg": "bg2", "mainMenuCoverFg": "fg",
    "filterInputInactiveBg": "bg3", "filterInputActiveBg": "bg3",
    "msgInServiceFg": "accent_light", "msgOutServiceFg": "fg",
    "msgInDateFg": "plum", "msgOutDateFg": "plum",
    "msgServiceBg": "raise1", "msgServiceFg": "fg",
    "historyToDownBg": "raise1", "searchedBarBg": "bg3",
    "contactsBg": "bg", "contactsBgOver": "bg3", "contactsNameFg": "fg",
    "introBg": "bg", "layerBg": "bg", "notificationBg": "bg2",
}


def parse_tdesktop_colors(text):
    return {m.group(1): m.group(2).strip() for m in TD_COLOR.finditer(text)}


def _night_role(hexv):
    """Classify an official night-theme colour into a palette role."""
    base = hexv[:7]
    L = lab(base)[0]
    hh, _, _ = hsl(base)
    c = chroma(base)
    if L < 6 and c < 8:
        return "black"
    if L >= 85 or (c < 12 and L >= 80):
        return "fg"
    if hue_dist(hh, 0) <= 20 and c > 25:
        return "coral" if L > 55 else "red"
    if hue_dist(hh, 130) <= 40 and c > 20:
        return "cobalt" if L > 55 else "green"
    if hue_dist(hh, 46) <= 25 and c > 20:
        return "cursor" if L > 65 else "yellow"
    if hue_dist(hh, 308) <= 35 and c > 20:
        return "laelia" if L > 55 else "magenta"
    if hue_dist(hh, 200) <= 55 and c > 16:
        if L >= 65:
            return "accent_light"
        if L >= 45:
            return "accent_hover"
        if L >= 32:
            return "accent"
        return "accent_dark"
    ramp = ((8, "bg0"), (11, "bg2"), (14, "bg"), (18, "bg3"), (23, "raise1"),
            (29, "raise2"), (36, "slate"), (48, "plum"), (62, "mineral"),
            (74, "white"), (86, "fg2"), (101, "fg"))
    for lim, role in ramp:
        if L < lim:
            return role
    return "fg"


# Bubble shadows draw a differently coloured strip under every message; make each one the
# same colour as its bubble (an alias, so it follows the palette) and the strip disappears.
TELEGRAM_SHADOW_ALIAS = {
    "msgInShadow": "msgInBg", "msgInShadowSelected": "msgInBgSelected",
    "msgOutShadow": "msgOutBg", "msgOutShadowSelected": "msgOutBgSelected",
}


def render_tdesktop_colors(p):
    keys = json.loads((SCRIPT_DIR / "templates/tdesktop-keys.json").read_text())
    hx = dict(p["hex"])
    hx["black"] = "#000000"
    lines = ["// Wada theme: %s" % p.get("label", p.get("slug", ""))]
    for k in keys:
        name = k["name"]
        if name in TELEGRAM_SHADOW_ALIAS:
            lines.append("%s: %s;" % (name, TELEGRAM_SHADOW_ALIAS[name]))
        elif name in TELEGRAM_KEY_ROLE:
            lines.append("%s: %s;" % (name, hx[TELEGRAM_KEY_ROLE[name]]))
        elif "alias" in k:
            lines.append("%s: %s;" % (name, k["alias"]))
        else:
            lines.append("%s: %s;" % (name, hx[k["role"]]))
    return "\n".join(lines) + "\n"


def telegram_background_bytes(p, wallpaper=None, size=(1920, 1280)):
    """Return (filename, bytes): a plain chat background in the theme's bg colour."""
    import struct, zlib
    h = p["hex"]["bg"].lstrip("#")
    rgb = bytes(int(h[i:i + 2], 16) for i in (0, 2, 4))
    w = ht = 64
    raw = b"".join(b"\x00" + rgb * w for _ in range(ht))

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, ht, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return "background.png", png


def render_telegram_theme(p, dest, wallpaper=None, size=(1920, 1280)):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    colors = render_tdesktop_colors(p)
    bg_name, bg_bytes = telegram_background_bytes(p, wallpaper, size)
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("colors.tdesktop-theme", colors)
        z.writestr(bg_name, bg_bytes)
    dest.write_bytes(buf.getvalue())
    return dest


def palette_from_meta(meta):
    return {"slug": meta["slug"], "label": meta.get("label", "%s %s" % (B.LABEL_PREFIX, meta["slug"])),
            "hex": meta["hex"], "seed": meta.get("seed", 0), "names": meta.get("names", {}),
            "combo": meta.get("combo"), "combo_names": meta.get("combo_names", []),
            "shell_dir": meta.get("shell_dir", B.SHELL_PREFIX + meta["slug"])}


def detect_telegram():
    """Path of the Telegram Desktop binary (flatpak: Path('flatpak:<app>')), or None."""
    item = D.detect_telegram_item(get_config())
    return Path(item.data["path"]) if item.data.get("path") else None


def telegram_open_cmd(theme_path):
    item = D.detect_telegram_item(get_config())
    exe = item.data.get("path")
    if not exe:
        return ["xdg-open", str(theme_path)]
    if exe.startswith("flatpak:"):
        return ["flatpak", "run", exe.split(":", 1)[1], "--", str(theme_path)]
    return [exe, "--", str(theme_path)]


def open_telegram_theme(theme_path):
    cmd = telegram_open_cmd(theme_path)
    log("  open Telegram: " + " ".join(cmd))
    gui = False
    try:
        with open(cmd[0], "rb") as f:
            gui = f.read(4) == b"\x7fELF"
    except OSError:
        gui = cmd[0] in ("xdg-open", "flatpak")
    if gui:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    else:
        subprocess.run(cmd, timeout=10, capture_output=True)
    return cmd


# ---------------------------------------------------------------- --save
def preset_write_dirs(slug):
    dirs = [data_dir() / "presets" / slug]
    extra = []
    if SCRIPT_DIR.is_relative_to(home()) and (SCRIPT_DIR / "mordant.py").exists():
        extra.append(SCRIPT_DIR / "presets")
    repo = D.cfg_get(get_config(), "paths", "presets_dir")
    if repo:
        extra.append(D.expand(repo))
    for base in extra:
        d = base / slug
        if all(d.resolve() != x.resolve() for x in dirs):
            dirs.append(d)
    return dirs


def _gsettings(schema, key):
    r = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
    return r.stdout.strip().strip("'")


def collect_live_preset(slug):
    """Copy the currently applied theme files into a temp artifact directory."""
    tmp = data_dir() / "tmp" / ("save-" + slug)
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    st = load_state()
    current = st.get("current") or {}
    meta = {}
    src = find_artifact(current["slug"]) if current.get("slug") else None
    if src and (src / "preset.json").exists():
        meta = json.loads((src / "preset.json").read_text())
        for name in ("cursor-theme.json", "telegram.tdesktop-theme",
                     "wada-deep-slate-1.0.0.vsix", "mordant-deep-slate-1.0.0.vsix"):
            if (src / name).exists():
                shutil.copy2(src / name, tmp / Path(name).name)
    ala_item = D.detect_terminal("alacritty", get_config())
    ala = Path(ala_item.data["config"] or "/nonexistent")
    if ala.exists():
        m = re.search(r"import\s*=\s*\[(.*?)\]", ala.read_text(), re.S)
        if m:
            for raw in re.findall(r'"([^"]+)"', m.group(1)):
                tp = Path(os.path.expanduser(raw))
                if tp.exists() and "/themes/" in raw.replace("\\", "/"):
                    shutil.copy2(tp, tmp / "alacritty.toml")
                    break
    for srcp, dst in ((D.xdg_config_home() / "gtk-3.0/gtk.css", "gtk3.css"),
                      (D.xdg_config_home() / "gtk-4.0/gtk.css", "gtk4.css")):
        if srcp.exists():
            shutil.copy2(srcp, tmp / dst)
    shell_name = subprocess.run(
        ["dconf", "read", "/org/gnome/shell/extensions/user-theme/name"],
        capture_output=True, text=True).stdout.strip().strip("'")
    shell_src = shell_themes_dir() / shell_name / "gnome-shell"
    if shell_name and shell_src.is_dir():
        shutil.copytree(shell_src, tmp / "shell-theme/gnome-shell")
    uri = _gsettings("org.gnome.desktop.background", "picture-uri")
    wp = Path(uri[7:]) if uri.startswith("file://") else None
    wp_file = "wallpaper.png"
    if wp and wp.exists():
        wp_file = "wallpaper" + wp.suffix
        shutil.copy2(wp, tmp / wp_file)
    tg = data_dir() / "telegram" / B.file_name(current.get("slug") or slug, ".tdesktop-theme")
    if not tg.exists():
        for pre in B.LEGACY_FILE_PREFIXES:
            old = data_dir() / "telegram" / ("%s-%s.tdesktop-theme" % (pre, current.get("slug") or slug))
            if old.exists():
                tg = old
    if tg.exists():
        shutil.copy2(tg, tmp / "telegram.tdesktop-theme")
    meta["slug"] = slug
    meta["label"] = meta.get("label") or ("%s %s" % (B.LABEL_PREFIX, slug))
    meta["shell_dir"] = shell_name or meta.get("shell_dir")
    meta["accent"] = _gsettings("org.gnome.desktop.interface", "accent-color") or meta.get("accent")
    meta["gtk_theme"] = _gsettings("org.gnome.desktop.interface", "gtk-theme") or meta.get("gtk_theme", "adw-gtk3-dark")
    meta["wallpaper"] = wp_file
    meta["wallpaper_name"] = wp.name if wp and wp.exists() else wp_file
    meta["telegram"] = "telegram.tdesktop-theme"
    meta["icons"] = {"theme": _gsettings("org.gnome.desktop.interface", "icon-theme"),
                     "base": (st.get("icons") or {}).get("base")}
    if "hex" in meta and not (tmp / "telegram.tdesktop-theme").exists():
        render_telegram_theme(palette_from_meta(meta), tmp / "telegram.tdesktop-theme",
                              wallpaper=tmp / wp_file if (tmp / wp_file).exists() else None)
    (tmp / "preset.json").write_text(json.dumps(meta, indent=1))
    if not (tmp / "preset.json").exists() or "hex" not in meta:
        # allow saving even without hex if live gtk/shell were copied
        pass
    if not (tmp / "gtk4.css").exists() and not (tmp / "alacritty.toml").exists():
        log("nothing to save: no applied %s theme files found" % B.APP_NAME)
        shutil.rmtree(tmp, ignore_errors=True)
        return None
    return tmp


def save_preset(name, force=False):
    slug = slugify(name)
    if not slug:
        log("invalid preset name: %r" % name)
        return 1
    dests = preset_write_dirs(slug)
    existing = [d for d in dests if d.exists()]
    if existing and not force:
        log("preset %s already exists at %s (pass --force to overwrite)" % (slug, existing[0]))
        return 1
    art = collect_live_preset(slug)
    if art is None:
        return 1
    try:
        for d in dests:
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(art, d)
            log("saved preset %s -> %s" % (slug, d))
    finally:
        shutil.rmtree(art, ignore_errors=True)
    return 0



def history_entry(meta):
    h = meta["hex"]
    return {"slug": meta["slug"], "combo": meta.get("combo"), "bg": h["bg"], "accent": h["accent"],
            "ts": time.strftime("%Y-%m-%d %H:%M:%S")}


def ensure_state():
    st = load_state()
    if st["current"] is None and not st["history"]:
        ds = deep_slate_palette()["hex"]
        st["history"].append({"slug": "deep-slate", "combo": None, "bg": ds["bg"], "accent": ds["accent"],
                              "ts": "initial"})
    return st


# ------------------------------------------------- availability / doctor / setup
def target_item(t, cfg):
    """The detection Item behind a target, or None when the target has no external dependency."""
    if t in D.TERMINALS:
        return D.detect_terminal(t, cfg)
    if t in D.EDITORS:
        return D.detect_editor(t, cfg)
    if t == "telegram":
        return D.detect_telegram_item(cfg)
    if t == "accent":
        return D.detect_accent()
    return None


def available_targets(targets, args, cfg, quiet=False):
    """Drop targets whose app is not installed.  A target the user named (--only / config enabled)
    gets a warning; the defaults go quietly.  Never an error."""
    explicit = set(parse_target_list(args.only)) if getattr(args, "only", None) else set(cfg.enabled or [])
    out = []
    for t in targets:
        item = target_item(t, cfg)
        if item is not None and item.status == "missing":
            if t in explicit and not quiet:
                log("skipping %s: %s%s" % (t, item.detail, ("  (" + item.fix + ")") if item.fix else ""))
            continue
        out.append(t)
    return out


def doctor_items(cfg):
    items = [D.detect_gnome(), D.detect_user_theme(), D.detect_adw_gtk3(), D.detect_accent(),
             D.detect_shell_base(cfg), D.detect_wallpaper(cfg), D.detect_pillow(), D.detect_icon_cache_tool()]
    items += [D.detect_terminal(t, cfg) for t in D.TERMINALS]
    items += [D.detect_editor(e, cfg) for e in D.EDITORS]
    items.append(D.detect_telegram_item(cfg))
    return items


def doctor(args=None):
    cfg = get_config()
    cp = config_path()
    log("%s %s doctor" % (B.APP_NAME, VERSION))
    log("  config  %s%s" % (cp, "" if cp.exists() else "   (none yet: `%s setup` writes one)" % B.APP_NAME))
    log("  data    %s" % data_dir())
    log("  distro  %s (%s)" % (D.os_release().get("PRETTY_NAME", "unknown"), D.distro_family() or "other"))
    log("")
    mark = {"ok": "ok  ", "warn": "WARN", "missing": "MISS"}
    width = max(len(i.label) for i in doctor_items(cfg))
    for it in doctor_items(cfg):
        log("  %s  %-*s  %s" % (mark[it.status], width, it.label, it.detail))
        if it.fix and it.status != "ok":
            log("        -> " + it.fix)
    a = args or argparse.Namespace(only=None, skip=None, icons=False, no_open=False)
    try:
        plan = available_targets(resolve_targets(a, cfg, icons_follow=icons_follow_palette()), a, cfg, quiet=True)
    except SystemExit as e:
        plan = []
        log("\n  ! " + str(e))
    log("\na plain run would apply: " + (", ".join(plan) or "nothing"))
    return 0


def toml_dumps(data):
    def val(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        if isinstance(v, list):
            return "[" + ", ".join(val(x) for x in v) + "]"
        return json.dumps(str(v))
    lines = []

    def emit(prefix, d):
        scal = [(k, v) for k, v in d.items() if not isinstance(v, dict)]
        subs = [(k, v) for k, v in d.items() if isinstance(v, dict)]
        if prefix and scal:
            lines.extend(["", "[%s]" % prefix])
        for k, v in scal:
            lines.append("%s = %s" % (k, val(v)))
        for k, v in subs:
            emit(prefix + "." + k if prefix else k, v)
    emit("", data)
    return "\n".join(lines).lstrip("\n") + "\n"


def setup_config(yes=False, ask=None):
    """Detect this machine and write a config with explicit paths.  Existing keys that setup does not
    own (source, default_preset, icons, ...) are kept; the old file is saved as config.toml.bak."""
    import copy
    cfg = get_config()

    def q(text, default):
        if yes or ask is None and not sys.stdin.isatty():
            return default
        a = (ask or input)("%s [%s] " % (text, "Y/n" if default is True else "y/N" if default is False else default))
        a = a.strip()
        if isinstance(default, bool):
            return default if not a else a.lower().startswith("y")
        return a or default

    data = copy.deepcopy(cfg.data) if cfg.data else {}
    log("%s setup: looking at this machine ..." % B.APP_NAME)
    enabled = []
    gnome = D.detect_gnome()
    log("  %-18s %s" % (gnome.label, gnome.detail))
    for t in D.TERMINALS:
        it = D.detect_terminal(t, cfg)
        if it.status == "missing":
            continue
        if q("theme %s?" % it.label, True):
            enabled.append(t)
            sect = data.setdefault("terminal", {}).setdefault(t, {})
            if it.data.get("config"):
                sect["config"] = it.data["config"]
            if t == "gnome-terminal" and it.data.get("profile"):
                sect["profile"] = it.data["profile"]
    for e in D.EDITORS:
        it = D.detect_editor(e, cfg)
        if it.status == "missing":
            continue
        if q("theme %s?" % it.label, True):
            enabled.append(e)
            sect = data.setdefault("editor", {}).setdefault(e, {})
            sect["cli"] = it.data["cli"][0] if len(it.data["cli"]) == 1 else " ".join(it.data["cli"])
            sect["config_dir"] = it.data["config_root"]
    wp = D.detect_wallpaper(cfg)
    wdir = q("wallpaper folder", wp.data["dir"])
    data.setdefault("wallpaper", {})["dir"] = wdir
    if wp.data.get("pictures"):
        data.setdefault("paths", {})["pictures"] = wp.data["pictures"]
    enabled += ["wallpaper", "gtk"]
    sb = D.detect_shell_base(cfg)
    if sb.status == "ok":
        enabled.append("shell")
        data.setdefault("shell", {})["base"] = sb.data["path"]
    ac = D.detect_accent()
    if ac.status == "ok":
        enabled.append("accent")
    tg = D.detect_telegram_item(cfg)
    if tg.status == "ok":
        tpath = q("Telegram Desktop", tg.data["path"])
        data.setdefault("telegram", {})["path"] = tpath
        enabled.append("telegram")
    data["enabled"] = [t for t in TARGETS if t in enabled]
    data.pop("disabled", None)
    dest = config_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.copy2(dest, str(dest) + ".bak")
        log("  previous config saved as %s.bak" % dest)
    dest.write_text("# written by `%s setup`: every path below can be edited\n# (see `%s --init-config --force` for all options)\n%s"
                    % (B.APP_NAME, B.APP_NAME, toml_dumps(data)))
    log("wrote %s" % dest)
    log("next: `%s doctor` to see what is missing, then `%s`" % (B.APP_NAME, B.APP_NAME))
    return 0


def install_adw_gtk3():
    """User-local adw-gtk3 from the GitHub release (no sudo)."""
    if D.find_gtk_theme("adw-gtk3-dark"):
        log("adw-gtk3 already installed")
        return 0
    import io
    import tarfile
    try:
        meta = json.load(urllib.request.urlopen("https://api.github.com/repos/lassekongo83/adw-gtk3/releases/latest", timeout=30))
        url = next(a["browser_download_url"] for a in meta["assets"] if a["name"].endswith(".tar.xz"))
        raw = urllib.request.urlopen(url, timeout=120).read()
    except Exception as e:
        log("could not download adw-gtk3: %s" % e)
        return 1
    dest = D.xdg_data_home() / "themes"
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:xz") as tf:
        for m in tf.getmembers():
            if m.name.startswith(("/", "..")) or ".." in m.name.split("/"):
                continue
            tf.extract(m, dest)
    log("installed adw-gtk3 into %s" % dest)
    return 0


def migrate_legacy():
    """First run after the rename: move wada-theme's config and data to mordant's, fix paths inside."""
    notes = []
    new_data, new_cfg = data_dir(), config_path().parent
    for old in B.LEGACY_APP_NAMES:
        od, oc = D.xdg_data_home() / old, D.xdg_config_home() / old
        if od.is_dir() and not new_data.exists():
            new_data.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(od), str(new_data))
            notes.append("moved data %s -> %s" % (od, new_data))
            for mf in (new_data / "backups").glob("*/manifest.json"):
                text = mf.read_text()
                if str(od) in text:
                    mf.write_text(text.replace(str(od), str(new_data)))
        elif od.is_dir():
            notes.append("both %s and %s exist: left the old one alone" % (od, new_data))
        if oc.is_dir() and not new_cfg.exists():
            new_cfg.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(oc), str(new_cfg))
            notes.append("moved config %s -> %s" % (oc, new_cfg))
    tg = new_data / "telegram"
    if tg.is_dir():
        for f in list(tg.glob("*.tdesktop-theme")):
            for pre in B.LEGACY_FILE_PREFIXES:
                if f.name.startswith(pre + "-"):
                    target = tg / (B.FILE_PREFIX + f.name[len(pre):])
                    if not target.exists():
                        f.rename(target)
                    break
    if (new_data / "cursor-ext").is_dir() and not (new_data / "editor-ext").exists():
        (new_data / "cursor-ext").rename(new_data / "editor-ext")
    for n in notes:
        log("migrated: " + n)
    return notes


# --------------------------------------------------------------------- main
def parse_args(argv):
    ap = argparse.ArgumentParser(
        prog=B.APP_NAME,
        description=B.APP_TAGLINE + ". One palette (a Sanzo Wada combination or an algorithm run on one "
                    "colour) for terminals, editors, wallpaper, GTK3/GTK4, GNOME Shell, accent, icons and Telegram. "
                    "No arguments = a new random palette (source: Wada by default, see --source/--color). "
                    "First time on a machine: `%s setup`, then `%s doctor`." % (B.APP_NAME, B.APP_NAME),
        epilog="Backups of every touched file: %s/backups/<timestamp>/ (undo with --revert). %s" % (data_dir(), B.APP_TAGLINE))
    ap.add_argument("command", nargs="?", choices=["doctor", "setup", "audit-icons"],
                    help="doctor: what was detected / what is missing; setup: detect and write the config; "
                         "audit-icons: resolve every app icon through GTK and report what is not tinted")
    ap.add_argument("--yes", "-y", action="store_true", help="setup: accept every detected default, ask nothing")
    ap.add_argument("--current", action="store_true",
                    help="re-apply the current palette (no new palette), e.g. with --only cursor")
    ap.add_argument("--install-adw-gtk3", action="store_true", help="download adw-gtk3 into the user themes dir")
    ap.add_argument("--restore-original", action="store_true",
                    help="put back everything as it was before the first run (used by install.sh --uninstall)")
    ap.add_argument("--combo", type=int, metavar="N", help="use combination number N (1-348)")
    ap.add_argument("--name", metavar="COLOR", help="random combination containing a colour with this name")
    ap.add_argument("--color", metavar="HEX",
                    help="build the palette from one main colour, e.g. '#e85c0c' (or 'random')")
    ap.add_argument("--random-color", action="store_true", help="same as --color random")
    ap.add_argument("--source", choices=SOURCES,
                    help="palette source for a plain run: wada (default), color or mixed; overrides config")
    ap.add_argument("--seed", type=int, help="seed for random choices (repeatable result)")
    ap.add_argument("--preset", nargs="?", const="", metavar="NAME",
                    help="apply a saved preset exactly (e.g. deep-slate). "
                         "With no name, uses default_preset from the config file")
    ap.add_argument("--list", action="store_true", help="list presets, saved palettes and all combinations (with swatches)")
    ap.add_argument("--preview", action="store_true", help="show the palette in the terminal, change nothing")
    ap.add_argument("--dry-run", action="store_true", help="print what would be done, change nothing")
    ap.add_argument("--revert", action="store_true", help="restore the state before the last run")
    ap.add_argument("--only", metavar="LIST", help="apply only these targets (comma list): " + ",".join(TARGETS))
    ap.add_argument("--skip", metavar="LIST", help="skip these targets (comma list), after --only and config")
    ap.add_argument("--list-targets", action="store_true", help="print which targets a run would apply, and exit")
    ap.add_argument("--init-config", action="store_true", help="write a commented example config to ~/.config/%s/config.toml" % B.APP_NAME)
    ap.add_argument("--save", metavar="NAME", help="snapshot the currently applied theme as a named preset")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing preset or config file; also regenerate a cached icon theme")
    ap.add_argument("--icons", action="store_true",
                    help="also recolour the icon theme to the palette (opt-in target; roll back with --revert)")
    ap.add_argument("--icons-off", action="store_true",
                    help="switch back from the generated icon theme to the original one")
    ap.add_argument("--no-open", action="store_true", help="do not open the Telegram theme after writing it")
    ap.add_argument("--status", action="store_true", help="show the current palette and recent history")
    ap.add_argument("--version", action="version", version="%s %s" % (B.APP_NAME, VERSION))
    return ap.parse_args(argv)


def main(argv=None):
    try:
        import signal
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    except (ImportError, AttributeError, ValueError):
        pass
    if Path(sys.argv[0]).name in B.LEGACY_APP_NAMES:
        print("note: `%s` is now called `%s`; this alias keeps working for a while." % (Path(sys.argv[0]).name, B.APP_NAME),
              file=sys.stderr)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.init_config:
        migrate_legacy()
    if args.init_config:
        return init_config(force=args.force)
    if args.install_adw_gtk3:
        return install_adw_gtk3()
    cfg = load_config()
    if args.command == "setup":
        return setup_config(yes=args.yes)
    if args.command == "doctor":
        return doctor(args)
    if args.command == "audit-icons":
        cur = _gsettings("org.gnome.desktop.interface", "icon-theme")
        hexes = ((find_artifact((load_state().get("current") or {}).get("slug") or "") or Path("/nonexistent")) / "preset.json")
        pal = json.loads(hexes.read_text()).get("hex") if hexes.exists() else None
        log("icon theme in use: %s" % cur)
        log_audit(audit_icons(cur, pal if B.is_our_icon_theme(cur) else None), limit=200)
        return 0
    if args.restore_original:
        return restore_original(args.dry_run)
    if args.list_targets:
        log(format_target_status(args, cfg))
        return 0
    colors = load_colors()
    combos = build_combos(colors)
    if args.revert:
        return revert(args.dry_run)
    if args.icons_off:
        return icons_off(args.dry_run)
    if args.save:
        return save_preset(args.save, force=args.force)
    if args.status:
        st = load_state()
        log("current: %s" % json.dumps(st.get("current")))
        for e in st.get("history", [])[-8:]:
            log("  %s  %-34s bg %s accent %s" % (e["ts"], e["slug"], e["bg"], e["accent"]))
        return 0
    if args.list:
        log("presets / saved palettes: " + (", ".join(list_presets()) or "-"))
        q = (args.name or "").lower()
        for n, cols in combos.items():
            if q and not any(q in c["name"].lower() for c in cols):
                continue
            log("%3d  %s  %s" % (n, " ".join(sw(c["hex"], 3) for c in cols), ", ".join(c["name"] for c in cols)))
        return 0
    st = ensure_state()
    targets = resolve_targets(args, cfg, icons_follow=icons_follow_palette())
    if args.current and args.preset is None and (st.get("current") or {}).get("slug"):
        args.preset = st["current"]["slug"]
        log("re-applying the current palette (%s)" % args.preset)
    if (args.preset is None and targets == ["icons"] and not args.preview
            and not (args.color or args.random_color or args.combo is not None or args.name or args.source)
            and (st.get("current") or {}).get("slug")):
        args.preset = st["current"]["slug"]
        log("icons only: using the current palette (%s)" % args.preset)
    if args.preset is not None:
        name = args.preset or cfg.default_preset
        if not name:
            sys.exit("no preset name given and default_preset is not set in the config file")
        art = find_artifact(name)
        if not art:
            sys.exit("unknown preset %r (available: %s)" % (name, ", ".join(list_presets())))
        meta = json.loads((art / "preset.json").read_text())
    else:
        p = pick_palette(args, colors, combos, st, cfg)
        problems = validate_palette(p)
        if problems:
            log("warning: palette has low-contrast roles: " + "; ".join(problems))
        if args.preview or args.dry_run:
            art = Path(os.environ.get("TMPDIR", "/tmp")) / ("%s-preview-%s" % (B.APP_NAME, p["slug"]))
        else:
            art = data_dir() / "palettes" / p["slug"]
        meta = None
    if args.preview:
        print_palette(meta if args.preset else meta_for_palette(p))
        return 0
    targets = available_targets(resolve_targets(args, cfg, icons_follow=icons_follow_palette()), args, cfg)
    if not targets:
        log("nothing to apply on this machine: run `%s doctor`" % B.APP_NAME)
        return 0
    if args.preset is None:
        build_artifact(p, art)
        meta = json.loads((art / "preset.json").read_text())
    print_palette(meta, verbose=False)
    ap = Applier(dry=args.dry_run)
    ap.no_open = args.no_open or not cfg.telegram_auto_open
    ap.force = args.force
    ap.apply(art, targets, st)
    if not args.dry_run:
        if args.current:
            save_state(st)                        # extension counter, icons, overrides; history untouched
        elif any(t in targets for t in DESKTOP_TARGETS):
            st["current"] = history_entry(meta)
            st["history"] = (st["history"] + [history_entry(meta)])[-HISTORY_CAP:]
            if meta.get("combo") is not None and meta["combo"] not in st["seen"]:
                st["seen"].append(meta["combo"])
            save_state(st)
        elif "icons" in targets:
            save_state(st)
        if "shell" in targets:
            ap.verify_shell()
        log("done. Running apps: GTK/terminals pick up changes on restart; reload the editor window.")
        log("Telegram: Apply in the client if a theme was opened.  undo: %s --revert" % B.APP_NAME)
        log("keep this look: %s --save NAME    original: %s --preset deep-slate" % (B.APP_NAME, B.APP_NAME))
    elif args.preset is None:                 # only the temporary preview artifact, never a preset
        shutil.rmtree(art, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
