#!/usr/bin/env python3
"""wada-theme: re-theme the whole desktop with a Sanzo Wada colour combination.

Targets: Alacritty, Cursor/Grok Build, wallpaper, GTK3, GTK4/libadwaita,
GNOME Shell (user-theme) and the GNOME accent colour.  Python 3 stdlib only;
Pillow is used for the PNG wallpaper when it is installed (SVG otherwise).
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

VERSION = "1.0"
COLORS_URL = ("https://raw.githubusercontent.com/mattdesl/"
              "dictionary-of-colour-combinations/master/colors.json")
TARGETS = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent", "icons", "telegram"]
OPT_IN_TARGETS = ("icons",)      # not part of a plain run: --icons, --only icons, [icons] enabled = true
DESKTOP_TARGETS = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent"]
SCRIPT_DIR = Path(__file__).resolve().parent
YARU_DIR = Path("/usr/share/gnome-shell/theme/Yaru-dark")
EXT_ID = "bogd.wada-palette"
EXT_CAP = 20          # themes kept inside the generic Cursor extension
HISTORY_CAP = 60
GNOME_ACCENTS = {     # libadwaita named accents
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a",
    "yellow": "#c88800", "orange": "#ed5b00", "red": "#e62d42",
    "pink": "#d56199", "purple": "#9141ac", "slate": "#6f8396",
}


# ----------------------------------------------------------------- paths
def home():
    return Path(os.environ.get("HOME", str(Path.home())))


def data_dir():
    return home() / ".local/share/wada-theme"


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
    return {"slug": "deep-slate", "label": "Wada Deep Slate", "shell_dir": "Wada-Deep-Slate",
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
            "shell_dir": "Wada-C%d-%s" % (combo_no, "-".join(w.capitalize() for w in base_slug.split("-"))),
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
    return {"slug": slug, "label": "Wada Color %s" % code.upper(),
            "shell_dir": "Wada-Color-%s" % code.upper(),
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
        "# wada-%s: Sanzo Wada colors" % p["slug"],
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


def render_shell_css(p, yaru_css=None, unknown=None):
    base = yaru_css if yaru_css is not None else (YARU_DIR / "gnome-shell.css").read_text()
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
           "description": "Dark themes from Sanzo Wada's A Dictionary of Color Combinations",
           "version": version, "publisher": "bogd", "engines": {"vscode": "^1.70.0"},
           "categories": ["Themes"],
           "contributes": {"themes": [{"label": l, "uiTheme": "vs-dark", "path": "./themes/" + f}
                                      for l, f, _ in themes]}}
    manifest = ('<?xml version="1.0" encoding="utf-8"?>\n<PackageManifest Version="2.0.0" '
                'xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"><Metadata>'
                '<Identity Language="en-US" Id="%s" Version="%s" Publisher="bogd"/>'
                '<DisplayName>%s</DisplayName><Description xml:space="preserve">Sanzo Wada dark themes'
                '</Description><Categories>Themes</Categories><Properties><Property '
                'Id="Microsoft.VisualStudio.Code.Engine" Value="^1.70.0"/></Properties></Metadata>'
                '<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>'
                '<Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" '
                'Path="extension/package.json" Addressable="true"/></Assets></PackageManifest>'
                % (ext_name, version, display))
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
# ~/.config/wada-theme/config.toml  (CLI flags always win)

EXAMPLE_CONFIG = """# wada-theme configuration
# CLI flags override every value in this file.
#   wada-theme --init-config      write this example (use --force to overwrite)
#   wada-theme --list-targets     show which targets a run would apply

# Targets applied by a plain `wada-theme` run, in this order:
#   alacritty, cursor, wallpaper, gtk, shell, accent, telegram
# Start from a subset, and/or drop some:
# enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent"]
# disabled = ["telegram"]

# Convenience toggles (same as adding the name to disabled):
# gtk = true
# shell = true

# Where a plain `wada-theme` run gets its palette:
#   "wada"  - a random Sanzo Wada combination (default)
#   "color" - an algorithmic palette from a random main colour
#   "mixed" - either, coin flip per run
# --color HEX / --combo / --name always pin the source themselves.
# source = "wada"

# If set, `wada-theme --preset` with no name applies this snapshot.
# default_preset = "deep-slate"

# [icons]                          # opt-in: recolour the icon theme to the palette
# enabled = false                  # true = plain runs include the icons target (or use --icons)
# base = "auto"                    # theme to recolour: "auto" = the one in use, or e.g. "Papirus-Dark"

# [telegram]
# auto_open = true                 # false = do not launch the client (same as --no-open)

# [cursor]
# profiles = "auto"                # default profile + every named profile in storage.json
# # profiles = ["default", "Work"]

# [wallpaper]
# dir = "~/Pictures/Wallpapers"
# width = 3120
# height = 2080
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
        self.telegram_auto_open = True
        self.cursor_profiles = "auto"
        self.wallpaper_dir = None
        self.wallpaper_size = (3120, 2080)


_CONFIG = None


def config_path():
    return home() / ".config/wada-theme/config.toml"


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
        if "gtk" in data:
            cfg.gtk = bool(data["gtk"])
        if "shell" in data:
            cfg.shell = bool(data["shell"])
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
            raise SystemExit("unknown target(s) in %s: %s (valid: %s)"
                             % (p, ", ".join(unknown), ", ".join(TARGETS)))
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
    """True while the generated Wada icon theme is the active one (icons were turned on)."""
    r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"],
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip().strip("'").startswith(ICON_PREFIX)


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


def wall_dir():
    cfg = get_config()
    if cfg.wallpaper_dir:
        d = Path(os.path.expanduser(cfg.wallpaper_dir))
        d.mkdir(parents=True, exist_ok=True)
        return d
    for n in ("Wallpappers", "Wallpapers"):
        if (home() / "Pictures" / n).is_dir():
            return home() / "Pictures" / n
    return home() / "Pictures" / "Wallpapers"


def cursor_profiles():
    """Named Cursor user-data profiles as (name, location) from storage.json."""
    p = home() / ".config/Cursor/User/globalStorage/storage.json"
    try:
        return [(x["name"], x["location"]) for x in json.loads(p.read_text()).get("userDataProfiles", [])]
    except (OSError, ValueError):
        return []


def selected_cursor_profiles(cfg=None):
    """Profile keys to touch: None means the default profile.  config: \"auto\" or a list of names (\"default\")."""
    cfg = cfg or get_config()
    known = cursor_profiles()
    loc = dict(known)
    wanted = cfg.cursor_profiles
    if wanted is None or wanted == "auto":
        return [None] + [n for n, _ in known]
    names = wanted if isinstance(wanted, list) else [wanted]
    out, seen = [], set()
    for n in names:
        key = None if str(n).lower() in ("default", "", "none") else str(n)
        if key in seen:
            continue
        if key is not None and key not in loc:
            log("  ! unknown Cursor profile %r (known: %s)" % (n, ", ".join(loc) or "none"))
            continue
        seen.add(key)
        out.append(key)
    return out


def cursor_settings_files(cfg=None):
    base = home() / ".config/Cursor/User"
    loc = dict(cursor_profiles())
    files = []
    for n in selected_cursor_profiles(cfg):
        if n is None:
            files.append(base / "settings.json")
        else:
            files.append(base / "profiles" / loc[n] / "settings.json")
    return files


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
    (out / "shell-theme/gnome-shell").mkdir(parents=True)
    (out / "alacritty.toml").write_text(render_alacritty(p))
    (out / "gtk3.css").write_text(render_gtk(p, 3))
    (out / "gtk4.css").write_text(render_gtk(p, 4))
    sh = out / "shell-theme/gnome-shell"
    for f in YARU_DIR.iterdir():
        if f.name not in ("gnome-shell.css", "gnome-shell-high-contrast.css"):
            shutil.copy(f, sh / f.name)
    (sh / "gnome-shell.css").write_text(render_shell_css(p))
    (out / "cursor-theme.json").write_text(render_cursor_theme(p))
    wp = render_wallpaper(p, out / "wallpaper", p["seed"] if seed is None else seed,
                          size=get_config().wallpaper_size)
    render_telegram_theme(p, out / "telegram.tdesktop-theme", wallpaper=wp)
    accent = nearest_accent_name(p["hex"]["accent"])
    meta = {"slug": p["slug"], "label": p["label"], "shell_dir": p["shell_dir"],
            "accent": accent, "gtk_theme": "adw-gtk3-dark", "wallpaper": wp.name,
            "wallpaper_name": "wada-%s-capsules%s" % (p["slug"], wp.suffix),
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
        cfg = home() / ".config/alacritty/alacritty.toml"
        name = "wada-%s.toml" % meta["slug"]
        self.write(home() / ".config/alacritty/themes" / name, (art / "alacritty.toml").read_text())
        text = cfg.read_text() if cfg.exists() else ""
        self.write(cfg, set_alacritty_import(text, "~/.config/alacritty/themes/" + name))

    def cursor(self, art, meta, st):
        label = meta["label"]
        if not shutil.which("cursor"):
            log("  cursor CLI not found, skipping")
            return
        c = meta["cursor"]
        if "vsix" in c:
            vsix = art / c["vsix"]
            ext_id = c["ext_id"]
        else:
            vsix = self.build_palette_vsix(art, meta, st)
            ext_id = c["ext_id"]
        profiles = selected_cursor_profiles()
        for prof in profiles:
            cmd = ["cursor", "--install-extension", str(vsix), "--force"]
            if prof:
                cmd += ["--profile", prof]
            log("  cursor install (%s): %s" % (prof or "default", Path(vsix).name))
            r = self.run(cmd)
            if r.returncode:
                log("    ! install failed: " + (r.stderr or r.stdout).strip()[:200])
        for f in cursor_settings_files():
            self.backup_file(f)
            text = f.read_text() if f.exists() else "{}\n"
            text = set_json_string(text, "workbench.colorTheme", label)
            text = set_json_string(text, "workbench.preferredDarkColorTheme", label)
            log("  write " + str(f))
            if not self.dry:
                f.write_text(text)

    def build_palette_vsix(self, art, meta, st):
        ext = json.loads(json.dumps(st["ext"])) if self.dry else st["ext"]
        d = data_dir() / "cursor-ext"
        if self.dry:
            return d / ("wada-palette-1.0.%d.vsix" % (ext["counter"] + 1))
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
        data = vsix_bytes("wada-palette", ver, "Wada Palette",
                          [(t["label"], t["slug"] + ".json", (d / "themes" / (t["slug"] + ".json")).read_text())
                           for t in themes])
        path = d / ("wada-palette-%s.vsix" % ver)
        for old in d.glob("wada-palette-*.vsix"):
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
        self.copy(art / "gtk4.css", home() / ".config/gtk-4.0/gtk.css")
        self.copy(art / "gtk3.css", home() / ".config/gtk-3.0/gtk.css")
        theme = meta["gtk_theme"]
        have = [home() / ".local/share/themes" / theme, Path("/usr/share/themes") / theme]
        if not any(x.exists() for x in have):
            log("  ! GTK theme %s not installed (run install.sh)" % theme)
        self.gset("org.gnome.desktop.interface", "gtk-theme", "'%s'" % theme)

    def shell(self, art, meta):
        dst = home() / ".themes" / meta["shell_dir"] / "gnome-shell"
        self.backup_file(dst / "gnome-shell.css")
        log("  install shell theme -> %s" % dst)
        if not self.dry:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(art / "shell-theme/gnome-shell", dst)
        enabled = self.run(["gnome-extensions", "list", "--enabled"]).stdout
        if "user-theme@" not in enabled:
            log("  ! user-theme extension is not enabled (run install.sh)")
        self.set_shell_theme(meta["shell_dir"])

    def accent(self, art, meta):
        self.gset("org.gnome.desktop.interface", "accent-color", "'%s'" % meta["accent"])

    def icons(self, art, meta):
        cfg, st = get_config(), self.st
        cur = self.gget("org.gnome.desktop.interface", "icon-theme")
        cur_name = cur.strip("'")
        rec = meta.get("icons") or {}
        rec_theme = (rec.get("theme") or "").strip("'")
        if rec_theme and not rec_theme.startswith(ICON_PREFIX):
            log("  preset records icon theme %s: restoring it" % rec_theme)
            self.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % rec_theme)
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
        if not self.dry:
            st["icons"] = {"base": base, "theme": name}
            prune_icon_themes({name, cur_name})
            log("  roll back: wada-theme --revert   (or: wada-theme --icons-off)")

    def telegram(self, art, meta):
        src = Path(art) / meta.get("telegram", "telegram.tdesktop-theme")
        dst = data_dir() / "telegram" / ("wada-%s.tdesktop-theme" % meta["slug"])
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
                if name == "cursor":
                    self.cursor(art, meta, st)
                elif name == "alacritty":
                    self.alacritty(art, meta)
                else:
                    getattr(self, name)(art, meta)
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
    """Back from Wada-Icons-* to the theme it was generated from."""
    cfg, st = get_config(), load_state()
    ap = Applier(dry)
    cur = ap.gget("org.gnome.desktop.interface", "icon-theme").strip("'")
    if not cur.startswith(ICON_PREFIX):
        log("icon theme is %r, not a generated Wada theme: nothing to do" % cur)
        return 0
    base = cfg.icons_base or (st.get("icons") or {}).get("base")
    if not base:
        sys.exit("original icon theme unknown; run: gsettings set org.gnome.desktop.interface icon-theme <name>")
    ap.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % base)
    if not dry:
        st["icons"] = {"base": base, "theme": None}
        save_state(st)
    return 0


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
    for path, rel in man["files"].items():
        if rel:
            log("  restore " + path)
            if not dry:
                shutil.copy2(mp.parent / rel, path)
        elif Path(path).exists():
            log("  remove  %s (did not exist before)" % path)
            if not dry:
                Path(path).unlink()
    for k, v in man["settings"].items():
        if k == "shell-theme":
            old = v.strip("'") if v else ""
            ap.set_shell_theme(old)
        else:
            schema, key = k.rsplit(" ", 1)
            log("  gsettings %s = %s" % (k, v))
            ap.run(["gsettings", "set", schema, key, v])
    if not dry:
        st = load_state()
        before = man["state_before"]
        st["current"], st["history"] = before["current"], before["history"]
        if before.get("icons") is not None:
            st["icons"] = before["icons"]
        else:
            st.pop("icons", None)
        save_state(st)
        man["reverted"] = True
        mp.write_text(json.dumps(man, indent=1))
    ap.verify_shell() if "shell" in man["targets"] else None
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
ICON_PREFIX = "Wada-Icons-"
ICON_KEEP = 3               # generated themes kept on disk (newest first)
ICON_STAMP = ".wada-icons.json"
ICON_VERSION = 2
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
        if src.endswith(".svg"):
            png = (lambda raw: tint_png_bytes(raw, lut)) if _HAVE_PIL else None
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
    return [home() / ".local/share/icons", home() / ".icons", Path("/usr/local/share/icons"),
            Path("/usr/share/icons")]


def find_icon_theme(name):
    for d in icon_theme_dirs():
        if (d / name / "index.theme").exists():
            return d / name
    return None


def icon_palette_hash(h, base, base_dir):
    import hashlib
    try:
        stamp = int((Path(base_dir) / "index.theme").stat().st_mtime)
    except OSError:
        stamp = 0
    return hashlib.sha1(json.dumps([ICON_VERSION, base, stamp, icon_ramp(h), _HAVE_PIL]).encode()).hexdigest()[:16]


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
            out += ["Name=Wada Icons (%s)" % slug,
                    "Comment=%s recoloured to the wada-theme palette %s" % (base, slug),
                    "Inherits=%s,hicolor" % base]
    return "\n".join(out) + "\n"



def xdg_data_dirs():
    """XDG data dirs: user first, then XDG_DATA_DIRS or the usual system/flatpak/snap paths."""
    user = Path(os.environ["XDG_DATA_HOME"]) if os.environ.get("XDG_DATA_HOME") else home() / ".local/share"
    raw = os.environ.get("XDG_DATA_DIRS")
    if raw:
        rest = [Path(p) for p in raw.split(":") if p.strip()]
    else:
        rest = [Path("/usr/local/share"), Path("/usr/share"),
                home() / ".local/share/flatpak/exports/share",
                Path("/var/lib/flatpak/exports/share"),
                Path("/var/lib/snapd/desktop")]
    out, seen = [], set()
    for d in [user] + rest:
        d = d.resolve() if d.exists() else d
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def desktop_application_dirs():
    dirs = [d / "applications" for d in xdg_data_dirs()]
    extra = [home() / ".local/share/applications"]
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
    roots = [home() / ".local/share/icons/hicolor", home() / ".icons/hicolor"]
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
    dirs = [home() / ".local/share/pixmaps", home() / ".pixmaps"]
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


def find_fallback_icons(name, have_base=None):
    """Locations of an icon the base theme lacks, in hicolor (user first) then pixmaps.

    Returns a list of (dest_relative_path, source_path).  The first file found for
    a given relative path wins, so a user hicolor override beats the system one.
    """
    if have_base is not None and name in have_base:
        return []
    found, seen = [], set()
    for root in hicolor_roots():
        if not root.is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for fn in files:
                stem, ext = os.path.splitext(fn)
                if stem != name or ext.lower() not in (".png", ".svg", ".svgz"):
                    continue
                src = os.path.join(dirpath, fn)
                rel = os.path.relpath(src, root).replace("\\", "/")
                if _is_symbolic(rel) or rel in seen:
                    continue
                seen.add(rel)
                found.append((rel, src))
    if found:
        return found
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
    """Jobs and destination directories for app icons missing from the base theme."""
    have = base_theme_icon_names(base_dir)
    jobs, dirs = [], set()
    for name in installed_desktop_icons():
        for rel, src in find_fallback_icons(name, have):
            jobs.append((src, str(Path(dest_root) / rel), lut))
            dirs.add(str(Path(rel).parent).replace("\\", "/"))
    return jobs, dirs


def generate_icon_theme(palette_hex, slug, base, dry=False, force=False):
    """Build (or reuse) ~/.local/share/icons/Wada-Icons-<slug>.  Returns (name, dir, status)."""
    base_dir = find_icon_theme(base)
    if not base_dir:
        raise FileNotFoundError("icon theme %r not found in %s" % (base, ", ".join(map(str, icon_theme_dirs()))))
    name = ICON_PREFIX + slug
    dest = home() / ".local/share/icons" / name
    sig = icon_palette_hash(palette_hex, base, base_dir)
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
            if _is_symbolic(rel) or not (low.endswith(".svg") or low.endswith(".png")):
                continue
            if os.path.islink(full):
                links.append((rel, os.readlink(full), False))
            else:
                jobs.append((full, str(tmp / rel), lut))
    fb_jobs, fb_dirs = collect_fallback_jobs(base_dir, tmp, lut)
    jobs.extend(fb_jobs)
    import multiprocessing
    nproc = max(1, min(8, os.cpu_count() or 1))
    if len(jobs) > 200 and nproc > 1:
        with multiprocessing.get_context("fork").Pool(nproc) as pool:
            made = sum(pool.imap_unordered(_icon_job, jobs, chunksize=64))
    else:
        made = sum(_icon_job(j) for j in jobs)
    kept = 0
    for rel, target, _ in links:
        if os.path.isabs(target):
            continue
        link = tmp / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(target)
            kept += 1
        except OSError:
            pass
    # links to files we did not generate would dangle: drop them (the base provides the icon)
    for rel, target, is_dir in links:
        link = tmp / rel
        if link.is_symlink() and not is_dir and not link.exists():
            link.unlink()
    index = make_index_theme((base_dir / "index.theme").read_text(), base, slug)
    (tmp / "index.theme").write_text(add_theme_directories(index, fb_dirs))
    stamp_t = tmp / ICON_STAMP
    stamp_t.write_text(json.dumps({"sig": sig, "base": base, "slug": slug, "files": made, "links": kept,
                                   "fallbacks": len(fb_jobs),
                                   "ts": time.strftime("%Y-%m-%d %H:%M:%S")}))
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    if shutil.which("gtk-update-icon-cache"):
        subprocess.run(["gtk-update-icon-cache", "-q", "-f", "-t", str(dest)], capture_output=True, timeout=300)
    return name, dest, "generated"


def prune_icon_themes(keep_names, limit=ICON_KEEP):
    base = home() / ".local/share/icons"
    gen = sorted((p for p in base.glob(ICON_PREFIX + "*") if p.is_dir() and not p.name.endswith(".tmp")),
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
    if cur.startswith(ICON_PREFIX):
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
    return {"slug": meta["slug"], "label": meta.get("label", "Wada " + meta["slug"]),
            "hex": meta["hex"], "seed": meta.get("seed", 0), "names": meta.get("names", {}),
            "combo": meta.get("combo"), "combo_names": meta.get("combo_names", []),
            "shell_dir": meta.get("shell_dir", "Wada-" + meta["slug"])}


def detect_telegram():
    """Return a Path to the Telegram Desktop binary, or None."""
    for name in ("telegram-desktop", "Telegram", "telegram"):
        found = shutil.which(name)
        if found:
            return Path(found)
    for cand in (
        home() / "Apps/Telegram/Telegram",
        home() / "Apps/Telegram/Telegram/Telegram",
        home() / ".local/bin/telegram-desktop",
        Path("/usr/bin/telegram-desktop"),
        Path("/usr/local/bin/telegram-desktop"),
        Path("/snap/bin/telegram-desktop"),
    ):
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    best, best_mtime = None, -1
    for d in (home() / ".local/share/applications", Path("/usr/share/applications")):
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            try:
                text = f.read_text(errors="ignore")
            except OSError:
                continue
            if "TelegramDesktop" not in text and "telegram-desktop" not in text.lower():
                continue
            m = re.search(r"^TryExec=(.+)$", text, re.M)
            exe = m.group(1).strip() if m else None
            if not exe:
                m = re.search(r"^Exec=(\S+)", text, re.M)
                exe = m.group(1) if m else None
            if exe and Path(exe).is_file() and os.access(exe, os.X_OK):
                mt = f.stat().st_mtime
                if mt >= best_mtime:
                    best, best_mtime = Path(exe), mt
    if best:
        return best
    if shutil.which("flatpak"):
        r = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                           capture_output=True, text=True, timeout=15)
        if r.returncode == 0 and "org.telegram.desktop" in r.stdout:
            return Path("flatpak:org.telegram.desktop")
    return None


def telegram_open_cmd(theme_path):
    exe = detect_telegram()
    if exe is None:
        return ["xdg-open", str(theme_path)]
    if str(exe).startswith("flatpak:"):
        return ["flatpak", "run", "org.telegram.desktop", "--", str(theme_path)]
    return [str(exe), "--", str(theme_path)]


def open_telegram_theme(theme_path):
    cmd = telegram_open_cmd(theme_path)
    log("  open Telegram: " + " ".join(cmd))
    exe = Path(cmd[0])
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
    if SCRIPT_DIR.is_relative_to(home()) and (SCRIPT_DIR / "wada_theme.py").exists():
        d = SCRIPT_DIR / "presets" / slug
        if d.resolve() != dirs[0].resolve():
            dirs.append(d)
    repo = home() / "src/wada-theme"
    if (repo / "wada_theme.py").exists():
        d = repo / "presets" / slug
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
                     "wada-deep-slate-1.0.0.vsix"):
            if (src / name).exists():
                shutil.copy2(src / name, tmp / Path(name).name)
    ala = home() / ".config/alacritty/alacritty.toml"
    if ala.exists():
        m = re.search(r"import\s*=\s*\[(.*?)\]", ala.read_text(), re.S)
        if m:
            for raw in re.findall(r'"([^"]+)"', m.group(1)):
                tp = Path(os.path.expanduser(raw))
                if tp.exists() and "/themes/" in raw.replace("\\", "/"):
                    shutil.copy2(tp, tmp / "alacritty.toml")
                    break
    for srcp, dst in ((home() / ".config/gtk-3.0/gtk.css", "gtk3.css"),
                      (home() / ".config/gtk-4.0/gtk.css", "gtk4.css")):
        if srcp.exists():
            shutil.copy2(srcp, tmp / dst)
    shell_name = subprocess.run(
        ["dconf", "read", "/org/gnome/shell/extensions/user-theme/name"],
        capture_output=True, text=True).stdout.strip().strip("'")
    shell_src = home() / ".themes" / shell_name / "gnome-shell"
    if shell_name and shell_src.is_dir():
        shutil.copytree(shell_src, tmp / "shell-theme/gnome-shell")
    uri = _gsettings("org.gnome.desktop.background", "picture-uri")
    wp = Path(uri[7:]) if uri.startswith("file://") else None
    wp_file = "wallpaper.png"
    if wp and wp.exists():
        wp_file = "wallpaper" + wp.suffix
        shutil.copy2(wp, tmp / wp_file)
    tg = data_dir() / "telegram" / ("wada-%s.tdesktop-theme" % (current.get("slug") or slug))
    if tg.exists():
        shutil.copy2(tg, tmp / "telegram.tdesktop-theme")
    meta["slug"] = slug
    meta["label"] = meta.get("label") or ("Wada " + slug)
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
        log("nothing to save: no applied wada theme files found")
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


# --------------------------------------------------------------------- main
def parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="wada-theme",
        description="Pick a Sanzo Wada colour combination and re-theme Alacritty, Cursor, wallpaper, "
                    "GTK3/GTK4, GNOME Shell, the accent colour and Telegram Desktop. "
                    "No arguments = a new random palette (source: Wada by default, see --source/--color).",
        epilog="Backups of every touched file: %s/backups/<timestamp>/ (undo with --revert)." % "~/.local/share/wada-theme")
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
    ap.add_argument("--init-config", action="store_true", help="write a commented example config to ~/.config/wada-theme/config.toml")
    ap.add_argument("--save", metavar="NAME", help="snapshot the currently applied theme as a named preset")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing preset or config file; also regenerate a cached icon theme")
    ap.add_argument("--icons", action="store_true",
                    help="also recolour the icon theme to the palette (opt-in target; roll back with --revert)")
    ap.add_argument("--icons-off", action="store_true",
                    help="switch back from the generated Wada icon theme to the original one")
    ap.add_argument("--no-open", action="store_true", help="do not open the Telegram theme after writing it")
    ap.add_argument("--status", action="store_true", help="show the current palette and recent history")
    ap.add_argument("--version", action="version", version="wada-theme " + VERSION)
    return ap.parse_args(argv)


def main(argv=None):
    try:
        import signal
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    except (ImportError, AttributeError, ValueError):
        pass
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.init_config:
        return init_config(force=args.force)
    cfg = load_config()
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
            art = Path(os.environ.get("TMPDIR", "/tmp")) / ("wada-theme-preview-%s" % p["slug"])
        else:
            art = data_dir() / "palettes" / p["slug"]
        meta = None
    if args.preview:
        print_palette(meta if args.preset else meta_for_palette(p))
        return 0
    targets = resolve_targets(args, cfg, icons_follow=icons_follow_palette())
    if args.preset is None:
        build_artifact(p, art)
        meta = json.loads((art / "preset.json").read_text())
    print_palette(meta, verbose=False)
    ap = Applier(dry=args.dry_run)
    ap.no_open = args.no_open or not cfg.telegram_auto_open
    ap.force = args.force
    ap.apply(art, targets, st)
    if not args.dry_run:
        if any(t in targets for t in DESKTOP_TARGETS):
            st["current"] = history_entry(meta)
            st["history"] = (st["history"] + [history_entry(meta)])[-HISTORY_CAP:]
            if meta.get("combo") is not None and meta["combo"] not in st["seen"]:
                st["seen"].append(meta["combo"])
            save_state(st)
        elif "icons" in targets:
            save_state(st)
        if "shell" in targets:
            ap.verify_shell()
        log("done. Running apps: GTK/Alacritty pick up changes on restart; reload the Cursor window.")
        log("Telegram: Apply in the client if a theme was opened.  undo: wada-theme --revert")
        log("keep this look: wada-theme --save NAME    original: wada-theme --preset deep-slate")
    elif args.preset is None:                 # only the temporary preview artifact, never a preset
        shutil.rmtree(art, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
