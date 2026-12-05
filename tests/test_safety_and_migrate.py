"""Safety guards, legacy Wada-* migration, presets_dir policy, ext counter SoT."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from harness import Machine
import mordant as w
import branding as B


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
