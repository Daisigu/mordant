"""Safety guards, legacy Wada-* migration, presets_dir policy, ext counter SoT."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from harness import Machine
import mordant as w
import branding as B


class Version(unittest.TestCase):
    def test_package_version_is_1_0_0(self):
        self.assertEqual(w.VERSION, "1.0.0")
        self.assertEqual(w.__version__, "1.0.0")


class Safety(unittest.TestCase):
    def test_guard_rejects_real_home_and_real_gsettings(self):
        from mordant.safety import SafetyError, assert_safe_home, assert_stub_path
        old = dict(os.environ)
        try:
            os.environ["MORDANT_TEST"] = "1"
            os.environ["HOME"] = "/home/someone"
            with self.assertRaises(SafetyError):
                assert_safe_home()
            with tempfile.TemporaryDirectory() as d:
                os.environ["HOME"] = d
                os.environ["TMPDIR"] = d
                os.environ["PATH"] = "/usr/bin:/bin"
                with self.assertRaises(SafetyError):
                    assert_stub_path(("gsettings",))
        finally:
            os.environ.clear()
            os.environ.update(old)


class LegacyNames(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_wada_shell_icons_alacritty_renamed_once(self):
        self.m = Machine({})
        h = self.m.home
        themes = h / ".local/share/themes"
        icons = h / ".local/share/icons"
        ala = h / ".config/alacritty/themes"
        for d in (themes, icons, ala):
            d.mkdir(parents=True)
        (themes / "Wada-Deep-Slate").mkdir()
        (themes / "Wada-Deep-Slate" / "gnome-shell").mkdir()
        (icons / "Wada-Icons-old").mkdir()
        (ala / "wada-c166.toml").write_text("x")
        notes = w.migrate_legacy_names()
        self.assertTrue((themes / "Mordant-Deep-Slate").is_dir())
        self.assertFalse((themes / "Wada-Deep-Slate").exists())
        self.assertTrue((icons / "Mordant-Icons-old").is_dir())
        self.assertTrue((ala / "mordant-c166.toml").exists())
        self.assertFalse((ala / "wada-c166.toml").exists())
        self.assertEqual(w.migrate_legacy_names(), [])  # idempotent


USER_THEME_FILE = "dc__org_gnome_shell_extensions_user-theme_name"
ICON_THEME_FILE = "gs_org.gnome.desktop.interface_icon-theme"


def _plant_dconf(m, name):
    (m.stub / USER_THEME_FILE).write_text("'%s'\n" % name)


def _user_theme(m):
    p = m.stub / USER_THEME_FILE
    return p.read_text().strip().strip("'") if p.exists() else ""


class LegacyReferences(unittest.TestCase):
    """The Wada-* rename must follow the active theme, and only on a real change."""

    def tearDown(self):
        self.m.close()

    def test_status_list_and_doctor_do_not_migrate(self):
        self.m = m = Machine({})
        themes = m.home / ".themes"
        (themes / "Wada-Color-C7C7C7" / "gnome-shell").mkdir(parents=True)
        _plant_dconf(m, "Wada-Color-C7C7C7")
        m.cli("--status")
        m.cli("--list")
        m.cli("doctor")
        self.assertTrue((themes / "Wada-Color-C7C7C7").is_dir())
        self.assertFalse((themes / "Mordant-Color-C7C7C7").exists())
        self.assertEqual(_user_theme(m), "Wada-Color-C7C7C7")
        state = m.home / ".local/share/mordant/state.json"
        self.assertFalse(state.exists())

    def test_mutating_command_rewrites_live_references_once(self):
        self.m = m = Machine({})
        h = m.home
        themes = h / ".themes"
        (themes / "Wada-Color-C7C7C7" / "gnome-shell").mkdir(parents=True)
        icons = h / ".local/share/icons"
        (icons / "Wada-Icons-legacy").mkdir(parents=True)
        _plant_dconf(m, "Wada-Color-C7C7C7")
        (m.stub / ICON_THEME_FILE).write_text("'Wada-Icons-legacy'\n")
        data = h / ".local/share/mordant"
        data.mkdir(parents=True)
        (data / "state.json").write_text(json.dumps({
            "current": {"slug": "legacy", "shell_dir": "Wada-Color-C7C7C7"},
            "history": [{"slug": "legacy", "shell_dir": "Wada-Color-C7C7C7"}],
            "seen": [],
            "icons": {"theme": "Wada-Icons-legacy", "base": "Yaru"},
            "ext": {"counter": 0, "themes": []},
        }))
        preset = data / "presets" / "legacy"
        preset.mkdir(parents=True)
        (preset / "preset.json").write_text(json.dumps({
            "slug": "legacy", "label": "Legacy",
            "shell_dir": "Wada-Color-C7C7C7",
            "icons": {"theme": "Wada-Icons-legacy"},
        }))
        shipped = Path(w.SCRIPT_DIR) / "presets" / "deep-slate" / "preset.json"
        shipped_before = shipped.read_bytes()
        out = m.cli("--revert", rc=1)
        self.assertIn("migrated", out)
        self.assertTrue((themes / "Mordant-Color-C7C7C7").is_dir())
        self.assertFalse((themes / "Wada-Color-C7C7C7").exists())
        self.assertTrue((icons / "Mordant-Icons-legacy").is_dir())
        self.assertFalse((icons / "Wada-Icons-legacy").exists())
        self.assertEqual(_user_theme(m), "Mordant-Color-C7C7C7")
        self.assertEqual(m.gs("org.gnome.desktop.interface", "icon-theme").strip("'"),
                         "Mordant-Icons-legacy")
        st = json.loads((data / "state.json").read_text())
        self.assertTrue(st.get("legacy_names_migrated"))
        self.assertEqual(st["current"]["shell_dir"], "Mordant-Color-C7C7C7")
        self.assertEqual(st["history"][0]["shell_dir"], "Mordant-Color-C7C7C7")
        self.assertEqual(st["icons"]["theme"], "Mordant-Icons-legacy")
        self.assertEqual(st["icons"]["base"], "Yaru")
        saved = json.loads((preset / "preset.json").read_text())
        self.assertEqual(saved["shell_dir"], "Mordant-Color-C7C7C7")
        self.assertEqual(saved["icons"]["theme"], "Mordant-Icons-legacy")
        self.assertEqual(shipped.read_bytes(), shipped_before)
        (themes / "Wada-Left").mkdir()
        m.cli("--revert", rc=1)
        self.assertTrue((themes / "Wada-Left").is_dir())
        self.assertFalse((themes / "Mordant-Left").exists())

    def test_preset_legacy_shell_dir_applies_as_mordant(self):
        self.m = m = Machine({})
        h = m.home
        themes = h / ".themes"
        themes.mkdir()
        data = h / ".local/share/mordant"
        data.mkdir(parents=True)
        (data / "state.json").write_text(json.dumps({
            "legacy_names_migrated": True,
            "current": None, "history": [], "seen": [],
            "ext": {"counter": 0, "themes": []},
        }))
        art = data / "presets" / "legacy-color"
        snap = art / "shell-theme" / "gnome-shell"
        snap.mkdir(parents=True)
        (snap / "gnome-shell.css").write_text("/* snap */\n")
        (art / "preset.json").write_text(json.dumps({
            "slug": "legacy-color", "label": "Legacy Color",
            "shell_dir": "Wada-Color-C7C7C7",
            "hex": dict(w.DEEP_SLATE), "names": {},
            "combo": None, "combo_names": [],
            "accent": "teal", "gtk_theme": "adw-gtk3-dark",
            "wallpaper": "wallpaper.png",
            "icons": {"theme": "Wada-Icons-kept"},
        }))
        m.cli("--preset", "legacy-color", "--only", "shell", "--no-open")
        self.assertTrue((themes / "Mordant-Color-C7C7C7" / "gnome-shell").is_dir())
        self.assertFalse((themes / "Wada-Color-C7C7C7").exists())
        self.assertEqual(_user_theme(m), "Mordant-Color-C7C7C7")
        m.cli("--status")
        self.assertTrue((themes / "Mordant-Color-C7C7C7").is_dir())
        self.assertFalse((themes / "Wada-Color-C7C7C7").exists())


class PresetsDir(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_presets_dir_into_source_tree_is_ignored(self):
        self.m = Machine({})
        cfg = self.m.home / ".config/mordant"
        cfg.mkdir(parents=True)
        # Point at the shipped presets tree — must not become a write target.
        shipped = Path(__file__).resolve().parent.parent / "presets"
        (cfg / "config.toml").write_text('[paths]\npresets_dir = "%s"\n' % shipped)
        w._CONFIG = None
        dirs = w.preset_write_dirs("x")
        self.assertEqual(dirs, [w.data_dir() / "presets" / "x"])


class ExtCounter(unittest.TestCase):
    def tearDown(self):
        self.m.close()

    def test_counter_follows_highest_vsix_on_disk(self):
        self.m = Machine({})
        d = w.data_dir() / "editor-ext"
        d.mkdir(parents=True)
        (d / ("%s-1.0.7.vsix" % B.EXT_NAME)).write_bytes(b"PK")
        st = {"ext": {"counter": 2, "themes": []}}
        self.assertEqual(w.sync_ext_counter(st), 7)
        self.assertEqual(st["ext"]["counter"], 7)


class ChromaticShell(unittest.TestCase):
    def test_adwaita_like_accents_are_mapped(self):
        p = w.deep_slate_palette()
        base = "x { color: #3584e4; } y { color: #e5a50a; } z { color: #33d17a; }\n"
        out = w.recolor(base, w.YARU_ROLE, p, yaru=True)
        self.assertNotIn("#3584e4", out.lower())
        self.assertNotIn("#e5a50a", out.lower())
        self.assertNotIn("#33d17a", out.lower())


if __name__ == "__main__":
    unittest.main()
