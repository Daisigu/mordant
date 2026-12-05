"""--accent keeps the palette and replaces the main accent; --tone scales its chroma."""
import contextlib
import io
import json
import random
import time
import unittest
from pathlib import Path

from harness import ApplyHome
import mordant as w

ROOT = Path(__file__).resolve().parent.parent
ACCENT = "#5182c1"  # blue that already clears 3:1 on c309's bg and fg


def c309():
    meta = json.loads((ROOT / "presets/c309-violet-blue/preset.json").read_text())
    return w.palette_from_meta(meta)


class AccentOverride(unittest.TestCase):
    def setUp(self):
        self.p = c309()

    def test_accent_keeps_palette_and_rederives_dependents(self):
        out = w.apply_accent_override(self.p, accent=ACCENT)
        hx, src = out["hex"], self.p["hex"]
        self.assertEqual(hx["accent"], ACCENT)
        self.assertEqual(hx["bg"], "#181a28")
        self.assertEqual(hx["fg"], src["fg"])
        for role in ("bg0", "bg2", "bg3", "raise1", "red", "cyan", "salvia", "coral", "blue", "yellow"):
            self.assertEqual(hx[role], src[role], role)
        self.assertGreaterEqual(w.contrast(hx["accent"], hx["bg"]), 3.0)
        self.assertGreaterEqual(w.contrast(hx["fg"], hx["accent"]), 3.0)
        self.assertGreaterEqual(w.contrast(hx["fg"], hx["bg"]), 7.0)
        self.assertGreaterEqual(w.contrast(hx["accent_light"], hx["bg"]), 7.0)
        hue = w.oklch(hx["accent"])[2]
        for role in ("accent_hover", "accent_dark", "accent_dark2", "accent_light"):
            self.assertLess(w.hue_dist(w.oklch(hx[role])[2], hue), 8, role)
            self.assertNotEqual(hx[role], src[role], role)

        gtk = w.render_gtk(out, 4)
        self.assertIn("accent_bg_color %s" % hx["accent"], gtk)
        self.assertIn("accent_color %s" % hx["accent_light"], gtk)
        self.assertIn(src["bg"], gtk)
        td = w.parse_tdesktop_colors(w.render_tdesktop_colors(out))
        self.assertEqual(td["activeButtonBg"].lower(), hx["accent"])
        self.assertEqual(td["activeButtonBgOver"].lower(), hx["accent_hover"])
        self.assertEqual(td["dialogsBgActive"].lower(), hx["accent"])
        self.assertEqual(td["historyLinkInFg"].lower(), hx["accent_light"])
        self.assertEqual(td["historyLinkOutFg"].lower(), hx["accent_light"])
        self.assertEqual(td["windowBg"].lower(), src["bg"])
        editor = w.render_cursor_theme(out)
        self.assertIn('"button.background": "%s"' % hx["accent"], editor)
        self.assertIn('"textLink.foreground": "%s"' % hx["accent_light"], editor)
        shell = w.render_shell_css(out, yaru_css="stage { background-color: #222222; }\n")
        self.assertIn(hx["accent"], shell)
        self.assertIn(hx["accent_hover"], shell)
        self.assertIn(hx["accent_dark"], shell)
        ramp = {stop: colour for stop, colour in w.icon_ramp(hx)}
        self.assertEqual(ramp[0.52], hx["accent"])
        self.assertEqual(ramp[0.38], hx["accent_dark"])
        self.assertEqual(ramp[0.74], hx["accent_light"])
        ala = w.render_alacritty(out)
        selection = ala.split("[colors.selection]", 1)[1].split("[colors.", 1)[0]
        self.assertIn(hx["accent_light"], selection)
        self.assertNotIn(src["salvia"], selection)
        self.assertIn('cyan = "%s"' % src["cyan"], ala)
        self.assertIn(src["bg"], ala)
        kitty = w.render_kitty(out)
        self.assertIn("selection_background " + hx["accent_light"], kitty)
        self.assertIn("url_color " + hx["accent_light"], kitty)
        self.assertIn("color6 " + src["cyan"], kitty)
        foot = w.render_foot(out)
        self.assertIn("selection-background=" + hx["accent_light"].lstrip("#"), foot)
        gnome = dict(w.gnome_terminal_settings(out))
        self.assertEqual(gnome["highlight-background-color"], "'%s'" % hx["accent_light"])

    def test_color_palette_keeps_secondary_and_surfaces(self):
        base = w.derive_color_palette("#e85c0c")
        out = w.apply_accent_override(base, accent=ACCENT)
        self.assertEqual(out["hex"]["bg"], base["hex"]["bg"])
        self.assertEqual(out["hex"]["secondary"], base["hex"]["secondary"])
        self.assertEqual(out["hex"]["tertiary"], base["hex"]["tertiary"])
        self.assertEqual(out["hex"]["red"], base["hex"]["red"])
        self.assertNotEqual(out["hex"]["accent"], base["hex"]["accent"])
        self.assertLess(w.hue_dist(w.oklch(out["hex"]["accent"])[2], w.oklch(ACCENT)[2]), 8)

    def test_bright_accent_nudges_lightness_and_prints(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = w.apply_accent_override(self.p, accent="#fff6e8")
        text = buf.getvalue()
        self.assertIn("adjusted accent", text)
        self.assertIn("#fff6e8", text)
        self.assertIn(out["hex"]["accent"], text)
        self.assertNotEqual(out["hex"]["accent"], "#fff6e8")
        self.assertGreaterEqual(w.contrast(out["hex"]["accent"], out["hex"]["bg"]), 3.0)
        self.assertGreaterEqual(w.contrast(out["hex"]["fg"], out["hex"]["accent"]), 3.0)
        self.assertGreaterEqual(w.contrast(out["hex"]["fg"], out["hex"]["bg"]), 7.0)
        self.assertGreaterEqual(w.contrast(out["hex"]["accent_light"], out["hex"]["bg"]), 7.0)
        self.assertEqual(out["hex"]["bg"], self.p["hex"]["bg"])
        self.assertEqual(out["hex"]["fg"], self.p["hex"]["fg"])
        self.assertLess(w.hue_dist(w.oklch(out["hex"]["accent"])[2], w.oklch("#fff6e8")[2]), 8)

    def test_tone_softens_chroma_without_changing_hue(self):
        ds = w.deep_slate_palette()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = w.apply_accent_override(ds, tone=-40)
        src, hx = ds["hex"], out["hex"]
        self.assertEqual(hx["bg"], src["bg"])
        self.assertEqual(hx["fg"], src["fg"])
        self.assertEqual(hx["cyan"], "#099197")
        self.assertEqual(hx["red"], src["red"])
        self.assertNotEqual(hx["accent"], src["accent"])
        before, after = w.oklch(src["accent"]), w.oklch(hx["accent"])
        self.assertLess(w.hue_dist(before[2], after[2]), 2)
        self.assertLess(after[1], before[1] * 0.75)
        self.assertGreater(after[1], before[1] * 0.45)
        self.assertAlmostEqual(after[0], before[0], delta=0.03)
        self.assertNotRegex(buf.getvalue(), r"adjusted accent #")
        self.assertGreaterEqual(w.contrast(hx["accent"], hx["bg"]), 3.0)
        self.assertGreaterEqual(w.contrast(hx["fg"], hx["accent"]), 3.0)
        self.assertGreaterEqual(w.contrast(hx["fg"], hx["bg"]), 7.0)
        self.assertGreaterEqual(w.contrast(hx["accent_light"], hx["bg"]), 7.0)
        for role in ("accent_hover", "accent_dark", "accent_light"):
            self.assertLess(w.hue_dist(w.oklch(hx[role])[2], after[2]), 8, role)
        ala = w.render_alacritty(out)
        self.assertIn('cyan = "%s"' % src["cyan"], ala)
        self.assertIn(hx["accent_light"], ala.split("[colors.selection]", 1)[1].split("[colors.", 1)[0])

    def test_tone_and_accent_compose_and_slug_does_not_stack(self):
        tinted = w.apply_accent_override(self.p, accent=ACCENT)
        self.assertEqual(tinted["slug"], "c309-violet-blue-a5182c1")
        both = w.apply_accent_override(self.p, accent=ACCENT, tone=-40)
        self.assertLess(w.oklch(both["hex"]["accent"])[1], w.oklch(tinted["hex"]["accent"])[1])
        self.assertLess(w.hue_dist(w.oklch(both["hex"]["accent"])[2], w.oklch(ACCENT)[2]), 3)
        self.assertEqual(both["hex"]["bg"], "#181a28")
        self.assertIn("-tm40", both["slug"])
        self.assertTrue(both["slug"].startswith("c309-violet-blue-a"))
        self.assertEqual(both["slug"].count("tm40"), 1)
        again = w.apply_accent_override(both, tone=-40)
        self.assertTrue(again["slug"].startswith("c309-violet-blue-"))
        self.assertEqual(again["slug"].count("tm40"), 1)
        self.assertNotIn("a5182c1-a", again["slug"])
        self.assertLess(w.hue_dist(w.oklch(again["hex"]["accent"])[2], w.oklch(both["hex"]["accent"])[2]), 2)

    def test_tone_zero_is_noop_and_range_is_enforced(self):
        same = w.apply_accent_override(self.p, tone=0)
        self.assertEqual(same["hex"], self.p["hex"])
        self.assertEqual(same["slug"], self.p["slug"])
        for bad in (-101, 100.1, float("nan")):
            with self.assertRaises(ValueError):
                w.apply_accent_override(self.p, tone=bad)
        with self.assertRaises(ValueError):
            w.apply_accent_override(self.p, accent="nope")

    def test_help_documents_flags(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(buf):
            w.parse_args(["--help"])
        help_text = buf.getvalue()
        self.assertIn("--accent", help_text)
        self.assertIn("--tone", help_text)
        self.assertIn("-100", help_text)
        self.assertIn("3:1", help_text)
        self.assertIn("7:1", help_text)


class AccentCli(ApplyHome):
    def test_preview_and_dry_run_change_nothing(self):
        out = self.run_cli("--preview", "--preset", "c309-violet-blue", "--accent", ACCENT)
        self.assertIn("#181a28", out)
        self.assertIn(ACCENT, out)
        self.assertNotIn("adjusted accent", out)
        home = self.home
        gtk = home / ".config/gtk-4.0/gtk.css"
        self.assertFalse((home / ".local/share/mordant/palettes").exists())
        self.assertEqual(gtk.read_text(), "/* old4 */")
        before = (home / ".config/alacritty/alacritty.toml").read_text()
        self.run_cli("--dry-run", "--preset", "c309-violet-blue", "--accent", ACCENT, "--only", "gtk")
        self.assertEqual((home / ".config/alacritty/alacritty.toml").read_text(), before)
        self.assertEqual(gtk.read_text(), "/* old4 */")
        self.assertFalse((home / ".local/share/mordant/state.json").exists())

    def test_nudge_is_printed_on_preview(self):
        out = self.run_cli("--preview", "--preset", "c309-violet-blue", "--accent", "#fff6e8")
        self.assertIn("adjusted accent", out)
        self.assertIn("#fff6e8", out)
        self.assertIn("#181a28", out)
        self.assertFalse((self.home / ".local/share/mordant/palettes").exists())

    def test_only_history_current_and_revert(self):
        self.run_cli("--preset", "c309-violet-blue", "--only", "gtk,accent")
        gtk = self.home / ".config/gtk-4.0/gtk.css"
        ala = self.home / ".config/alacritty/alacritty.toml"
        original_ala = ala.read_text()
        self.assertIn("#e85c0c", gtk.read_text())
        time.sleep(1.1)  # backup dirs are named by the second
        self.run_cli("--current", "--accent", ACCENT, "--only", "gtk,accent", "--skip", "telegram")
        themed = gtk.read_text()
        self.assertIn(ACCENT, themed)
        self.assertNotIn("#e85c0c", themed)
        self.assertEqual(ala.read_text(), original_ala)
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["current"]["bg"], "#181a28")
        self.assertEqual(st["current"]["accent"], ACCENT)
        self.assertTrue(st["current"]["slug"].startswith("c309-violet-blue-a5182c1"))
        history = len(st["history"])
        time.sleep(1.1)
        self.run_cli("--current", "--only", "gtk")
        self.assertIn(ACCENT, gtk.read_text())
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(len(st["history"]), history)
        self.assertEqual(st["current"]["accent"], ACCENT)
        self.run_cli("--revert")  # undoes the plain --current reapply; the accent override stays
        self.assertIn(ACCENT, gtk.read_text())
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["current"]["accent"], ACCENT)
        self.assertEqual(len(st["history"]), history)
        self.run_cli("--revert")  # undoes the accent override
        self.assertIn("#e85c0c", gtk.read_text())
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["current"]["accent"], "#e85c0c")
        self.assertEqual(st["current"]["slug"], "c309-violet-blue")

    def test_tone_save_records_calmer_accent(self):
        out = self.run_cli("--preset", "c309-violet-blue", "--tone", "-40", "--skip", "telegram", "--save", "calm")
        self.assertIn("calm", out)
        saved = json.loads((w.data_dir() / "presets/calm/preset.json").read_text())
        self.assertEqual(saved["hex"]["bg"], "#181a28")
        self.assertEqual(saved["hex"]["fg"], "#ffefae")
        self.assertEqual(saved["hex"]["cyan"], "#099197")
        self.assertNotEqual(saved["hex"]["accent"], "#e85c0c")
        before, after = w.oklch("#e85c0c"), w.oklch(saved["hex"]["accent"])
        self.assertLess(w.hue_dist(before[2], after[2]), 3)
        self.assertLess(after[1], before[1])
        self.assertFalse((self.home / ".local/share/mordant/telegram").exists())
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["current"]["bg"], "#181a28")
        self.assertEqual(st["current"]["accent"], saved["hex"]["accent"])

    def test_combo_preview_keeps_derived_background(self):
        colors = w.load_colors()
        combos = w.build_combos(colors)
        base = w.derive_palette(309, combos[309], colors, random.Random(1).randrange(1 << 31))
        out = self.run_cli("--preview", "--combo", "309", "--seed", "1", "--accent", ACCENT)
        self.assertIn(base["hex"]["bg"], out)
        self.assertIn(ACCENT, out)
        self.assertFalse((self.home / ".local/share/mordant/palettes").exists())

    def test_rejects_bad_input_and_missing_palette(self):
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as missing:
                w.main(["--preview", "--accent", ACCENT])
            self.assertIn("palette", str(missing.exception).lower())
            with self.assertRaises(SystemExit):
                w.main(["--preview", "--preset", "c309-violet-blue", "--accent", "nope"])
            with self.assertRaises(SystemExit):
                w.main(["--preview", "--preset", "c309-violet-blue", "--tone", "140"])


if __name__ == "__main__":
    unittest.main()
