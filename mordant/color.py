"""Colour science: sRGB, relative luminance, Lab, OKLCH, mixing."""
from __future__ import annotations

import colorsys
import math
import re

from .paths import GNOME_ACCENTS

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


def _fit(h, c, l0, ok, step=0.01, span=0.3):
    """Nudge OKLCH lightness from l0 (alternating up/down) until ok(hex) holds."""
    best = from_oklch(l0, c, h)
    for i in range(int(span / step) + 1):
        for sgn in ((1,) if i == 0 else (1, -1)):
            hx_ = from_oklch(l0 + sgn * i * step, c, h)
            if ok(hx_):
                return hx_
    return best

