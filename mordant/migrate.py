"""One-time migrations from wada-theme / legacy Wada-* name prefixes."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import branding as B
from . import detect as D
from .paths import data_dir, home, log
from .state import load_state, save_state, state_path

# Set on state.json only after the renames and the reference updates have all landed.
MARKER = "legacy_names_migrated"
USER_THEME_KEY = "/org/gnome/shell/extensions/user-theme/name"
ICON_SCHEMA = "org.gnome.desktop.interface"
ICON_KEY = "icon-theme"


def config_path():
    return D.xdg_config_home() / B.APP_NAME / "config.toml"


def _stored_theme_name(value):
    """Canonical form of a stored theme string, keeping dconf quotes. None if unchanged."""
    new = B.canonical_icon_name(value) or B.canonical_shell_name(value)
    if not new:
        return None
    raw = (value or "").strip()
    quoted = len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'"
    out = "'%s'" % new if quoted else new
    return out if out != value else None


def normalize_theme_names(obj):
    """Rewrite legacy Wada-* and Wada-Icons-* strings inside a JSON-like tree.

    Returns True when something changed. Used on load so a preset that still
    says Wada-Color-* is applied as Mordant-Color-*, and by the one-shot
    migration when it rewrites state and user presets on disk.
    """
    changed = False
    if isinstance(obj, dict):
        items = list(obj.items())
        for key, value in items:
            if isinstance(value, str):
                new = _stored_theme_name(value)
                if new is not None:
                    obj[key] = new
                    changed = True
            elif isinstance(value, (dict, list)) and normalize_theme_names(value):
                changed = True
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            if isinstance(value, str):
                new = _stored_theme_name(value)
                if new is not None:
                    obj[i] = new
                    changed = True
            elif isinstance(value, (dict, list)) and normalize_theme_names(value):
                changed = True
    return changed


def _run(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True)
    except OSError:
        return None


def _require_write(result, what):
    if result is None or result.returncode != 0:
        raise OSError("could not update %s; legacy migration will retry" % what)


def _rewrite_user_theme():
    current = _run(["dconf", "read", USER_THEME_KEY])
    if current is None or current.returncode != 0:
        return []
    new = B.canonical_shell_name(current.stdout)
    if not new:
        return []
    _require_write(_run(["dconf", "write", USER_THEME_KEY, "'%s'" % new]), "user-theme name")
    return ["user-theme %s -> %s" % (B.bare_theme_name(current.stdout), new)]


def _rewrite_icon_theme():
    current = _run(["gsettings", "get", ICON_SCHEMA, ICON_KEY])
    if current is None or current.returncode != 0:
        return []
    new = B.canonical_icon_name(current.stdout)
    if not new:
        return []
    _require_write(
        _run(["gsettings", "set", ICON_SCHEMA, ICON_KEY, "'%s'" % new]),
        "icon-theme",
    )
    return ["icon-theme %s -> %s" % (B.bare_theme_name(current.stdout), new)]


def _replace_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(path)


def _rewrite_json_files(paths, label):
    notes = []
    for path in paths:
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, (dict, list)):
            continue
        if normalize_theme_names(data):
            _replace_json(path, data)
            notes.append("%s %s" % (label, path.parent.name))
    return notes


def _user_preset_files():
    files = []
    for root in (data_dir() / "presets", data_dir() / "palettes"):
        if root.is_dir():
            files.extend(sorted(root.glob("*/preset.json")))
    return files


def _backup_manifests():
    root = data_dir() / "backups"
    if not root.is_dir():
        return []
    return sorted(root.glob("*/manifest.json"))


def _already_migrated():
    path = state_path()
    if not path.exists():
        return False
    try:
        return bool(json.loads(path.read_text()).get(MARKER))
    except (OSError, ValueError):
        return False


def migrate_legacy_names():
    """One-time rename of leftover Wada-* artefacts onto Mordant-* names.

    Shell themes under ~/.themes and $XDG_DATA_HOME/themes, icon themes under
    icons/, and alacritty theme files named wada-*.toml.  Idempotent.
    """
    notes = []
    theme_roots = []
    for root in (home() / ".themes", D.xdg_data_home() / "themes"):
        if root.is_dir():
            theme_roots.append(root)
    for root in theme_roots:
        for pre in B.LEGACY_SHELL_PREFIXES:
            for d in root.glob(pre + "*"):
                if not d.is_dir():
                    continue
                dest = root / (B.SHELL_PREFIX + d.name[len(pre):])
                if dest.exists():
                    continue
                d.rename(dest)
                notes.append("shell theme %s -> %s" % (d.name, dest.name))
    for root in (D.xdg_data_home() / "icons", home() / ".icons"):
        if not root.is_dir():
            continue
        for pre in B.LEGACY_ICON_PREFIXES:
            for d in root.glob(pre + "*"):
                if not d.is_dir():
                    continue
                dest = root / (B.ICON_PREFIX + d.name[len(pre):])
                if dest.exists():
                    continue
                d.rename(dest)
                notes.append("icon theme %s -> %s" % (d.name, dest.name))
    ala = D.xdg_config_home() / "alacritty/themes"
    if ala.is_dir():
        for pre in B.LEGACY_FILE_PREFIXES:
            for f in ala.glob(pre + "-*.toml"):
                dest = ala / (B.FILE_PREFIX + f.name[len(pre):])
                if dest.exists():
                    continue
                f.rename(dest)
                notes.append("alacritty %s -> %s" % (f.name, dest.name))
    return notes


def _move_legacy_app_dirs():
    """Move wada-theme's config and data to mordant's and fix paths inside."""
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
    return notes


def _rewrite_live_references():
    """Point every stored theme name at the directory the rename just produced.

    The directory rename and these writes are one migration: the state marker
    is recorded only after this returns, so a crash in the middle retries.
    """
    notes = []
    notes.extend(_rewrite_user_theme())
    notes.extend(_rewrite_icon_theme())
    notes.extend(_rewrite_json_files(_user_preset_files(), "preset"))
    notes.extend(_rewrite_json_files(_backup_manifests(), "backup"))
    st = load_state()
    if normalize_theme_names(st):
        notes.append("state theme names")
    st[MARKER] = True
    save_state(st)
    return notes


def migrate_legacy():
    """First mutating command after the rename: move data, then theme names, once.

    Read-only commands never call this. A later command sees the marker and
    returns without touching a Wada-* directory that showed up afterwards.
    """
    if _already_migrated():
        return []
    notes = _move_legacy_app_dirs()
    notes.extend(migrate_legacy_names())
    notes.extend(_rewrite_live_references())
    for n in notes:
        log("migrated: " + n)
    return notes

