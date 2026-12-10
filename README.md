# mordant

**mordant fixes colour on your whole GNOME desktop.** Pick one palette — a
[Sanzo Wada](https://en.wikipedia.org/wiki/Sanz%C5%8D_Wada) combination or an algorithm run on a single main colour —
and mordant applies it everywhere: terminals, editors, wallpaper, GTK3 / GTK4 / libadwaita, GNOME Shell, the accent colour,
icons and Telegram Desktop. One command, everything backed up, one command to undo.

Palettes come from two sources: the 348 combinations in Sanzo Wada's *[A Dictionary of Color Combinations](https://coloursmayvary.com/products/copy-of-a-dictionary-of-colour-combinations-by-sanzo-wada)*
(via the [mattdesl/dictionary-of-colour-combinations](https://github.com/mattdesl/dictionary-of-colour-combinations) dataset), or an OKLCH algorithm that grows a whole theme from one colour you choose.

![Terminal palette preview](docs/preview-deep-slate.png)

| Deep Slate | C309 Violet Blue | `--color '#e85c0c'` |
| --- | --- | --- |
| ![Deep Slate wallpaper](docs/wallpaper-deep-slate.png) | ![C309 Violet Blue wallpaper](docs/wallpaper-c309-violet-blue.png) | ![Seed colour e85c0c wallpaper](docs/wallpaper-color-e85c0c.png) |

## Install

```bash
git clone https://github.com/Daisigu/mordant.git
cd mordant
./install.sh                 # per user, no sudo, any distro; respects XDG_DATA_HOME / XDG_CONFIG_HOME
mordant setup                # detect this machine, write ~/.config/mordant/config.toml (add --yes to accept everything)
mordant doctor               # what was found, what is missing, and the exact fix for your distro
mordant --preview            # look first, change nothing
mordant                      # a new random palette, applied
```

`install.sh` copies the app to `$XDG_DATA_HOME/mordant/app`, links `~/.local/bin/mordant`, installs
[adw-gtk3](https://github.com/lassekongo83/adw-gtk3) into your user themes dir when missing (GitHub release), enables the
user-theme extension if it is already installed, and finishes with `mordant doctor`. `./install.sh --uninstall` restores every
setting from the first backup and removes the CLI; add `--purge` to delete mordant's config, data and generated themes too.

Requires **Python 3.11+** (stdlib only) and `gsettings`. Pillow is optional.

### Supported setups

mordant never assumes one machine. Every target is detected, and everything detected can be overridden in the config.
A target whose app is not installed is skipped (a warning when you named it, silent for defaults) — it never aborts the run.

| Part | Detected / supported | When it is missing |
| --- | --- | --- |
| GNOME | Shell 45–50 (tested 46–50). Accent colour only on 47+. | Terminals, editors and Telegram still work off GNOME. |
| Terminals | Alacritty (TOML, XDG), kitty, foot, GNOME Terminal (every profile setting through gsettings) | Skipped. |
| Editors | Cursor / Grok Build, VS Code, VSCodium, Code - OSS, VS Code Insiders, Windsurf; CLI on `PATH` or Flatpak; every profile | Skipped; `doctor` explains where it looked. |
| Shell theme | Base from a Yaru-dark dir **or** `gnome-shell-theme.gresource` (stock GNOME / Fedora / Arch) via `gresource` | Shell part skipped, presets that ship a shell theme still apply. |
| GTK3 | `adw-gtk3-dark` from user or system dirs | Current GTK3 theme is kept; `mordant --install-adw-gtk3` installs it user-locally. |
| User Themes extension | Needed for the shell theme | `doctor` prints the package for your distro (apt / dnf / pacman / zypper) and the enable command. |
| Wallpaper | `XDG_PICTURES_DIR` (via `user-dirs.dirs`) + subfolder `Wallpapers`, or any folder you set | Created. |
| Telegram Desktop | `PATH`, `~/Apps/Telegram`, `.desktop` files, snap, Flatpak, or your path | Target skipped. |
| Icons (opt-in) | Any installed icon theme; snap / Flatpak icon dirs; Pillow for bitmaps | See [Icons](#icons-opt-in). |

Tested in fake-HOME scenarios that mimic an Ubuntu-like box (Yaru, Cursor, Alacritty), a Fedora-like box (no Yaru, VS Code instead of Cursor, kitty, Flatpak Telegram, GNOME 46) and a minimal box with only GTK.

## `setup` and `doctor`

```text
$ mordant doctor
mordant 1.1.0 doctor
  config  ~/.config/mordant/config.toml
  data    ~/.local/share/mordant
  distro  Fedora Linux 41 (fedora)

  ok    GNOME session          GNOME Shell 47
  WARN  User Themes extension  installed but not enabled
        -> gnome-extensions enable user-theme@gnome-shell-extensions.gcampax.github.com
  MISS  adw-gtk3 GTK3 theme    not installed
        -> mordant --install-adw-gtk3   or: sudo dnf install adw-gtk3-theme
  ----  optional apps missing: Alacritty, foot, Cursor / Grok Build, …  (mordant doctor --verbose)
a plain run would apply: kitty, code, wallpaper, gtk, shell, accent, telegram
```

Optional terminals / editors / Telegram that are not installed are collapsed into one summary line; pass `--verbose` / `-v` to list each with its distro-specific install hint.

`mordant setup` walks the same detections and writes `config.toml` with **explicit paths** (wallpaper folder, terminal configs, editor CLI and settings dirs, Telegram path, shell base) and the list of targets you chose. Interactive by default; `--yes` accepts every detected default. It keeps keys it does not own (`source`, `default_preset`, `[icons]`, …) and saves the previous file as `config.toml.bak`.

## Usage

A bare `mordant` picks a **new random** palette (different from recent ones) and applies every enabled target.

| Flag | Meaning |
| --- | --- |
| `--combo N` | Use combination number `N` (1–348). |
| `--name COLOR` | Random combination that contains a colour with this name. |
| `--color HEX` | Build the whole palette from one main colour, e.g. `--color '#e85c0c'` (also `e85c0c`, `#e50`). `--color random` picks a random one. |
| `--accent HEX` | Keep the current palette (or `--preset` / `--combo` / `--color` / `--current`) and replace only the main accent. See [Accent and tone](#accent-and-tone). |
| `--tone N` | Soften or boost the current accent in OKLCH without changing its hue. `N` is `-100`..`100`: chroma is multiplied by `(100+N)/100`, so `-40` keeps 60% (calmer) and `+40` boosts it. |
| `--random-color` | Same as `--color random`. |
| `--source wada\|color\|mixed` | Palette source for a plain run (overrides `source` in the config). |
| `--seed S` | Make the random choice repeatable. |
| `--preset NAME` | Apply a saved preset **exactly** (byte-for-byte snapshot). `--preset` alone uses `default_preset`. |
| `--current` | Re-apply the current palette (e.g. `--current --only cursor` after installing an editor). |
| `--preview` | Print truecolor swatches, change nothing. |
| `--list` / `--list-targets` | List presets and combinations / show which targets a run would apply. |
| `--dry-run` | Print what would change, write nothing. |
| `--only LIST` / `--skip LIST` | Apply only / skip these targets (comma list). |
| `--icons` | Also recolour the icon theme (opt-in, off in plain runs). `--only icons` re-tints with the current palette. |
| `--icons-off` | Back from the generated icon theme to the original one (removes the app-icon overrides). |
| `--no-open` | Write the Telegram theme but do not launch the client. |
| `--size WIDTHxHEIGHT` | Wallpaper resolution, e.g. `--size 1920x1080` (overrides config). Portrait (height > width) uses horizontal capsules. |
| `--phone` | Generate phone wallpaper: 1080×2340 portrait PNG to `XDG_PICTURES_DIR`, no GNOME apply. Same as `--size 1080x2340 --only wallpaper` with phone_mode. |
| `--save NAME` (`--force`) | Snapshot the look that is on screen now as a named preset. |
| `--revert` | Undo the last run (files, gsettings, dconf). |
| `--restore-original` | Put back everything as it was before the first run. |
| `--install-adw-gtk3` | User-local adw-gtk3 download. |
| `--init-config` (`--force`) | Write a commented example config. |
| `audit-icons` (command) | Resolve every visible app icon through GTK and list what is not tinted. |
| `--status`, `--help`, `--version` | Status and history / help / version. |

Targets, in order: `alacritty`, `kitty`, `foot`, `gnome-terminal`, `cursor`, `code`, `vscodium`, `code-oss`, `code-insiders`, `windsurf`, `wallpaper`, `gtk`, `shell`, `accent`, `icons`, `telegram`. `icons` is opt-in (unless the generated icon theme is already active: then every palette change re-tints it; `--skip icons` opts out).

```bash
mordant --color '#e85c0c'             # theme everything from one orange
mordant --preview --color '#2f6fe4'   # look first, change nothing
mordant --preset c309-violet-blue --accent '#5182c1'
mordant --current --tone -40          # calmer accent, same hue, same background
mordant --preview --preset c309-violet-blue --accent '#e85c0c' --tone -40
mordant --only alacritty,cursor
mordant --skip telegram,wallpaper
mordant --preset deep-slate --skip telegram
mordant --phone                       # generate 1080x2340 portrait wallpaper for phone
mordant --size 1920x1080 --only wallpaper  # custom resolution for any screen
mordant --save my-fav
```

### Accent and tone

`--color HEX` builds a new palette from one seed. `--accent HEX` keeps the palette you already have — the current one, or the one named by `--preset`, `--combo` or `--color` — and changes only the main accent. With no palette flag it uses the current theme, so `mordant --accent '#5182c1'` and `mordant --current --accent '#5182c1'` are the same once a theme has been applied.

These roles are rebuilt from the new accent, in OKLCH, at the same hue. The background, foreground and ANSI colours stay:

- hover and active (`accent_hover`, `accent_dark`, `accent_dark2`)
- accent text (`accent_light`), including links
- terminal selection and the link colour (Alacritty, kitty, foot, GNOME Terminal)
- Telegram's active and accent keys, including its link colours
- the GTK accent and the GNOME Shell accent
- the editor accent (buttons and links)
- the icon tint, when a generated icon theme is already in use (it follows the palette like any other change; `--skip icons` opts out)

Contrast stays inside the existing rules. The accent is at least 3:1 on the background and the foreground text stays readable on it (3:1). Accent text is at least 7:1 on the background. Body text is left alone, so it stays at 7:1 on the background. If the hex you pass is too light or too dark, mordant nudges its lightness and prints a line like `adjusted accent #fff6e8 -> #8f877a (lightness): accent/bg 16.10:1 -> 4.86:1, fg/accent 1.08:1 -> 3.08:1`.

`--tone N` scales the current accent's OKLCH chroma by `(100+N)/100` and does not change the hue. `N` is a number from `-100` to `100`. `0` leaves the chroma alone, `-40` keeps 60% of it (a calmer version of the same accent), `+40` boosts it to 140% (clipped into sRGB) and `-100` removes the chroma. `mordant --current --tone -40` softens whatever is applied now. Lightness moves only when the result would break the contrast rules above, and that move is printed too.

`--accent` and `--tone` can be combined (`--accent` sets the colour, then `--tone` scales its chroma). Both accept `--only` / `--skip`, `--dry-run`, `--preview` and `--save NAME`. The result is stored as its own palette and history entry, so `mordant --current` reapplies it and `mordant --revert` goes back to the previous one.

### Phone and custom wallpapers

`--phone` generates a 1080×2340 portrait wallpaper, writes it to `XDG_PICTURES_DIR/Wallpapers`, and prints the path — without applying it to the GNOME desktop background. Use it to generate a matching phone wallpaper from any palette:

```bash
mordant --phone                           # random palette, 1080×2340 portrait
mordant --preset deep-slate --phone       # deep-slate palette, phone size
mordant --color '#e85c0c' --phone         # orange palette, phone size
```

Portrait wallpapers (height > width) use **horizontal capsules** instead of vertical ones, keeping the same visual style and palette. Landscape wallpapers (width > height) continue using vertical capsules.

`--size WIDTHxHEIGHT` sets a custom resolution for any screen and can be combined with any target selection:

```bash
mordant --size 2560x1440 --only wallpaper    # 1440p desktop, apply to GNOME
mordant --size 1080x2340                     # portrait, applied to desktop (unusual)
mordant --size 3440x1440                     # ultrawide, applied to desktop
```

The config file also accepts `width` and `height` under `[wallpaper]`, but `--size` and `--phone` always win.

## Configuration reference

`~/.config/mordant/config.toml` (or `$XDG_CONFIG_HOME/mordant/`). CLI flags always win. `mordant --init-config` writes this, all commented out:

```toml
# mordant configuration
# CLI flags override every value in this file.
#   mordant setup               detect this machine and write a config with explicit paths
#   mordant doctor              what was found, what is missing, how to fix it
#   mordant --init-config       write this example (use --force to overwrite)
#   mordant --list-targets      show which targets a run would apply

# Targets applied by a plain run.  Terminals: alacritty, kitty, foot, gnome-terminal.
# Editors: cursor, code, vscodium, code-oss, code-insiders, windsurf.
# Others: wallpaper, gtk, shell, accent, icons (opt-in), telegram.
# Targets that are not installed are skipped, never an error.
# enabled = ["alacritty", "cursor", "wallpaper", "gtk", "shell", "accent", "telegram"]
# disabled = ["kitty"]

# Where a plain run gets its palette: "wada" (default), "color" (random main colour), "mixed".
# --color HEX / --combo / --name always pin the source themselves.
# source = "wada"

# If set, `mordant --preset` with no name applies this snapshot.
# default_preset = "deep-slate"

# ---- paths: anything detected can be overridden --------------------------------
# [paths]
# pictures = "~/Pictures"          # default: XDG_PICTURES_DIR
# presets_dir = "~/mordant-presets"       # optional extra --save destination (not the install tree)

# [wallpaper]
# dir = "~/Pictures/Wallpapers"    # full path wins over pictures + subfolder
# subfolder = "Wallpapers"
# width = 3120
# height = 2080

# [terminal.alacritty]
# config = "~/.config/alacritty/alacritty.toml"
# [terminal.kitty]
# config = "~/.config/kitty/kitty.conf"
# [terminal.foot]
# config = "~/.config/foot/foot.ini"
# [terminal.gnome-terminal]
# profile = "<profile uuid>"       # default: the default profile

# [editor.cursor]                  # same keys for code, vscodium, code-oss, code-insiders, windsurf
# cli = "cursor"
# config_dir = "~/.config/Cursor"
# profiles = "auto"                # default profile + every named profile, or ["default", "Work"]

# [telegram]
# path = "~/Apps/Telegram/Telegram"   # or "flatpak:org.telegram.desktop"
# auto_open = true                 # false = do not launch the client (same as --no-open)

# [shell]
# base = "auto"                    # "auto" | "yaru" | "gresource" | "/path/to/theme-dir-or.gresource"
# enabled = true

# [gtk]
# enabled = true

# [icons]                          # opt-in: recolour the icon theme to the palette
# enabled = false                  # true = plain runs include the icons target (or use --icons)
# base = "auto"                    # theme to recolour: "auto" = the one in use, or e.g. "Papirus-Dark"
# edit_user_desktop = false        # true = backed-up edit of your .desktop files with absolute Icon=
```

- A key you set always beats detection. `[wallpaper] dir` beats `[paths] pictures` + `subfolder`.
- `[editor.<id>] profiles = "auto"` themes the default profile plus every named profile found in `storage.json`; a list limits the set. The older `[cursor] profiles` still works.
- Unknown target names in the file are ignored with a warning.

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

`mordant --only icons` (or `--icons`, or `[icons] enabled = true`) recolours the icon theme you already use. Once the generated theme is active, a normal run re-tints it for the new palette automatically.

- **Source**: the project ships no icons. It takes the theme in `org.gnome.desktop.interface icon-theme` (or `[icons] base = "Name"`), looked up in `$XDG_DATA_HOME/icons`, `~/.icons` and every `XDG_DATA_DIRS` entry. Everything is generated on your machine from a copy you already have.
- **Tinting**: every colour in each SVG/SVGZ (`#rgb`, `#rrggbb(aa)`, `rgb()`, a few named colours, attributes and `<style>`) is mapped by luma onto a duotone ramp of the palette (`raise1`/`raise2` → `accent_dark` → `accent` → `accent_light` → `fg`). Gradients, ids, `url(#…)` and alpha are kept. Embedded PNGs and plain PNGs go through the same ramp with Pillow; without Pillow they stay as the base has them.
- **Nothing resolves untinted**: names the base theme lacks are taken from its parent themes, hicolor and pixmaps — including `~/.local/share/flatpak/exports`, `/var/lib/flatpak/exports` and `/var/lib/snapd/desktop` — and tinted into the generated theme. Symlinks to svgz files, absolute symlinks and dangling links become tinted copies.
- **Absolute `Icon=` paths** (snaps: `/snap/<app>/current/…`, `/opt/<app>/…`): the file is tinted into the theme under `mordant-app-<desktop-id>`, and a user-local `.desktop` override is written to `$XDG_DATA_HOME/applications/` — an exact copy of the original with only `Icon=` changed and an `X-Mordant-Override=true` marker. System `.desktop` files are never touched; a user file that is not ours is never overwritten (set `[icons] edit_user_desktop = true` to allow a backed-up in-place edit of *your own* entries, restored by `--icons-off`). Overrides are tracked in the state file and removed exactly by `--icons-off`, `--revert` (when it goes back to a non-mordant theme) and `--restore-original`.
- **Audit**: after generating, mordant resolves the icon of every visible app through GTK and reports how many land in the tinted theme (and whether their pixels are on the palette ramp); `mordant audit-icons` repeats that any time and lists leftovers with reasons.
- **Rollback**: `--revert` restores the previous icon theme name, `--icons-off` switches back at any time. The last 3 generated themes are kept.

## Presets

Built-in snapshots ship read-only under the install tree's `presets/<name>/`. `--preset` applies GTK / terminal / wallpaper / Telegram files from the snapshot; the **GNOME Shell theme is rebuilt** from this machine's live base + the preset palette (so a Yaru-era copy never sticks on Adwaita).

- **`deep-slate`** — the original Wada Deep Slate look (teal accent, Deep Slate Green background).
- **`c309-violet-blue`** — combination 309: Golden Yellow, Apricot Orange, Violet Blue, Vandar Poel's Blue.

`mordant --save NAME` stores whatever is applied now under `$XDG_DATA_HOME/mordant/presets/` only. `[paths] presets_dir` may add one extra **user** export directory; it is refused if it points into the mordant install/source tree. Generated palettes also appear in `…/palettes/` and can be re-applied with `--preset`.

## How it works

- **Terminals** — Alacritty: `themes/mordant-<slug>.toml` + the `import` line. kitty: `themes/mordant-<slug>.conf` + one `include` line (and `SIGUSR1` to reload). foot: `themes/mordant-<slug>.ini` + `include=`. GNOME Terminal: the profile's colours via gsettings.
- **Editors** — one generic extension `mordant.mordant-palette` (last 20 themes, version bump) installed into every selected profile of every detected editor; `workbench.colorTheme` / `preferredDarkColorTheme` set in each profile's `settings.json`, other keys untouched. The pre-rename extension is uninstalled after the new one is in. Reload the window yourself.
- **Wallpaper** — overlapping rounded capsules on the dark background; the gradient comes from the ANSI and accent colours.
- **GTK3 / GTK4 / libadwaita** — `gtk-3.0/gtk.css`, `gtk-4.0/gtk.css`, `adw-gtk3-dark` when installed.
- **GNOME Shell** — the base theme (Yaru-dark dir or the gresource) recoloured plus overrides (greys by lightness, accent/state colours by nearest palette role), installed under the user themes dir and activated through the user-theme extension. Always rebuilt on apply from the live base when the palette has colours.
- **Accent** — nearest of GNOME's named accents (GNOME 47+).
- **Telegram Desktop** — a `.tdesktop-theme` (official night-theme keys, plain background) written to `$XDG_DATA_HOME/mordant/telegram/mordant-<slug>.tdesktop-theme` and opened in the client so you only press Apply. The strip under each bubble uses the chat background, so it stays hidden and grouped bubbles keep a gap. If no Telegram binary is found, the file is handed to `xdg-open`. `tdata` is never touched.

## Revert, backups, uninstall

Every apply copies the previous files to `$XDG_DATA_HOME/mordant/backups/<timestamp>/`. `mordant --revert` undoes the last run (one step at a time); `mordant --restore-original` returns to the state before the first run; `./install.sh --uninstall` does that and removes the CLI.

## Coming from wada-theme

The project used to be called `wada-theme`. The first command that changes the desktop moves `~/.config/wada-theme` and `~/.local/share/wada-theme` (state, presets, backups, history, config) to the new names and renames Telegram files to `mordant-<slug>`. That same one-shot step renames leftover `Wada-*` shell themes, `Wada-Icons-*` icon themes and `wada-*.toml` Alacritty files onto the Mordant-* / mordant-* prefixes, and rewrites the active user-theme name, a `Wada-Icons-*` icon theme, `state.json`, backup manifests and user presets' `shell_dir` and icon names. A marker in the state file records that this finished. `--status`, `--list` and `doctor` do not run it. A preset that still stores a `Wada-*` shell or icon name is applied under the `Mordant-*` name, so a later run cannot recreate the old directory. The `wada-theme` command stays as a deprecated alias that prints a note. Themes already on disk keep working, and the old editor extension is removed once the new one is installed.

### Updating an existing install

```bash
git pull
./install.sh                 # refreshes $XDG_DATA_HOME/mordant/app and the ~/.local/bin link
mordant doctor               # optional: see what this machine still needs
```

Your config, state, backups and user presets under `$XDG_DATA_HOME/mordant/` are kept. Re-apply the current look with `mordant --current` if you want shell/icons rebuilt with the new logic.

## Limitations

- Open GTK apps need a restart to pick up colours; reload the editor window; Telegram waits for you to press Apply (or opens via `xdg-open` when no client binary is found).
- Chromium / Chrome follow the GTK colours only in GTK mode (*Settings → Appearance → Use GTK*); custom Chrome themes override them.
- Shell recolouring maps Yaru/Adwaita greys by lightness and accent/state colours onto the nearest palette role; a few exotic base colours may still pass through.
- XPM icons are tinted when Pillow is installed (re-encoded as PNG); without Pillow they are skipped and `doctor` notes it. Missing `Icon=` files cannot be tinted (listed by `audit-icons`).

## Credits and licence

The colour data in `data/colors.json` comes from [mattdesl/dictionary-of-colour-combinations](https://github.com/mattdesl/dictionary-of-colour-combinations) (MIT, Matt DesLauriers), itself based on work by [Dain M. Blodorn Kim](https://github.com/dblodorn/sanzo-wada) and **Sanzo Wada**'s *A Dictionary of Color Combinations* (Seigensha), one of mordant's two palette sources. adw-gtk3 is installed from [lassekongo83/adw-gtk3](https://github.com/lassekongo83/adw-gtk3). Telegram key names follow the official Desktop night theme.

MIT-licensed (see [LICENSE](LICENSE)); the MIT notice for the colour dataset is included there.

## Layout

The CLI is a Python package under `mordant/` (`python -m mordant` or `./run.py`). Palette derivation, renderers, config, presets, doctor, apply/revert and the target registry each live in their own module; nothing in the package is over about a thousand lines. `install.sh` copies the package plus `templates/`, `presets/` and `data/` into `$XDG_DATA_HOME/mordant/app` and links `~/.local/bin/mordant`.

## Tests

```bash
python3 -m unittest discover tests
```

Tests use a shared fake-HOME harness (`tests/harness.py`) with a stub-only `PATH` and `MORDANT_TEST=1`. Mordant refuses to run mutating tools if `HOME` is not under a temp dir or if real `gsettings` / editor / Telegram binaries are on `PATH`.
