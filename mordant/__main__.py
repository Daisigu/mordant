"""python -m mordant"""
from __future__ import annotations

import sys

from .cli import main


def _compat_main():
    raise SystemExit(main())


if __name__ == "__main__":
    _compat_main()
