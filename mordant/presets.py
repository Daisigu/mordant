"""Built-in and user presets: read, build, save."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import branding as B
from . import detect as D
from .color import nearest_accent_name, slugify
from .config import get_config, shell_themes_dir
from .migrate import normalize_theme_names
from .palette.model import deep_slate_palette
from .paths import EXT_ID, SCRIPT_DIR, data_dir, log
from .render.files import (
    materialize_shell_base, render_alacritty, render_cursor_theme, render_gtk,
    render_shell_css, render_wallpaper,
)
from .state import load_state
from .telegram import palette_from_meta, render_telegram_theme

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
    out.mkdir(parents=True)
    (out / "alacritty.toml").write_text(render_alacritty(p))
    (out / "gtk3.css").write_text(render_gtk(p, 3))
    (out / "gtk4.css").write_text(render_gtk(p, 4))
    sh = out / "shell-theme/gnome-shell"
    sh.mkdir(parents=True)
    base_css = materialize_shell_base(sh)
    if base_css is None:
        shutil.rmtree(out / "shell-theme")
        log("  note: no GNOME Shell base theme found: the shell part of this palette is skipped (mordant doctor)")
    else:
        (sh / "gnome-shell.css").write_text(render_shell_css(p, yaru_css=base_css))
    (out / "cursor-theme.json").write_text(render_cursor_theme(p))
    cfg = get_config()
    wp = render_wallpaper(p, out / "wallpaper", p["seed"] if seed is None else seed,
                          size=cfg.wallpaper_size)
    render_telegram_theme(p, out / "telegram.tdesktop-theme", wallpaper=wp)
    accent = nearest_accent_name(p["hex"]["accent"])
    # Include size in wallpaper_name when it's not the default desktop size
    default_size = (3120, 2080)
    size_suffix = "" if cfg.wallpaper_size == default_size else "-%dx%d" % cfg.wallpaper_size
    meta = {"slug": p["slug"], "label": p["label"], "shell_dir": p["shell_dir"],
            "accent": accent, "gtk_theme": "adw-gtk3-dark", "wallpaper": wp.name,
            "wallpaper_name": "%s-%s-capsules%s%s" % (B.FILE_PREFIX, p["slug"], size_suffix, wp.suffix),
            "wallpaper_size": cfg.wallpaper_size,
            "cursor": {"ext_id": EXT_ID, "label": p["label"], "theme_file": "cursor-theme.json"},
            "telegram": "telegram.tdesktop-theme",
            "combo": p["combo"], "combo_names": p["combo_names"], "seed": p["seed"],
            "hex": p["hex"], "names": p["names"]}
    (out / "preset.json").write_text(json.dumps(meta, indent=1))
    return out



def sync_ext_counter(st):
    """Single source of truth for the editor extension version counter.

    The counter in state.json can drift from files on disk (manual deletes,
    crashed runs).  Prefer the highest 1.0.N seen in editor-ext/, then state.
    """
    ext = st.setdefault("ext", {"counter": 0, "themes": []})
    highest = int(ext.get("counter") or 0)
    d = data_dir() / "editor-ext"
    if d.is_dir():
        for path in list(d.glob("%s-*.vsix" % B.EXT_NAME)) + list(d.glob("wada-palette-*.vsix")):
            m = re.search(r"-(\d+)\.(\d+)\.(\d+)\.vsix$", path.name)
            if m:
                highest = max(highest, int(m.group(3)))
        pkg = d / "package.json"
        if pkg.exists():
            try:
                ver = json.loads(pkg.read_text()).get("version") or ""
                m = re.match(r"\d+\.\d+\.(\d+)$", ver)
                if m:
                    highest = max(highest, int(m.group(1)))
            except (OSError, ValueError):
                pass
    ext["counter"] = highest
    return highest
# ---------------------------------------------------------------- --save
def _presets_dir_is_install_tree(path):
    """True when path is the shipped (read-only) presets tree or inside SCRIPT_DIR."""
    try:
        path = path.resolve()
        root = SCRIPT_DIR.resolve()
    except OSError:
        return False
    shipped = (root / "presets")
    return path == root or path == shipped or shipped in path.parents or root in path.parents


def preset_write_dirs(slug):
    """User presets go under $XDG_DATA_HOME/mordant/presets; never into the install tree.

    `[paths] presets_dir` may add one extra writable location, but not the shipped
    `presets/` next to the code (those stay read-only built-ins).
    """
    dirs = [data_dir() / "presets" / slug]
    repo = D.cfg_get(get_config(), "paths", "presets_dir")
    if repo:
        base = D.expand(repo)
        if _presets_dir_is_install_tree(base):
            log("  ! paths.presets_dir=%s points at the mordant install/source tree; "
                "built-in presets are read-only — writing only to %s" % (base, dirs[0].parent))
        else:
            d = base / slug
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
                     "wada-deep-slate-1.0.0.vsix", "mordant-deep-slate-1.0.0.vsix"):
            if (src / name).exists():
                shutil.copy2(src / name, tmp / Path(name).name)
    ala_item = D.detect_terminal("alacritty", get_config())
    ala = Path(ala_item.data["config"] or "/nonexistent")
    if ala.exists():
        m = re.search(r"import\s*=\s*\[(.*?)\]", ala.read_text(), re.S)
        if m:
            for raw in re.findall(r'"([^"]+)"', m.group(1)):
                tp = Path(os.path.expanduser(raw))
                if tp.exists() and "/themes/" in raw.replace("\\", "/"):
                    shutil.copy2(tp, tmp / "alacritty.toml")
                    break
    for srcp, dst in ((D.xdg_config_home() / "gtk-3.0/gtk.css", "gtk3.css"),
                      (D.xdg_config_home() / "gtk-4.0/gtk.css", "gtk4.css")):
        if srcp.exists():
            shutil.copy2(srcp, tmp / dst)
    shell_name = subprocess.run(
        ["dconf", "read", "/org/gnome/shell/extensions/user-theme/name"],
        capture_output=True, text=True).stdout.strip().strip("'")
    shell_src = shell_themes_dir() / shell_name / "gnome-shell"
    if shell_name and shell_src.is_dir():
        shutil.copytree(shell_src, tmp / "shell-theme/gnome-shell")
    uri = _gsettings("org.gnome.desktop.background", "picture-uri")
    wp = Path(uri[7:]) if uri.startswith("file://") else None
    wp_file = "wallpaper.png"
    if wp and wp.exists():
        wp_file = "wallpaper" + wp.suffix
        shutil.copy2(wp, tmp / wp_file)
    tg = data_dir() / "telegram" / B.file_name(current.get("slug") or slug, ".tdesktop-theme")
    if not tg.exists():
        for pre in B.LEGACY_FILE_PREFIXES:
            old = data_dir() / "telegram" / ("%s-%s.tdesktop-theme" % (pre, current.get("slug") or slug))
            if old.exists():
                tg = old
    if tg.exists():
        shutil.copy2(tg, tmp / "telegram.tdesktop-theme")
    meta["slug"] = slug
    meta["label"] = meta.get("label") or ("%s %s" % (B.LABEL_PREFIX, slug))
    meta["shell_dir"] = shell_name or meta.get("shell_dir")
    meta["accent"] = _gsettings("org.gnome.desktop.interface", "accent-color") or meta.get("accent")
    meta["gtk_theme"] = _gsettings("org.gnome.desktop.interface", "gtk-theme") or meta.get("gtk_theme", "adw-gtk3-dark")
    meta["wallpaper"] = wp_file
    meta["wallpaper_name"] = wp.name if wp and wp.exists() else wp_file
    meta["telegram"] = "telegram.tdesktop-theme"
    meta["icons"] = {"theme": _gsettings("org.gnome.desktop.interface", "icon-theme"),
                     "base": (st.get("icons") or {}).get("base")}
    normalize_theme_names(meta)
    if "hex" in meta and not (tmp / "telegram.tdesktop-theme").exists():
        render_telegram_theme(palette_from_meta(meta), tmp / "telegram.tdesktop-theme",
                              wallpaper=tmp / wp_file if (tmp / wp_file).exists() else None)
    (tmp / "preset.json").write_text(json.dumps(meta, indent=1))
    if not (tmp / "preset.json").exists() or "hex" not in meta:
        # allow saving even without hex if live gtk/shell were copied
        pass
    if not (tmp / "gtk4.css").exists() and not (tmp / "alacritty.toml").exists():
        log("nothing to save: no applied %s theme files found" % B.APP_NAME)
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
