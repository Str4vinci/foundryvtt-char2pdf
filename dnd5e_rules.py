"""Derive dnd5e character-sheet values from a Foundry actor export.

Pure data in, data out: nothing here knows about HTML, themes, or files.
"""

from __future__ import annotations

import ast
import html
import math
import re
from collections import defaultdict
from typing import Any

from themes import CLASS_THEME_COLORS

ABILITY_ORDER = ["str", "dex", "con", "int", "wis", "cha"]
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
LANGUAGE_LABELS = {
    "common": "Common",
    "dwarvish": "Dwarvish",
    "elvish": "Elvish",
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
PREPARED_LABELS = {
    0: "",
    1: "Prepared",
    2: "Always",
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


def slugify(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "character"


def to_number(value: Any, default: float = 0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except ValueError:
        return default


def to_int(value: Any, default: int = 0) -> int:
    return int(round(to_number(value, default)))


def _mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` when it is a dict, else an empty dict.

    Exports are machine-written, but hand-edited copies exist: a field that is
    present yet null must be tolerated exactly like a missing one instead of
    crashing derivation.
    """
    return value if isinstance(value, dict) else {}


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


_FORMULA_FUNCS = {
    "max": max,
    "min": min,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}


def _eval_formula_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_formula_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp):
        operand = _eval_formula_node(node.operand)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
        raise ValueError("unsupported unary op")
    if isinstance(node, ast.BinOp):
        left = _eval_formula_node(node.left)
        right = _eval_formula_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right if right else 0.0
        if isinstance(node.op, ast.FloorDiv):
            return left // right if right else 0.0
        if isinstance(node.op, ast.Mod):
            return left % right if right else 0.0
        raise ValueError("unsupported binop")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FORMULA_FUNCS or node.keywords:
            raise ValueError("disallowed call")
        return float(_FORMULA_FUNCS[node.func.id](*(_eval_formula_node(a) for a in node.args)))
    raise ValueError(f"unsupported node {type(node).__name__}")


def resolve_formula(raw: Any, ctx: dict[str, int]) -> int:
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return int(round(raw))
    if not isinstance(raw, str):
        return 0

    def substitute_ref(match: re.Match[str]) -> str:
        """Replace one ``@reference`` with its value from ``ctx``.

        Foundry writes glued arithmetic like ``@abilities.int.mod-1`` without
        spaces, and the reference pattern would otherwise swallow the ``-1``
        as part of the name. When the full reference is unknown, retry without
        a trailing ``-<number>`` before giving up, so the suffix stays in the
        expression as subtraction.
        """
        ref = match.group(0)
        if ref in ctx:
            return str(ctx[ref])
        split = re.fullmatch(r"(.+)-(\d+)", ref)
        if split:
            base = split.group(1)
            if base in ctx:
                return f"{ctx[base]}-{split.group(2)}"
        return "0"

    expr = raw.strip()
    if not expr:
        return 0
    try:
        if expr.lstrip("-").isdigit():
            return int(expr)
        expr = re.sub(r"@[\w.\-]+", substitute_ref, expr)
        return int(round(_eval_formula_node(ast.parse(expr, mode="eval"))))
    except Exception:
        return 0


def build_formula_context(actor: dict[str, Any]) -> dict[str, int]:
    system = actor.get("system", {}) or {}
    abilities = system.get("abilities", {}) or {}
    classes = list(find_items(actor, "class"))
    total_level = sum(to_int(c.get("system", {}).get("levels")) for c in classes)
    ctx: dict[str, int] = {
        "@prof": proficiency_bonus(total_level),
        "@details.level": total_level,
        "@classes.level": total_level,
    }
    for code in ABILITY_ORDER:
        score = to_int((abilities.get(code) or {}).get("value"))
        mod = ability_mod(score)
        ctx[f"@abilities.{code}.mod"] = mod
        ctx[f"@abilities.{code}.value"] = score
        ctx[f"@abilities.{code}.save"] = mod
    for cls in classes:
        cls_sys = cls.get("system", {}) or {}
        cls_id = (cls_sys.get("identifier") or slugify(cls.get("name", ""))).lower()
        levels = to_int(cls_sys.get("levels"))
        ctx[f"@classes.{cls_id}.levels"] = levels
        adv = cls_sys.get("advancement") or {}
        adv_iter = adv.values() if isinstance(adv, dict) else adv
        for record in adv_iter:
            if not isinstance(record, dict) or record.get("type") != "ScaleValue":
                continue
            cfg = record.get("configuration", {}) or {}
            scale_id = (cfg.get("identifier") or "").strip().lower()
            if not scale_id:
                continue
            best: int | None = None
            for lvl_key, entry in (cfg.get("scale") or {}).items():
                try:
                    lvl = int(lvl_key)
                except (TypeError, ValueError):
                    continue
                if lvl > levels:
                    continue
                value = entry.get("value") if isinstance(entry, dict) else entry
                resolved = to_int(value)
                if resolved:
                    best = resolved
            if best is not None:
                ctx[f"@scale.{cls_id}.{scale_id}"] = best
    return ctx


def ability_mod(score: int) -> int:
    return math.floor((score - 10) / 2)


def proficiency_bonus(level: int) -> int:
    return 2 + max(level - 1, 0) // 4


def signed(value: int) -> str:
    return f"{value:+d}"


def pluralize(label: str, amount: str | int | float | None) -> str:
    if amount in (None, "", 1, 1.0, "1"):
        return label
    return f"{label}s"


def pretty_code(code: str) -> str:
    return code.replace("-", " ").replace("_", " ").title()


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

    text = re.sub(r"@\w+\[([^\]]+)\](?:\{([^}]+)\})?", macro_replacer, text)
    text = re.sub(r"&Reference\[(?:[^=\]]+=)?([^\]]+)\]", lambda m: pretty_code(m.group(1)), text)
    text = re.sub(r"\[\[/damage\s+([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[/r\s+([^\]]+)\]\]", r"\1", text)
    return text


def html_to_text(value: str) -> str:
    if not value:
        return ""
    value = normalize_foundry_refs(value)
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


def format_currency(currency: dict[str, Any]) -> str:
    parts = []
    for coin in ["pp", "gp", "ep", "sp", "cp"]:
        amount = currency.get(coin, 0)
        if amount:
            parts.append(f"{amount} {coin.upper()}")
    return ", ".join(parts) or "None"


def coin_counts(currency: dict[str, Any]) -> dict[str, int]:
    return {coin: to_int(currency.get(coin, 0)) for coin in ["cp", "sp", "ep", "gp", "pp"]}


def total_weight(items: list[dict[str, Any]]) -> float:
    total = 0.0
    for item in items:
        quantity = to_number(item.get("system", {}).get("quantity"), 1)
        weight = to_number(item.get("system", {}).get("weight", {}).get("value"))
        total += quantity * weight
    return total


def find_items(actor: dict[str, Any], item_type: str) -> list[dict[str, Any]]:
    return [item for item in actor.get("items") or [] if item.get("type") == item_type]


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


def activity_names(system_data: dict[str, Any]) -> list[str]:
    return [activity.get("name") for activity in ordered_activities(system_data) if activity.get("name")]


def class_levels(actor: dict[str, Any]) -> list[dict[str, Any]]:
    classes = []
    for item in find_items(actor, "class"):
        levels = to_int(item.get("system", {}).get("levels"))
        classes.append({"name": item.get("name", "Class"), "levels": levels, "item": item})
    return classes


def primary_class_slug(actor: dict[str, Any]) -> str | None:
    classes = class_levels(actor)
    if not classes:
        return None
    primary = max(classes, key=lambda entry: entry["levels"])
    identifier = primary["item"].get("system", {}).get("identifier")
    name = (identifier or primary["name"]).strip().lower()
    return name or None


def class_theme_color(actor: dict[str, Any]) -> str | None:
    slug = primary_class_slug(actor)
    return CLASS_THEME_COLORS.get(slug) if slug else None


def is_weapon_proficient(actor: dict[str, Any], weapon: dict[str, Any]) -> bool:
    weapon_type = weapon.get("system", {}).get("type", {}).get("value", "")
    profs = actor.get("system", {}).get("traits", {}).get("weaponProf", {}).get("value", [])
    if weapon.get("name") == "Unarmed Strike":
        return True
    if weapon_type.startswith("simple") and "sim" in profs:
        return True
    if weapon_type.startswith("martial") and "mar" in profs:
        return True
    return False


def attack_ability_code(weapon: dict[str, Any]) -> str:
    activities = weapon.get("system", {}).get("activities", {})
    for activity in activities.values():
        attack = activity.get("attack")
        if attack and attack.get("ability"):
            return attack["ability"]
    weapon_type = weapon.get("system", {}).get("type", {}).get("value", "")
    if weapon_type.endswith("R"):
        return "dex"
    return "str"


def format_damage(weapon: dict[str, Any], ability_bonus: int) -> str:
    damage = weapon.get("system", {}).get("damage", {}).get("base", {})
    pieces: list[str] = []
    if damage.get("custom", {}).get("enabled") and damage.get("custom", {}).get("formula"):
        pieces.append(str(damage["custom"]["formula"]))
    elif damage.get("number") and damage.get("denomination"):
        pieces.append(f"{damage['number']}d{damage['denomination']}")

    bonus = damage.get("bonus", "")
    add_ability = weapon.get("type") == "weapon"
    if bonus == "@mod":
        add_ability = True
    elif bonus not in (None, ""):
        pieces.append(str(bonus))
        add_ability = False

    if add_ability and ability_bonus:
        pieces.append(str(ability_bonus))

    damage_str = " + ".join(pieces) if pieces else str(max(1, ability_bonus))
    damage_types = damage.get("types") or []
    if damage_types:
        damage_str += f" {'/'.join(pretty_code(damage_type) for damage_type in damage_types)}"
    return damage_str


def derive_armor_class(actor: dict[str, Any], dex_mod: int) -> int:
    equipped = [
        item for item in actor.get("items") or []
        if item.get("type") == "equipment" and _mapping(item.get("system")).get("equipped")
    ]
    armor_items = [item for item in equipped if _mapping(_mapping(item.get("system")).get("type")).get("value") != "shield"]
    shield_bonus = sum(
        to_int(_mapping(_mapping(item.get("system")).get("armor")).get("value"))
        for item in equipped
        if item.get("system", {}).get("type", {}).get("value") == "shield"
    )
    base = 10 + dex_mod
    if armor_items:
        best = 0
        for item in armor_items:
            armor = item.get("system", {}).get("armor", {})
            armor_base = to_int(armor.get("value"))
            dex_cap = armor.get("dex")
            dex_bonus = dex_mod if dex_cap in (None, "") else min(dex_mod, to_int(dex_cap))
            best = max(best, armor_base + dex_bonus)
        base = best
    return base + shield_bonus


def spell_slot_defaults(spells_data: dict[str, Any]) -> list[dict[str, Any]]:
    slots = []
    for level in range(1, 10):
        key = f"spell{level}"
        value = _mapping(spells_data.get(key)).get("value", 0)
        if value:
            slots.append({"label": f"Level {level}", "value": int(value)})
    pact = _mapping(spells_data.get("pact")).get("value", 0)
    if pact:
        slots.append({"label": "Pact", "value": int(pact)})
    return slots


def aggregate_spells(actor: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[int, list[str]]]:
    grouped: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for spell in find_items(actor, "spell"):
        grouped[(to_int(spell.get("system", {}).get("level")), spell.get("name", "").casefold())].append(spell)

    active_spells: list[dict[str, Any]] = []
    spell_library: dict[int, list[str]] = defaultdict(list)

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
        badges.extend(recovery_badges)

        is_active = level == 0 or "innate" in methods or 1 in prepared_values or 2 in prepared_values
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
            spell_library[level].append(first.get("name", "Spell"))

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
    for item in find_items(actor, "feat"):
        sys_data = item.get("system", {})
        feature_type = sys_data.get("type", {}).get("value")
        full_description = compact_text(sys_data.get("description", {}).get("value", ""))
        description = first_sentence(sys_data.get("description", {}).get("value", ""))
        activity = first_activity(sys_data) or {}
        uses_data = sys_data.get("uses", {}) or {}
        entry = {
            "name": item.get("name", "Feature"),
            "identifier": sys_data.get("identifier", ""),
            "uses": uses_data,
            "uses_max": resolve_formula(uses_data.get("max"), ctx),
            "requirements": sys_data.get("requirements", ""),
            "description": description,
            "full_description": full_description,
            "summary": excerpt_text(full_description, 420),
            "activation": format_activation(activity.get("activation", {})) if activity else "",
            "range": format_range(activity.get("range", {})) if activity else "",
            "duration": format_duration(activity.get("duration", {})) if activity else "",
            "activity_names": activity_names(sys_data),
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


def sheet_context(actor: dict[str, Any]) -> dict[str, Any]:
    system = _mapping(actor.get("system"))
    details = _mapping(system.get("details"))
    abilities = _mapping(system.get("abilities"))
    skills = _mapping(system.get("skills"))
    tools = _mapping(system.get("tools"))
    traits = _mapping(system.get("traits"))
    class_info = class_levels(actor)
    total_level = sum(entry["levels"] for entry in class_info)
    prof_bonus = proficiency_bonus(total_level)
    spell_ability_code = _mapping(system.get("attributes")).get("spellcasting") or (_mapping(_mapping(class_info[0]["item"]).get("system")).get("spellcasting", {}).get("ability") if class_info else "")

    race_item = next(iter(find_items(actor, "race")), None)
    background_item = next(iter(find_items(actor, "background")), None)
    subclass_item = next(iter(find_items(actor, "subclass")), None)
    class_item = class_info[0]["item"] if class_info else None
    all_items = actor.get("items") or []
    armor_items = [item for item in all_items if item.get("type") in {"equipment", "weapon", "loot", "tool", "container"}]
    equipped_shields = [
        item for item in all_items
        if item.get("type") == "equipment"
        and _mapping(item.get("system")).get("equipped")
        and _mapping(_mapping(item.get("system")).get("type")).get("value") == "shield"
    ]
    ability_rows = []
    saving_throw_rows = []

    for code in ABILITY_ORDER:
        ability = _mapping(abilities.get(code))
        score = to_int(ability.get("value"))
        mod = ability_mod(score)
        save_prof = to_number(ability.get("proficient"))
        save_bonus = mod + int(prof_bonus * save_prof) + to_int(_mapping(ability.get("bonuses")).get("save"))
        ability_rows.append({
            "code": code.upper(),
            "label": ABILITY_LABELS[code],
            "score": score,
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
        skill = _mapping(skills.get(code))
        ability_code = skill.get("ability") or default_ability
        mod = ability_mod(to_int(_mapping(abilities.get(ability_code)).get("value")))
        multiplier = to_number(skill.get("value"))
        bonus = mod + int(prof_bonus * multiplier) + to_int(_mapping(skill.get("bonuses")).get("check"))
        passive = 10 + bonus + to_int(_mapping(skill.get("bonuses")).get("passive"))
        skill_rows.append({
            "label": label,
            "ability": ability_code.upper(),
            "bonus": signed(bonus),
            "proficient": multiplier > 0,
        })
        if code in {"prc", "ins", "inv"}:
            passive_scores[code] = passive

    tool_rows = []
    for label, tool in sorted(tools.items()):
        ability_code = tool.get("ability") or "int"
        mod = ability_mod(to_int(abilities.get(ability_code, {}).get("value")))
        multiplier = to_number(tool.get("value"))
        bonus = mod + int(prof_bonus * multiplier) + to_int(tool.get("bonuses", {}).get("check"))
        tool_rows.append({
            "label": pretty_code(label),
            "ability": ability_code.upper(),
            "bonus": signed(bonus),
        })

    attacks = []
    for item in actor.get("items") or []:
        if item.get("type") != "weapon" or not _mapping(item.get("system")).get("equipped"):
            continue
        ability_code = attack_ability_code(item)
        ability_bonus = ability_mod(to_int(_mapping(abilities.get(ability_code)).get("value")))
        attack_bonus = ability_bonus + (prof_bonus if is_weapon_proficient(actor, item) else 0)
        attacks.append({
            "name": item.get("name", "Weapon"),
            "attack_bonus": signed(attack_bonus),
            "damage": format_damage(item, ability_bonus),
            "range": format_range(item.get("system", {}).get("range", {})),
            "notes": first_sentence(item.get("system", {}).get("description", {}).get("value", "")),
        })

    active_spells, spell_library = aggregate_spells(actor)
    feature_groups = collect_features(actor)
    slot_defaults = spell_slot_defaults(_mapping(system.get("spells")))

    spell_ability_mod = ability_mod(to_int(_mapping(abilities.get(spell_ability_code)).get("value"))) if spell_ability_code else 0
    spell_dc = 8 + prof_bonus + spell_ability_mod if spell_ability_code else None
    spell_attack = prof_bonus + spell_ability_mod if spell_ability_code else None
    dex_mod = ability_mod(to_int(_mapping(abilities.get("dex")).get("value")))
    init_bonus = dex_mod + to_int(_mapping(_mapping(system.get("attributes")).get("init")).get("bonus"))
    race_movement = race_item.get("system", {}).get("movement", {}).get("walk") if race_item else None
    senses = race_item.get("system", {}).get("senses", {}).get("ranges", {}) if race_item else {}
    hp = _mapping(_mapping(system.get("attributes")).get("hp"))
    armor_class = derive_armor_class(actor, dex_mod)
    shield_bonus = sum(to_int(item.get("system", {}).get("armor", {}).get("value")) for item in equipped_shields)
    spellcast_label = ABILITY_LABELS.get(spell_ability_code, spell_ability_code.upper()) if spell_ability_code else "None"
    size_code = traits.get("size", "")
    size_label = {"tiny": "Tiny", "sm": "Small", "med": "Medium", "lg": "Large", "huge": "Huge", "grg": "Gargantuan"}.get(size_code, pretty_code(size_code) if size_code else "")
    hit_die_size = class_item.get("system", {}).get("hd", {}).get("denomination") if class_item else None
    hit_dice_spent = to_int(class_item.get("system", {}).get("hd", {}).get("spent")) if class_item else 0

    inventory = []
    containers = {item.get("_id"): item.get("name") for item in actor.get("items") or [] if item.get("type") == "container"}
    for item in armor_items:
        system_data = item.get("system", {})
        quantity = to_int(system_data.get("quantity"), 1)
        entry = {
            "name": item.get("name", "Item"),
            "quantity": quantity,
            "container": containers.get(system_data.get("container"), ""),
            "weight": to_number(system_data.get("weight", {}).get("value")) * quantity,
        }
        inventory.append(entry)

    proficiencies = []
    proficiencies.extend(ARMOR_PROF_LABELS.get(code, pretty_code(code)) for code in traits.get("armorProf", {}).get("value", []))
    proficiencies.extend(WEAPON_PROF_LABELS.get(code, pretty_code(code)) for code in traits.get("weaponProf", {}).get("value", []))

    spell_reference_count = len(active_spells)
    feature_reference_count = sum(len(entries) for entries in feature_groups.values())
    has_any_slots = any(to_int(slot.get("value")) > 0 for slot in slot_defaults)
    is_spellcaster = bool(spell_ability_code) or bool(active_spells) or has_any_slots

    return {
        "name": actor.get("name", "Character"),
        "species": re.sub(r"\s*;\s*", " / ", race_item.get("name", "")) if race_item else "",
        "background": background_item.get("name", "") if background_item else "",
        "class_line": ", ".join(f"{entry['name']} {entry['levels']}" for entry in class_info),
        "class_slug": primary_class_slug(actor),
        "class_color": class_theme_color(actor),
        "subclass": subclass_item.get("name", "") if subclass_item else "",
        "level": total_level,
        "xp": details.get("xp", {}).get("value"),
        "ability_rows": ability_rows,
        "saving_throw_rows": saving_throw_rows,
        "skill_rows": skill_rows,
        "tool_rows": tool_rows,
        "attacks": attacks,
        "active_spells": active_spells,
        "spell_library": {level: sorted(names) for level, names in spell_library.items()},
        "feature_groups": feature_groups,
        "slot_defaults": slot_defaults,
        "currency": format_currency(_mapping(system.get("currency"))),
        "inventory": inventory,
        "inventory_weight": total_weight(armor_items),
        "languages": [LANGUAGE_LABELS.get(code, pretty_code(code)) for code in _mapping(traits.get("languages")).get("value") or []],
        "proficiencies": proficiencies,
        "passive_perception": passive_scores.get("prc", 10),
        "passive_insight": passive_scores.get("ins", 10),
        "passive_investigation": passive_scores.get("inv", 10),
        "hp_value": hp.get("value", 0),
        "temp_hp": hp.get("temp") or 0,
        "hp_max": hp.get("max") or hp.get("value") or 0,
        "ac": armor_class,
        "shield_bonus": shield_bonus,
        "initiative": init_bonus,
        "speed": race_movement or 30,
        "darkvision": senses.get("darkvision"),
        "size": size_label,
        "prof_bonus": prof_bonus,
        "spell_ability": spellcast_label,
        "spell_mod": spell_ability_mod,
        "spell_dc": spell_dc,
        "spell_attack": spell_attack,
        "is_spellcaster": is_spellcaster,
        "inspiration": bool(_mapping(system.get("attributes")).get("inspiration")),
        "hit_dice_spent": hit_dice_spent,
        "hit_dice_total": total_level,
        "hit_die_size": hit_die_size,
        "currency_counts": coin_counts(_mapping(system.get("currency"))),
        "reference_counts": {
            "spells": spell_reference_count,
            "features": feature_reference_count,
        },
        "top_references": {
            "class": {"name": class_item.get("name", "") if class_item else "", "source": source_label(class_item.get("system", {}).get("source", {})) if class_item else ""},
            "subclass": {"name": subclass_item.get("name", "") if subclass_item else "", "source": source_label(subclass_item.get("system", {}).get("source", {})) if subclass_item else ""},
            "background": {"name": background_item.get("name", "") if background_item else "", "source": source_label(background_item.get("system", {}).get("source", {})) if background_item else ""},
            "species": {"name": race_item.get("name", "") if race_item else "", "source": source_label(race_item.get("system", {}).get("source", {})) if race_item else ""},
        },
        "notes": {
            "traits": compact_text(details.get("trait", "")),
            "ideal": compact_text(details.get("ideal", "")),
            "bond": compact_text(details.get("bond", "")),
            "flaw": compact_text(details.get("flaw", "")),
            "appearance": compact_text(details.get("appearance", "")),
            "biography": compact_text(details.get("biography", {}).get("value", "")),
        },
    }
