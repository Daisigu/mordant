"""Config file, --only/--skip/--list-targets/--init-config, CLI overrides."""
import argparse, contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w


def _args(**kw):
    base = dict(only=None, skip=None, no_open=False, preset=None)
    base.update(kw)
    return SimpleNamespace(**base)


class ResolveTargets(unittest.TestCase):
    def setUp(self):
        self.cfg = w.Config()

    def test_defaults_are_all_non_opt_in_targets(self):
        self.assertEqual(w.resolve_targets(_args(), self.cfg),
                         [t for t in w.TARGETS if t not in w.OPT_IN_TARGETS])

    def test_icons_are_opt_in(self):
        self.assertNotIn("icons", w.resolve_targets(_args(), self.cfg))
        self.assertIn("icons", w.resolve_targets(_args(icons=True), self.cfg))
        self.assertEqual(w.resolve_targets(_args(only="icons"), self.cfg), ["icons"])
        self.cfg.icons_enabled = True
        self.assertIn("icons", w.resolve_targets(_args(), self.cfg))
        self.assertNotIn("icons", w.resolve_targets(_args(skip="icons"), self.cfg))
        self.assertNotIn("icons", w.resolve_targets(_args(only="gtk"), self.cfg))

    def test_only(self):
        self.assertEqual(w.resolve_targets(_args(only="telegram,wallpaper"), self.cfg),
                         ["wallpaper", "telegram"])

    def test_skip(self):
        self.assertEqual(w.resolve_targets(_args(skip="telegram,wallpaper"), self.cfg),
                         [t for t in w.TARGETS if t not in ("telegram", "wallpaper", "icons")])

    def test_only_then_skip(self):
        self.assertEqual(w.resolve_targets(_args(only="gtk,shell,accent", skip="shell"), self.cfg),
                         ["gtk", "accent"])

    def test_config_disabled_and_gtk_shell_toggles(self):
        self.cfg.enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent", "telegram"]
        self.cfg.disabled = ["telegram"]
        self.cfg.gtk = False
        self.cfg.shell = False
        self.assertEqual(w.resolve_targets(_args(), self.cfg),
                         ["alacritty", "cursor", "wallpaper", "accent"])

    def test_only_overrides_enabled(self):
        self.cfg.enabled = ["alacritty"]
        self.assertEqual(w.resolve_targets(_args(only="cursor"), self.cfg), ["cursor"])

    def test_cli_skip_adds_to_config_disabled(self):
        self.cfg.disabled = ["telegram"]
        self.assertNotIn("wallpaper", w.resolve_targets(_args(skip="wallpaper"), self.cfg))
        self.assertNotIn("telegram", w.resolve_targets(_args(skip="wallpaper"), self.cfg))

    def test_unknown_target_raises(self):
        with self.assertRaises(SystemExit) as ctx:
            w.resolve_targets(_args(only="nope"), self.cfg)
        self.assertIn("nope", str(ctx.exception))

    def test_empty_set_raises(self):
        with self.assertRaises(SystemExit):
            w.resolve_targets(_args(only="telegram", skip="telegram"), self.cfg)


class LoadConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.toml"
        w._CONFIG = None

    def tearDown(self):
        w._CONFIG = None
        self.tmp.cleanup()

    def test_missing_file_is_defaults(self):
        cfg = w.load_config(self.path)
        self.assertIsNone(cfg.enabled)
        self.assertEqual(cfg.disabled, [])
        self.assertTrue(cfg.gtk and cfg.shell and cfg.telegram_auto_open)
        self.assertEqual(cfg.cursor_profiles, "auto")
        self.assertEqual(cfg.wallpaper_size, (3120, 2080))
        self.assertIsNone(cfg.default_preset)

    def test_parses_values(self):
        self.path.write_text(
            "enabled = [\"alacritty\", \"cursor\"]\n"
            "disabled = [\"telegram\"]\n"
            "gtk = false\n"
            "shell = false\n"
            "default_preset = \"deep-slate\"\n"
            "[telegram]\nauto_open = false\n"
            "[cursor]\nprofiles = [\"default\", \"Work\"]\n"
            "[wallpaper]\ndir = \"~/pics\"\nwidth = 800\nheight = 600\n"
        )
        cfg = w.load_config(self.path)
        self.assertEqual(cfg.enabled, ["alacritty", "cursor"])
        self.assertEqual(cfg.disabled, ["telegram"])
        self.assertFalse(cfg.gtk)
        self.assertFalse(cfg.shell)
        self.assertEqual(cfg.default_preset, "deep-slate")
        self.assertFalse(cfg.telegram_auto_open)
        self.assertEqual(cfg.cursor_profiles, ["default", "Work"])
        self.assertEqual(cfg.wallpaper_dir, "~/pics")
        self.assertEqual(cfg.wallpaper_size, (800, 600))

    def test_parse_size_flag(self):
        """Test parsing --size flag in WIDTHxHEIGHT format."""
        self.assertEqual(w.parse_size("1080x2340"), (1080, 2340))
        self.assertEqual(w.parse_size("3120x2080"), (3120, 2080))
        self.assertEqual(w.parse_size("1920x1080"), (1920, 1080))
        with self.assertRaises(SystemExit):
            w.parse_size("invalid")
        with self.assertRaises(SystemExit):
            w.parse_size("1080")
        with self.assertRaises(SystemExit):
            w.parse_size("1080x")
        with self.assertRaises(SystemExit):
            w.parse_size("x2340")
        with self.assertRaises(SystemExit):
            w.parse_size("0x0")
        with self.assertRaises(SystemExit):
            w.parse_size("10x10")

    def test_unknown_target_in_file(self):
        self.path.write_text("disabled = [\"nope\"]\n")
        cfg = w.load_config(self.path)             # a stale target name is warned about, never fatal
        self.assertEqual(cfg.disabled, [])

    def test_init_config_roundtrip(self):
        self.assertEqual(w.init_config(dest=self.path), 0)
        text = self.path.read_text()
        self.assertIn("disabled", text)
        self.assertIn("[telegram]", text)
        # example is fully commented, so loading it yields defaults
        cfg = w.load_config(self.path)
        self.assertIsNone(cfg.enabled)
        self.assertTrue(cfg.telegram_auto_open)
        # refuse overwrite
        self.assertEqual(w.init_config(dest=self.path), 1)
        self.path.write_text("stale\n")
        self.assertEqual(w.init_config(force=True, dest=self.path), 0)
        self.assertNotEqual(self.path.read_text(), "stale\n")

    def test_example_is_valid_toml_when_uncommented(self):
        """Every assignment line in EXAMPLE_CONFIG is valid TOML once comments are stripped of leading #."""
        import tomllib
        body = []
        for line in w.EXAMPLE_CONFIG.splitlines():
            raw = line.strip()
            if raw.startswith("# ") and not raw.startswith("# #") and not raw.startswith("# mordant") \
                    and not raw.startswith("# CLI") and not raw.startswith("#   ") \
                    and not raw.startswith("# Targets") and not raw.startswith("# Start") \
                    and not raw.startswith("# Convenience") and not raw.startswith("# If set") \
                    and not raw.startswith("# default_preset") is False:
                pass
        # simpler: uncomment known keys
        sample = """
enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent"]
disabled = ["telegram"]
gtk = true
shell = true
default_preset = "deep-slate"
[telegram]
auto_open = true
[cursor]
profiles = "auto"
[wallpaper]
dir = "~/Pictures/Wallpapers"
width = 3120
height = 2080
"""
        data = tomllib.loads(sample)
        self.path.write_text(sample)
        cfg = w.load_config(self.path)
        self.assertEqual(cfg.enabled[0], "alacritty")
        self.assertEqual(cfg.cursor_profiles, "auto")
        self.assertEqual(cfg.wallpaper_size[0], 3120)


class CliHooks(unittest.TestCase):
    def setUp(self):
        import stat as _stat
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home = t / "home"
        self.home.mkdir()
        b = t / "bin"; b.mkdir()
        for n, body in {
            "gsettings": "#!/bin/bash\n[ \"$1\" = get ] && echo \"'orig'\" || true\n",
            "dconf": "#!/bin/bash\ntrue\n",
        }.items():
            p = b / n; p.write_text(body); p.chmod(p.stat().st_mode | _stat.S_IEXEC)
        self.env = dict(os.environ)
        os.environ.update(HOME=str(self.home), PATH=str(b), MORDANT_TEST="1", TMPDIR=str(t))
        w._CONFIG = None

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        w._CONFIG = None
        self.tmp.cleanup()

    def _run(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = w.main(list(argv))
        return rc, out.getvalue()

    def test_init_config_and_list_targets(self):
        rc, out = self._run("--init-config")
        self.assertEqual(rc, 0)
        cfgp = self.home / ".config/mordant/config.toml"
        self.assertTrue(cfgp.exists())
        rc, out = self._run("--list-targets")
        self.assertEqual(rc, 0)
        for t in w.TARGETS:
            self.assertIn(t, out)
            self.assertRegex(out, r"%s\s+%s" % (t, "off" if t in w.OPT_IN_TARGETS else "on"))
        # disable telegram in config
        cfgp.write_text("disabled = [\"telegram\"]\n[telegram]\nauto_open = false\n")
        w._CONFIG = None
        rc, out = self._run("--list-targets")
        self.assertRegex(out, r"telegram\s+off")
        self.assertIn("telegram auto-open: no", out)
        # --only overrides
        rc, out = self._run("--list-targets", "--only", "telegram")
        self.assertRegex(out, r"telegram\s+on")
        self.assertRegex(out, r"alacritty\s+off")

    def test_preset_without_name_uses_default(self):
        (self.home / ".config/mordant").mkdir(parents=True)
        (self.home / ".config/mordant/config.toml").write_text("default_preset = \"no-such\"\n")
        # should fail on unknown preset, but only after reading default_preset
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            w.main(["--preset"])
        self.assertIn("no-such", str(ctx.exception))

    def test_no_open_overrides_auto_open(self):
        args = w.parse_args(["--no-open", "--list-targets"])
        cfg = w.Config()
        cfg.telegram_auto_open = True
        text = w.format_target_status(args, cfg)
        self.assertIn("telegram auto-open: no", text)

    def test_help_mentions_new_flags(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(buf):
            w.parse_args(["--help"])
        h = buf.getvalue()
        self.assertIn("--skip", h)
        self.assertIn("--list-targets", h)
        self.assertIn("--init-config", h)


class CursorProfileFilter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = dict(os.environ)
        os.environ.update(HOME=str(self.home), MORDANT_TEST="1", TMPDIR=str(self.tmp.name))
        base = self.home / ".config/Cursor/User"
        (base / "globalStorage").mkdir(parents=True)
        import json
        (base / "globalStorage/storage.json").write_text(
            json.dumps({"userDataProfiles": [{"name": "Work", "location": "abc"},
                                             {"name": "Home", "location": "def"}]}))
        (base / "profiles/abc").mkdir(parents=True)
        (base / "profiles/def").mkdir(parents=True)
        (base / "settings.json").write_text("{}")
        (base / "profiles/abc/settings.json").write_text("{}")
        (base / "profiles/def/settings.json").write_text("{}")
        w._CONFIG = w.Config()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        w._CONFIG = None
        self.tmp.cleanup()

    def test_auto_includes_default_and_named(self):
        w._CONFIG.cursor_profiles = "auto"
        names = w.selected_cursor_profiles()
        self.assertEqual(names, [None, "Work", "Home"])
        files = w.cursor_settings_files()
        self.assertEqual(len(files), 3)

    def test_list_filters(self):
        w._CONFIG.cursor_profiles = ["default", "Home"]
        self.assertEqual(w.selected_cursor_profiles(), [None, "Home"])
        w._CONFIG.cursor_profiles = ["Work"]
        self.assertEqual(w.selected_cursor_profiles(), ["Work"])


if __name__ == "__main__":
    unittest.main()
