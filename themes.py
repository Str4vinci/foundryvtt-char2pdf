"""Theme palettes, contrast guardrails, per-palette CSS, and embedded fonts."""

from __future__ import annotations

import base64
import colorsys
import json
import re
from functools import cache, lru_cache
from pathlib import Path
from typing import Any


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    h = value.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def mix_hex(color: str, mix_with: str, ratio: float) -> str:
    cr, cg, cb = _hex_to_rgb(color)
    mr, mg, mb = _hex_to_rgb(mix_with)
    return _rgb_to_hex(
        round(cr * (1 - ratio) + mr * ratio),
        round(cg * (1 - ratio) + mg * ratio),
        round(cb * (1 - ratio) + mb * ratio),
    )


def hex_to_rgba(color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(color)
    return f"rgba({r}, {g}, {b}, {alpha})"


_RGBA_RE = re.compile(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)")


def flatten_color(color: str, under: str) -> str:
    """Opaque hex for a #hex or rgba() color painted over the opaque ``under`` color."""
    match = _RGBA_RE.fullmatch(color.strip())
    if not match:
        return color
    r, g, b = (round(float(v)) for v in match.groups()[:3])
    alpha = float(match.group(4)) if match.group(4) is not None else 1.0
    return mix_hex(_rgb_to_hex(r, g, b), under, 1 - alpha)


def relative_luminance(color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _hex_to_rgb(color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(a: str, b: str) -> float:
    """WCAG 2 contrast ratio between two opaque #hex colors."""
    hi, lo = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


BASE_LAYOUTS = ("ledger", "gazette", "grimoire")
MODE_CHOICES = ("light", "dark", "mono")
CLASS_THEME_COLORS = {
    "artificer": "#6E7B85",
    "barbarian": "#992E2E",
    "bard":      "#AB6DAC",
    "cleric":    "#91A1B2",
    "druid":     "#7A853B",
    "fighter":   "#7F513E",
    "monk":      "#51A5C5",
    "paladin":   "#B59E54",
    "ranger":    "#507F62",
    "rogue":     "#555752",
    "sorcerer":  "#E7623E",
    "warlock":   "#7B469B",
    "wizard":    "#2A50A1",
}
HEX_COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")

# Minimum WCAG contrast ratios enforced on every theme, in every color mode.
# Accent text (titles, ability modifiers, labels) must meet the text threshold;
# the secondary accent only draws corner brackets and focus rings, so it needs
# the non-text (graphics) threshold.
TEXT_CONTRAST = 4.5
GRAPHIC_CONTRAST = 3.0
_LIGHT_SHADOW = "0 18px 42px rgba(20, 22, 26, 0.08)"
_DARK_SHADOW = "0 24px 52px rgba(0, 0, 0, 0.55)"


def _surfaces(
    paper: str,
    panel: str,
    panel_soft: str,
    ink: str,
    ink_soft: str,
    accent: str,
    accent_strong: str,
    *,
    dark: bool,
) -> dict[str, str]:
    """One color mode of a theme: page surfaces, text inks, and the two accents."""
    return {
        "paper": paper,
        "panel": panel,
        "panel_soft": panel_soft,
        "ink": ink,
        "ink_soft": ink_soft,
        "rule": hex_to_rgba(ink, 0.72 if dark else 0.84),
        "rule_soft": hex_to_rgba(ink, 0.16 if dark else 0.14),
        "shadow": _DARK_SHADOW if dark else _LIGHT_SHADOW,
        "accent": accent,
        "accent_strong": accent_strong,
    }


def _light(*colors: str) -> dict[str, str]:
    return _surfaces(*colors, dark=False)


def _dark(*colors: str) -> dict[str, str]:
    return _surfaces(*colors, dark=True)


def _class_theme_entry(accent: str, base: str = "ledger") -> dict:
    """Class (or custom #hex) theme: neutral surfaces tinted toward one accent."""
    return {
        "base": base,
        "decoration": "class",
        "light": _light(
            mix_hex(accent, "#f2f0eb", 0.89),  # paper
            mix_hex(accent, "#ffffff", 0.965),  # panel
            mix_hex(accent, "#f6f4f0", 0.93),  # panel_soft
            mix_hex(accent, "#15171b", 0.88),  # ink
            mix_hex(accent, "#4a4f57", 0.72),  # ink_soft
            accent,
            accent,
        ),
        "dark": _dark(
            mix_hex(accent, "#0c0d10", 0.88),
            mix_hex(accent, "#15171c", 0.90),
            mix_hex(accent, "#1d2027", 0.88),
            mix_hex(accent, "#efebe3", 0.90),
            mix_hex(accent, "#a9a59c", 0.80),
            accent,
            accent,
        ),
    }


# Layout themes keep the exact surfaces their base stylesheet was designed with.
_LAYOUT_DARK = {
    "paper": "#0f1114",
    "panel": "rgba(24, 27, 34, 0.94)",
    "panel_soft": "rgba(34, 38, 48, 0.62)",
    "ink": "#ecdcbd",
    "ink_soft": "#a8a091",
    "rule": "rgba(236, 220, 189, 0.72)",
    "rule_soft": "rgba(236, 220, 189, 0.16)",
    "shadow": "0 24px 52px rgba(0, 0, 0, 0.55)",
}
THEMES: dict[str, dict] = {
    # Layout themes — typography + ornaments come from the base layout
    "ledger": {
        "base": "ledger", "decoration": None,
        "light": {
            "paper": "#ffffff",
            "panel": "rgba(255, 255, 255, 0.94)",
            "panel_soft": "rgba(244, 241, 236, 0.78)",
            "ink": "#14161a",
            "ink_soft": "#4a4f57",
            "rule": "rgba(26, 28, 34, 0.84)",
            "rule_soft": "rgba(20, 22, 26, 0.14)",
            "shadow": "0 18px 42px rgba(20, 22, 26, 0.08)",
            "accent": "#7a1518",
            "accent_strong": "#7a1518",
        },
        "dark": {**_LAYOUT_DARK, "accent": "#f39c7e", "accent_strong": "#f39c7e"},
    },
    "gazette": {
        "base": "gazette", "decoration": None,
        "light": {
            "paper": "#f6f1e4",
            "panel": "rgba(255, 250, 236, 0.84)",
            "panel_soft": "rgba(255, 250, 236, 0.64)",
            "ink": "#18150f",
            "ink_soft": "#5a5447",
            "rule": "rgba(24, 21, 15, 0.72)",
            "rule_soft": "rgba(24, 21, 15, 0.18)",
            "shadow": "0 18px 42px rgba(38, 28, 14, 0.08)",
            "accent": "#18150f",
            "accent_strong": "#8a6c2d",
        },
        "dark": {
            "paper": "#15120f",
            "panel": "rgba(30, 26, 21, 0.94)",
            "panel_soft": "rgba(55, 47, 39, 0.64)",
            "ink": "#f3e8cf",
            "ink_soft": "#b8ab95",
            "rule": "rgba(243, 232, 207, 0.72)",
            "rule_soft": "rgba(243, 232, 207, 0.18)",
            "shadow": "0 24px 52px rgba(0, 0, 0, 0.58)",
            "accent": "#e7d3a3",
            "accent_strong": "#c7a558",
        },
    },
    "grimoire": {
        "base": "grimoire", "decoration": None,
        "light": {
            "paper": "#f5ead2",
            "panel": "rgba(255, 250, 236, 0.76)",
            "panel_soft": "rgba(233, 216, 174, 0.36)",
            "ink": "#2a1d0f",
            "ink_soft": "#6e5536",
            "rule": "rgba(42, 29, 15, 0.72)",
            "rule_soft": "rgba(42, 29, 15, 0.18)",
            "shadow": "0 20px 48px rgba(42, 29, 15, 0.14)",
            "accent": "#6d1a1a",
            "accent_strong": "#9e7a2b",
        },
        "dark": {
            "paper": "#121117",
            "panel": "rgba(24, 22, 19, 0.95)",
            "panel_soft": "rgba(46, 39, 31, 0.66)",
            "ink": "#f0e0bb",
            "ink_soft": "#aa9777",
            "rule": "rgba(240, 224, 187, 0.72)",
            "rule_soft": "rgba(240, 224, 187, 0.16)",
            "shadow": "0 26px 58px rgba(0, 0, 0, 0.58)",
            "accent": "#e9c26a",
            "accent_strong": "#c79a3a",
        },
    },
    # Curated palettes — each scheme's own light and dark variants.
    # Argument order: paper, panel, panel_soft, ink, ink_soft, accent, accent_strong.
    "dracula": {
        "base": "ledger", "decoration": "dracula",
        # Alucard (the official light variant) / Dracula
        "light": _light("#f1ecd9", "#fffbeb", "#f6f1de", "#1f1f1f", "#5f5a45", "#a3144d", "#644ac9"),
        "dark":  _dark("#191a21", "#282a36", "#303241", "#f8f8f2", "#b6bcd8", "#ff79c6", "#bd93f9"),
    },
    "catppuccin": {
        "base": "ledger", "decoration": "catppuccin",
        # Latte / Mocha
        "light": _light("#dce0e8", "#eff1f5", "#e6e9ef", "#4c4f69", "#5c5f77", "#8839ef", "#ea76cb"),
        "dark":  _dark("#11111b", "#1e1e2e", "#262637", "#cdd6f4", "#a6adc8", "#cba6f7", "#f5c2e7"),
    },
    "nord": {
        "base": "ledger", "decoration": "nord",
        # Snow Storm / Polar Night, Frost accents
        "light": _light("#d8dee9", "#eceff4", "#e5e9f0", "#2e3440", "#4c566a", "#5e81ac", "#81a1c1"),
        "dark":  _dark("#242933", "#2e3440", "#3b4252", "#eceff4", "#c0c8d6", "#88c0d0", "#81a1c1"),
    },
    "hearth": {
        "base": "ledger", "decoration": "hearth",
        "light": _light("#efe6da", "#fcf8f2", "#f5eee4", "#2b211c", "#6b5a4e", "#cc785c", "#915641"),
        "dark":  _dark("#17120f", "#221c18", "#2c2420", "#f1e6d8", "#bba893", "#e8a487", "#d4836a"),
    },
    "solarized": {
        "base": "ledger", "decoration": "solarized",
        "light": _light("#eee8d5", "#fdf6e3", "#f5efdc", "#073642", "#586e75", "#268bd2", "#2aa198"),
        "dark":  _dark("#00212b", "#002b36", "#073642", "#eee8d5", "#93a1a1", "#268bd2", "#2aa198"),
    },
    "everforest": {
        "base": "ledger", "decoration": "everforest",
        "light": _light("#efebd4", "#fdf6e3", "#f4f0d9", "#4a555b", "#5c6a72", "#8da101", "#35a77c"),
        "dark":  _dark("#1e2326", "#2d353b", "#343f44", "#d3c6aa", "#9da9a0", "#a7c080", "#83c092"),
    },
    "gruvbox": {
        "base": "ledger", "decoration": "gruvbox",
        "light": _light("#f2e5bc", "#f9f5d7", "#f5edcb", "#3c3836", "#665c54", "#af3a03", "#b57614"),
        "dark":  _dark("#1d2021", "#282828", "#32302f", "#ebdbb2", "#bdae93", "#fabd2f", "#fe8019"),
    },
    "tokyo-night": {
        "base": "ledger", "decoration": "tokyo-night",
        # Tokyo Night Day / Night
        "light": _light("#d0d5e3", "#e9eaee", "#e1e2e7", "#343b58", "#4f5672", "#2e7de9", "#9854f1"),
        "dark":  _dark("#16161e", "#1a1b26", "#222436", "#c0caf5", "#a9b1d6", "#7aa2f7", "#bb9af7"),
    },
    "one-dark": {
        "base": "ledger", "decoration": "one-dark",
        # One Light / One Dark
        "light": _light("#e5e5e6", "#fafafa", "#f0f0f1", "#383a42", "#5c5f68", "#4078f2", "#a626a4"),
        "dark":  _dark("#1e2227", "#282c34", "#2f343e", "#d7dae0", "#9da5b4", "#61afef", "#c678dd"),
    },
    "rose-pine": {
        "base": "ledger", "decoration": "rose-pine",
        # Dawn / Main
        "light": _light("#f2e9e1", "#fffaf3", "#faf4ed", "#575279", "#6e6a86", "#907aa9", "#d7827e"),
        "dark":  _dark("#191724", "#1f1d2e", "#26233a", "#e0def4", "#908caa", "#c4a7e7", "#ebbcba"),
    },
    "kanagawa": {
        "base": "ledger", "decoration": "kanagawa",
        # Lotus / Wave
        "light": _light("#e7e0bd", "#f7f3dc", "#efe9cc", "#545464", "#6f6f7f", "#4d699b", "#624c83"),
        "dark":  _dark("#16161d", "#1f1f28", "#2a2a37", "#dcd7ba", "#a6a69c", "#7e9cd8", "#957fb8"),
    },
    "ayu": {
        "base": "ledger", "decoration": "ayu",
        # Light / Mirage
        "light": _light("#f0f1f2", "#fcfcfc", "#f5f6f7", "#41464b", "#5c6166", "#fa8d3e", "#f07171"),
        "dark":  _dark("#1a1f29", "#242936", "#2b3140", "#cccac2", "#9a9a95", "#ffcc66", "#ffa659"),
    },
    "material": {
        "base": "ledger", "decoration": "material",
        # Lighter / Ocean
        "light": _light("#e7ecef", "#fafafa", "#f2f4f5", "#263238", "#546e7a", "#6182b8", "#39adb5"),
        "dark":  _dark("#1e272c", "#263238", "#2e3c43", "#eeffff", "#b0bec5", "#82aaff", "#89ddff"),
    },
    # Class themes — ledger baseline + surfaces tinted toward the class color
    **{name: _class_theme_entry(accent) for name, accent in CLASS_THEME_COLORS.items()},
}

# Retired names from when each light/dark variant was its own theme. They still
# resolve (so existing commands keep working) and pick the matching color mode
# when no explicit --mode is given.
THEME_ALIASES: dict[str, tuple[str, str]] = {
    "catppuccin-latte": ("catppuccin", "light"),
    "rose-pine-dawn":   ("rose-pine", "light"),
    "everforest-light": ("everforest", "light"),
    "gruvbox-light":    ("gruvbox", "light"),
    "ayu-light":        ("ayu", "light"),
    "ayu-mirage":       ("ayu", "dark"),
}


def resolve_theme_entry(theme: str | None) -> tuple[str, dict] | None:
    """Resolve theme name (class, curated, layout, alias, or hex) → (label, entry). Returns None if no theme.

    An alias resolves to its target theme's entry plus a ``default_mode`` hint.
    """
    if not theme:
        return None
    if theme in THEMES:
        return theme, dict(THEMES[theme])
    if theme in THEME_ALIASES:
        target, mode = THEME_ALIASES[theme]
        return theme, {**THEMES[target], "default_mode": mode}
    if HEX_COLOR_RE.match(theme):
        normalized = theme if theme.startswith("#") else f"#{theme}"
        return normalized, _class_theme_entry(normalized)
    raise ValueError(f"Unknown theme {theme!r}")


def _mode_backgrounds(palette: dict[str, str], dark: bool) -> tuple[str, str, str]:
    """Opaque paper, page, and panel colors as actually painted (rgba layers flattened)."""
    paper = flatten_color(palette["paper"], "#000000" if dark else "#ffffff")
    panel = flatten_color(palette["panel"], paper)
    panel_soft = flatten_color(palette["panel_soft"], panel)
    return paper, panel, panel_soft


def ensure_contrast(color: str, backgrounds: tuple[str, ...], target: float) -> str:
    """Darken (light surfaces) or lighten (dark surfaces) ``color`` until it meets ``target`` on every background.

    Only HLS lightness moves, so hue and saturation survive. Colors that already
    pass are returned unchanged, so a scheme's own hexes stay wherever they are
    readable.
    """
    if min(contrast_ratio(color, bg) for bg in backgrounds) >= target:
        return color
    direction = -1 if relative_luminance(backgrounds[0]) > 0.18 else 1
    r, g, b = (channel / 255 for channel in _hex_to_rgb(color))
    hue, lightness, saturation = colorsys.rgb_to_hls(r, g, b)
    for step in range(1, 101):
        new_lightness = min(1.0, max(0.0, lightness + direction * step / 100))
        r, g, b = colorsys.hls_to_rgb(hue, new_lightness, saturation)
        candidate = _rgb_to_hex(round(r * 255), round(g * 255), round(b * 255))
        if min(contrast_ratio(candidate, bg) for bg in backgrounds) >= target:
            return candidate
    return "#000000" if direction < 0 else "#ffffff"


def _on_accent(accent: str, paper: str) -> str:
    """Text color for accent-filled buttons and tokens: the paper color if legible, else black or white."""
    if contrast_ratio(paper, accent) >= TEXT_CONTRAST:
        return paper
    return max(("#ffffff", "#111111"), key=lambda ink: contrast_ratio(ink, accent))


def resolve_mode_palette(palette: dict[str, str], dark: bool) -> dict[str, str]:
    """Apply the contrast guardrails to one color mode of a theme."""
    backgrounds = _mode_backgrounds(palette, dark)
    out = dict(palette)
    out["ink_soft"] = ensure_contrast(palette["ink_soft"], backgrounds, TEXT_CONTRAST)
    out["accent"] = ensure_contrast(palette["accent"], backgrounds, TEXT_CONTRAST)
    out["accent_strong"] = ensure_contrast(palette["accent_strong"], backgrounds, GRAPHIC_CONTRAST)
    out["on_accent"] = _on_accent(out["accent"], backgrounds[0])
    return out


def build_theme_palette(entry: dict) -> dict[str, dict[str, str]]:
    """Render-ready palette for a theme entry: both color modes, contrast-checked."""
    return {
        "light": resolve_mode_palette(entry["light"], dark=False),
        "dark": resolve_mode_palette(entry["dark"], dark=True),
    }


# Per-palette flavor on top of the colors: font stacks, the letter-spacing of
# uppercase display text, how strongly the accents glow in the page margins,
# and whether panels get a faint diagonal accent sheen. Glows and sheens are
# mixed from the live --accent variables, so they follow the color mode.
PALETTE_DECORATIONS: dict[str, dict[str, Any]] = {
    "dracula": {
        "fonts": ('"Literata", "Source Serif 4", "Georgia", "Times New Roman", serif',
                  '"Space Grotesk", "Avenir Next Condensed", "Helvetica Neue", sans-serif',
                  '"IBM Plex Sans", "Segoe UI", sans-serif'),
        "tracking": "0.16em", "glow": 18, "sheen": True,
    },
    "catppuccin": {
        "fonts": ('"Fraunces", "Source Serif 4", "Georgia", serif',
                  '"Sora", "Avenir Next", "Helvetica Neue", sans-serif',
                  '"IBM Plex Sans", "Segoe UI", sans-serif'),
        "tracking": "0.14em", "glow": 12, "sheen": True,
    },
    "nord": {
        "fonts": ('"Source Serif 4", "Iowan Old Style", "Georgia", serif',
                  '"IBM Plex Sans Condensed", "IBM Plex Sans", "Helvetica Neue", sans-serif',
                  '"IBM Plex Sans", "Segoe UI", sans-serif'),
        "tracking": "0.18em", "glow": 16, "sheen": False,
    },
    "hearth": {
        "fonts": ('"Tiempos Text", "Source Serif 4", "Georgia", serif',
                  '"Styrene B", "Inter", "Helvetica Neue", sans-serif',
                  '"Styrene B", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.14em", "glow": 16, "sheen": False,
    },
    "solarized": {
        "fonts": ('"Source Serif 4", "Source Serif Pro", "Georgia", serif',
                  '"IBM Plex Mono", "JetBrains Mono", ui-monospace, monospace',
                  '"IBM Plex Sans", "Segoe UI", sans-serif'),
        "tracking": "0.14em", "glow": 12, "sheen": False,
    },
    "everforest": {
        "fonts": ('"Bitter", "Source Serif 4", "Georgia", serif',
                  '"Quicksand", "Comfortaa", "Avenir Next", sans-serif',
                  '"Mulish", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.12em", "glow": 12, "sheen": False,
    },
    "gruvbox": {
        "fonts": ('"Zilla Slab", "Roboto Slab", "Rockwell", "Georgia", serif',
                  '"Zilla Slab", "Roboto Slab", "Rockwell", serif',
                  '"Work Sans", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.08em", "glow": 14, "sheen": True,
    },
    "tokyo-night": {
        "fonts": ('"Spectral", "Source Serif 4", "Georgia", serif',
                  '"Chakra Petch", "Space Grotesk", "Helvetica Neue", sans-serif',
                  '"Inter", "Segoe UI", sans-serif'),
        "tracking": "0.16em", "glow": 14, "sheen": True,
    },
    "one-dark": {
        "fonts": ('"Newsreader", "Source Serif 4", "Georgia", serif',
                  '"Manrope", "Inter", "Helvetica Neue", sans-serif',
                  '"Inter", "Segoe UI", sans-serif'),
        "tracking": "0.14em", "glow": 10, "sheen": False,
    },
    "rose-pine": {
        "fonts": ('"Cormorant Garamond", "EB Garamond", "Georgia", serif',
                  '"Marcellus", "Cormorant Garamond", "Georgia", serif',
                  '"Jost", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.18em", "glow": 14, "sheen": True,
    },
    "kanagawa": {
        "fonts": ('"Shippori Mincho", "Zen Old Mincho", "Source Serif 4", "Georgia", serif',
                  '"Zen Old Mincho", "Shippori Mincho", "Georgia", serif',
                  '"Zen Kaku Gothic New", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.18em", "glow": 16, "sheen": True,
    },
    "ayu": {
        "fonts": ('"Source Serif 4", "Source Serif Pro", "Georgia", serif',
                  '"Rubik", "Manrope", "Inter", "Helvetica Neue", sans-serif',
                  '"Rubik", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.14em", "glow": 14, "sheen": False,
    },
    "material": {
        "fonts": ('"Roboto Slab", "Source Serif 4", "Georgia", serif',
                  '"Roboto Condensed", "Roboto", "Helvetica Neue", sans-serif',
                  '"Roboto", "Inter", "Helvetica Neue", sans-serif'),
        "tracking": "0.12em", "glow": 12, "sheen": False,
    },
    # Class themes keep the ledger typography; they only get the accent glow.
    "class": {"fonts": None, "tracking": None, "glow": 12, "sheen": False},
}
_DISPLAY_SELECTORS = (
    ".dnd-layout-page-title",
    ".dnd-layout-section-title",
    ".dnd-layout-label",
    ".dnd-layout-token",
    ".dnd-layout-summary-card .value",
    ".dnd-layout-mini-stat .value",
    "button",
)


def _sheet_palette_css(palette: str | None) -> str:
    decor = PALETTE_DECORATIONS.get(palette or "")
    if decor is None:
        return ""
    body = f"body.dnd-layout-palette-{palette}"
    glow = decor["glow"]
    font_vars = ""
    if decor["fonts"]:
        serif, display, sans = decor["fonts"]
        font_vars = f"--serif: {serif};\n          --display: {display};\n          --sans: {sans};\n          "
    css = f"""
        {body} {{
          {font_vars}background:
            radial-gradient(circle at 14% 8%, color-mix(in srgb, var(--accent) {glow}%, transparent), transparent 38%),
            radial-gradient(circle at 86% 92%, color-mix(in srgb, var(--accent-strong) {round(glow * 0.7)}%, transparent), transparent 40%),
            var(--paper);
        }}
        """
    if decor["tracking"]:
        selectors = ",\n        ".join(f"{body} {sel}" for sel in _DISPLAY_SELECTORS)
        css += f"""
        {selectors} {{
          font-family: var(--display);
          letter-spacing: {decor["tracking"]};
          text-transform: uppercase;
        }}
        """
    if decor["sheen"]:
        css += f"""
        {body} .dnd-layout-panel::before {{
          content: "";
          position: absolute;
          inset: 0;
          background: linear-gradient(135deg, color-mix(in srgb, var(--accent) 7%, transparent), transparent 42%);
          pointer-events: none;
        }}
        @media print {{
          {body}[data-theme="light"] .dnd-layout-panel::before {{ display: none; }}
        }}
        """
    return css


# Open-licensed fonts (see fonts/licenses/) are inlined into each sheet so it
# looks the same on every machine, offline and in PDF export. Rebuild the set
# with tools/fetch_fonts.py.
FONTS_DIR = Path(__file__).resolve().parent / "fonts"
_FONT_ROLES = ("serif", "display", "sans", "mono")
_FONT_STACK_RE = re.compile(r"--(serif|display|sans|mono):\s*([^;]+);")


@lru_cache(maxsize=1)
def _font_manifest() -> dict[str, Any]:
    try:
        return json.loads((FONTS_DIR / "fonts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def theme_font_families(style: str, palette: str | None) -> list[str]:
    """Bundled families a theme renders with: the first bundled family of each font role's stack."""
    stacks: dict[str, str] = {}
    for role, stack in _FONT_STACK_RE.findall(_sheet_theme_css(style)):
        stacks.setdefault(role, stack)  # the first declaration is the layout's :root
    decor = PALETTE_DECORATIONS.get(palette or "")
    if decor and decor["fonts"]:
        stacks.update(zip(("serif", "display", "sans"), decor["fonts"], strict=True))
    manifest = _font_manifest()
    families: list[str] = []
    for role in _FONT_ROLES:
        for family in (part.strip().strip("\"'") for part in stacks.get(role, "").split(",")):
            if family in manifest:
                if family not in families:
                    families.append(family)
                break
    return families


@cache
def _font_face_css(family: str) -> str:
    rules = []
    for face in _font_manifest()[family]["faces"]:
        data = base64.b64encode((FONTS_DIR / face["file"]).read_bytes()).decode("ascii")
        rules.append(
            f'@font-face {{ font-family: "{family}"; font-style: {face["style"]}; '
            f'font-weight: {face["weight"]}; font-display: block; '
            f'src: url(data:font/woff2;base64,{data}) format("woff2"); }}'
        )
    return "\n".join(rules)


def embedded_font_css(style: str, palette: str | None) -> str:
    """@font-face rules (base64 WOFF2) for the fonts this theme uses; empty if fonts are not bundled."""
    return "\n".join(_font_face_css(family) for family in theme_font_families(style, palette))


def _sheet_theme_css(style: str) -> str:
    if style == "gazette":
        return r"""
        :root {
          --paper: #f6f1e4;
          --panel: rgba(255, 250, 236, 0.84);
          --panel-soft: rgba(255, 250, 236, 0.64);
          --ink: #18150f;
          --ink-soft: #5a5447;
          --accent: #18150f;
          --accent-strong: #8a6c2d;
          --rule: rgba(24, 21, 15, 0.72);
          --rule-soft: rgba(24, 21, 15, 0.18);
          --shadow: 0 18px 42px rgba(38, 28, 14, 0.08);
          --serif: "EB Garamond", "Libre Caslon Text", "Old Standard TT", "Times New Roman", serif;
          --display: "Playfair Display", "EB Garamond", "Times New Roman", serif;
          --sans: "Source Sans 3", "Helvetica Neue", Arial, sans-serif;
          --mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, monospace;
          --radius: 10px;
        }
        body {
          background: var(--paper);
          background-image:
            radial-gradient(circle at 18% 12%, rgba(138, 108, 45, 0.06), transparent 36%),
            radial-gradient(circle at 84% 88%, rgba(24, 21, 15, 0.04), transparent 42%);
        }
        .dnd-layout-page::before,
        .dnd-layout-panel::before {
          content: "";
          position: absolute;
          inset: 6px;
          border: 1px solid var(--rule-soft);
          pointer-events: none;
          border-radius: calc(var(--radius) - 4px);
        }
        .dnd-layout-section-title,
        .dnd-layout-page-title,
        .dnd-layout-label,
        .dnd-layout-token,
        .dnd-layout-summary-card .value,
        .dnd-layout-mini-stat .value,
        button {
          font-family: var(--display);
          letter-spacing: 0.18em;
          text-transform: uppercase;
        }
        .dnd-layout-shell::before,
        .dnd-layout-shell::after {
          content: "";
          position: absolute;
          left: 32px;
          right: 32px;
          height: 1px;
          background: linear-gradient(90deg, transparent, rgba(24, 21, 15, 0.18), transparent);
          pointer-events: none;
        }
        .dnd-layout-shell::before { top: 16px; }
        .dnd-layout-shell::after { bottom: 16px; }
        """
    if style == "grimoire":
        return r"""
        :root {
          --paper: #f5ead2;
          --panel: rgba(255, 250, 236, 0.76);
          --panel-soft: rgba(233, 216, 174, 0.36);
          --ink: #2a1d0f;
          --ink-soft: #6e5536;
          --accent: #6d1a1a;
          --accent-strong: #9e7a2b;
          --rule: rgba(42, 29, 15, 0.72);
          --rule-soft: rgba(42, 29, 15, 0.18);
          --shadow: 0 20px 48px rgba(42, 29, 15, 0.14);
          --serif: "Cormorant Garamond", "EB Garamond", "Garamond", "Times New Roman", serif;
          --display: "Cinzel", "Trajan Pro", "Cormorant Garamond", serif;
          --sans: "Inter", "Helvetica Neue", Arial, sans-serif;
          --mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, monospace;
          --radius: 16px;
        }
        body {
          background: var(--paper);
          background-image:
            radial-gradient(circle at 18% 12%, rgba(158, 122, 43, 0.15), transparent 42%),
            radial-gradient(circle at 85% 88%, rgba(109, 26, 26, 0.08), transparent 45%),
            radial-gradient(circle at 50% 50%, rgba(42, 29, 15, 0.035), transparent 60%);
        }
        .dnd-layout-page::after {
          content: "✦";
          position: absolute;
          top: 12px;
          right: 18px;
          color: var(--accent-strong);
          font-size: 14px;
          opacity: 0.72;
          pointer-events: none;
        }
        .dnd-layout-page-title,
        .dnd-layout-section-title,
        .dnd-layout-label,
        .dnd-layout-token,
        .dnd-layout-summary-card .value,
        .dnd-layout-mini-stat .value,
        button {
          font-family: var(--display);
          letter-spacing: 0.16em;
          text-transform: uppercase;
        }
        .dnd-layout-shell::before,
        .dnd-layout-shell::after {
          content: "";
          position: absolute;
          left: 30px;
          right: 30px;
          height: 3px;
          background: linear-gradient(90deg, transparent, var(--accent-strong) 20%, var(--accent-strong) 80%, transparent);
          opacity: 0.58;
          pointer-events: none;
        }
        .dnd-layout-shell::before { top: 20px; }
        .dnd-layout-shell::after { bottom: 20px; }
        """
    return r"""
    :root {
      --paper: #ffffff;
      --panel: rgba(255, 255, 255, 0.94);
      --panel-soft: rgba(244, 241, 236, 0.78);
      --ink: #14161a;
      --ink-soft: #4a4f57;
      --accent: #7a1518;
      --accent-strong: #7a1518;
      --rule: rgba(26, 28, 34, 0.84);
      --rule-soft: rgba(20, 22, 26, 0.14);
      --shadow: 0 18px 42px rgba(20, 22, 26, 0.08);
      --serif: "Source Serif 4", "Source Serif Pro", "Georgia", "Times New Roman", serif;
      --display: "Source Serif 4", "Source Serif Pro", "Georgia", "Times New Roman", serif;
      --sans: "Inter", "Helvetica Neue", Arial, sans-serif;
      --mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, monospace;
      --radius: 18px;
    }
    body {
      background:
        linear-gradient(180deg, rgba(122, 21, 24, 0.03), transparent 220px),
        var(--paper);
    }
    .dnd-layout-page-title,
    .dnd-layout-section-title,
    .dnd-layout-label,
    .dnd-layout-token,
    button {
      font-family: var(--sans);
      letter-spacing: 0.18em;
      text-transform: uppercase;
    }
    """
