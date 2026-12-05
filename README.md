# wada-theme

One command that re-themes the desktop from a [Sanzo Wada](https://en.wikipedia.org/wiki/Sanz%C5%8D_Wada)
palette in *[A Dictionary of Color Combinations](https://coloursmayvary.com/products/copy-of-a-dictionary-of-colour-combinations-by-sanzo-wada)*
(348 combinations, via the [mattdesl/dictionary-of-colour-combinations](https://github.com/mattdesl/dictionary-of-colour-combinations) dataset):

Alacritty, Cursor / VS Code, GNOME Shell, GTK3 / GTK4 / libadwaita, the GNOME accent colour, a capsule wallpaper, Telegram Desktop, and (opt-in) the icon theme. Chromium / Chrome pick the GTK colours up when they run in GTK mode (see [Limitations](#limitations)).

![Terminal palette preview](docs/preview-deep-slate.png)

| Deep Slate | C309 Violet Blue | `--color '#e85c0c'` |
| --- | --- | --- |
| ![Deep Slate wallpaper](docs/wallpaper-deep-slate.png) | ![C309 Violet Blue wallpaper](docs/wallpaper-c309-violet-blue.png) | ![Seed colour e85c0c wallpaper](docs/wallpaper-color-e85c0c.png) |

## Requirements

- Ubuntu 22.04+ / GNOME 46+ (developed on Ubuntu 26.04, GNOME 50). Shell recolouring expects Ubuntu's **Yaru-dark** theme at `/usr/share/gnome-shell/theme/Yaru-dark`.
- The **user-theme** GNOME Shell extension (`user-theme@gnome-shell-extensions.gcampax.github.com`), enabled. `install.sh` turns it on if the package is already installed.
- **Python 3.11+** (stdlib only; uses `tomllib`).
- **Pillow** is optional: with it, wallpapers are PNG; without it they are SVG.
- `gsettings` / `dconf`. No root required.

## Install

```bash
git clone https://github.com/Daisigu/wada-theme.git
cd wada-theme
./install.sh
# ./install.sh --apply deep-slate   # also apply the built-in Deep Slate preset
```

This copies the app to `~/.local/share/wada-theme/app`, links `~/.local/bin/wada-theme`, installs [adw-gtk3](https://github.com/lassekongo83/adw-gtk3) into `~/.local/share/themes` if it is missing (GitHub release, user-local), and enables the user-theme extension when it is present. Add `~/.local/bin` to `PATH` if needed.

```bash
wada-theme --init-config    # optional: write ~/.config/wada-theme/config.toml
```

## Usage

A bare `wada-theme` picks a **new random** palette (different from recent ones) and applies every enabled target. The palette comes from a *source*: a random Wada combination (default), or an algorithmic palette built from one main colour. See [Palette sources](#palette-sources).

| Flag | Meaning |
| --- | --- |
| `--combo N` | Use combination number `N` (1–348). |
| `--name COLOR` | Random combination that contains a colour with this name. |
| `--color HEX` | Build the whole palette from one main colour, e.g. `--color '#e85c0c'` (also `e85c0c`, `#e50`). `--color random` picks a random one. |
| `--random-color` | Same as `--color random`. |
| `--source wada\|color\|mixed` | Palette source for a plain run (overrides `source` in the config). |
| `--seed S` | Make the random choice repeatable. |
| `--preset NAME` | Apply a saved preset **exactly** (byte-for-byte snapshot, nothing is regenerated). |
| `--preset` | Same, using `default_preset` from the config file. |
| `--preview` | Print truecolor swatches and change nothing (works with `--combo` / `--color` / `--preset`). |
| `--list` | List presets, saved palettes, and all 348 combinations with swatches. |
| `--list-targets` | Show which targets a run would apply (config + flags) and exit. |
| `--dry-run` | Print what would change, write nothing. |
| `--only LIST` | Apply only these targets (comma-separated). Overrides the config set. |
| `--skip LIST` | Skip these targets (applied after `--only` and the config). |
| `--icons` | Also recolour the icon theme (opt-in target, off in plain runs). |
| `--only icons` | Recolour only the icons. With no palette flags it uses the **current** palette instead of picking a new one. |
| `--icons-off` | Switch back from the generated `Wada-Icons-*` theme to the original one. |
| `--no-open` | Write the Telegram theme but do not launch the client. |
| `--save NAME` | Snapshot the look that is on screen now as a named preset. |
| `--save NAME --force` | Overwrite that preset. |
| `--init-config` | Write a commented example to `~/.config/wada-theme/config.toml`. |
| `--init-config --force` | Overwrite an existing config file. |
| `--revert` | Undo the last run (restores every touched file plus gsettings/dconf). |
| `--status` | Show the current palette and recent history. |
| `--help` / `--version` | Help / version. |

Targets, in order: `alacritty`, `cursor`, `wallpaper`, `gtk`, `shell`, `accent`, `icons`, `telegram`. `icons` is **opt-in**: a plain run does not touch your icon theme.

```bash
wada-theme --color '#e85c0c'             # theme everything from one orange
wada-theme --preview --color '#2f6fe4'   # look first, change nothing
wada-theme --random-color --skip telegram
wada-theme --only alacritty,cursor
wada-theme --skip telegram,wallpaper
wada-theme --preset deep-slate --skip telegram
wada-theme --save my-fav
```

## Configuration

CLI flags always override the config file (`~/.config/wada-theme/config.toml`). `wada-theme --init-config` writes the following example (all assignments are commented; uncomment what you need):

```toml
# Targets applied by a plain `wada-theme` run:
# enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent"]
# disabled = ["telegram"]

# Convenience toggles (same as adding the name to disabled):
# gtk = true
# shell = true

# Where a plain `wada-theme` run gets its palette:
#   "wada" (default) | "color" (random main colour) | "mixed" (coin flip per run)
# --color / --combo / --name always pin the source themselves.
# source = "wada"

# If set, `wada-theme --preset` with no name applies this snapshot.
# default_preset = "deep-slate"

# [icons]                          # opt-in: recolour the icon theme to the palette
# enabled = false                  # true = plain runs include the icons target (or use --icons)
# base = "auto"                    # theme to recolour: "auto" = the one in use, or e.g. "Papirus-Dark"

# [telegram]
# auto_open = true                 # false = do not launch the client (same as --no-open)

# [cursor]
# profiles = "auto"                # default profile + every named profile in storage.json
# # profiles = ["default", "Work"]

# [wallpaper]
# dir = "~/Pictures/Wallpapers"
# width = 3120
# height = 2080
```

`cursor.profiles = "auto"` (the default) updates the default Cursor profile and every named profile listed in `~/.config/Cursor/User/globalStorage/storage.json`. A list such as `["default", "Work"]` limits that set.

## Palette sources

| Source | What it does |
| --- | --- |
| `wada` | Picks one of the 348 Sanzo Wada combinations and derives a dark desktop palette from it. Default. |
| `color` | Builds the palette from **one main colour** with an OKLCH tonal algorithm (below). `--color HEX` is deterministic: the same colour always gives the same palette and wallpaper. `--color random` / `--random-color` chooses a random seed that is not close to the recent history. |
| `mixed` | Coin flip between the two on every plain run. |

Precedence: `--color` / `--random-color`, then `--combo` / `--name` (Wada), then `--source`, then `source` in the config, then `wada`. Colour palettes are named `color-<hex>` (e.g. `color-e85c0c`), appear in `--status`, `--list` and history, and can be saved with `--save` or re-applied with `--preset color-e85c0c`. Previews name each swatch after the nearest Wada colour (`~ Fawn`) for readability.

### The seed-colour algorithm

All maths is stdlib-only OKLab / OKLCH (Björn Ottosson's matrices; chroma is reduced until a colour fits sRGB, lightness and hue are kept), the same idea as Material You's tonal palettes.

1. **Surfaces** (`bg0 … raise2`, `slate`): the seed hue at low chroma (30 % of the seed's, clamped to 0.018–0.05) on a fixed lightness ramp, L 0.20 – 0.43.
2. **Text**: `fg` is near-neutral at L ≈ 0.95 with a tint halfway between the seed hue and warm cream; `fg2`, `white`, `mineral`, `plum` step down the ramp.
3. **Accent**: seed hue and chroma (clamped to 0.10–0.19); lightness slides within the window where it reads on `bg` (≥ 3:1) and carries `fg` on top of it (≥ 3:1). `accent_light` is the readable variant (≥ 6.5:1), plus hover and dark shades for fills.
4. **Secondary / tertiary accents**: the accent rotated −35° and +65° around the hue wheel, at the same lightness.
5. **16 ANSI colours**: fixed hues (red 27°, green 142°, yellow 100°, cyan 195°, blue 258°, magenta 330°), each pulled up to 14° toward the seed hue and given chroma scaled by the seed's. Normals need ≥ 3.6:1 on `bg`, brights ≥ 5.5:1; lightness is nudged until they pass.
6. **Checks**: the same validation as the Wada generator (`fg` ≥ 7:1, accent as a fill, ANSI readable). The test suite runs it on 500 seeds, including black, white, grey and fully saturated ones.

The capsule wallpaper is unchanged; it takes its gradient from the generated ANSI and accent colours.

## Icons (opt-in)

`wada-theme --only icons` (or `--icons` on a normal run, or `[icons] enabled = true`) recolours the icon theme you already use, so folders and app icons pick up the main colour.

- **Source**: the project ships no icons. It takes the theme currently set in `org.gnome.desktop.interface icon-theme` (WhiteSur, Papirus, Yaru, ...), or `[icons] base = "Name"`, looked up in `~/.local/share/icons`, `~/.icons`, `/usr/local/share/icons` and `/usr/share/icons`. Colourful themes (WhiteSur, Papirus) work best. Papirus, Colloid and WhiteSur are all GPL-3.0; because everything is generated on your machine from a copy you already have, nothing is redistributed. To use Papirus, install it user-locally (its README gives a one-line installer to `~/.local/share/icons`) and set `base = "Papirus-Dark"`.
- **Tinting**: every colour literal in each SVG (`#rgb`, `#rrggbb`, `#rrggbbaa`, `rgb()`, a few named colours, in attributes and in `<style>`) is converted to its luma and mapped onto a duotone ramp of the palette: shadows `raise1`/`raise2` → `accent_dark` → `accent` → `accent_light` → highlights `fg`. Gradient structure, ids, `url(#...)` references and alpha are kept, so icons keep their shading but become monochrome in the palette. Embedded PNGs inside SVGs, and plain PNGs, go through the same ramp with Pillow; without Pillow those files are left to the base theme.
- **Output**: `~/.local/share/icons/Wada-Icons-<slug>` holds the recoloured files (plus recreated symlinks and the base's directory layout), `index.theme` has `Inherits=<base>,hicolor`, and `gtk-update-icon-cache` is run. Symbolic icons are not copied, since GTK recolours them itself. App icons that the base theme does not provide (for example a custom `grok-bot` or `co.anysphere.cursor` that only lives in hicolor or `/usr/share/pixmaps`) are found via installed `.desktop` files, tinted with the same ramp, and written into the generated theme at the matching sizes so they no longer fall through untinted; their alpha, and so rounded corners and shadows, is kept. Anything else still resolves through the base and `hicolor`. A palette that was already generated is reused (about 2 s for a full theme otherwise); `--force` regenerates it. The last 3 generated themes are kept.
- **Rollback**: `wada-theme --revert` restores the previous icon theme name exactly (it is recorded like every other gsettings key). `wada-theme --icons-off` switches back to the original theme at any time, and `--skip icons` leaves icons alone. `--save NAME` records the icon theme setting in the preset; applying that preset with the icons target restores it.

## Presets

Built-in snapshots live in `presets/<name>/`. `--preset` copies those files as-is.

- **`deep-slate`** — the original Wada Deep Slate look (teal accent, Deep Slate Green background).
- **`c309-violet-blue`** — combination 309: Golden Yellow, Apricot Orange, Violet Blue, Vandar Poel's Blue.

`wada-theme --save NAME` stores whatever is currently applied (Alacritty, GTK, Shell, wallpaper, accent, Cursor theme, Telegram theme) under that name in `~/.local/share/wada-theme/presets/` and, when present, `~/src/wada-theme/presets/`. Previously generated palettes also appear in `~/.local/share/wada-theme/palettes/` and can be re-applied with `--preset`.

## How it works

- Wada source: a dark palette is derived from the combination's base hue, with contrast checks (foreground ≥ 7:1 on the background, accent usable as a fill). ANSI colours are named Wada swatches, lightened when needed.
- **Alacritty** — writes `~/.config/alacritty/themes/wada-<slug>.toml` and switches the `import` line (live-reloads).
- **Cursor / VS Code** — rebuilds one extension, `bogd.wada-palette` (last 20 themes, version bump), installs it into the configured profiles, and sets `workbench.colorTheme` / `workbench.preferredDarkColorTheme` in each profile's `settings.json` without touching other keys. Reload the window yourself. The same `.vsix` works in VS Code if you install it there.
- **Wallpaper** — overlapping rounded capsules on the dark background, layout varies by seed. Saved next to your other wallpapers (the typo `Pictures/Wallpappers` is detected if that folder already exists).
- **GTK3 / GTK4 / libadwaita** — writes `~/.config/gtk-3.0/gtk.css` and `~/.config/gtk-4.0/gtk.css`, sets `adw-gtk3-dark`.
- **GNOME Shell** — a recolour of Yaru-dark plus overrides (flat calendar days until hover, transparent panel pills until hover/open), applied through the user-theme extension via `dconf`.
- **Icons** — see [Icons](#icons-opt-in).
- **Accent** — nearest of GNOME's named accents (blue, teal, green, yellow, orange, red, pink, purple, slate).
- **Telegram Desktop** — a `.tdesktop-theme` zip (`colors.tdesktop-theme` with the official night-theme key list, plus a plain background in the theme's background colour) is written to `~/.local/share/wada-theme/telegram/wada-<slug>.tdesktop-theme` and opened in the detected client so you only press Apply. Detection: `telegram-desktop` / `Telegram` on `PATH`, `~/Apps/Telegram/Telegram` (official tsetup), `.desktop` `TryExec`, snap, Flatpak; otherwise `xdg-open`. Telegram's `tdata` is never touched.

## Revert and backups

Every apply copies the previous files to `~/.local/share/wada-theme/backups/<timestamp>/`. `wada-theme --revert` restores the last run (one step at a time). `wada-theme --preset deep-slate` returns to the original built-in look.

## Limitations

- Already-open GTK apps need a restart to pick up new colours. Reload the Cursor / VS Code window after a theme install. Telegram waits for you to press Apply.
- Chromium / Chrome are not a first-class target. On Linux they can follow the GTK theme (Chrome: *Settings → Appearance → Use GTK*, or `--gtk-version=3`). Restart the browser; custom Chrome themes still override GTK.
- Shell generation needs Ubuntu's Yaru-dark. Other distros can still use Alacritty, Cursor, GTK, wallpaper, and Telegram.
- Icons and third-party dock extensions are left alone.
- A few Yaru semantic colours (warning orange, success green) stay as Yaru defines them inside the generated shell CSS.

## Credits and licence

The colour data in `data/colors.json` comes from [mattdesl/dictionary-of-colour-combinations](https://github.com/mattdesl/dictionary-of-colour-combinations) (MIT, Matt DesLauriers), itself based on work by [Dain M. Blodorn Kim](https://github.com/dblodorn/sanzo-wada) and Sanzo Wada's *A Dictionary of Color Combinations* (Seigensha). The adw-gtk3 theme is installed from [lassekongo83/adw-gtk3](https://github.com/lassekongo83/adw-gtk3). Telegram key names follow the official Desktop night theme.

This project is MIT-licensed (see [LICENSE](LICENSE)); the MIT notice for the colour dataset is included there.

## Tests

```bash
python3 -m unittest discover tests
```
