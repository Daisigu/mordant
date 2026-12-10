"""Apply / revert end-to-end in a fake HOME with stubbed gsettings/dconf/cursor."""
import contextlib
import io
import json
import unittest
from pathlib import Path

from harness import ROOT, ApplyHome
import mordant as w


class ApplyRevert(ApplyHome):
    def test_generated_palette_then_revert_then_preset(self):
        out = self.run_cli("--combo", "166", "--seed", "7")
        h = self.home
        self.assertIn("Deep Slate Green", out)
        self.assertIn("c166-deep-slate-green", (h / ".config/alacritty/alacritty.toml").read_text())
        self.assertTrue((h / ".config/alacritty/themes/mordant-c166-deep-slate-green.toml").exists())
        self.assertIn("@define-color window_bg_color #112f2c", (h / ".config/gtk-4.0/gtk.css").read_text())
        self.assertTrue((h / ".config/gtk-3.0/gtk.css").exists())
        self.assertTrue((h / ".local/share/themes/Mordant-C166-Deep-Slate-Green/gnome-shell/gnome-shell.css").exists())
        self.assertEqual(self.gs("org.gnome.desktop.interface", "gtk-theme"), "'adw-gtk3-dark'")
        self.assertIn("accent-color", " ".join(p.name for p in self.stub.iterdir()))
        self.assertIn("mordant-c166-deep-slate-green-capsules", self.gs("org.gnome.desktop.background", "picture-uri"))
        self.assertEqual(self.gs("org.gnome.desktop.background", "picture-uri"),
                         self.gs("org.gnome.desktop.background", "picture-uri-dark"))
        label = "Wada C166 Deep Slate Green"
        for f in w.cursor_settings_files():
            d = json.loads(f.read_text())
            self.assertEqual(d["workbench.colorTheme"], label)
            self.assertEqual(d["workbench.preferredDarkColorTheme"], label)
        log = (self.stub / "cursor.log").read_text()
        self.assertEqual(log.count("--install-extension"), 2)
        self.assertIn("--profile P", log)
        self.assertEqual((self.stub / "dc__org_gnome_shell_extensions_user-theme_name.log").read_text().split("\n")[-2],
                         "'Mordant-C166-Deep-Slate-Green'")
        self.run_cli("--revert")
        self.assertIn("old.toml", (h / ".config/alacritty/alacritty.toml").read_text())
        self.assertEqual((h / ".config/gtk-4.0/gtk.css").read_text(), "/* old4 */")
        self.assertFalse((h / ".config/gtk-3.0/gtk.css").exists())
        self.assertEqual(self.gs("org.gnome.desktop.interface", "gtk-theme"), "'orig'")
        self.assertEqual(json.loads(w.cursor_settings_files()[0].read_text())["workbench.colorTheme"], "Old")
        self.assertEqual(json.loads(w.cursor_settings_files()[0].read_text())["x"], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(w.main(["--revert"]), 1)
        st = w.load_state()
        self.assertIn(166, st["seen"])

    def test_preset_applies_snapshot_exactly(self):
        self.run_cli("--preset", "deep-slate")
        h = self.home
        snap = ROOT / "presets/deep-slate"
        self.assertEqual((h / ".config/gtk-4.0/gtk.css").read_bytes(), (snap / "gtk4.css").read_bytes())
        self.assertEqual((h / ".config/gtk-3.0/gtk.css").read_bytes(), (snap / "gtk3.css").read_bytes())
        # Shell theme is rebuilt from the live base + palette (not a stale preset copy).
        shell = h / ".local/share/themes/Mordant-Deep-Slate/gnome-shell/gnome-shell.css"
        self.assertTrue(shell.exists())
        css = shell.read_text()
        self.assertIn("#panel", css)
        self.assertIn("#112f2c", css)  # deep-slate bg
        self.assertEqual((h / ".config/alacritty/themes/mordant-deep-slate.toml").read_bytes(), (snap / "alacritty.toml").read_bytes())
        self.assertEqual((h / "Pictures/Wallpapers/mordant-deep-slate-capsules.png").read_bytes(), (snap / "wallpaper.png").read_bytes())
        self.assertEqual(self.gs("org.gnome.desktop.interface", "accent-color"), "'teal'")
        self.assertEqual(json.loads(w.cursor_settings_files()[1].read_text())["workbench.colorTheme"], "Wada Deep Slate")
        self.assertIn("mordant-deep-slate-1.0.0.vsix", (self.stub / "cursor.log").read_text())

    def test_all_shipped_presets_are_complete(self):
        for d in sorted((ROOT / "presets").iterdir()):
            m = json.loads((d / "preset.json").read_text())
            for f in ("alacritty.toml", "gtk3.css", "gtk4.css", m["wallpaper"],
                      "shell-theme/gnome-shell/gnome-shell.css", "telegram.tdesktop-theme"):
                self.assertTrue((d / f).exists(), "%s missing %s" % (d.name, f))
            self.assertTrue((d / m["cursor"].get("vsix", m["cursor"].get("theme_file", "x"))).exists())
            self.assertIs(w.find_artifact(d.name) is not None, True)

    def test_phone_wallpaper_uses_separate_path(self):
        """Phone wallpaper should not overwrite desktop wallpaper or state."""
        h = self.home
        # First apply desktop wallpaper
        self.run_cli("--preset", "deep-slate", "--only", "wallpaper")
        desktop_path = h / "Pictures/Wallpapers/mordant-deep-slate-capsules.png"
        self.assertTrue(desktop_path.exists())
        desktop_bytes = desktop_path.read_bytes()
        st = w.load_state()
        desktop_history_len = len(st.get("history", []))
        
        # Generate phone wallpaper
        self.run_cli("--preset", "deep-slate", "--phone")
        phone_path = h / "Pictures/Wallpapers/mordant-deep-slate-capsules-1080x2340.png"
        self.assertTrue(phone_path.exists(), "phone wallpaper should have size in filename")
        self.assertTrue(desktop_path.exists(), "desktop wallpaper should still exist")
        self.assertEqual(desktop_path.read_bytes(), desktop_bytes, "desktop wallpaper should be unchanged")
        
        # Check state/history unchanged
        st_after = w.load_state()
        self.assertEqual(len(st_after.get("history", [])), desktop_history_len, "phone mode should not add history")
        
        # Check phone wallpaper is different size
        import struct
        with open(phone_path, 'rb') as f:
            f.seek(16)
            w_phone, h_phone = struct.unpack('>II', f.read(8))
        with open(desktop_path, 'rb') as f:
            f.seek(16)
            w_desk, h_desk = struct.unpack('>II', f.read(8))
        self.assertEqual((w_phone, h_phone), (1080, 2340))
        self.assertEqual((w_desk, h_desk), (3120, 2080))

    def test_only_and_dry_run(self):
        self.run_cli("--combo", "10", "--only", "alacritty", "--dry-run")
        self.assertNotIn("themes/mordant-", (self.home / ".config/alacritty/alacritty.toml").read_text())
        self.run_cli("--combo", "10", "--only", "alacritty")
        self.assertIn("themes/mordant-c10", (self.home / ".config/alacritty/alacritty.toml").read_text())
        self.assertFalse((self.home / ".config/gtk-3.0/gtk.css").exists())

    def test_safety_guard_rejects_real_home(self):
        import os
        from mordant.safety import SafetyError, assert_safe_home
        os.environ["MORDANT_TEST"] = "1"
        os.environ["HOME"] = "/home/not-a-temp-dir"
        with self.assertRaises(SafetyError):
            assert_safe_home()


if __name__ == "__main__":
    unittest.main()
