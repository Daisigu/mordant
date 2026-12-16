"""CSS/JSON recolouring against a palette (Yaru greys + Adwaita accents)."""
from __future__ import annotations

import re

from ..color import chroma, delta_e, hex2rgb, lab, rgb2hex
from ..palette.model import DEEP_SLATE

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


def _chromatic_fallback(hexv, hx):
    """Map an unknown chromatic CSS colour onto the closest accent/state role.

    Stock Adwaita (and other non-Yaru bases) carry blues/greens/oranges that are
    not in YARU_ROLE; without this they stay as the base defined them.
    """
    if chroma(hexv) <= 12:
        return None
    roles = ("accent", "accent_light", "accent_dark", "accent_hover",
             "red", "coral", "green", "cobalt", "yellow", "cursor",
             "blue", "salvia", "magenta", "laelia", "cyan", "calamine")
    best, best_d = None, 1e9
    for r in roles:
        if r not in hx:
            continue
        d = delta_e(hexv, hx[r])
        if d < best_d:
            best, best_d = r, d
    return best if best is not None and best_d < 55 else None


def recolor(text, ref_roles, palette, yaru=False, unknown=None):
    hx = palette["hex"]

    def repl(m):
        tok = m.group(0)
        if tok.startswith("rgb"):
            nums = re.findall(r"[\d.]+", tok)
            r, g, b = (int(float(x)) for x in nums[:3])
            alpha = nums[3] if len(nums) > 3 else None
            key = rgb2hex((r, g, b))
            if yaru:
                if min(r, g, b) >= 236 and max(r, g, b) - min(r, g, b) <= 2:
                    role = "fg"
                else:
                    role = ref_roles.get(key) or _gray_fallback(key) or _chromatic_fallback(key, hx)
                    if role is None:
                        if unknown is not None:
                            unknown.add(key)
                        return tok
            else:
                role = ref_roles.get(key)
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
            role = _gray_fallback(key) or _chromatic_fallback(key, hx)
            if role is None and unknown is not None:
                unknown.add(key)
        return (hx[role] + alpha) if role else tok
    return _TOK.sub(repl, text)


def pin_shell_accent(css, palette):
    """Replace GNOME Shell accent variables with palette colours.

    Yaru and Adwaita Shell themes use ``-st-accent-color`` / ``-st-accent-fg-color``
    so widgets follow the desktop ``accent-color`` setting. A mordant theme must
    not: every accent-tinted rule (quick toggles, menu headers, focus rings,
    sliders, calendar, OSD, login bits, …) should use the palette instead.
    Hex literals still go through ``recolor``; this only pins the variables.
    """
    hx = palette["hex"]
    # fg first so a naive substring replace cannot touch -st-accent-fg-color
    css = css.replace("-st-accent-fg-color", hx["fg"])
    return css.replace("-st-accent-color", hx["accent"])

