"""Prepare a raw dnd5e export for derivation: one schema, active effects applied.

A Foundry export holds *source* data. The dnd5e system reshapes older data when
it loads it and applies active effects on top, and neither shows up in the file.
:func:`prepare_actor` repeats both steps, so the rules module can read one
layout whether the export came from dnd5e 3.x, 5.x, or 6.x.

Whatever cannot be applied is returned as a notice instead of being dropped
silently: a sheet that is missing a bonus should say so.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from dnd5e_formulas import (
    ABILITY_ORDER,
    _mapping,
    build_formula_context,
    has_dice,
    to_int,
    to_number,
    try_formula,
)

ABILITY_WORDS = {
    "str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma",
}
MOVEMENT_TYPES = ("walk", "burrow", "climb", "fly", "swim")
SENSE_TYPES = ("darkvision", "blindsight", "tremorsense", "truesight")

# dnd5e has moved fields between releases (mostly in 6.0). Each pair maps a
# location some release uses to the one the rules module reads. ``*`` matches
# one path segment. The same table translates active-effect keys.
_FIELD_MOVES: list[tuple[str, str]] = [
    ("attributes.init.roll.bonus", "attributes.init.bonus"),
    ("rolls.attack.bonus", "bonuses.attack"),
    ("rolls.attack.*.bonus", "bonuses.*.attack"),
    ("rolls.damage.*.bonus", "bonuses.*.damage"),
    ("rolls.ability.*.bonus", "bonuses.abilities.*"),
    ("abilities.*.check.roll.bonus", "abilities.*.bonuses.check"),
    ("abilities.*.save.roll.bonus", "abilities.*.bonuses.save"),
    ("abilities.*.attack.roll.bonus", "abilities.*.bonuses.attack"),
    ("skills.*.roll.bonus", "skills.*.bonuses.check"),
    ("tools.*.roll.bonus", "tools.*.bonuses.check"),
    *((f"attributes.movement.{kind}", f"attributes.movement.speeds.{kind}") for kind in MOVEMENT_TYPES),
    *((f"attributes.senses.{kind}", f"attributes.senses.ranges.{kind}") for kind in SENSE_TYPES),
]
_MOVE_PATTERNS = [
    (re.compile(re.escape(old).replace(r"\*", r"(\w+)") + "$"), new.replace("*", r"\1"))
    for old, new in _FIELD_MOVES
]


def _canonical_path(path: str) -> str:
    for pattern, target in _MOVE_PATTERNS:
        if pattern.match(path):
            return pattern.sub(target, path)
    return path


def _get_path(data: dict[str, Any], path: str) -> Any:
    node: Any = data
    for part in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _set_path(data: dict[str, Any], path: str, value: Any) -> None:
    *parents, last = path.split(".")
    node = data
    for part in parents:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[last] = value


def _paths_matching(data: dict[str, Any], pattern: str) -> list[str]:
    """Concrete dotted paths in ``data`` that match a ``*`` pattern."""
    found: list[tuple[str, Any]] = [("", data)]
    for part in pattern.split("."):
        step: list[tuple[str, Any]] = []
        for prefix, node in found:
            if isinstance(node, dict):
                keys = list(node) if part == "*" else [part] if part in node else []
                step += [(f"{prefix}.{key}".lstrip("."), node[key]) for key in keys]
        found = step
    return [path for path, _node in found]


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
# Item fields the rules read as mappings. Hand-edited copies and old exports
# carry nulls or bare values there.
_ITEM_MAPPINGS = (
    "activation", "armor", "description", "duration", "hd", "range", "source",
    "spellcasting", "type", "uses", "movement", "senses",
)


def _normalize_item(item: dict[str, Any]) -> dict[str, Any]:
    system = item["system"] = _mapping(item.get("system"))
    item["name"] = str(item.get("name") or "")
    if isinstance(system.get("spellcasting"), str):  # dnd5e 1.x stored only the progression
        system["spellcasting"] = {"progression": system["spellcasting"]}
    if isinstance(system.get("description"), str):
        system["description"] = {"value": system["description"]}
    for key in _ITEM_MAPPINGS:
        if key in system:
            system[key] = _mapping(system[key])

    weight = system.get("weight")
    if "weight" in system and not isinstance(weight, dict):
        system["weight"] = {"value": to_number(weight)}

    activities = system.get("activities") or {}
    if isinstance(activities, list):
        activities = {str(index): activity for index, activity in enumerate(activities)}
    system["activities"] = {
        key: activity for key, activity in _mapping(activities).items() if isinstance(activity, dict)
    }

    properties = system.get("properties") or []
    if isinstance(properties, dict):  # dnd5e 2.x: {"fin": true, "lgt": false}
        properties = [key for key, enabled in properties.items() if enabled]
    system["properties"] = [str(entry) for entry in properties]

    # Attunement was 0/1/2 (none, required, attuned) before it became a string.
    if system.get("attunement") in (1, 2):
        system["attuned"] = system["attunement"] == 2 or bool(system.get("attuned"))
        system["attunement"] = "required"

    if item.get("type") == "spell":
        _normalize_spell(system)
    elif item.get("type") == "race":
        for group, field, kinds in (("movement", "speeds", MOVEMENT_TYPES), ("senses", "ranges", SENSE_TYPES)):
            block = system.setdefault(group, {})
            values = block[field] = dict(_mapping(block.get(field)))
            for kind in kinds:
                if values.get(kind) in (None, "") and kind in block:
                    values[kind] = block[kind]
    elif item.get("type") == "class":
        hit_dice = system.setdefault("hd", {})
        hit_dice.setdefault("denomination", system.get("hitDice"))
        hit_dice.setdefault("spent", system.get("hitDiceUsed"))
    return item


def _normalize_spell(system: dict[str, Any]) -> None:
    """Older exports: ``preparation: {mode, prepared}`` instead of ``method`` and ``prepared``."""
    preparation = system.get("preparation")
    if not isinstance(preparation, dict):
        return
    mode = preparation.get("mode")
    if mode == "always":
        system.setdefault("method", "spell")
        system.setdefault("prepared", 2)
        return
    system.setdefault("method", "spell" if mode == "prepared" else mode or "")
    system.setdefault("prepared", int(bool(preparation.get("prepared"))))


def _normalize_armor_class(attributes: dict[str, Any]) -> None:
    """One AC layout: ``override``, ``calcs``, ``formulas``, ``flat``, ``bonus``, ``min``."""
    ac = attributes["ac"] = dict(_mapping(attributes.get("ac")))
    calc = ac.pop("calc", None)
    if not calc and ac.get("value") not in (None, "") and ac.get("override") is None:
        ac["override"] = to_int(ac["value"])  # typed in by hand before AC was calculated
    _select_ac_calculation(ac, calc)
    if ac.get("formula") and not ac.get("formulas"):
        ac["formulas"] = [{"formula": ac["formula"]}] if calc == "custom" else []
    ac["calcs"] = list(ac.get("calcs") or ["unarmored", "armored"])
    ac["formulas"] = [entry for entry in ac.get("formulas") or [] if isinstance(entry, dict)]


def _select_ac_calculation(ac: dict[str, Any], calc: str | None) -> None:
    if calc == "flat":
        if ac.get("override") is None and ac.get("flat") is not None:
            ac["override"] = to_int(ac["flat"])
    elif calc == "natural":
        ac["calcs"] = ["natural"]
    elif calc and calc not in ("default", "custom"):
        current = list(ac.get("calcs") or ["unarmored", "armored"])
        ac["calcs"] = [*current, calc] if calc not in current else current


def _normalize(actor: dict[str, Any]) -> dict[str, Any]:
    actor = copy.deepcopy(actor)
    system = actor["system"] = _mapping(actor.get("system"))
    for key in ("abilities", "attributes", "bonuses", "currency", "details", "skills", "spells", "tools", "traits"):
        system[key] = _mapping(system.get(key))
    for group in ("abilities", "skills", "tools", "spells"):
        system[group] = {key: _mapping(value) for key, value in system[group].items()}
    for code in ABILITY_ORDER:
        system["abilities"].setdefault(code, {})
    for group in ("hp", "init", "movement", "senses"):
        system["attributes"][group] = _mapping(system["attributes"].get(group))
    for key, trait in system["traits"].items():
        if isinstance(trait, dict) and not isinstance(trait.get("value"), list):
            trait["value"] = []
        elif trait is None:
            system["traits"][key] = {}

    for old, _new in _FIELD_MOVES:
        for path in _paths_matching(system, old):
            value, target = _get_path(system, path), _canonical_path(path)
            if value not in (None, "") and _get_path(system, target) in (None, ""):
                _set_path(system, target, value)
    _normalize_armor_class(system["attributes"])
    actor["items"] = [_normalize_item(item) for item in actor.get("items") or [] if isinstance(item, dict)]
    _merge_species(actor)
    return actor


def _merge_species(actor: dict[str, Any]) -> None:
    """Fill speeds and senses the character does not set itself from its species, as Foundry does.

    This happens before active effects, so "+10 speed" adds to the species' speed.
    """
    race = next((item["system"] for item in actor["items"] if item.get("type") == "race"), {})
    for group, field, kinds in (("movement", "speeds", MOVEMENT_TYPES), ("senses", "ranges", SENSE_TYPES)):
        own = actor["system"]["attributes"][group]
        species = _mapping(race.get(group))
        values = own[field] = dict(_mapping(own.get(field)))
        for kind in kinds:
            if values.get(kind) in (None, "", 0, "0"):
                values[kind] = _mapping(species.get(field)).get(kind)
        own["units"] = own.get("units") or species.get("units")


# --------------------------------------------------------------------------- #
# Active effects
# --------------------------------------------------------------------------- #
_MODES = {"custom": 0, "multiply": 1, "add": 2, "subtract": 2, "downgrade": 3, "upgrade": 4, "override": 5}
_CUSTOM, _MULTIPLY, _ADD, _DOWNGRADE, _UPGRADE, _OVERRIDE = range(6)

# Formula fields are joined as text and evaluated later, once every effect has
# been applied, because they may refer to values another effect changes.
_FORMULA_FIELDS = re.compile(
    r"bonuses\.\w+(\.\w+)?$|(abilities|skills|tools)\.\w+\.bonuses\.\w+$|attributes\.init\.bonus$"
    r"|attributes\.ac\.(bonus|min)$|attributes\.hp\.bonuses\.\w+$|attributes\.movement\.bonus$"
)
_NUMBER_FIELDS = re.compile(
    r"(abilities|skills|tools)\.\w+\.(value|proficient)$|attributes\.ac\.(flat|override)$"
    r"|attributes\.hp\.(max|tempmax)$|attributes\.movement\.speeds\.\w+$|attributes\.senses\.ranges\.\w+$"
    r"|attributes\.movement\.multiplier$|spells\.\w+\.override$"
)
_LIST_FIELDS = re.compile(
    r"traits\.(dr|di|dv|ci|languages|armorProf|weaponProf)\.value$|traits\.weaponProf\.mastery\.value$"
    r"|attributes\.ac\.calcs$"
)
_TEXT_FIELDS = re.compile(
    r"attributes\.spellcasting$|attributes\.init\.ability$|skills\.\w+\.ability$|traits\.size$"
    r"|traits\.(dr|di|dv|ci|languages|armorProf|weaponProf)\.custom$"
)
# Things a printed sheet has no place for (advantage, death saves, limits, …).
# Leaving them out is expected, so they do not deserve a notice.
_IRRELEVANT = re.compile(
    r"\.(mode|min|max)$|^attributes\.(death|concentration|encumbrance|exhaustion|attunement|hd|inspiration)\b"
    r"|^(resources|details|currency)\."
)


# Field paths a reader is likely to meet in a notice, in words.
_FIELD_NAMES = [
    (r"bonuses\.abilities\.save", "all saving throws"),
    (r"bonuses\.abilities\.check", "all ability checks"),
    (r"bonuses\.abilities\.skill", "all skill checks"),
    (r"bonuses(\.\w+)?\.attack", "attack rolls"),
    (r"bonuses\.spell\.dc", "the spell save DC"),
    (r"abilities\.(\w+)\.bonuses\.(\w+)", r"\1 \2s"),
    (r"abilities\.(\w+)\.value", r"the \1 score"),
    (r"skills\.(\w+)\..*", r"the skill “\1”"),
    (r"attributes\.init\..*", "initiative"),
    (r"attributes\.ac\..*", "armor class"),
    (r"attributes\.hp\..*", "hit points"),
    (r"attributes\.movement\..*", "speed"),
]


def _field_name(path: str) -> str:
    for pattern, words in _FIELD_NAMES:
        match = re.fullmatch(pattern, path)
        if match:
            return re.sub(r"\w+", lambda word: ABILITY_WORDS.get(word[0], word[0]), match.expand(words))
    return path


def _is_suppressed(item: dict[str, Any]) -> bool:
    """Whether Foundry ignores this item's effects: not worn, or not attuned."""
    system = item["system"]
    wearable = item.get("type") != "consumable" or system.get("type", {}).get("value") in ("rod", "trinket", "wand")
    if wearable and system.get("equipped") is False:
        return True
    return system.get("attunement") == "required" and not system.get("attuned")


def _change_mode(change: dict[str, Any]) -> int:
    kind = change.get("type")
    if isinstance(kind, str) and kind in _MODES:
        return _MODES[kind]
    return to_int(change.get("mode"), _ADD)


def _is_temporary(effect: dict[str, Any]) -> bool:
    """Whether an effect runs out, like Rage or Bless."""
    duration = _mapping(effect.get("duration"))
    return any(to_number(duration.get(key)) > 0 for key in ("value", "seconds", "rounds", "turns"))


def _active_changes(actor: dict[str, Any]) -> tuple[list[tuple[str, dict[str, Any]]], list[str]]:
    """Every lasting change as (source label, change), in Foundry's order, plus notices.

    Temporary effects are left out: a rage that was running on export day does
    not belong on a printed sheet.
    """
    sources = [("", actor.get("effects"), False)]
    for item in actor["items"]:
        if not _is_suppressed(item):
            has_armor_class = item.get("type") == "equipment" and to_int(item["system"].get("armor", {}).get("value")) > 0
            sources.append((item["name"], item.get("effects"), has_armor_class))
    found, notices = [], []
    for owner, effects, has_armor_class in sources:
        for effect in effects or []:
            if not isinstance(effect, dict) or effect.get("disabled") or effect.get("type") == "enchantment":
                continue
            if owner and effect.get("transfer") is False:
                continue
            label = str(effect.get("name") or effect.get("label") or "Unnamed effect")
            if owner and owner.casefold() != label.casefold():
                label = f"{label} ({owner})"
            changes = effect.get("changes") or _mapping(effect.get("system")).get("changes") or []
            changes = [change for change in changes if isinstance(change, dict) and change.get("key")]
            if changes and _is_temporary(effect):
                notices.append(f"“{effect.get('name') or label}” is temporary, so the sheet leaves its bonuses out.")
                continue
            for change in changes:
                if str(change["key"]).strip() != "system.attributes.ac.value":
                    found.append((label, change))
                elif _change_mode(change) == _ADD and not has_armor_class:
                    # Foundry works armor class out afterwards, which undoes such changes.
                    notices.append(f"“{label}” changes armor class in an old way that Foundry ignores. The sheet does the same.")

    def priority(entry: tuple[str, dict[str, Any]]) -> float:
        change = entry[1]
        return to_number(change.get("priority"), _change_mode(change) * 10)

    return sorted(found, key=priority), notices


def _combine(current: Any, delta: float, mode: int) -> float:
    if current in (None, "") and mode in (_UPGRADE, _DOWNGRADE):
        return delta
    base = to_number(current)
    if mode == _MULTIPLY:
        return base * delta
    if mode == _DOWNGRADE:
        return min(base, delta)
    if mode == _UPGRADE:
        return max(base, delta)
    return delta if mode == _OVERRIDE else base + delta


def _apply_change(actor: dict[str, Any], change: dict[str, Any], ctx: dict[str, int]) -> str | None:
    """Apply one change in place. Returns why it was left out, or None."""
    key, mode, value = str(change["key"]).strip(), _change_mode(change), change.get("value")
    if key.startswith("flags.dnd5e."):
        enabled = str(value).strip().lower() not in ("", "0", "false", "none")
        _set_path(actor, key, enabled)
        return None
    if not key.startswith("system."):
        return None  # token, lighting, and module data: nothing the sheet shows
    path = _canonical_path(key.removeprefix("system."))
    system = actor["system"]
    unsupported = f"changes {_field_name(path)}, which the sheet cannot work out"
    if mode == _CUSTOM and path != "attributes.ac.calc":
        return unsupported

    if path == "attributes.ac.calc":
        ac = system["attributes"]["ac"]
        if value == "flat":
            ac["override"] = to_int(ac.get("flat"))
        else:
            _select_ac_calculation(ac, str(value))
        return None
    if path == "attributes.ac.formula":
        system["attributes"]["ac"]["formulas"].append({"formula": str(value)})
        return None
    if _LIST_FIELDS.match(path):
        entries = _get_path(system, path)
        entries = [] if mode == _OVERRIDE or not isinstance(entries, list) else entries
        added = value if isinstance(value, list) else re.split(r"[;,]\s*", str(value))
        _set_path(system, path, entries + [entry for entry in added if entry and entry not in entries])
        return None
    if _TEXT_FIELDS.match(path):
        current = _get_path(system, path)
        joined = mode == _ADD and path.endswith(".custom") and current
        _set_path(system, path, f"{current}; {value}" if joined else value)
        return None

    text = str(value if value is not None else "").strip()
    if change.get("type") == "subtract":
        text = f"-({text})"
    if _FORMULA_FIELDS.match(path):
        current = str(_get_path(system, path) or "").strip()
        flat_text = re.sub(r"\d*d\d+(?:[a-z]+\d*)*", "0", text.lstrip("+ "))
        if mode not in (_ADD, _OVERRIDE) or (text and try_formula(flat_text, ctx) is None):
            return unsupported
        _set_path(system, path, f"{current} + {text.lstrip('+ ')}" if current and mode == _ADD else text)
        if has_dice(text) and not path.endswith(".damage"):
            return f"adds {text.lstrip('+ ')} to {_field_name(path)}: roll it separately, the sheet prints flat bonuses only"
        return None
    if _NUMBER_FIELDS.match(path):
        if path.startswith("attributes.movement.speeds.") and text == "@attributes.movement.walk" and mode == _OVERRIDE:
            _set_path(system, path, text)  # follows the walking speed, whatever that becomes
            return None
        delta = _strict_number(text, ctx)
        if delta is None:
            if "?" in text:
                text = "a conditional formula"
            verb = "adds" if mode == _ADD else "sets"
            what = f"{text} to {_field_name(path)}" if mode == _ADD else f"{_field_name(path)} to {text}"
            return f"{verb} {what}, which the sheet cannot work out"
        if path == "attributes.hp.max" and mode == _ADD and system["attributes"]["hp"].get("max") in (None, ""):
            path = "attributes.hp.bonuses.overall"  # keep "calculated from class levels" intact
            _set_path(system, path, f"{_get_path(system, path) or 0} + {int(delta)}")
            return None
        _set_path(system, path, _combine(_get_path(system, path), delta, mode))
        return None
    return None if _IRRELEVANT.search(path) else unsupported


def _strict_number(text: str, ctx: dict[str, int]) -> float | None:
    """Evaluate an effect value, or None when it is not a plain number or known formula."""
    try:
        return float(text)
    except ValueError:
        pass
    if text.lower() in ("true", "false"):
        return float(text.lower() == "true")
    references = re.findall(r"@[\w.\-]+", text)
    if not references or any(reference not in ctx for reference in references) or has_dice(text):
        return None
    value = try_formula(text, ctx)
    return None if value is None else float(value)


def prepare_actor(actor: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return a normalized copy of ``actor`` with its active effects applied, plus notices."""
    prepared = _normalize(actor)
    ctx = build_formula_context(prepared)
    changes, notices = _active_changes(prepared)
    notices = list(dict.fromkeys(notices))
    for label, change in changes:
        problem = _apply_change(prepared, change, ctx)
        if problem:
            notice = f"“{label}” {problem}."
            if notice not in notices:
                notices.append(notice)
    return prepared, notices
