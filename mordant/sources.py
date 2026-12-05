"""Palette sources: a Sanzo Wada combination, or one seed colour."""
from __future__ import annotations

import random
import sys

from .config import get_config
from .palette.derive import derive_color_palette, derive_palette, random_seed_color
from .palette.model import too_similar, validate_palette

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
