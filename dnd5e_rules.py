"""Derive dnd5e character-sheet values from a Foundry actor export.

Pure data in, data out: nothing here knows about HTML, themes, or files.
"""

from __future__ import annotations

import hashlib
import html
import math
import re
from collections import defaultdict
from typing import Any

from dnd5e_actor import MOVEMENT_TYPES, SENSE_TYPES, prepare_actor
from dnd5e_formulas import (
    ABILITY_ORDER,
    _mapping,
    advancement_records,
    build_formula_context,
    class_identifier,
    find_items,
    flat_bonus,
    has_dice,
    resolve_formula,
    slugify,
    substitute_refs,
    to_int,
    to_number,
)

ABILITY_LABELS = {
    "str": "Strength",
    "dex": "Dexterity",
    "con": "Constitution",
    "int": "Intelligence",
    "wis": "Wisdom",
    "cha": "Charisma",
}
SCHOOL_LABELS = {
    "abj": "Abjuration",
    "con": "Conjuration",
    "div": "Divination",
    "enc": "Enchantment",
    "evo": "Evocation",
    "ill": "Illusion",
    "nec": "Necromancy",
    "trs": "Transmutation",
}
SPELL_PROPERTY_LABELS = {
    "vocal": "V",
    "somatic": "S",
    "material": "M",
    "concentration": "Concentration",
    "ritual": "Ritual",
}
SKILLS = [
    ("acr", "Acrobatics", "dex"),
    ("ani", "Animal Handling", "wis"),
    ("arc", "Arcana", "int"),
    ("ath", "Athletics", "str"),
    ("dec", "Deception", "cha"),
    ("his", "History", "int"),
    ("ins", "Insight", "wis"),
    ("itm", "Intimidation", "cha"),
    ("inv", "Investigation", "int"),
    ("med", "Medicine", "wis"),
    ("nat", "Nature", "int"),
    ("prc", "Perception", "wis"),
    ("prf", "Performance", "cha"),
    ("per", "Persuasion", "cha"),
    ("rel", "Religion", "int"),
    ("slt", "Sleight of Hand", "dex"),
    ("ste", "Stealth", "dex"),
    ("sur", "Survival", "wis"),
]
# Foundry codes whose title-cased form would read wrong. Everything else goes
# through pretty_code().
LANGUAGE_LABELS = {
    "cant": "Thieves' Cant",
    "deep": "Deep Speech",
    "sign": "Common Sign Language",
}
TOOL_LABELS = {
    "alchemist": "Alchemist's Supplies",
    "art": "Artisan's Tools",
    "brewer": "Brewer's Supplies",
    "calligrapher": "Calligrapher's Supplies",
    "card": "Playing Cards",
    "carpenter": "Carpenter's Tools",
    "cartographer": "Cartographer's Tools",
    "chess": "Dragonchess Set",
    "cobbler": "Cobbler's Tools",
    "cook": "Cook's Utensils",
    "disg": "Disguise Kit",
    "forg": "Forgery Kit",
    "game": "Gaming Set",
    "glassblower": "Glassblower's Tools",
    "herb": "Herbalism Kit",
    "jeweler": "Jeweler's Tools",
    "leatherworker": "Leatherworker's Tools",
    "mason": "Mason's Tools",
    "music": "Musical Instrument",
    "navg": "Navigator's Tools",
    "painter": "Painter's Supplies",
    "panflute": "Pan Flute",
    "pois": "Poisoner's Kit",
    "potter": "Potter's Tools",
    "smith": "Smith's Tools",
    "thief": "Thieves' Tools",
    "tinker": "Tinker's Tools",
    "vehicle": "Vehicles",
    "weaver": "Weaver's Tools",
    "woodcarver": "Woodcarver's Tools",
}
WEAPON_LABELS = {
    "handcrossbow": "Hand Crossbow",
    "heavycrossbow": "Heavy Crossbow",
    "lightcrossbow": "Light Crossbow",
    "lighthammer": "Light Hammer",
    "warpick": "War Pick",
}
# Trait key in the export -> how the sheet names it.
DEFENSE_LABELS = {
    "dr": "Resistances",
    "di": "Immunities",
    "dv": "Vulnerabilities",
    "ci": "Condition Immunities",
}
ARMOR_PROF_LABELS = {
    "lgt": "Light Armor",
    "med": "Medium Armor",
    "hvy": "Heavy Armor",
    "shl": "Shields",
}
WEAPON_PROF_LABELS = {
    "sim": "Simple Weapons",
    "mar": "Martial Weapons",
}
UNIT_LABELS = {
    "ft": "ft",
    "touch": "Touch",
    "self": "Self",
    "inst": "Instant",
    "minute": "Minute",
    "hour": "Hour",
}
POOL_RESOURCE_IDS: frozenset[str] = frozenset({
    "lay-on-hands",
    "healing-light",
})
SPENDABLE_RESOURCE_IDS: frozenset[str] = frozenset({
    "bardic-inspiration",
    "bardic-inspiration-d8",
    "rage",
    "channel-divinity",
    "divine-intervention",
    "wild-shape",
    "wild-companion",
    "second-wind",
    "action-surge",
    "indomitable",
    "superiority-dice",
    "combat-superiority",
    "ki",
    "ki-points",
    "focus-points",
    "stunning-strike",
    "wholeness-of-body",
    "quickened-healing",
    "divine-sense",
    "lay-on-hands",
    "sorcery-points",
    "font-of-magic",
    "mystic-arcanum",
    "healing-light",
    "tomb-of-levistus",
    "arcane-recovery",
    "lucky",
    "fey-touched",
    "breath-weapon",
    "relentless-endurance",
})


def is_spendable_resource(entry: dict[str, Any]) -> bool:
    if to_int(entry.get("uses_max")) < 1:
        return False
    identifier = (entry.get("identifier") or "").strip().lower()
    if identifier and identifier in SPENDABLE_RESOURCE_IDS:
        return True
    return slugify(entry.get("name", "")) in SPENDABLE_RESOURCE_IDS


def is_pool_resource(entry: dict[str, Any]) -> bool:
    identifier = (entry.get("identifier") or "").strip().lower()
    if identifier and identifier in POOL_RESOURCE_IDS:
        return True
    return slugify(entry.get("name", "")) in POOL_RESOURCE_IDS


def signed(value: int) -> str:
    return f"{value:+d}"


def pluralize(label: str, amount: str | int | float | None) -> str:
    if amount in (None, "", 1, 1.0, "1"):
        return label
    return f"{label}s"


def pretty_code(code: str) -> str:
    return code.replace("-", " ").replace("_", " ").title()


_ENRICHER_RE = re.compile(r"\[\[(/?\w*)\s*([^\]]*)\]\](?:\{([^}]*)\})?")
_REFERENCE_RE = re.compile(r"&Reference\[([^\]]+)\](?:\{([^}]*)\})?", re.IGNORECASE)


def _enricher_text(match: re.Match[str]) -> str:
    """Readable text for a Foundry inline command such as ``[[/save dex 15]]``."""
    command, body, label = match.group(1).lower(), match.group(2).strip(), match.group(3)
    if label:
        return label
    if command == "lookup":
        return ""  # a value from the live actor; there is nothing to print
    options = dict(re.findall(r"(\w+)=(\S+)", body))
    words = [word for word in re.sub(r"\w+=\S+", "", body).split() if word != "average"]
    if command in ("/save", "/check", "/skill", "/tool", "/concentration"):
        dc = options.get("dc") or next((word for word in words if word.isdigit()), "")
        subject = options.get("skill") or options.get("tool") or options.get("ability")
        subject = subject or next((word for word in words if not word.isdigit()), "")
        names = {code: name for code, name, _ability in SKILLS} | ABILITY_LABELS | TOOL_LABELS
        kind = {"/save": "saving throw", "/concentration": "concentration check"}.get(command, "check")
        return " ".join(part for part in (f"DC {dc}" if dc else "", names.get(subject, pretty_code(subject)), kind) if part)
    if command in ("/heal", "/healing"):
        return f"{' '.join(words)} hit points".strip()
    if command.startswith("/") or not command:
        return " ".join(words) or body
    return f"{command} {body}".strip()  # a bare roll: [[2d6 + 1]]


def _reference_text(match: re.Match[str]) -> str:
    if match.group(2):
        return match.group(2)
    first = match.group(1).split(" apply=")[0].strip()
    return pretty_code(first.split("=", 1)[-1])


def normalize_foundry_refs(text: str) -> str:
    if not text:
        return ""

    def macro_replacer(match: re.Match[str]) -> str:
        inner = match.group(1)
        label = match.group(2)
        if label:
            return label
        parts = [part.strip() for part in inner.split("|")]
        return next((part for part in reversed(parts) if part), "")

    text = re.sub(r"@Embed\[[^\]]*\](?:\{[^}]*\})?", "", text)
    text = re.sub(r"@\w+\[([^\]]+)\](?:\{([^}]+)\})?", macro_replacer, text)
    text = _REFERENCE_RE.sub(_reference_text, text)
    return _ENRICHER_RE.sub(_enricher_text, text)


def html_to_text(value: str) -> str:
    if not value:
        return ""
    value = normalize_foundry_refs(str(value))
    value = re.sub(r"<\s*br\s*/?\s*>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"</\s*(p|div|li|h\d|tr)\s*>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", "", value)
    value = html.unescape(value)
    value = re.sub(r"\r", "", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    value = re.sub(r"[ \t]+", " ", value)
    return value.strip()


def compact_text(value: str) -> str:
    return re.sub(r"\s+", " ", html_to_text(value)).strip()


def first_sentence(value: str) -> str:
    text = compact_text(value)
    if not text:
        return ""
    match = re.search(r"(.+?[.!?])(?:\s|$)", text)
    return match.group(1) if match else text


def excerpt_text(value: str, max_chars: int = 360) -> str:
    text = compact_text(value)
    if len(text) <= max_chars:
        return text

    sentences = re.split(r"(?<=[.!?])\s+", text)
    excerpt = ""
    for sentence in sentences:
        candidate = f"{excerpt} {sentence}".strip()
        if len(candidate) <= max_chars:
            excerpt = candidate
        else:
            break

    if excerpt and len(excerpt) >= max_chars * 0.6:
        return excerpt

    truncated = text[:max_chars].rsplit(" ", 1)[0].rstrip(",;:")
    return f"{truncated}..."


def format_units(value: Any, units: str | None) -> str:
    if units == "touch":
        return "Touch"
    if units == "self":
        return "Self"
    if units == "inst":
        return "Instant"
    if value in (None, "", 0, "0"):
        return UNIT_LABELS.get(units or "", pretty_code(units or ""))
    label = UNIT_LABELS.get(units or "", units or "")
    if label in {"ft"}:
        return f"{value} {label}".strip()
    return f"{value} {pluralize(label, value)}".strip()


def format_activation(data: dict[str, Any]) -> str:
    value = data.get("value")
    action_type = data.get("type") or ""
    if action_type == "bonus":
        return "Bonus Action"
    if action_type == "reaction":
        return "Reaction"
    if action_type == "action":
        return f"{value or 1} Action"
    if action_type == "special":
        return "Special"
    if action_type:
        return pretty_code(action_type)
    return "Passive"


def format_range(data: dict[str, Any]) -> str:
    units = data.get("units")
    value = data.get("value")
    long_range = data.get("long")
    if value in (None, "", 0, "0") and units == "self":
        return "Self"
    if value in (None, "", 0, "0") and units == "touch":
        return "Touch"
    if value in (None, "", 0, "0") and units == "ft":
        return ""
    if value not in (None, "", 0, "0") and long_range not in (None, "", 0, "0"):
        return f"{value}/{long_range} {UNIT_LABELS.get(units or '', units or '')}".strip()
    return format_units(value, units)


def format_duration(data: dict[str, Any]) -> str:
    return format_units(data.get("value"), data.get("units"))


def format_recovery(uses: dict[str, Any]) -> str:
    recovery = uses.get("recovery") or []
    labels: list[str] = []
    for entry in recovery:
        if entry.get("type") == "recoverAll" and entry.get("period") == "lr":
            labels.append("Long Rest")
        elif entry.get("type") == "recoverAll" and entry.get("period") == "sr":
            labels.append("Short Rest")
        elif entry.get("type") == "formula" and entry.get("period") == "sr":
            labels.append(f"+{entry.get('formula', '?')} on Short Rest")
        elif entry.get("period"):
            labels.append(pretty_code(entry["period"]))
    return ", ".join(labels)


def format_spell_properties(properties: list[str]) -> str:
    labels = [SPELL_PROPERTY_LABELS[property_code] for property_code in SPELL_PROPERTY_LABELS if property_code in properties]
    return ", ".join(labels)


def coin_counts(currency: dict[str, Any]) -> dict[str, int]:
    return {coin: to_int(currency.get(coin, 0)) for coin in ["cp", "sp", "ep", "gp", "pp"]}


def human_school(code: str) -> str:
    return SCHOOL_LABELS.get(code, pretty_code(code))


def source_label(source: dict[str, Any]) -> str:
    if not isinstance(source, dict):
        return ""
    book = source.get("book") or source.get("custom") or ""
    page = source.get("page")
    if book and page:
        return f"{book} p. {page}"
    return str(book or "")


def ordered_activities(system_data: dict[str, Any]) -> list[dict[str, Any]]:
    activities = system_data.get("activities", {})
    return sorted(
        activities.values(),
        key=lambda activity: (
            to_int(activity.get("sort")),
            activity.get("name") or "",
            activity.get("_id") or "",
        ),
    )


def first_activity(system_data: dict[str, Any]) -> dict[str, Any] | None:
    activities = ordered_activities(system_data)
    return activities[0] if activities else None


def class_levels(actor: dict[str, Any]) -> list[dict[str, Any]]:
    classes = []
    for item in find_items(actor, "class"):
        levels = to_int(_mapping(item.get("system")).get("levels"))
        classes.append({"name": item.get("name") or "Class", "levels": levels, "item": item})
    return classes


def primary_class_slug(actor: dict[str, Any]) -> str | None:
    classes = class_levels(actor)
    if not classes:
        return None
    primary = max(classes, key=lambda entry: entry["levels"])
    identifier = _mapping(primary["item"].get("system")).get("identifier")
    name = (identifier or primary["name"]).strip().lower()
    return name or None


def _item_type(item: dict[str, Any]) -> str:
    return item["system"].get("type", {}).get("value") or ""


def _is_magic(item: dict[str, Any]) -> bool:
    """Magic bonuses count only on magic items, and only while any required attunement is met."""
    system = item["system"]
    return "mgc" in system["properties"] and (system.get("attunement") != "required" or bool(system.get("attuned")))


# --------------------------------------------------------------------------- #
# Armor class
# --------------------------------------------------------------------------- #
ARMOR_TYPES = frozenset({"light", "medium", "heavy", "natural"})

# dnd5e's AC calculations: formula, then whether it needs armor and a shield
# (None: either way). The best one that applies wins.
AC_CALCULATIONS: dict[str, tuple[str, bool | None, bool | None]] = {
    "natural": ("@attributes.ac.flat", None, None),
    "armored": ("@attributes.ac.armor + @attributes.ac.clamped.dex", True, None),
    "unarmored": ("10 + @abilities.dex.mod", False, None),
    "mage": ("13 + @abilities.dex.mod", False, None),
    "draconic": ("13 + @abilities.dex.mod", False, None),
    "unarmoredMonk": ("10 + @abilities.dex.mod + @abilities.wis.mod", False, False),
    "unarmoredBarb": ("10 + @abilities.dex.mod + @abilities.con.mod", False, None),
    "unarmoredBard": ("10 + @abilities.dex.mod + @abilities.cha.mod", False, False),
}


def _armor_value(item: dict[str, Any], ctx: dict[str, int]) -> int:
    armor = item["system"].get("armor", {})
    return to_int(armor.get("value")) + (flat_bonus(armor.get("magicalBonus"), ctx) if _is_magic(item) else 0)


def _armor_dex(item: dict[str, Any], dex_mod: int) -> int:
    """Dex that applies in this armor. Heavy armor ignores Dex entirely, penalties included."""
    if _item_type(item) == "heavy":
        return 0
    cap = item["system"].get("armor", {}).get("dex")
    return dex_mod if cap in (None, "") else min(dex_mod, to_int(cap))


def equipped_armor(actor: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(body armor, shields) being worn. Cloaks, rings, and clothes are neither."""
    worn = [item for item in find_items(actor, "equipment") if item["system"].get("equipped")]
    armor = [
        item for item in worn
        if _item_type(item) in ARMOR_TYPES
        or (not _item_type(item) and to_int(item["system"].get("armor", {}).get("value")) >= 10)
    ]
    return armor, [item for item in worn if _item_type(item) == "shield"]


def derive_armor_class(actor: dict[str, Any], ctx: dict[str, int]) -> tuple[int, int]:
    """(armor class, the shield's part of it)."""
    ac = actor["system"]["attributes"]["ac"]
    armor, shields = equipped_armor(actor)
    shield_bonus = max((_armor_value(item, ctx) for item in shields), default=0)
    if ac.get("override") not in (None, ""):
        return to_int(ac["override"]), shield_bonus

    dex_mod = ctx["@abilities.dex.mod"]
    values = {**ctx, "@attributes.ac.flat": to_int(ac.get("flat"))}
    if armor:
        best = max(armor, key=lambda item: _armor_value(item, ctx) + _armor_dex(item, dex_mod))
        values["@attributes.ac.armor"] = _armor_value(best, ctx)
        values["@attributes.ac.dex"] = values["@attributes.ac.clamped.dex"] = _armor_dex(best, dex_mod)

    candidates = [resolve_formula(entry.get("formula"), values) for entry in ac["formulas"]]
    for calc in ac["calcs"]:
        formula, needs_armor, needs_shield = AC_CALCULATIONS.get(calc, ("", None, None))
        if formula and needs_armor in (None, bool(armor)) and needs_shield in (None, bool(shields)):
            candidates.append(resolve_formula(formula, values))
    base = max(candidates, default=0) or 10 + dex_mod
    total = base + shield_bonus + flat_bonus(ac.get("bonus"), ctx)
    return max(total, flat_bonus(ac.get("min"), ctx)), shield_bonus


# --------------------------------------------------------------------------- #
# Hit points, hit dice, movement
# --------------------------------------------------------------------------- #
def _hit_die(cls: dict[str, Any]) -> int:
    return to_int(str(cls["system"].get("hd", {}).get("denomination") or "").lower().lstrip("d"))


def max_hit_points(actor: dict[str, Any], ctx: dict[str, int]) -> int | None:
    """Maximum HP, or None when the export does not contain enough to know it.

    Foundry leaves ``hp.max`` empty unless a player typed one in, and works it
    out from the hit points recorded for each class level.
    """
    hp = actor["system"]["attributes"]["hp"]
    if hp.get("max") not in (None, ""):
        return to_int(hp["max"])
    con_mod, total, levels_found = ctx["@abilities.con.mod"], 0, False
    for cls in find_items(actor, "class"):
        die = _hit_die(cls)
        record = next((entry for entry in advancement_records(cls) if entry.get("type") == "HitPoints"), {})
        for gained in _mapping(record.get("value")).values():
            rolled = {"max": die, "avg": die // 2 + 1}.get(gained) if isinstance(gained, str) else to_int(gained)
            if rolled:
                levels_found = True
                total += max(rolled + con_mod, 1)
    if not levels_found:
        return None
    bonuses = _mapping(hp.get("bonuses"))
    return total + flat_bonus(bonuses.get("level"), ctx) * ctx["@details.level"] + flat_bonus(bonuses.get("overall"), ctx)


def missing_hit_point_levels(actor: dict[str, Any]) -> str:
    """Notice for class levels without recorded hit points, which Foundry counts as zero."""
    if actor["system"]["attributes"]["hp"].get("max") not in (None, ""):
        return ""
    missing = []
    for cls in find_items(actor, "class"):
        record = next((entry for entry in advancement_records(cls) if entry.get("type") == "HitPoints"), {})
        count = to_int(cls["system"].get("levels")) - sum(1 for gained in _mapping(record.get("value")).values() if gained)
        if count > 0:
            missing.append(f"{count} {cls['name']} level{'s' if count > 1 else ''}")
    return f"Maximum hit points are too low: nothing is recorded for {', '.join(missing)}." if missing else ""


def hit_dice(actor: dict[str, Any]) -> tuple[str, int]:
    """("1d10 + 9d6", dice spent), across every class."""
    pools: dict[int, int] = {}
    spent = 0
    for cls in find_items(actor, "class"):
        die = _hit_die(cls)
        pools[die] = pools.get(die, 0) + to_int(cls["system"].get("levels"))
        spent += to_int(cls["system"].get("hd", {}).get("spent"))
    label = " + ".join(f"{count}d{die}" if die else str(count) for die, count in pools.items() if count)
    return label or "0", spent


def movement_speeds(actor: dict[str, Any], ctx: dict[str, int]) -> dict[str, int]:
    """Speeds by movement type, after bonuses and the penalty for armor that is too heavy."""
    movement = actor["system"]["attributes"]["movement"]
    bonus = flat_bonus(movement.get("bonus"), ctx)
    multiplier = to_number(movement.get("multiplier"), 1)
    ignores_armor = _mapping(_mapping(actor.get("flags")).get("dnd5e")).get("ignoreArmorSpeedReduction")
    armor, _shields = equipped_armor(actor)
    too_heavy = any(to_int(item["system"].get("strength")) > ctx["@abilities.str.value"] for item in armor)
    reduction = 10 if too_heavy and not ignores_armor else 0
    speeds = {}
    for kind in MOVEMENT_TYPES:
        speed = flat_bonus(movement["speeds"].get(kind), ctx)
        if speed > 0:
            speeds[kind] = int(max(0, speed - reduction + bonus) * multiplier)
    return speeds


# --------------------------------------------------------------------------- #
# Attacks
# --------------------------------------------------------------------------- #
def is_weapon_proficient(actor: dict[str, Any], weapon: dict[str, Any]) -> bool:
    trait = _mapping(actor["system"]["traits"].get("weaponProf"))
    known = trait.get("value") or []
    kind = _item_type(weapon)
    return (
        weapon["name"] == "Unarmed Strike"
        or kind == "natural"
        or (kind.startswith("simple") and "sim" in known)
        or (kind.startswith("martial") and "mar" in known)
        or (weapon["system"].get("type", {}).get("baseItem") or None) in known
    )


def _attack_activity(weapon: dict[str, Any]) -> dict[str, Any]:
    """The weapon's first attack activity (exports from before activities have none)."""
    return next((entry for entry in ordered_activities(weapon["system"]) if entry.get("type") == "attack" or entry.get("attack")), {})


def attack_ability_code(weapon: dict[str, Any], ctx: dict[str, int], spell_ability: str = "") -> str | None:
    """The ability a weapon attack uses, or None when it uses none."""
    chosen = _mapping(_attack_activity(weapon).get("attack")).get("ability") or weapon["system"].get("ability")
    if chosen == "none":
        return None
    if chosen == "spellcasting" and spell_ability:
        return spell_ability
    if chosen in ABILITY_ORDER:
        return chosen
    if "fin" in weapon["system"]["properties"] or _item_type(weapon) == "natural":
        return max(("str", "dex"), key=lambda code: ctx[f"@abilities.{code}.mod"])
    return "dex" if _item_type(weapon).endswith("R") else "str"


def simplify_damage(formula: str) -> str:
    """Add up the constants of a damage formula: ``1d8 + 1 + 3`` becomes ``1d8 + 4``."""
    if re.search(r"[*/()]", formula):
        return formula.strip()
    dice, constant = "", 0
    for sign, term in re.findall(r"([+-]?)\s*([^\s+-]+)", formula):
        if term.isdigit():
            constant += -int(term) if sign == "-" else int(term)
        else:
            dice += (f" {sign or '+'} " if dice else "-" if sign == "-" else "") + term
    if not dice:
        return str(constant)
    return dice + (f" {'-' if constant < 0 else '+'} {abs(constant)}" if constant else "")


def _damage_formula(part: dict[str, Any]) -> str:
    custom = _mapping(part.get("custom"))
    if custom.get("enabled"):
        return str(custom.get("formula") or "")
    dice = f"{part['number']}d{part['denomination']}" if part.get("number") and part.get("denomination") else ""
    return " + ".join(piece for piece in (dice, str(part.get("bonus") or "")) if piece)


def _damage_types(part: dict[str, Any]) -> str:
    return "/".join(pretty_code(kind) for kind in part.get("types") or [])


def format_damage(weapon: dict[str, Any], ability_mod_value: int, ctx: dict[str, int], bonus: Any = "") -> str:
    system = weapon["system"]
    damage = _mapping(system.get("damage"))
    activity_damage = _mapping(_attack_activity(weapon).get("damage"))
    parts = [part for part in activity_damage.get("parts") or [] if isinstance(part, dict)]
    base = _mapping(damage.get("base"))
    implicit_mod = bool(base)
    if not base:  # before dnd5e 4: [["1d8 + @mod", "slashing"], ...], with @mod always written out
        legacy = [part for part in damage.get("parts") or [] if isinstance(part, list) and part]
        parts = [
            {"custom": {"enabled": True, "formula": part[0]}, "types": [kind for kind in part[1:2] if kind]}
            for part in legacy
        ]
        base = parts.pop(0) if parts else {}
    values = {**ctx, "@mod": ability_mod_value}

    rendered = []
    formula = _damage_formula(base)
    if formula and activity_damage.get("includeBase") is not False:
        if implicit_mod and has_dice(formula) and "@mod" not in formula:
            formula += " + @mod"
        if _is_magic(weapon):
            formula += f" + {flat_bonus(system.get('magicalBonus'), ctx)}"
        if bonus not in (None, "", 0, "0"):
            formula += f" + {bonus}"
        rendered.append((formula, _damage_types(base)))
    rendered += [(_damage_formula(part), _damage_types(part)) for part in parts]
    pieces = []
    for text, kinds in rendered:
        text = simplify_damage(re.sub(r"\+\s*-", "- ", substitute_refs(text, values)))
        if text and text != "0":
            pieces.append(f"{text} {kinds}".strip())
    return " + ".join(pieces) or str(max(1, 1 + ability_mod_value))


def weapon_attacks(actor: dict[str, Any], ctx: dict[str, int], spell_ability: str) -> list[dict[str, Any]]:
    system = actor["system"]
    bonuses = system["bonuses"]
    mastered = _mapping(_mapping(system["traits"].get("weaponProf")).get("mastery")).get("value") or []
    attacks = []
    for item in find_items(actor, "weapon"):
        data = item["system"]
        if not data.get("equipped"):
            continue
        ability = attack_ability_code(item, ctx, spell_ability)
        mod = ctx[f"@abilities.{ability}.mod"] if ability else 0
        attack = _mapping(_attack_activity(item).get("attack"))
        ranged = "rwak" if _item_type(item).endswith("R") else "mwak"
        own_bonus = attack.get("bonus") if attack else data.get("attackBonus")
        to_hit = flat_bonus(own_bonus, ctx)
        if not attack.get("flat"):
            stored = data.get("proficient")
            multiplier = is_weapon_proficient(actor, item) if stored in (None, "") else to_number(stored)
            to_hit += mod + int(ctx["@prof"] * multiplier)
            to_hit += flat_bonus(data.get("magicalBonus"), ctx) if _is_magic(item) else 0
            to_hit += flat_bonus(bonuses.get("attack"), ctx) + flat_bonus(_mapping(bonuses.get(ranged)).get("attack"), ctx)
            if ability:
                to_hit += flat_bonus(_mapping(system["abilities"][ability].get("bonuses")).get("attack"), ctx)
        mastery = data.get("mastery") if data.get("type", {}).get("baseItem") in mastered else None
        notes = [f"{pretty_code(mastery)} mastery." if mastery else "", first_sentence(data.get("description", {}).get("value", ""))]
        attacks.append({
            "name": item["name"] or "Weapon",
            "attack_bonus": signed(to_hit),
            "damage": format_damage(item, mod, ctx, _mapping(bonuses.get(ranged)).get("damage")),
            "range": format_range(data.get("range", {})),
            "notes": " ".join(note for note in notes if note),
        })
    return attacks


# --------------------------------------------------------------------------- #
# Spellcasting
# --------------------------------------------------------------------------- #
SPELL_SLOTS = (
    (2,), (3,), (4, 2), (4, 3), (4, 3, 2), (4, 3, 3), (4, 3, 3, 1), (4, 3, 3, 2), (4, 3, 3, 3, 1), (4, 3, 3, 3, 2),
    (4, 3, 3, 3, 2, 1), (4, 3, 3, 3, 2, 1), (4, 3, 3, 3, 2, 1, 1), (4, 3, 3, 3, 2, 1, 1), (4, 3, 3, 3, 2, 1, 1, 1),
    (4, 3, 3, 3, 2, 1, 1, 1), (4, 3, 3, 3, 2, 1, 1, 1, 1), (4, 3, 3, 3, 3, 1, 1, 1, 1), (4, 3, 3, 3, 3, 2, 1, 1, 1),
    (4, 3, 3, 3, 3, 2, 2, 1, 1),
)
# Warlock level reached -> (slots, slot level)
PACT_SLOTS = {1: (1, 1), 2: (2, 1), 3: (2, 2), 5: (2, 3), 7: (2, 4), 9: (2, 5), 11: (3, 5), 17: (4, 5)}
CASTER_DIVISORS = {"full": 1, "half": 2, "artificer": 2, "third": 3}


def spellcasting_classes(actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Classes that cast: progression, ability, level. A casting subclass (Eldritch Knight) supplies its own."""
    subclasses = {item["system"].get("classIdentifier"): item for item in find_items(actor, "subclass")}
    casters = []
    for cls in find_items(actor, "class"):
        casting = cls["system"].get("spellcasting", {})
        subclass = subclasses.get(class_identifier(cls))
        granted = subclass["system"].get("spellcasting", {}) if subclass else {}
        if granted.get("progression") not in (None, "", "none"):
            casting = granted
        if casting.get("progression") not in (None, "", "none"):
            casters.append({
                "progression": casting["progression"],
                "ability": casting.get("ability") or "",
                "levels": to_int(cls["system"].get("levels")),
                "legacy": cls["system"].get("source", {}).get("rules") == "2014",
            })
    return casters


def _caster_level(casters: list[dict[str, Any]]) -> int:
    casters = [entry for entry in casters if entry["progression"] in CASTER_DIVISORS]
    total = 0
    for entry in casters:
        divisor, levels = CASTER_DIVISORS[entry["progression"]], entry["levels"]
        # 2024 half casters round up from level 1; in the 2014 rules they start at level 2.
        rounds_up = entry["progression"] == "artificer" or (divisor == 2 and not entry["legacy"])
        level = math.ceil(levels / divisor) if rounds_up else levels // divisor
        if len(casters) == 1 and level:
            level = math.ceil(levels / divisor)
        total += level
    return min(total, 20)


def spell_slots(actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Total slots per level: ``value`` in an export is only what was left when it was made."""
    stored = actor["system"]["spells"]
    casters = [entry for entry in spellcasting_classes(actor) if entry["progression"] in (*CASTER_DIVISORS, "pact")]
    pact_level = min(sum(entry["levels"] for entry in casters if entry["progression"] == "pact"), 20)
    caster_level = _caster_level(casters)
    by_level = SPELL_SLOTS[caster_level - 1] if caster_level else ()

    def total(key: str, computed: int) -> int:
        slot = _mapping(stored.get(key))
        if slot.get("override") not in (None, ""):
            return max(to_int(slot["override"]), 0)
        if casters:
            return computed
        # No class progression to work from (Fight Club imports, trimmed exports).
        return to_int(slot.get("max")) or to_int(slot.get("value"))

    slots = []
    for level in range(1, 10):
        count = total(f"spell{level}", by_level[level - 1] if level <= len(by_level) else 0)
        if count:
            slots.append({"key": f"l{level}", "label": f"Level {level}", "value": count, "level": level})
    pact_count, pact_slot = PACT_SLOTS[max(key for key in PACT_SLOTS if key <= pact_level)] if pact_level else (0, 0)
    count = total("pact", pact_count)
    if count:
        slots.append({"key": "pact", "label": f"Pact (level {pact_slot})" if pact_slot else "Pact", "value": count, "level": pact_slot})
    return slots


def spellcasting_ability(actor: dict[str, Any], ctx: dict[str, int]) -> str:
    chosen = actor["system"]["attributes"].get("spellcasting")
    if chosen in ABILITY_ORDER:
        return chosen
    options = [entry["ability"] for entry in spellcasting_classes(actor)]
    options += [cls["system"].get("spellcasting", {}).get("ability") for cls in find_items(actor, "class")]
    options = [code for code in options if code in ABILITY_ORDER]
    return max(options, key=lambda code: ctx[f"@abilities.{code}.mod"]) if options else ""


def aggregate_spells(actor: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[int, list[dict[str, Any]]]]:
    grouped: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for spell in find_items(actor, "spell"):
        grouped[(to_int(spell.get("system", {}).get("level")), spell.get("name", "").casefold())].append(spell)

    active_spells: list[dict[str, Any]] = []
    spell_library: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for (level, _), group in sorted(grouped.items(), key=lambda pair: (pair[0][0], pair[1][0].get("name", ""))):
        first = group[0]
        sys_data = first.get("system", {})
        badges: list[str] = []
        descriptions = [compact_text(spell.get("system", {}).get("description", {}).get("value", "")) for spell in group]
        description = next((text for text in descriptions if text), "")
        properties = sorted({property_code for spell in group for property_code in spell.get("system", {}).get("properties", [])})

        prepared_values = {to_int(spell.get("system", {}).get("prepared")) for spell in group}
        methods = {spell.get("system", {}).get("method") for spell in group}
        uses_list = [spell.get("system", {}).get("uses", {}) for spell in group]
        card_uses = next((uses for uses in uses_list if uses.get("max")), {})
        recovery_badges = []
        for uses in uses_list:
            if uses.get("max"):
                label = f"{uses.get('max')}"
                recovery = format_recovery(uses)
                recovery_badges.append(f"{label} use{'s' if str(uses.get('max')) != '1' else ''}" + (f" / {recovery}" if recovery else ""))

        if level == 0:
            badges.append("Cantrip")
        if 2 in prepared_values:
            badges.append("Always")
        if 1 in prepared_values and level > 0:
            badges.append("Prepared")
        if "innate" in methods:
            badges.append("Innate")
        if "atwill" in methods:
            badges.append("At Will")
        if "ritual" in methods:
            badges.append("Ritual only")
        badges.extend(recovery_badges)

        is_active = level == 0 or bool(methods & {"innate", "atwill", "ritual"}) or bool(prepared_values & {1, 2})
        entry = {
            "name": first.get("name", "Spell"),
            "level": level,
            "school": human_school(sys_data.get("school", "")),
            "activation": format_activation(sys_data.get("activation", {})),
            "range": format_range(sys_data.get("range", {})),
            "duration": format_duration(sys_data.get("duration", {})),
            "badges": badges,
            "description": description,
            "summary": excerpt_text(description, 420),
            "components": format_spell_properties(properties),
            "uses": card_uses,
            "source_label": source_label(sys_data.get("source", {})),
        }

        if is_active:
            active_spells.append(entry)
        else:
            spell_library[level].append(entry)

    return active_spells, spell_library


_SCALING_VARIANT_RE = re.compile(r"^(.+?)-d(\d+)$")


def _collapse_scaling_variants(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not entries:
        return entries
    base_of: list[str | None] = []
    tier_of: list[int] = []
    for entry in entries:
        ident = (entry.get("identifier") or "").lower()
        if not ident:
            base_of.append(None)
            tier_of.append(0)
            continue
        match = _SCALING_VARIANT_RE.match(ident)
        if match:
            base_of.append(match.group(1))
            tier_of.append(int(match.group(2)))
        else:
            base_of.append(ident)
            tier_of.append(0)
    max_tier: dict[str, int] = {}
    for base, tier in zip(base_of, tier_of, strict=True):
        if base is None:
            continue
        if tier > max_tier.get(base, 0):
            max_tier[base] = tier
    if not any(v > 0 for v in max_tier.values()):
        return entries
    winner_idx: dict[str, int] = {}
    for i, base in enumerate(base_of):
        if base is None or max_tier.get(base, 0) == 0:
            continue
        if tier_of[i] == max_tier[base]:
            winner_idx.setdefault(base, i)
    kept: list[dict[str, Any]] = []
    placed: set[int] = set()
    for i, entry in enumerate(entries):
        base = base_of[i]
        if base is None or max_tier.get(base, 0) == 0:
            kept.append(entry)
            continue
        win = winner_idx[base]
        if win in placed:
            continue
        if i == win or tier_of[i] == 0:
            kept.append(entries[win])
            placed.add(win)
    return kept


# Entries that importers write for every species, whatever its name.
_SPECIES_ENTRIES = {"age", "alignment", "creature type", "darkvision", "languages", "size", "speed"}


def _feature_type(item: dict[str, Any], class_names: set[str], species: str) -> str:
    """The kind of a feature. Older items leave it empty, but name the class as a requirement."""
    kind = item["system"].get("type", {}).get("value")
    if kind:
        return kind
    required = re.findall(r"([^\W\d][^,;()\d]*?)\s+\d+", str(item["system"].get("requirements") or ""))
    if any(name.casefold() in class_names for name in required):
        return "class"
    name = str(item.get("name", "")).casefold()
    return "race" if name in _SPECIES_ENTRIES or (species and name == species.casefold()) else ""


def collect_features(
    actor: dict[str, Any],
    formula_ctx: dict[str, int] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    ctx = formula_ctx if formula_ctx is not None else build_formula_context(actor)
    groups: dict[str, list[dict[str, Any]]] = {
        "Ancestry": [],
        "Class Features": [],
        "Feats": [],
    }
    class_names = {str(item["name"]).casefold() for kind in ("class", "subclass") for item in find_items(actor, kind)}
    species = next((str(item["name"]) for item in find_items(actor, "race")), "")
    for item in find_items(actor, "feat"):
        sys_data = item.get("system", {})
        feature_type = _feature_type(item, class_names, species)
        full_description = compact_text(sys_data.get("description", {}).get("value", ""))
        description = first_sentence(sys_data.get("description", {}).get("value", ""))
        activity = first_activity(sys_data) or {}
        uses_data = sys_data.get("uses", {}) or {}
        entry = {
            "name": item.get("name", "Feature"),
            "identifier": sys_data.get("identifier") or "",
            "uses": uses_data,
            "uses_max": resolve_formula(uses_data.get("max"), ctx),
            "requirements": sys_data.get("requirements", ""),
            "description": description,
            "full_description": full_description,
            "summary": excerpt_text(full_description, 420),
            "activation": format_activation(activity.get("activation", {})) if activity else "",
            "range": format_range(activity.get("range", {})) if activity else "",
            "duration": format_duration(activity.get("duration", {})) if activity else "",
            "source_label": source_label(sys_data.get("source", {})),
        }
        if feature_type == "race":
            groups["Ancestry"].append(entry)
        elif feature_type == "class":
            groups["Class Features"].append(entry)
        else:
            groups["Feats"].append(entry)
    for key, items in groups.items():
        groups[key] = _collapse_scaling_variants(items)
    return groups


def _trait_labels(trait: Any, labels: dict[str, str]) -> list[str]:
    """Readable entries of a trait: its codes plus the free-text ``custom`` field."""
    trait = _mapping(trait)
    codes = [str(code).rsplit(":", 1)[-1] for code in trait.get("value") or []]
    custom = [part.strip() for part in str(trait.get("custom") or "").split(";")]
    return [labels.get(code, pretty_code(code)) for code in codes] + [part for part in custom if part]


def _detail_name(actor: dict[str, Any], item_type: str, item: dict[str, Any] | None) -> str:
    """Species or background name; before dnd5e 3 these were text fields, not items."""
    if item:
        return item["name"]
    stored = actor["system"]["details"].get(item_type)
    return stored if isinstance(stored, str) else ""


INVENTORY_TYPES = frozenset({"equipment", "weapon", "consumable", "loot", "tool", "container", "backpack"})


def _inventory(actor: dict[str, Any]) -> list[dict[str, Any]]:
    containers = {item.get("_id"): item["name"] for item in actor["items"] if item.get("type") in ("container", "backpack")}
    rows = []
    for item in actor["items"]:
        if item.get("type") not in INVENTORY_TYPES:
            continue
        data = item["system"]
        quantity = to_int(data.get("quantity"), 1)
        attunement = ""
        if data.get("attuned"):
            attunement = "attuned"
        elif data.get("attunement") == "required":
            attunement = "needs attunement"
        rows.append({
            "name": item["name"] or "Item",
            "quantity": quantity,
            "container": containers.get(data.get("container"), ""),
            "weight": to_number(_mapping(data.get("weight")).get("value")) * quantity,
            "attunement": attunement,
        })
    return rows


def _storage_suffix(actor: dict[str, Any]) -> str:
    """Short id of the exported character, or "" when the file carries none."""
    source = _mapping(_mapping(actor.get("_stats")).get("exportSource"))
    identity = source.get("uuid") or actor.get("_id")
    return f"-{hashlib.sha256(str(identity).encode()).hexdigest()[:8]}" if identity else ""


def sheet_context(actor: dict[str, Any]) -> dict[str, Any]:
    """Everything the sheet shows, derived from a raw actor export."""
    actor, notices = prepare_actor(actor)
    system = actor["system"]
    abilities, attributes, traits, details = (system[key] for key in ("abilities", "attributes", "traits", "details"))
    bonuses = system["bonuses"]
    flags = _mapping(_mapping(actor.get("flags")).get("dnd5e"))
    ctx = build_formula_context(actor)
    if actor.get("type") in ("npc", "vehicle", "group"):
        notices.insert(0, f"This is a {actor['type']} export. The sheet is made for player characters, so its values may be wrong.")

    class_info = class_levels(actor)
    total_level, prof_bonus = ctx["@details.level"], ctx["@prof"]
    race_item, background_item, subclass_item = (
        next(iter(find_items(actor, kind)), None) for kind in ("race", "background", "subclass")
    )
    global_checks = _mapping(bonuses.get("abilities"))

    def ability_bonus(code: str, kind: str) -> int:
        return flat_bonus(_mapping(_mapping(abilities.get(code)).get("bonuses")).get(kind), ctx)

    ability_rows = []
    saving_throw_rows = []
    for code in ABILITY_ORDER:
        mod = ctx[f"@abilities.{code}.mod"]
        save_prof = 1.0 if flags.get("diamondSoul") else to_number(abilities[code].get("proficient"))
        save_bonus = mod + int(prof_bonus * save_prof) + ability_bonus(code, "save") + flat_bonus(global_checks.get("save"), ctx)
        ability_rows.append({
            "code": code.upper(),
            "label": ABILITY_LABELS[code],
            "score": ctx[f"@abilities.{code}.value"],
            "mod": signed(mod),
        })
        saving_throw_rows.append({
            "label": ABILITY_LABELS[code],
            "bonus": signed(save_bonus),
            "proficient": save_prof > 0,
        })

    skill_rows = []
    passive_scores = {}
    for code, label, default_ability in SKILLS:
        skill = _mapping(system["skills"].get(code))
        ability_code = skill.get("ability") if skill.get("ability") in ABILITY_ORDER else default_ability
        proficiency = to_number(skill.get("value"))
        prof_part = int(prof_bonus * proficiency)
        if proficiency < 1:
            if flags.get("remarkableAthlete") and ability_code in ("str", "dex", "con"):
                prof_part = math.ceil(prof_bonus / 2)
            elif flags.get("jackOfAllTrades"):
                prof_part = prof_bonus // 2
        own = _mapping(skill.get("bonuses"))
        bonus = (
            ctx[f"@abilities.{ability_code}.mod"] + prof_part + flat_bonus(own.get("check"), ctx)
            + ability_bonus(ability_code, "check")
            + flat_bonus(global_checks.get("check"), ctx) + flat_bonus(global_checks.get("skill"), ctx)
        )
        skill_rows.append({
            "label": label,
            "ability": ability_code.upper(),
            "bonus": signed(bonus),
            "proficient": proficiency > 0,
        })
        if code in {"prc", "ins", "inv"}:
            observant = 5 if flags.get("observantFeat") and code in {"prc", "inv"} else 0
            passive_scores[code] = 10 + bonus + flat_bonus(own.get("passive"), ctx) + observant

    tool_rows = []
    for code, tool in system["tools"].items():
        ability_code = tool.get("ability") if tool.get("ability") in ABILITY_ORDER else "int"
        bonus = (
            ctx[f"@abilities.{ability_code}.mod"] + int(prof_bonus * to_number(tool.get("value")))
            + flat_bonus(_mapping(tool.get("bonuses")).get("check"), ctx)
        )
        tool_rows.append({
            "label": TOOL_LABELS.get(code, pretty_code(code)),
            "ability": ability_code.upper(),
            "bonus": signed(bonus),
        })
    tool_rows.sort(key=lambda row: row["label"])

    spell_ability = spellcasting_ability(actor, ctx)
    spell_mod = ctx[f"@abilities.{spell_ability}.mod"] if spell_ability else 0
    spell_dc = spell_attack = None
    if spell_ability:
        spell_dc = 8 + prof_bonus + spell_mod + flat_bonus(_mapping(bonuses.get("spell")).get("dc"), ctx)
        spell_attack = (
            prof_bonus + spell_mod + ability_bonus(spell_ability, "attack") + flat_bonus(bonuses.get("attack"), ctx)
            + flat_bonus(_mapping(bonuses.get("rsak")).get("attack"), ctx)
        )
    active_spells, spell_library = aggregate_spells(actor)
    slots = spell_slots(actor)

    init_ability = attributes["init"].get("ability")
    init_ability = init_ability if init_ability in ABILITY_ORDER else "dex"
    initiative = (
        ctx[f"@abilities.{init_ability}.mod"] + flat_bonus(attributes["init"].get("bonus"), ctx)
        + ability_bonus(init_ability, "check") + flat_bonus(global_checks.get("check"), ctx)
    )
    if flags.get("initiativeAlert"):
        legacy = any(cls["system"].get("source", {}).get("rules") == "2014" for cls in find_items(actor, "class"))
        initiative += 5 if legacy else prof_bonus

    speeds = movement_speeds(actor, ctx)
    units = attributes["movement"].get("units") or "ft"
    if "walk" not in speeds:
        speeds["walk"] = 30
        notices.append("Walking speed is not in this export, so the sheet assumes 30 ft.")
    senses = {kind: to_int(attributes["senses"]["ranges"].get(kind)) for kind in SENSE_TYPES}

    hp = attributes["hp"]
    hp_max = max_hit_points(actor, ctx)
    if hp_max is None:
        hp_max = to_int(hp.get("value"))
        notices.append("Maximum hit points are not in this export, so the sheet shows the current value.")
    elif gap := missing_hit_point_levels(actor):
        notices.append(gap)
    armor_class, shield_bonus = derive_armor_class(actor, ctx)
    hit_dice_label, hit_dice_spent = hit_dice(actor)
    size_code = str(traits.get("size") or "")
    size_label = {"sm": "Small", "med": "Medium", "lg": "Large", "grg": "Gargantuan"}.get(size_code, pretty_code(size_code))
    feature_groups = collect_features(actor, ctx)
    species = _detail_name(actor, "race", race_item)

    return {
        "name": actor.get("name") or "Character",
        "storage_suffix": _storage_suffix(actor),
        "notices": notices,
        "species": re.sub(r"\s*;\s*", " / ", species),
        "background": _detail_name(actor, "background", background_item),
        "class_line": ", ".join(f"{entry['name']} {entry['levels']}" for entry in class_info),
        "class_slug": primary_class_slug(actor),
        "subclass": " / ".join(item["name"] for item in find_items(actor, "subclass")) if subclass_item else "",
        "level": total_level,
        "rules_2014": any(
            _mapping(item["system"].get("source")).get("rules") == "2014" for item in find_items(actor, "class")
        ),
        "xp": _mapping(details.get("xp")).get("value"),
        "ability_rows": ability_rows,
        "saving_throw_rows": saving_throw_rows,
        "skill_rows": skill_rows,
        "tool_rows": tool_rows,
        "attacks": weapon_attacks(actor, ctx, spell_ability),
        "active_spells": active_spells,
        "spell_library": {level: sorted(entry["name"] for entry in entries) for level, entries in spell_library.items()},
        "library_spells": [entry for level in sorted(spell_library) for entry in spell_library[level]],
        "feature_groups": feature_groups,
        "slot_defaults": slots,
        "inventory": _inventory(actor),
        "languages": _trait_labels(traits.get("languages"), LANGUAGE_LABELS),
        "armor_training": [code for code in ARMOR_PROF_LABELS if code in (_mapping(traits.get("armorProf")).get("value") or [])],
        "weapon_proficiencies": _trait_labels(traits.get("weaponProf"), WEAPON_PROF_LABELS | WEAPON_LABELS),
        "weapon_masteries": _trait_labels(_mapping(traits.get("weaponProf")).get("mastery"), WEAPON_LABELS),
        "defenses": [
            (label, entries) for key, label in DEFENSE_LABELS.items() if (entries := _trait_labels(traits.get(key), {}))
        ],
        "passive_perception": passive_scores["prc"],
        "passive_insight": passive_scores["ins"],
        "passive_investigation": passive_scores["inv"],
        "hp_value": to_int(hp.get("value")),
        "temp_hp": to_int(hp.get("temp")),
        "hp_max": hp_max,
        "ac": armor_class,
        "shield_bonus": shield_bonus,
        "initiative": initiative,
        "speed": speeds["walk"],
        "speed_units": units,
        "other_speeds": {kind: value for kind, value in speeds.items() if kind != "walk" and value},
        "senses": {kind: value for kind, value in senses.items() if value},
        "size": size_label,
        "prof_bonus": prof_bonus,
        "spell_ability": ABILITY_LABELS.get(spell_ability, "None"),
        "spell_mod": spell_mod,
        "spell_dc": spell_dc,
        "spell_attack": spell_attack,
        "is_spellcaster": bool(spell_ability or active_spells or spell_library or slots),
        "inspiration": bool(attributes.get("inspiration")),
        "hit_dice_spent": hit_dice_spent,
        "hit_dice_label": hit_dice_label,
        "currency_counts": coin_counts(system["currency"]),
        "reference_counts": {
            "spells": len(active_spells),
            "features": sum(len(entries) for entries in feature_groups.values()),
        },
        "notes": {
            "traits": compact_text(details.get("trait") or ""),
            "ideal": compact_text(details.get("ideal") or ""),
            "bond": compact_text(details.get("bond") or ""),
            "flaw": compact_text(details.get("flaw") or ""),
            "appearance": compact_text(details.get("appearance") or ""),
            "biography": compact_text(_mapping(details.get("biography")).get("value") or ""),
        },
    }


def fightclub_actor(actor: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Prepare an actor for :func:`fightclub.to_xml`, plus what that format cannot hold.

    Fight Club stores finished values, so everything Foundry leaves to be
    calculated (maximum HP, spell slots, effects on scores) is filled in first.
    """
    actor, losses = prepare_actor(actor)
    system, ctx = actor["system"], build_formula_context(actor)
    hp = system["attributes"]["hp"]
    hp_max = max_hit_points(actor, ctx)
    if hp_max is None:
        hp_max = to_int(hp.get("value"))
        losses.append("Maximum hit points are not in this export, so the current value was used.")
    elif gap := missing_hit_point_levels(actor):
        losses.append(gap)
    hp["max"] = hp_max

    totals = {level: 0 for level in range(1, 10)}
    for slot in spell_slots(actor):
        if slot["level"]:
            totals[slot["level"]] += slot["value"]
    system["spells"] = {f"spell{level}": {"value": count, "max": count} for level, count in totals.items()}
    system["attributes"]["spellcasting"] = spellcasting_ability(actor, ctx)

    classes = sorted(find_items(actor, "class"), key=lambda cls: -to_int(cls["system"].get("levels")))
    if len(classes) > 1:
        dropped = ", ".join(f"{cls['name']} {to_int(cls['system'].get('levels'))}" for cls in classes[1:])
        losses.append(f"Only the main class ({classes[0]['name']}) was exported. Add {dropped} in the app.")
        subclasses = find_items(actor, "subclass")
        main = [item for item in subclasses if item["system"].get("classIdentifier") == class_identifier(classes[0])]
        skipped = [id(item) for item in classes[1:] + (subclasses if not main else [i for i in subclasses if i not in main])]
        actor["items"] = [item for item in actor["items"] if id(item) not in skipped]
    experts = [label for code, label, _ability in SKILLS if to_number(_mapping(system["skills"].get(code)).get("value")) > 1]
    if experts:
        losses.append(f"Expertise was exported as plain proficiency: {', '.join(experts)}.")
    return actor, losses
