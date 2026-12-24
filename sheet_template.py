"""HTML, CSS, and JavaScript of the generated dnd5e sheet."""

from __future__ import annotations

import html
import json
import math
import re
import textwrap
from typing import Any

import emblems
from dnd5e_formulas import slugify, to_int
from dnd5e_rules import (
    ARMOR_PROF_LABELS,
    is_pool_resource,
    is_spendable_resource,
    signed,
)
from sheet_motion import MOTION_CSS, long_rest_button, motion_control, motion_script
from themes import (
    THEMES,
    _sheet_palette_css,
    _sheet_theme_css,
    build_theme_palette,
    embedded_font_css,
)
from version import APP_STORAGE_VERSION, APP_VERSION


def esc(text: Any) -> str:
    return html.escape("" if text is None else str(text))


def render_reference_anchor(label: str, source: str = "") -> str:
    label_html = esc(label)
    if source:
        return f'{label_html} <span class="source-note">{esc(source)}</span>'
    return label_html


def render_tracker_pips(count: int, key_prefix: str, class_name: str = "diamond") -> str:
    if count <= 0:
        return '<span class="no-pips">—</span>'
    return "".join(
        f'''
        <label class="slot-pip {esc(class_name)}">
          <input type="checkbox" data-persist="{esc(f"{key_prefix}-{index}")}">
          <span></span>
        </label>
        '''
        for index in range(1, count + 1)
    )


def render_v2_field(
    value: Any,
    key: str,
    class_name: str,
    multiline: bool = False,
    numeric: bool = False,
    print_value: Any | None = None,
) -> str:
    print_attr = "" if print_value is None else f' data-print-value="{esc(print_value)}"'
    if multiline:
        # A textarea is one unbreakable box in print, so long text would jump to a
        # new page or be cut mid-line. The twin is what gets printed; the sheet
        # script keeps it in step with edits.
        return (
            f'<textarea class="v2-field {esc(class_name)}" data-persist="{esc(key)}"{print_attr}>{esc(value)}</textarea>'
            f'<div class="print-text {esc(class_name)}" data-print-for="{esc(key)}" aria-hidden="true">{esc(value)}</div>'
        )
    if numeric:
        return (
            f'<input class="v2-field {esc(class_name)}" type="text" inputmode="numeric" '
            f'pattern="[0-9+\\-]*" autocomplete="off" spellcheck="false" '
            f'data-persist="{esc(key)}" value="{esc(value)}"{print_attr}>'
        )
    return f'<input class="v2-field {esc(class_name)}" type="text" data-persist="{esc(key)}" value="{esc(value)}"{print_attr}>'


def assign_tracker_keys(groups: dict[str, list[dict[str, Any]]], sheet_id: str) -> None:
    """Give every feature a storage key built from its identity, not its position.

    Positions shift when a level-up adds a feature, which would move spent uses
    onto whatever took the old place.
    """
    seen: dict[str, int] = {}
    for group, entries in groups.items():
        for entry in entries:
            base = f"{sheet_id}-feature-{slugify(group)}-{slugify(entry.get('identifier') or entry['name'])}"
            seen[base] = seen.get(base, 0) + 1
            entry["tracker_key"] = base if seen[base] == 1 else f"{base}-{seen[base]}"


def _returns_on_long_rest(uses: dict[str, Any]) -> bool:
    """Whether all uses come back. A short rest and a new day are part of a long rest."""
    recovery = uses.get("recovery")
    if not isinstance(recovery, list):  # exports from before dnd5e 4.0
        return uses.get("per") in ("lr", "sr", "day")
    periods = {entry.get("period") for entry in recovery if entry.get("type", "recoverAll") == "recoverAll"}
    return bool(periods & {"lr", "sr", "day", "dawn", "dusk"})


def render_v2_list(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return ""
    rows = []
    for entry in entries:
        suffix_html = ""
        if is_spendable_resource(entry):
            count = to_int(entry.get("uses_max"))
            key_prefix = entry["tracker_key"]
            rest = " data-long-rest" if _returns_on_long_rest(entry["uses"]) else ""
            if is_pool_resource(entry):
                pool_key = esc(f"{key_prefix}-pool")
                suffix_html = (
                    f' <span class="feature-pool"{rest}>'
                    f'<input class="feature-pool-input" type="number" min="0" max="{count}" '
                    f'inputmode="numeric" data-persist="{pool_key}" value="{count}">'
                    f'<span class="feature-pool-sep">/</span>'
                    f'<span class="feature-pool-max">{count}</span>'
                    f'</span>'
                )
            else:
                suffix_html = f' <span class="feature-uses"{rest}>{render_tracker_pips(count, key_prefix)}</span>'
        rows.append(
            f'<li>{render_reference_anchor(entry["name"])}{suffix_html}</li>'
        )
    return "<ul>" + "".join(rows) + "</ul>"


def render_attack_damage_cell(damage: str) -> str:
    text = str(damage or "").strip()
    match = re.match(r"^(.*\d)\s+([A-Za-z][A-Za-z/ ]*)$", text)
    if not match:
        return esc(text)
    roll, damage_type = match.groups()
    return (
        f'<span class="dnd-layout-damage-roll">{esc(roll)}</span> '
        f'<span class="dnd-layout-damage-type">{esc(damage_type.strip())}</span>'
    )


def render_v2_attack_rows(attacks: list[dict[str, Any]], min_rows: int = 0) -> str:
    rows = []
    for attack in attacks:
        rows.append(
            f'''
            <tr>
              <td>{esc(attack["name"])}</td>
              <td>{esc(attack["attack_bonus"])}</td>
              <td>{render_attack_damage_cell(attack["damage"])}</td>
              <td>{esc(attack["notes"])}</td>
            </tr>
            '''
        )
    while len(rows) < min_rows:
        rows.append('<tr><td>&nbsp;</td><td></td><td></td><td></td></tr>')
    return "".join(rows)


def render_v2_spell_rows(spells: list[dict[str, Any]]) -> str:
    # A few blank rows for spells learned later, unless the list is long already.
    row_count = len(spells) if len(spells) >= 24 else max(len(spells) + 3, 10)
    rows = []
    for spell in spells:
        props = spell.get("components", "")
        note_badges = [badge for badge in spell["badges"] if badge in {"Always", "Prepared", "Innate", "At Will", "Ritual only"}]
        note_text = ", ".join(note_badges) or spell["school"]
        flag_specs = [
            ("Concentration", "Concentration" in props),
            ("Ritual", "Ritual" in props),
            ("Material", "M" in props),
        ]
        flag_html = "".join(
            f'<span class="spell-flag {"on" if active else "off"}">{esc(label)}</span>'
            for label, active in flag_specs
        )
        rows.append(
            f'''
            <tr>
              <td>{esc("C" if spell["level"] == 0 else spell["level"])}</td>
              <td>{render_reference_anchor(spell["name"])}</td>
              <td>{esc(spell["activation"])}</td>
              <td>{esc(spell["range"])}</td>
              <td><div class="spell-flags">{flag_html}</div></td>
              <td>{esc(note_text)}</td>
            </tr>
            '''
        )
    while len(rows) < row_count:
        rows.append('<tr><td>&nbsp;</td><td></td><td></td><td></td><td></td><td></td></tr>')
    return "".join(rows)


PAPER_PROFILES = {
    "a4": "size: A4; margin: 9mm;",
    "letter": "size: Letter; margin: 0.35in;",
}

# Letter is 18 mm shorter than A4. Without this, the ability column of the themes
# with wide typefaces is taller than the page and moves to page two.
LETTER_PRINT_CSS = """
    @media print {
      .dnd-layout-ability-card { padding: 5px 8px; }
      .ability-heading { margin-bottom: 3px; padding-bottom: 3px; }
      .ability-skill-group { margin-top: 3px; padding-top: 3px; }
      .ability-skill-list { gap: 1px; }
      .ability-save, .ability-skill-list { line-height: 1.12; }
    }
"""


def render_spell_library(library: dict[int, list[str]]) -> str:
    """Known or spellbook spells that are not prepared, one line per level."""
    if not library:
        return ""
    lines = "".join(
        f'<div class="dnd-layout-note-line"><strong>Level {level}:</strong> {esc(", ".join(names))}</div>'
        for level, names in sorted(library.items())
    )
    return f'''
          <div class="dnd-layout-spell-library">
            <div class="dnd-layout-subtitle">Not Prepared</div>
            {lines}
          </div>'''


GROUP_TITLES = {"Class Features": "Class Features", "Ancestry": "Species Traits", "Feats": "Feats"}


def _description_entry(name: str, detail: str, text: str) -> str:
    detail_html = f'<div class="dnd-layout-description-detail">{esc(detail)}</div>' if detail else ""
    return (
        f'<article class="dnd-layout-description"><h4>{esc(name)}</h4>{detail_html}<p>{esc(text)}</p></article>'
    )


def render_descriptions_page(data: dict[str, Any], emblem: str) -> str:
    """Optional rules text for features and spells (``--descriptions``)."""
    sections = []
    for title, entries in data["feature_groups"].items():
        body = "".join(
            _description_entry(entry["name"], "", entry["summary"]) for entry in entries if entry.get("summary")
        )
        if body:
            sections.append((GROUP_TITLES.get(title, title), body))
    spells = data["active_spells"] + data["library_spells"]
    body = "".join(
        _description_entry(
            spell["name"],
            " · ".join(part for part in (
                f"Level {spell['level']}" if spell["level"] else "Cantrip",
                spell["school"], spell["activation"], spell["range"], spell["duration"], spell["components"],
            ) if part),
            spell["summary"],
        )
        for spell in sorted(spells, key=lambda spell: (spell["level"], spell["name"])) if spell.get("summary")
    )
    if body:
        sections.append(("Spells", body))
    if not sections:
        return ""
    panels = "".join(
        f'''
        <section class="dnd-layout-panel dnd-layout-breakable-panel">
          <div class="dnd-layout-section-title">{esc(title)}</div>
          <div class="dnd-layout-description-list">{body}</div>
        </section>'''
        for title, body in sections
    )
    return f'''
      <section class="dnd-layout-page dnd-layout-extra-page">
        <div class="dnd-layout-page-head">
          <div><div class="dnd-layout-page-title">Descriptions</div></div>
          {emblem}
        </div>
        <div class="dnd-layout-extra-panels">{panels}</div>
      </section>'''


# Most entries each list shows on page one, and how few it may shrink to when
# the page is full. The rest moves to a "Continued" page: nothing is left out.
PAGE_ONE_LIMITS = {"attacks": (5, 3), "Feats": (10, 5), "Ancestry": (10, 5), "Class Features": (12, 6)}
# Printed height next to the ability scores, in mm.
PAGE_ONE_HEIGHT = {"a4": 190, "letter": 166}
# How much taller, in mm, a full first page gets with the typefaces of these looks.
TALL_TYPEFACES = {"kanagawa": 10, "dracula": 8, "tokyo-night": 4, "grimoire": 4, "nord": 3, "solarized": 3, "gazette": 2}
# The training panel without its text lines: title, armor tokens, coin purse.
TRAINING_FRAME = 34


def page_one_limits(data: dict[str, Any], training_lines: list[str], paper: str, look: str = "") -> dict[str, int]:
    """How many entries of each list fit on the first printed page."""
    counts = {"attacks": len(data["attacks"])}
    counts |= {group: len(data["feature_groups"].get(group, [])) for group in PAGE_ONE_LIMITS if group != "attacks"}
    shown = {key: min(counts[key], most) for key, (most, _least) in PAGE_ONE_LIMITS.items()}
    room = PAGE_ONE_HEIGHT[paper] - TALL_TYPEFACES.get(look, 0)

    def lines(text: str, width: int) -> int:
        return max(1, len(textwrap.wrap(text, width)))

    def list_lines(group: str) -> list[int]:
        entries = data["feature_groups"].get(group, [])[:shown[group]]
        # Each tracker mark takes about the width of two letters.
        return [lines(entry["name"] + " " + "xx" * min(entry["uses_max"], 12), 23) for entry in entries]

    def height() -> float:
        rows = [max(lines(attack["notes"], 19), lines(attack["name"], 14), lines(attack["damage"], 16))
                for attack in data["attacks"][:shown["attacks"]]]
        attacks = sum(2.4 + 3.1 * count for count in rows) + 5.5 * max(0, 3 - len(rows))
        class_lines = list_lines("Class Features")
        # Two columns: a two-line entry cannot be split between them.
        class_height = math.ceil(sum(class_lines) / 2) + (1 if max(class_lines, default=1) > 1 else 0)
        features = 4.3 * (class_height + max(sum(list_lines("Feats")), sum(list_lines("Ancestry")), 1))
        training = 4.6 * sum(math.ceil(len(line) / 56) for line in training_lines)
        return 12 + attacks + 28 + features + TRAINING_FRAME + training + 10  # panel frames and gaps

    full = dict(shown)
    for key, (_most, least) in PAGE_ONE_LIMITS.items():
        while shown[key] > least and height() > room:
            shown[key] -= 1
    if height() <= room:
        return shown | {"training": 1}
    # Too much even with short lists. Move the training panel in one piece, so
    # the browser does not break the page wherever it likes.
    training_lines = []
    shown |= full
    for key, (_most, least) in PAGE_ONE_LIMITS.items():
        while shown[key] > least and height() - TRAINING_FRAME > room:
            shown[key] -= 1
    return shown | {"training": 0}


def render_continued_page(data: dict[str, Any], limits: dict[str, int], training_panel: str, emblem: str) -> str:
    """Attacks and features that did not fit on page one."""
    panels = []
    attacks = data["attacks"][limits["attacks"]:]
    if attacks:
        panels.append(("Weapons & Damage Cantrips", "",
                       f'<table class="dnd-layout-table dnd-layout-attack-table"><tbody>{render_v2_attack_rows(attacks)}</tbody></table>'))
    for group, title in GROUP_TITLES.items():
        rest = data["feature_groups"].get(group, [])[limits[group]:]
        if rest:
            panels.append((title, " dnd-layout-tall-panel", render_v2_list(rest)))
    if limits["training"]:
        training_panel = ""
    if not panels and not training_panel:
        return ""
    body = training_panel + "".join(
        f'''
        <section class="dnd-layout-panel dnd-layout-breakable-panel{extra}">
          <div class="dnd-layout-section-title">{esc(title)}</div>
          {content}
        </section>'''
        for title, extra, content in panels
    )
    return f'''
      <section class="dnd-layout-page dnd-layout-extra-page">
        <div class="dnd-layout-page-head">
          <div><div class="dnd-layout-page-title">Attacks & Features, Continued</div></div>
          {emblem}
        </div>
        <div class="dnd-layout-extra-panels">{body}</div>
      </section>'''


def render_notices(notices: list[str]) -> str:
    """On-screen list of what the export did not contain or the sheet could not work out."""
    if not notices:
        return ""
    items = "".join(f"<li>{esc(notice)}</li>" for notice in notices)
    return f'''
      <aside class="dnd-layout-notices screen-only">
        <strong>Check these against Foundry</strong>
        <ul>{items}</ul>
      </aside>'''


def render_dnd_layout_template(data: dict[str, Any], sheet_id: str, style: str = "ledger", palette: str | None = None, paper: str = "a4") -> str:
    def field(
        value: Any,
        key: str,
        class_name: str,
        multiline: bool = False,
        numeric: bool = False,
        print_value: Any | None = None,
    ) -> str:
        return render_v2_field(value, key, class_name, multiline=multiline, numeric=numeric, print_value=print_value)

    def blank_zero(value: Any) -> Any:
        return "" if value in (None, "", 0, 0.0, "0") else value

    emblem = emblems.emblem_svg(data.get("class_slug"), "dnd-layout-emblem")

    save_map = {row["label"]: row for row in data["saving_throw_rows"]}
    skills_by_ability: dict[str, list[dict[str, Any]]] = {}
    for row in data["skill_rows"]:
        skills_by_ability.setdefault(row["ability"].lower(), []).append(row)

    ability_cards = []
    for row in data["ability_rows"]:
        code = row["code"].lower()
        save_row = save_map.get(row["label"], {"bonus": "+0", "proficient": False})
        skill_items = "".join(
            f'''
            <li>
              <span class="ability-skill-mark">{"●" if skill["proficient"] else "○"}</span>
              <span class="ability-skill-name">{esc(skill["label"])}</span>
              <span class="ability-skill-bonus">{esc(skill["bonus"])}</span>
            </li>
            '''
            for skill in skills_by_ability.get(code, [])
        ) or '<li class="ability-empty"><span class="ability-skill-name">No keyed skills</span><span class="ability-skill-bonus">—</span></li>'
        ability_cards.append(
            f'''
            <article class="dnd-layout-ability-card">
              <div class="ability-heading">
                <span class="ability-name">{esc(row["label"])}</span>
              </div>
              <div class="ability-core">
                <div class="ability-mod">{esc(row["mod"])}</div>
                <div class="ability-score-wrap">
                  <span class="ability-score-label">Score</span>
                  <span class="ability-score">{esc(row["score"])}</span>
                </div>
              </div>
              <div class="ability-save">
                <span class="ability-skill-mark">{"●" if save_row["proficient"] else "○"}</span>
                <span class="ability-skill-name">Saving Throw</span>
                <strong>{esc(save_row["bonus"])}</strong>
              </div>
              <div class="ability-skill-group">
                <ul class="ability-skill-list">{skill_items}</ul>
              </div>
            </article>
            '''
        )

    slots = {slot["key"]: slot for slot in data["slot_defaults"]}
    slots = {f"l{level}": {"label": f"Level {level}", "value": 0} for level in range(1, 10)} | slots
    slot_rows = [
        f'''
            <div class="dnd-layout-slot-row">
              <span class="slot-level">{esc(slot["label"])}</span>
              <span class="slot-pips">{render_tracker_pips(slot["value"], f"{sheet_id}-dnd-layout-slot-{key}")}</span>
            </div>
            '''
        for key, slot in slots.items()
    ]

    groups = data["feature_groups"]
    assign_tracker_keys(groups, sheet_id)

    armor_training = "".join(
        f'<span class="dnd-layout-token {"active" if code in data["armor_training"] else ""}">{esc(label)}</span>'
        for code, label in ARMOR_PROF_LABELS.items()
    )
    training_lines = [
        ("Weapons", ", ".join(data["weapon_proficiencies"]) or "None"),
        ("Mastery", ", ".join(data["weapon_masteries"])),
        ("Tools", ", ".join(row["label"] for row in data["tool_rows"]) or "None"),
        ("Languages", ", ".join(data["languages"]) or "None"),
        *((label, ", ".join(entries)) for label, entries in data["defenses"]),
    ]
    training_html = "".join(
        f'<div class="dnd-layout-note-line"><strong>{esc(label)}:</strong> {esc(text)}</div>'
        for label, text in training_lines if text
    )
    passive_line = f'Passive Perception {data["passive_perception"]} · Passive Insight {data["passive_insight"]} · Passive Investigation {data["passive_investigation"]}'
    units = data["speed_units"]
    senses_line = " · ".join(
        [f"Speed {data['speed']} {units}"]
        + [f"{kind.title()} {value} {units}" for kind, value in data["other_speeds"].items()]
        + [f"{kind.title()} {value} {units}" for kind, value in data["senses"].items()]
    )

    limits = page_one_limits(
        data, [f"{label}: {text}" for label, text in training_lines if text] + [passive_line, senses_line],
        paper, palette or style)

    def page_one_list(group: str, empty: str) -> str:
        return render_v2_list(groups.get(group, [])[:limits[group]]) or f'<p class="muted">{empty}</p>'

    class_features_html = page_one_list("Class Features", "No class features exported.")
    species_traits_html = page_one_list("Ancestry", "No ancestry traits exported.")
    feats_html = page_one_list("Feats", "No feats exported.")

    backstory_text = "\n".join(
        section
        for section in [
            data["notes"]["traits"],
            data["notes"]["ideal"],
            data["notes"]["bond"],
            data["notes"]["flaw"],
            data["notes"]["biography"],
        ]
        if section
    )
    equipment_text = "\n".join(
        f"{item['quantity']}x {item['name']}"
        + (f" ({item['container']})" if item["container"] else "")
        + (f" · {item['attunement']}" if item["attunement"] else "")
        for item in sorted(data["inventory"], key=lambda row: (row["container"], row["name"]))
    )
    coin_fields = "".join(
        f'<label class="dnd-layout-coin-card"><span class="dnd-layout-label">{esc(code.upper())}</span>{field(data["currency_counts"][code], f"dnd-layout-coin-{code}", "dnd-layout-input", numeric=True)}</label>'
        for code in ["cp", "sp", "ep", "gp", "pp"]
    )
    training_panel = f'''
            <section class="dnd-layout-panel dnd-layout-training-panel">
              <div class="dnd-layout-section-title">Training & Senses</div>
              <div class="dnd-layout-token-row">{armor_training}</div>
              {training_html}
              <div class="dnd-layout-note-line">{esc(passive_line)}</div>
              <div class="dnd-layout-note-line">{esc(senses_line)}</div>
              <div class="dnd-layout-inline-divider"></div>
              <div class="dnd-layout-subtitle">Coin Purse</div>
              <div class="dnd-layout-coin-grid dnd-layout-coin-grid-compact">{coin_fields}</div>
            </section>'''

    spellcasting_section_html = ""
    if data["is_spellcaster"]:
        spellcasting_section_html = f"""
      <section class="dnd-layout-page dnd-layout-spell-page">
        <div class="dnd-layout-page-head">
          <div>
            <div class="dnd-layout-page-title">Spellcasting</div>
          </div>
          {emblem}
        </div>

        <section class="dnd-layout-spell-summary">
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Spellcasting</span>
            <div class="value">{esc(data["spell_ability"])}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Modifier</span>
            <div class="value">{esc(signed(data["spell_mod"]))}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Save DC</span>
            <div class="value">{esc(data["spell_dc"] if data["spell_dc"] is not None else "—")}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Spell Attack</span>
            <div class="value">{esc(signed(data["spell_attack"]) if data["spell_attack"] is not None else "—")}</div>
          </article>
        </section>

        <section class="dnd-layout-panel">
          <div class="dnd-layout-section-title">Spell Slots</div>
          <div class="dnd-layout-slot-grid">{''.join(slot_rows)}</div>
        </section>

        <section class="dnd-layout-panel dnd-layout-spellbook-panel dnd-layout-breakable-panel">
          <div class="dnd-layout-section-title">Prepared Spells</div>
          <div class="dnd-layout-spell-legend">
            <span class="spell-flag on">Concentration</span>
            <span class="spell-flag on">Ritual</span>
            <span class="spell-flag on">Material</span>
          </div>
          <table class="dnd-layout-table dnd-layout-spell-table">
            <tbody>{render_v2_spell_rows(data["active_spells"])}</tbody>
          </table>{render_spell_library(data["spell_library"])}
        </section>
      </section>
"""

    body = f"""
    <div class="dnd-layout-shell">
      <div class="dnd-layout-toolbar screen-only">
        <div class="dnd-layout-toolbar-copy">{esc(data["name"])} · dnd-layout/{esc(style)} · {data["reference_counts"]["spells"]} spell refs · {data["reference_counts"]["features"]} feature refs</div>
        <div class="dnd-layout-toolbar-actions">
          <button type="button" id="print-dnd-layout">Print / Save PDF</button>
          <button type="button" id="reset-dnd-layout" class="secondary">Reset Trackers</button>
        </div>
      </div>
      {render_notices(data["notices"])}
      <aside class="dnd-layout-notices screen-only" id="stale-dnd-layout" hidden>
        <strong>This character was exported again since you edited these boxes</strong>
        <ul></ul>
      </aside>

      <section class="dnd-layout-page">
        <div class="dnd-layout-page-head">
          <span class="dnd-layout-attribution">@stravinci.pt</span>
          <div>
            <div class="dnd-layout-page-title">{esc(data["name"])}</div>
            <div class="dnd-layout-page-subtitle">{esc(data["class_line"])}{(' · ' + esc(data["subclass"])) if data["subclass"] else ''}</div>
          </div>
          {emblem}
        </div>

        <div class="dnd-layout-header-grid">
          <section class="dnd-layout-panel dnd-layout-identity-panel">
            <div class="dnd-layout-section-title">Identity</div>
            <div class="dnd-layout-identity-grid">
              <label class="dnd-layout-field-card full">
                <span class="dnd-layout-label">Character Name</span>
                {field(data["name"], "dnd-layout-name", "dnd-layout-input")}
              </label>
              <label class="dnd-layout-field-card">
                <span class="dnd-layout-label">Background</span>
                {field(data["background"], "dnd-layout-background", "dnd-layout-input")}
              </label>
              <label class="dnd-layout-field-card">
                <span class="dnd-layout-label">Class</span>
                {field(data["class_line"], "dnd-layout-class", "dnd-layout-input")}
              </label>
              <label class="dnd-layout-field-card">
                <span class="dnd-layout-label">Species</span>
                {field(data["species"], "dnd-layout-species", "dnd-layout-input")}
              </label>
              <label class="dnd-layout-field-card">
                <span class="dnd-layout-label">Subclass</span>
                {field(data["subclass"], "dnd-layout-subclass", "dnd-layout-input")}
              </label>
            </div>
          </section>

          <section class="dnd-layout-panel dnd-layout-pill-panel dnd-layout-level-panel">
            <div class="dnd-layout-section-title">Level</div>
            <div class="dnd-layout-pill-value">{field(data["level"], "dnd-layout-level", "dnd-layout-pill-input", numeric=True)}</div>
            <label class="dnd-layout-mini-field">
              <span class="dnd-layout-label">XP</span>
              {field(data["xp"] or "", "dnd-layout-xp", "dnd-layout-input small", numeric=True)}
            </label>
          </section>

          <section class="dnd-layout-panel dnd-layout-pill-panel dnd-layout-armor-panel">
            <div class="dnd-layout-section-title">Armor</div>
            <div class="dnd-layout-pill-number">{esc(data["ac"])}</div>
            <div class="dnd-layout-mini-stat dnd-layout-armor-shield">
              <span class="dnd-layout-armor-shield-label">Shield</span>
              <span class="value">{esc(f"+{data['shield_bonus']}" if data['shield_bonus'] else "—")}</span>
            </div>
          </section>

          <section class="dnd-layout-panel dnd-layout-health-panel">
            <div class="dnd-layout-section-title">Hit Points</div>
            <div class="dnd-layout-health-grid">
              <label class="dnd-layout-mini-field dnd-layout-health-field">
                <span class="dnd-layout-label">Current</span>
                {field(data["hp_value"], "dnd-layout-hp-current", "dnd-layout-input", numeric=True, print_value="")}
              </label>
              <label class="dnd-layout-mini-field dnd-layout-health-field">
                <span class="dnd-layout-label">Temp</span>
                {field(blank_zero(data["temp_hp"]), "dnd-layout-hp-temp", "dnd-layout-input", numeric=True)}
              </label>
              <label class="dnd-layout-mini-field dnd-layout-health-field">
                <span class="dnd-layout-label">Max</span>
                {field(data["hp_max"], "dnd-layout-hp-max", "dnd-layout-input", numeric=True)}
              </label>
            </div>
            <div class="dnd-layout-hp-tools screen-only">
              <div class="dnd-layout-hp-bar"><i></i></div>
              <div class="dnd-layout-hp-actions">
                <input type="text" inputmode="numeric" value="1" aria-label="Hit points to remove or restore">
                <button type="button" data-hp="damage">Damage</button>
                <button type="button" data-hp="heal">Heal</button>
                <button type="button" data-hp="max" title="Restore all hit points">Max</button>
              </div>
            </div>
          </section>

          <section class="dnd-layout-panel dnd-layout-hitdice-panel">
            <div class="dnd-layout-section-title">Hit Dice / Death Saves</div>
            <div class="dnd-layout-hitdice-grid">
              <label class="dnd-layout-mini-field dnd-layout-hitdice-field">
                <span class="dnd-layout-label">Spent</span>
                {field(blank_zero(data["hit_dice_spent"]), "dnd-layout-hitdice-spent", "dnd-layout-input", numeric=True)}
              </label>
              <div class="dnd-layout-mini-stat dnd-layout-hitdice-total">
                <span>Total</span>
                <span class="value{" is-long" if "+" in data["hit_dice_label"] else ""}">{esc(data["hit_dice_label"])}</span>
              </div>
            </div>
            <div class="dnd-layout-death-grid">
              <div class="death-track">
                <span class="dnd-layout-label">Successes</span>
                <span class="slot-pips">{render_tracker_pips(3, f"{sheet_id}-dnd-layout-death-success")}</span>
              </div>
              <div class="death-track">
                <span class="dnd-layout-label">Failures</span>
                <span class="slot-pips">{render_tracker_pips(3, f"{sheet_id}-dnd-layout-death-failure")}</span>
              </div>
            </div>
          </section>
        </div>

        <section class="dnd-layout-summary-grid">
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Proficiency</span>
            <div class="value">{esc(signed(data["prof_bonus"]))}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Initiative</span>
            <div class="value">{esc(signed(data["initiative"]))}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Speed</span>
            <div class="value">{esc(data["speed"])} {esc(units)}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Size</span>
            <div class="value">{esc(data["size"])}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Passive Perception</span>
            <div class="value">{esc(data["passive_perception"])}</div>
          </article>
          <article class="dnd-layout-summary-card">
            <span class="dnd-layout-label">Inspiration</span>
            <label class="dnd-layout-inspiration">
              <input type="checkbox" data-persist="dnd-layout-inspiration" {"checked" if data["inspiration"] else ""}>
              <span></span>
            </label>
          </article>
        </section>

        <div class="dnd-layout-first-grid">
          <div class="dnd-layout-left-column">
            <section class="dnd-layout-panel">
              <div class="dnd-layout-section-title">Ability Scores</div>
              <div class="dnd-layout-abilities-grid">{''.join(ability_cards)}</div>
            </section>
          </div>

          <div class="dnd-layout-right-column">
            <section class="dnd-layout-panel">
              <div class="dnd-layout-section-title">Weapons & Damage Cantrips</div>
              <table class="dnd-layout-table dnd-layout-attack-table">
                <tbody>{render_v2_attack_rows(data["attacks"][:limits["attacks"]], min_rows=3)}</tbody>
              </table>
            </section>

            <section class="dnd-layout-panel dnd-layout-tall-panel">
              <div class="dnd-layout-section-title">Class Features</div>
              {class_features_html}
            </section>

            <div class="dnd-layout-feature-pair">
              <section class="dnd-layout-panel">
                <div class="dnd-layout-section-title">Species Traits</div>
                {species_traits_html}
              </section>
              <section class="dnd-layout-panel">
                <div class="dnd-layout-section-title">Feats</div>
                {feats_html}
              </section>
            </div>

            {training_panel if limits["training"] else ""}
          </div>
        </div>
      </section>

      {spellcasting_section_html}
      {render_continued_page(data, limits, training_panel, emblem)}
      <section class="dnd-layout-page dnd-layout-equipment-page">
        <div class="dnd-layout-page-head">
          <div>
            <div class="dnd-layout-page-title">Equipment & Notes</div>
            <div class="dnd-layout-page-subtitle">Gear, appearance, and character background.</div>
          </div>
          {emblem}
        </div>

        <div class="dnd-layout-third-grid">
          <section class="dnd-layout-panel dnd-layout-breakable-panel">
            <div class="dnd-layout-section-title">Appearance</div>
            {field(data["notes"]["appearance"], "dnd-layout-appearance", "dnd-layout-input dnd-layout-area", multiline=True)}
          </section>

          <section class="dnd-layout-panel dnd-layout-breakable-panel">
            <div class="dnd-layout-section-title">Backstory</div>
            {field(backstory_text, "dnd-layout-backstory", "dnd-layout-input dnd-layout-area journal-area", multiline=True)}
          </section>
        </div>

        <section class="dnd-layout-panel dnd-layout-breakable-panel">
          <div class="dnd-layout-section-title">Equipment</div>
          {field(equipment_text, "dnd-layout-equipment", "dnd-layout-input dnd-layout-area equipment-area", multiline=True)}
        </section>
      </section>

      {render_descriptions_page(data, emblem) if data.get("include_descriptions") else ""}
    </div>
    """

    style_css = _sheet_theme_css(style) + _sheet_palette_css(palette) + r"""
    * { box-sizing: border-box; }
    html, body { margin: 0; color: var(--ink); font-family: var(--serif); font-variant-numeric: lining-nums; -webkit-font-smoothing: antialiased; }
    a { color: var(--accent); text-decoration: none; }
    a:hover { text-decoration: underline; text-underline-offset: 0.14em; }
    .dnd-layout-shell {
      max-width: 1120px;
      margin: 0 auto;
      padding: 20px 18px 44px;
      position: relative;
    }
    .dnd-layout-toolbar,
    .dnd-layout-reference-line {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin: 0 0 12px;
      padding: 12px 16px;
      border: 1px solid var(--rule-soft);
      border-radius: var(--radius);
      background: rgba(255, 255, 255, 0.56);
      backdrop-filter: blur(8px);
    }
    .dnd-layout-reference-line {
      justify-content: flex-start;
      flex-wrap: wrap;
      font-size: 0.8rem;
      color: var(--ink-soft);
    }
    .dnd-layout-toolbar-copy {
      font-family: var(--sans);
      font-size: 0.78rem;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--ink-soft);
      min-width: 0;
    }
    .dnd-layout-toolbar-actions {
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 8px;
      flex: 0 1 auto;
      min-width: 260px;
    }
    button {
      appearance: none;
      border: 1px solid var(--accent);
      border-radius: 999px;
      padding: 10px 14px;
      background: var(--accent);
      color: var(--on-accent, var(--paper));
      font-size: 0.76rem;
      line-height: 1.1;
      min-height: 38px;
      white-space: nowrap;
      cursor: pointer;
    }
    button.secondary {
      background: transparent;
      color: var(--accent);
    }
    .dnd-layout-page {
      position: relative;
      margin-bottom: 14px;
      padding: 18px;
      border: 1px solid var(--rule-soft);
      border-radius: var(--radius);
      background:
        linear-gradient(180deg, rgba(255,255,255,0.08), transparent 90px),
        var(--panel);
      box-shadow: var(--shadow);
      overflow: hidden;
      break-inside: avoid;
    }
    .dnd-layout-page-head {
      position: relative;
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 18px;
      margin-bottom: 14px;
      padding-bottom: 12px;
      border-bottom: 1px solid var(--rule-soft);
    }
    .dnd-layout-page-head > div:first-of-type { padding: 2px 0 0 4px; }
    .dnd-layout-emblem {
      flex: none;
      width: 40px;
      height: 40px;
      margin: 10px 4px 0 0;
      color: var(--accent);
    }
    .dnd-layout-attribution {
      position: absolute;
      top: 2px;
      right: 3px;
      font-family: var(--sans);
      font-size: 0.52rem;
      color: var(--ink-soft);
      opacity: 0.45;
      letter-spacing: 0.04em;
      pointer-events: none;
    }
    .dnd-layout-page-title {
      font-size: 1.65rem;
      line-height: 1;
      color: var(--accent);
    }
    .dnd-layout-page-subtitle {
      margin-top: 6px;
      font-size: 0.98rem;
      color: var(--ink-soft);
      font-style: italic;
    }
    .dnd-layout-header-grid {
      display: grid;
      grid-template-columns: repeat(10, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 12px;
    }
    .dnd-layout-panel {
      position: relative;
      padding: 14px;
      border: 1px solid var(--rule-soft);
      border-radius: var(--radius);
      background: var(--panel-soft);
      overflow: hidden;
      break-inside: avoid;
    }
    .dnd-layout-section-title {
      margin: 0 0 10px;
      font-size: 0.74rem;
      color: var(--ink-soft);
    }
    .dnd-layout-header-grid .dnd-layout-section-title {
      padding-top: 2px;
      padding-bottom: 2px;
    }
    .dnd-layout-identity-panel { grid-column: span 4; }
    .dnd-layout-pill-panel { grid-column: span 1; text-align: center; display: flex; flex-direction: column; justify-content: flex-start; gap: 10px; }
    .dnd-layout-health-panel { grid-column: span 2; }
    .dnd-layout-hitdice-panel { grid-column: span 2; }
    .dnd-layout-identity-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    .dnd-layout-field-card.full { grid-column: 1 / -1; }
    .dnd-layout-field-card,
    .dnd-layout-mini-field,
    .dnd-layout-coin-card {
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .dnd-layout-label {
      font-size: 0.68rem;
      color: var(--ink-soft);
    }
    .dnd-layout-page .v2-field {
      width: 100%;
      border: 0;
      border-bottom: 1px solid var(--rule-soft);
      background: transparent;
      padding: 2px 0 4px;
      color: var(--ink);
      font: 600 1rem/1.2 var(--serif);
      font-variant-numeric: lining-nums;
      outline: none;
      border-radius: 0;
    }
    .dnd-layout-page .v2-field.small {
      font-size: 0.92rem;
      text-align: center;
    }
    .dnd-layout-page .v2-field:focus {
      border-bottom-color: var(--accent);
    }
    textarea.v2-field.dnd-layout-area {
      min-height: 112px;
      resize: vertical;
      overflow: hidden;
      line-height: 1.42;
      font-weight: 500;
    }
    textarea.v2-field.dnd-layout-area.small-area { min-height: 56px; }
    textarea.v2-field.dnd-layout-area.journal-area { min-height: 180px; }
    textarea.v2-field.dnd-layout-area.equipment-area { min-height: 260px; }
    .dnd-layout-pill-value {
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 82px;
      border: 1px solid var(--rule-soft);
      border-radius: 999px;
      background: rgba(255,255,255,0.34);
      margin-bottom: 10px;
    }
    .dnd-layout-pill-input {
      max-width: 74px;
      text-align: center;
      border-bottom: 0 !important;
      font-size: 1.9rem !important;
      font-family: var(--display) !important;
    }
    .dnd-layout-pill-number {
      font-family: var(--display);
      font-size: 2rem;
      color: var(--accent);
      line-height: 1;
      margin: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      flex: 1 1 auto;
    }
    .dnd-layout-level-panel,
    .dnd-layout-armor-panel {
      gap: 8px;
    }
    .dnd-layout-armor-shield.dnd-layout-mini-stat {
      margin-top: auto;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 2px;
      text-align: center;
    }
    .dnd-layout-armor-shield-label { line-height: 1; }
    .dnd-layout-mini-stat {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 8px;
      padding-top: 8px;
      border-top: 1px solid var(--rule-soft);
      font-size: 0.82rem;
      color: var(--ink-soft);
    }
    .dnd-layout-mini-stat .value {
      font-family: var(--display);
      font-size: 0.98rem;
      color: var(--accent);
    }
    .dnd-layout-health-grid {
      display: grid;
      grid-template-columns: 1fr;
      gap: 10px;
    }
    .dnd-layout-hitdice-grid {
      display: grid;
      grid-template-columns: 1fr;
      gap: 10px;
    }
    .dnd-layout-death-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 10px;
    }
    .death-track {
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding-top: 8px;
      border-top: 1px solid var(--rule-soft);
    }
    .dnd-layout-summary-grid,
    .dnd-layout-spell-summary {
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 12px;
    }
    .dnd-layout-spell-summary { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .dnd-layout-summary-card {
      padding: 12px;
      border: 1px solid var(--rule-soft);
      border-radius: calc(var(--radius) - 4px);
      background: rgba(255,255,255,0.28);
      text-align: center;
      min-height: 86px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 8px;
    }
    .dnd-layout-summary-card .value {
      font-family: var(--display);
      font-size: 1.55rem;
      line-height: 1;
      color: var(--accent);
    }
    .dnd-layout-inspiration {
      display: inline-flex;
      justify-content: center;
      align-items: center;
      min-height: 36px;
      position: relative;
    }
    .dnd-layout-inspiration input { position: absolute; opacity: 0; pointer-events: none; }
    .dnd-layout-inspiration span {
      display: inline-block;
      width: 22px;
      height: 22px;
      border: 2px solid var(--accent);
      border-radius: 50%;
      background: transparent;
    }
    .dnd-layout-inspiration input:checked + span {
      background: radial-gradient(circle, var(--accent) 0 42%, transparent 45%);
    }
    .dnd-layout-first-grid,
    .dnd-layout-second-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.04fr) minmax(0, 1.34fr);
      gap: 12px;
    }
    .dnd-layout-left-column,
    .dnd-layout-right-column,
    .dnd-layout-sidebar {
      display: grid;
      gap: 12px;
      align-content: start;
    }
    .dnd-layout-sidebar-group {
      display: grid;
      gap: 12px;
    }
    .dnd-layout-sidebar-stack {
      display: grid;
      gap: 12px;
    }
    .dnd-layout-subsection {
      display: grid;
      gap: 6px;
    }
    .dnd-layout-subtitle {
      font-family: var(--sans);
      font-size: 0.72rem;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--ink-soft);
    }
    .dnd-layout-abilities-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    .dnd-layout-ability-card {
      border: 1px solid var(--rule-soft);
      border-radius: calc(var(--radius) - 6px);
      background: rgba(255,255,255,0.22);
      padding: 10px;
      box-shadow: inset 1px 0 0 var(--accent);
    }
    .ability-heading {
      display: flex;
      justify-content: center;
      align-items: baseline;
      margin-bottom: 8px;
    }
    .ability-name {
      font-family: var(--sans);
      font-size: 0.82rem;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--ink);
      font-weight: 700;
      text-align: center;
    }
    .ability-core {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 14px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--rule-soft);
      margin-bottom: 8px;
    }
    .ability-mod {
      font-family: var(--display);
      font-size: 2.2rem;
      line-height: 1;
      font-weight: 700;
      color: var(--accent);
      text-align: center;
      min-width: 2.4rem;
    }
    .ability-score-wrap {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 2px;
    }
    .ability-score-label {
      font-family: var(--sans);
      font-size: 0.58rem;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--ink-soft);
    }
    .ability-score {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 2.2rem;
      min-height: 1.5rem;
      padding: 0 0.4rem;
      border: 1px solid var(--rule-soft);
      background: rgba(255,255,255,0.16);
      font-family: var(--mono);
      font-size: 0.95rem;
      font-weight: 700;
      text-align: center;
      color: var(--ink);
    }
    .ability-save {
      display: grid;
      grid-template-columns: 14px 1fr auto;
      gap: 6px;
      align-items: baseline;
      font-size: 0.9rem;
      margin-bottom: 0;
    }
    .ability-skill-group {
      margin-top: 8px;
      padding-top: 8px;
      border-top: 1px solid var(--rule-soft);
    }
    .ability-skill-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 4px;
      font-size: 0.88rem;
    }
    .ability-skill-list li {
      display: grid;
      grid-template-columns: 14px 1fr auto;
      gap: 6px;
      align-items: baseline;
    }
    .ability-empty { color: var(--ink-soft); }
    .ability-skill-bonus { font-family: var(--mono); }
    .dnd-layout-token-row {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 10px;
    }
    .dnd-layout-token {
      display: inline-flex;
      align-items: center;
      padding: 4px 9px;
      border: 1px solid var(--rule-soft);
      border-radius: 999px;
      color: var(--ink-soft);
      background: rgba(255,255,255,0.22);
      font-size: 0.7rem;
    }
    .dnd-layout-token.active {
      color: var(--on-accent, var(--paper));
      background: var(--accent);
      border-color: var(--accent);
    }
    .dnd-layout-note-line {
      margin-top: 6px;
      font-size: 0.92rem;
      color: var(--ink);
    }
    .dnd-layout-inline-divider {
      margin: 12px 0 8px;
      border-top: 1px solid var(--rule-soft);
    }
    .dnd-layout-feature-pair {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .dnd-layout-third-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 12px;
    }
    .dnd-layout-tall-panel ul {
      columns: 2;
      column-gap: 20px;
    }
    .dnd-layout-panel ul:not(.ability-skill-list) {
      margin: 0;
      padding: 0 0 0 18px;
      line-height: 1.36;
    }
    .dnd-layout-panel ul:not(.ability-skill-list) li {
      margin-bottom: 5px;
      break-inside: avoid;
    }
    .dnd-layout-slot-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px 14px;
    }
    .dnd-layout-slot-row {
      display: grid;
      grid-template-columns: auto 1fr;
      gap: 8px;
      align-items: center;
      min-height: 28px;
    }
    .slot-level {
      font-family: var(--sans);
      font-size: 0.8rem;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ink-soft);
    }
    .slot-pips {
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      align-items: center;
    }
    .slot-pip {
      position: relative;
      display: inline-flex;
      width: 18px;
      height: 18px;
      align-items: center;
      justify-content: center;
      cursor: pointer;
    }
    .slot-pip input {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      margin: 0;
      opacity: 0;
      cursor: pointer;
      z-index: 2;
    }
    .slot-pip span {
      position: relative;
      display: block;
      width: 11px;
      height: 11px;
      border: 1.5px solid var(--rule);
      background: rgba(255,255,255,0.72);
      transform: rotate(45deg);
      pointer-events: none;
      transition: background 0.12s ease, border-color 0.12s ease, box-shadow 0.12s ease;
    }
    .slot-pip span::after {
      content: "";
      position: absolute;
      inset: 24%;
      background: rgba(255,255,255,0.92);
      opacity: 0;
      transition: opacity 0.12s ease;
      border-radius: inherit;
    }
    .slot-pip input:checked + span {
      background: var(--accent);
      border-color: var(--accent);
      box-shadow: 0 0 0 1px rgba(0,0,0,0.08);
    }
    .slot-pip input:checked + span::after { opacity: 1; }
    .slot-pip input:focus-visible + span {
      outline: 2px solid var(--accent-strong);
      outline-offset: 2px;
    }
    .no-pips { color: var(--ink-soft); }
    .feature-uses {
      display: inline-flex;
      gap: 3px;
      align-items: center;
      margin-left: 6px;
      vertical-align: middle;
    }
    .feature-uses .slot-pip { width: 12px; height: 12px; }
    .feature-uses .slot-pip span { width: 7px; height: 7px; border-width: 1px; }
    .feature-pool {
      display: inline-flex;
      align-items: baseline;
      gap: 3px;
      margin-left: 6px;
      vertical-align: middle;
      font-variant-numeric: tabular-nums;
    }
    .feature-pool-input {
      width: 2.4rem;
      padding: 0 2px;
      border: 0;
      border-bottom: 1px solid var(--rule-soft);
      background: transparent;
      color: var(--ink);
      text-align: right;
      font: inherit;
      outline: none;
      -moz-appearance: textfield;
      appearance: textfield;
    }
    .feature-pool-input::-webkit-inner-spin-button,
    .feature-pool-input::-webkit-outer-spin-button {
      -webkit-appearance: none;
      margin: 0;
    }
    .feature-pool-input:focus { border-bottom-color: var(--accent); }
    .feature-pool-sep, .feature-pool-max { color: var(--ink-soft); font-size: 0.92em; }
    .dnd-layout-table {
      width: 100%;
      border-collapse: collapse;
      table-layout: fixed;
      font-size: 0.82rem;
    }
    .dnd-layout-table td {
      padding: 7px 8px 7px 0;
      border-bottom: 1px solid var(--rule-soft);
      vertical-align: top;
      line-height: 1.2;
    }
    .dnd-layout-table td:last-child { padding-right: 0; }
    .dnd-layout-table td:nth-child(1) { width: 30%; }
    .dnd-layout-table td:nth-child(2) { width: 13%; }
    .dnd-layout-table td:nth-child(3) { width: 21%; }
    .dnd-layout-table td:nth-child(4) { width: 36%; }
    .dnd-layout-attack-table td:nth-child(1) { width: 30%; }
    .dnd-layout-attack-table td:nth-child(2) { width: 12%; }
    .dnd-layout-attack-table td:nth-child(3) { width: 22%; }
    .dnd-layout-attack-table td:nth-child(4) {
      width: 36%;
      padding-left: 10px;
    }
    .dnd-layout-damage-roll {
      display: inline-block;
      white-space: nowrap;
    }
    .dnd-layout-damage-type { white-space: normal; }
    .dnd-layout-spell-table td:nth-child(1) { width: 5%; text-align: center; }
    .dnd-layout-spell-table td:nth-child(2) { width: 23%; }
    .dnd-layout-spell-table td:nth-child(3) { width: 12%; }
    .dnd-layout-spell-table td:nth-child(4) { width: 9%; }
    .dnd-layout-spell-table td:nth-child(5) { width: 39%; }
    .dnd-layout-spell-table td:nth-child(6) { width: 12%; }
    .dnd-layout-spell-library { margin-top: 14px; }
    .print-text { display: none; }
    .dnd-layout-extra-panels { display: grid; gap: 12px; }
    .dnd-layout-notices {
      margin: 0 0 12px;
      padding: 10px 16px;
      border: 1px solid var(--accent);
      border-radius: var(--radius);
      background: var(--panel);
      font-size: 0.86rem;
    }
    .dnd-layout-notices[hidden] { display: none; }
    .dnd-layout-notices ul { margin: 6px 0 0; padding-left: 18px; }
    .dnd-layout-notices li + li { margin-top: 4px; }
    .dnd-layout-notices button { min-height: 0; padding: 4px 10px; margin-left: 6px; }
    .dnd-layout-description-list { columns: 2; column-gap: 22px; }
    .dnd-layout-description { break-inside: avoid; margin-bottom: 10px; font-size: 0.86rem; line-height: 1.36; }
    .dnd-layout-description h4 { margin: 0; font-size: 0.95rem; }
    .dnd-layout-description p { margin: 2px 0 0; }
    .dnd-layout-description-detail { color: var(--ink-soft); font-size: 0.78rem; }
    .dnd-layout-spell-legend,
    .spell-flags {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      align-items: center;
    }
    .dnd-layout-spell-legend {
      margin-bottom: 8px;
    }
    .spell-flag {
      display: inline-flex;
      align-items: center;
      padding: 1px 6px;
      border: 1px solid var(--rule-soft);
      font-family: var(--sans);
      font-size: 0.62rem;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      line-height: 1.4;
      white-space: nowrap;
    }
    .spell-flag.on {
      color: var(--accent);
      border-color: var(--accent);
      background: rgba(255,255,255,0.28);
      font-weight: 700;
    }
    .spell-flag.off {
      color: var(--ink-soft);
      opacity: 0.62;
    }
    .dnd-layout-coin-grid {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 10px;
    }
    .dnd-layout-coin-grid-compact { margin-top: 4px; }
    .dnd-layout-coin-card { text-align: center; }
    .dnd-layout-coin-card .v2-field { text-align: center; }
    .muted,
    .source-note {
      color: var(--ink-soft);
      font-style: italic;
    }
    .dnd-layout-footer {
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 6px 14px;
      margin-top: 12px;
      padding: 8px 10px 0;
      border-top: 1px solid var(--rule-soft);
      color: var(--ink-soft);
      font: 0.66rem/1.35 var(--sans);
      text-align: center;
    }
    .ref-anchor { color: inherit; }
    @media (max-width: 960px) {
      .dnd-layout-header-grid,
      .dnd-layout-summary-grid,
      .dnd-layout-spell-summary,
      .dnd-layout-first-grid,
      .dnd-layout-second-grid,
      .dnd-layout-third-grid,
      .dnd-layout-feature-pair,
      .dnd-layout-slot-grid,
      .dnd-layout-health-grid,
      .dnd-layout-hitdice-grid,
      .dnd-layout-death-grid,
      .dnd-layout-coin-grid {
        grid-template-columns: 1fr;
      }
      .dnd-layout-toolbar,
      .dnd-layout-page-head {
        flex-direction: column;
        align-items: stretch;
      }
      .dnd-layout-emblem { display: none; }
      .dnd-layout-toolbar-actions {
        justify-content: flex-start;
        min-width: 0;
      }
      .dnd-layout-identity-panel,
      .dnd-layout-pill-panel,
      .dnd-layout-health-panel,
      .dnd-layout-hitdice-panel {
        grid-column: span 10;
      }
      .dnd-layout-identity-grid,
      .dnd-layout-abilities-grid {
        grid-template-columns: 1fr;
      }
      .dnd-layout-tall-panel ul { columns: 1; }
      .dnd-layout-description-list { columns: 1; }
    }
    @media print {
      @page { size: A4; margin: 9mm; }
      body {
        background: white !important;
        font-size: 12px;
      }
      .screen-only,
      .dnd-layout-shell::before,
      .dnd-layout-shell::after { display: none !important; }
      .dnd-layout-shell {
        max-width: none;
        padding: 0;
        width: auto;
      }
      .dnd-layout-page {
        box-shadow: none;
        margin: 0 0 7mm;
        padding: 10px;
        break-inside: auto;
      }
      .dnd-layout-page:last-child { margin-bottom: 0; }
      .dnd-layout-spell-page,
      .dnd-layout-extra-page,
      .dnd-layout-equipment-page { break-before: page; }
      /* What did not fit on page one shares a page with the equipment. */
      .dnd-layout-extra-page + .dnd-layout-equipment-page { break-before: auto; }
      .dnd-layout-page-head {
        flex-direction: row;
        align-items: flex-start;
        margin-bottom: 8px;
        padding-bottom: 6px;
      }
      .dnd-layout-page-head > div:first-of-type { padding: 1px 0 0 2px; }
      .dnd-layout-emblem { display: block; width: 30px; height: 30px; margin-top: 6px; }
      .dnd-layout-page-title { font-size: 1.24rem; }
      .dnd-layout-page-subtitle {
        margin-top: 3px;
        font-size: 0.74rem;
      }
      .dnd-layout-header-grid {
        grid-template-columns: repeat(10, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-summary-grid {
        grid-template-columns: repeat(6, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-spell-summary {
        grid-template-columns: repeat(4, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-first-grid {
        grid-template-columns: minmax(0, 1.02fr) minmax(0, 1.28fr) !important;
        gap: 6px !important;
        break-inside: auto;
      }
      .dnd-layout-first-grid > .dnd-layout-left-column,
      .dnd-layout-first-grid > .dnd-layout-right-column {
        break-inside: auto;
      }
      .dnd-layout-second-grid {
        grid-template-columns: minmax(0, 1.26fr) minmax(0, 0.84fr) !important;
        gap: 8px !important;
      }
      .dnd-layout-third-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 8px !important;
      }
      .dnd-layout-feature-pair {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 8px !important;
      }
      .dnd-layout-slot-grid {
        grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
        gap: 8px 10px !important;
      }
      .dnd-layout-health-grid {
        grid-template-columns: 1fr !important;
        gap: 4px !important;
      }
      .dnd-layout-hitdice-grid {
        grid-template-columns: 1fr !important;
        gap: 4px !important;
      }
      .dnd-layout-death-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-hitdice-total,
      .dnd-layout-hitdice-panel .death-track {
        border-top: 0 !important;
        padding-top: 0 !important;
      }
      .dnd-layout-coin-grid {
        grid-template-columns: repeat(5, minmax(0, 1fr)) !important;
        gap: 4px !important;
      }
      .dnd-layout-identity-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-abilities-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 6px !important;
      }
      .dnd-layout-identity-panel { grid-column: span 4 !important; }
      .dnd-layout-pill-panel { grid-column: span 1 !important; }
      .dnd-layout-health-panel,
      .dnd-layout-hitdice-panel { grid-column: span 2 !important; }
      .dnd-layout-level-panel,
      .dnd-layout-armor-panel { gap: 4px; }
      .dnd-layout-panel {
        padding: 10px;
      }
      .dnd-layout-panel ul:not(.ability-skill-list) {
        padding-left: 14px;
        line-height: 1.15;
        font-size: 0.78rem;
      }
      .dnd-layout-panel ul:not(.ability-skill-list) li {
        margin-bottom: 1.5px;
      }
      .dnd-layout-panel .source-note {
        font-size: 0.7rem;
      }
      .sheet-panel {
        background-position:
          top 2px left 2px, top 2px left 2px,
          top 2px right 2px, top 2px right 2px,
          bottom 2px left 2px, bottom 2px left 2px,
          bottom 2px right 2px, bottom 2px right 2px,
          top left !important;
        background-size:
          7px 1.2px, 1.2px 7px,
          7px 1.2px, 1.2px 7px,
          7px 1.2px, 1.2px 7px,
          7px 1.2px, 1.2px 7px,
          100% 100% !important;
      }
      .sheet-page {
        background-position:
          top 4px left 4px, top 4px left 4px,
          top 4px right 4px, top 4px right 4px,
          bottom 4px left 4px, bottom 4px left 4px,
          bottom 4px right 4px, bottom 4px right 4px,
          top left, top left !important;
        background-size:
          14px 1.6px, 1.6px 14px,
          14px 1.6px, 1.6px 14px,
          14px 1.6px, 1.6px 14px,
          14px 1.6px, 1.6px 14px,
          100% 90px, 100% 100% !important;
      }
      .dnd-layout-section-title { margin: 0 0 6px; }
      .dnd-layout-header-grid .dnd-layout-section-title {
        padding-top: 1px;
        padding-bottom: 1px;
      }
      .dnd-layout-field-card,
      .dnd-layout-mini-field,
      .dnd-layout-coin-card { gap: 3px; }
      .dnd-layout-section-title,
      .dnd-layout-label,
      .ability-name,
      .slot-level {
        font-size: 0.62rem;
      }
      .dnd-layout-subtitle,
      .spell-flag { font-size: 0.56rem; letter-spacing: 0.05em; padding: 1px 5px; }
      .spell-flags { flex-wrap: nowrap; gap: 3px; }
      .dnd-layout-summary-card {
        min-height: 54px;
        padding: 6px;
        gap: 4px;
      }
      .dnd-layout-summary-card .value { font-size: 1.02rem; }
      .dnd-layout-armor-panel .dnd-layout-pill-number {
        align-items: center;
        padding: 0;
      }
      .dnd-layout-armor-shield {
        gap: 1px;
        padding-top: 3px;
      }
      .dnd-layout-armor-shield .value {
        display: block;
        font-size: 0.98rem;
      }
      .dnd-layout-pill-value {
        min-height: 44px;
        margin-bottom: 4px;
      }
      .dnd-layout-pill-input { font-size: 1.22rem !important; }
      .dnd-layout-pill-number { font-size: 1.22rem; }
      .dnd-layout-mini-stat {
        padding-top: 4px;
        font-size: 0.72rem;
      }
      .dnd-layout-mini-stat .value { font-size: 0.84rem; }
      .dnd-layout-health-grid {
        grid-template-columns: 1fr !important;
        gap: 4px !important;
      }
      .dnd-layout-health-field,
      .dnd-layout-hitdice-field,
      .dnd-layout-hitdice-total {
        display: grid;
        grid-template-columns: 58px 52px;
        gap: 6px;
        align-items: end;
        justify-content: start;
      }
      .dnd-layout-health-field .v2-field,
      .dnd-layout-hitdice-field .v2-field {
        text-align: left;
        width: 52px;
        max-width: 52px;
      }
      .dnd-layout-hitdice-grid {
        grid-template-columns: 1fr !important;
        gap: 4px !important;
      }
      .dnd-layout-hitdice-total {
        padding-top: 0;
        border-top: 0;
        font-size: 0.66rem;
      }
      .dnd-layout-hitdice-total .value {
        justify-self: start;
        font-size: 0.92rem;
      }
      .dnd-layout-hitdice-total .value.is-long { font-size: 0.68rem; }
      .dnd-layout-attack-table td:nth-child(3) {
        width: 24%;
      }
      .dnd-layout-attack-table td:nth-child(4) {
        width: 34%;
        padding-left: 12px;
      }
      .death-track {
        gap: 3px;
        padding-top: 4px;
      }
      .death-track .dnd-layout-label {
        font-size: 0.54rem;
        line-height: 1.08;
        letter-spacing: 0.05em;
      }
      .ability-mod { font-size: 1.32rem; }
      .ability-save,
      .ability-skill-list,
      .dnd-layout-note-line,
      .dnd-layout-page .v2-field {
        font-size: 0.72rem;
      }
      .dnd-layout-page .v2-field {
        padding: 1px 0 2px;
        line-height: 1.08;
      }
      .dnd-layout-left-column,
      .dnd-layout-right-column { gap: 8px; }
      .dnd-layout-ability-card { padding: 8px; }
      .ability-heading {
        margin-bottom: 6px;
        gap: 6px;
      }
      .ability-core {
        gap: 8px;
        padding-bottom: 6px;
        margin-bottom: 6px;
      }
      .ability-code {
        min-width: 2rem;
        min-height: 1.35rem;
        font-size: 0.78rem;
      }
      .ability-score {
        min-width: 1.9rem;
        min-height: 1.3rem;
        font-size: 0.8rem;
        font-weight: 700;
      }
      .ability-skill-group {
        margin-top: 6px;
        padding-top: 6px;
      }
      .ability-skill-list { gap: 3px; }
      .dnd-layout-token-row {
        gap: 6px;
        margin-bottom: 6px;
      }
      .dnd-layout-token {
        padding: 3px 7px;
        font-size: 0.62rem;
      }
      .dnd-layout-note-line { margin-top: 4px; }
      .dnd-layout-inline-divider {
        margin: 8px 0 6px;
      }
      .dnd-layout-coin-grid-compact { margin-top: 2px; }
      .dnd-layout-training-panel .dnd-layout-note-line {
        line-height: 1.16;
      }
      textarea.v2-field.dnd-layout-area { min-height: 86px; }
      textarea.v2-field.dnd-layout-area.small-area { min-height: 42px; }
      textarea.v2-field.dnd-layout-area.journal-area { min-height: 136px; }
      textarea.v2-field.dnd-layout-area.equipment-area { min-height: 220px; }
      .dnd-layout-table { font-size: 0.70rem; }
      .dnd-layout-table td {
        padding: 3px 4px 3px 0;
        line-height: 1.1;
      }
      .slot-pip {
        width: 12px;
        height: 12px;
      }
      .slot-pip span {
        width: 7px;
        height: 7px;
      }
      .dnd-layout-tall-panel ul {
        columns: 2;
        column-gap: 14px;
      }
      .dnd-layout-page:last-child { page-break-after: auto; }
      .dnd-layout-footer {
        margin-top: 0;
        padding-top: 3mm;
        font-size: 0.54rem;
      }
      .dnd-layout-panel,
      .dnd-layout-ability-card,
      .dnd-layout-summary-card { break-inside: avoid; }
      .dnd-layout-breakable-panel { break-inside: auto; }
      .dnd-layout-table tr { break-inside: avoid; }
      textarea.v2-field { display: none; }
      .print-text {
        display: block;
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        font-size: 0.72rem;
        line-height: 1.42;
        min-height: 86px;
      }
      .print-text.journal-area { min-height: 136px; }
      .print-text.equipment-area { min-height: 220px; columns: 2; column-gap: 18px; }
      .dnd-layout-description-list { columns: 2 !important; }
      .dnd-layout-description { font-size: 0.7rem; }
      .dnd-layout-description h4 { font-size: 0.78rem; }
      .dnd-layout-description-detail { font-size: 0.64rem; }
    }
    """

    # Characters can share a name, so the export's own id (when there is one)
    # keeps their saved trackers apart.
    storage_key = json.dumps(f"foundry-dnd-layout:{sheet_id}{data.get('storage_suffix', '')}:{style}")
    script = f"""
    (() => {{
      const storageKey = {storage_key};
      let state = {{}};
      try {{ state = JSON.parse(localStorage.getItem(storageKey)) || {{}}; }} catch (error) {{ /* unreadable: start fresh */ }}
      // The exported value each edit replaced. When a newer export brings a
      // different value, an old edit must not hide it.
      const exported = state.__exported || (state.__exported = {{}});
      const store = () => localStorage.setItem(storageKey, JSON.stringify(state));
      const exportedValue = (node) => node.type === "checkbox" ? node.defaultChecked : node.defaultValue;
      const persistNodes = document.querySelectorAll("[data-persist]");
      const printValueNodes = document.querySelectorAll("[data-print-value]");
      const livePrintValues = new Map();
      const autoSizeTextareas = () => {{
        for (const node of document.querySelectorAll("textarea.v2-field")) {{
          node.style.height = "auto";
          node.style.height = `${{Math.max(node.scrollHeight, node.offsetHeight)}}px`;
          const twin = document.querySelector(`[data-print-for="${{node.dataset.persist}}"]`);
          if (twin) twin.textContent = node.value;
        }}
      }};
      const applyPrintValues = () => {{
        for (const node of printValueNodes) {{
          livePrintValues.set(node, node.value);
          node.value = node.dataset.printValue || "";
        }}
        autoSizeTextareas();
      }};
      const restorePrintValues = () => {{
        for (const [node, value] of livePrintValues.entries()) {{
          node.value = value;
        }}
        livePrintValues.clear();
        autoSizeTextareas();
      }};

      const has = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
      const staleTexts = [];
      for (const node of persistNodes) {{
        const key = node.dataset.persist;
        if (has(state, key)) {{
          const replaced = has(exported, key) && exported[key] !== exportedValue(node);
          if (replaced && node.tagName !== "TEXTAREA") {{
            delete state[key];
            delete exported[key];
            store();
          }} else {{
            if (node.type === "checkbox") node.checked = Boolean(state[key]);
            else node.value = state[key];
            // Free text may hold notes the export knows nothing about: ask.
            if (replaced) staleTexts.push(node);
          }}
        }}

        node.addEventListener(node.type === "checkbox" ? "change" : "input", () => {{
          if (!has(exported, key)) exported[key] = exportedValue(node);
          state[key] = node.type === "checkbox" ? node.checked : node.value;
          store();
          if (node.tagName === "TEXTAREA") autoSizeTextareas();
        }});
      }}

      const stalePanel = document.getElementById("stale-dnd-layout");
      for (const node of staleTexts) {{
        const key = node.dataset.persist;
        const row = document.createElement("li");
        const title = node.closest("section").querySelector(".dnd-layout-section-title");
        row.textContent = `${{title ? title.textContent : "Notes"}}: showing your version.`;
        const choice = (label, apply) => {{
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = label;
          button.addEventListener("click", () => {{
            apply();
            store();
            autoSizeTextareas();
            row.remove();
            stalePanel.hidden = !stalePanel.querySelector("li");
          }});
          row.append(button);
        }};
        choice("Use the new export", () => {{
          node.value = node.defaultValue;
          delete state[key];
          delete exported[key];
        }});
        choice("Keep mine", () => {{ exported[key] = node.defaultValue; }});
        stalePanel.querySelector("ul").append(row);
        stalePanel.hidden = false;
      }}

      autoSizeTextareas();
      window.addEventListener("beforeprint", applyPrintValues);
      window.addEventListener("afterprint", restorePrintValues);
      window.addEventListener("beforeprint", autoSizeTextareas);

      document.getElementById("print-dnd-layout")?.addEventListener("click", () => window.print());
      document.getElementById("reset-dnd-layout")?.addEventListener("click", () => {{
        localStorage.removeItem(storageKey);
        window.location.reload();
      }});
    }})();
    """

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{esc(data["name"])} Character Sheet</title>
    <style>{style_css}</style>
  </head>
  <body class="dnd-layout-theme-{esc(style)}{(' dnd-layout-palette-' + esc(palette)) if palette else ''}">
    {body}
    <script>{script}</script>
  </body>
</html>
"""


def _mode_vars(palette: dict[str, str]) -> str:
    return "\n".join(
        f"      --{key.replace('_', '-')}: {palette[key]};"
        for key in ("paper", "panel", "panel_soft", "ink", "ink_soft", "rule", "rule_soft",
                    "shadow", "accent", "accent_strong", "on_accent")
    )


def _sheet_mode_overrides(style: str, theme_palette: dict[str, dict[str, str]] | None = None) -> str:
    if theme_palette is None:
        theme_palette = build_theme_palette(THEMES.get(style, THEMES["ledger"]))
    light_vars = _mode_vars(theme_palette["light"])
    dark_vars = _mode_vars(theme_palette["dark"])
    base = f"""
    /* Native sheet overrides: sharp corners + corner brackets + mode-aware palettes */
    :root {{
      --sheet-bracket: 12px;
      --sheet-bracket-thick: 1.5px;
    }}
    * {{ border-radius: 0 !important; }}
    .sheet-page,
    .sheet-panel,
    .sheet-summary-card,
    .sheet-ability-card,
    .sheet-toolbar,
    .sheet-reference-line,
    .sheet-pill-panel {{ border-radius: 0 !important; }}

    .sheet-page {{
      background-image:
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(180deg, rgba(255,255,255,0.08), transparent 90px),
        linear-gradient(var(--panel), var(--panel));
      background-repeat: no-repeat;
      background-position:
        top 8px left 8px, top 8px left 8px,
        top 8px right 8px, top 8px right 8px,
        bottom 8px left 8px, bottom 8px left 8px,
        bottom 8px right 8px, bottom 8px right 8px,
        top left, top left;
      background-size:
        22px 2px, 2px 22px,
        22px 2px, 2px 22px,
        22px 2px, 2px 22px,
        22px 2px, 2px 22px,
        100% 90px, 100% 100%;
      border: 0 !important;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    .sheet-panel {{
      background-image:
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--panel-soft), var(--panel-soft));
      background-repeat: no-repeat;
      background-position:
        top 4px left 4px, top 4px left 4px,
        top 4px right 4px, top 4px right 4px,
        bottom 4px left 4px, bottom 4px left 4px,
        bottom 4px right 4px, bottom 4px right 4px,
        top left;
      background-size:
        12px 1.5px, 1.5px 12px,
        12px 1.5px, 1.5px 12px,
        12px 1.5px, 1.5px 12px,
        12px 1.5px, 1.5px 12px,
        100% 100%;
      border: 0 !important;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}

    .sheet-summary-card,
    .sheet-ability-card {{
      border: 0 !important;
      border-left: 3px solid var(--accent) !important;
      background: var(--panel-soft) !important;
    }}

    .sheet-pill-value {{
      border: 1px solid var(--rule-soft) !important;
      clip-path: none;
      background: rgba(255,255,255,0.3);
    }}

    .sheet-token {{
      border-radius: 0 !important;
      border-left: 2px solid var(--accent) !important;
      padding-left: 8px !important;
    }}

    .sheet-inspiration span {{
      width: 16px;
      height: 16px;
      border-radius: 0 !important;
      transform: rotate(45deg);
    }}
    .sheet-inspiration input:checked + span {{
      background: var(--accent);
      box-shadow: inset 0 0 0 3px rgba(255,255,255,0.86);
    }}

    body.sheet-theme-ledger .slot-pip span {{
      transform: none;
      border-radius: 2px;
    }}
    body.sheet-theme-gazette .slot-pip span {{
      transform: none;
      border-radius: 999px;
    }}
    body.sheet-theme-grimoire .slot-pip span {{
      transform: rotate(45deg);
      border-radius: 0;
    }}

    .sheet-toolbar button {{
      border-radius: 0 !important;
      min-width: max-content;
      overflow: visible;
    }}
    .sheet-toolbar button.secondary {{
      border: 1px solid var(--accent);
    }}

    .sheet-section-title {{
      padding-bottom: 4px;
      border-bottom: 1px solid var(--rule-soft);
      margin-bottom: 10px;
    }}

    :root {{
{light_vars}
    }}
    body.sheet-theme-{style}[data-theme="dark"] {{
{dark_vars}
    }}
    body[data-theme="dark"] {{
      color: var(--ink);
    }}
    body[data-theme="dark"]:not([class*="sheet-palette-"]) {{
      background: var(--paper) !important;
    }}
    body[data-theme="dark"] .slot-pip span {{
      background: rgba(255, 255, 255, 0.06);
      border-color: var(--rule-soft);
    }}
    body[data-theme="dark"] .slot-pip input:checked + span {{
      box-shadow: 0 0 0 1px rgba(255,255,255,0.12);
    }}
    body[data-theme="dark"] .sheet-page .v2-field,
    body[data-theme="dark"] textarea.v2-field.sheet-area {{
      color: var(--ink);
      background: transparent;
    }}
    body[data-theme="dark"] .sheet-pill-value {{
      background: rgba(255, 255, 255, 0.04);
    }}
    body[data-theme="dark"] .sheet-toolbar,
    body[data-theme="dark"] .sheet-reference-line {{
      background: rgba(22, 24, 30, 0.72);
    }}
    body[data-theme="dark"] .sheet-token {{
      background: rgba(255, 255, 255, 0.04);
    }}
    body[data-theme="dark"] .sheet-token.active {{
      color: var(--on-accent) !important;
    }}
    body[data-theme="dark"] .sheet-inspiration span {{
      background: transparent;
    }}
    body[data-theme="dark"] .sheet-inspiration input:checked + span {{
      background: var(--accent);
      box-shadow: inset 0 0 0 3px var(--paper);
    }}

    body[data-theme="mono"] {{
      --paper: #ffffff !important;
      --panel: #ffffff !important;
      --panel-soft: #f7f7f7 !important;
      --ink: #111111 !important;
      --ink-soft: #4a4a4a !important;
      --rule: rgba(17, 17, 17, 0.82) !important;
      --rule-soft: rgba(17, 17, 17, 0.20) !important;
      --shadow: none !important;
      --accent: #111111 !important;
      --accent-strong: #111111 !important;
      background: #ffffff !important;
      color: var(--ink);
    }}
    body[data-theme="mono"] .sheet-page {{
      background-image:
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(var(--accent-strong), var(--accent-strong)),
        linear-gradient(#ffffff, #ffffff),
        linear-gradient(#ffffff, #ffffff) !important;
      box-shadow: none !important;
    }}
    body[data-theme="mono"] .sheet-panel {{
      background-image:
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(var(--accent), var(--accent)),
        linear-gradient(#fbfbfb, #fbfbfb) !important;
      box-shadow: none !important;
    }}
    body[data-theme="mono"] .sheet-summary-card,
    body[data-theme="mono"] .sheet-ability-card {{
      background: #fafafa !important;
      border-left-color: #111111 !important;
    }}
    body[data-theme="mono"] .sheet-toolbar,
    body[data-theme="mono"] .sheet-reference-line {{
      background: #f4f4f4 !important;
      color: var(--ink-soft);
      border-color: var(--rule-soft);
    }}
    body[data-theme="mono"] .sheet-toolbar button {{
      background: #111111 !important;
      color: #ffffff !important;
      border-color: #111111 !important;
    }}
    body[data-theme="mono"] .sheet-toolbar button.secondary {{
      background: transparent !important;
      color: #111111 !important;
      border-color: #111111 !important;
    }}
    body[data-theme="mono"] .sheet-page .v2-field,
    body[data-theme="mono"] textarea.v2-field.sheet-area {{
      color: #111111;
      background: transparent;
    }}
    body[data-theme="mono"] .sheet-pill-value {{
      background: #ffffff !important;
      border-color: var(--rule-soft) !important;
    }}
    body[data-theme="mono"] .sheet-token {{
      background: #f8f8f8 !important;
      color: #333333 !important;
      border-left-color: #555555 !important;
    }}
    body[data-theme="mono"] .sheet-token.active {{
      background: #111111 !important;
      color: #ffffff !important;
      border-left-color: #111111 !important;
    }}
    body[data-theme="mono"] .slot-pip span {{
      background: #ffffff !important;
      border-color: rgba(17, 17, 17, 0.62) !important;
      box-shadow: none !important;
    }}
    body[data-theme="mono"] .slot-pip input:checked + span {{
      background: #111111 !important;
      border-color: #111111 !important;
      box-shadow: none !important;
    }}
    body[data-theme="mono"] .sheet-inspiration span {{
      background: transparent;
      border-color: #111111;
    }}
    body[data-theme="mono"] .sheet-inspiration input:checked + span {{
      background: #111111 !important;
      box-shadow: inset 0 0 0 3px #ffffff !important;
    }}

    @media print {{
      body[data-theme="light"] {{
        --paper: #ffffff !important;
        --panel: #ffffff !important;
        --panel-soft: rgba(0, 0, 0, 0.025) !important;
        --rule-soft: rgba(17, 17, 17, 0.18) !important;
        --shadow: none !important;
        background: #ffffff !important;
      }}
      body[data-theme="dark"] {{ background: var(--paper) !important; }}
      body[data-theme="mono"] {{ background: #ffffff !important; }}
      .sheet-page,
      .sheet-panel {{
        -webkit-print-color-adjust: exact;
        print-color-adjust: exact;
      }}
    }}
    """
    return base


def _sheet_theme_script(sheet_id: str, style: str, initial_theme: str | None = None) -> str:
    key = json.dumps(f"foundry-sheet-v{APP_STORAGE_VERSION}-theme:{sheet_id}")
    default_theme = json.dumps("light")
    initial_theme_json = json.dumps(initial_theme or "")
    return f"""
    (() => {{
      const key = {key};
      const defaultTheme = {default_theme};
      const initialTheme = {initial_theme_json};
      const themes = ["light", "dark", "mono"];
      const labels = {{
        light: "☾ Dark",
        dark: "◩ Mono",
        mono: "☀ Light",
      }};
      const params = new URLSearchParams(window.location.search);
      const override = params.get("theme");
      const saved = localStorage.getItem(key);
      const initial = override || saved || initialTheme || defaultTheme;
      document.body.setAttribute("data-theme", initial);
      const btn = document.getElementById("theme-sheet");
      const syncLabel = () => {{
        if (!btn) return;
        const t = document.body.getAttribute("data-theme");
        btn.textContent = labels[t] || labels.light;
      }};
      syncLabel();
      btn?.addEventListener("click", () => {{
        const current = document.body.getAttribute("data-theme");
        const next = themes[(themes.indexOf(current) + 1 + themes.length) % themes.length];
        window.sheetSwitch(() => {{
          document.body.setAttribute("data-theme", next);
          syncLabel();
        }}, btn);
        localStorage.setItem(key, next);
      }});
    }})();
    """


def render_character_sheet(
    data: dict[str, Any],
    sheet_id: str,
    style: str = "ledger",
    initial_theme: str | None = None,
    theme_palette: dict[str, dict[str, str]] | None = None,
    palette_decoration: str | None = None,
    include_footer: bool = True,
    paper: str = "a4",
) -> str:
    html = render_dnd_layout_template(data, sheet_id, style=style, palette=palette_decoration, paper=paper)
    html = html.replace(
        '"foundry-dnd-layout:',
        f'"foundry-sheet-v{APP_STORAGE_VERSION}-data:',
    )
    html = html.replace("dnd-layout/", f"v{APP_VERSION}/")
    html = html.replace("print-dnd-layout", "print-sheet")
    html = html.replace("reset-dnd-layout", "reset-sheet")
    html = html.replace("stale-dnd-layout", "stale-sheet")
    html = html.replace("dnd-layout-", "sheet-")
    html = html.replace("dnd-layout", "sheet")
    html = html.replace("@page { size: A4; margin: 9mm; }", f"@page {{ {PAPER_PROFILES[paper]} }}")

    overrides = _sheet_mode_overrides(style, theme_palette=theme_palette)
    fonts = embedded_font_css(style, palette_decoration)
    if paper == "letter":
        overrides += LETTER_PRINT_CSS
    html = html.replace("</style>", overrides + MOTION_CSS + fonts + "\n</style>", 1)

    toggle_btn = '<button type="button" id="print-sheet">Print / Save PDF</button>'
    new_btns = (
        '<button type="button" id="print-sheet">Print / Save PDF</button>'
        '\n          <button type="button" id="theme-sheet" class="secondary">☾ Dark</button>'
        f"\n          {long_rest_button(data)}\n          {motion_control()}"
    )
    html = html.replace(toggle_btn, new_btns, 1)

    if include_footer:
        footer_html = (
            '<footer class="sheet-footer">'
            '<span>Made by Stravinci @ stravinci.pt</span>'
            '<span>Unofficial fan-made character sheet. Not affiliated with or endorsed by Wizards of the Coast.</span>'
            '</footer>'
        )
        html = html.replace("\n    <script>", f"\n    {footer_html}\n    <script>", 1)

    theme_js = _sheet_theme_script(sheet_id, style, initial_theme=initial_theme)
    html = html.replace("</body>", f"<script>{motion_script(sheet_id)}</script>\n    <script>{theme_js}</script>\n  </body>", 1)

    return html
