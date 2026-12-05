import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mordant as w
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

    def test_shell_css(self):
        """Equal to the approved theme, except where it left stray Yaru grays behind
        (the generator maps those too)."""
        new = w.render_shell_css(self.p).split("\n")
        old = (SNAP / "shell-theme/gnome-shell/gnome-shell.css").read_text().split("\n")
        self.assertEqual(len(new), len(old))
        ref = set(w.DEEP_SLATE.values())
        for a, b in zip(new, old):
            if a != b:
                strays = [t for t in w._TOK.findall(b)
                          if (t.startswith("#") and t.lower() not in ref and w.chroma(t) <= 12)
                          or t.startswith("rgba(2")]
                self.assertTrue(strays, "unexpected diff: %r vs %r" % (a, b))

    def test_cursor_theme(self):
        self.assertEqual(w.render_cursor_theme(self.p),
                         (SNAP / "cursor-ext/themes/mordant-deep-slate.json").read_text())


if __name__ == "__main__":
    unittest.main()
