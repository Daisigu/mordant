# Changelog

## 1.1.0

- `--phone` generates a 1080×2340 portrait wallpaper from any palette without changing the GNOME background or theme state; `--size WIDTHxHEIGHT` (or `width`/`height` under `[wallpaper]`) sets any resolution. Portrait sizes use 4–5 wide, centred horizontal capsules; custom sizes are written to separate size-suffixed files, so the desktop wallpaper is never overwritten. Landscape output is unchanged.
- `--accent HEX` keeps the current palette (or the one from `--preset`, `--combo`, `--color` or `--current`) and replaces only the main accent. Hover, active, accent text, terminal selection and links are re-derived, so GTK, the shell, Telegram, the editor, Alacritty and the icon tint follow. Lightness is nudged when the accent would be under 3:1 on the background or accent text under 7:1, and mordant prints the old and new hex. `--tone N` (`-100`..`100`) scales that accent's OKLCH chroma by `(100+N)/100` without changing the hue (`--tone -40` keeps 60%). Both work with `--only` / `--skip`, `--dry-run`, `--preview` and `--save`, and are stored in history so `--current` and `--revert` follow.
- Telegram message-bubble shadows (`msgInShadow`, `msgOutShadow`, their Selected variants, and any other `msg*Shadow` key) use the chat background instead of the bubble colour. The strip stays hidden, and grouped bubbles keep a gap.

## 1.0.0

First release. mordant is the renamed successor of wada-theme: one palette, from a Sanzo Wada combination or an OKLCH seed, applied across the GNOME desktop.

- The application is a package. Palette derivation, renderers, config, presets, doctor, apply/revert and the target registry each live in their own module.
- Tests run against a fake HOME and a stub-only PATH. A guard refuses to call a real `gsettings` or `dconf`, so the suite cannot theme the machine it runs on.
- User presets and generated palettes stay under `$XDG_DATA_HOME`. A `presets_dir` that points into the source or install tree is ignored. Applying a preset rebuilds the shell theme from this machine's live base.
- `doctor` keeps optional missing apps to one line. Telegram themes fall back to `xdg-open` when no client binary is found. Adwaita accent and state colours map onto the palette. The editor extension version follows the highest vsix already on disk. XPM icons are tinted when Pillow is installed, and skipped cleanly when it is not. `[icons] edit_user_desktop` is off unless the config turns it on.
- Legacy `Wada-*` names are migrated once, on the first command that changes the desktop. The same step renames leftover shell themes, icon themes and Alacritty files, and rewrites the active user-theme name, a `Wada-Icons-*` icon theme, `state.json`, backup manifests and user presets. A marker in the state file records that this finished. `--status`, `--list` and `doctor` do not run it. A preset that still stores a `Wada-*` shell or icon name is applied under the `Mordant-*` name, so a later run cannot recreate the old directory.
