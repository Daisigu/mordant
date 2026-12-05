"""Apply targets (plugin registry)."""
from .registry import REGISTRY, apply_target, register_defaults, target

__all__ = ["REGISTRY", "apply_target", "register_defaults", "target"]
