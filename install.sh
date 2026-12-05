#!/usr/bin/env bash
# Installs wada-theme for the current user (no sudo): CLI, data, presets, adw-gtk3, user-theme extension.
#   ./install.sh                 install / update
#   ./install.sh --apply NAME    ...and apply a preset afterwards (e.g. deep-slate)
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HOME/.local/share/wada-theme/app"
BIN="$HOME/.local/bin"
THEMES="$HOME/.local/share/themes"
USER_THEME="user-theme@gnome-shell-extensions.gcampax.github.com"
APPLY=""
[ "${1:-}" = "--apply" ] && APPLY="${2:?preset name}"

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }

say "installing CLI to $BIN/wada-theme"
mkdir -p "$APP" "$BIN"
rm -rf "$APP/templates" "$APP/presets" "$APP/data"
cp -r "$SRC/templates" "$SRC/presets" "$SRC/data" "$APP/"
cp "$SRC/wada_theme.py" "$APP/wada_theme.py"
chmod +x "$APP/wada_theme.py"
ln -sf "$APP/wada_theme.py" "$BIN/wada-theme"
mkdir -p "$HOME/.local/share/wada-theme"
[ -f "$HOME/.local/share/wada-theme/colors.json" ] || cp "$SRC/data/colors.json" "$HOME/.local/share/wada-theme/colors.json"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "note: add $BIN to PATH";; esac

if [ -d "$THEMES/adw-gtk3-dark" ] || [ -d /usr/share/themes/adw-gtk3-dark ]; then
  say "adw-gtk3 already installed"
else
  say "fetching adw-gtk3 (GitHub release) into $THEMES"
  url="$(python3 - <<'PY'
import json, urllib.request
r = json.load(urllib.request.urlopen("https://api.github.com/repos/lassekongo83/adw-gtk3/releases/latest", timeout=30))
print(next(a["browser_download_url"] for a in r["assets"] if a["name"].endswith(".tar.xz")))
PY
)"
  tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
  curl -fsSL "$url" -o "$tmp/adw.tar.xz"
  mkdir -p "$THEMES"
  tar -xJf "$tmp/adw.tar.xz" -C "$THEMES"
  say "installed: $(ls "$THEMES" | grep adw-gtk3 | tr '\n' ' ')"
fi

if command -v gnome-extensions >/dev/null; then
  if gnome-extensions list | grep -qx "$USER_THEME"; then
    if gnome-extensions list --enabled | grep -qx "$USER_THEME"; then
      say "user-theme extension already enabled"
    else
      say "enabling user-theme extension"
      gnome-extensions enable "$USER_THEME" || echo "could not enable now; log out/in and run: gnome-extensions enable $USER_THEME"
    fi
  else
    echo "!! GNOME Shell extension 'user-theme' is not installed. It ships in the distro package"
    echo "   (Ubuntu/Debian: gnome-shell-extension-user-theme or gnome-shell-extensions; needs sudo, not run here)."
    echo "   Then: gnome-extensions enable $USER_THEME   (shell theme target is skipped until then)"
  fi
else
  echo "!! gnome-extensions not found: not a GNOME session? shell/accent targets will not work."
fi
[ -d /usr/share/gnome-shell/theme/Yaru-dark ] || echo "!! /usr/share/gnome-shell/theme/Yaru-dark missing: shell theme generation needs Ubuntu's Yaru theme."

[ -n "$APPLY" ] && { say "applying preset $APPLY"; "$BIN/wada-theme" --preset "$APPLY"; }
say "done. Try: wada-theme --list | head; wada-theme --preview; wada-theme"
