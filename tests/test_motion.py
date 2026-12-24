import re
import unittest

from actors import make_actor, make_caster, make_class, make_item

from dnd5e_rules import sheet_context
from sheet_motion import DEFAULT_STYLE, MOTION_CSS, STYLES
from sheet_template import _returns_on_long_rest, render_character_sheet


class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = render_character_sheet(sheet_context(make_actor()), "probe")

    def test_every_style_can_be_chosen_and_is_styled(self) -> None:
        self.assertIn(DEFAULT_STYLE, STYLES)
        for style in STYLES:
            self.assertIn(f'<option value="{style}">', self.html)
            if style != "off":
                self.assertIn(f'[data-motion="{style}"] .fx-tick', MOTION_CSS)
                self.assertIn(f'[data-motion="{style}"]::view-transition-', MOTION_CSS)

    def test_every_animation_that_is_used_exists(self) -> None:
        used = set(re.findall(r"animation: (fx-[\w-]+)", MOTION_CSS))
        self.assertEqual(used, set(re.findall(r"@keyframes (fx-[\w-]+)", MOTION_CSS)))

    def test_marks_and_numbers_only_move_on_screen(self) -> None:
        before_screen, _screen, rest = MOTION_CSS.partition("@media screen {")
        self.assertNotIn("animation:", before_screen)
        for rule in re.findall(r"^    \[data-motion.*$", rest, re.MULTILINE):
            self.assertIn("::view-transition", rule)

    def test_hit_point_tools_are_not_printed_or_saved(self) -> None:
        tools = re.search(r'(?s)<div class="sheet-hp-tools screen-only">.*?</button>\s*</div>', self.html)[0]
        self.assertIn('data-hp="damage"', tools)
        self.assertNotIn("data-persist", tools)

    def test_long_rest_knows_what_returns(self) -> None:
        def recovers(period: str, kind: str = "recoverAll") -> dict:
            return {"recovery": [{"period": period, "type": kind}]}

        for uses in (recovers("lr"), recovers("sr"), recovers("day"), {"per": "lr", "recovery": ""}):
            self.assertTrue(_returns_on_long_rest(uses), uses)
        for uses in ({}, {"recovery": []}, recovers("lr", "formula"), recovers("recharge"), {"per": "charges"}):
            self.assertFalse(_returns_on_long_rest(uses), uses)

        rage = make_item("feat", "Rage", identifier="rage", type={"value": "class"}, uses={"max": "2", **recovers("lr")})
        html = render_character_sheet(sheet_context(make_actor(rage)), "probe")
        self.assertIn('<span class="feature-uses" data-long-rest>', html)

    def test_long_rest_returns_half_the_hit_dice_in_the_2014_rules(self) -> None:
        for rules, dice in (("2014", 3), ("2024", 7)):
            fighter = make_class("Fighter", 7, source={"rules": rules})
            html = render_character_sheet(sheet_context(make_actor(classes=[fighter])), "probe")
            self.assertIn(f'data-hit-dice="{dice}"', html)

    def test_spells_come_before_equipment(self) -> None:
        spell = make_item("spell", "Light", level=0)
        html = render_character_sheet(sheet_context(make_actor(spell, classes=[make_caster("Bard", 1, "full", "cha")])), "probe")
        self.assertLess(html.index(">Spellcasting<"), html.index(">Equipment & Notes<"))

    def test_the_script_finds_the_fields_it_needs(self) -> None:
        for name in ("current", "temp", "max"):
            self.assertIn(f'data-persist="sheet-hp-{name}"', self.html)
        self.assertNotRegex(self.html, r"__(KEY|STYLES|DEFAULT)__")


if __name__ == "__main__":
    unittest.main()
