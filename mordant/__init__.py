"""mordant: fixes colour on your whole GNOME desktop.

Public API is re-exported here so `import mordant` keeps working for tests and
callers while the implementation lives in focused submodules.

`mordant._CONFIG` is the object in `runtime`. `mordant.EXTRA_DATA_DIRS` is the
icon-bundle global, so a test that clears it cannot fall through to the host
flatpak/snap export dirs.
"""
from __future__ import annotations

import sys
import types

from . import _app as _impl
from . import runtime
from .icons import bundle as _icons
from .paths import VERSION

# Names tests (and callers) assign on the package that must hit _app.
_MUTABLE = {"_CONFIG", "EXTRA_DATA_DIRS"}


class _MordantModule(types.ModuleType):
    def __getattr__(self, name):
        if name == "_CONFIG":
            return runtime.config
        return getattr(_impl, name)

    def __setattr__(self, name, value):
        if name == "_CONFIG":
            runtime.config = value
            return
        if name == "EXTRA_DATA_DIRS":
            _icons.EXTRA_DATA_DIRS = value
            setattr(_impl, name, value)
            return
        super().__setattr__(name, value)

    def __dir__(self):
        return sorted(set(super().__dir__()) | set(dir(_impl)))


_mod = _MordantModule(__name__)
_mod.__file__ = __file__
_mod.__package__ = __package__
_mod.__path__ = __path__  # type: ignore[name-defined]
_mod.__doc__ = __doc__
_mod.__spec__ = __spec__
_mod._impl = _impl
_mod._MUTABLE = _MUTABLE
_mod.__version__ = VERSION
sys.modules[__name__] = _mod
