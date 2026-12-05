"""Icon theme tinting, generation, desktop overrides, audit."""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .. import branding as B
from .. import detect as D
from ..color import hex2rgb
from ..paths import data_dir, home, log


def _cfg():
    from .. import _app
    return _app.get_config()


# -------------------------------------------------------------- icon theme
# Opt-in "icons" target: take the icon theme in use (WhiteSur, Papirus, ...),
# map every colour in its SVGs (and embedded / plain PNGs, with Pillow) onto a
# duotone ramp of the palette, and write the result as ~/.local/share/icons/
# Wada-Icons-<slug>.  Symbolic icons are left alone (GTK recolours those itself).
# The generated theme holds the recoloured base files plus tinted copies of
# app icons that the base theme does not provide (looked up from installed
# .desktop files via hicolor and /usr/share/pixmaps).  Everything else, and
# any leftover hicolor overrides, resolves through Inherits=<base>,hicolor.
ICON_PREFIX = B.ICON_PREFIX
ICON_KEEP = 3               # generated themes kept on disk (newest first)
ICON_STAMP = ".%s-icons.json" % B.APP_NAME
ICON_VERSION = 3
_ICON_NAMED = {"white": "#ffffff", "black": "#000000", "gray": "#808080", "grey": "#808080",
               "silver": "#c0c0c0", "red": "#ff0000", "maroon": "#800000", "purple": "#800080",
               "teal": "#008080", "gold": "#ffd700", "orange": "#ffa500", "yellow": "#ffff00",
               "green": "#008000", "lime": "#00ff00", "blue": "#0000ff", "navy": "#000080",
               "aqua": "#00ffff", "cyan": "#00ffff", "fuchsia": "#ff00ff", "magenta": "#ff00ff",
               "olive": "#808000", "pink": "#ffc0cb", "brown": "#a52a2a"}
_RE_HEX = re.compile(r"(?<!url\()(?<!url\(')(?<!url\(\")(?<!href=\")(?<!href=')"
                     r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])")
_RE_RGB = re.compile(r"rgb(a?)\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
_RE_NAMED = re.compile(r"((?:fill|stroke|stop-color|flood-color|(?<![-\w])color)\s*[=:]\s*[\"']?\s*)("
                       + "|".join(_ICON_NAMED) + r")\b")
_RE_PNG = re.compile(r"((?:xlink:)?href=[\"'])data:image/png;base64,([^\"']+)([\"'])")


def icon_ramp(h):
    """Luminance (0..1) -> palette colour stops: shadows, accent in the middle, fg on top."""
    return [(0.00, h["raise1"]), (0.22, h["raise2"]), (0.38, h["accent_dark"]),
            (0.52, h["accent"]), (0.74, h["accent_light"]), (0.93, h["fg"]), (1.00, h["fg"])]


def icon_lut(h):
    """256 (r, g, b) entries indexed by luma byte."""
    stops = [(x, hex2rgb(c)) for x, c in icon_ramp(h)]
    lut = []
    for i in range(256):
        t, k = i / 255.0, 0
        while k < len(stops) - 2 and t > stops[k + 1][0]:
            k += 1
        (t0, c0), (t1, c1) = stops[k], stops[k + 1]
        f = 0.0 if t1 == t0 else max(0.0, min(1.0, (t - t0) / (t1 - t0)))
        lut.append(tuple(int(round(a + (b - a) * f)) for a, b in zip(c0, c1)))
    return lut


def _luma(r, g, b):
    return int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))


def tint_svg_text(text, lut, png_tint=None):
    """Recolour every colour literal in an SVG string; embedded PNGs through png_tint(bytes)."""
    def hex_sub(m):
        v = m.group(1)
        if len(v) == 3:
            v = "".join(c * 2 for c in v)
        r, g, b = lut[_luma(int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))]
        return "#%02x%02x%02x%s" % (r, g, b, v[6:])

    def rgb_sub(m):
        r, g, b = lut[_luma(*(min(255, int(x)) for x in m.group(2, 3, 4)))]
        return "rgb%s(%d,%d,%d" % (m.group(1), r, g, b)

    def named_sub(m):
        v = _ICON_NAMED[m.group(2)]
        r, g, b = lut[_luma(int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))]
        return "%s#%02x%02x%02x" % (m.group(1), r, g, b)

    def png_sub(m):
        import base64
        raw = base64.b64decode(re.sub(r"\s+", "", m.group(2)))
        out = png_tint(raw)
        return "%sdata:image/png;base64,%s%s" % (m.group(1), base64.b64encode(out).decode(), m.group(3))

    if png_tint:
        text = _RE_PNG.sub(png_sub, text)
    text = _RE_HEX.sub(hex_sub, text)
    text = _RE_RGB.sub(rgb_sub, text)
    return _RE_NAMED.sub(named_sub, text)


def tint_png_bytes(raw, lut):
    """Gradient-map a PNG (or XPM) through the ramp (alpha kept).  Needs Pillow."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    grey = im.convert("L")
    chans = [grey.point([c[k] for c in lut]) for k in range(3)]
    out = Image.merge("RGBA", chans + [im.getchannel("A")])
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def _is_symbolic(rel):
    parts = rel.replace("\\", "/").split("/")
    return "symbolic" in parts[:-1] or parts[-1].lower().rsplit(".", 1)[0].endswith("-symbolic") \
        or ".symbolic." in parts[-1].lower()


def _icon_job(job):
    src, dst, lut = job
    lut = [tuple(c) for c in lut]
    try:
        low = src.lower()
        if low.endswith((".svg", ".svgz")):
            png = (lambda raw: tint_png_bytes(raw, lut)) if _HAVE_PIL else None
            if low.endswith(".svgz"):
                import gzip
                text = gzip.decompress(Path(src).read_bytes()).decode("utf-8", "surrogateescape")
            else:
                text = Path(src).read_text(encoding="utf-8", errors="surrogateescape")
            if png is None and _RE_PNG.search(text):
                return 0                                   # embedded raster, no Pillow: inherit base
            out = tint_svg_text(text, lut, png)
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_text(out, encoding="utf-8", errors="surrogateescape")
        elif low.endswith(".xpm"):
            if not _HAVE_PIL:
                return 0                                   # XPM needs Pillow; doctor notes when missing
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            # Pillow reads XPM; we re-encode as PNG so the tinted theme stays portable
            out_path = Path(dst)
            if out_path.suffix.lower() == ".xpm":
                out_path = out_path.with_suffix(".png")
            Path(out_path).write_bytes(tint_png_bytes(Path(src).read_bytes(), lut))
        else:
            if not _HAVE_PIL:
                return 0
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_bytes(tint_png_bytes(Path(src).read_bytes(), lut))
        return 1
    except Exception:
        return 0                                           # a broken file just falls back to the base


try:
    import PIL  # noqa: F401
    _HAVE_PIL = True
except ImportError:
    _HAVE_PIL = False


def icon_theme_dirs():
    out = [D.xdg_data_home() / "icons", home() / ".icons"] + [d / "icons" for d in D.system_data_dirs()]
    seen, res = set(), []
    for d in out:
        if str(d) not in seen:
            seen.add(str(d))
            res.append(d)
    return res


def find_icon_theme(name):
    for d in icon_theme_dirs():
        if (d / name / "index.theme").exists():
            return d / name
    return None


def icon_palette_hash(h, base, base_dir, abs_sig=None):
    import hashlib
    try:
        stamp = int((Path(base_dir) / "index.theme").stat().st_mtime)
    except OSError:
        stamp = 0
    return hashlib.sha1(json.dumps([ICON_VERSION, base, stamp, icon_ramp(h), _HAVE_PIL, abs_sig or []]).encode()).hexdigest()[:16]


def make_index_theme(base_index, base, slug):
    """Copy the base's directory layout; point Inherits at the base and hicolor."""
    out, seen_hdr = [], False
    for line in base_index.splitlines():
        key = line.split("=", 1)[0].strip()
        if line.strip() == "[Icon Theme]":
            seen_hdr = True
        elif line.startswith("[") and seen_hdr:
            seen_hdr = False
        if seen_hdr and key in ("Name", "Comment", "Inherits", "Example"):
            if key == "Example":
                out.append(line)
            continue
        out.append(line)
        if seen_hdr and line.strip() == "[Icon Theme]":
            out += ["Name=%s Icons (%s)" % (B.LABEL_PREFIX, slug),
                    "Comment=%s recoloured to the %s palette %s" % (base, B.APP_NAME, slug),
                    "Inherits=%s,hicolor" % base]
    return "\n".join(out) + "\n"



EXTRA_DATA_DIRS = ("/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop")


def xdg_data_dirs():
    """XDG data dirs (user first) plus the flatpak / snap export dirs even when the session env lacks them."""
    out, seen = [], set()
    extra = [D.xdg_data_home() / "flatpak/exports/share"] if EXTRA_DATA_DIRS else []
    for d in D.xdg_data_dirs() + extra + [Path(x) for x in EXTRA_DATA_DIRS]:
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def desktop_application_dirs():
    dirs = [d / "applications" for d in xdg_data_dirs()]
    extra = [D.xdg_data_home() / "applications"]
    out, seen = [], set()
    for d in dirs + extra:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def desktop_entry_icon(text):
    """Icon= from the [Desktop Entry] group (absolute paths included; localization keys ignored)."""
    in_entry = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_entry = s == "[Desktop Entry]"
            continue
        if in_entry and s.startswith("Icon=") and not s.startswith("Icon["):
            return s.split("=", 1)[1].strip() or None
    return None


def installed_desktop_icons():
    """Unique Icon names from installed .desktop files.  Absolute Icon= paths are skipped."""
    names, seen = [], set()
    for d in desktop_application_dirs():
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            icon = desktop_entry_icon(text)
            if not icon or icon.startswith("/") or icon.startswith("file:"):
                continue
            icon = re.sub(r"\.(png|svg|svgz|xpm)$", "", icon, flags=re.I)
            if icon and icon not in seen:
                seen.add(icon)
                names.append(icon)
    return names


def hicolor_roots():
    roots = [D.xdg_data_home() / "icons/hicolor", home() / ".icons/hicolor"]
    for d in xdg_data_dirs():
        roots.append(d / "icons" / "hicolor")
    out, seen = [], set()
    for r in roots:
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def pixmap_dirs():
    dirs = [D.xdg_data_home() / "pixmaps", home() / ".pixmaps"]
    for d in xdg_data_dirs():
        dirs.append(d / "pixmaps")
    out, seen = [], set()
    for r in dirs:
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def base_theme_icon_names(base_dir):
    """Icon names the base theme itself provides (non-symbolic svg/png, including symlinks)."""
    names = set()
    base_dir = Path(base_dir)
    for p in base_dir.rglob("*"):
        if not p.suffix.lower() in (".svg", ".png", ".svgz"):
            continue
        rel = str(p.relative_to(base_dir))
        if _is_symbolic(rel):
            continue
        names.add(p.stem)
    return names


def _pixmap_dest_rel(name, src):
    ext = Path(src).suffix.lower()
    if ext == ".svg":
        return "scalable/apps/%s.svg" % name
    size = None
    if _HAVE_PIL:
        try:
            from PIL import Image
            with Image.open(src) as im:
                w, h = im.size
            if w == h and w > 0:
                size = w
        except Exception:
            size = None
    if size:
        return "%dx%d/apps/%s.png" % (size, size, name)
    return "scalable/apps/%s.png" % name


def theme_parents(base_dir):
    """Inherits= chain of an icon theme as dirs (hicolor excluded), nearest first."""
    out, seen, todo = [], {Path(base_dir).name}, [Path(base_dir)]
    while todo:
        cur = todo.pop(0)
        try:
            text = (cur / "index.theme").read_text(errors="replace")
        except OSError:
            continue
        m = re.search(r"^Inherits\s*=\s*(.+)$", text, re.M)
        for n in (m.group(1).split(",") if m else []):
            n = n.strip()
            if n and n not in seen and n.lower() != "hicolor":
                seen.add(n)
                d = find_icon_theme(n)
                if d:
                    out.append(d)
                    todo.append(d)
    return out


_ICON_EXTS = (".png", ".svg", ".svgz", ".xpm")


def index_icon_files(roots, wanted):
    """One walk per root: {name: [(rel, src), ...]} for the wanted names.  The same relative path
    in several roots resolves to the first root (so a user hicolor file beats the system one)."""
    found, seen = {}, set()
    for root in roots:
        if not Path(root).is_dir():
            continue
        for dirpath, _, files in os.walk(root):
            for fn in files:
                stem, ext = os.path.splitext(fn)
                if stem not in wanted or ext.lower() not in _ICON_EXTS:
                    continue
                src = os.path.join(dirpath, fn)
                rel = os.path.relpath(src, root).replace("\\", "/")
                if _is_symbolic(rel) or (stem, rel) in seen:
                    continue
                seen.add((stem, rel))
                found.setdefault(stem, []).append((rel, src))
    return found


def find_fallback_icons(name, have_base=None, extra_roots=()):
    """Locations of an icon the base theme lacks: parent themes, hicolor (user first), then pixmaps.

    Returns a list of (dest_relative_path, source_path).  The first root that has the icon wins,
    so a user hicolor override beats the system one.
    """
    if have_base is not None and name in have_base:
        return []
    got = index_icon_files(list(extra_roots), {name}).get(name) or index_icon_files(hicolor_roots(), {name}).get(name)
    if got:
        return got
    for d in pixmap_dirs():
        for ext in (".svg", ".png"):
            src = d / (name + ext)
            if src.is_file():
                return [(_pixmap_dest_rel(name, src), str(src))]
    return []


_ICON_CONTEXT = {
    "apps": "Applications", "places": "Places", "actions": "Actions",
    "mimes": "MimeTypes", "devices": "Devices", "categories": "Categories",
    "status": "Status", "emblems": "Emblems", "emotes": "Emotes",
    "animations": "Animations", "preferences": "Applications",
}


def icon_dir_spec(rel):
    """index.theme section for a directory such as 128x128/apps or scalable/apps."""
    rel = rel.replace("\\", "/").strip("/")
    context, size_tok = "Applications", None
    for p in rel.split("/"):
        if p in _ICON_CONTEXT:
            context = _ICON_CONTEXT[p]
        elif p == "scalable" or re.match(r"^\d", p):
            size_tok = p
    header = "[%s]\n" % rel
    if size_tok == "scalable" or size_tok is None:
        return header + "Size=64\nContext=%s\nType=Scalable\nMinSize=8\nMaxSize=512\n" % context
    m = re.match(r"^(\d+)(?:x(\d+))?(?:@(\d+)x)?$", size_tok or "")
    size = int(m.group(1)) if m else 64
    scale = int(m.group(3) or 1) if m else 1
    out = header + "Size=%d\nContext=%s\nType=Fixed\n" % (size, context)
    if scale > 1:
        out += "Scale=%d\n" % scale
    return out


def add_theme_directories(index_text, rel_dirs):
    """Append newly used icon directories to Directories= and add their sections."""
    rel_dirs = [d.replace("\\", "/").strip("/") for d in rel_dirs if d]
    listed = set()
    for line in index_text.splitlines():
        if line.startswith("Directories=") or line.startswith("ScaledDirectories="):
            listed.update(x.strip() for x in line.split("=", 1)[1].split(",") if x.strip())
    fresh, seen = [], set()
    for d in rel_dirs:
        if d not in listed and d not in seen:
            seen.add(d)
            fresh.append(d)
    if not fresh:
        return index_text
    scaled = [d for d in fresh if "@" in d.split("/")[0]]
    fixed = [d for d in fresh if d not in scaled]
    lines = index_text.splitlines()

    def append_csv(key, items):
        if not items:
            return
        for i, line in enumerate(lines):
            if line.startswith(key + "="):
                sep = "" if line.endswith("=") or line.endswith(",") else ","
                lines[i] = line + sep + ",".join(items)
                return
        lines.append("%s=%s" % (key, ",".join(items)))

    append_csv("Directories", fixed)
    append_csv("ScaledDirectories", scaled)
    body = "\n".join(lines).rstrip() + "\n\n"
    for d in fresh:
        body += icon_dir_spec(d) + "\n"
    return body


def collect_fallback_jobs(base_dir, dest_root, lut):
    """Jobs and destination directories for app icons the base theme itself lacks: they come from the
    base's parent themes, hicolor (also flatpak/snap exports) or pixmaps -- never left to resolve untinted."""
    have = base_theme_icon_names(base_dir)
    wanted = {n for n in installed_desktop_icons() if n not in have}
    jobs, dirs = [], set()
    found = index_icon_files(theme_parents(base_dir), wanted)       # parent themes beat hicolor, as in GTK
    found.update(index_icon_files(hicolor_roots(), wanted - set(found)))
    for name in sorted(wanted):
        got = found.get(name)
        if not got:
            for d in pixmap_dirs():
                for ext in (".svg", ".png"):
                    src = d / (name + ext)
                    if src.is_file() and not got:
                        got = [(_pixmap_dest_rel(name, src), str(src))]
        for rel, src in got or []:
            rel = _svgz_rel(rel)
            jobs.append((src, str(Path(dest_root) / rel), lut))
            dirs.add(str(Path(rel).parent).replace("\\", "/"))
    return jobs, dirs


# ------------------------------------------- desktop entries, absolute Icon= paths
OVERRIDE_MARK = "X-%s-Override=true" % B.LABEL_PREFIX


def parse_desktop_entry(text):
    """Unlocalised keys of the [Desktop Entry] group."""
    out, inside = {}, False
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            inside = t == "[Desktop Entry]"
            continue
        if inside and "=" in t and not t.startswith("#"):
            k, v = t.split("=", 1)
            if "[" not in k:
                out.setdefault(k.strip(), v.strip())
    return out


def desktop_visible(entry):
    if entry.get("Type", "Application") != "Application":
        return False
    if entry.get("NoDisplay", "").lower() == "true" or entry.get("Hidden", "").lower() == "true":
        return False
    only = [x for x in entry.get("OnlyShowIn", "").split(";") if x]
    not_in = [x for x in entry.get("NotShowIn", "").split(";") if x]
    return (not only or "GNOME" in only) and "GNOME" not in not_in


def scan_desktop_entries():
    """(effective, originals): {desktop id: {path, text, entry}}.  effective = what the shell sees
    (user dir first); originals skips our own overrides, i.e. the entry as the app shipped it."""
    effective, originals = {}, {}
    for d in desktop_application_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            try:
                text = f.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            rec = {"path": f, "text": text, "entry": parse_desktop_entry(text)}
            effective.setdefault(f.name, rec)
            if OVERRIDE_MARK not in text:
                originals.setdefault(f.name, rec)
    return effective, originals


def abs_icon_path(icon):
    if icon.startswith("file://"):
        return icon[7:]
    return icon if icon.startswith("/") else None


def override_icon_name(desktop_id):
    return "%s-app-%s" % (B.FILE_PREFIX, re.sub(r"[^A-Za-z0-9_.-]", "-", desktop_id[:-8] if desktop_id.endswith(".desktop") else desktop_id))


def collect_abs_icons():
    """Visible apps whose Icon= is an absolute path: [{id, name, src, rel, path}] plus leftovers [(id, reason)]."""
    _, originals = scan_desktop_entries()
    todo, left = [], []
    for did, rec in sorted(originals.items()):
        e = rec["entry"]
        ap = abs_icon_path(e.get("Icon", ""))
        if not ap or not desktop_visible(e):
            continue
        try:
            src = os.path.realpath(ap)
        except OSError:
            src = ap
        ext = os.path.splitext(src)[1].lower()
        if not os.path.isfile(src):
            left.append((did, "icon file %s does not exist" % ap))
        elif ext not in _ICON_EXTS:
            left.append((did, "unsupported icon format %s" % (ext or "?")))
        else:
            name = override_icon_name(did)
            rel = "scalable/apps/%s.svg" % name if ext in (".svg", ".svgz") else _pixmap_dest_rel(name, src)
            todo.append({"id": did, "name": name, "src": src, "rel": rel, "path": str(rec["path"])})
    return todo, left


def desktop_override_text(text, new_icon, orig_path):
    """The original .desktop text with only Icon= changed, plus a marker line."""
    out, inside, done = [], False, False
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            if inside and not done:
                out.append("Icon=" + new_icon)
                done = True
            inside = t == "[Desktop Entry]"
            out.append(line)
            if inside:
                out.append(OVERRIDE_MARK)
            continue
        if inside and re.match(r"^Icon\s*=", line):
            if not done:
                out.append("Icon=" + new_icon)
                done = True
            continue
        out.append(line)
    if inside and not done:
        out.append("Icon=" + new_icon)
    head = "# %s: icon recoloured by %s (original: %s). Removed by `%s --icons-off` / --revert.\n" % (
        B.APP_NAME, B.APP_NAME, orig_path, B.APP_NAME)
    return head + "\n".join(out) + "\n"


def remove_override(entry, dry=False):
    """entry: {"path", "orig"} (or a plain path).  Restores a backed-up user file, else deletes ours."""
    if not isinstance(entry, dict):
        entry = {"path": entry, "orig": None}
    path = Path(entry["path"])
    if not path.exists():
        return
    try:
        if OVERRIDE_MARK not in path.read_text(encoding="utf-8", errors="surrogateescape"):
            return                                   # not ours any more: never touch it
    except OSError:
        return
    if entry.get("orig") and Path(entry["orig"]).exists():
        log("  restore " + str(path))
        if not dry:
            shutil.copy2(entry["orig"], path)
    else:
        log("  remove  %s (icon override)" % path)
        if not dry:
            path.unlink()


def sync_overrides(abs_items, st, cfg, dry=False):
    """Write user-local .desktop overrides for apps with absolute icon paths (tracked in st["overrides"]).
    Returns (written, skipped[(id, reason)])."""
    user_apps = D.xdg_data_home() / "applications"
    edit_user = bool(D.cfg_get(cfg, "icons", "edit_user_desktop", default=False))
    tracked = {e["path"]: e for e in known_overrides(st)}
    wanted, written, skipped = {}, [], []
    for it in abs_items:
        target = user_apps / it["id"]
        orig = Path(it["path"])
        entry = {"path": str(target), "orig": None}
        if target.exists() and OVERRIDE_MARK not in target.read_text(encoding="utf-8", errors="surrogateescape"):
            if not edit_user:
                skipped.append((it["id"], "user-owned .desktop, left alone (set [icons] edit_user_desktop = true to allow a backed-up edit of %s)" % target))
                continue
            keep = data_dir() / "desktop-backups" / it["id"]
            if not keep.exists() and not dry:
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, keep)
            entry["orig"] = str(keep)
        elif str(target) in tracked:
            entry["orig"] = tracked[str(target)].get("orig")
        text = orig.read_text(encoding="utf-8", errors="surrogateescape")
        new = desktop_override_text(text, it["name"], orig)
        log("  override %s -> Icon=%s" % (target, it["name"]))
        if not dry:
            user_apps.mkdir(parents=True, exist_ok=True)
            target.write_text(new, encoding="utf-8", errors="surrogateescape")
        wanted[str(target)] = entry
        written.append(it["id"])
    for path, entry in tracked.items():
        if path not in wanted:
            remove_override(entry, dry)
    for did, reason in skipped:
        log("  left alone %s: %s" % (did, reason))
    if not dry:
        st["overrides"] = list(wanted.values())
    return written, skipped


def abs_icons_signature(items):
    sig = []
    for it in items:
        try:
            stt = os.stat(it["src"])
            sig.append([it["name"], it["src"], stt.st_size, int(stt.st_mtime)])
        except OSError:
            sig.append([it["name"], it["src"], 0, 0])
    return sig


def generate_icon_theme(palette_hex, slug, base, dry=False, force=False):
    """Build (or reuse) $XDG_DATA_HOME/icons/<Prefix>Icons-<slug>.  Returns (name, dir, status)."""
    base_dir = find_icon_theme(base)
    if not base_dir:
        raise FileNotFoundError("icon theme %r not found in %s" % (base, ", ".join(map(str, icon_theme_dirs()))))
    name = ICON_PREFIX + slug
    dest = D.xdg_data_home() / "icons" / name
    abs_items, _ = collect_abs_icons()
    sig = icon_palette_hash(palette_hex, base, base_dir, abs_icons_signature(abs_items))
    stamp = dest / ICON_STAMP
    if not force and stamp.exists():
        try:
            if json.loads(stamp.read_text()).get("sig") == sig:
                return name, dest, "cached"
        except ValueError:
            pass
    if dry:
        return name, dest, "would-generate"
    tmp = dest.with_name(name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    lut = icon_lut(palette_hex)
    jobs, links, made = [], [], 0
    for d, dirs, files in os.walk(base_dir):
        rel_d = os.path.relpath(d, base_dir)
        rel_d = "" if rel_d == "." else rel_d
        for dn in list(dirs):
            full = os.path.join(d, dn)
            rel = os.path.join(rel_d, dn)
            if os.path.islink(full):
                dirs.remove(dn)
                if not _is_symbolic(rel + "/x"):
                    links.append((rel, os.readlink(full), True))
            elif _is_symbolic(rel + "/x"):
                dirs.remove(dn)
            else:
                (tmp / rel).mkdir(parents=True, exist_ok=True)
        for fn in files:
            rel = os.path.join(rel_d, fn)
            full = os.path.join(d, fn)
            low = fn.lower()
            if _is_symbolic(rel) or not low.endswith(_ICON_EXTS):
                continue
            if os.path.islink(full):
                links.append((rel, os.readlink(full), False))
            else:
                jobs.append((full, str(tmp / _svgz_rel(rel)), lut))
    fb_jobs, fb_dirs = collect_fallback_jobs(base_dir, tmp, lut)
    jobs.extend(fb_jobs)
    for it in abs_items:
        jobs.append((it["src"], str(tmp / it["rel"]), lut))
        fb_dirs.add(str(Path(it["rel"]).parent).replace("\\", "/"))
    import multiprocessing
    nproc = max(1, min(8, os.cpu_count() or 1))
    if len(jobs) > 200 and nproc > 1:
        with multiprocessing.get_context("fork").Pool(nproc) as pool:
            made = sum(pool.imap_unordered(_icon_job, jobs, chunksize=64))
    else:
        made = sum(_icon_job(j) for j in jobs)
    # symlinks: keep relative ones whose target we generated; anything else (absolute, svgz, dangling)
    # becomes a tinted copy of the file it resolves to, so it can never fall through to the base untinted
    kept, extra = 0, []
    for rel, target, is_dir in links:
        link = tmp / _svgz_rel(rel)
        link.parent.mkdir(parents=True, exist_ok=True)
        real = os.path.realpath(os.path.join(base_dir, rel))
        if is_dir and not os.path.isabs(target):
            try:
                link.symlink_to(target)
                kept += 1
            except OSError:
                pass
            continue
        if not is_dir and not os.path.isabs(target) and not target.lower().endswith(".svgz"):
            tgt = os.path.normpath(os.path.join(os.path.dirname(link), target))
            if os.path.exists(tgt) and os.path.commonpath([tgt, str(tmp)]) == str(tmp):
                try:
                    link.symlink_to(target)
                    kept += 1
                    continue
                except OSError:
                    pass
        if not is_dir and os.path.isfile(real) and real.lower().endswith(_ICON_EXTS) and not _is_symbolic(rel):
            extra.append((real, str(link), lut))
    made += sum(_icon_job(j) for j in extra)
    index = make_index_theme((base_dir / "index.theme").read_text(), base, slug)
    (tmp / "index.theme").write_text(add_theme_directories(index, fb_dirs))
    stamp_t = tmp / ICON_STAMP
    stamp_t.write_text(json.dumps({"sig": sig, "base": base, "slug": slug, "files": made, "links": kept,
                                   "fallbacks": len(fb_jobs), "overrides": len(abs_items),
                                   "ts": time.strftime("%Y-%m-%d %H:%M:%S")}))
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    cache_tool = D.detect_icon_cache_tool().data.get("bin")
    if cache_tool:
        subprocess.run([cache_tool, "-q", "-f", "-t", str(dest)], capture_output=True, timeout=300)
    return name, dest, "generated"


def _svgz_rel(rel):
    return rel[:-5] + ".svg" if rel.lower().endswith(".svgz") else rel


def theme_has_overrides(name):
    d = find_icon_theme((name or "").strip("'"))
    try:
        return bool(d and int(json.loads((d / ICON_STAMP).read_text()).get("overrides") or 0))
    except (OSError, ValueError):
        return False


def known_overrides(st):
    """Tracked overrides plus any marker file in the user applications dir (self-healing if the state was lost)."""
    out = {e["path"]: e for e in st.get("overrides", []) if isinstance(e, dict)}
    d = D.xdg_data_home() / "applications"
    for f in sorted(d.glob("*.desktop")) if d.is_dir() else []:
        if str(f) in out:
            continue
        try:
            if OVERRIDE_MARK in f.read_text(encoding="utf-8", errors="surrogateescape"):
                keep = data_dir() / "desktop-backups" / f.name
                out[str(f)] = {"path": str(f), "orig": str(keep) if keep.exists() else None}
        except OSError:
            pass
    return list(out.values())


def remove_all_overrides(st, dry=False):
    for e in known_overrides(st):
        remove_override(e, dry)
    if not dry:
        st["overrides"] = []


def _ramp_buckets(lut):
    b = set()
    for r, g, bl in lut:
        for dr in (-1, 0, 1):
            for dg in (-1, 0, 1):
                for db in (-1, 0, 1):
                    b.add(((r >> 4) + dr, (g >> 4) + dg, (bl >> 4) + db))
    return b


def off_ramp_fraction(path, buckets):
    """Share of opaque pixels whose colour is not on the palette ramp (None when it cannot be rendered)."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), 48, 48)
    except Exception:
        return None
    px, n, rs, w_, h_ = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride(), pb.get_width(), pb.get_height()
    tot = off = 0
    for y in range(h_):
        row = y * rs
        for x in range(w_):
            i = row + x * n
            if n == 4 and px[i + 3] < 200:
                continue
            tot += 1
            if ((px[i] >> 4), (px[i + 1] >> 4), (px[i + 2] >> 4)) not in buckets:
                off += 1
    return off / tot if tot else 0.0


OFF_RAMP_LIMIT = 0.15


def audit_icons(theme, palette_hex=None):
    """Resolve the icon of every visible app through GTK against `theme`.  Rows: (id, name, icon, resolved, status)
    with status tinted | off-ramp | base | missing | absolute (+ reason).  None when GTK bindings are missing."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except Exception:
        return None
    theme = (theme or "").strip("'")
    gen = find_icon_theme(theme)
    t = Gtk.IconTheme()
    t.set_search_path([str(d) for d in icon_theme_dirs()])
    t.set_custom_theme(theme)
    buckets = _ramp_buckets(icon_lut(palette_hex)) if palette_hex else None
    _, left = collect_abs_icons()
    reasons = dict(left)
    effective, originals = scan_desktop_entries()
    rows = []
    for did, rec in sorted(effective.items()):
        e = rec["entry"]
        if not desktop_visible(e):
            continue
        icon, name = e.get("Icon", ""), e.get("Name", did)
        if not icon:
            rows.append((did, name, icon, None, "missing: no Icon= key"))
            continue
        ap = abs_icon_path(icon)
        if ap:
            why = reasons.get(did) or ("user-owned .desktop, left alone" if str(rec["path"]).startswith(str(D.xdg_data_home()))
                                       else "no override written")
            rows.append((did, name, icon, ap, "absolute: " + why))
            continue
        info = t.lookup_icon(icon, 64, 0)
        path = info.get_filename() if info else None
        if not path:
            rows.append((did, name, icon, None, "missing: not found in the theme chain"))
        elif gen and Path(path).resolve().is_relative_to(gen.resolve()):
            frac = off_ramp_fraction(path, buckets) if buckets else None
            if frac is not None and frac > OFF_RAMP_LIMIT:
                rows.append((did, name, icon, path, "off-ramp: %d%% of pixels outside the palette ramp" % round(frac * 100)))
            else:
                rows.append((did, name, icon, path, "tinted"))
        else:
            rows.append((did, name, icon, path, "base: resolved outside the generated theme"))
    return rows


def log_audit(rows, limit=25):
    if rows is None:
        log("  icon audit skipped: python3 GTK bindings (gi) not available")
        return
    ok = sum(1 for r in rows if r[4] == "tinted")
    log("  icon audit: %d of %d visible apps resolve to tinted icons" % (ok, len(rows)))
    for r in [r for r in rows if r[4] != "tinted"][:limit]:
        log("    - %-34s Icon=%s -> %s" % (r[0], r[2][:40], r[4]))


def prune_icon_themes(keep_names, limit=ICON_KEEP):
    base = D.xdg_data_home() / "icons"
    gen = sorted((p for pre in [ICON_PREFIX] + B.LEGACY_ICON_PREFIXES for p in base.glob(pre + "*")
                  if p.is_dir() and not p.name.endswith(".tmp")),
                 key=lambda p: p.stat().st_mtime, reverse=True)
    kept = 0
    for p in gen:
        if p.name in keep_names or kept < limit:
            kept += 1 if p.name not in keep_names else 0
            continue
        shutil.rmtree(p, ignore_errors=True)


def current_icon_base(cur_theme, st, cfg):
    """The theme to recolour: config.icons_base, else the theme in use (never one of ours)."""
    if cfg.icons_base:
        return cfg.icons_base
    cur = (cur_theme or "").strip().strip("'")
    if B.is_our_icon_theme(cur):
        return (st.get("icons") or {}).get("base") or "Adwaita"
    return cur or "Adwaita"


