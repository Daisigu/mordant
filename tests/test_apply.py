"""Apply / revert end-to-end in a fake HOME with stubbed gsettings/dconf/cursor."""
import contextlib, io, json, os, stat, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w

STUBS = {
    "gsettings": '''#!/bin/bash
f="$STUB/gs_$2_$3"; if [ "$1" = get ]; then cat "$f" 2>/dev/null || echo "'orig'"; else echo "$4" > "$f"; fi''',
    "dconf": '''#!/bin/bash
f="$STUB/dc_$(echo $2|tr / _)"; if [ "$1" = read ]; then cat "$f" 2>/dev/null; else echo "$3" > "$f"; echo "$3" >> "$f.log"; fi''',
    "cursor": '''#!/bin/bash
echo "$@" >> "$STUB/cursor.log"''',
    "gnome-extensions": '''#!/bin/bash
echo user-theme@gnome-shell-extensions.gcampax.github.com''',
    "journalctl": '''#!/bin/bash\ntrue''',
    "Telegram": '''#!/bin/bash\necho "$@" >> "$STUB/telegram.log"\n''',
}


class ApplyRevert(unittest.TestCase):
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
        os.environ.update(HOME=str(self.home), STUB=str(self.stub), PATH=str(t / "bin") + ":" + self.env["PATH"])
        for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_DATA_DIRS", "XDG_PICTURES_DIR"):
            os.environ.pop(k, None)
        self._extra = w.EXTRA_DATA_DIRS
        w.EXTRA_DATA_DIRS = ()                    # never read the host's flatpak / snap exports
        h = self.home
        (h / ".config/alacritty").mkdir(parents=True)
        (h / ".config/alacritty/alacritty.toml").write_text('[general]\nimport = ["~/.config/alacritty/themes/old.toml"]\n')
        (h / ".config/gtk-4.0").mkdir(parents=True)
        (h / ".config/gtk-4.0/gtk.css").write_text("/* old4 */")
        base = h / ".config/Cursor/User"
        (base / "globalStorage").mkdir(parents=True)
        (base / "globalStorage/storage.json").write_text(json.dumps({"userDataProfiles": [{"name": "P", "location": "abc"}]}))
        (base / "settings.json").write_text('{\n "workbench.colorTheme": "Old",\n "x": 1\n}')
        (base / "profiles/abc").mkdir(parents=True)
        (base / "profiles/abc/settings.json").write_text('{"workbench.colorTheme": "Old"}')
        (h / "Pictures/Wallpapers").mkdir(parents=True)
        (h / ".local/share/themes/adw-gtk3-dark").mkdir(parents=True)

    def tearDown(self):
        w.EXTRA_DATA_DIRS = self._extra
        os.environ.clear()
        os.environ.update(self.env)
        self.tmp.cleanup()

    def run_cli(self, *argv):
        argv = list(argv)
        if "--no-open" not in argv:
            argv.append("--no-open")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = w.main(argv)
        self.assertEqual(rc, 0, out.getvalue())
        return out.getvalue()

    def gs(self, schema, key):
        return (self.stub / ("gs_%s_%s" % (schema, key))).read_text().strip()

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
        # revert restores everything that was touched
        self.run_cli("--revert")
        self.assertIn("old.toml", (h / ".config/alacritty/alacritty.toml").read_text())
        self.assertEqual((h / ".config/gtk-4.0/gtk.css").read_text(), "/* old4 */")
        self.assertFalse((h / ".config/gtk-3.0/gtk.css").exists())
        self.assertEqual(self.gs("org.gnome.desktop.interface", "gtk-theme"), "'orig'")
        self.assertEqual(json.loads(w.cursor_settings_files()[0].read_text())["workbench.colorTheme"], "Old")
        self.assertEqual(json.loads(w.cursor_settings_files()[0].read_text())["x"], 1)
        # a second revert has nothing to do
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(w.main(["--revert"]), 1)
        # the combination is remembered and not picked again
        st = w.load_state()
        self.assertIn(166, st["seen"])

    def test_preset_applies_snapshot_exactly(self):
        self.run_cli("--preset", "deep-slate")
        h = self.home
        snap = ROOT / "presets/deep-slate"
        self.assertEqual((h / ".config/gtk-4.0/gtk.css").read_bytes(), (snap / "gtk4.css").read_bytes())
        self.assertEqual((h / ".config/gtk-3.0/gtk.css").read_bytes(), (snap / "gtk3.css").read_bytes())
        self.assertEqual((h / ".local/share/themes/Mordant-Deep-Slate/gnome-shell/gnome-shell.css").read_bytes(),
                         (snap / "shell-theme/gnome-shell/gnome-shell.css").read_bytes())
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

    def test_only_and_dry_run(self):
        self.run_cli("--combo", "10", "--only", "alacritty", "--dry-run")
        self.assertNotIn("themes/mordant-", (self.home / ".config/alacritty/alacritty.toml").read_text())
        self.run_cli("--combo", "10", "--only", "alacritty")
        self.assertIn("themes/mordant-c10", (self.home / ".config/alacritty/alacritty.toml").read_text())
        self.assertFalse((self.home / ".config/gtk-3.0/gtk.css").exists())


if __name__ == "__main__":
    unittest.main()
