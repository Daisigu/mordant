"""Shim: branding lives in the mordant package."""
from mordant.branding import *  # noqa: F401,F403
from mordant.branding import (  # noqa: F401
    APP_NAME, APP_TAGLINE, FILE_PREFIX, SHELL_PREFIX, ICON_PREFIX,
    EXT_PUBLISHER, EXT_NAME, EXT_ID, EXT_DISPLAY, LABEL_PREFIX, PROJECT_URL,
    COLORS_CREDIT, LEGACY_APP_NAMES, LEGACY_FILE_PREFIXES, LEGACY_SHELL_PREFIXES,
    LEGACY_ICON_PREFIXES, LEGACY_EXT_IDS, file_name, is_our_icon_theme, is_our_shell_theme,
)
