#!/usr/bin/env python3
"""Render a Foundry VTT actor export to interactive HTML/PDF sheets.

Current support is focused on the dnd5e system and D&D 2024-style actor data.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import fightclub
import systems
from dnd5e_rules import ABILITY_ORDER, primary_class_slug, sheet_context, slugify
from sheet_template import PAPER_PROFILES, render_character_sheet
from themes import (
    HEX_COLOR_RE,
    MODE_CHOICES,
    THEME_ALIASES,
    THEMES,
    build_theme_palette,
    resolve_theme_entry,
)
from version import APP_VERSION


class Dnd5eAdapter:
    """System adapter for Foundry's ``dnd5e`` system (and D&D 2024-style data).

    This is the first and currently only adapter. It is a thin object that binds
    the module's dnd5e schema logic (parsing/derivation in ``sheet_context``,
    class-based theming in ``primary_class_slug``, and layout in
    ``render_character_sheet``) to the :class:`systems.SystemAdapter` contract, so
    the generic pipeline in :func:`write_output` (and the web UI) never touches
    dnd5e specifics directly — it only ever goes through this boundary.

    A second system (e.g. Pathfinder 2e) would add its own adapter with the same
    four methods and register it in :mod:`systems`; it would inherit the shared
    theme registry, color modes, paper profiles, PDF export, and web UI for free.
    """

    system_id = "dnd5e"
    display_name = "D&D Fifth Edition (dnd5e)"

    #: Ability keys every dnd5e actor carries — the schema fingerprint used to
    #: recognize an export that does not declare its system id.
    _FINGERPRINT_ABILITIES = frozenset(ABILITY_ORDER)

    def matches(self, actor: dict[str, Any]) -> bool:
        system = actor.get("system")
        if not isinstance(system, dict):
            return False
        abilities = system.get("abilities")
        if not isinstance(abilities, dict):
            return False
        return self._FINGERPRINT_ABILITIES.issubset(abilities.keys())

    def build_context(self, actor: dict[str, Any]) -> dict[str, Any]:
        return sheet_context(actor)

    def default_theme(self, actor: dict[str, Any]) -> str | None:
        return primary_class_slug(actor)

    def render(
        self,
        context: dict[str, Any],
        sheet_id: str,
        *,
        style: str,
        initial_theme: str | None,
        theme_palette: dict[str, dict[str, str]] | None,
        palette_decoration: str | None,
        include_footer: bool,
        paper: str,
    ) -> str:
        return render_character_sheet(
            context,
            sheet_id,
            style=style,
            initial_theme=initial_theme,
            theme_palette=theme_palette,
            palette_decoration=palette_decoration,
            include_footer=include_footer,
            paper=paper,
        )


DND5E_ADAPTER = systems.register(Dnd5eAdapter())


def _render_one_theme(
    context: dict[str, Any],
    sheet_id: str,
    output_dir: Path,
    theme_label: str,
    entry: dict,
    mode: str | None,
    include_footer: bool = True,
    paper: str = "a4",
    adapter: systems.SystemAdapter = DND5E_ADAPTER,
) -> Path:
    html_path = output_dir / f"{sheet_id}-character-sheet-{theme_label.lstrip('#')}.html"
    palette = build_theme_palette(entry)
    # Always write UTF-8: the sheet HTML contains non-latin1 glyphs (e.g. the
    # ☾ dark-mode toggle, em dashes), and Path.write_text otherwise uses the
    # platform default encoding (cp1252 on Windows), which cannot encode them.
    html_path.write_text(adapter.render(
        context,
        sheet_id,
        style=entry["base"],
        initial_theme=mode or entry.get("default_mode"),
        theme_palette=palette,
        palette_decoration=entry.get("decoration"),
        include_footer=include_footer,
        paper=paper,
    ), encoding="utf-8")
    return html_path


def load_actor_file(actor_path: Path) -> dict[str, Any]:
    """Read an actor export into a Foundry-shaped actor dict.

    Accepts both Foundry VTT JSON exports and Lion's Den "Fight Club 5e" XML
    exports (``.xml`` extension or a ``<pc>`` root). XML is converted up front so
    the rest of the pipeline only ever sees a Foundry-shaped dnd5e actor dict.
    """
    text = actor_path.read_text(encoding="utf-8")
    if actor_path.suffix.lower() == ".xml" or fightclub.looks_like_fightclub(text):
        return fightclub.parse_actor(text)
    return json.loads(text)


def write_output(
    actor_path: Path,
    output_dir: Path,
    mode: str | None = None,
    theme: str | None = None,
    all_themes: bool = False,
    include_footer: bool = True,
    paper: str = "a4",
    system: str | None = None,
) -> list[Path]:
    actor = load_actor_file(actor_path)
    adapter = systems.detect_adapter(actor, forced=system)
    context = adapter.build_context(actor)
    sheet_id = slugify(actor.get("name", actor_path.stem))

    if all_themes:
        return [
            _render_one_theme(context, sheet_id, output_dir, name, dict(entry), mode, include_footer=include_footer, paper=paper, adapter=adapter)
            for name, entry in THEMES.items()
        ]

    if theme:
        # An explicitly requested theme must resolve; a bad name is a user error.
        resolved = resolve_theme_entry(theme)
    else:
        try:
            resolved = resolve_theme_entry(adapter.default_theme(actor))
        except ValueError:
            resolved = None
    if resolved is None:
        # No actor class, or one without a dedicated palette (homebrew classes
        # have no registered theme) → fall back to the neutral ledger layout.
        resolved = ("ledger", dict(THEMES["ledger"]))
    label, entry = resolved
    return [_render_one_theme(context, sheet_id, output_dir, label, entry, mode, include_footer=include_footer, paper=paper, adapter=adapter)]


def chromium_path(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    return detect_print_browser()


def detect_print_browser(
    which: Any = shutil.which,
    exists: Any | None = None,
) -> str | None:
    exists = exists or (lambda path: path.exists())
    for candidate in (
        "chromium",
        "chromium-browser",
        "google-chrome",
        "google-chrome-stable",
        "chrome",
        "msedge",
        "microsoft-edge",
        "brave-browser",
        "brave",
        "vivaldi",
        "vivaldi-stable",
        "helium",
    ):
        found = which(candidate)
        if found:
            return found
    # macOS app bundles. Each browser can live in the system-wide /Applications
    # or a per-user ~/Applications, so probe both. Chrome/Edge come first to match
    # the historical preference order; the rest are other Chromium-based browsers.
    mac_bundles = [
        "Google Chrome.app/Contents/MacOS/Google Chrome",
        "Chromium.app/Contents/MacOS/Chromium",
        "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "Brave Browser.app/Contents/MacOS/Brave Browser",
        "Vivaldi.app/Contents/MacOS/Vivaldi",
        "Helium.app/Contents/MacOS/Helium",
        "Arc.app/Contents/MacOS/Arc",
    ]
    mac_app_dirs = [Path("/Applications"), Path.home() / "Applications"]
    platform_paths = [
        app_dir / bundle for bundle in mac_bundles for app_dir in mac_app_dirs
    ]
    platform_paths += [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
        Path(r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe"),
    ]
    for candidate in platform_paths:
        if exists(candidate):
            return str(candidate)
    return None


class PdfExportError(RuntimeError):
    """Raised when headless-browser PDF export fails or times out."""


def _log_tail(text: str | None, lines: int = 5) -> str:
    """Last few non-blank lines of a log, joined — for error messages."""
    relevant = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return " | ".join(relevant[-lines:])


# Headless browsers normally print within seconds; a hung browser must not
# wedge a caller (the web UI serves requests on threads).
PDF_EXPORT_TIMEOUT_SECONDS = 120


def render_pdf(html_path: Path, pdf_path: Path, browser: str, mode: str | None = None) -> None:
    target_uri = html_path.resolve().as_uri()
    if mode:
        target_uri += f"?theme={mode}"
    command = [
        browser,
        "--headless",
        "--disable-gpu",
        # Kept for compatibility (root/container runs need it); the sheet is
        # self-contained, and file:// access stays locked down below.
        "--no-sandbox",
        "--virtual-time-budget=1500",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path}",
        target_uri,
    ]
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True,
                                timeout=PDF_EXPORT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
        detail = _log_tail(stderr)
        raise PdfExportError(
            f"{Path(browser).name} did not finish printing within "
            f"{PDF_EXPORT_TIMEOUT_SECONDS}s." + (f" {detail}" if detail else "")
        ) from exc
    if result.returncode != 0:
        detail = _log_tail(result.stderr)
        raise PdfExportError(
            f"{Path(browser).name} exited with status {result.returncode} while printing."
            + (f" {detail}" if detail else "")
        )


def parse_theme_arg(value: str) -> str:
    name = value.strip()
    if name in THEMES or name in THEME_ALIASES:
        return name
    if HEX_COLOR_RE.match(name):
        return name if name.startswith("#") else f"#{name}"
    raise argparse.ArgumentTypeError(
        f"Unknown theme {value!r}. Choose one of: {', '.join(sorted(THEMES))} or a #RRGGBB hex."
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("actor_json", nargs="?", type=Path, help="Path to the exported Foundry actor JSON file (omit when using --serve)")
    parser.add_argument("--output-dir", type=Path, default=Path("output"), help="Where to write generated files")
    parser.add_argument("--mode", choices=list(MODE_CHOICES), help="Initial color mode for the generated HTML/PDF (light, dark, or mono)")
    parser.add_argument("--paper", choices=list(PAPER_PROFILES), default="a4", help="Print/PDF paper profile (default: a4)")
    parser.add_argument(
        "--theme",
        type=parse_theme_arg,
        metavar="NAME|HEX",
        help=(
            "Sheet theme. Names: " + ", ".join(sorted(THEMES))
            + ". Or a #RRGGBB hex (uses ledger baseline). Defaults to the actor's primary class."
        ),
    )
    parser.add_argument(
        "--system",
        choices=systems.known_ids(),
        default=None,
        help=(
            "Force the game system instead of auto-detecting it. "
            "Registered: " + ", ".join(systems.known_ids()) + ". Defaults to auto-detect."
        ),
    )
    parser.add_argument("--all-themes", action="store_true", help="Render one HTML per registered theme")
    parser.add_argument(
        "--to-fightclub",
        action="store_true",
        help="Convert the actor to a Lion's Den Fight Club 5e XML file (written to the output dir) instead of rendering a sheet",
    )
    parser.add_argument("--pdf", action="store_true", help="Also generate a PDF using local Chromium")
    parser.add_argument("--chromium", help="Explicit Chromium executable path")
    parser.add_argument("--print-browser", dest="chromium", help="Explicit Chromium-compatible browser path for PDF export")
    parser.add_argument("--no-footer", action="store_true", help="Do not include the attribution/disclaimer footer")
    parser.add_argument("--serve", action="store_true", help="Launch the local web UI in your browser instead of generating from the CLI")
    parser.add_argument("--port", type=int, default=8765, help="Port for --serve (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="With --serve, do not auto-open the browser")
    parser.add_argument("--version", action="version", version=f"%(prog)s {APP_VERSION}")
    args = parser.parse_args()
    if not args.serve and args.actor_json is None:
        parser.error("actor_json is required (or pass --serve to launch the web UI)")
    return args


def main() -> int:
    args = parse_args()
    if args.serve:
        import webui
        return webui.run(port=args.port, output_dir=args.output_dir, open_browser=not args.no_browser)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    if args.to_fightclub:
        try:
            actor = load_actor_file(args.actor_json)
        except fightclub.FightClubParseError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        xml_path = args.output_dir / f"{slugify(actor.get('name', args.actor_json.stem))}.xml"
        xml_path.write_text(fightclub.to_xml(actor), encoding="utf-8")
        print(f"Fight Club XML written to {xml_path}")
        return 0

    try:
        html_paths = write_output(
            args.actor_json,
            args.output_dir,
            mode=args.mode,
            theme=args.theme,
            all_themes=args.all_themes,
            include_footer=not args.no_footer,
            paper=args.paper,
            system=args.system,
        )
    except systems.UnsupportedSystemError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for path in html_paths:
        print(f"HTML written to {path}")

    if args.pdf:
        browser = chromium_path(args.chromium)
        if not browser:
            print("Chromium not found; HTML was generated but PDF was skipped.", file=sys.stderr)
            return 1
        for path in html_paths:
            pdf_path = path.with_suffix(".pdf")
            try:
                render_pdf(path, pdf_path, browser, mode=args.mode)
            except PdfExportError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            print(f"PDF written to {pdf_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
