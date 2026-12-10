"""Apply a palette to the desktop and roll it back.

Applier holds the backup/write/gsettings primitives. Each target is a method
dispatched through the target registry. A failure mid-run restores the files
and settings this run already changed.
"""
from __future__ import annotations

import datetime
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import branding as B
from . import detect as D
from .config import editor_info, editor_settings_files, get_config, selected_editor_profiles, shell_themes_dir, wall_dir
from .edits import set_alacritty_import, set_foot_include, set_json_string, set_kitty_include
from .migrate import normalize_theme_names
from .icons.bundle import (
    ICON_STAMP, _HAVE_PIL, audit_icons, collect_abs_icons, current_icon_base,
    find_icon_theme, generate_icon_theme, icon_theme_dirs, log_audit,
    prune_icon_themes, remove_all_overrides, sync_overrides, theme_has_overrides,
)
from .paths import EXT_CAP, TARGETS, data_dir, log, tilde
from .presets import sync_ext_counter
from .render.files import gnome_terminal_settings, materialize_shell_base, render_foot, render_kitty, render_shell_css, vsix_bytes
from .state import load_state, save_state
from .targets.registry import REGISTRY, apply_target, register_defaults
from .telegram import detect_telegram, open_telegram_theme, palette_from_meta, render_telegram_theme

# ------------------------------------------------------------------ applier
class Applier:
    def __init__(self, dry=False):
        self.dry = dry
        self.ts = time.strftime("%Y%m%d-%H%M%S")
        self.bdir = data_dir() / "backups" / self.ts
        self.files = {}      # abs path -> backup relpath or None
        self.settings = {}
        self.targets = []
        self.t0 = datetime.datetime.now()
        self.no_open = False
        self.st = {}

    # --- primitives
    READONLY = {("gsettings", "get"), ("dconf", "read"), ("gnome-extensions", "list"),
                ("journalctl", "--user")}

    def run(self, cmd, check=False):
        if self.dry and (cmd[0], cmd[1]) not in self.READONLY:
            log("  [dry-run] " + " ".join(map(str, cmd)))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if check and r.returncode:
            raise RuntimeError("%s failed: %s" % (" ".join(map(str, cmd)), r.stderr.strip()))
        return r

    def backup_file(self, path):
        path = Path(path)
        key = str(path)
        if key in self.files:
            return
        if path.exists():
            rel = "files/%d_%s" % (len(self.files), path.name)
            if not self.dry:
                (self.bdir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, self.bdir / rel)
            self.files[key] = rel
        else:
            self.files[key] = None

    def write(self, path, text):
        self.backup_file(path)
        log("  write " + str(path))
        if not self.dry:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text)

    def copy(self, src, dst):
        self.backup_file(dst)
        log("  copy  %s -> %s" % (Path(src).name, dst))
        if not self.dry:
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)

    def gget(self, schema, key):
        return self.run(["gsettings", "get", schema, key]).stdout.strip()

    def gset(self, schema, key, value):
        self.settings.setdefault("%s %s" % (schema, key), self.gget(schema, key))
        log("  gsettings %s %s = %s" % (schema.split(".")[-1], key, value))
        self.run(["gsettings", "set", schema, key, value])

    def shell_theme_name(self):
        return self.run(["dconf", "read", "/org/gnome/shell/extensions/user-theme/name"]).stdout.strip()

    def set_shell_theme(self, dirname, reload=True):
        self.settings.setdefault("shell-theme", self.shell_theme_name())
        log("  dconf user-theme/name = %s" % (dirname or "''"))
        if reload:
            self.run(["dconf", "write", "/org/gnome/shell/extensions/user-theme/name", "''"])
            if not self.dry:
                time.sleep(1.0)
        self.run(["dconf", "write", "/org/gnome/shell/extensions/user-theme/name", "'%s'" % dirname])

    # --- targets
    def alacritty(self, art, meta):
        item = D.detect_terminal("alacritty", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".toml")
        tdir = cfg.parent / "themes"
        self.write(tdir / name, (art / "alacritty.toml").read_text())
        text = cfg.read_text() if cfg.exists() else ""
        self.write(cfg, set_alacritty_import(text, tilde(tdir / name)))

    def kitty(self, art, meta):
        item = D.detect_terminal("kitty", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".conf")
        self.write(cfg.parent / "themes" / name, render_kitty(palette_from_meta(meta)))
        self.write(cfg, set_kitty_include(cfg.read_text() if cfg.exists() else "", "themes/" + name))
        if shutil.which("pkill"):
            self.run(["pkill", "-USR1", "-x", "kitty"])      # kitty reloads its config on SIGUSR1

    def foot(self, art, meta):
        item = D.detect_terminal("foot", get_config())
        cfg = Path(item.data["config"])
        name = B.file_name(meta["slug"], ".ini")
        tpath = cfg.parent / "themes" / name
        self.write(tpath, render_foot(palette_from_meta(meta)))
        self.write(cfg, set_foot_include(cfg.read_text() if cfg.exists() else "", tilde(tpath)))

    def gnome_terminal(self, art, meta):
        item = D.detect_terminal("gnome-terminal", get_config())
        prof = item.data.get("profile")
        if not prof:
            log("  ! no GNOME Terminal profile found, skipping")
            return
        schema = "org.gnome.Terminal.Legacy.Profile:/org/gnome/terminal/legacy/profiles:/:%s/" % prof
        for key, val in gnome_terminal_settings(palette_from_meta(meta)):
            self.gset(schema, key, val)

    def editor(self, eid, art, meta, st):
        label = meta["label"]
        info = editor_info(eid)
        cli = info.data["cli"]
        if not cli:
            log("  %s CLI not found, skipping" % D.EDITORS[eid]["label"])
            return
        c = meta["cursor"]
        if "vsix" in c:
            vsix = art / c["vsix"]
        else:
            vsix = self.build_palette_vsix(art, meta, st)
        profiles = selected_editor_profiles(eid)
        installed = False
        for prof in profiles:
            cmd = list(cli) + ["--install-extension", str(vsix), "--force"]
            if prof:
                cmd += ["--profile", prof]
            log("  %s install (%s): %s" % (eid, prof or "default", Path(vsix).name))
            r = self.run(cmd)
            if r.returncode:
                log("    ! install failed: " + (r.stderr or r.stdout).strip()[:200])
            else:
                installed = True
                self.drop_legacy_extensions(cli, prof)
        for f in editor_settings_files(eid):
            self.backup_file(f)
            text = f.read_text() if f.exists() else "{}\n"
            text = set_json_string(text, "workbench.colorTheme", label)
            text = set_json_string(text, "workbench.preferredDarkColorTheme", label)
            log("  write " + str(f))
            if not self.dry:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text)

    def drop_legacy_extensions(self, cli, prof):
        """After the new extension is in, remove the pre-rename one (legacy ids) from that profile."""
        extra = ["--profile", prof] if prof else []
        r = self.run(list(cli) + ["--list-extensions"] + extra)
        have = {x.strip().lower() for x in (r.stdout or "").split() if x.strip()}
        for old in B.LEGACY_EXT_IDS:
            if old.lower() in have:
                log("  uninstall old extension %s (%s)" % (old, prof or "default"))
                self.run(list(cli) + ["--uninstall-extension", old] + extra)

    def build_palette_vsix(self, art, meta, st):
        ext = json.loads(json.dumps(st["ext"])) if self.dry else st["ext"]
        d = data_dir() / "editor-ext"
        counter = sync_ext_counter(st if not self.dry else {"ext": ext})
        if self.dry:
            return d / ("%s-1.0.%d.vsix" % (B.EXT_NAME, counter + 1))
        (d / "themes").mkdir(parents=True, exist_ok=True)
        slug = meta["slug"]
        (d / "themes" / (slug + ".json")).write_text((art / meta["cursor"]["theme_file"]).read_text())
        themes = [t for t in ext["themes"] if t["slug"] != slug] + [{"slug": slug, "label": meta["label"]}]
        for old in themes[:-EXT_CAP]:
            (d / "themes" / (old["slug"] + ".json")).unlink(missing_ok=True)
        themes = themes[-EXT_CAP:]
        ext["themes"] = themes
        ext["counter"] = counter + 1
        ver = "1.0.%d" % ext["counter"]
        data = vsix_bytes(B.EXT_NAME, ver, B.EXT_DISPLAY,
                          [(t["label"], t["slug"] + ".json", (d / "themes" / (t["slug"] + ".json")).read_text())
                           for t in themes])
        path = d / ("%s-%s.vsix" % (B.EXT_NAME, ver))
        for old in list(d.glob(B.EXT_NAME + "-*.vsix")) + list(d.glob("wada-palette-*.vsix")):
            old.unlink()
        path.write_bytes(data)
        return path

    def wallpaper(self, art, meta):
        dst = wall_dir() / meta["wallpaper_name"]
        self.copy(art / meta["wallpaper"], dst)
        log("  wallpaper written to %s" % dst)
        if getattr(self, "phone_mode", False):
            log("  phone mode: not applying to GNOME desktop background")
            return
        uri = "file://" + str(dst)
        for key in ("picture-uri", "picture-uri-dark"):
            self.gset("org.gnome.desktop.background", key, "'%s'" % uri)

    def gtk(self, art, meta):
        self.copy(art / "gtk4.css", D.xdg_config_home() / "gtk-4.0/gtk.css")
        self.copy(art / "gtk3.css", D.xdg_config_home() / "gtk-3.0/gtk.css")
        theme = meta["gtk_theme"]
        if D.find_gtk_theme(theme) is None:
            log("  ! GTK theme %s not installed: keeping the current GTK3 theme (libadwaita/GTK4 apps are themed anyway)"
                % theme)
            log("    install it with: %s --install-adw-gtk3   (see `%s doctor`)" % (B.APP_NAME, B.APP_NAME))
            return
        self.gset("org.gnome.desktop.interface", "gtk-theme", "'%s'" % theme)

    def shell(self, art, meta):
        """Install a shell theme.  Prefer rebuilding from the live base + palette so
        preset snapshots cannot ship a stale Yaru/Adwaita copy from another machine."""
        dst = shell_themes_dir() / meta["shell_dir"] / "gnome-shell"
        snap = art / "shell-theme/gnome-shell"
        can_rebuild = "hex" in meta
        if not can_rebuild and not snap.is_dir():
            log("  ! this palette has no shell theme (no base theme on this machine), skipping")
            return
        self.backup_file(dst / "gnome-shell.css")
        log("  install shell theme -> %s" % dst)
        if not self.dry:
            if dst.exists():
                shutil.rmtree(dst)
            dst.mkdir(parents=True)
            rebuilt = False
            if can_rebuild:
                try:
                    base_css = materialize_shell_base(dst)
                    if base_css is not None:
                        (dst / "gnome-shell.css").write_text(render_shell_css(palette_from_meta(meta), yaru_css=base_css))
                        rebuilt = True
                        log("  rebuilt shell theme from live base + palette")
                except RuntimeError as e:
                    log("  ! %s" % e)
            if not rebuilt:
                if snap.is_dir():
                    # fall back to the snapshot shipped with the preset/artifact
                    shutil.rmtree(dst)
                    shutil.copytree(snap, dst)
                    log("  copied shell theme snapshot (no live base to rebuild from)")
                else:
                    shutil.rmtree(dst, ignore_errors=True)
                    log("  ! no GNOME Shell base theme found: shell part skipped (mordant doctor)")
                    return
        ut = D.detect_user_theme()
        if ut.status != "ok":
            log("  ! user-theme extension: %s.  %s" % (ut.detail, ut.fix))
        self.set_shell_theme(meta["shell_dir"])

    def accent(self, art, meta):
        item = D.detect_accent()
        if item.status != "ok":
            log("  accent colour skipped: %s" % item.detail)
            return
        self.gset("org.gnome.desktop.interface", "accent-color", "'%s'" % meta["accent"])

    def icons(self, art, meta):
        cfg, st = get_config(), self.st
        cur = self.gget("org.gnome.desktop.interface", "icon-theme")
        cur_name = cur.strip("'")
        rec = meta.get("icons") or {}
        rec_theme = (rec.get("theme") or "").strip("'")
        if rec_theme and not B.is_our_icon_theme(rec_theme):
            log("  preset records icon theme %s: restoring it" % rec_theme)
            self.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % rec_theme)
            remove_all_overrides(st, self.dry)
            return
        if "hex" not in meta:
            log("  ! this preset has no palette colours: skipping icons")
            return
        base = current_icon_base(cur, st, cfg)
        if not find_icon_theme(base):
            log("  ! icon theme %r not found (looked in %s): skipping icons"
                % (base, ", ".join(str(d) for d in icon_theme_dirs())))
            return
        if not _HAVE_PIL:
            log("  note: Pillow is missing, icons with embedded bitmaps stay as in %s" % base)
        try:
            name, dest, status = generate_icon_theme(
                meta["hex"], meta["slug"], base, dry=self.dry, force=getattr(self, "force", False))
        except (OSError, RuntimeError) as e:
            log("  ! icon generation failed: %s" % e)
            return
        nfb = 0
        if not self.dry:
            try:
                nfb = int(json.loads((dest / ICON_STAMP).read_text()).get("fallbacks") or 0)
            except (OSError, ValueError):
                nfb = 0
        log("  %s %s (base %s)%s %s" % (status, name, base,
                                        " +%d app icon(s) from hicolor/pixmaps" % nfb if nfb else "", dest))
        # Regenerating the theme that is already active must not make --revert a no-op:
        # fall back to the original theme.  A different Wada theme is a fine revert target.
        if cur_name == name:
            self.settings.setdefault("org.gnome.desktop.interface icon-theme", "'%s'" % base)
        self.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % name)
        if not self.dry and cur_name == name and status != "cached":
            # same theme name: toggle so the shell/dock reloads the new files
            self.run(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme", "'%s'" % base])
            self.run(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme", "'%s'" % name])
        abs_items, _ = collect_abs_icons()
        sync_overrides(abs_items, st, cfg, dry=self.dry)
        if not self.dry:
            st["icons"] = {"base": base, "theme": name}
            prune_icon_themes({name, cur_name})
            log_audit(audit_icons(name, meta["hex"]))
            log("  roll back: %s --revert   (or: %s --icons-off)" % (B.APP_NAME, B.APP_NAME))

    def telegram(self, art, meta):
        src = Path(art) / meta.get("telegram", "telegram.tdesktop-theme")
        dst = data_dir() / "telegram" / B.file_name(meta["slug"], ".tdesktop-theme")
        if src.exists():
            self.copy(src, dst)
        else:
            log("  generate " + str(dst))
            if not self.dry:
                self.backup_file(dst)
                wp = Path(art) / meta.get("wallpaper", "wallpaper.png")
                render_telegram_theme(palette_from_meta(meta), dst,
                                      wallpaper=wp if wp.exists() else None)
            else:
                log("  [dry-run] generate + write " + str(dst))
        if self.no_open:
            log("  (not opening Telegram, --no-open)")
            return
        if self.dry:
            exe = detect_telegram()
            log("  [dry-run] open %s -- %s" % (exe or "xdg-open", dst))
            return
        open_telegram_theme(dst)

    # --- orchestration
    def apply(self, art, targets, st):
        if len(REGISTRY) < len(TARGETS):
            register_defaults(Applier)
        meta = json.loads((art / "preset.json").read_text())
        normalize_theme_names(meta)
        self.st = st
        log("Applying %s -> %s" % (meta["label"], ", ".join(targets)))
        st_before = json.dumps(st)
        try:
            for name in TARGETS:
                if name in targets:
                    log("[%s]" % name)
                    apply_target(self, name, art, meta)
                    self.targets.append(name)
        except Exception:
            if not self.dry and (self.files or self.settings):
                log("! apply failed mid-run; rolling back changes from this run")
                self.bdir.mkdir(parents=True, exist_ok=True)
                restore_entries(self, self.files, self.settings, False, lambda path: self.bdir)
            raise
        if not self.dry:
            self.bdir.mkdir(parents=True, exist_ok=True)
            (self.bdir / "manifest.json").write_text(json.dumps(
                {"ts": self.ts, "label": meta["label"], "targets": self.targets, "files": self.files,
                 "settings": self.settings, "state_before": json.loads(st_before),
                 "reverted": False}, indent=1))
        return meta

    def verify_shell(self):
        since = self.t0.strftime("%Y-%m-%d %H:%M:%S")
        r = self.run(["journalctl", "--user", "--since", since, "--no-pager", "-o", "cat", "/usr/bin/gnome-shell"])
        bad = [l for l in r.stdout.splitlines() if re.search(r"(CSS|stylesheet|Stylesheet|theme).*(error|Error|failed|Failed)|(error|Error).*(CSS|stylesheet)", l)]
        if bad:
            log("! gnome-shell reported CSS problems:")
            for l in bad[:8]:
                log("   " + l[:200])
        else:
            log("gnome-shell: no CSS errors in the journal since %s" % since)
        return bad


def icons_off(dry=False):
    """Back from a generated icon theme to the theme it was generated from."""
    cfg, st = get_config(), load_state()
    ap = Applier(dry)
    cur = ap.gget("org.gnome.desktop.interface", "icon-theme").strip("'")
    if not B.is_our_icon_theme(cur):
        log("icon theme is %r, not a generated %s theme: nothing to do" % (cur, B.APP_NAME))
        return 0
    base = cfg.icons_base or (st.get("icons") or {}).get("base")
    if not base:
        sys.exit("original icon theme unknown; run: gsettings set org.gnome.desktop.interface icon-theme <name>")
    ap.gset("org.gnome.desktop.interface", "icon-theme", "'%s'" % base)
    remove_all_overrides(st, dry)
    if not dry:
        st["icons"] = {"base": base, "theme": None}
        save_state(st)
    return 0


def restore_entries(ap, files, settings, dry, base_of):
    """files: path -> backup rel (or None = did not exist); base_of(path) -> backup dir for that entry."""
    for path, rel in files.items():
        if rel:
            log("  restore " + path)
            if not dry:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(base_of(path) / rel, path)
        elif Path(path).exists():
            log("  remove  %s (did not exist before)" % path)
            if not dry:
                Path(path).unlink()
    for k, v in settings.items():
        if k == "shell-theme":
            ap.set_shell_theme(v.strip("'") if v else "")
        elif v:
            schema, key = k.rsplit(" ", 1)
            log("  gsettings %s = %s" % (k, v))
            ap.run(["gsettings", "set", schema, key, v])


def revert(dry=False):
    bdir = data_dir() / "backups"
    cands = sorted(p for p in bdir.glob("*/manifest.json") if not json.loads(p.read_text()).get("reverted"))
    if not cands:
        log("nothing to revert")
        return 1
    mp = cands[-1]
    man = json.loads(mp.read_text())
    ap = Applier(dry)
    log("Reverting %s (backup %s)" % (man["label"], man["ts"]))
    restore_entries(ap, man["files"], man["settings"], dry, lambda path: mp.parent)
    ikey = "org.gnome.desktop.interface icon-theme"
    drop_overrides = ikey in man["settings"] and not theme_has_overrides(man["settings"][ikey])
    if not dry:
        st = load_state()
        if drop_overrides:
            remove_all_overrides(st)
        before = man["state_before"]
        st["current"], st["history"] = before["current"], before["history"]
        if not drop_overrides and "overrides" in before:
            st["overrides"] = before["overrides"]
        if before.get("icons") is not None:
            st["icons"] = before["icons"]
        else:
            st.pop("icons", None)
        save_state(st)
        man["reverted"] = True
        mp.write_text(json.dumps(man, indent=1))
    ap.verify_shell() if "shell" in man["targets"] else None
    return 0


def restore_original(dry=False):
    """Everything as it was before the first run: for each file / setting, the oldest recorded value wins."""
    mans = sorted((p for p in (data_dir() / "backups").glob("*/manifest.json")), key=lambda p: p.parent.name)
    if not mans:
        log("no backups found: nothing to restore")
        return 1
    files, owner, settings = {}, {}, {}
    for mp in mans:
        man = json.loads(mp.read_text())
        for path, rel in man["files"].items():
            if path not in files:
                files[path], owner[path] = rel, mp.parent
        for k, v in man["settings"].items():
            settings.setdefault(k, v)
    ap = Applier(dry)
    log("Restoring the original state from %d backup(s)" % len(mans))
    restore_entries(ap, files, settings, dry, lambda path: owner[path])
    if not dry:
        st = load_state()
        remove_all_overrides(st)
        st.update({"current": None, "history": [], "icons": {"base": None, "theme": None}})
        st.pop("overrides", None)
        save_state(st)
    return 0
