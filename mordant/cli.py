"""CLI entry: parse argv and dispatch."""
from __future__ import annotations

import sys
from pathlib import Path

from . import branding as B
from ._app import main as _main


def main(argv=None):
    return _main(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
