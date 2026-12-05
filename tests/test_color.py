"""Seed-colour palette generator: contrast, determinism, CLI integration."""
import contextlib, io, json, os, random, sys, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mordant as w
import test_apply


class OklchMath(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(3)
        for _ in range(300):
            h = "#%06x" % rng.randrange(1 << 24)
            L, C, hue = w.oklch(h)
            back = w.from_oklch(L, C, hue)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(w.hex2rgb(h), w.hex2rgb(back))), 1, (h, back))

    def test_gamut_clip_keeps_lightness(self):
        h = w.from_oklch(0.6, 0.4, 150)           # far outside sRGB
        self.assertAlmostEqual(w.oklch(h)[0], 0.6, delta=0.03)

    def test_normalize_hex(self):
        self.assertEqual(w.normalize_hex("E85C0C"), "#e85c0c")
        self.assertEqual(w.normalize_hex("#e50"), "#ee5500")
        for bad in ("", "#12", "gggggg", "#1234567"):
            with self.assertRaises(ValueError):
                w.normalize_hex(bad)


class ColorPalette(unittest.TestCase):
    def test_contrast_for_500_random_seeds(self):
        rng = random.Random(2026)
        seeds = ["#%06x" % rng.randrange(1 << 24) for _ in range(400)]
        seeds += [w.from_oklch(rng.uniform(.1, .95), rng.uniform(0, .3), rng.uniform(0, 360)) for _ in range(94)]
        seeds += ["#000000", "#ffffff", "#808080", "#ff0000", "#00ff00", "#0000ff"]   # 500 total
        self.assertEqual(len(seeds), 500)
        for s in seeds:
            p = w.derive_color_palette(s)
            self.assertEqual(w.validate_palette(p), [], s)
            hx = p["hex"]
            self.assertTrue(set(w.ROLES) <= set(hx), s)
            for r in ("secondary", "tertiary"):
                self.assertGreaterEqual(w.contrast(hx[r], hx["bg"]), 3.0, (s, r))
            for r in hx:
                self.assertRegex(hx[r], r"^#[0-9a-f]{6}$")

    def test_deterministic(self):
        a, b = w.derive_color_palette("#e85c0c"), w.derive_color_palette("E85C0C")
        self.assertEqual(a, b)
        self.assertEqual(a["slug"], "color-e85c0c")
        self.assertEqual(a["shell_dir"], "Mordant-Color-E85C0C")
        self.assertNotEqual(a["hex"], w.derive_color_palette("#2f6fe4")["hex"])

    def test_accent_follows_seed_hue(self):
        for s in ("#e85c0c", "#2f6fe4", "#3fbf6a", "#7a3fbf"):
            p = w.derive_color_palette(s)
            self.assertLess(w.hue_dist(w.oklch(p["hex"]["accent"])[2], w.oklch(s)[2]), 6, s)
            self.assertLess(w.hue_dist(w.oklch(p["hex"]["bg"])[2], w.oklch(s)[2]), 12, s)

    def test_names_from_wada(self):
        p = w.derive_color_palette("#e85c0c", w.load_colors())
        self.assertIn("nearest Wada", p["combo_names"][1])
        self.assertTrue(p["names"]["accent"].startswith("~ "))


class Sources(unittest.TestCase):
    def args(self, **kw):
        base = dict(combo=None, name=None, seed=1, color=None, random_color=False, source=None)
        base.update(kw)
        return SimpleNamespace(**base)

    def setUp(self):
        self.colors = w.load_colors()
        self.combos = w.build_combos(self.colors)
        self.st = {"history": [], "seen": []}

    def pick(self, cfg=None, **kw):
        return w.pick_palette(self.args(**kw), self.colors, self.combos, self.st, cfg or w.Config())

    def test_default_is_wada(self):
        self.assertIsNotNone(self.pick()["combo"])

    def test_color_flag_pins_source(self):
        self.assertEqual(self.pick(color="#e85c0c")["slug"], "color-e85c0c")

    def test_random_color_seeded_and_not_in_history(self):
        a = self.pick(random_color=True)
        self.assertEqual(a, self.pick(color="random"))
        self.assertTrue(a["slug"].startswith("color-"))
        self.st["history"].append({"slug": a["slug"], "bg": a["hex"]["bg"], "accent": a["hex"]["accent"]})
        b = self.pick(random_color=True, seed=1)
        self.assertNotEqual(a["slug"], b["slug"])

    def test_config_and_flag_source(self):
        cfg = w.Config(); cfg.source = "color"
        self.assertTrue(self.pick(cfg)["slug"].startswith("color-"))
        self.assertIsNotNone(self.pick(cfg, source="wada")["combo"])    # flag beats config
        self.assertIsNotNone(self.pick(cfg, combo=166)["combo"])        # --combo pins wada

    def test_mixed_yields_both(self):
        cfg = w.Config(); cfg.source = "mixed"
        kinds = {self.pick(cfg, seed=s)["combo"] is None for s in range(12)}
        self.assertEqual(kinds, {True, False})

    def test_bad_hex_exits(self):
        with self.assertRaises(SystemExit):
            self.pick(color="nonsense")

    def test_config_source_validated(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"
            p.write_text('source = "color"\n')
            self.assertEqual(w.load_config(p).source, "color")
            p.write_text('source = "pastel"\n')
            with self.assertRaises(SystemExit):
                w.load_config(p)
        w.load_config(Path("/nonexistent"))


class ColorCli(unittest.TestCase):
    """Whole-pipeline checks, reusing the fake-HOME harness of test_apply."""
    _A = test_apply.ApplyRevert
    setUp, tearDown, run_cli, gs = _A.setUp, _A.tearDown, _A.run_cli, _A.gs

    def test_preview_changes_nothing(self):
        out = self.run_cli("--preview", "--color", "#e85c0c")
        self.assertIn("Mordant Color E85C0C", out)
        self.assertIn("secondary", out)
        self.assertFalse((self.home / ".local/share/mordant/palettes").exists())

    def test_dry_run_changes_nothing(self):
        before = (self.home / ".config/alacritty/alacritty.toml").read_text()
        self.run_cli("--dry-run", "--color", "#2f6fe4")
        self.assertEqual((self.home / ".config/alacritty/alacritty.toml").read_text(), before)
        self.assertFalse((self.home / ".config/gtk-3.0/gtk.css").exists())

    def test_apply_save_revert(self):
        self.run_cli("--color", "#e85c0c")
        h = self.home
        self.assertIn("color-e85c0c", (h / ".config/alacritty/alacritty.toml").read_text())
        self.assertTrue((h / ".local/share/themes/Mordant-Color-E85C0C/gnome-shell/gnome-shell.css").exists())
        self.assertTrue((h / ".local/share/mordant/telegram/mordant-color-e85c0c.tdesktop-theme").exists())
        st = json.loads((h / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["current"]["slug"], "color-e85c0c")
        self.run_cli("--save", "my-orange")
        self.assertIn("my-orange", self.run_cli("--list"))
        self.run_cli("--revert")
        self.assertIn("old.toml", (h / ".config/alacritty/alacritty.toml").read_text())

    def test_random_color_flag(self):
        out = self.run_cli("--random-color", "--seed", "5", "--dry-run")
        self.assertIn("Mordant Color", out)


if __name__ == "__main__":
    unittest.main()
