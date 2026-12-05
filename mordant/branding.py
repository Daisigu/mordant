"""Every name mordant stamps onto the user's system lives here.

Renaming the project later is a change to the constants below plus the
LEGACY_* lists (so existing installs are migrated and recognised).
"""

APP_NAME = "mordant"                      # CLI name, ~/.config/<name>, ~/.local/share/<name>
APP_TAGLINE = "fixes colour on your whole GNOME desktop"
FILE_PREFIX = "mordant"                   # <prefix>-<slug>.toml, <prefix>-<slug>.tdesktop-theme, ...
SHELL_PREFIX = "Mordant-"                 # ~/.local/share/themes/Mordant-<Name>/gnome-shell
ICON_PREFIX = "Mordant-Icons-"            # ~/.local/share/icons/Mordant-Icons-<slug>
EXT_PUBLISHER = "mordant"                 # editor extension: <publisher>.<name>
EXT_NAME = "mordant-palette"
EXT_ID = "%s.%s" % (EXT_PUBLISHER, EXT_NAME)
EXT_DISPLAY = "Mordant Palette"
LABEL_PREFIX = "Mordant"                  # editor theme names for seed-colour palettes
PROJECT_URL = "https://github.com/Daisigu/mordant"
COLORS_CREDIT = "Sanzo Wada"

# What earlier versions called themselves (migrated / recognised on sight).
LEGACY_APP_NAMES = ["wada-theme"]
LEGACY_FILE_PREFIXES = ["wada"]
LEGACY_SHELL_PREFIXES = ["Wada-"]
LEGACY_ICON_PREFIXES = ["Wada-Icons-"]
LEGACY_EXT_IDS = ["bogd.wada-palette", "bogd.wada-deep-slate"]


def file_name(slug, ext):
    return "%s-%s%s" % (FILE_PREFIX, slug, ext)


def bare_theme_name(name):
    """Theme name with surrounding space and dconf/gsettings quotes removed."""
    s = (name or "").strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1]
    return s


def is_our_icon_theme(name):
    name = bare_theme_name(name)
    return any(name.startswith(p) for p in [ICON_PREFIX] + LEGACY_ICON_PREFIXES)


def is_our_shell_theme(name):
    name = bare_theme_name(name)
    return any(name.startswith(p) for p in [SHELL_PREFIX] + LEGACY_SHELL_PREFIXES)


def canonical_icon_name(name):
    """Mordant-Icons-* form of a legacy icon theme, or None when `name` is not one."""
    bare = bare_theme_name(name)
    for pre in LEGACY_ICON_PREFIXES:
        if bare.startswith(pre):
            return ICON_PREFIX + bare[len(pre):]
    return None


def canonical_shell_name(name):
    """Mordant-* form of a legacy shell theme dir, or None when `name` is not one.

    Icon themes also start with Wada-, so a Wada-Icons-* name is left for
    canonical_icon_name and reported as not a shell theme.
    """
    bare = bare_theme_name(name)
    if any(bare.startswith(pre) for pre in LEGACY_ICON_PREFIXES):
        return None
    for pre in LEGACY_SHELL_PREFIXES:
        if bare.startswith(pre):
            return SHELL_PREFIX + bare[len(pre):]
    return None
