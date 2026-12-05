"""Environment detection: what is installed, where it lives, and how to fix what is missing.

Nothing here writes to the user's system.  Every detected path can be overridden in the
config file, and every function returns an Item instead of raising when something is absent.
"""
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Item:
    id: str
    label: str
    status: str                     # "ok" | "warn" | "missing"
    detail: str = ""
    fix: str = ""
    data: dict = field(default_factory=dict)

    @property
    def ok(self):
        return self.status in ("ok", "warn")


# ---------------------------------------------------------------- XDG / OS
def home():
    return Path(os.environ.get("HOME", str(Path.home())))


def expand(p):
    return Path(os.path.expanduser(os.path.expandvars(str(p))))


def xdg_config_home():
    v = os.environ.get("XDG_CONFIG_HOME")
    return Path(v) if v else home() / ".config"


def xdg_data_home():
    v = os.environ.get("XDG_DATA_HOME")
    return Path(v) if v else home() / ".local/share"


def xdg_data_dirs():
    """User data dir first, then XDG_DATA_DIRS (or the usual system / flatpak / snap paths)."""
    raw = os.environ.get("XDG_DATA_DIRS")
    if raw:
        rest = [Path(p) for p in raw.split(":") if p.strip()]
    else:
        rest = [Path("/usr/local/share"), Path("/usr/share"),
                home() / ".local/share/flatpak/exports/share",
                Path("/var/lib/flatpak/exports/share"),
                Path("/var/lib/snapd/desktop")]
    out, seen = [], set()
    for d in [xdg_data_home()] + rest:
        d = d.resolve() if d.exists() else d
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def system_data_dirs():
    return xdg_data_dirs()[1:]


def xdg_user_dir(name, default):
    """XDG_<NAME>_DIR from user-dirs.dirs (or xdg-user-dir), else ~/<default>."""
    f = xdg_config_home() / "user-dirs.dirs"
    try:
        for line in f.read_text().splitlines():
            m = re.match(r'\s*XDG_%s_DIR="?([^"]*)"?' % name, line)
            if m:
                return Path(m.group(1).replace("$HOME", str(home())))
    except OSError:
        pass
    if shutil.which("xdg-user-dir"):
        try:
            r = subprocess.run(["xdg-user-dir", name], capture_output=True, text=True, timeout=5)
            out = r.stdout.strip()
            if r.returncode == 0 and out and Path(out) != home():
                return Path(out)
        except (OSError, subprocess.SubprocessError):
            pass
    return home() / default


def run(cmd, timeout=10):
    """stdout of a command, or '' when it is missing or fails."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def os_release():
    for p in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            text = Path(p).read_text()
        except OSError:
            continue
        out = {}
        for line in text.splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k] = v.strip().strip('"')
        return out
    return {}


def distro_family():
    rel = os_release()
    ids = ((rel.get("ID") or "") + " " + (rel.get("ID_LIKE") or "")).lower().split()
    for fam, names in (("debian", ("debian", "ubuntu")), ("fedora", ("fedora", "rhel", "centos")),
                       ("arch", ("arch", "manjaro")), ("suse", ("suse", "opensuse"))):
        if any(n in ids for n in names):
            return fam
    return "other"


def pkg_hint(pkgs):
    """`pkgs`: {family: package name}.  Returns a copy-pasteable install command."""
    fam = distro_family()
    name = pkgs.get(fam)
    if not name:
        return ""
    cmd = {"debian": "sudo apt install", "fedora": "sudo dnf install",
           "arch": "sudo pacman -S", "suse": "sudo zypper install"}[fam]
    return "%s %s" % (cmd, name)


def which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return Path(p)
    return None


def gnome_shell_version():
    out = run(["gnome-shell", "--version"])
    m = re.search(r"(\d+)(?:\.(\d+))?", out)
    return int(m.group(1)) if m else None


def gsettings_has_key(schema, key):
    """True/False when gsettings can tell, None when it cannot (missing tool, stubbed)."""
    if not shutil.which("gsettings"):
        return None
    keys = run(["gsettings", "list-keys", schema]).split()
    return None if not keys else key in keys


def flatpak_has(app):
    if not shutil.which("flatpak"):
        return False
    for d in (home() / ".local/share/flatpak/app", Path("/var/lib/flatpak/app")):
        if (d / app).is_dir():
            return True
    return bool(run(["flatpak", "info", app]))


def have_pillow():
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- config access
def cfg_get(cfg, *keys, default=None):
    d = getattr(cfg, "data", None) or {}
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


# ---------------------------------------------------------------- terminals
TERMINALS = {
    "alacritty": {"label": "Alacritty", "bins": ("alacritty",), "pkg": {"debian": "alacritty", "fedora": "alacritty", "arch": "alacritty"}},
    "kitty": {"label": "kitty", "bins": ("kitty",), "pkg": {"debian": "kitty", "fedora": "kitty", "arch": "kitty"}},
    "foot": {"label": "foot", "bins": ("foot", "footclient"), "pkg": {"debian": "foot", "fedora": "foot", "arch": "foot"}},
    "gnome-terminal": {"label": "GNOME Terminal", "bins": ("gnome-terminal",), "pkg": {}},
}


def _terminal_config_default(tid):
    if tid == "alacritty":
        return xdg_config_home() / "alacritty/alacritty.toml"
    if tid == "kitty":
        return xdg_config_home() / "kitty/kitty.conf"
    if tid == "foot":
        return xdg_config_home() / "foot/foot.ini"
    return None


def gnome_terminal_profile(cfg=None):
    """Profile UUID to recolour: config [terminal.gnome-terminal] profile, else the default one."""
    want = cfg_get(cfg, "terminal", "gnome-terminal", "profile")
    if want:
        return str(want)
    out = run(["gsettings", "get", "org.gnome.Terminal.ProfilesList", "default"]).strip().strip("'")
    return out or None


def detect_terminal(tid, cfg=None):
    spec = TERMINALS[tid]
    sect = cfg_get(cfg, "terminal", tid, default={}) or {}
    if sect.get("enabled") is False:
        pass                                    # reported as disabled by the caller
    exe = which(*spec["bins"])
    conf = expand(sect["config"]) if sect.get("config") else _terminal_config_default(tid)
    data = {"bin": str(exe) if exe else None, "config": str(conf) if conf else None}
    if tid == "gnome-terminal":
        prof = gnome_terminal_profile(cfg)
        data["profile"] = prof
        if exe and prof:
            return Item(tid, spec["label"], "ok", "profile %s" % prof, data=data)
        if exe:
            return Item(tid, spec["label"], "warn", "no default profile found",
                        "open GNOME Terminal once, or set [terminal.gnome-terminal] profile = \"<uuid>\"", data)
        return Item(tid, spec["label"], "missing", "gnome-terminal not found", "", data)
    if tid == "alacritty" and conf and not conf.exists():
        legacy = conf.with_suffix(".yml")
        if not legacy.exists():
            legacy = Path(str(conf.parent / "alacritty.yml"))
        if legacy.exists():
            return Item(tid, spec["label"], "warn", "only legacy %s found" % legacy,
                        "alacritty migrate   (converts the YAML config to alacritty.toml)", data)
    if exe or (conf and conf.exists()):
        return Item(tid, spec["label"], "ok", str(conf), data=data)
    fix = pkg_hint(spec["pkg"]) or "install %s, or set [terminal.%s] config = \"/path\"" % (spec["label"], tid)
    return Item(tid, spec["label"], "missing", "not installed", fix, data)


# ---------------------------------------------------------------- editors
EDITORS = {
    "cursor": {"label": "Cursor / Grok Build", "bins": ("cursor",), "dirs": ("Cursor",), "flatpak": None},
    "code": {"label": "VS Code", "bins": ("code",), "dirs": ("Code",), "flatpak": "com.visualstudio.code"},
    "vscodium": {"label": "VSCodium", "bins": ("codium", "vscodium"), "dirs": ("VSCodium",), "flatpak": "com.vscodium.codium"},
    "code-oss": {"label": "Code - OSS", "bins": ("code-oss",), "dirs": ("Code - OSS",), "flatpak": None},
    "code-insiders": {"label": "VS Code Insiders", "bins": ("code-insiders",), "dirs": ("Code - Insiders",), "flatpak": None},
    "windsurf": {"label": "Windsurf", "bins": ("windsurf",), "dirs": ("Windsurf",), "flatpak": None},
}


def detect_editor(eid, cfg=None):
    """Item.data: cli (argv prefix list), config_root (the dir that holds User/), flatpak."""
    spec = EDITORS[eid]
    sect = cfg_get(cfg, "editor", eid, default={}) or {}
    if eid == "cursor" and not sect:
        sect = {}
    cli, flat = None, None
    if sect.get("cli"):
        cli = [str(expand(sect["cli"]))] if os.sep in str(sect["cli"]) or "~" in str(sect["cli"]) else [str(sect["cli"])]
        if shutil.which(cli[0]) is None and not Path(cli[0]).exists():
            cli = None
    if cli is None:
        exe = which(*spec["bins"])
        if exe:
            cli = [str(exe)]
    if cli is None and spec["flatpak"] and flatpak_has(spec["flatpak"]):
        flat = spec["flatpak"]
        cli = ["flatpak", "run", flat]
    if sect.get("config_dir"):
        root = expand(sect["config_dir"])
    elif flat:
        root = home() / ".var/app" / flat / "config" / spec["dirs"][0]
    else:
        root = xdg_config_home() / spec["dirs"][0]
        if not root.exists():
            for d in spec["dirs"][1:]:
                if (xdg_config_home() / d).exists():
                    root = xdg_config_home() / d
    data = {"cli": cli, "config_root": str(root), "flatpak": flat}
    if cli is None:
        if root.exists():
            return Item(eid, spec["label"], "missing", "settings found at %s but no `%s` command" % (root, spec["bins"][0]),
                        "put `%s` on PATH (the editor can install it: Command Palette > Shell Command), or set [editor.%s] cli = \"/path\""
                        % (spec["bins"][0], eid), data)
        return Item(eid, spec["label"], "missing", "not installed",
                    "install it, or point at it with [editor.%s] cli = \"/path\"" % eid, data)
    note = "cli %s, settings %s" % (" ".join(cli), root)
    if not root.exists():
        return Item(eid, spec["label"], "warn", note + " (not created yet: launch the editor once)", "", data)
    return Item(eid, spec["label"], "ok", note, data=data)


# ---------------------------------------------------------------- telegram
def detect_telegram_item(cfg=None):
    """Item.data: path (str), kind: native | flatpak | snap."""
    explicit = cfg_get(cfg, "telegram", "path")
    if explicit:
        p = expand(explicit)
        if str(explicit).startswith("flatpak:"):
            app = str(explicit).split(":", 1)[1]
            return Item("telegram", "Telegram Desktop", "ok", "flatpak " + app,
                        data={"path": "flatpak:" + app, "kind": "flatpak"})
        if p.is_file() and os.access(p, os.X_OK):
            return Item("telegram", "Telegram Desktop", "ok", str(p), data={"path": str(p), "kind": "native"})
        return Item("telegram", "Telegram Desktop", "missing", "configured path %s is not an executable" % p,
                    "fix [telegram] path in the config", {"path": None})
    exe = which("telegram-desktop", "Telegram", "telegram")
    if exe:
        return Item("telegram", "Telegram Desktop", "ok", str(exe), data={"path": str(exe), "kind": "native"})
    for cand in (home() / "Apps/Telegram/Telegram", home() / "Telegram/Telegram",
                 home() / ".local/bin/telegram-desktop", Path("/usr/local/bin/telegram-desktop"),
                 Path("/usr/bin/telegram-desktop")):
        if cand.is_file() and os.access(cand, os.X_OK):
            return Item("telegram", "Telegram Desktop", "ok", str(cand), data={"path": str(cand), "kind": "native"})
    best, best_mtime = None, -1
    for d in [x / "applications" for x in xdg_data_dirs()]:
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            try:
                text = f.read_text(errors="ignore")
            except OSError:
                continue
            if "TelegramDesktop" not in text and "telegram-desktop" not in text.lower():
                continue
            m = re.search(r"^TryExec=(.+)$", text, re.M) or re.search(r"^Exec=(\S+)", text, re.M)
            e = m.group(1).strip() if m else None
            if e and Path(e).is_file() and os.access(e, os.X_OK) and f.stat().st_mtime >= best_mtime:
                best, best_mtime = Path(e), f.stat().st_mtime
    if best:
        return Item("telegram", "Telegram Desktop", "ok", str(best), data={"path": str(best), "kind": "native"})
    snap = Path("/snap/bin/telegram-desktop")
    if snap.exists():
        return Item("telegram", "Telegram Desktop", "ok", str(snap), data={"path": str(snap), "kind": "snap"})
    if flatpak_has("org.telegram.desktop"):
        return Item("telegram", "Telegram Desktop", "ok", "flatpak org.telegram.desktop",
                    data={"path": "flatpak:org.telegram.desktop", "kind": "flatpak"})
    return Item("telegram", "Telegram Desktop", "missing", "not found",
                "install it (flatpak install flathub org.telegram.desktop) or set [telegram] path = \"/path/to/Telegram\"",
                {"path": None})


# ---------------------------------------------------------------- GNOME pieces
USER_THEME_UUID = "user-theme@gnome-shell-extensions.gcampax.github.com"


def detect_user_theme():
    listed = run(["gnome-extensions", "list"]).split()
    enabled = run(["gnome-extensions", "list", "--enabled"]).split()
    present = USER_THEME_UUID in listed
    if not present:
        for d in [xdg_data_home()] + system_data_dirs():
            if (d / "gnome-shell/extensions" / USER_THEME_UUID).is_dir():
                present = True
    if USER_THEME_UUID in enabled or any(e.startswith("user-theme@") for e in enabled):
        return Item("user-theme", "User Themes extension", "ok", "enabled", data={"uuid": USER_THEME_UUID})
    if present:
        return Item("user-theme", "User Themes extension", "warn", "installed but not enabled",
                    "gnome-extensions enable " + USER_THEME_UUID, {"uuid": USER_THEME_UUID})
    hint = pkg_hint({"debian": "gnome-shell-extensions", "fedora": "gnome-shell-extension-user-theme",
                     "arch": "gnome-shell-extensions", "suse": "gnome-shell-extensions"})
    return Item("user-theme", "User Themes extension", "missing", "not installed",
                (hint or "install the 'user-theme' GNOME Shell extension from your distro") +
                "  then: gnome-extensions enable " + USER_THEME_UUID, {"uuid": USER_THEME_UUID})


def theme_dirs():
    return [xdg_data_home() / "themes", home() / ".themes"] + [d / "themes" for d in system_data_dirs()]


def find_gtk_theme(name):
    for d in theme_dirs():
        if (d / name).is_dir():
            return d / name
    return None


def detect_adw_gtk3(name="adw-gtk3-dark"):
    p = find_gtk_theme(name)
    if p:
        return Item("adw-gtk3", "adw-gtk3 GTK3 theme", "ok", str(p), data={"path": str(p)})
    hint = pkg_hint({"fedora": "adw-gtk3-theme", "arch": "adw-gtk-theme", "debian": "adw-gtk3"})
    return Item("adw-gtk3", "adw-gtk3 GTK3 theme", "missing", "not installed",
                "mordant --install-adw-gtk3   (user-local download)" + ("   or: " + hint if hint else ""), {})


def detect_accent():
    ver = gnome_shell_version()
    has = gsettings_has_key("org.gnome.desktop.interface", "accent-color")
    if has is False or (ver is not None and ver < 47):
        return Item("accent", "GNOME accent colour", "missing",
                    "needs GNOME 47+ (this is GNOME %s)" % (ver or "?"), "upgrade GNOME; everything else works without it", {})
    return Item("accent", "GNOME accent colour", "ok", "GNOME %s" % (ver or "?"), data={})


def shell_base_candidates(cfg=None):
    """Where the base GNOME Shell CSS can come from, best first: (kind, path)."""
    out = []
    want = cfg_get(cfg, "shell", "base", default="auto")
    if want and want != "auto":
        if want in ("yaru", "yaru-dark"):
            pass
        elif want in ("gresource", "adwaita"):
            for d in system_data_dirs():
                out.append(("gresource", d / "gnome-shell/gnome-shell-theme.gresource"))
            out.append(("gresource", Path("/usr/share/gnome-shell/gnome-shell-theme.gresource")))
            return out
        else:
            p = expand(want)
            return [("gresource", p)] if p.suffix == ".gresource" else [("dir", p)]
    for d in system_data_dirs():
        out.append(("dir", d / "gnome-shell/theme/Yaru-dark"))
    if want in ("yaru", "yaru-dark"):
        return out
    for d in system_data_dirs():
        out.append(("gresource", d / "gnome-shell/gnome-shell-theme.gresource"))
    return out


def detect_shell_base(cfg=None):
    for kind, p in shell_base_candidates(cfg):
        if kind == "dir" and (p / "gnome-shell.css").is_file():
            return Item("shell-base", "GNOME Shell base theme", "ok", "%s (Yaru-dark)" % p, data={"kind": "dir", "path": str(p)})
        if kind == "gresource" and p.is_file():
            if shutil.which("gresource"):
                return Item("shell-base", "GNOME Shell base theme", "ok", "%s (extracted with gresource)" % p,
                            data={"kind": "gresource", "path": str(p)})
            return Item("shell-base", "GNOME Shell base theme", "missing", "found %s but `gresource` is missing" % p,
                        pkg_hint({"debian": "libglib2.0-bin", "fedora": "glib2-devel", "arch": "glib2"}) or "install the glib tools (gresource)",
                        {"kind": "gresource", "path": str(p)})
    return Item("shell-base", "GNOME Shell base theme", "missing", "no Yaru-dark and no gnome-shell-theme.gresource found",
                "set [shell] base = \"/path/to/theme-dir-or.gresource\"", {})


def detect_icons_base(current_theme, cfg=None):
    name = cfg_get(cfg, "icons", "base")
    if not name or str(name).lower() == "auto":
        name = (current_theme or "").strip().strip("'")
    return name


# ---------------------------------------------------------------- wallpaper
def detect_wallpaper(cfg=None):
    sect = cfg_get(cfg, "wallpaper", default={}) or {}
    pictures = cfg_get(cfg, "paths", "pictures")
    base = expand(pictures) if pictures else xdg_user_dir("PICTURES", "Pictures")
    if sect.get("dir"):
        d = expand(sect["dir"])
        why = "[wallpaper] dir"
    else:
        d = base / (sect.get("subfolder") or "Wallpapers")
        why = "pictures dir %s / %s" % (base, sect.get("subfolder") or "Wallpapers")
    if not shutil.which("gsettings"):
        return Item("wallpaper", "Wallpaper", "missing", "gsettings not found", "", {"dir": str(d)})
    return Item("wallpaper", "Wallpaper", "ok", "%s (%s)" % (d, why), data={"dir": str(d), "pictures": str(base)})


def current_wallpaper_dir(pictures):
    """Folder of the wallpaper in use, when it sits inside the pictures dir (setup uses it as the default)."""
    uri = run(["gsettings", "get", "org.gnome.desktop.background", "picture-uri-dark"]).strip().strip("'") \
        or run(["gsettings", "get", "org.gnome.desktop.background", "picture-uri"]).strip().strip("'")
    if uri.startswith("file://"):
        d = Path(uri[7:]).parent
        try:
            d.relative_to(pictures)
            return d
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------- misc tools
def detect_pillow():
    if have_pillow():
        return Item("pillow", "Pillow (PNG/XPM icons, wallpapers)", "ok", "installed")
    return Item("pillow", "Pillow (PNG/XPM icons, wallpapers)", "warn",
                "not installed: wallpapers are SVG; PNG/XPM icon tinting is skipped",
                pkg_hint({"debian": "python3-pil", "fedora": "python3-pillow", "arch": "python-pillow"})
                or "pip install --user pillow")


def detect_icon_cache_tool():
    exe = which("gtk-update-icon-cache", "gtk4-update-icon-cache")
    if exe:
        return Item("icon-cache", "gtk-update-icon-cache", "ok", str(exe), data={"bin": str(exe)})
    return Item("icon-cache", "gtk-update-icon-cache", "warn", "not found: the icon theme is written without a cache (works, slightly slower)",
                pkg_hint({"debian": "libgtk-3-bin", "fedora": "gtk3", "arch": "gtk3"}), {})


def detect_gnome():
    ver = gnome_shell_version()
    sess = os.environ.get("XDG_CURRENT_DESKTOP", "")
    if not shutil.which("gsettings"):
        return Item("gnome", "GNOME session", "missing", "gsettings not found: this is not a GNOME system",
                    "mordant targets GNOME (Shell, GTK, libadwaita)", {"version": None})
    if ver is None and "GNOME" not in sess.upper():
        return Item("gnome", "GNOME session", "warn", "GNOME Shell not detected (XDG_CURRENT_DESKTOP=%s)" % (sess or "?"),
                    "terminal / editor / Telegram targets still work", {"version": None})
    if ver is not None and not (45 <= ver <= 50):
        return Item("gnome", "GNOME session", "warn", "GNOME %s (tested on 45-50)" % ver, "", {"version": ver})
    return Item("gnome", "GNOME session", "ok", "GNOME Shell %s" % (ver or "?"), data={"version": ver})
