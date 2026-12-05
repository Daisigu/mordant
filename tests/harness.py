"""Shared fake-HOME harness: stub-only PATH, ephemeral HOME, no real desktop touch.

Every apply-style test must use Machine (or ApplyHome).  Setting MORDANT_TEST=1
activates mordant's safety guards so a leak fails loudly instead of theming the
developer machine.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mordant as w  # noqa: E402
import detect as D  # noqa: E402

SHELL_CSS = (
    "stage { color: #ffffff; background-color: #1e1e1e; }\n"
    "#panel { background-color: #2c001e; color: #f2f2f2; }\n"
    ".popup-menu { background-color: #2f2f2f; color: #cccccc; }\n"
    ".button { background-color: #373737; color: #f2f2f2; border-color: #47474c; }\n"
)

BASE_STUBS = {
    "gsettings": '''#!/bin/bash
f="$STUB/gs_$(echo "$2_$3" | tr '/:' '__')"
case "$1" in
  get) cat "$f" 2>/dev/null || echo "'orig'" ;;
  set) echo "$4" > "$f" ;;
  list-keys) echo "accent-color gtk-theme icon-theme" ;;
  *) exit 0 ;;
esac
''',
    "dconf": '''#!/bin/bash
f="$STUB/dc_$(echo $2|tr / _)"
if [ "$1" = read ]; then cat "$f" 2>/dev/null; else echo "$3" > "$f"; echo "$3" >> "$f.log"; fi
''',
    "journalctl": "#!/bin/bash\ntrue\n",
    "gtk-update-icon-cache": "#!/bin/bash\necho \"$@\" >> \"$STUB/icon-cache.log\"\n",
    "update-icon-caches": "#!/bin/bash\ntrue\n",
    "xdg-open": "#!/bin/bash\necho \"$@\" >> \"$STUB/xdg-open.log\"\n",
    "cursor": "#!/bin/bash\necho \"$@\" >> \"$STUB/cursor.log\"\n",
    "code": "#!/bin/bash\necho \"$@\" >> \"$STUB/code.log\"\n",
    "gnome-extensions": "#!/bin/bash\necho user-theme@gnome-shell-extensions.gcampax.github.com\n",
    "Telegram": "#!/bin/bash\necho \"$@\" >> \"$STUB/telegram.log\"\n",
    "pkill": "#!/bin/bash\necho \"$@\" >> \"$STUB/pkill.log\"\n",
}

# POSIX tools stubs may need from the real system (scripts use them).
_KEEP_REAL = ("bash", "sh", "cat", "tr", "dirname", "basename", "mkdir", "rm", "cp", "ln", "ls", "echo", "true", "false", "sed", "awk", "head", "env", "python3", "python")


class Machine:
    """Throw-away machine: HOME under tmp, stub-only PATH, optional fake shell base."""

    def __init__(self, stubs=None, os_release=None, gnome="GNOME Shell 48.0",
                 shell_base=True, extra_exec=()):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home = t / "home"
        self.stub = t / "stub"
        self.bin = t / "bin"
        self.share = t / "usr/share"
        for d in (self.home, self.stub, self.bin, self.share):
            d.mkdir(parents=True)
        for tool in _KEEP_REAL:
            real = shutil.which(tool)
            if real and not (self.bin / tool).exists():
                (self.bin / tool).symlink_to(real)
        stubs = dict(BASE_STUBS if stubs is None else {**BASE_STUBS, **stubs})
        if gnome:
            stubs.setdefault("gnome-shell", '#!/bin/bash\necho "%s"\n' % gnome)
        for n, body in stubs.items():
            self.script(n, body)
        for n in extra_exec:
            if n not in stubs:
                self.script(n, "#!/bin/bash\ntrue\n")

        self.saved = dict(os.environ)
        w._CONFIG = None
        for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_PICTURES_DIR",
                  "XDG_CURRENT_DESKTOP", "XDG_DATA_DIRS"):
            os.environ.pop(k, None)
        os.environ.clear()
        # Rebuild a minimal env: stub-only PATH, ephemeral HOME, test flag.
        os.environ.update(
            HOME=str(self.home),
            STUB=str(self.stub),
            PATH=str(self.bin),
            XDG_DATA_DIRS=str(self.share),
            XDG_CURRENT_DESKTOP="GNOME",
            MORDANT_TEST="1",
            TMPDIR=str(t),
            TERM=self.saved.get("TERM", "xterm"),
            LANG=self.saved.get("LANG", "C.UTF-8"),
        )
        self.extra = w.EXTRA_DATA_DIRS
        w.EXTRA_DATA_DIRS = ()
        import mordant.detect as MD
        self.osr = mock.patch.object(MD, "os_release", return_value=os_release or {"ID": "ubuntu", "ID_LIKE": "debian"})
        self.osr.start()
        D.os_release = MD.os_release
        if shell_base:
            self.install_shell_base()

    def install_shell_base(self, css=SHELL_CSS):
        yaru = self.share / "gnome-shell/theme/Yaru-dark"
        yaru.mkdir(parents=True, exist_ok=True)
        (yaru / "gnome-shell.css").write_text(css)
        (yaru / "checkbox.svg").write_text("<svg/>")
        return yaru

    def script(self, name, body, where=None):
        p = (where or self.bin) / name
        p.write_text(body if body.endswith("\n") else body + "\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
        return p

    def close(self):
        self.osr.stop()
        w._CONFIG = None
        w.EXTRA_DATA_DIRS = self.extra
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def cli(self, *argv, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = w.main(list(argv))
        assert got == rc, "exit %s\n%s" % (got, out.getvalue())
        return out.getvalue()

    def gs(self, schema, key):
        f = self.stub / ("gs_%s_%s" % (schema, key)).replace("/", "_").replace(":", "_")
        return f.read_text().strip() if f.exists() else None


class ApplyHome(unittest.TestCase):
    """unittest mixin/base matching the old test_apply layout, with isolation."""

    def setUp(self):
        stubs = {
            "alacritty": "#!/bin/bash\ntrue\n",
            "cursor": BASE_STUBS["cursor"],
            "Telegram": BASE_STUBS["Telegram"],
        }
        self.m = Machine(stubs)
        self.home = self.m.home
        self.stub = self.m.stub
        h = self.home
        (h / ".config/alacritty").mkdir(parents=True)
        (h / ".config/alacritty/alacritty.toml").write_text(
            '[general]\nimport = ["~/.config/alacritty/themes/old.toml"]\n')
        (h / ".config/gtk-4.0").mkdir(parents=True)
        (h / ".config/gtk-4.0/gtk.css").write_text("/* old4 */")
        base = h / ".config/Cursor/User"
        (base / "globalStorage").mkdir(parents=True)
        (base / "globalStorage/storage.json").write_text(
            '{"userDataProfiles": [{"name": "P", "location": "abc"}]}')
        (base / "settings.json").write_text('{\n "workbench.colorTheme": "Old",\n "x": 1\n}')
        (base / "profiles/abc").mkdir(parents=True)
        (base / "profiles/abc/settings.json").write_text('{"workbench.colorTheme": "Old"}')
        (h / "Pictures/Wallpapers").mkdir(parents=True)
        (h / ".local/share/themes/adw-gtk3-dark").mkdir(parents=True)
        (self.m.share / "themes/adw-gtk3-dark").mkdir(parents=True)

    def tearDown(self):
        self.m.close()

    def run_cli(self, *argv):
        argv = list(argv)
        if "--no-open" not in argv:
            argv.append("--no-open")
        return self.m.cli(*argv)

    def gs(self, schema, key):
        return self.m.gs(schema, key)
