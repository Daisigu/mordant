"""Target plugin registry: one apply callable per desktop target.

Applier keeps the shared primitives (backup/write/gset); each target is a
plain function `(applier, art, meta) -> None` registered here.  Editors share
one implementation keyed by editor id.
"""
from __future__ import annotations

from typing import Callable

# name -> (applier, art, meta) -> None
REGISTRY: dict[str, Callable] = {}


def target(name: str):
    def deco(fn):
        REGISTRY[name] = fn
        return fn
    return deco


def apply_target(applier, name: str, art, meta) -> None:
    fn = REGISTRY.get(name)
    if fn is None:
        raise KeyError("unknown target %r (known: %s)" % (name, ", ".join(sorted(REGISTRY))))
    fn(applier, art, meta)


def register_defaults(applier_cls) -> None:
    """Bind Applier instance methods into the registry (call once at import)."""
    from ..paths import EDITOR_TARGETS, TERMINAL_TARGETS

    for tid in TERMINAL_TARGETS:
        method = getattr(applier_cls, tid.replace("-", "_"))
        REGISTRY[tid] = lambda ap, art, meta, m=method: m(ap, art, meta)

    for eid in EDITOR_TARGETS:
        REGISTRY[eid] = (
            lambda ap, art, meta, e=eid: ap.editor(e, art, meta, ap.st)
        )

    for name in ("wallpaper", "gtk", "shell", "accent", "icons", "telegram"):
        method = getattr(applier_cls, name)
        REGISTRY[name] = lambda ap, art, meta, m=method: m(ap, art, meta)
