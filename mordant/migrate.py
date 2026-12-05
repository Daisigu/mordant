"""One-time migrations from wada-theme / legacy Wada-* name prefixes."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import branding as B
from . import detect as D
from .paths import data_dir, home, log


def config_path():
    return D.xdg_config_home() / B.APP_NAME / "config.toml"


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
    for n in notes:
        log("migrated: " + n)
    return notes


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
    notes.extend(migrate_legacy_names())
    return notes

