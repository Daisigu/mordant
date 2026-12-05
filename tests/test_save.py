"""mordant --save NAME snapshots the live theme; refuses overwrite without --force."""
import contextlib
import io
import json
import unittest

from harness import ApplyHome
import mordant as w


class SavePreset(ApplyHome):
    def setUp(self):
        super().setUp()
        # apply combo 166 so there is a live theme to snapshot
        self.run_cli("--combo", "166", "--seed", "7")

    def _run(self, *argv):
        return self.run_cli(*argv)

    def test_save_snapshots_live_files(self):
        out = self._run("--save", "my-fav")
        self.assertIn("my-fav", out)
        dest = w.data_dir() / "presets" / "my-fav"
        self.assertTrue((dest / "preset.json").exists())
        meta = json.loads((dest / "preset.json").read_text())
        self.assertEqual(meta["slug"], "my-fav")
        h = self.home
        self.assertEqual((dest / "gtk4.css").read_bytes(), (h / ".config/gtk-4.0/gtk.css").read_bytes())
        self.assertEqual((dest / "gtk3.css").read_bytes(), (h / ".config/gtk-3.0/gtk.css").read_bytes())
        theme = (h / ".config/alacritty/themes/mordant-c166-deep-slate-green.toml")
        self.assertEqual((dest / "alacritty.toml").read_bytes(), theme.read_bytes())
        self.assertTrue((dest / "shell-theme/gnome-shell/gnome-shell.css").exists())
        self.assertTrue((dest / meta["wallpaper"]).exists())
        self.assertTrue((dest / "telegram.tdesktop-theme").exists() or (dest / "cursor-theme.json").exists())
        (h / ".config/gtk-4.0/gtk.css").write_text("changed")
        self._run("--preset", "my-fav", "--only", "gtk")
        self.assertEqual((h / ".config/gtk-4.0/gtk.css").read_bytes(), (dest / "gtk4.css").read_bytes())

    def test_save_refuses_overwrite_without_force(self):
        self._run("--save", "keep-me")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = w.main(["--save", "keep-me"])
        self.assertEqual(rc, 1)
        self.assertRegex(out.getvalue().lower(), r"exist|overwrite|force")

    def test_save_force_overwrites(self):
        self._run("--save", "keep-me")
        (w.data_dir() / "presets/keep-me/gtk4.css").write_text("stale")
        self._run("--save", "keep-me", "--force")
        self.assertNotEqual((w.data_dir() / "presets/keep-me/gtk4.css").read_text(), "stale")

    def test_save_slugifies_and_rejects_empty(self):
        self._run("--save", "My Fav Theme")
        self.assertTrue((w.data_dir() / "presets/my-fav-theme/preset.json").exists())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(w.main(["--save", "..."]), 1)

    def test_save_never_writes_into_source_tree(self):
        from pathlib import Path
        self._run("--save", "local-only")
        shipped = Path(__file__).resolve().parent.parent / "presets" / "local-only"
        self.assertFalse(shipped.exists())
        self.assertTrue((w.data_dir() / "presets/local-only/preset.json").exists())


if __name__ == "__main__":
    unittest.main()
