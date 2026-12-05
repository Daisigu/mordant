#!/usr/bin/env bash
# mordant installer: per user, no sudo, any distro.
#   ./install.sh                  install / update
#   ./install.sh --apply NAME     ...and apply a preset afterwards (e.g. deep-slate)
#   ./install.sh --uninstall      put every touched setting back (from the first backup), remove the CLI
#   ./install.sh --uninstall --purge   ...and delete mordant's config, data, backups and generated themes
# Respects XDG_DATA_HOME / XDG_CONFIG_HOME.  Needs python3 >= 3.11.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NAME=mordant
LEGACY=wada-theme
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
BIN="$HOME/.local/bin"
APP="$DATA/$NAME/app"
APPLY="" UNINSTALL=0 PURGE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY="${2:?preset name}"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    --purge) PURGE=1; shift ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (see --help)"; exit 2 ;;
  esac
done

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }

if [ "$UNINSTALL" = 1 ]; then
  if [ -x "$BIN/$NAME" ]; then
    say "restoring the settings that existed before the first run"
    "$BIN/$NAME" --restore-original || echo "(nothing to restore)"
  fi
  say "removing $BIN/$NAME, $BIN/$LEGACY and $APP"
  rm -f "$BIN/$NAME" "$BIN/$LEGACY"
  rm -rf "$APP"
  if [ "$PURGE" = 1 ]; then
    say "purging config, data, backups and generated themes"
    rm -rf "$DATA/$NAME" "$CONF/$NAME" "$DATA"/icons/Mordant-Icons-* "$DATA"/icons/Wada-Icons-* \
           "$DATA"/themes/Mordant-* "$HOME"/.themes/Mordant-* "$DATA"/themes/Wada-* "$HOME"/.themes/Wada-*
  else
    echo "kept $DATA/$NAME and $CONF/$NAME (backups, presets, config); --purge deletes them"
  fi
  say "done"
  exit 0
fi

python3 - <<'PY' || exit 1
import sys
if sys.version_info < (3, 11):
    sys.exit("python3 >= 3.11 is required (tomllib); this is %d.%d" % sys.version_info[:2])
PY

# the project used to be called wada-theme: carry its state over before anything else
for kind in "$DATA" "$CONF"; do
  if [ -d "$kind/$LEGACY" ] && [ ! -e "$kind/$NAME" ]; then
    say "migrating $kind/$LEGACY -> $kind/$NAME"
    mv "$kind/$LEGACY" "$kind/$NAME"
  fi
done

say "installing CLI to $BIN/$NAME"
mkdir -p "$APP" "$BIN"
rm -rf "$APP/mordant" "$APP/templates" "$APP/presets" "$APP/data" "$APP/mordant.py" "$APP/wada_theme.py" "$APP/branding.py" "$APP/detect.py"
cp -r "$SRC/mordant" "$SRC/templates" "$SRC/presets" "$SRC/data" "$APP/"
# Thin launcher: package lives next to templates/presets under $APP
cat > "$APP/run.py" <<'EOF'
#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mordant.cli import main
raise SystemExit(main())
EOF
chmod +x "$APP/run.py"
ln -sf "$APP/run.py" "$BIN/$NAME"
ln -sf "$APP/run.py" "$BIN/$LEGACY"        # deprecated alias: prints a note, then works
mkdir -p "$DATA/$NAME"
[ -f "$DATA/$NAME/colors.json" ] || cp "$SRC/data/colors.json" "$DATA/$NAME/colors.json"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "note: add $BIN to PATH";; esac

"$BIN/$NAME" --install-adw-gtk3 || echo "(adw-gtk3 not installed: GTK3 apps keep their theme; see: $NAME doctor)"

USER_THEME="user-theme@gnome-shell-extensions.gcampax.github.com"
if command -v gnome-extensions >/dev/null && gnome-extensions list 2>/dev/null | grep -qx "$USER_THEME" \
    && ! gnome-extensions list --enabled 2>/dev/null | grep -qx "$USER_THEME"; then
  say "enabling the user-theme extension"
  gnome-extensions enable "$USER_THEME" || echo "could not enable it now; log out/in and run: gnome-extensions enable $USER_THEME"
fi

[ -n "$APPLY" ] && { say "applying preset $APPLY"; "$BIN/$NAME" --preset "$APPLY"; }

say "checking this machine"
"$BIN/$NAME" doctor || true
say "done. First time here: $NAME setup   then: $NAME   (undo: $NAME --revert)"
