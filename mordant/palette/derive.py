"""Derive a desktop palette from a Sanzo Wada combination or one seed colour."""
from __future__ import annotations

import copy
import json
import random
import re
import urllib.request

from .. import branding as B
from ..color import (
    _fit, _hue_diff, chroma, contrast, delta_e, from_hsl, from_oklch, hsl,
    hue_dist, lab, mix, normalize_hex, oklch, shade, slugify,
)
from ..paths import COLORS_URL, SCRIPT_DIR, data_dir, log
from .model import FAMILIES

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
# ------------------------------------------------- seed-colour generator
# One main colour -> a full dark palette, built from OKLCH tonal ramps
# (OKLab, Bjorn Ottosson; the same idea as Material You's HCT tones).














# ANSI families: (normal role, bright role, fixed OKLCH hue)
_ANSI = (("red", "coral", 27), ("green", "cobalt", 142), ("yellow", "cursor", 100),
         ("blue", "salvia", 258), ("magenta", "laelia", 330), ("cyan", "calamine", 195))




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


# ------------------------------------------------- accent override / tone
# Roles rebuilt from the main accent. Everything else in the palette stays.
_ACCENT_DERIVED = ("accent", "accent_hover", "accent_dark", "accent_dark2", "accent_light")
_SLUG_OVR = re.compile(r"(?:-a[0-9a-f]{6}|-t[mp][0-9d]+)+$")
_SHELL_OVR = re.compile(r"(?:-Accent-[0-9A-F]{6}|-Tone-[mp][0-9d]+)+$")
_LABEL_OVR = re.compile(
    r" \((?:accent #[0-9a-f]{6}|tone [+-]?\d+(?:\.\d+)?)"
    r"(?:, (?:accent #[0-9a-f]{6}|tone [+-]?\d+(?:\.\d+)?))*\)$")


def _tone_value(tone):
    """None, or a float in [-100, 100]. ValueError otherwise."""
    if tone is None:
        return None
    try:
        tone = float(tone)
    except (TypeError, ValueError):
        raise ValueError("--tone must be a number from -100 to 100 (got %r)" % (tone,))
    if tone != tone or tone < -100.0 or tone > 100.0:
        raise ValueError("--tone must be between -100 and 100 (got %s)" % tone)
    return tone


def _tone_token(tone):
    neg = tone < 0
    n = abs(float(tone))
    if abs(n - round(n)) < 1e-9:
        body = str(int(round(n)))
    else:
        body = ("%.4f" % n).rstrip("0").rstrip(".").replace(".", "d")
    return ("m" if neg else "p") + body


def _scale_chroma(hexv, tone):
    """OKLCH chroma * (100+tone)/100. Hue and lightness stay."""
    L, C, H = oklch(hexv)
    return from_oklch(L, max(0.0, C * (100.0 + tone) / 100.0), H)


def apply_accent_override(palette, accent=None, tone=None):
    """Keep palette, replace or soften the main accent, rebuild only what hangs off it.

    ``accent`` is a hex colour (the new main accent). ``tone`` is -100..100:
    OKLCH chroma is multiplied by ``(100+tone)/100`` and the hue is not changed,
    so -40 is a calmer version of the same accent. Lightness moves only to keep
    the accent at least 3:1 on the background (and under the foreground text)
    and accent text at least 7:1 on the background. Each move is printed.
    """
    tone = _tone_value(tone)
    if accent is None and (tone is None or tone == 0):
        return palette
    p = copy.deepcopy(palette)
    hx = p["hex"]
    bg, fg = hx["bg"], hx["fg"]
    notes = []
    src = normalize_hex(accent) if accent else hx["accent"]
    if tone not in (None, 0):
        src = _scale_chroma(src, tone)
    L, C, H = oklch(src)

    def fill_ok(c):
        return contrast(c, bg) >= 3.0 and contrast(fg, c) >= 3.0

    acc = src
    if not fill_ok(acc):
        nudged = _fit(H, C, L, fill_ok, span=0.55)
        if nudged.lower() != acc.lower():
            notes.append(
                "adjusted accent %s -> %s (lightness): accent/bg %.2f:1 -> %.2f:1, "
                "fg/accent %.2f:1 -> %.2f:1"
                % (acc, nudged, contrast(acc, bg), contrast(nudged, bg),
                   contrast(fg, acc), contrast(fg, nudged)))
            acc = nudged
            L, C, H = oklch(acc)

    text_c = C * 0.75
    text_L = max(0.74, min(0.94, L + 0.16))
    guess = from_oklch(text_L, text_c, H)

    def text_ok(c):
        return contrast(c, bg) >= 7.0

    light = guess if text_ok(guess) else _fit(H, text_c, text_L, text_ok, span=0.4)
    if light.lower() != guess.lower():
        notes.append(
            "adjusted accent_light %s -> %s (lightness): text/bg %.2f:1 -> %.2f:1"
            % (guess, light, contrast(guess, bg), contrast(light, bg)))
    hx["accent"] = acc
    hx["accent_hover"] = from_oklch(min(0.98, L + 0.04), C, H)
    hx["accent_dark"] = from_oklch(max(0.0, L - 0.04), C, H)
    hx["accent_dark2"] = from_oklch(max(0.0, L - 0.07), C, H)
    hx["accent_light"] = light
    hx["selection"] = light
    hx["link"] = light
    names = p.setdefault("names", {})
    if accent and tone not in (None, 0):
        names["accent"] = "accent %s, tone %+g" % (acc, tone)
    elif accent:
        names["accent"] = "accent %s" % acc
    else:
        names["accent"] = "tone %+g" % tone
    for role in _ACCENT_DERIVED[1:] + ("selection", "link"):
        names[role] = "derived"
    root = _SLUG_OVR.sub("", p["slug"])
    slug = root + "-a" + acc[1:]
    if tone not in (None, 0):
        slug += "-t" + _tone_token(tone)
    p["slug"] = slug
    label = _LABEL_OVR.sub("", p.get("label") or root)
    desc = []
    if accent:
        desc.append("accent %s" % acc)
    if tone not in (None, 0):
        desc.append("tone %+g" % tone)
    if desc:
        p["label"] = "%s (%s)" % (label, ", ".join(desc))
    shell = _SHELL_OVR.sub("", p.get("shell_dir") or (B.SHELL_PREFIX + root))
    extra = ["Accent-" + acc[1:].upper()]
    if tone not in (None, 0):
        extra.append("Tone-" + _tone_token(tone))
    p["shell_dir"] = shell + "-" + "-".join(extra)
    for line in notes:
        log(line)
    return p
