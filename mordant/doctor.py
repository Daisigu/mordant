"""What is installed, what a run would apply, and how to fix the gaps."""
from __future__ import annotations

import argparse

from . import branding as B
from . import detect as D
from .config import (
    config_path, get_config, icons_follow_palette, parse_target_list, resolve_targets,
)
from .paths import VERSION, data_dir, log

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
    verbose = bool(getattr(args, "verbose", False))
    log("%s %s doctor" % (B.APP_NAME, VERSION))
    log("  config  %s%s" % (cp, "" if cp.exists() else "   (none yet: `%s setup` writes one)" % B.APP_NAME))
    log("  data    %s" % data_dir())
    log("  distro  %s (%s)" % (D.os_release().get("PRETTY_NAME", "unknown"), D.distro_family() or "other"))
    log("")
    mark = {"ok": "ok  ", "warn": "WARN", "missing": "MISS"}
    items = doctor_items(cfg)
    width = max(len(i.label) for i in items)
    optional_ids = set(D.TERMINALS) | set(D.EDITORS) | {"telegram"}
    missing_opt = []
    for it in items:
        if it.status == "missing" and it.id in optional_ids and not verbose:
            missing_opt.append(it.label)
            continue
        log("  %s  %-*s  %s" % (mark[it.status], width, it.label, it.detail))
        if it.fix and it.status != "ok":
            log("        -> " + it.fix)
    if missing_opt:
        log("  ----  optional apps missing: %s%s"
            % (", ".join(missing_opt), "" if verbose else "  (mordant doctor --verbose)"))
    a = args or argparse.Namespace(only=None, skip=None, icons=False, no_open=False)
    try:
        plan = available_targets(resolve_targets(a, cfg, icons_follow=icons_follow_palette()), a, cfg, quiet=True)
    except SystemExit as e:
        plan = []
        log("\n  ! " + str(e))
    log("\na plain run would apply: " + (", ".join(plan) or "nothing"))
    return 0
