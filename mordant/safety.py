"""Hard guard: never mutate a real desktop from tests or a mis-set HOME.

gsettings/dconf talk to the session bus and ignore HOME for the settings DB.
A test that falls through to the real binaries can re-theme the developer's
machine.  Fail loudly instead.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Binaries that must never be the real ones during a test run.
DANGEROUS = (
    "gsettings", "dconf", "gnome-extensions", "cursor", "code", "code-insiders",
    "codium", "code-oss", "windsurf", "telegram", "Telegram", "telegram-desktop",
    "gtk-update-icon-cache", "update-icon-caches", "flatpak",
)


class SafetyError(RuntimeError):
    pass


def _temp_roots():
    roots = {Path(tempfile.gettempdir()).resolve()}
    for key in ("TMPDIR", "TMP", "TEMP"):
        v = os.environ.get(key)
        if v:
            try:
                roots.add(Path(v).resolve())
            except OSError:
                pass
    return roots


def home_is_ephemeral(home: Path | None = None) -> bool:
    """True when HOME lives under a temp dir (or MORDANT_ALLOW_REAL_HOME=1)."""
    if os.environ.get("MORDANT_ALLOW_REAL_HOME") == "1":
        return True
    if os.environ.get("MORDANT_TEST") == "1":
        home = Path(home or os.environ.get("HOME", ""))
        try:
            home = home.resolve()
        except OSError:
            return False
        return any(home == r or r in home.parents for r in _temp_roots())
    return True  # production runs: no restriction


def assert_safe_home(home: Path | None = None) -> None:
    if os.environ.get("MORDANT_TEST") != "1":
        return
    home = Path(home or os.environ.get("HOME", ""))
    if home_is_ephemeral(home):
        return
    raise SafetyError(
        "refusing to run: MORDANT_TEST=1 but HOME=%s is not under a temp dir. "
        "Tests must use a TemporaryDirectory HOME (got a real desktop HOME)."
        % home
    )


def assert_stub_path(names=DANGEROUS) -> None:
    """When testing, every dangerous tool on PATH must resolve inside the temp tree."""
    if os.environ.get("MORDANT_TEST") != "1":
        return
    import shutil
    roots = _temp_roots()
    bad = []
    for name in names:
        found = shutil.which(name)
        if not found:
            continue
        p = Path(found).resolve()
        if not any(p == r or r in p.parents for r in roots):
            bad.append("%s -> %s" % (name, found))
    if bad:
        raise SafetyError(
            "refusing to run: MORDANT_TEST=1 but real binaries are on PATH:\n  "
            + "\n  ".join(bad)
            + "\nTests must use a stub-only PATH (see tests/harness)."
        )


def install_guards():
    """Call once at process start when MORDANT_TEST=1."""
    assert_safe_home()
    assert_stub_path()
