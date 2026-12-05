"""Telegram .tdesktop-theme generation, packaging and (stubbed) open."""
import io, json, os, stat, sys, tempfile, unittest, zipfile, contextlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w

OFFICIAL_KEYS = {k["name"] for k in __import__("json").loads((ROOT / "templates/tdesktop-keys.json").read_text())}


class ThemeFile(unittest.TestCase):
    def setUp(self):
        self.p = w.deep_slate_palette()
        self.p309 = json.loads((ROOT / "presets/c309-violet-blue/preset.json").read_text())

    def _pack(self, p, tmp):
        path = w.render_telegram_theme(p, Path(tmp) / "t.tdesktop-theme")
        return path, zipfile.ZipFile(path)

    def test_zip_contains_colors_and_background(self):
        with tempfile.TemporaryDirectory() as d:
            path, z = self._pack(self.p, d)
            names = set(z.namelist())
            self.assertIn("colors.tdesktop-theme", names)
            self.assertTrue(names & {"background.jpg", "background.png"})
            self.assertTrue(path.exists() and path.stat().st_size > 1000)

    def test_all_official_night_keys_present_and_parse(self):
        with tempfile.TemporaryDirectory() as d:
            _, z = self._pack(self.p, d)
            text = z.read("colors.tdesktop-theme").decode()
            parsed = w.parse_tdesktop_colors(text)
            self.assertEqual(OFFICIAL_KEYS, set(parsed))
            self.assertGreaterEqual(len(parsed), 400)
            for k, v in parsed.items():
                if v.startswith("#"):
                    self.assertRegex(v, r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
                else:
                    self.assertIn(v, parsed)

    def test_core_keys_use_palette(self):
        with tempfile.TemporaryDirectory() as d:
            _, z = self._pack(self.p, d)
            c = w.parse_tdesktop_colors(z.read("colors.tdesktop-theme").decode())
            h = self.p["hex"]
            self.assertEqual(c["windowBg"].lower(), h["bg"])
            self.assertEqual(c["windowFg"].lower(), h["fg"])
            self.assertEqual(c["activeButtonBg"].lower(), h["accent"])
            self.assertEqual(c["dialogsBg"].lower(), h["bg"])
            self.assertEqual(c["dialogsBgActive"].lower(), h["accent"])
            self.assertEqual(c["historyComposeAreaBg"].lower(), h["bg2"])
            self.assertEqual(c["menuBg"].lower(), h["bg"])
            self.assertEqual(c["titleBg"].lower(), h["bg2"])
            self.assertEqual(c["sideBarBg"].lower(), h["bg2"])
            self.assertEqual(c["msgInBg"].lower(), h["bg3"])
            self.assertEqual(c["msgOutBg"].lower(), h["raise2"])
            self.assertEqual(c["msgOutServiceFg"].lower(), h["fg"])  # outgoing text-adjacent
            # incoming / outgoing should differ
            self.assertNotEqual(c["msgInBg"], c["msgOutBg"])

    def test_c309_palette_is_not_night_blue(self):
        pal = {"slug": self.p309["slug"], "label": self.p309["label"], "hex": self.p309["hex"],
               "seed": self.p309["seed"], "names": self.p309["names"],
               "combo": self.p309["combo"], "combo_names": self.p309["combo_names"],
               "shell_dir": self.p309["shell_dir"]}
        with tempfile.TemporaryDirectory() as d:
            _, z = self._pack(pal, d)
            c = w.parse_tdesktop_colors(z.read("colors.tdesktop-theme").decode())
            self.assertEqual(c["windowBg"].lower(), "#181a28")
            self.assertEqual(c["windowFg"].lower(), "#ffefae")
            self.assertNotEqual(c["windowBg"].lower(), "#17212b")

    def test_bubble_shadows_match_chat_background(self):
        """The strip under a bubble is the chat background, not the bubble fill.

        Painting it the bubble colour hides the strip and also glues grouped
        messages together. The chat background keeps the strip invisible and
        leaves the thin gap between grouped bubbles.
        """
        palettes = (self.p, {"slug": self.p309["slug"], "label": self.p309["label"],
                             "hex": self.p309["hex"], "seed": self.p309["seed"],
                             "names": self.p309["names"], "combo": self.p309["combo"],
                             "combo_names": self.p309["combo_names"],
                             "shell_dir": self.p309["shell_dir"]})
        bubbles = (("msgInShadow", "msgInBg"), ("msgOutShadow", "msgOutBg"),
                   ("msgInShadowSelected", "msgInBgSelected"),
                   ("msgOutShadowSelected", "msgOutBgSelected"))
        for pal in palettes:
            with tempfile.TemporaryDirectory() as d:
                _, z = self._pack(pal, d)
                c = w.parse_tdesktop_colors(z.read("colors.tdesktop-theme").decode())
            chat = pal["hex"]["bg"].lower()
            self.assertEqual(c["windowBg"].lower(), chat)
            for shadow, bubble in bubbles:
                self.assertEqual(c[shadow].lower(), chat, shadow)
                self.assertNotEqual(c[shadow].lower(), c[bubble].lower(), shadow)
            for name, value in c.items():
                if name.startswith("msg") and "Shadow" in name:
                    self.assertEqual(value.lower(), chat, name)
                    self.assertTrue(value.startswith("#"))

    def test_aliases_still_resolve(self):
        with tempfile.TemporaryDirectory() as d:
            _, z = self._pack(self.p, d)
            c = w.parse_tdesktop_colors(z.read("colors.tdesktop-theme").decode())
            # official night uses aliases; ours may keep some
            aliases = [k for k, v in c.items() if not v.startswith("#")]
            for k in aliases:
                seen = set()
                cur = c[k]
                while not cur.startswith("#"):
                    self.assertNotIn(cur, seen)
                    seen.add(cur)
                    cur = c[cur]


class DetectAndApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home, self.stub = t / "home", t / "stub"
        for d in (self.home, self.stub, t / "bin"):
            d.mkdir()
        tg = t / "bin" / "Telegram"
        tg.write_text('#!/bin/bash\necho "$@" >> "$STUB/telegram.log"\n')
        tg.chmod(tg.stat().st_mode | stat.S_IEXEC)
        (self.home / "Apps/Telegram").mkdir(parents=True)
        # official tsetup layout
        os.symlink(tg, self.home / "Apps/Telegram/Telegram")
        self.env = dict(os.environ)
        # stub-only PATH + MORDANT_TEST: never fall through to real binaries / real HOME
        os.environ.update(HOME=str(self.home), STUB=str(self.stub),
                          PATH=str(t / "bin"), MORDANT_TEST="1", TMPDIR=str(t))
        # minimal gsettings stubs already unused if we only call telegram helpers,
        # but apply() may call gnome tools — install no-op stubs
        for n, body in {
            "gsettings": '#!/bin/bash\n[ "$1" = get ] && echo "\'x\'" || true\n',
            "dconf": "#!/bin/bash\ntrue\n",
            "cursor": "#!/bin/bash\ntrue\n",
            "gnome-extensions": "#!/bin/bash\necho user-theme@x\n",
            "journalctl": "#!/bin/bash\ntrue\n",
            "xdg-open": "#!/bin/bash\necho \"$@\" >> \"$STUB/xdg-open.log\"\n",
        }.items():
            p = t / "bin" / n
            if not p.exists():
                p.write_text(body)
                p.chmod(p.stat().st_mode | stat.S_IEXEC)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        self.tmp.cleanup()

    def test_detects_official_tsetup_binary(self):
        path = w.detect_telegram()
        self.assertTrue(path)
        self.assertTrue(str(path).endswith("Telegram"))

    def test_apply_writes_and_opens(self):
        art = w.find_artifact("deep-slate")
        # deep-slate may not yet have a telegram file; build from palette
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ap = w.Applier(dry=False)
            ap.no_open = False
            meta = json.loads((art / "preset.json").read_text())
            # generate into a temp artifact copy that we can write to
            import shutil
            work = Path(self.tmp.name) / "art"
            shutil.copytree(art, work, dirs_exist_ok=True)
            if not (work / "telegram.tdesktop-theme").exists():
                pal = {"slug": meta["slug"], "label": meta["label"], "hex": meta["hex"],
                       "seed": meta.get("seed", 0), "names": meta.get("names", {}),
                       "combo": meta.get("combo"), "combo_names": meta.get("combo_names", []),
                       "shell_dir": meta["shell_dir"]}
                # wallpaper needed
                w.render_telegram_theme(pal, work / "telegram.tdesktop-theme",
                                        wallpaper=work / meta["wallpaper"])
            ap.telegram(work, meta)
        dst = w.data_dir() / "telegram" / "mordant-deep-slate.tdesktop-theme"
        self.assertTrue(dst.exists())
        with zipfile.ZipFile(dst) as z:
            self.assertIn("colors.tdesktop-theme", z.namelist())
        log = (self.stub / "telegram.log").read_text()
        self.assertIn(str(dst), log)
        self.assertIn("--", log)

    def test_no_open_skips_launch(self):
        art = w.find_artifact("deep-slate")
        import shutil
        work = Path(self.tmp.name) / "art2"
        shutil.copytree(art, work)
        meta = json.loads((art / "preset.json").read_text())
        pal = {"slug": meta["slug"], "label": meta["label"], "hex": meta["hex"],
               "seed": 0, "names": meta.get("names", {}), "combo": None,
               "combo_names": [], "shell_dir": meta["shell_dir"]}
        w.render_telegram_theme(pal, work / "telegram.tdesktop-theme",
                                wallpaper=work / meta["wallpaper"])
        ap = w.Applier(dry=False)
        ap.no_open = True
        with contextlib.redirect_stdout(io.StringIO()):
            ap.telegram(work, meta)
        self.assertFalse((self.stub / "telegram.log").exists())


    def test_xdg_open_when_no_client(self):
        # remove Telegram from PATH and Apps
        (self.home / "Apps/Telegram/Telegram").unlink()
        (Path(self.tmp.name) / "bin/Telegram").unlink()
        theme = w.data_dir() / "telegram" / "mordant-x.tdesktop-theme"
        theme.parent.mkdir(parents=True, exist_ok=True)
        theme.write_text("x")
        cmd = w.open_telegram_theme(theme)
        self.assertEqual(cmd[0], "xdg-open")
        self.assertIn(str(theme), (self.stub / "xdg-open.log").read_text())


if __name__ == "__main__":
    unittest.main()


class PlainBackgroundTest(unittest.TestCase):
    def test_background_is_plain_theme_bg(self):
        import mordant as wt
        name, data = wt.telegram_background_bytes({"hex": {"bg": "#1a0e31"}})
        self.assertEqual(name, "background.png")
        self.assertTrue(data.startswith(b"\x89PNG"))
        import zlib
        idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        raw = zlib.decompress(idat)
        self.assertEqual(raw[1:4], bytes([0x1a, 0x0e, 0x31]))
        self.assertEqual(set(raw[1:64 * 3 + 1]), {0x1a, 0x0e, 0x31})
