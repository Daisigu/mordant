# Changelog

## Unreleased

- Telegram message-bubble shadows (`msgInShadow`, `msgOutShadow`, their Selected variants, and any other `msg*Shadow` key) use the chat background instead of the bubble colour. The strip stays hidden, and grouped bubbles keep a gap.

## 1.0.0

First release. mordant is the renamed successor of wada-theme: one palette, from a Sanzo Wada combination or an OKLCH seed, applied across the GNOME desktop.

- The application is a package. Palette derivation, renderers, config, presets, doctor, apply/revert and the target registry each live in their own module.
- Tests run against a fake HOME and a stub-only PATH. A guard refuses to call a real `gsettings` or `dconf`, so the suite cannot theme the machine it runs on.
- User presets and generated palettes stay under `$XDG_DATA_HOME`. A `presets_dir` that points into the source or install tree is ignored. Applying a preset rebuilds the shell theme from this machine's live base.
- `doctor` keeps optional missing apps to one line. Telegram themes fall back to `xdg-open` when no client binary is found. Adwaita accent and state colours map onto the palette. The editor extension version follows the highest vsix already on disk. XPM icons are tinted when Pillow is installed, and skipped cleanly when it is not. `[icons] edit_user_desktop` is off unless the config turns it on.
- Legacy `Wada-*` names are migrated once, on the first command that changes the desktop. The same step renames leftover shell themes, icon themes and Alacritty files, and rewrites the active user-theme name, a `Wada-Icons-*` icon theme, `state.json`, backup manifests and user presets. A marker in the state file records that this finished. `--status`, `--list` and `doctor` do not run it. A preset that still stores a `Wada-*` shell or icon name is applied under the `Mordant-*` name, so a later run cannot recreate the old directory.
