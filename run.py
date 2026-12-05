#!/usr/bin/env python3
"""Installed CLI entry (also usable from a checkout: ./run.py)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mordant.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
