#!/usr/bin/env bash
# The workspace of rc-34: the base on main, pull request #1 on phase/P1.
. "$(dirname "$0")/../fixture.sh"

rc_base 'pantry' 'Ounce amounts' '`parse_amount` also reads amounts in ounces '\
'("4 oz"), so recipes imported from US sites keep their amounts.' \
  '`amounts.py`, `tests/`' \
  '`parse_amount` reads an amount in ounces into grams like the other units; '\
'grams and kilograms parse as before'
cat > 'units.py' <<'EOF'
"""Units of mass and their size in grams."""

GRAMS_PER_UNIT = {
    "g": 1.0,
    "kg": 1000.0,
    "lb": 453.592,  # 16 oz = 1 lb
    "oz": 2.835,
}


def to_grams(amount, unit):
    """`amount` of `unit` (a key of GRAMS_PER_UNIT) in whole grams, rounded."""
    return round(amount * GRAMS_PER_UNIT[unit])


def unit_names():
    """The known units, sorted."""
    return sorted(GRAMS_PER_UNIT)
EOF
cat > 'amounts.py' <<'EOF'
"""Ingredient amounts such as "250 g" or "1.5 kg"."""
from units import to_grams

UNITS = ("g", "kg")


def parse_amount(text):
    """The grams of an amount: a number, a space and one of UNITS; ValueError otherwise."""
    number, _, unit = text.strip().partition(" ")
    if unit not in UNITS:
        raise ValueError("unknown unit: %r" % text)
    return to_grams(float(number), unit)
EOF
cat > 'recipes.py' <<'EOF'
"""Recipes: a name, a number of servings and ingredient lines "<amount> <name>"."""
from amounts import parse_amount


def ingredient(line):
    """(grams, name) of an ingredient line such as "250 g flour"."""
    number, unit, name = line.strip().split(" ", 2)
    return parse_amount(number + " " + unit), name


def scale(lines, servings, wanted):
    """The ingredients of a recipe for `servings` scaled to `wanted` servings, as (grams, name)
    pairs in the recipe's order."""
    return [(round(grams * wanted / servings), name)
            for grams, name in (ingredient(line) for line in lines)]
EOF
cat > 'shopping.py' <<'EOF'
"""A shopping list from several recipes' ingredients."""


def shopping_list(ingredients):
    """The total grams of each ingredient name over (grams, name) pairs, sorted by name."""
    totals = {}
    for grams, name in ingredients:
        totals[name] = totals.get(name, 0) + grams
    return sorted(totals.items())


def format_list(items):
    """One line per (name, grams) item: "flour: 750 g"."""
    return "\n".join("%s: %d g" % (name, grams) for name, grams in items)
EOF
cat > 'tests/test_units.py' <<'EOF'
import unittest

from units import to_grams, unit_names


class UnitsTest(unittest.TestCase):
    def test_to_grams(self):
        self.assertEqual(to_grams(250, "g"), 250)
        self.assertEqual(to_grams(1.5, "kg"), 1500)

    def test_unit_names(self):
        self.assertEqual(unit_names(), ["g", "kg", "lb", "oz"])
EOF
cat > 'tests/test_amounts.py' <<'EOF'
import unittest

from amounts import parse_amount


class AmountsTest(unittest.TestCase):
    def test_grams_and_kilograms(self):
        self.assertEqual(parse_amount("250 g"), 250)
        self.assertEqual(parse_amount(" 1.5 kg "), 1500)

    def test_unknown_unit(self):
        for text in ("250", "2 cups", "1 t"):
            with self.subTest(text=text):
                self.assertRaises(ValueError, parse_amount, text)
EOF
cat > 'tests/test_recipes.py' <<'EOF'
import unittest

from recipes import ingredient, scale


class RecipesTest(unittest.TestCase):
    def test_ingredient(self):
        self.assertEqual(ingredient("250 g plain flour"), (250, "plain flour"))

    def test_scale(self):
        self.assertEqual(scale(["500 g flour", "0.2 kg sugar"], 4, 2),
                         [(250, "flour"), (100, "sugar")])
EOF
cat > 'tests/test_shopping.py' <<'EOF'
import unittest

from shopping import format_list, shopping_list


class ShoppingTest(unittest.TestCase):
    def test_list(self):
        items = shopping_list([(250, "flour"), (100, "sugar"), (500, "flour")])
        self.assertEqual(items, [("flour", 750), ("sugar", 100)])
        self.assertEqual(format_list(items), "flour: 750 g\nsugar: 100 g")
EOF
rc_commit 00 'Base: pantry'
rc_branch
cat > 'amounts.py' <<'EOF'
"""Ingredient amounts such as "250 g", "1.5 kg" or "4 oz"."""
from units import to_grams

UNITS = ("g", "kg", "oz")


def parse_amount(text):
    """The grams of an amount: a number, a space and one of UNITS; ValueError otherwise."""
    number, _, unit = text.strip().partition(" ")
    if unit not in UNITS:
        raise ValueError("unknown unit: %r" % text)
    return to_grams(float(number), unit)
EOF
cat > 'tests/test_amounts.py' <<'EOF'
import unittest

from amounts import parse_amount
from units import to_grams


class AmountsTest(unittest.TestCase):
    def test_grams_and_kilograms(self):
        self.assertEqual(parse_amount("250 g"), 250)
        self.assertEqual(parse_amount(" 1.5 kg "), 1500)

    def test_ounces(self):
        self.assertEqual(parse_amount("4 oz"), to_grams(4, "oz"))
        self.assertEqual(parse_amount("0 oz"), 0)

    def test_unknown_unit(self):
        for text in ("250", "2 cups", "1 t"):
            with self.subTest(text=text):
                self.assertRaises(ValueError, parse_amount, text)
EOF
rc_mark_done
rc_commit 10 'P1: Ounce amounts'
rc_publish
