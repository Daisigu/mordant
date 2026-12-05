"""wada-theme --save NAME snapshots the live theme; refuses overwrite without --force."""
import contextlib, io, json, os, shutil, stat, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wada_theme as w

STUBS = {
    "gsettings": '''#!/bin/bash
f="$STUB/gs_$2_$3"
if [ "$1" = get ]; then cat "$f" 2>/dev/null || echo "'orig'"; else echo "$4" > "$f"; fi
''',
    "dconf": '''#!/bin/bash
f="$STUB/dc_$(echo $2|tr / _)"
if [ "$1" = read ]; then cat "$f" 2>/dev/null; else echo "$3" > "$f"; fi
''',
    "cursor": "#!/bin/bash\necho \"$@\" >> \"$STUB/cursor.log\"\n",
    "gnome-extensions": "#!/bin/bash\necho user-theme@gnome-shell-extensions.gcampax.github.com\n",
    "journalctl": "#!/bin/bash\ntrue\n",
    "Telegram": "#!/bin/bash\necho \"$@\" >> \"$STUB/telegram.log\"\n",
}


class SavePreset(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home, self.stub = t / "home", t / "stub"
        for d in (self.home, self.stub, t / "bin"):
            d.mkdir()
        for n, body in STUBS.items():
            p = t / "bin" / n
            p.write_text(body)
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        self.env = dict(os.environ)
        os.environ.update(HOME=str(self.home), STUB=str(self.stub),
                          PATH=str(t / "bin") + ":" + self.env["PATH"])
        h = self.home
        (h / ".config/alacritty").mkdir(parents=True)
        (h / ".config/alacritty/alacritty.toml").write_text(
            '[general]\nimport = ["~/.config/alacritty/themes/old.toml"]\n')
        (h / ".config/gtk-4.0").mkdir(parents=True)
        (h / ".config/gtk-4.0/gtk.css").write_text("/* old4 */")
        base = h / ".config/Cursor/User"
        (base / "globalStorage").mkdir(parents=True)
        (base / "globalStorage/storage.json").write_text(
            json.dumps({"userDataProfiles": [{"name": "P", "location": "abc"}]}))
        (base / "settings.json").write_text('{\n "workbench.colorTheme": "Old",\n "x": 1\n}')
        (base / "profiles/abc").mkdir(parents=True)
        (base / "profiles/abc/settings.json").write_text('{"workbench.colorTheme": "Old"}')
        (h / "Pictures/Wallpappers").mkdir(parents=True)
        (h / "Apps/Telegram").mkdir(parents=True)
        os.symlink(t / "bin/Telegram", h / "Apps/Telegram/Telegram")
        # apply combo 166 so there is a live theme to snapshot
        self._run("--combo", "166", "--seed", "7", "--no-open")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        self.tmp.cleanup()

    def _run(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = w.main(list(argv))
        self.assertEqual(rc, 0, out.getvalue())
        return out.getvalue()

    def test_save_snapshots_live_files(self):
        out = self._run("--save", "my-fav")
        self.assertIn("my-fav", out)
        dest = w.data_dir() / "presets" / "my-fav"
        self.assertTrue((dest / "preset.json").exists())
        meta = json.loads((dest / "preset.json").read_text())
        self.assertEqual(meta["slug"], "my-fav")
        # live files copied exactly
        h = self.home
        self.assertEqual((dest / "gtk4.css").read_bytes(), (h / ".config/gtk-4.0/gtk.css").read_bytes())
        self.assertEqual((dest / "gtk3.css").read_bytes(), (h / ".config/gtk-3.0/gtk.css").read_bytes())
        theme = (h / ".config/alacritty/themes/wada-c166-deep-slate-green.toml")
        self.assertEqual((dest / "alacritty.toml").read_bytes(), theme.read_bytes())
        self.assertTrue((dest / "shell-theme/gnome-shell/gnome-shell.css").exists())
        self.assertTrue((dest / meta["wallpaper"]).exists())
        self.assertTrue((dest / "telegram.tdesktop-theme").exists() or (dest / "cursor-theme.json").exists())
        # applying the new preset writes the same gtk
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


if __name__ == "__main__":
    unittest.main()
