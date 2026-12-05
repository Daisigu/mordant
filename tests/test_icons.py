"""Opt-in icons target: SVG/PNG tinting, generated theme layout, apply/revert."""
import base64, io, json, os, re, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mordant as w
import test_apply

PAL = w.derive_color_palette("#e85c0c")["hex"]

def rounded_png(size=32, rgb=(40, 120, 220), shadow=True):
    """Opaque rounded square on a transparent canvas, optional semi-transparent shadow."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    m = size // 8
    if shadow:
        draw.rounded_rectangle((m + 2, m + 2, size - m + 2, size - m + 2), radius=size // 5, fill=(0, 0, 0, 80))
    draw.rounded_rectangle((m, m, size - m, size - m), radius=size // 5, fill=rgb + (255,))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()




def png_b64(color=(40, 120, 220, 255)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (8, 8), color).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class Tint(unittest.TestCase):
    def test_lut_is_monotonic_and_hits_palette_ends(self):
        lut = w.icon_lut(PAL)
        self.assertEqual(len(lut), 256)
        self.assertEqual(w.rgb2hex(lut[0]), PAL["raise1"])
        self.assertEqual(w.rgb2hex(lut[255]), PAL["fg"])
        lum = [w._luma(*c) for c in lut]
        self.assertEqual(lum, sorted(lum))

    def test_svg_colours_replaced_ids_and_alpha_kept(self):
        lut = w.icon_lut(PAL)
        src = ('<svg><defs><linearGradient id="abc"><stop stop-color="#60c0f0" offset="0"/>'
               '<stop stop-color="#fff" stop-opacity=".5" offset="1"/></linearGradient></defs>'
               '<path fill="url(#abc)" stroke="white" style="fill:rgb(10,20,30);stop-color:#000000cc"/>'
               '<use xlink:href="#bad"/><path fill="red"/></svg>')
        out = w.tint_svg_text(src, lut)
        self.assertIn("url(#abc)", out)
        self.assertIn('id="abc"', out)
        self.assertIn('href="#bad"', out)
        self.assertNotIn("#60c0f0", out)
        self.assertNotIn("white", out)
        self.assertNotIn('"red"', out)
        self.assertIn('stop-opacity=".5"', out)
        self.assertRegex(out, r"stop-color:#[0-9a-f]{6}cc")           # 8-digit hex keeps its alpha
        self.assertRegex(out, r"fill:rgb\(\d+,\d+,\d+\)")
        palette = {PAL[k] for k in PAL} | {w.rgb2hex(c) for c in lut}
        for h in re.findall(r"#[0-9a-f]{6}", out):
            self.assertIn(h, palette)

    def test_light_maps_to_fg_dark_to_shadow(self):
        lut = w.icon_lut(PAL)
        self.assertIn(PAL["fg"], w.tint_svg_text('<path fill="#ffffff"/>', lut))
        self.assertIn(PAL["raise1"], w.tint_svg_text('<path fill="#000"/>', lut))

    def test_embedded_png_tinted(self):
        lut = w.icon_lut(PAL)
        svg = '<svg><image xlink:href="data:image/png;base64,%s"/></svg>' % png_b64()
        out = w.tint_svg_text(svg, lut, lambda raw: w.tint_png_bytes(raw, lut))
        from PIL import Image
        data = base64.b64decode(re.search(r"base64,([^\"]+)", out).group(1))
        px = Image.open(io.BytesIO(data)).convert("RGBA").getpixel((2, 2))
        self.assertEqual(px[3], 255)
        self.assertNotEqual(px[:3], (40, 120, 220))
        self.assertIn(w.rgb2hex(px[:3]), {w.rgb2hex(c) for c in lut})


class Fixture:
    def make_base(self, root, name="Base"):
        t = Path(root) / name
        for d in ("places/scalable", "apps/scalable", "apps/symbolic", "actions/16", "status/22"):
            (t / d).mkdir(parents=True)
        (t / "index.theme").write_text(
            "[Icon Theme]\nName=%s\nComment=x\nInherits=hicolor,breeze\nDirectories=places/scalable,apps/scalable,apps/symbolic\n\n"
            "[places/scalable]\nSize=64\nContext=Places\nType=Scalable\n\n[apps/scalable]\nSize=64\nContext=Applications\nType=Scalable\n" % name)
        (t / "places/scalable/folder.svg").write_text(
            '<svg><linearGradient id="g"><stop stop-color="#60c0f0"/></linearGradient><path fill="url(#g)" stroke="white"/></svg>')
        (t / "apps/scalable/app.svg").write_text('<svg><image xlink:href="data:image/png;base64,%s"/></svg>' % png_b64())
        (t / "apps/scalable/alias.svg").symlink_to("app.svg")
        (t / "apps/symbolic/app-symbolic.svg").write_text('<svg><path fill="#bebebe"/></svg>')
        (t / "actions/16/edit-symbolic.svg").write_text('<svg><path fill="#bebebe"/></svg>')
        (t / "apps@2x").symlink_to("apps")
        return t


class Generate(Fixture, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = {k: os.environ.get(k) for k in ("HOME", "XDG_DATA_HOME", "XDG_DATA_DIRS")}
        os.environ["HOME"] = self.tmp.name
        os.environ["MORDANT_TEST"] = "1"
        os.environ["TMPDIR"] = self.tmp.name
        share = Path(self.tmp.name) / ".local/share"
        os.environ["XDG_DATA_HOME"] = str(share)
        os.environ["XDG_DATA_DIRS"] = str(Path(self.tmp.name) / "usr/share")
        self._extra = w.EXTRA_DATA_DIRS
        w.EXTRA_DATA_DIRS = ()
        self.icons = share / "icons"
        self.base = self.make_base(self.icons)
        (self.icons / "hicolor/128x128/apps").mkdir(parents=True)
        (self.icons / "hicolor/128x128/apps/grok-bot.png").write_bytes(b"mine")

    def tearDown(self):
        w.EXTRA_DATA_DIRS = self._extra
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_generated_layout(self):
        name, dest, status = w.generate_icon_theme(PAL, "color-e85c0c", "Base")
        self.assertEqual((name, status), ("Mordant-Icons-color-e85c0c", "generated"))
        self.assertEqual(dest, self.icons / name)
        idx = (dest / "index.theme").read_text()
        self.assertIn("Inherits=Base,hicolor", idx)
        self.assertEqual(idx.count("Inherits="), 1)
        self.assertIn("[places/scalable]", idx)
        folder = (dest / "places/scalable/folder.svg").read_text()
        self.assertIn("url(#g)", folder)
        self.assertNotIn("#60c0f0", folder)
        self.assertTrue((dest / "apps/scalable/app.svg").exists())
        self.assertEqual(os.readlink(dest / "apps/scalable/alias.svg"), "app.svg")
        self.assertEqual(os.readlink(dest / "apps@2x"), "apps")
        # symbolic icons and user overrides are never shadowed
        self.assertFalse((dest / "apps/symbolic").exists())
        self.assertFalse((dest / "actions").exists() and any((dest / "actions").rglob("*.svg")))
        self.assertFalse(list(dest.rglob("grok-bot*")))
        self.assertEqual((self.icons / "hicolor/128x128/apps/grok-bot.png").read_bytes(), b"mine")

    def test_cached_dry_and_missing_base(self):
        n, d, st = w.generate_icon_theme(PAL, "x", "Base", dry=True)
        self.assertEqual(st, "would-generate")
        self.assertFalse(d.exists())
        w.generate_icon_theme(PAL, "x", "Base")
        self.assertEqual(w.generate_icon_theme(PAL, "x", "Base")[2], "cached")
        other = dict(PAL, accent="#123456")
        self.assertEqual(w.generate_icon_theme(other, "x", "Base")[2], "generated")
        with self.assertRaises(FileNotFoundError):
            w.generate_icon_theme(PAL, "x", "NoSuchTheme")

    def test_prune_keeps_newest_and_protected(self):
        names = []
        for i in range(6):
            n, d, _ = w.generate_icon_theme(PAL, "p%d" % i, "Base")
            os.utime(d, (1000 + i, 1000 + i))
            names.append(n)
        w.prune_icon_themes({names[0]}, limit=2)
        left = sorted(p.name for p in self.icons.glob("Mordant-Icons-*"))
        self.assertEqual(left, sorted([names[0], names[4], names[5]]))

    def test_base_resolution(self):
        cfg = w.Config()
        self.assertEqual(w.current_icon_base("'WhiteSur'", {}, cfg), "WhiteSur")
        self.assertEqual(w.current_icon_base("'Mordant-Icons-x'", {"icons": {"base": "WhiteSur"}}, cfg), "WhiteSur")
        cfg.icons_base = "Papirus-Dark"
        self.assertEqual(w.current_icon_base("'WhiteSur'", {}, cfg), "Papirus-Dark")



    def test_fallback_hicolor_and_pixmaps(self):
        apps = Path(self.tmp.name) / ".local/share/applications"
        apps.mkdir(parents=True)
        (apps / "extra.desktop").write_text("[Desktop Entry]\nName=Extra\nIcon=extra-app\n")
        (apps / "cursor.desktop").write_text("[Desktop Entry]\nName=Cursor\nIcon=co.anysphere.cursor\n")
        (apps / "skip-me.desktop").write_text("[Desktop Entry]\nName=Abs\nIcon=/opt/abs.png\n")
        (apps / "already.desktop").write_text("[Desktop Entry]\nName=App\nIcon=app\n")  # already in Base
        user = self.icons / "hicolor"
        (user / "48x48/apps").mkdir(parents=True)
        (user / "128x128/apps").mkdir(parents=True, exist_ok=True)
        (user / "48x48/apps/extra-app.png").write_bytes(rounded_png(48))
        (user / "128x128/apps/extra-app.png").write_bytes(rounded_png(128))
        # system hicolor: same rel path should lose to the user file; a new size should be kept
        sys_hi = Path(self.tmp.name) / "usr/share/icons/hicolor"
        (sys_hi / "48x48/apps").mkdir(parents=True)
        (sys_hi / "64x64/apps").mkdir(parents=True)
        (sys_hi / "48x48/apps/extra-app.png").write_bytes(rounded_png(48, rgb=(255, 0, 0)))
        (sys_hi / "64x64/apps/extra-app.png").write_bytes(rounded_png(64))
        pix = Path(self.tmp.name) / "usr/share/pixmaps"
        pix.mkdir(parents=True)
        pix.joinpath("co.anysphere.cursor.png").write_bytes(rounded_png(96))

        name, dest, status = w.generate_icon_theme(PAL, "color-e85c0c", "Base")
        self.assertEqual(status, "generated")
        for size in (48, 64, 128):
            self.assertTrue((dest / ("%dx%d/apps/extra-app.png" % (size, size))).exists(), size)
        # user 48x48 won: not the red system file (luma of red != luma of blue, so tinted bytes differ)
        user_tinted = w.tint_png_bytes(rounded_png(48), w.icon_lut(PAL))
        self.assertEqual((dest / "48x48/apps/extra-app.png").read_bytes(), user_tinted)
        self.assertTrue((dest / "96x96/apps/co.anysphere.cursor.png").exists())
        self.assertFalse(list(dest.rglob("abs.png")))
        # Base already has app.svg: do not also plant a hicolor copy
        self.assertFalse(list((dest / "48x48").rglob("app.*")) if (dest / "48x48").exists() else [])
        idx = (dest / "index.theme").read_text()
        self.assertIn("128x128/apps", idx)
        self.assertIn("[128x128/apps]", idx)
        self.assertIn("Context=Applications", idx)
        self.assertIn("Inherits=Base,hicolor", idx)
        stamp = json.loads((dest / w.ICON_STAMP).read_text())
        self.assertGreaterEqual(stamp["fallbacks"], 4)   # 3 extra-app sizes + cursor

    def test_fallback_preserves_rounded_alpha(self):
        raw = rounded_png(64)
        from PIL import Image
        src_a = Image.open(io.BytesIO(raw)).getchannel("A")
        out = w.tint_png_bytes(raw, w.icon_lut(PAL))
        dst = Image.open(io.BytesIO(out)).convert("RGBA")
        self.assertEqual(dst.getchannel("A").tobytes(), src_a.tobytes())
        self.assertEqual(dst.getpixel((0, 0))[3], 0)
        self.assertEqual(dst.getpixel((32, 32))[3], 255)
        # the opaque centre was recoloured
        self.assertNotEqual(dst.getpixel((32, 32))[:3], (40, 120, 220))

    def test_force_regenerates_cache(self):
        w.generate_icon_theme(PAL, "x", "Base")
        self.assertEqual(w.generate_icon_theme(PAL, "x", "Base")[2], "cached")
        self.assertEqual(w.generate_icon_theme(PAL, "x", "Base", force=True)[2], "generated")

    def test_desktop_icon_parser(self):
        self.assertEqual(w.desktop_entry_icon("[Desktop Entry]\nIcon=grok-bot\n"), "grok-bot")
        self.assertEqual(w.desktop_entry_icon("[Desktop Entry]\nIcon[fr]=x\nIcon=co.anysphere.cursor\n"),
                         "co.anysphere.cursor")
        self.assertIsNone(w.desktop_entry_icon("[Desktop Action w]\nIcon=nope\n"))
        self.assertNotIn("/opt/abs.png", w.installed_desktop_icons())


class IconsCli(unittest.TestCase):
    _A = test_apply.ApplyRevert
    tearDown, run_cli, gs = _A.tearDown, _A.run_cli, _A.gs

    def setUp(self):
        self._A.setUp(self)
        self._xdg = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_DATA_DIRS")}
        os.environ["XDG_DATA_HOME"] = str(self.home / ".local/share")
        os.environ["XDG_DATA_DIRS"] = str(self.home / "usr/share")
        Fixture().make_base(self.home / ".local/share/icons", "orig")

    def tearDown(self):
        for k, v in self._xdg.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._A.tearDown(self)

    ICON = ("org.gnome.desktop.interface", "icon-theme")

    def test_not_in_plain_run_but_in_dry_run_with_flag(self):
        out = self.run_cli("--color", "#e85c0c", "--dry-run")
        self.assertNotIn("[icons]", out)
        out = self.run_cli("--color", "#e85c0c", "--dry-run", "--icons")
        self.assertIn("[icons]", out)
        self.assertIn("would-generate Mordant-Icons-color-e85c0c (base orig)", out)
        self.assertFalse(list((self.home / ".local/share/icons").glob("Mordant-Icons-*")))

    def test_config_enable_and_skip(self):
        cfg = self.home / ".config/mordant"
        cfg.mkdir(parents=True)
        (cfg / "config.toml").write_text('[icons]\nenabled = true\nbase = "orig"\n')
        self.assertIn("[icons]", self.run_cli("--color", "#e85c0c", "--dry-run"))
        self.assertNotIn("[icons]", self.run_cli("--color", "#e85c0c", "--dry-run", "--skip", "icons"))

    def test_only_icons_apply_and_revert(self):
        ala = (self.home / ".config/alacritty/alacritty.toml").read_text()
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-e85c0c'")
        self.assertTrue((self.home / ".local/share/icons/Mordant-Icons-color-e85c0c/index.theme").exists())
        self.assertEqual((self.home / ".config/alacritty/alacritty.toml").read_text(), ala)   # nothing else touched
        self.assertFalse((self.home / ".config/gtk-3.0/gtk.css").exists())
        st = json.loads((self.home / ".local/share/mordant/state.json").read_text())
        self.assertEqual(st["icons"], {"base": "orig", "theme": "Mordant-Icons-color-e85c0c"})
        self.run_cli("--revert")
        self.assertEqual(self.gs(*self.ICON), "'orig'")

    def test_recolour_again_uses_original_base(self):
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.run_cli("--color", "#2f6fe4", "--only", "icons")
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-2f6fe4'")
        idx = (self.home / ".local/share/icons/Mordant-Icons-color-2f6fe4/index.theme").read_text()
        self.assertIn("Inherits=orig,hicolor", idx)

    def test_plain_run_retints_while_icons_are_on(self):
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.run_cli("--color", "#2f6fe4", "--skip", "telegram")           # no --icons needed
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-2f6fe4'")
        self.assertTrue((self.home / ".local/share/icons/Mordant-Icons-color-2f6fe4/index.theme").exists())
        self.assertIn("Inherits=orig,hicolor",
                      (self.home / ".local/share/icons/Mordant-Icons-color-2f6fe4/index.theme").read_text())
        self.run_cli("--revert")                                            # one step back: old Wada theme
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-e85c0c'")

    def test_plain_run_skip_icons_and_icons_off_stay_untouched(self):
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.run_cli("--color", "#2f6fe4", "--skip", "telegram,icons")      # explicit opt-out
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-e85c0c'")
        self.run_cli("--icons-off")
        self.run_cli("--color", "#3fbf6a", "--skip", "telegram")            # icons are off: plain run leaves them
        self.assertEqual(self.gs(*self.ICON), "'orig'")
        self.assertFalse((self.home / ".local/share/icons/Mordant-Icons-color-3fbf6a").exists())

    def test_resolve_targets_follow_flag(self):
        ns = type("A", (), dict(only=None, skip=None, icons=False))()
        self.assertNotIn("icons", w.resolve_targets(ns, w.Config()))
        self.assertIn("icons", w.resolve_targets(ns, w.Config(), icons_follow=True))
        ns.skip = "icons"
        self.assertNotIn("icons", w.resolve_targets(ns, w.Config(), icons_follow=True))
        ns.skip, ns.only = None, "gtk"
        self.assertEqual(w.resolve_targets(ns, w.Config(), icons_follow=True), ["gtk"])

    def test_icons_off(self):
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.run_cli("--icons-off")
        self.assertEqual(self.gs(*self.ICON), "'orig'")
        self.assertIn("nothing to do", self.run_cli("--icons-off"))

    def test_icons_only_without_palette_flags_uses_current(self):
        self.run_cli("--color", "#e85c0c", "--only", "alacritty")
        out = self.run_cli("--only", "icons")
        self.assertIn("using the current palette", out)
        self.assertEqual(self.gs(*self.ICON), "'Mordant-Icons-color-e85c0c'")

    def test_save_records_icon_theme(self):
        self.run_cli("--color", "#e85c0c", "--icons", "--skip", "telegram")
        self.run_cli("--save", "orangey")
        meta = json.loads((self.home / ".local/share/mordant/presets/orangey/preset.json").read_text())
        self.assertEqual(meta["icons"]["theme"], "Mordant-Icons-color-e85c0c")
        self.assertEqual(meta["icons"]["base"], "orig")

    def test_dry_run_preset_keeps_the_preset(self):
        self.run_cli("--color", "#e85c0c", "--only", "alacritty")
        art = self.home / ".local/share/mordant/palettes/color-e85c0c"
        self.assertTrue(art.exists())
        self.run_cli("--preset", "color-e85c0c", "--dry-run")
        self.assertTrue((art / "preset.json").exists())

    def test_missing_base_skips_without_changing_anything(self):
        import shutil
        shutil.rmtree(self.home / ".local/share/icons/orig")
        out = self.run_cli("--color", "#e85c0c", "--only", "icons")
        self.assertIn("not found", out)
        self.assertFalse((self.stub / "gs_org.gnome.desktop.interface_icon-theme").exists())   # never set

    def test_cli_tints_hicolor_fallback(self):
        apps = self.home / ".local/share/applications"
        apps.mkdir(parents=True)
        (apps / "grok-bot.desktop").write_text("[Desktop Entry]\nName=Grok Bot\nIcon=grok-bot\n")
        (self.home / ".local/share/icons/hicolor/128x128/apps").mkdir(parents=True)
        (self.home / ".local/share/icons/hicolor/128x128/apps/grok-bot.png").write_bytes(rounded_png(128))
        self.run_cli("--color", "#e85c0c", "--only", "icons")
        dest = self.home / ".local/share/icons/Mordant-Icons-color-e85c0c"
        self.assertTrue((dest / "128x128/apps/grok-bot.png").exists())
        self.assertIn("128x128/apps", (dest / "index.theme").read_text())
        self.assertIn("from hicolor/pixmaps", self.run_cli("--color", "#e85c0c", "--only", "icons", "--force"))



if __name__ == "__main__":
    unittest.main()
