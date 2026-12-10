import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w


class Settings(unittest.TestCase):
    def test_replace_existing_keeps_other_keys_and_comments(self):
        t = '{\n  // c\n  "a": 1,\n  "workbench.colorTheme": "Old",\n  "b": [1,2]\n}\n'
        r = w.set_json_string(t, "workbench.colorTheme", "New X")
        self.assertIn('"workbench.colorTheme": "New X"', r)
        self.assertIn("// c", r)
        self.assertIn('"b": [1,2]', r)

    def test_insert_missing_key(self):
        r = w.set_json_string('{\n  "a": 1\n}', "k", "v")
        self.assertEqual(json.loads(r), {"a": 1, "k": "v"})

    def test_insert_into_empty_object(self):
        self.assertEqual(json.loads(w.set_json_string("{}", "k", "v")), {"k": "v"})
        self.assertEqual(json.loads(w.set_json_string("", "k", "v")), {"k": "v"})

    def test_alacritty_import_replaced(self):
        t = '[general]\nimport = ["~/.config/alacritty/themes/mordant-deep-slate.toml"]\n\n[window]\nopacity = 0.9\n'
        r = w.set_alacritty_import(t, "~/.config/alacritty/themes/mordant-x.toml")
        self.assertIn('import = ["~/.config/alacritty/themes/mordant-x.toml"]', r)
        self.assertNotIn("deep-slate", r)
        self.assertIn("opacity = 0.9", r)

    def test_alacritty_import_added(self):
        r = w.set_alacritty_import("[window]\nopacity = 1\n", "~/t/x.toml")
        self.assertTrue(r.startswith('[general]\nimport = ["~/t/x.toml"]'))
        r = w.set_alacritty_import("[general]\nlive_config_reload = true\n", "~/t/x.toml")
        self.assertIn('import = ["~/t/x.toml"]', r)


class ColorMath(unittest.TestCase):
    def test_contrast_extremes(self):
        self.assertAlmostEqual(w.contrast("#000000", "#ffffff"), 21, places=3)
        self.assertAlmostEqual(w.contrast("#777777", "#777777"), 1, places=3)

    def test_gnome_accent_nearest(self):
        self.assertEqual(w.nearest_accent_name("#099197"), "teal")
        self.assertEqual(w.nearest_accent_name("#da525d"), "red")
        self.assertEqual(w.nearest_accent_name("#e2b540"), "yellow")


class Palettes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.colors = w.load_colors()
        cls.combos = w.build_combos(cls.colors)

    def test_all_combos_give_valid_palettes(self):
        for n, cols in self.combos.items():
            for seed in (1, 2):
                p = w.derive_palette(n, cols, self.colors, seed)
                self.assertEqual(w.validate_palette(p), [], "combo %d seed %d" % (n, seed))
                self.assertEqual(set(p["hex"]), set(w.ROLES))

    def test_same_seed_same_palette(self):
        a = w.derive_palette(10, self.combos[10], self.colors, 5)
        b = w.derive_palette(10, self.combos[10], self.colors, 5)
        self.assertEqual(a["hex"], b["hex"])

    def test_348_combos(self):
        self.assertEqual(len(self.combos), 348)

    def test_similarity_guard(self):
        p = w.derive_palette(166, self.combos[166], self.colors, 1)
        hist = [{"slug": "x", "bg": p["hex"]["bg"], "accent": "#000000"}]
        self.assertTrue(w.too_similar(p, hist))
        self.assertIsNone(w.too_similar(p, [{"slug": "y", "bg": "#4a1a1a", "accent": "#0000ff"}]))

    def test_wallpaper_layout_varies_by_seed(self):
        p = w.deep_slate_palette()
        a, b = w.wallpaper_layout(p, 1, (3120, 2080)), w.wallpaper_layout(p, 2, (3120, 2080))
        self.assertNotEqual(a, b)
        self.assertEqual(a, w.wallpaper_layout(p, 1, (3120, 2080)))
        for x0, y0, x1, y1, _ in a:
            self.assertTrue(0 <= x0 < x1 <= 3120 and 0 <= y0 < y1 <= 2080)

    def test_wallpaper_portrait_orientation(self):
        """Portrait wallpapers (height > width) should use wide capsules spanning most of width."""
        p = w.deep_slate_palette()
        caps = w.wallpaper_layout(p, 1, (1080, 2340))
        self.assertTrue(len(caps) > 0)
        for x0, y0, x1, y1, _ in caps:
            self.assertTrue(0 <= x0 < x1 <= 1080, f"x coords {x0}, {x1} outside portrait width 1080")
            self.assertTrue(0 <= y0 < y1 <= 2340, f"y coords {y0}, {y1} outside portrait height 2340")
            width = x1 - x0
            # Capsules should be wide (spanning most of screen width)
            self.assertGreater(width, 1080 * 0.5, "portrait capsules should span at least 50% of width")
    
    def test_wallpaper_portrait_uses_fewer_wider_capsules(self):
        """Portrait should use 4-5 pill-shaped capsules spanning 75-90% width."""
        p = w.deep_slate_palette()
        caps = w.wallpaper_layout(p, 1, (1080, 2340))
        self.assertIn(len(caps), [4, 5], f"portrait should have 4-5 capsules, got {len(caps)}")
        
        # All capsules must share identical x coordinates (perfectly centered)
        x0_values = set(cap[0] for cap in caps)
        x1_values = set(cap[2] for cap in caps)
        self.assertEqual(len(x0_values), 1, f"all capsules must have same x0, got {x0_values}")
        self.assertEqual(len(x1_values), 1, f"all capsules must have same x1, got {x1_values}")
        
        for x0, y0, x1, y1, _ in caps:
            width = x1 - x0
            height = y1 - y0
            # Capsules should span roughly 75-90% of screen width (1080px)
            self.assertGreater(width, 1080 * 0.70, f"capsule width {width} too narrow")
            self.assertLess(width, 1080 * 0.95, f"capsule width {width} too wide")
            # Pill shape: height should be 1/4 to 1/3 of width
            aspect = height / width
            self.assertGreater(aspect, 0.20, f"capsule too flat: height/width={aspect:.2f}")
            self.assertLess(aspect, 0.40, f"capsule too tall: height/width={aspect:.2f}")
            # Fully inside screen with margins
            self.assertGreater(x0, 0, f"capsule left edge {x0} outside screen")
            self.assertLess(x1, 1080, f"capsule right edge {x1} outside screen")
            self.assertGreater(y0, 0, f"capsule top edge {y0} outside screen")
            self.assertLess(y1, 2340, f"capsule bottom edge {y1} outside screen")
        
        # Verify centered
        x0 = caps[0][0]
        x1 = caps[0][2]
        center_x = (x0 + x1) / 2
        screen_center = 1080 / 2
        self.assertAlmostEqual(center_x, screen_center, delta=1.0, 
                               msg=f"capsules not centered: {center_x} vs {screen_center}")

    def test_wallpaper_landscape_orientation(self):
        """Landscape wallpapers (width > height) should be mostly vertical but allow 30% horizontal."""
        p = w.deep_slate_palette()
        vertical_count = 0
        horizontal_count = 0
        for seed in range(1, 101):
            caps = w.wallpaper_layout(p, seed, (3120, 2080))
            self.assertTrue(len(caps) > 0)
            for x0, y0, x1, y1, _ in caps:
                self.assertTrue(0 <= x0 < x1 <= 3120)
                self.assertTrue(0 <= y0 < y1 <= 2080)
            width = caps[0][2] - caps[0][0]
            height = caps[0][3] - caps[0][1]
            if height > width:
                vertical_count += 1
            else:
                horizontal_count += 1
        self.assertGreater(vertical_count, horizontal_count, "landscape should be mostly vertical")
        self.assertGreater(horizontal_count, 0, "landscape should sometimes be horizontal")
        self.assertAlmostEqual(horizontal_count / 100, 0.3, delta=0.15)
    
    def test_wallpaper_landscape_seed_determinism(self):
        """Same seed produces identical landscape layout."""
        p = w.deep_slate_palette()
        a = w.wallpaper_layout(p, 42, (3120, 2080))
        b = w.wallpaper_layout(p, 42, (3120, 2080))
        self.assertEqual(a, b, "same seed must produce identical layout")


if __name__ == "__main__":
    unittest.main()
