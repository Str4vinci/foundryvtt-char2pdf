"""What ends up in the generated HTML: nothing the export contains may go missing."""
import re
import unittest

from actors import (
    make_actor,
    make_armor,
    make_caster,
    make_class,
    make_item,
    make_weapon,
)

from dnd5e_rules import sheet_context
from sheet_template import render_character_sheet


def render(actor: dict, **context: object) -> str:
    return render_character_sheet({**sheet_context(actor), **context}, "probe")


def features(count: int, group: str = "class", prefix: str = "Feature") -> list[dict]:
    return [make_item("feat", f"{prefix} {index:02d}", type={"value": group}) for index in range(count)]


class CompletenessTests(unittest.TestCase):
    def assert_all_shown(self, html: str, names: list[str]) -> None:
        self.assertEqual([name for name in names if name not in html], [])

    def test_long_lists_continue_on_an_extra_page(self) -> None:
        items = [make_weapon(f"Weapon {index}") for index in range(8)]
        items += features(20) + features(14, "race", "Trait") + features(14, "feat", "Feat")
        html = render(make_actor(*items))
        self.assertIn("Attacks & Features, Continued", html)
        rows = re.findall(r"<td>(Weapon \d)</td>\s*<td>[+-]\d", html)
        self.assertEqual(len(rows), 8)
        for item in items[8:]:
            self.assertEqual(html.count(f"<li>{item['name']}"), 1, item["name"])

    def test_ordinary_character_has_no_extra_page(self) -> None:
        html = render(make_actor(make_weapon("Rapier"), *features(8)))
        self.assertNotIn("Continued", html)

    def test_training_moves_in_one_piece_when_page_one_is_full(self) -> None:
        note = {"value": "A fine weapon with a long and storied history of use."}
        items = [make_weapon(f"Weapon {index}", description=note) for index in range(5)]
        items += features(20) + features(10, "race", "Trait") + features(10, "feat", "Feat")
        traits = {"languages": {"value": ["common", "elvish"]}, "dr": {"value": ["fire"]}, "ci": {"value": ["charmed"]}}
        for paper in ("a4", "letter"):
            html = render_character_sheet(sheet_context(make_actor(*items, traits=traits)), "probe", paper=paper)
            self.assertEqual(html.count("Training & Senses"), 1)
            self.assertLess(html.index("Attacks & Features, Continued"), html.index("Training & Senses"))

    def test_every_spell_is_listed(self) -> None:
        ready = [make_item("spell", f"Ready {index:02d}", level=1 + index % 9, prepared=1) for index in range(40)]
        waiting = [make_item("spell", f"Waiting {index}", level=2, prepared=0) for index in range(5)]
        html = render(make_actor(*ready, *waiting, classes=[make_caster("Wizard", 17, "full")]))
        self.assert_all_shown(html, [spell["name"] for spell in ready + waiting])
        self.assertIn("Not Prepared", html)

    def test_pact_slots_are_trackable(self) -> None:
        html = render(make_actor(classes=[make_caster("Warlock", 5, "pact", "cha")]))
        self.assertIn("Pact (level 3)", html)
        self.assertEqual(len(re.findall(r'data-persist="probe-sheet-slot-pact-\d"', html)), 2)

    def test_equipment_and_traits(self) -> None:
        html = render(make_actor(
            make_item("consumable", "Potion of Healing", quantity=3),
            make_armor("Cloak", "clothing", attunement="required", attuned=True),
            traits={"dr": {"value": ["fire"]}, "weaponProf": {"value": [], "mastery": {"value": ["longsword"]}}},
            classes=[make_class("Fighter", 1, 10), make_class("Wizard", 9, 6)],
        ))
        self.assert_all_shown(html, ["3x Potion of Healing", "1x Cloak · attuned", "<strong>Resistances:</strong> Fire",
                                     "<strong>Mastery:</strong> Longsword", "1d10 + 9d6"])

    def test_untyped_features_are_sorted_by_what_they_require(self) -> None:
        items = [make_item("feat", name, requirements=needs) for name, needs in (
            ("Druidic", "Druid 1"), ("Combat Wild Shape", "Druid 2 (Moon)"), ("Defense", "Fighter 1, Druid 2"),
            ("Age", ""), ("Criminal Contact", "Criminal"), ("Lucky", None))]
        groups = sheet_context(make_actor(*items, classes=[make_class("Druid", 2)]))["feature_groups"]
        self.assertEqual({group: [entry["name"] for entry in entries] for group, entries in groups.items()}, {
            "Class Features": ["Druidic", "Combat Wild Shape", "Defense"], "Ancestry": ["Age"],
            "Feats": ["Criminal Contact", "Lucky"]})

    def test_descriptions_are_opt_in(self) -> None:
        feat = make_item("feat", "Alert", description={"value": "<p>You notice things early.</p>"})
        self.assertNotIn("You notice things early.", render(make_actor(feat)))
        self.assertIn("You notice things early.", render(make_actor(feat), include_descriptions=True))

    def test_notices_are_shown_on_screen(self) -> None:
        html = render(make_actor())
        self.assertRegex(html, r'(?s)class="sheet-notices screen-only">.*Maximum hit points')


class SavedStateTests(unittest.TestCase):
    def test_tracker_keys_follow_the_feature_not_its_position(self) -> None:
        rage = make_item("feat", "Rage", identifier="rage", type={"value": "class"}, uses={"max": "2"})
        key = 'data-persist="probe-feature-class-features-rage-1"'
        self.assertIn(key, render(make_actor(rage)))
        self.assertIn(key, render(make_actor(*features(3), rage)))

    def test_repeated_features_get_separate_trackers(self) -> None:
        rage = make_item("feat", "Rage", identifier="rage", type={"value": "class"}, uses={"max": "1"})
        keys = re.findall(r'data-persist="(probe-feature[^"]+)"', render(make_actor(rage, rage)))
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 2)

    def test_characters_with_one_name_keep_separate_storage(self) -> None:
        def key(actor: dict) -> str:
            return re.search(r"const storageKey = (.+?);", render(actor))[1]
        self.assertEqual(key({**make_actor(), "_id": "a"}), key({**make_actor(), "_id": "a"}))
        self.assertNotEqual(key({**make_actor(), "_id": "a"}), key({**make_actor(), "_id": "b"}))

    def test_text_boxes_have_a_printable_twin(self) -> None:
        html = render(make_actor(details={"appearance": "Tall & grey"}))
        self.assertRegex(html, r'data-print-for="sheet-appearance"[^>]*>Tall &amp; grey</div>')


if __name__ == "__main__":
    unittest.main()
