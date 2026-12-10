"""CLI entry: parse argv and dispatch."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
from pathlib import Path

from . import branding as B
from .apply import Applier, icons_off, restore_original, revert
from .color import contrast, hex2rgb
from .config import (
    format_target_status, icons_follow_palette, init_config, install_adw_gtk3,
    load_config, resolve_targets, setup_config,
)
from .doctor import available_targets, doctor
from .icons.bundle import audit_icons, log_audit
from .migrate import migrate_legacy
from .palette.derive import apply_accent_override, build_combos, load_colors
from .palette.model import ROLES, validate_palette
from .paths import DESKTOP_TARGETS, HISTORY_CAP, TARGETS, VERSION, data_dir, log
from .presets import (
    _gsettings, build_artifact, ensure_state, find_artifact, history_entry,
    list_presets, save_preset,
)
from .safety import install_guards
from .sources import SOURCES, pick_palette
from .state import load_state, save_state
from .telegram import palette_from_meta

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
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="doctor: list every optional missing app instead of a one-line summary")
    ap.add_argument("--current", action="store_true",
                    help="re-apply the current palette (no new palette), e.g. with --only cursor")
    ap.add_argument("--install-adw-gtk3", action="store_true", help="download adw-gtk3 into the user themes dir")
    ap.add_argument("--restore-original", action="store_true",
                    help="put back everything as it was before the first run (used by install.sh --uninstall)")
    ap.add_argument("--combo", type=int, metavar="N", help="use combination number N (1-348)")
    ap.add_argument("--name", metavar="COLOR", help="random combination containing a colour with this name")
    ap.add_argument("--color", metavar="HEX",
                    help="build the palette from one main colour, e.g. '#e85c0c' (or 'random')")
    ap.add_argument("--accent", metavar="HEX",
                    help="keep the current palette (or the one from --preset, --combo, --color or --current) "
                         "and replace only the main accent. Hover, active, accent text, selection and links "
                         "are re-derived; GTK, the shell, Telegram, the editor, Alacritty and icons follow. "
                         "Lightness is nudged when the accent would be under 3:1 on the background or accent "
                         "text under 7:1, and the change is printed")
    ap.add_argument("--tone", type=float, metavar="N",
                    help="soften or boost the current accent in OKLCH without changing its hue. "
                         "N is from -100 to 100: chroma is multiplied by (100+N)/100, so -40 keeps 60%%%% "
                         "of the chroma (calmer) and +40 boosts it. Example: %s --current --tone -40"
                         % B.APP_NAME)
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
    ap.add_argument("--size", metavar="WIDTHxHEIGHT",
                    help="wallpaper resolution in WIDTHxHEIGHT format, e.g. 1080x2340 (overrides config)")
    ap.add_argument("--phone", action="store_true",
                    help="generate phone wallpaper: 1080x2340 portrait PNG to XDG_PICTURES_DIR, no GNOME apply")
    ap.add_argument("--status", action="store_true", help="show the current palette and recent history")
    ap.add_argument("--version", action="version", version="%s %s" % (B.APP_NAME, VERSION))
    return ap.parse_args(argv)


def _explicit_palette(args):
    """True when the user asked for a palette other than the one already applied."""
    return bool(getattr(args, "color", None) or getattr(args, "random_color", None)
                or args.combo is not None or args.name or getattr(args, "source", None))


def _override_requested(args):
    """True when --accent or a non-zero --tone should rebuild the accent family."""
    tone = getattr(args, "tone", None)
    if getattr(args, "accent", None):
        return True
    return tone is not None and float(tone) != 0


def command_mutates(args):
    """False for commands that only read. Migration writes, so it stays off these."""
    if args.command in ("doctor", "audit-icons"):
        return False
    if args.status or args.list or args.list_targets or args.preview or args.dry_run:
        return False
    return True


def main(argv=None):
    install_guards()
    try:
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    except (ImportError, AttributeError, ValueError):
        pass
    if Path(sys.argv[0]).name in B.LEGACY_APP_NAMES:
        print("note: `%s` is now called `%s`; this alias keeps working for a while." % (Path(sys.argv[0]).name, B.APP_NAME),
              file=sys.stderr)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.init_config and command_mutates(args):
        migrate_legacy()
    if args.init_config:
        return init_config(force=args.force)
    if args.install_adw_gtk3:
        return install_adw_gtk3()
    cfg = load_config()
    if args.size:
        from .config import parse_size
        cfg.wallpaper_size = parse_size(args.size)
    if args.phone:
        cfg.wallpaper_size = (1080, 2340)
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
    if args.save and not _override_requested(args):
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
    if args.phone and not args.only:
        args.only = "wallpaper"
    targets = resolve_targets(args, cfg, icons_follow=icons_follow_palette())
    override = _override_requested(args)
    if args.current and args.preset is None and (st.get("current") or {}).get("slug"):
        args.preset = st["current"]["slug"]
        log("%s the current palette (%s)" % ("adjusting" if override else "re-applying", args.preset))
    if override and args.preset is None and not _explicit_palette(args):
        slug = (st.get("current") or {}).get("slug")
        if not slug:
            sys.exit("no current palette to adjust; pass --preset, --combo or --color, or apply a theme first")
        args.preset = slug
        log("keeping the current palette (%s)" % args.preset)
    if (not override and args.preset is None and targets == ["icons"] and not args.preview
            and not _explicit_palette(args)
            and (st.get("current") or {}).get("slug")):
        args.preset = st["current"]["slug"]
        log("icons only: using the current palette (%s)" % args.preset)
    snapshot = False
    p = None
    custom_size = args.size or args.phone
    if args.preset is not None and not override and not custom_size:
        name = args.preset or cfg.default_preset
        if not name:
            sys.exit("no preset name given and default_preset is not set in the config file")
        art = find_artifact(name)
        if not art:
            sys.exit("unknown preset %r (available: %s)" % (name, ", ".join(list_presets())))
        meta = json.loads((art / "preset.json").read_text())
        snapshot = True
    elif args.preset is not None and custom_size:
        name = args.preset or cfg.default_preset
        if not name:
            sys.exit("no preset name given and default_preset is not set in the config file")
        found = find_artifact(name)
        if not found:
            sys.exit("unknown preset %r (available: %s)" % (name, ", ".join(list_presets())))
        base = json.loads((found / "preset.json").read_text())
        if "hex" not in base:
            sys.exit("preset %r has no palette colours to adjust" % name)
        p = palette_from_meta(base)
        if args.preview or args.dry_run:
            art = Path(os.environ.get("TMPDIR", "/tmp")) / ("%s-preview-%s" % (B.APP_NAME, p["slug"]))
        else:
            size_suffix = "%dx%d" % cfg.wallpaper_size
            art = data_dir() / "palettes" / ("%s-%s" % (p["slug"], size_suffix))
        snapshot = False
    else:
        if args.preset is not None:
            name = args.preset or cfg.default_preset
            if not name:
                sys.exit("no preset name given and default_preset is not set in the config file")
            found = find_artifact(name)
            if not found:
                sys.exit("unknown preset %r (available: %s)" % (name, ", ".join(list_presets())))
            base = json.loads((found / "preset.json").read_text())
            if "hex" not in base:
                sys.exit("preset %r has no palette colours to adjust" % name)
            p = palette_from_meta(base)
        else:
            p = pick_palette(args, colors, combos, st, cfg)
        before = validate_palette(p) if override else []
        if override:
            try:
                p = apply_accent_override(p, accent=args.accent, tone=args.tone)
            except ValueError as e:
                sys.exit(str(e))
        problems = validate_palette(p)
        if override:
            problems = [item for item in problems if item not in before]
        if problems:
            log("warning: palette has low-contrast roles: " + "; ".join(problems))
        if args.preview or args.dry_run:
            art = Path(os.environ.get("TMPDIR", "/tmp")) / ("%s-preview-%s" % (B.APP_NAME, p["slug"]))
        else:
            art = data_dir() / "palettes" / p["slug"]
        meta = None
    if args.preview:
        print_palette(meta if snapshot else meta_for_palette(p))
        return 0
    targets = available_targets(resolve_targets(args, cfg, icons_follow=icons_follow_palette()), args, cfg)
    if not targets:
        log("nothing to apply on this machine: run `%s doctor`" % B.APP_NAME)
        return 0
    if not snapshot:
        build_artifact(p, art)
        meta = json.loads((art / "preset.json").read_text())
    print_palette(meta, verbose=False)
    ap = Applier(dry=args.dry_run)
    ap.no_open = args.no_open or not cfg.telegram_auto_open
    ap.force = args.force
    ap.phone_mode = args.phone
    ap.apply(art, targets, st)
    if not args.dry_run:
        if args.current and not override:
            save_state(st)                        # extension counter, icons, overrides; history untouched
        elif not args.phone and not custom_size and any(t in targets for t in DESKTOP_TARGETS):
            st["current"] = history_entry(meta)
            st["history"] = (st["history"] + [history_entry(meta)])[-HISTORY_CAP:]
            if meta.get("combo") is not None and meta["combo"] not in st["seen"]:
                st["seen"].append(meta["combo"])
            save_state(st)
        elif "icons" in targets:
            save_state(st)
        if args.save:
            rc = save_preset(args.save, force=args.force)
            if rc:
                return rc
        if "shell" in targets:
            ap.verify_shell()
        log("done. Running apps: GTK/terminals pick up changes on restart; reload the editor window.")
        log("Telegram: Apply in the client if a theme was opened.  undo: %s --revert" % B.APP_NAME)
        log("keep this look: %s --save NAME    original: %s --preset deep-slate" % (B.APP_NAME, B.APP_NAME))
    elif not snapshot:                         # only the temporary preview artifact, never a preset
        shutil.rmtree(art, ignore_errors=True)
    return 0
