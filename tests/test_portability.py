"""Portability: fake-HOME scenarios (Ubuntu-like, Fedora-like, minimal), detection, setup/doctor,
migration from wada-theme, terminals / editors / shell base, icon overrides for absolute Icon= paths."""
import contextlib, io, json, os, shutil, stat, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mordant as w
import detect as D
import branding as B
import test_icons

BASE_STUBS = {
    "gsettings": '''#!/bin/bash
f="$STUB/gs_$(echo "$2_$3" | tr '/:' '__')"; if [ "$1" = get ]; then cat "$f" 2>/dev/null || echo "'orig'"; elif [ "$1" = set ]; then echo "$4" > "$f"; elif [ "$1" = list-keys ]; then echo "accent-color gtk-theme icon-theme"; fi''',
    "dconf": '''#!/bin/bash
f="$STUB/dc_$(echo $2|tr / _)"; if [ "$1" = read ]; then cat "$f" 2>/dev/null; else echo "$3" > "$f"; fi''',
    "journalctl": "#!/bin/bash\ntrue",
    "gtk-update-icon-cache": "#!/bin/bash\ntrue",
    "xdg-open": "#!/bin/bash\necho \"$@\" >> \"$STUB/xdg-open.log\"",
}
CSS = "stage { color: #ffffff; }\n#panel { background-color: #2c001e; }\n"


class Machine:
    """A throw-away machine: HOME, stub binaries on a stub-only PATH, fake system share dir."""

    def __init__(self, stubs, os_release=None, gnome="GNOME Shell 48.0", extra_exec=()):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home, self.stub, self.bin, self.share = t / "home", t / "stub", t / "bin", t / "usr/share"
        for d in (self.home, self.stub, self.bin, self.share):
            d.mkdir(parents=True)
        for tool in ("cat", "tr", "dirname", "basename", "mkdir"):
            if shutil.which(tool):
                (self.bin / tool).symlink_to(shutil.which(tool))
        stubs = dict(stubs)
        if gnome:
            stubs["gnome-shell"] = '#!/bin/bash\necho "%s"' % gnome
        for n, body in {**BASE_STUBS, **stubs}.items():
            self.script(n, body)
        self.saved = dict(os.environ)
        w._CONFIG = None
        for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_PICTURES_DIR", "XDG_CURRENT_DESKTOP"):
            os.environ.pop(k, None)
        os.environ.update(HOME=str(self.home), STUB=str(self.stub), PATH=str(self.bin),
                          XDG_DATA_DIRS=str(self.share), XDG_CURRENT_DESKTOP="GNOME",
                          MORDANT_TEST="1", TMPDIR=str(t))
        self.extra = w.EXTRA_DATA_DIRS
        w.EXTRA_DATA_DIRS = ()
        # Patch the package module (shim `detect` and `mordant.detect` must stay in sync).
        import mordant.detect as MD
        self.osr = mock.patch.object(MD, "os_release", return_value=os_release or {"ID": "ubuntu", "ID_LIKE": "debian"})
        self.osr.start()
        D.os_release = MD.os_release

    def script(self, name, body, where=None):
        p = (where or self.bin) / name
        p.write_text(body if body.endswith("\n") else body + "\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        return p

    def close(self):
        self.osr.stop()
        w._CONFIG = None
        w.EXTRA_DATA_DIRS = self.extra
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def cli(self, *argv, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = w.main(list(argv))
        assert got == rc, "exit %s\n%s" % (got, out.getvalue())
        return out.getvalue()

    def gs(self, schema, key):
        f = self.stub / ("gs_%s_%s" % (schema, key)).replace("/", "_").replace(":", "_")
        return f.read_text().strip() if f.exists() else None


def ubuntu_like():
    m = Machine({"alacritty": "#!/bin/bash\ntrue", "cursor": '#!/bin/bash\necho "$@" >> "$STUB/cursor.log"',
                 "gnome-extensions": '#!/bin/bash\necho user-theme@gnome-shell-extensions.gcampax.github.com'})
    yaru = m.share / "gnome-shell/theme/Yaru-dark"
    yaru.mkdir(parents=True)
    (yaru / "gnome-shell.css").write_text(CSS)
    (yaru / "checkbox.svg").write_text("<svg/>")
    (m.share / "themes/adw-gtk3-dark").mkdir(parents=True)
    tg = m.home / "Apps/Telegram/Telegram"
    tg.parent.mkdir(parents=True)
    m.script("Telegram", '#!/bin/bash\necho "$@" >> "$STUB/telegram.log"', tg.parent)
    cur = m.home / ".config/Cursor/User"
    cur.mkdir(parents=True)
    (cur / "settings.json").write_text('{"x": 1}')
    return m


GRESOURCE = '''#!/bin/bash
if [ "$1" = list ]; then
  echo /org/gnome/shell/theme/gnome-shell.css; echo /org/gnome/shell/theme/checkbox.svg
elif [ "$1" = extract ]; then
  case "$3" in *gnome-shell.css) printf '%s' "$CSS" ;; *) printf '<svg/>' ;; esac
fi'''


def fedora_like():
    m = Machine({
        "code": '#!/bin/bash\necho "$@" >> "$STUB/code.log"',
        "kitty": "#!/bin/bash\ntrue", "pkill": '#!/bin/bash\necho "$@" >> "$STUB/pkill.log"',
        "gresource": GRESOURCE.replace("$CSS", CSS.replace("\n", "\\n").replace("'", "")),
        "flatpak": '''#!/bin/bash
if [ "$1" = list ]; then echo org.telegram.desktop; else echo "$@" >> "$STUB/flatpak.log"; fi''',
        "gnome-extensions": "#!/bin/bash\ntrue",
    }, os_release={"ID": "fedora", "ID_LIKE": ""}, gnome="GNOME Shell 46.2")
    (m.share / "gnome-shell").mkdir(parents=True)
    (m.share / "gnome-shell/gnome-shell-theme.gresource").write_bytes(b"x")
    code = m.home / ".config/Code/User"
    code.mkdir(parents=True)
    (code / "settings.json").write_text("{}")
    (m.home / ".config/kitty").mkdir(parents=True)
    (m.home / ".config/kitty/kitty.conf").write_text("font_size 11\ninclude themes/wada-old.conf\n")
    return m


class Scenarios(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_ubuntu_like_plain_run(self):
        self.m = m = ubuntu_like()
        out = m.cli("--combo", "166", "--no-open")
        h = m.home
        self.assertTrue((h / ".config/alacritty/themes/mordant-c166-deep-slate-green.toml").exists())
        self.assertTrue((h / ".local/share/themes/Mordant-C166-Deep-Slate-Green/gnome-shell/checkbox.svg").exists())
        self.assertIn("--install-extension", (m.stub / "cursor.log").read_text())
        self.assertEqual(m.gs("org.gnome.desktop.interface", "gtk-theme"), "'adw-gtk3-dark'")
        self.assertTrue(list((h / ".local/share/mordant/telegram").glob("mordant-*.tdesktop-theme")))
        self.assertNotIn("Traceback", out)

    def test_fedora_like_no_yaru_no_cursor_flatpak_telegram(self):
        self.m = m = fedora_like()
        out = m.cli("--combo", "166")
        h = m.home
        self.assertIn("include themes/mordant-c166-deep-slate-green.conf", (h / ".config/kitty/kitty.conf").read_text())
        self.assertNotIn("wada-old", (h / ".config/kitty/kitty.conf").read_text())
        self.assertTrue((h / ".config/kitty/themes/mordant-c166-deep-slate-green.conf").exists())
        self.assertIn("-USR1", (m.stub / "pkill.log").read_text())
        self.assertIn("Deep Slate Green", json.loads((h / ".config/Code/User/settings.json").read_text())["workbench.colorTheme"])
        self.assertIn("--install-extension", (m.stub / "code.log").read_text())
        css = (h / ".local/share/themes/Mordant-C166-Deep-Slate-Green/gnome-shell/gnome-shell.css").read_text()
        self.assertIn("#panel", css)                               # base came out of the gresource
        self.assertFalse((h / ".config/alacritty").exists())      # not installed: untouched, no error
        self.assertFalse((h / ".config/Cursor").exists())
        self.assertNotIn("accent", out.split("Applying")[1].split("\n")[0])      # GNOME 46: target dropped quietly
        self.assertIsNone(m.gs("org.gnome.desktop.interface", "accent-color"))
        self.assertIn("org.telegram.desktop", (m.stub / "flatpak.log").read_text())   # opened via flatpak run
        self.assertIn("GTK theme adw-gtk3-dark not installed", out)
        self.assertIsNone(m.gs("org.gnome.desktop.interface", "gtk-theme"))

    def test_minimal_machine_only_gtk_never_crashes(self):
        self.m = m = Machine({})
        out = m.cli("--combo", "166", "--no-open")
        h = m.home
        self.assertTrue((h / ".config/gtk-4.0/gtk.css").exists())
        self.assertTrue((h / ".config/gtk-3.0/gtk.css").exists())
        self.assertFalse((h / ".config/alacritty").exists())
        self.assertIn("no GNOME Shell base theme", out)
        self.assertIsNone(m.gs("org.gnome.desktop.interface", "gtk-theme"))
        self.assertNotIn("Traceback", out)
        self.assertIn("GTK theme adw-gtk3-dark not installed", out)

    def test_explicit_target_that_is_missing_is_a_warning(self):
        self.m = m = Machine({})
        out = m.cli("--combo", "166", "--only", "kitty,gtk", "--no-open")
        self.assertIn("skipping kitty: not installed", out)
        self.assertTrue((m.home / ".config/gtk-4.0/gtk.css").exists())


class Doctor(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_fedora_hints_and_plan(self):
        self.m = m = fedora_like()
        out = m.cli("doctor", "--verbose")
        self.assertIn("MISS", out)
        self.assertIn("dnf install", out)                          # distro-specific package hint
        self.assertIn("adw-gtk3", out)
        self.assertIn("a plain run would apply:", out)
        plan = out.split("a plain run would apply:")[1]
        self.assertIn("kitty", plan)
        self.assertIn("code", plan)
        self.assertNotIn("cursor", plan)
        self.assertNotIn("alacritty", plan)
        self.assertIn("needs GNOME 47+", out)

    def test_ubuntu_all_good(self):
        self.m = m = ubuntu_like()
        out = m.cli("doctor")
        self.assertIn("alacritty", out.lower())
        self.assertIn("(Yaru-dark)", out)


class Setup(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_setup_yes_writes_explicit_paths_and_keeps_user_keys(self):
        self.m = m = ubuntu_like()
        cfgdir = m.home / ".config/mordant"
        cfgdir.mkdir(parents=True)
        (cfgdir / "config.toml").write_text('default_preset = "deep-slate"\n')
        m.cli("setup", "--yes")
        text = (cfgdir / "config.toml").read_text()
        self.assertTrue((cfgdir / "config.toml.bak").exists())
        cfg = w.load_config(cfgdir / "config.toml")
        self.assertEqual(cfg.default_preset, "deep-slate")
        self.assertIn("alacritty", cfg.enabled)
        self.assertIn("cursor", cfg.enabled)
        self.assertNotIn("kitty", cfg.enabled)
        self.assertEqual(D.cfg_get(cfg, "wallpaper", "dir"), str(m.home / "Pictures/Wallpapers"))
        self.assertEqual(D.cfg_get(cfg, "telegram", "path"), str(m.home / "Apps/Telegram/Telegram"))
        self.assertEqual(D.cfg_get(cfg, "editor", "cursor", "config_dir"), str(m.home / ".config/Cursor"))
        self.assertIn("[editor.cursor]", text)



class TomlWriter(unittest.TestCase):
    def test_toml_roundtrip(self):
        import tomllib
        data = {"enabled": ["a", "b"], "wallpaper": {"dir": "/x y"}, "terminal": {"foot": {"config": "/c"}}, "n": 3, "f": False}
        self.assertEqual(tomllib.loads(w.toml_dumps(data)), data)


class Overrides(unittest.TestCase):
    """Config can point every detected path somewhere else."""
    def tearDown(self):
        self.m.close()

    def test_config_overrides_paths(self):
        self.m = m = ubuntu_like()
        h = m.home
        cdir = h / ".config/mordant"
        cdir.mkdir(parents=True)
        (cdir / "config.toml").write_text(
            '[wallpaper]\ndir = "~/walls"\n[terminal.alacritty]\nconfig = "~/term/ala.toml"\n'
            '[editor.cursor]\nconfig_dir = "~/ed/Cursor"\n')
        (h / "ed/Cursor/User").mkdir(parents=True)
        (h / "ed/Cursor/User/settings.json").write_text("{}")
        m.cli("--combo", "166", "--no-open")
        self.assertTrue(list((h / "walls").glob("mordant-*")))
        self.assertTrue((h / "term/ala.toml").exists())
        self.assertTrue((h / "term/themes").is_dir())
        self.assertIn("workbench.colorTheme", (h / "ed/Cursor/User/settings.json").read_text())
        self.assertNotIn("workbench.colorTheme", (h / ".config/Cursor/User/settings.json").read_text())

    def test_xdg_homes_are_honoured(self):
        self.m = m = ubuntu_like()
        os.environ["XDG_CONFIG_HOME"] = str(m.home / "cfg")
        os.environ["XDG_DATA_HOME"] = str(m.home / "dat")
        self.assertEqual(w.config_path(), m.home / "cfg/mordant/config.toml")
        self.assertEqual(w.data_dir(), m.home / "dat/mordant")
        (m.home / "cfg/alacritty").mkdir(parents=True)
        m.cli("--combo", "166", "--no-open", "--only", "alacritty,gtk")
        self.assertTrue((m.home / "cfg/alacritty/themes/mordant-c166-deep-slate-green.toml").exists())
        self.assertTrue((m.home / "cfg/gtk-4.0/gtk.css").exists())

    def test_wallpaper_default_uses_xdg_pictures_dir(self):
        self.m = m = Machine({})
        (m.home / ".config").mkdir()
        (m.home / ".config/user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/Bilder"\n')
        self.assertEqual(w.wall_dir(), m.home / "Bilder/Wallpapers")


class Terminals(unittest.TestCase):
    P = w.derive_color_palette("#e85c0c")

    def test_kitty_foot_renderers_have_16_colours(self):
        self.assertEqual(sum(1 for l in w.render_kitty(self.P).splitlines() if l.startswith("color")), 16)
        foot = w.render_foot(self.P)
        self.assertEqual(sum(1 for l in foot.splitlines() if l.startswith(("regular", "bright"))), 16)
        self.assertNotIn("#", foot.replace("# mordant", ""))             # foot wants rrggbb without #

    def test_include_helpers_are_idempotent_and_replace_our_old_line(self):
        t = w.set_kitty_include("font_size 11\ninclude themes/wada-x.conf\ninclude mine.conf\n", "themes/mordant-a.conf")
        t = w.set_kitty_include(t, "themes/mordant-b.conf")
        self.assertEqual(t.count("themes/"), 1)
        self.assertIn("include mine.conf", t)
        self.assertTrue(t.rstrip().endswith("include themes/mordant-b.conf"))
        f = w.set_foot_include("[main]\nfont=x\n", "~/a/themes/mordant-a.ini")
        f = w.set_foot_include(f, "~/a/themes/mordant-b.ini")
        self.assertTrue(f.startswith("include=~/a/themes/mordant-b.ini\n[main]"))
        self.assertEqual(f.count("include="), 1)

    def test_gnome_terminal_settings(self):
        keys = dict(w.gnome_terminal_settings(self.P))
        self.assertEqual(keys["use-theme-colors"], "false")
        self.assertEqual(keys["palette"].count("'#"), 16)
        calls = []
        ap = w.Applier(dry=True)
        ap.gset = lambda schema, key, val: calls.append((schema, key))
        m = Machine({"gnome-terminal": "#!/bin/bash\ntrue",
                     "gsettings": "#!/bin/bash\n[ \"$1\" = get ] && echo \"'abc-1'\""})
        try:
            ap.gnome_terminal(Path("."), {"slug": "x", "hex": self.P["hex"], "names": {}})
        finally:
            m.close()
        self.assertTrue(calls and calls[0][0].endswith("/profiles:/:abc-1/"))


class Migration(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_legacy_state_moves_and_telegram_files_are_renamed(self):
        self.m = m = Machine({})
        h = m.home
        old = h / ".local/share/wada-theme"
        (old / "telegram").mkdir(parents=True)
        (old / "telegram/wada-c166-x.tdesktop-theme").write_text("t")
        (old / "cursor-ext").mkdir()
        (old / "backups/20260101-000000").mkdir(parents=True)
        (old / "backups/20260101-000000/manifest.json").write_text(json.dumps({"files": {str(old / "telegram/a"): None}}))
        (old / "state.json").write_text(json.dumps({"current": {"slug": "x"}, "history": [], "seen": []}))
        (h / ".config/wada-theme").mkdir(parents=True)
        (h / ".config/wada-theme/config.toml").write_text('source = "color"\n')
        moved = m.cli("--icons-off")
        out = m.cli("--status")
        new = h / ".local/share/mordant"
        self.assertFalse(old.exists())
        self.assertTrue((new / "telegram/mordant-c166-x.tdesktop-theme").exists())
        self.assertTrue((new / "editor-ext").is_dir())
        self.assertNotIn("wada-theme", (new / "backups/20260101-000000/manifest.json").read_text())
        self.assertEqual(w.load_config().source, "color")
        self.assertIn("migrated", moved)
        self.assertIn('"slug": "x"', out)
        self.assertNotIn("migrated", out)

    def test_old_extension_is_removed_after_new_one_is_installed(self):
        self.m = m = Machine({"cursor": '''#!/bin/bash
echo "$@" >> "$STUB/cursor.log"
[ "$1" = --list-extensions ] && printf 'bogd.wada-palette\\nother.ext\\n'
true'''})
        cur = m.home / ".config/Cursor/User"
        cur.mkdir(parents=True)
        (cur / "settings.json").write_text("{}")
        m.cli("--combo", "166", "--only", "cursor")
        log = (m.stub / "cursor.log").read_text()
        self.assertIn("--install-extension", log)
        self.assertLess(log.index("--install-extension"), log.index("--uninstall-extension bogd.wada-palette"))
        self.assertNotIn("other.ext --", log)

    def test_compat_alias_prints_deprecation(self):
        self.m = m = Machine({})
        err = io.StringIO()
        with mock.patch.object(sys, "argv", ["/x/wada-theme", "--status"]), contextlib.redirect_stderr(err):
            self.m.cli("--status")
        self.assertIn("is now called `mordant`", err.getvalue())


class ShellBase(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_gresource_extraction(self):
        self.m = m = fedora_like()
        d = Path(m.tmp.name) / "dest"
        d.mkdir()
        css = w.materialize_shell_base(d)
        self.assertIn("#panel", css)
        self.assertTrue((d / "checkbox.svg").exists())
        self.assertFalse((d / "gnome-shell.css").exists())

    def test_explicit_base_path_in_config(self):
        self.m = m = Machine({})
        base = m.home / "mybase"
        base.mkdir()
        (base / "gnome-shell.css").write_text(CSS)
        cdir = m.home / ".config/mordant"
        cdir.mkdir(parents=True)
        (cdir / "config.toml").write_text('[shell]\nbase = "%s"\n' % base)
        w.load_config()
        self.assertEqual(w.materialize_shell_base(), CSS)


# ------------------------------------------------------------------ icons
PNG = test_icons.rounded_png(64)


class IconOverrides(unittest.TestCase):
    """Apps whose Icon= is an absolute path (snaps, /opt) get a tinted copy in the theme and a
    user-local .desktop override, tracked and removed exactly by --icons-off / --revert."""
    ICON = ("org.gnome.desktop.interface", "icon-theme")

    def setUp(self):
        self.m = m = Machine({"gnome-extensions": "#!/bin/bash\ntrue"})
        h = m.home
        test_icons.Fixture().make_base(h / ".local/share/icons", "orig")
        self.sys_apps = m.share / "applications"
        self.sys_apps.mkdir(parents=True)
        (m.share / "snap/app").mkdir(parents=True)
        (m.share / "snap/app/icon.png").write_bytes(PNG)
        (m.share / "snap/app/logo.svg").write_text('<svg><path fill="#ff0000"/></svg>')
        (self.sys_apps / "snapapp_snapapp.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Snap App\nExec=snapapp\nIcon=%s\n[Desktop Action x]\nIcon=keep\n"
            % (m.share / "snap/app/icon.png"))
        (self.sys_apps / "svgapp.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Svg\nExec=svgapp\nIcon=%s\n" % (m.share / "snap/app/logo.svg"))
        (self.sys_apps / "hidden.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=H\nNoDisplay=true\nIcon=%s\n" % (m.share / "snap/app/icon.png"))
        (self.sys_apps / "plain.desktop").write_text("[Desktop Entry]\nType=Application\nName=P\nIcon=app\n")
        self.user_apps = h / ".local/share/applications"
        self.user_apps.mkdir(parents=True)
        (self.user_apps / "own.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Own\nIcon=%s\n" % (m.share / "snap/app/icon.png"))
        self.pal = w.derive_color_palette("#e85c0c")

    def tearDown(self):
        self.m.close()

    def run_icons(self, *extra):
        return self.m.cli("--color", "#e85c0c", "--only", "icons", "--no-open", *extra)

    def test_override_written_theme_has_tinted_copy_and_user_file_is_untouched(self):
        out = self.run_icons()
        theme = self.m.home / ".local/share/icons/Mordant-Icons-color-e85c0c"
        ov = (self.user_apps / "snapapp_snapapp.desktop").read_text()
        name = "mordant-app-snapapp_snapapp"
        self.assertIn("Icon=" + name, ov)
        self.assertIn("X-Mordant-Override=true", ov)
        self.assertIn("Exec=snapapp", ov)
        self.assertIn("Icon=keep", ov)                         # other groups are left alone
        self.assertTrue(list(theme.rglob(name + ".png")))
        self.assertIn("Icon=mordant-app-svgapp", (self.user_apps / "svgapp.desktop").read_text())
        svg = next(theme.rglob("mordant-app-svgapp.svg")).read_text()
        self.assertNotIn("#ff0000", svg)
        self.assertFalse((self.user_apps / "hidden.desktop").exists())     # not visible: not touched
        self.assertFalse((self.user_apps / "plain.desktop").exists())
        self.assertNotIn("X-Mordant", (self.user_apps / "own.desktop").read_text())
        self.assertIn("user-owned .desktop, left alone", out)       # reported as left over, with the reason
        self.assertEqual((self.sys_apps / "snapapp_snapapp.desktop").read_text().count("Icon="), 2)   # system file untouched
        st = json.loads((self.m.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(sorted(Path(e["path"]).name for e in st["overrides"]),
                         ["snapapp_snapapp.desktop", "svgapp.desktop"])

    def test_gtk_resolves_overridden_apps_into_the_tinted_theme(self):
        self.run_icons()
        rows = w.audit_icons("Mordant-Icons-color-e85c0c", self.pal["hex"])
        if rows is None:
            self.skipTest("no GTK bindings")
        status = {r[0]: r[4] for r in rows}
        self.assertEqual(status["snapapp_snapapp.desktop"], "tinted")
        self.assertEqual(status["svgapp.desktop"], "tinted")
        self.assertTrue(status["own.desktop"].startswith("absolute"))
        self.assertNotIn("hidden.desktop", status)

    def test_icons_off_removes_exactly_our_overrides(self):
        self.run_icons()
        (self.user_apps / "mine-too.desktop").write_text("[Desktop Entry]\nName=M\n")
        self.m.cli("--icons-off")
        self.assertFalse((self.user_apps / "snapapp_snapapp.desktop").exists())
        self.assertFalse((self.user_apps / "svgapp.desktop").exists())
        self.assertTrue((self.user_apps / "own.desktop").exists())
        self.assertTrue((self.user_apps / "mine-too.desktop").exists())
        self.assertEqual(self.m.gs(*self.ICON), "'orig'")

    def test_revert_removes_overrides_when_going_back_to_the_original_theme(self):
        self.run_icons()
        self.assertTrue((self.user_apps / "svgapp.desktop").exists())
        self.m.cli("--revert")
        self.assertFalse((self.user_apps / "svgapp.desktop").exists())
        self.assertEqual(self.m.gs(*self.ICON), "'orig'")

    def test_a_foreign_file_with_the_same_name_is_never_overwritten(self):
        mine = "[Desktop Entry]\nName=Mine\nIcon=/opt/mine.png\n"
        (self.user_apps / "svgapp.desktop").write_text(mine)
        self.run_icons()
        self.assertEqual((self.user_apps / "svgapp.desktop").read_text(), mine)
        self.m.cli("--icons-off")
        self.assertEqual((self.user_apps / "svgapp.desktop").read_text(), mine)

    def test_opt_in_edit_of_user_desktop_is_backed_up_and_restored(self):
        cdir = self.m.home / ".config/mordant"
        cdir.mkdir(parents=True)
        (cdir / "config.toml").write_text("[icons]\nedit_user_desktop = true\n")
        before = (self.user_apps / "own.desktop").read_text()
        self.run_icons()
        self.assertIn("Icon=mordant-app-own", (self.user_apps / "own.desktop").read_text())
        self.m.cli("--icons-off")
        self.assertEqual((self.user_apps / "own.desktop").read_text(), before)

    def test_current_flag_saves_override_state_and_lost_state_self_heals(self):
        self.run_icons()
        self.m.cli("--current", "--only", "icons", "--force", "--no-open")
        st = json.loads((self.m.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(len(st["overrides"]), 2)
        st.pop("overrides")                                         # state lost: marker files still identify ours
        (self.m.home / ".local/share/mordant/state.json").write_text(json.dumps(st))
        self.m.cli("--icons-off")
        self.assertFalse((self.user_apps / "svgapp.desktop").exists())
        self.assertTrue((self.user_apps / "own.desktop").exists())

    def test_override_follows_a_palette_change_and_stale_ones_go(self):
        self.run_icons()
        (self.sys_apps / "svgapp.desktop").unlink()
        self.m.cli("--color", "#2f6fe4", "--no-open")                 # icons follow while the tinted theme is active
        self.assertFalse((self.user_apps / "svgapp.desktop").exists())
        self.assertTrue((self.user_apps / "snapapp_snapapp.desktop").exists())
        self.assertTrue(list((self.m.home / ".local/share/icons/Mordant-Icons-color-2f6fe4").rglob("mordant-app-snapapp_snapapp.png")))


class FallbackLookup(unittest.TestCase):
    """Names the base lacks come from its parent themes and flatpak exports, tinted; svgz and absolute symlinks too."""
    def setUp(self):
        self.m = m = Machine({})
        self.icons = m.home / ".local/share/icons"
        self.base = test_icons.Fixture().make_base(self.icons, "Base")
        self.pal = w.derive_color_palette("#e85c0c")["hex"]

    def tearDown(self):
        self.m.close()

    def test_parent_theme_flatpak_export_svgz_and_absolute_symlink(self):
        m = self.m
        idx = (self.base / "index.theme").read_text().replace("Inherits=hicolor,breeze", "Inherits=Parent,hicolor")
        (self.base / "index.theme").write_text(idx)
        parent = self.icons / "Parent"
        (parent / "apps/scalable").mkdir(parents=True)
        (parent / "index.theme").write_text("[Icon Theme]\nName=Parent\nDirectories=apps/scalable\n\n[apps/scalable]\nSize=64\nContext=Applications\nType=Scalable\n")
        (parent / "apps/scalable/from-parent.svg").write_text('<svg><path fill="#00ff00"/></svg>')
        fp = m.home / ".local/share/flatpak/exports/share/icons/hicolor/scalable/apps"
        fp.mkdir(parents=True)
        (fp / "flat.app.svg").write_text('<svg><path fill="#0000ff"/></svg>')
        import gzip
        (self.base / "apps/scalable/zipped.svgz").write_bytes(gzip.compress(b'<svg><path fill="#ff00ff"/></svg>'))
        (self.base / "apps/scalable/abs.svg").symlink_to(str(m.share / "elsewhere.svg"))
        (m.share / "elsewhere.svg").write_text('<svg><path fill="#ffff00"/></svg>')
        apps = m.share / "applications"
        apps.mkdir(parents=True)
        (apps / "a.desktop").write_text("[Desktop Entry]\nName=A\nIcon=from-parent\n")
        (apps / "b.desktop").write_text("[Desktop Entry]\nName=B\nIcon=flat.app\n")
        w.EXTRA_DATA_DIRS = ("x",)             # truthy: the home flatpak export dir joins the lookup
        try:
            name, dest, _ = w.generate_icon_theme(self.pal, "t", "Base")
        finally:
            w.EXTRA_DATA_DIRS = ()
        got = {p.name: p.read_text() for p in dest.rglob("*.svg") if not p.is_symlink()}
        self.assertIn("from-parent.svg", got)
        self.assertNotIn("#00ff00", got["from-parent.svg"])
        self.assertIn("flat.app.svg", got)
        self.assertNotIn("#0000ff", got["flat.app.svg"])
        self.assertIn("zipped.svg", got)
        self.assertNotIn("#ff00ff", got["zipped.svg"])
        self.assertIn("abs.svg", got)
        self.assertNotIn("#ffff00", got["abs.svg"])


if __name__ == "__main__":
    unittest.main()
