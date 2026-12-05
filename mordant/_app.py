"""Public names, re-exported so `import mordant` keeps working.

The implementation lives in the focused modules imported below. This module
is the namespace the package proxy reads. Mutable `_CONFIG` lives in
`runtime` (the proxy writes it); `EXTRA_DATA_DIRS` is the icon-bundle global.
"""
from __future__ import annotations

from . import branding as B  # noqa: F401
from . import detect as D  # noqa: F401
from .apply import *  # noqa: F401,F403
from .color import *  # noqa: F401,F403
from .color import _fit, _gamma, _hue_diff, _lin, _oklab_rgb  # noqa: F401
from .config import *  # noqa: F401,F403
from .doctor import *  # noqa: F401,F403
from .edits import *  # noqa: F401,F403
from .icons.bundle import *  # noqa: F401,F403
from .icons.bundle import (  # noqa: F401
    _HAVE_PIL, _ICON_CONTEXT, _ICON_EXTS, _ICON_NAMED, _RE_HEX, _RE_NAMED,
    _RE_PNG, _RE_RGB, _cfg, _icon_job, _is_symbolic, _luma, _pixmap_dest_rel,
    _ramp_buckets, _svgz_rel,
)
from .migrate import migrate_legacy, migrate_legacy_names  # noqa: F401
from .palette.derive import *  # noqa: F401,F403
from .palette.model import *  # noqa: F401,F403
from .paths import *  # noqa: F401,F403
from .presets import *  # noqa: F401,F403
from .render.files import *  # noqa: F401,F403
from .render.recolor import *  # noqa: F401,F403
from .render.recolor import _TOK, _chromatic_fallback, _expand3, _gray_fallback  # noqa: F401
from .sources import *  # noqa: F401,F403
from .state import *  # noqa: F401,F403
from .telegram import *  # noqa: F401,F403
from .cli import main, meta_for_palette, parse_args, print_palette, sw  # noqa: F401
