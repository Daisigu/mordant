"""Telegram Desktop .tdesktop-theme."""
from __future__ import annotations

import io
import json
import re
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path

from . import branding as B
from . import detect as D
from .color import chroma, hsl, hue_dist, lab
from .config import get_config
from .paths import SCRIPT_DIR, log

# ----------------------------------------------------------- telegram theme
TD_COLOR = re.compile(r"^([A-Za-z0-9_]+)\s*:\s*([^;]+);", re.M)
# Official night.tdesktop-theme reference colours (used only to classify tokens).
_NIGHT_BG, _NIGHT_FG, _NIGHT_ACCENT = "#17212b", "#f5f5f5", "#5288c1"

# Keys whose value should be a specific palette role (overrides hex remapping).
TELEGRAM_KEY_ROLE = {
    "windowBg": "bg", "windowFg": "fg", "windowFgOver": "fg",
    "windowBoldFg": "fg", "windowBoldFgOver": "fg",
    "windowBgActive": "accent", "windowFgActive": "fg",
    "windowActiveTextFg": "accent_light", "windowShadowFgFallback": "bg",
    "activeButtonBg": "accent", "activeButtonBgOver": "accent_hover",
    "activeButtonBgRipple": "accent_dark", "activeButtonFg": "fg",
    "activeButtonFgOver": "fg", "activeButtonSecondaryFg": "accent_light",
    "activeLineFg": "accent_light", "activeLineFgError": "red",
    "lightButtonBg": "bg", "lightButtonFg": "accent_light",
    "attentionButtonFg": "red", "attentionButtonFgOver": "coral",
    "menuBg": "bg", "menuBgOver": "raise1", "menuBgRipple": "bg3",
    "menuIconFg": "plum", "menuIconFgOver": "fg",
    "titleBg": "bg2", "titleBgActive": "bg2", "titleFg": "fg", "titleFgActive": "fg",
    "boxBg": "bg", "boxTextFg": "fg", "boxTitleFg": "fg", "boxSearchBg": "bg3",
    "dialogsBg": "bg", "dialogsBgOver": "bg3", "dialogsBgActive": "accent",
    "dialogsNameFg": "fg", "dialogsNameFgOver": "fg", "dialogsNameFgActive": "fg",
    "dialogsTextFg": "mineral", "dialogsTextFgOver": "mineral", "dialogsTextFgActive": "fg",
    "dialogsDateFg": "plum", "dialogsUnreadBg": "accent", "dialogsUnreadFg": "fg",
    "dialogsOnlineBadgeFg": "accent_light",
    "topBarBg": "bg2", "emojiPanBg": "bg", "emojiPanHeaderBg": "bg2",
    "msgInBg": "bg3", "msgInBgSelected": "raise2",
    "msgOutBg": "raise2", "msgOutBgSelected": "slate",
    "historyTextInFg": "fg", "historyTextOutFg": "fg",
    "historyTextInFgSelected": "fg", "historyTextOutFgSelected": "fg",
    "historyLinkInFg": "accent_light", "historyLinkOutFg": "accent_light",
    "historyComposeAreaBg": "bg2", "historyComposeAreaFg": "fg",
    "historyComposeIconFg": "plum", "historySendIconFg": "accent_light",
    "historyReplyBg": "bg2", "historyPinnedBg": "bg2",
    "sideBarBg": "bg2", "sideBarBgActive": "raise1", "sideBarBgRipple": "bg3",
    "sideBarTextFg": "fg", "sideBarTextFgActive": "fg",
    "sideBarIconFg": "plum", "sideBarIconFgActive": "accent_light",
    "sideBarBadgeBg": "accent",
    "mainMenuBg": "bg", "mainMenuCoverBg": "bg2", "mainMenuCoverFg": "fg",
    "filterInputInactiveBg": "bg3", "filterInputActiveBg": "bg3",
    "msgInServiceFg": "accent_light", "msgOutServiceFg": "fg",
    "msgInDateFg": "plum", "msgOutDateFg": "plum",
    "msgServiceBg": "raise1", "msgServiceFg": "fg",
    "historyToDownBg": "raise1", "searchedBarBg": "bg3",
    "contactsBg": "bg", "contactsBgOver": "bg3", "contactsNameFg": "fg",
    "introBg": "bg", "layerBg": "bg", "notificationBg": "bg2",
}


def parse_tdesktop_colors(text):
    return {m.group(1): m.group(2).strip() for m in TD_COLOR.finditer(text)}


def _night_role(hexv):
    """Classify an official night-theme colour into a palette role."""
    base = hexv[:7]
    L = lab(base)[0]
    hh, _, _ = hsl(base)
    c = chroma(base)
    if L < 6 and c < 8:
        return "black"
    if L >= 85 or (c < 12 and L >= 80):
        return "fg"
    if hue_dist(hh, 0) <= 20 and c > 25:
        return "coral" if L > 55 else "red"
    if hue_dist(hh, 130) <= 40 and c > 20:
        return "cobalt" if L > 55 else "green"
    if hue_dist(hh, 46) <= 25 and c > 20:
        return "cursor" if L > 65 else "yellow"
    if hue_dist(hh, 308) <= 35 and c > 20:
        return "laelia" if L > 55 else "magenta"
    if hue_dist(hh, 200) <= 55 and c > 16:
        if L >= 65:
            return "accent_light"
        if L >= 45:
            return "accent_hover"
        if L >= 32:
            return "accent"
        return "accent_dark"
    ramp = ((8, "bg0"), (11, "bg2"), (14, "bg"), (18, "bg3"), (23, "raise1"),
            (29, "raise2"), (36, "slate"), (48, "plum"), (62, "mineral"),
            (74, "white"), (86, "fg2"), (101, "fg"))
    for lim, role in ramp:
        if L < lim:
            return role
    return "fg"


def _bubble_shadow(name):
    """True for the thin strip Telegram draws under a message bubble.

    That includes msgInShadow / msgOutShadow, their Selected variants, and any
    other msg*Shadow key. Other shadows (window, title, scroll button) are not
    the gap between grouped bubbles.
    """
    return name.startswith("msg") and "Shadow" in name


def render_tdesktop_colors(p):
    keys = json.loads((SCRIPT_DIR / "templates/tdesktop-keys.json").read_text())
    hx = dict(p["hex"])
    hx["black"] = "#000000"
    # The strip is a few pixels of a different colour under each bubble. Painting
    # it the bubble colour hides it, but grouped messages then share one fill and
    # the gap disappears. The chat background (the plain bg, same as windowBg and
    # the theme's background image) keeps the strip invisible and puts the gap back.
    chat_bg = hx["bg"]
    lines = ["// Wada theme: %s" % p.get("label", p.get("slug", ""))]
    for k in keys:
        name = k["name"]
        if _bubble_shadow(name):
            lines.append("%s: %s;" % (name, chat_bg))
        elif name in TELEGRAM_KEY_ROLE:
            lines.append("%s: %s;" % (name, hx[TELEGRAM_KEY_ROLE[name]]))
        elif "alias" in k:
            lines.append("%s: %s;" % (name, k["alias"]))
        else:
            lines.append("%s: %s;" % (name, hx[k["role"]]))
    return "\n".join(lines) + "\n"


def telegram_background_bytes(p, wallpaper=None, size=(1920, 1280)):
    """Return (filename, bytes): a plain chat background in the theme's bg colour."""
    h = p["hex"]["bg"].lstrip("#")
    rgb = bytes(int(h[i:i + 2], 16) for i in (0, 2, 4))
    w = ht = 64
    raw = b"".join(b"\x00" + rgb * w for _ in range(ht))

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, ht, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return "background.png", png


def render_telegram_theme(p, dest, wallpaper=None, size=(1920, 1280)):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    colors = render_tdesktop_colors(p)
    bg_name, bg_bytes = telegram_background_bytes(p, wallpaper, size)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("colors.tdesktop-theme", colors)
        z.writestr(bg_name, bg_bytes)
    dest.write_bytes(buf.getvalue())
    return dest


def palette_from_meta(meta):
    return {"slug": meta["slug"], "label": meta.get("label", "%s %s" % (B.LABEL_PREFIX, meta["slug"])),
            "hex": meta["hex"], "seed": meta.get("seed", 0), "names": meta.get("names", {}),
            "combo": meta.get("combo"), "combo_names": meta.get("combo_names", []),
            "shell_dir": meta.get("shell_dir", B.SHELL_PREFIX + meta["slug"])}


def detect_telegram():
    """Path of the Telegram Desktop binary (flatpak: Path('flatpak:<app>')), or None."""
    item = D.detect_telegram_item(get_config())
    return Path(item.data["path"]) if item.data.get("path") else None


def telegram_open_cmd(theme_path):
    item = D.detect_telegram_item(get_config())
    exe = item.data.get("path")
    if not exe:
        return ["xdg-open", str(theme_path)]
    if exe.startswith("flatpak:"):
        return ["flatpak", "run", exe.split(":", 1)[1], "--", str(theme_path)]
    return [exe, "--", str(theme_path)]


def open_telegram_theme(theme_path):
    cmd = telegram_open_cmd(theme_path)
    if cmd[0] == "xdg-open":
        log("  no Telegram client on PATH; opening via xdg-open: %s" % theme_path)
    else:
        log("  open Telegram: " + " ".join(cmd))
    gui = False
    try:
        with open(cmd[0], "rb") as f:
            gui = f.read(4) == b"\x7fELF"
    except OSError:
        gui = cmd[0] in ("xdg-open", "flatpak")
    if gui:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    else:
        subprocess.run(cmd, timeout=10, capture_output=True)
    return cmd
