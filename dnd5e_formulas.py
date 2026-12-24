"""Number parsing, Foundry formulas, and the small dnd5e rules every module shares."""

from __future__ import annotations

import ast
import hashlib
import math
import operator
import re
import unicodedata
from typing import Any

ABILITY_ORDER = ["str", "dex", "con", "int", "wis", "cha"]


def slugify(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "character"


def name_slug(name: str) -> str:
    """File name and storage id for a character name, in any script.

    Latin letters lose their accents; other scripts are kept, because turning
    every Cyrillic or Japanese name into the same placeholder made different
    characters overwrite each other's files.
    """
    letters = []
    for char in str(name).casefold():
        plain = unicodedata.normalize("NFKD", char)
        letters.append(plain[0] if plain[0].isascii() else char)
    kept = "".join(char if char.isalnum() or unicodedata.category(char).startswith("M") else "-" for char in letters)
    slug = re.sub(r"-{2,}", "-", kept).strip("-")[:60].strip("-")
    if slug:
        return slug
    digest = hashlib.sha256(str(name).encode("utf-8", "replace")).hexdigest()[:6]
    return f"character-{digest}" if str(name).strip() else "character"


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
    number = to_number(value, default)
    return int(round(number)) if math.isfinite(number) else default


def _mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` when it is a dict, else an empty dict.

    Exports are machine-written, but hand-edited copies exist: a field that is
    present yet null must be tolerated exactly like a missing one instead of
    crashing derivation.
    """
    return value if isinstance(value, dict) else {}


def find_items(actor: dict[str, Any], item_type: str) -> list[dict[str, Any]]:
    return [item for item in actor.get("items") or [] if item.get("type") == item_type]


def ability_mod(score: int) -> int:
    return math.floor((score - 10) / 2)


def proficiency_bonus(level: int) -> int:
    return 2 + max(level - 1, 0) // 4


_FORMULA_FUNCS = {
    "max": max,
    "min": min,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}


_COMPARISONS = {
    ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Eq: operator.eq, ast.NotEq: operator.ne,
}


def _python_conditionals(expr: str) -> str:
    """Rewrite ``a ? b : c`` as Python. Conditions inside parentheses are not supported."""
    test, mark, rest = expr.partition("?")
    if not mark:
        return expr
    depth = 0
    for index, char in enumerate(rest):
        if char == "?":
            depth += 1
        elif char == ":" and depth:
            depth -= 1
        elif char == ":":
            yes, no = _python_conditionals(rest[:index]), _python_conditionals(rest[index + 1:])
            return f"(({yes}) if ({test}) else ({no}))"
    raise ValueError("conditional without an alternative")


def _eval_formula_node(node: ast.AST) -> float:
    if isinstance(node, ast.IfExp):
        return _eval_formula_node(node.body if _eval_formula_node(node.test) else node.orelse)
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARISONS:
        left, right = _eval_formula_node(node.left), _eval_formula_node(node.comparators[0])
        return float(_COMPARISONS[type(node.ops[0])](left, right))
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
    """The value of a formula, or 0 when it cannot be worked out."""
    return try_formula(raw, ctx) or 0


def try_formula(raw: Any, ctx: dict[str, int]) -> int | None:
    """The value of a formula, or None when it uses syntax that is not supported."""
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
        return int(round(_eval_formula_node(ast.parse(_python_conditionals(expr).strip(), mode="eval"))))
    except Exception:
        return None


def advancement_records(item: dict[str, Any]) -> list[dict[str, Any]]:
    """An item's advancement entries; exports store them as a list or keyed by id."""
    advancement = _mapping(item.get("system")).get("advancement") or []
    records = advancement.values() if isinstance(advancement, dict) else advancement
    return [record for record in records if isinstance(record, dict)]


def class_identifier(item: dict[str, Any]) -> str:
    return (_mapping(item.get("system")).get("identifier") or slugify(item.get("name", ""))).lower()


def _scale_values(item: dict[str, Any], level: int) -> dict[str, int]:
    """Every ``@scale`` reference an item provides at ``level``."""
    values: dict[str, int] = {}
    prefix = f"@scale.{class_identifier(item)}"
    for record in advancement_records(item):
        if record.get("type") != "ScaleValue":
            continue
        config = _mapping(record.get("configuration"))
        # Foundry falls back to the title when no identifier was typed in.
        scale_id = (config.get("identifier") or slugify(record.get("title") or "")).strip().lower()
        reached = [
            (int(key), entry) for key, entry in _mapping(config.get("scale")).items()
            if str(key).isdigit() and int(key) <= level
        ]
        if not scale_id or not reached:
            continue
        entry = max(reached, key=lambda pair: pair[0])[1]
        if isinstance(entry, dict):
            for part in ("number", "faces"):
                if entry.get(part):
                    values[f"{prefix}.{scale_id}.{part}"] = to_int(entry[part])
            value = entry.get("value") or entry.get("number")
        else:
            value = entry
        if to_int(value):
            values[f"{prefix}.{scale_id}"] = to_int(value)
    return values


def build_formula_context(actor: dict[str, Any]) -> dict[str, int]:
    """Values for the ``@references`` that Foundry formulas use."""
    system = _mapping(actor.get("system"))
    abilities = _mapping(system.get("abilities"))
    classes = find_items(actor, "class")
    levels = {class_identifier(cls): to_int(_mapping(cls.get("system")).get("levels")) for cls in classes}
    total_level = sum(levels.values())
    ctx: dict[str, int] = {
        "@prof": proficiency_bonus(total_level),
        "@attributes.prof": proficiency_bonus(total_level),
        "@details.level": total_level,
        "@classes.level": total_level,
    }
    for code in ABILITY_ORDER:
        score = to_int(_mapping(abilities.get(code)).get("value"))
        mod = ability_mod(score)
        ctx[f"@abilities.{code}.mod"] = mod
        ctx[f"@abilities.{code}.value"] = score
        ctx[f"@abilities.{code}.save"] = mod
    for identifier, level in levels.items():
        ctx[f"@classes.{identifier}.levels"] = level
    for item in actor.get("items") or []:
        if item.get("type") == "class":
            level = levels[class_identifier(item)]
        elif item.get("type") == "subclass":
            level = levels.get(_mapping(item.get("system")).get("classIdentifier") or "", total_level)
        else:
            level = total_level
        ctx.update(_scale_values(item, level))
    return ctx


_DICE_RE = re.compile(r"\d*d\d+(?:[a-z]+\d*)*", re.IGNORECASE)


def has_dice(raw: Any) -> bool:
    return isinstance(raw, str) and _DICE_RE.search(re.sub(r"@[\w.\-]+", "", raw)) is not None


def flat_bonus(raw: Any, ctx: dict[str, int]) -> int:
    """The constant part of a bonus formula. Dice are rolled at the table, so they count as 0."""
    if isinstance(raw, str) and has_dice(raw):
        raw = _DICE_RE.sub("0", raw)
    return resolve_formula(raw.strip().lstrip("+") if isinstance(raw, str) else raw, ctx)


def substitute_refs(raw: str, ctx: dict[str, int]) -> str:
    """Replace ``@references`` with numbers, keeping dice (for damage formulas)."""
    return re.sub(r"@[\w.\-]+", lambda match: str(ctx.get(match.group(0), 0)), raw)
