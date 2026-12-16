import tempfile
import unittest
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w
from harness import SHELL_CSS

SNAP = ROOT / "presets/deep-slate"


class SnapshotRender(unittest.TestCase):
    """Rendering with the Deep Slate palette must reproduce the approved files."""
    def setUp(self):
        self.p = w.deep_slate_palette()

    def test_alacritty(self):
        a = w.render_alacritty(self.p)
        self.assertEqual(a.split("\n", 1)[1], (SNAP / "alacritty.toml").read_text().split("\n", 1)[1])

    def test_gtk4(self):
        self.assertEqual(w.render_gtk(self.p, 4), (SNAP / "gtk4.css").read_text())

    def test_gtk3(self):
        self.assertEqual(w.render_gtk(self.p, 3), (SNAP / "gtk3.css").read_text())

    def test_shell_css_maps_greys_and_accents(self):
        """Yaru greys and Adwaita-like chromatic colours are mapped onto the palette."""
        base = SHELL_CSS + "\n.warning { color: #e5a50a; }\n.success { color: #33d17a; }\n"
        out = w.render_shell_css(self.p, yaru_css=base)
        self.assertIn(self.p["hex"]["fg"], out)
        self.assertIn(self.p["hex"]["bg"], out)
        # chromatic fallback should have remapped the warning/success oranges/greens
        self.assertNotIn("#e5a50a", out.lower())
        self.assertNotIn("#33d17a", out.lower())

    def test_shell_css_deep_slate_stable_on_own_snapshot(self):
        """Recolouring Deep Slate onto the approved Deep Slate CSS keeps palette tokens."""
        base = (SNAP / "shell-theme/gnome-shell/gnome-shell.css").read_text()
        new = w.render_shell_css(self.p, yaru_css=base)
        self.assertIn("#112f2c", new)
        self.assertIn("#f5ecc2", new)

    def test_shell_css_quick_toggle_menu_button_uses_palette(self):
        """GNOME Shell 51+ menu-button arrows use palette colours (not -st-accent)."""
        p = w.derive_color_palette("#483d8b")
        hx = p["hex"]
        out = w.render_shell_css(p, yaru_css=SHELL_CSS)
        # Legacy arrow selectors stay for older GNOME
        self.assertIn(".quick-toggle-arrow", out)
        # GNOME 51+ replaces .quick-toggle-arrow with .quick-toggle-menu-button
        self.assertIn(
            ".quick-toggle-has-menu .quick-toggle-menu-button { background-color: %s; color: %s; }"
            % (hx["raise1"], hx["fg"]),
            out,
        )
        self.assertIn(
            ".quick-toggle-has-menu .quick-toggle-menu-button:hover { background-color: %s; }"
            % hx["raise2"],
            out,
        )
        self.assertIn(
            ".quick-toggle-has-menu .quick-toggle-menu-button:checked { background-color: %s; color: %s; }"
            % (hx["accent_dark2"], hx["fg"]),
            out,
        )
        self.assertIn(
            ".quick-toggle-has-menu .quick-toggle-menu-button:checked:hover, "
            ".quick-toggle-has-menu .quick-toggle-menu-button:checked:active, "
            ".quick-toggle-has-menu .quick-toggle-menu-button:checked:focus "
            "{ background-color: %s; color: %s; }"
            % (hx["accent_hover"], hx["fg"]),
            out,
        )
        self.assertIn(".quick-toggle-has-menu:checked .quick-toggle-separator", out)
        # Remapped away from Deep Slate reference tokens
        self.assertNotEqual(hx["accent_dark2"], "#087c81")
        self.assertNotIn(
            ".quick-toggle-has-menu .quick-toggle-menu-button:checked { background-color: #087c81;",
            out,
        )

    def test_cursor_theme(self):
        self.assertEqual(w.render_cursor_theme(self.p),
                         (SNAP / "cursor-ext/themes/mordant-deep-slate.json").read_text())


if __name__ == "__main__":
    unittest.main()
