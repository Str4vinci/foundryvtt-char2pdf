"""Derived numbers, checked against how the dnd5e system calculates them (6.1.2 source)."""
import unittest

from actors import (
    make_actor,
    make_armor,
    make_caster,
    make_class,
    make_effect,
    make_item,
    make_weapon,
)

from dnd5e_rules import html_to_text, sheet_context

ADD, UPGRADE, OVERRIDE = 2, 4, 5


def attack(actor: dict) -> tuple[str, str]:
    row = sheet_context(actor)["attacks"][0]
    return row["attack_bonus"], row["damage"]


def slots(actor: dict) -> dict[str, int]:
    return {slot["label"]: slot["value"] for slot in sheet_context(actor)["slot_defaults"]}


def save(actor: dict, label: str) -> str:
    return next(row["bonus"] for row in sheet_context(actor)["saving_throw_rows"] if row["label"] == label)


def skill(actor: dict, label: str) -> str:
    return next(row["bonus"] for row in sheet_context(actor)["skill_rows"] if row["label"] == label)


class ArmorClassTests(unittest.TestCase):
    def check(self, expected: int, *items: dict, **system: object) -> None:
        self.assertEqual(sheet_context(make_actor(*items, **system))["ac"], expected)

    def test_unarmored(self) -> None:
        self.check(13)

    def test_worn_cloaks_and_rings_are_not_armor(self) -> None:
        self.check(13, make_armor("Cloak", "clothing"), make_armor("Ring", "ring"))

    def test_light_armor_takes_full_dex_and_medium_is_capped(self) -> None:
        self.check(14, make_armor("Leather", "light", 11))
        self.check(16, make_armor("Breastplate", "medium", 14, 2))

    def test_heavy_armor_ignores_dex_both_ways(self) -> None:
        self.check(18, make_armor("Plate", "heavy", 18))
        self.check(18, make_armor("Plate", "heavy", 18, 0), scores={"dex": 8})

    def test_magic_bonus_needs_attunement_when_required(self) -> None:
        self.check(15, make_armor("Leather +1", "light", 11, bonus="1"))
        self.check(14, make_armor("Leather +1", "light", 11, bonus="1", attunement="required"))
        self.check(15, make_armor("Leather +1", "light", 11, bonus="1", attunement="required", attuned=True))

    def test_shield_adds_to_everything_but_monk_defense(self) -> None:
        shield = make_armor("Shield", "shield", 2)
        self.check(15, shield)
        monk = {"scores": {"wis": 16}, "attributes": {"ac": {"calc": "unarmoredMonk"}}}
        self.check(16, **monk)
        self.check(15, shield, **monk)

    def test_unarmored_defense_and_mage_armor(self) -> None:
        self.check(15, attributes={"ac": {"calc": "unarmoredBarb"}})
        self.check(16, attributes={"ac": {"calc": "mage"}})

    def test_fixed_and_custom_values(self) -> None:
        self.check(17, attributes={"ac": {"calc": "flat", "flat": 17}})
        self.check(17, attributes={"ac": {"override": 17}})
        self.check(14, attributes={"ac": {"calc": "natural", "flat": 14}})
        self.check(16, attributes={"ac": {"calc": "custom", "formula": "12 + @abilities.dex.mod + @abilities.wis.mod"}})

    def test_6x_calculation_list(self) -> None:
        self.check(15, attributes={"ac": {"calcs": ["unarmored", "armored", "unarmoredBarb"]}})


class AttackTests(unittest.TestCase):
    def test_finesse_uses_the_better_ability(self) -> None:
        rapier = make_weapon("Rapier", properties=("fin",))
        self.assertEqual(attack(make_actor(rapier)), ("+6", "1d8 + 3 Piercing"))
        self.assertEqual(attack(make_actor(rapier, scores={"str": 18})), ("+7", "1d8 + 4 Piercing"))

    def test_melee_uses_strength_and_ranged_uses_dex(self) -> None:
        self.assertEqual(attack(make_actor(make_weapon("Longsword"))), ("+2", "1d8 - 1 Piercing"))
        self.assertEqual(attack(make_actor(make_weapon("Longbow", "martialR"))), ("+6", "1d8 + 3 Piercing"))

    def test_explicit_ability_wins(self) -> None:
        weapon = make_weapon("Pact Blade", activities={"a": {"type": "attack", "attack": {"ability": "cha"}}})
        self.assertEqual(attack(make_actor(weapon, scores={"cha": 18}))[0], "+7")

    def test_magic_weapon_bonus(self) -> None:
        weapon = make_weapon("Longsword", properties=("mgc",), magicalBonus="1")
        self.assertEqual(attack(make_actor(weapon, scores={"str": 16})), ("+7", "1d8 + 4 Piercing"))

    def test_single_weapon_proficiency(self) -> None:
        traits = {"weaponProf": {"value": ["sim", "rapier"]}}
        rapier = make_weapon("Rapier", properties=("fin",))
        self.assertEqual(attack(make_actor(rapier, traits=traits))[0], "+6")
        self.assertEqual(attack(make_actor(make_weapon("Scimitar", properties=("fin",)), traits=traits))[0], "+3")

    def test_base_damage_bonus_adds_to_the_modifier(self) -> None:
        base = {"number": 1, "denomination": 8, "bonus": "1", "types": ["slashing"]}
        weapon = make_weapon("Longsword", damage={"base": base})
        self.assertEqual(attack(make_actor(weapon, scores={"str": 16}))[1], "1d8 + 4 Slashing")

    def test_extra_damage_parts_keep_their_type(self) -> None:
        fire = {"number": 2, "denomination": 6, "types": ["fire"]}
        weapon = make_weapon("Flame Tongue", activities={
            "a": {"type": "attack", "attack": {}, "damage": {"includeBase": True, "parts": [fire]}},
        })
        self.assertEqual(attack(make_actor(weapon, scores={"str": 16}))[1], "1d8 + 3 Piercing + 2d6 Fire")

    def test_global_bonuses_in_both_schemas(self) -> None:
        weapon = make_weapon("Longsword")
        old = {"bonuses": {"mwak": {"attack": "+1", "damage": "2"}}}
        new = {"rolls": {"attack": {"mwak": {"bonus": "+1"}}, "damage": {"mwak": {"bonus": "2"}}}}
        for system in (old, new):
            self.assertEqual(attack(make_actor(weapon, scores={"str": 16}, **system)), ("+7", "1d8 + 5 Piercing"))

    def test_pre_activity_damage(self) -> None:
        weapon = make_weapon("Longsword", activities=None, properties={"fin": False, "ver": True},
                             damage={"parts": [["1d8 + @mod", "slashing"], ["1d6", "cold"]]})
        self.assertEqual(attack(make_actor(weapon, scores={"str": 16})), ("+6", "1d8 + 3 Slashing + 1d6 Cold"))

    def test_mastery_is_noted_only_when_known(self) -> None:
        weapon = make_weapon("Longsword", mastery="sap")
        known = {"weaponProf": {"value": ["mar"], "mastery": {"value": ["longsword"]}}}
        self.assertIn("Sap mastery", sheet_context(make_actor(weapon, traits=known))["attacks"][0]["notes"])
        self.assertNotIn("mastery", sheet_context(make_actor(weapon))["attacks"][0]["notes"])


class HitPointTests(unittest.TestCase):
    LEVELS = {"type": "HitPoints", "value": {"1": "max", "2": "avg", "3": 4}}

    def hp(self, advancement: object, **hp: object) -> int:
        rogue = make_class("Rogue", 3, advancement=advancement)
        return sheet_context(make_actor(classes=[rogue], attributes={"hp": {"value": 5, "max": None, **hp}}))["hp_max"]

    def test_calculated_from_class_levels(self) -> None:
        self.assertEqual(self.hp([self.LEVELS]), 8 + 5 + 4 + 3 * 2)
        self.assertEqual(self.hp({"abc": self.LEVELS}), 23)  # newer exports key advancement by id

    def test_bonuses_and_typed_in_maximum(self) -> None:
        self.assertEqual(self.hp([self.LEVELS], bonuses={"level": "1", "overall": "2"}), 23 + 3 + 2)
        self.assertEqual(self.hp([self.LEVELS], max=40), 40)

    def test_a_level_never_gives_less_than_one(self) -> None:
        rogue = make_class("Rogue", 2, advancement=[{"type": "HitPoints", "value": {"1": "max", "2": 1}}])
        self.assertEqual(sheet_context(make_actor(classes=[rogue], scores={"con": 6}))["hp_max"], 6 + 1)

    def test_unknown_maximum_is_reported(self) -> None:
        context = sheet_context(make_actor())
        self.assertEqual(context["hp_max"], 11)
        self.assertTrue(any("Maximum hit points" in notice for notice in context["notices"]))

    def test_multiclass_hit_dice(self) -> None:
        context = sheet_context(make_actor(classes=[make_class("Fighter", 1, 10, 1), make_class("Wizard", 9, 6, 4)]))
        self.assertEqual((context["hit_dice_label"], context["hit_dice_spent"]), ("1d10 + 9d6", 5))


class SpellSlotTests(unittest.TestCase):
    def test_totals_ignore_slots_already_spent(self) -> None:
        actor = make_actor(classes=[make_caster("Wizard", 5, "full")], spells={"spell1": {"value": 1}, "spell2": {"value": 0}})
        self.assertEqual(slots(actor), {"Level 1": 4, "Level 2": 3, "Level 3": 2})

    def test_pact_slots(self) -> None:
        actor = make_actor(classes=[make_caster("Warlock", 5, "pact", "cha")], spells={"pact": {"value": 0}})
        self.assertEqual(slots(actor), {"Pact (level 3)": 2})

    def test_multiclass_adds_caster_levels(self) -> None:
        classes = [make_caster("Cleric", 3, "full", "wis"), make_caster("Paladin", 3, "half", "cha")]
        self.assertEqual(slots(make_actor(classes=classes)), {"Level 1": 4, "Level 2": 3, "Level 3": 2})  # level 5

    def test_half_casters_in_both_rule_sets(self) -> None:
        self.assertEqual(slots(make_actor(classes=[make_caster("Paladin", 1, "half", "cha")])), {"Level 1": 2})
        legacy = make_caster("Paladin", 1, "half", "cha", source={"rules": "2014"})
        self.assertEqual(slots(make_actor(classes=[legacy])), {})
        legacy = make_caster("Paladin", 5, "half", "cha", source={"rules": "2014"})
        self.assertEqual(slots(make_actor(classes=[legacy])), {"Level 1": 4, "Level 2": 2})

    def test_casting_subclass(self) -> None:
        knight = make_item("subclass", "Eldritch Knight", classIdentifier="fighter",
                           spellcasting={"progression": "third", "ability": "int"})
        fighter = make_class("Fighter", 7, 10, spellcasting={"progression": "none"})
        context = sheet_context(make_actor(knight, classes=[fighter], scores={"int": 16}))
        self.assertEqual({slot["label"]: slot["value"] for slot in context["slot_defaults"]}, {"Level 1": 4, "Level 2": 2})
        self.assertEqual(context["spell_dc"], 14)

    def test_override_and_missing_progression(self) -> None:
        wizard = make_caster("Wizard", 1, "full")
        self.assertEqual(slots(make_actor(classes=[wizard], spells={"spell1": {"value": 0, "override": 5}})), {"Level 1": 5})
        self.assertEqual(slots(make_actor(spells={"spell1": {"value": 1, "max": 3}})), {"Level 1": 3})


class MovementAndSenseTests(unittest.TestCase):
    def test_species_speed_in_every_schema(self) -> None:
        for movement in ({"walk": 35}, {"speeds": {"walk": "35"}}):
            self.assertEqual(sheet_context(make_actor(make_item("race", "Elf", movement=movement)))["speed"], 35)

    def test_actor_value_wins(self) -> None:
        elf = make_item("race", "Elf", movement={"walk": 35, "fly": 50})
        context = sheet_context(make_actor(elf, attributes={"movement": {"walk": 40}}))
        self.assertEqual((context["speed"], context["other_speeds"]), (40, {"fly": 50}))

    def test_missing_speed_is_reported(self) -> None:
        context = sheet_context(make_actor())
        self.assertEqual(context["speed"], 30)
        self.assertTrue(any("speed" in notice for notice in context["notices"]))

    def test_senses_in_both_schemas(self) -> None:
        for senses in ({"darkvision": 60}, {"ranges": {"darkvision": 60, "blindsight": None}}):
            self.assertEqual(sheet_context(make_actor(make_item("race", "Elf", senses=senses)))["senses"], {"darkvision": 60})


class ActiveEffectTests(unittest.TestCase):
    def test_worn_item_sets_a_score(self) -> None:
        effect = make_effect("Ogre Power", ("system.abilities.str.value", UPGRADE, "19"))
        gloves = make_armor("Gauntlets", "trinket")
        gloves["effects"] = [effect]
        self.assertEqual(sheet_context(make_actor(gloves))["ability_rows"][0]["score"], 19)
        gloves["system"]["equipped"] = False
        self.assertEqual(sheet_context(make_actor(gloves))["ability_rows"][0]["score"], 8)

    def test_unattuned_and_disabled_effects_do_nothing(self) -> None:
        cloak = make_armor("Cloak of Protection", "clothing", attunement="required")
        cloak["effects"] = [make_effect("Protection", ("system.attributes.ac.bonus", ADD, "1"),
                                        ("system.bonuses.abilities.save", ADD, "1"))]
        self.assertEqual(sheet_context(make_actor(cloak))["ac"], 13)
        cloak["system"]["attuned"] = True
        self.assertEqual(sheet_context(make_actor(cloak))["ac"], 14)
        self.assertEqual(save(make_actor(cloak), "Wisdom"), "+2")
        cloak["effects"][0]["disabled"] = True
        self.assertEqual(sheet_context(make_actor(cloak))["ac"], 13)

    def test_feature_effect_formulas_see_the_final_scores(self) -> None:
        aura = make_item("feat", "Aura of Protection", [make_effect("Aura", ("system.bonuses.abilities.save", ADD, "@abilities.cha.mod"))])
        belt = make_item("feat", "Boon", [make_effect("Boon", ("system.abilities.cha.value", OVERRIDE, "20"))])
        self.assertEqual(save(make_actor(aura, belt), "Wisdom"), "+6")

    def test_6x_effect_layout(self) -> None:
        effect = {"name": "Aura", "system": {"changes": [{"key": "system.rolls.ability.save.bonus", "type": "add", "value": "2"}]}}
        self.assertEqual(save({**make_actor(), "effects": [effect]}, "Wisdom"), "+3")

    def test_unarmored_defense_from_a_feature(self) -> None:
        feature = make_item("feat", "Unarmored Defense", [make_effect("UD", ("system.attributes.ac.calc", OVERRIDE, "unarmoredBarb"))])
        self.assertEqual(sheet_context(make_actor(feature))["ac"], 15)

    def test_hp_and_speed_effects_keep_the_calculation(self) -> None:
        rogue = make_class("Rogue", 1, advancement=[{"type": "HitPoints", "value": {"1": "max"}}])
        feat = make_item("feat", "Boon", [make_effect("Boon", ("system.attributes.hp.max", ADD, "5"),
                                                      ("system.attributes.movement.walk", ADD, "10"))])
        elf = make_item("race", "Elf", movement={"walk": 30})
        context = sheet_context(make_actor(feat, elf, classes=[rogue]))
        self.assertEqual((context["hp_max"], context["speed"]), (15, 40))

    def test_levels_without_recorded_hit_points_are_reported(self) -> None:
        levels = [{"type": "HitPoints", "value": {"1": "max", "2": "avg"}}]
        classes = [make_class("Rogue", 2, advancement=levels), make_class("Wizard", 3, 6)]
        self.assertIn("nothing is recorded for 3 Wizard levels", " ".join(sheet_context(make_actor(classes=classes))["notices"]))
        self.assertNotIn("recorded", " ".join(sheet_context(make_actor(classes=classes[:1]))["notices"]))

    def test_jack_of_all_trades(self) -> None:
        feat = make_item("feat", "Jack", [make_effect("Jack", ("flags.dnd5e.jackOfAllTrades", OVERRIDE, "1"))])
        self.assertEqual(skill(make_actor(feat), "Athletics"), "+0")  # -1 STR, half of +3

    def test_temporary_effects_are_left_out(self) -> None:
        rage = make_effect("Rage", ("system.bonuses.mwak.damage", ADD, "+2"), duration={"value": 10, "units": "rounds"})
        lasting = make_effect("Archery", ("system.bonuses.mwak.damage", ADD, "+1"), duration={"units": "seconds"})
        actor = {**make_actor(make_weapon("Mace")), "effects": [rage, rage, lasting]}
        context = sheet_context(actor)
        self.assertEqual(context["attacks"][0]["damage"], "1d8 Piercing")
        self.assertEqual(sum("“Rage” is temporary" in notice for notice in context["notices"]), 1)

    def test_conditional_speed_bonus(self) -> None:
        bonus = "@classes.monk.levels > 9 ? 20 : @classes.monk.levels > 5 ? 15 : 0"
        walk, fly = "system.attributes.movement.walk", "system.attributes.movement.fly"
        copy_walk = make_effect("Flight", (fly, OVERRIDE, "@attributes.movement.walk"))
        copy_walk["changes"][0]["priority"] = 4
        fast = make_effect("Fast", (walk, ADD, bonus), (fly, ADD, bonus))
        elf = make_item("race", "Elf", movement={"walk": 30})
        for level, speed in ((5, 30), (8, 45), (10, 50)):
            actor = make_actor(elf, make_item("feat", "Fast", [fast, copy_walk]), classes=[make_class("Monk", level)])
            context = sheet_context(actor)
            self.assertEqual((context["speed"], context["other_speeds"]), (speed, {"fly": speed}))

    def test_formulas_that_cannot_be_worked_out_are_reported(self) -> None:
        odd = make_effect("Odd", ("system.attributes.movement.walk", ADD, "@details.level > 1 ? 5"))
        notices = sheet_context(make_actor(make_item("feat", "Odd", [odd])))["notices"]
        self.assertTrue(any("“Odd” adds" in notice and "cannot work out" in notice for notice in notices))

    def test_old_armor_class_effects_are_ignored_like_in_foundry(self) -> None:
        change = "system.attributes.ac.value"
        mail = make_armor("Chain Mail", "heavy", 16, 0)
        mail["effects"] = [make_effect("AC=16", (change, OVERRIDE, "16"))]
        actor = {**make_actor(mail), "effects": [make_effect("Defense", (change, ADD, "1"))]}
        context = sheet_context(actor)
        self.assertEqual(context["ac"], 16)
        self.assertEqual([notice for notice in context["notices"] if "armor class" in notice],
                         ["“Defense” changes armor class in an old way that Foundry ignores. The sheet does the same."])

    def test_what_cannot_be_applied_is_reported(self) -> None:
        effects = [
            make_effect("Bless", ("system.bonuses.abilities.save", ADD, "1d4")),
            make_effect("Odd", ("system.abilities.str.value", ADD, "@some.module.value")),
            make_effect("Custom", ("system.something.unknown", ADD, "1")),
            make_effect("Quiet", ("system.attributes.death.roll.mode", ADD, "1"), ("ATL.light.dim", OVERRIDE, "20")),
        ]
        notices = " ".join(sheet_context({**make_actor(), "effects": effects})["notices"])
        for name in ("Bless", "Odd", "Custom"):
            self.assertIn(name, notices)
        self.assertNotIn("Quiet", notices)
        self.assertIn("adds 1d4 to all saving throws", notices)
        self.assertIn("to the Strength score, which", notices)


class BonusTests(unittest.TestCase):
    def test_formula_bonuses_on_saves_and_skills(self) -> None:
        actor = make_actor(skills={"ath": {"value": 1, "bonuses": {"check": "@prof"}}})
        actor["system"]["abilities"]["wis"]["bonuses"] = {"save": "@prof"}
        self.assertEqual(save(actor, "Wisdom"), "+4")
        self.assertEqual(skill(actor, "Athletics"), "+5")

    def test_moved_6x_bonus_fields(self) -> None:
        actor = make_actor(skills={"ath": {"value": 1, "roll": {"bonus": "2"}}},
                           attributes={"init": {"roll": {"bonus": "3"}}})
        self.assertEqual(skill(actor, "Athletics"), "+4")
        self.assertEqual(sheet_context(actor)["initiative"], 6)

    def test_subclass_scale_value(self) -> None:
        scale = {"type": "ScaleValue", "title": "Superiority Dice", "configuration": {"scale": {"3": {"value": 4}, "7": {"value": 5}}}}
        master = make_item("subclass", "Battle Master", identifier="battle-master", classIdentifier="fighter", advancement=[scale])
        feat = make_item("feat", "Combat Superiority", identifier="combat-superiority", type={"value": "class"},
                         uses={"max": "@scale.battle-master.superiority-dice"})
        context = sheet_context(make_actor(master, feat, classes=[make_class("Fighter", 5, 10)]))
        self.assertEqual(context["feature_groups"]["Class Features"][0]["uses_max"], 4)


class ContentTests(unittest.TestCase):
    def test_older_preparation_format(self) -> None:
        def spell(name: str, **preparation: object) -> dict:
            return make_item("spell", name, level=1, preparation=preparation)
        context = sheet_context(make_actor(
            spell("Bless", mode="prepared", prepared=True), spell("Bane", mode="prepared", prepared=False),
            spell("Shield of Faith", mode="always"), spell("Hex", mode="pact", prepared=True), spell("Fly", mode="innate"),
        ))
        self.assertEqual({entry["name"] for entry in context["active_spells"]}, {"Bless", "Shield of Faith", "Hex", "Fly"})
        self.assertEqual(context["spell_library"], {1: ["Bane"]})

    def test_consumables_and_attunement_in_the_inventory(self) -> None:
        context = sheet_context(make_actor(
            make_item("consumable", "Potion of Healing", quantity=3), make_armor("Cloak", "clothing", attunement="required", attuned=True)))
        rows = {row["name"]: (row["quantity"], row["attunement"]) for row in context["inventory"]}
        self.assertEqual(rows, {"Potion of Healing": (3, ""), "Cloak": (1, "attuned")})

    def test_traits(self) -> None:
        context = sheet_context(make_actor(
            tools={"thief": {"value": 1}, "navg": {"value": 1}},
            traits={"languages": {"value": ["common", "cant"], "custom": "Old Netherese"}, "dr": {"value": ["fire"]},
                    "ci": {"value": ["charmed"]}},
        ))
        self.assertEqual([row["label"] for row in context["tool_rows"]], ["Navigator's Tools", "Thieves' Tools"])
        self.assertEqual(context["languages"], ["Common", "Thieves' Cant", "Old Netherese"])
        self.assertEqual(context["defenses"], [("Resistances", ["Fire"]), ("Condition Immunities", ["Charmed"])])

    def test_non_player_exports_are_flagged(self) -> None:
        self.assertIn("npc", sheet_context({**make_actor(), "type": "npc"})["notices"][0])

    def test_odd_field_types_do_not_crash(self) -> None:
        for system in ({"weight": 3}, {"weight": None}, {"activities": None}, {"uses": None}, {"description": "text"}, {"properties": None}):
            for kind in ("loot", "feat", "weapon", "spell"):
                with self.subTest(kind=kind, system=system):
                    sheet_context(make_actor(make_item(kind, "Odd", **{"equipped": True, **system})))

    def test_inline_commands_become_readable(self) -> None:
        cases = {
            "[[/save dex 15]]": "DC 15 Dexterity saving throw",
            "[[/save ability=con dc=12]]": "DC 12 Constitution saving throw",
            "[[/check skill=ath dc=10]]": "DC 10 Athletics check",
            "[[/damage 2d6 fire average]]": "2d6 fire",
            "[[/heal 2d4]]": "2d4 hit points",
            "[[/r 1d6]]{1d6 fire}": "1d6 fire",
            "[[1d20 + 5]]": "1d20 + 5",
            "&Reference[prone]{Prone}": "Prone",
            "&Reference[condition=prone apply=false]": "Prone",
            "@UUID[Compendium.x.y.z]{Fireball}": "Fireball",
        }
        for raw, expected in cases.items():
            self.assertEqual(html_to_text(raw), expected, raw)


if __name__ == "__main__":
    unittest.main()
