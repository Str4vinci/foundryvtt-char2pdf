"""Small builders for invented dnd5e actors, in the shape Foundry exports them."""
from __future__ import annotations

from typing import Any


def make_actor(*items: dict[str, Any], classes: list[dict[str, Any]] | None = None, **system: Any) -> dict[str, Any]:
    """A level 5 Rogue with DEX 16 unless told otherwise. ``system`` keys replace whole blocks."""
    scores = {"str": 8, "dex": 16, "con": 14, "int": 10, "wis": 12, "cha": 10, **system.pop("scores", {})}
    base = {
        "abilities": {code: {"value": value} for code, value in scores.items()},
        "attributes": {"hp": {"value": 11, "max": None}},
        "traits": {"weaponProf": {"value": ["sim", "mar"]}},
        "spells": {},
    }
    return {
        "name": "Probe",
        "type": "character",
        "system": {**base, **system},
        "items": [*(classes if classes is not None else [make_class("Rogue", 5)]), *items],
    }


def make_item(kind: str, name: str, effects: list[dict[str, Any]] | None = None, **system: Any) -> dict[str, Any]:
    return {"type": kind, "name": name, "system": system, "effects": effects or []}


def make_class(name: str, levels: int, die: int = 8, spent: int = 0, **system: Any) -> dict[str, Any]:
    return make_item("class", name, levels=levels, identifier=name.lower(),
                     hd={"denomination": f"d{die}", "spent": spent}, **system)


def make_caster(name: str, levels: int, progression: str, ability: str = "int", **system: Any) -> dict[str, Any]:
    return make_class(name, levels, spellcasting={"progression": progression, "ability": ability}, **system)


def make_armor(name: str, kind: str, value: int | None = None, dex: int | None = None, bonus: str = "",
               **system: Any) -> dict[str, Any]:
    armor = {"value": value, "dex": dex, "magicalBonus": bonus}
    return make_item("equipment", name, equipped=True, type={"value": kind}, armor=armor,
                     **{"properties": ["mgc"] if bonus else [], **system})


def make_weapon(name: str, kind: str = "martialM", properties: tuple[str, ...] = (), **system: Any) -> dict[str, Any]:
    return make_item("weapon", name, **{
        "equipped": True,
        "type": {"value": kind, "baseItem": name.lower()},
        "properties": list(properties),
        "damage": {"base": {"number": 1, "denomination": 8, "types": ["piercing"]}},
        "activities": {"a": {"type": "attack", "attack": {"ability": ""}}},
        **system,
    })


def make_effect(name: str, *changes: tuple[str, int, str], **fields: Any) -> dict[str, Any]:
    return {"name": name, "transfer": True, "changes": [
        {"key": key, "mode": mode, "value": value} for key, mode, value in changes
    ], **fields}
