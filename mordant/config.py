"""User config, target selection, and editor/shell path helpers."""
from __future__ import annotations

import copy
import io
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

from . import branding as B
from . import detect as D
from . import runtime
from .paths import OPT_IN_TARGETS, TARGETS, home, log


def parse_size(size_str):
    """Parse WIDTHxHEIGHT format, raise SystemExit on invalid input."""
    if not size_str or 'x' not in size_str:
        raise SystemExit("size must be in WIDTHxHEIGHT format, e.g. 1080x2340")
    parts = size_str.split('x', 1)
    if len(parts) != 2:
        raise SystemExit("size must be in WIDTHxHEIGHT format, e.g. 1080x2340")
    try:
        w, h = int(parts[0]), int(parts[1])
        if w < 16 or h < 16:
            raise ValueError
        return (w, h)
    except (TypeError, ValueError):
        raise SystemExit("size width and height must be integers >= 16")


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
# presets_dir = "~/mordant-presets"       # optional extra --save destination (not the install tree)

# [wallpaper]
# dir = "~/Pictures/Wallpapers"    # full path wins over pictures + subfolder
# subfolder = "Wallpapers"
# width = 3120                      # desktop default; portrait (height > width) uses horizontal capsules
# height = 2080                     # CLI: --size WIDTHxHEIGHT or --phone (1080x2340)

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
# edit_user_desktop = false        # true = backed-up edit of your .desktop files with absolute Icon=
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

def config_path():
    return D.xdg_config_home() / B.APP_NAME / "config.toml"


def get_config():
    """The config loaded by load_config(), or defaults if nothing has been loaded."""
    return runtime.config if runtime.config is not None else Config()


def load_config(path=None):
    """Read the user config (or defaults).  Invalid TOML or unknown targets raise SystemExit."""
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
            # Imported here: sources imports get_config from this module.
            from .sources import SOURCES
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
    runtime.config = cfg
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
