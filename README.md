# foundryvtt-char2pdf

`foundryvtt-char2pdf` converts D&D 5e character exports into interactive HTML sheets and printable PDFs.

Current support is for Foundry's `dnd5e` system, including D&D 2024-style character data. It is character-agnostic within that system: if you feed it a different `dnd5e` actor export, it should generate a sheet for that character too.

It also reads and writes **Lion's Den "Fight Club 5e" / "Game Master 5" XML** (the format those mobile apps use). Fight Club characters are D&D 5e too, so they render through the same engine — every theme, color mode, paper size, and the web UI work identically — and any character can be converted back out to Fight Club XML with `--to-fightclub`. See [Fight Club 5e XML](#fight-club-5e-xml).

Current release: `v0.5.0` — see the [changelog](CHANGELOG.md) for what changed in each release.

## Screenshots

The same character — `Xano`, a level 3 Life Domain Cleric — rendered by the generator. Every sheet keeps a two-column, print-ready layout and ships with an in-browser `light` / `dark` / `mono` toggle.

<p align="center">
  <img src="docs/screenshots/sheet-cleric-light.png" alt="Xano character sheet rendered in the cleric theme, light mode" width="820"><br>
  <sub>Auto-selected class theme (Cleric) · light</sub>
</p>

A few of the built-in themes and color modes:

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/sheet-cleric-dark.png" alt="Cleric theme in dark mode" width="100%"><br>
      <sub>Class theme · dark</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/sheet-dracula-dark.png" alt="Dracula curated palette in dark mode" width="100%"><br>
      <sub>Dracula palette · dark</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/sheet-solarized-light.png" alt="Solarized curated palette in light mode" width="100%"><br>
      <sub>Solarized palette · light</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/sheet-cleric-mono.png" alt="Mono mode tuned for grayscale printing" width="100%"><br>
      <sub>Mono · tuned for grayscale printing</sub>
    </td>
  </tr>
</table>

## Themes

By default the generator picks a theme based on the actor's primary class. You can override with `--theme NAME` or pass a custom `#RRGGBB` accent.

Each theme recolors the whole sheet (paper, panels, ink, and accents), not just the highlight color, and has its own light and dark variant. Each also has its own typefaces — Space Grotesk for Dracula, Zilla Slab for Gruvbox, Cinzel and Cormorant for Grimoire, and so on — which are embedded in the sheet, so it looks the same on every computer and in the PDF (see [Fonts](#fonts)). Every page header also carries a small emblem for the character's class (a sun for clerics, a flame for sorcerers, a d20 for classes without one), drawn in the theme's accent.

- **Layouts** (typography + ornaments): `ledger`, `gazette`, `grimoire`.
- **Curated palettes** (ledger layout + the scheme's own colors, fonts, and decoration): `dracula`, `catppuccin`, `nord`, `hearth`, `solarized`, `everforest`, `gruvbox`, `tokyo-night`, `one-dark`, `rose-pine`, `kanagawa`, `ayu`, `material`. Light mode uses each scheme's official light variant (Catppuccin Latte, Rosé Pine Dawn, Ayu Light, …) and dark mode its dark one (Mocha, Main, Mirage, …).
- **Class themes** (one per D&D class, with surfaces tinted toward the class color): `artificer`, `barbarian`, `bard`, `cleric`, `druid`, `fighter`, `monk`, `paladin`, `ranger`, `rogue`, `sorcerer`, `warlock`, `wizard`.

The older variant names `catppuccin-latte`, `rose-pine-dawn`, `everforest-light`, `gruvbox-light`, `ayu-light`, and `ayu-mirage` still work: they select the merged theme and start it in the matching color mode.

Every theme is contrast-checked when it renders. Text and accents are darkened or lightened just enough to reach WCAG AA (4.5:1 for text, 3:1 for decorative accents) on every surface, and `tests/test_themes.py` enforces this for every theme in both modes. Light mode prints on plain white paper; the tinted surfaces are for the screen only.

### Fonts

The typefaces are bundled in `fonts/` as Latin-subset WOFF2 files, all under the SIL Open Font License or Apache 2.0 (license texts in `fonts/licenses/`). Each generated sheet inlines only the fonts its theme uses, which adds about 180–270 KB to the HTML. No font is downloaded at render or view time, so sheets work offline and character data never triggers a network request. Characters outside the Latin subset (for example Cyrillic names) fall back to a system font.

To add a typeface or refresh the set, edit `FAMILIES` in `tools/fetch_fonts.py` and run `python tools/fetch_fonts.py` (this is the only part of the project that needs network access).

## Color modes

`--mode` sets the initial color mode of the generated HTML/PDF:

- `light` (default for layout/curated themes)
- `dark`
- `mono` — pure black-and-white, intended for grayscale printing

Every generated HTML sheet also includes an in-browser theme toggle that cycles `light` → `dark` → `mono` regardless of the initial mode.

## At the table

On screen, an HTML sheet has Damage, Heal and Max buttons for hit points, and a **Long Rest** button in the toolbar. A long rest restores hit points, hit dice (half of them for 2014 classes), spell slots, death saves, and features whose export says that they return on a rest. Features without that information keep their marks. Click **Undo Rest** within 30 seconds to take it back.

## Animations

The toolbar of an HTML sheet has an **Animations** menu: Quiet (the default), Arcane, Tabletop, Ember, Runes, Clockwork, or Off. It sets how marks, hit points and the color mode switch move. The choice is saved per character. If your system asks for reduced motion, a sheet starts at Off. Printing and PDFs are never animated.

<p align="center">
  <img src="docs/screenshots/animations.webp" alt="The six animation styles, one after the other, on a sample sheet" width="840">
</p>

## Requirements

- Python `3.10+`. Older Python versions are not supported because the generator uses modern type-hint syntax.
- No third-party Python packages; the generator uses only the Python standard library. The fonts it embeds ship in the repository (`fonts/`).
- A Chromium-compatible browser for PDF export: Chromium, Google Chrome, Microsoft Edge, Brave, Vivaldi, Helium, or Arc

HTML generation works with vanilla Python alone. PDF generation additionally requires a local Chromium-compatible browser. The generator looks for common Linux commands plus standard macOS and Windows install paths for the browsers listed above, checking both the system-wide `/Applications` and a per-user `~/Applications` on macOS. If autodetection does not find your browser, pass it explicitly with `--print-browser /path/to/browser` or the legacy `--chromium /path/to/browser`. CI checks the minimum supported Python version, currently Python 3.10.

## Graphical interface (no command line)

<p align="center">
  <img src="docs/screenshots/web-ui.png" alt="The char2pdf local web UI with a sidebar of themes and a live sheet preview" width="900"><br>
  <sub>The local web UI — pick a theme from the sidebar and see a live preview before downloading</sub>
</p>

Prefer not to use the terminal? Launch the built-in web UI:

```bash
python3 generate_character_sheet.py --serve
```

This starts a small local server (bound to `127.0.0.1`, nothing exposed to your network) and opens your browser, where you can drop in an actor file, preview every theme live, choose color mode / paper / footer, and download the HTML (plus a PDF if a Chromium-compatible browser is installed). Your character data never leaves your machine. Use `--port N` or `--no-browser` to adjust. A Windows executable build is available below.

## Windows executable

Download `char2pdf.exe` from the [latest release](https://github.com/Str4vinci/foundryvtt-char2pdf/releases/latest) (`v0.5.0` or later) and double-click it. For an unreleased version, run the `Windows EXE` GitHub Actions workflow and unzip its `char2pdf-windows-exe` artifact. It starts the same web UI as `--serve` and writes sheets to an `output/` folder beside the executable (PDF export still needs a Chromium-compatible browser installed). To build locally on Windows:

```bash
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean char2pdf.spec
```

`char2pdf.spec` bundles the `fonts/` directory into the executable.

## Usage

```bash
python3 generate_character_sheet.py path/to/actor.json [options]
```

This writes an HTML sheet — themed to the actor's class — into `output/`. Common flags (see `--help` for the full list):

| Flag | Effect |
| --- | --- |
| `--pdf` | Also render a PDF (needs a local Chromium-compatible browser) |
| `--theme NAME\|#RRGGBB` | Pick a theme or custom accent (default: the actor's class) |
| `--mode light\|dark\|mono` | Initial color mode (`mono` is tuned for grayscale printing) |
| `--paper a4\|letter` | Page size (default: `a4`) |
| `--all-themes` | Render one HTML per registered theme |
| `--descriptions` | Add pages with the text of features and spells |
| `--no-footer` | Omit the attribution/disclaimer footer |
| `--system dnd5e` | Force the game system instead of auto-detecting |
| `--print-browser PATH` | Use a specific browser for PDF export |
| `--output-dir DIR` | Where to write (default: `output/`) |

## Fight Club 5e XML

Besides Foundry JSON, the generator reads the XML that Lion's Den's **Fight Club 5e** and **Game Master 5** mobile apps export (a `<pc version="5">` document). Point the CLI or the web UI at the `.xml` file exactly as you would a Foundry export — it is detected automatically by file extension or content, converted into the same D&D 5e data model, and rendered by the identical engine:

```bash
python3 generate_character_sheet.py "path/to/My Character.xml" --pdf
```

In the web UI (`--serve`), drop the `.xml` file onto the same drop zone.

A few things do not survive the Fight Club format, because the export itself does not carry them:

- **Weapon attack rows.** Fight Club stores inventory as item names without damage dice, so weapons appear in your equipment list but the "Weapons & Damage Cantrips" block is not auto-filled.
- **Armor/weapon/language proficiency chips** and **subclass** are not encoded in a structured way and may show blank.
- **Ability scores from feats/ASIs.** Scores are reconstructed from the base array plus the export's ability modifiers. A few ASIs are stored without a target ability; those are applied to your class's spellcasting ability (the stat a caster usually maxes). Double-check the final scores against your app if a character took an unusual ASI.

### Exporting back to Fight Club

The reverse conversion is also available: `--to-fightclub` turns a Foundry (or already-imported) character into a Fight Club 5e XML file you can load into the mobile apps. It writes `<name>.xml` to the output directory instead of rendering a sheet:

```bash
python3 generate_character_sheet.py path/to/actor.json --to-fightclub
```

This is a best-effort conversion — the target format cannot represent everything:

- Final ability scores are written as the base scores with no racial/ASI modifiers, so the totals display correctly without double-counting.
- **Weapon damage** is not written (the format has no field for it), items are **not marked equipped**, and features are exported as plain-text entries.
- Only the **highest-level class** of a multiclass character is written. Add the others in the app.
- **Expertise** becomes plain proficiency.
- **Coins** become one amount in gold pieces, and stack sizes go into the item name, as in `Arrows (x20)`. Importing the file here reads both back.

The converter prints a `note:` line for each class or expertise it had to simplify. Only `dnd5e` characters can be converted.

Verify the imported character in the app before relying on it.

## Tests

Run the tests with:

```bash
python3 -m unittest discover -s tests
```

## Notes

- Output filenames are derived from the actor name in the export.
- HTML sheets include editable trackers and notes stored in browser `localStorage`, and the PDF is rendered from that same HTML (opening the HTML and using Print produces the same layout).
- Exports hold what you entered in Foundry, not what Foundry calculates from it. The script works out armor class, hit points, spell slots, attacks and the other derived values itself, including active effects. Anything it cannot work out is listed above the sheet on screen, in the web UI, and as `note:` lines in the terminal. These lists are not printed, so read them before you print.
- If you regenerate a character, changed numbers replace the edits you saved in the browser. For edited text, the sheet asks which version to keep.

## Roadmap

Planned or wanted directions for the project. Contributions in any of these areas are welcome.

- **Polished desktop app packaging.** A basic Windows PyInstaller build exists; remaining work includes validating the artifact on Windows, adding icon/version metadata, deciding whether to ship macOS/Linux builds, and considering signing or installer packaging. Build-time tooling only — the generator runtime stays standard-library-only.
- **Cross-platform PDF parity.** Browser detection now covers Chrome, Edge, Chromium, Brave, Vivaldi, Helium, and Arc across Linux/macOS/Windows (including per-user `~/Applications` on macOS), and PDF export is validated on macOS. Remaining work is validating the Windows path on a real machine.
- **More curated palettes.** Thirteen schemes ship, each with its official light and dark variant (Solarized, Gruvbox, Tokyo Night, Kanagawa, Ayu, …). Further popular schemes are still welcome.
- **More tabletop RPG systems.** A system-adapter boundary now separates system-specific schema/layout code from the shared framework (themes, color modes, paper profiles, PDF export, web UI). `dnd5e` is the first and currently only adapter. Adding another system (Pathfinder 2e, Call of Cthulhu, Shadowdark, etc.) means writing a new adapter — see [Adding a new game system](#adding-a-new-game-system).
- **More import/export formats.** Alongside Foundry JSON, the generator reads and writes Lion's Den Fight Club 5e / Game Master 5 XML (see [Fight Club 5e XML](#fight-club-5e-xml)). Both directions are intentionally lossy where the format omits data (weapon damage, some proficiencies, subclass, equipped state); tightening those gaps and adding further formats (D&D Beyond, other apps) is welcome.
- **Per-system print tuning.** A4 and US Letter profiles already ship; future work should tune page density and content priorities per game system.

## Contributing

Issues and pull requests are welcome.

- Open an issue first for anything non-trivial so the approach can be agreed before code is written.
- Keep the generator dependency-free: the Python side must run on the standard library only. Browser/PDF tooling is the only external runtime requirement.
- Match the existing code style. Small, focused PRs are easier to review than sweeping changes.
- Add a `CHANGELOG.md` entry under `## [Unreleased]` for anything users would notice.
- When fixing a rendering bug, include a sanitized actor JSON (or a minimal repro) that triggers it.
- Do not commit private actor exports, generated `output/`, or third-party copyrighted artwork.
- New themes should add an entry to `THEMES` in `themes.py` with a full `light` and `dark` palette (via `_light(...)` / `_dark(...)`), plus a `PALETTE_DECORATIONS` entry for fonts and decoration. `tests/test_themes.py` checks contrast automatically. If the theme uses a new typeface, add it to `tools/fetch_fonts.py` (open licenses only) and commit the fetched files.
- New class emblems go in `emblems.py`: a 24×24 line drawing that uses `currentColor`, so it follows the theme accent and mono mode.
- New TTRPG-system support should live behind the system-adapter boundary so the existing `dnd5e` path is not regressed. See [Adding a new game system](#adding-a-new-game-system).

## Adding a new game system

A small **system-adapter boundary** in `systems.py` detects which system an actor export came from and routes it to the adapter that handles it, without itself knowing any specific system. A system adapter is any object satisfying the `systems.SystemAdapter` protocol:

| Member | Responsibility |
| --- | --- |
| `system_id: str` | The Foundry `systemId` this adapter handles (e.g. `"dnd5e"`). Used for auto-detection and the `--system` flag, so it must match Foundry's real id. |
| `display_name: str` | Human-readable name for messages and docs. |
| `matches(actor) -> bool` | Recognize the actor's schema shape. Called only when the export carries no usable `_stats.systemId` hint. |
| `build_context(actor) -> dict` | Parse the raw actor export into a render-ready context dict. |
| `default_theme(actor) -> str \| None` | The theme to use when the caller did not request one. |
| `render(context, sheet_id, *, style, initial_theme, theme_palette, palette_decoration, include_footer, paper) -> str` | Render one themed sheet (a full HTML document). `theme_palette` is the contrast-checked `{"light": {...}, "dark": {...}}` palette from `build_theme_palette`. |

Everything else is **shared framework that every adapter inherits for free**: the `THEMES` registry and palettes, the contrast guardrails, the embedded fonts, the color modes, the paper profiles, PDF export, browser detection, the web UI, and the `localStorage` trackers.

To add a system: implement the protocol (the `dnd5e` `Dnd5eAdapter` in `generate_character_sheet.py` is the reference), then `systems.register(YourAdapter())` at import time. Detection is then automatic via `_stats.systemId` or your `matches()`; unsupported exports raise a clear `UnsupportedSystemError` naming the detected system.

## License

The code is released under the [MIT License](LICENSE). The bundled fonts in `fonts/` keep their own licenses (SIL Open Font License 1.1, or Apache 2.0 for Roboto Slab); each license text is in `fonts/licenses/`.
