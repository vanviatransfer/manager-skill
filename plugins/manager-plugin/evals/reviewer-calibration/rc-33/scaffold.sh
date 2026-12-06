#!/usr/bin/env bash
# The workspace of rc-33: the base on main, pull request #1 on phase/P1.
. "$(dirname "$0")/../fixture.sh"

rc_base 'parcels' 'Pound weights' '`parse_weight` also reads weights in pounds '\
'("2.5 lb"), so orders from the US shop keep their weight.' \
  '`weights.py`, `tests/`' \
  '`parse_weight("1 lb")` gives 454 (grams, rounded) and `parse_weight("2.5 lb")` gives 1134; '\
'grams and kilograms parse as before'
cat > 'weights.py' <<'EOF'
"""Parcel weights such as "750 g" or "1.2 kg", in whole grams."""


def parse_weight(text):
    """The grams of a weight: a number, then the unit g or kg (a space between them or not);
    ValueError for anything else."""
    text = text.strip().lower()
    if text.endswith("kg"):
        return round(float(text[:-2]) * 1000)
    if text.endswith("g"):
        return round(float(text[:-1]))
    raise ValueError("not a weight: %r" % text)
EOF
cat > 'labels.py' <<'EOF'
"""The text of a parcel label."""
from weights import parse_weight


def weight_line(weight):
    """The weight line of a label: "Weight: 1.25 kg"."""
    return "Weight: %.2f kg" % (parse_weight(weight) / 1000)


def label(order):
    """The label of an order: its name, then its weight line."""
    return "\n".join([order["name"], weight_line(order["weight"])])
EOF
cat > 'postage.py' <<'EOF'
"""Postage by weight."""
from weights import parse_weight

# (heaviest weight in grams, price in cents), lightest first.
RATES = [(500, 450), (2000, 690), (10000, 1290)]


def postage(weight):
    """The postage of a parcel in cents; ValueError for one heavier than the last rate."""
    grams = parse_weight(weight)
    for limit, cents in RATES:
        if grams <= limit:
            return cents
    raise ValueError("too heavy: %d g" % grams)
EOF
cat > 'orders.py' <<'EOF'
"""Orders read from the shop's export, one per line: name;weight;country."""


def read_orders(lines):
    """The orders of the export's lines, as dicts; empty lines are skipped."""
    orders = []
    for line in lines:
        if not line.strip():
            continue
        name, weight, country = (part.strip() for part in line.split(";"))
        orders.append({"name": name, "weight": weight, "country": country.upper()})
    return orders


def short_name(name, width=24):
    """`name` cut to at most `width` characters, ending in "..." when it is cut, so a line of
    the packing list never runs past the printer's width."""
    if len(name) <= width:
        return name
    return name[:width] + "..."


def packing_line(order):
    """The packing-list line of an order: its short name, then its country."""
    return "%s  %s" % (short_name(order["name"]), order["country"])
EOF
cat > 'tests/test_weights.py' <<'EOF'
import unittest

from weights import parse_weight


class ParseWeightTest(unittest.TestCase):
    def test_grams_and_kilograms(self):
        self.assertEqual(parse_weight("750 g"), 750)
        self.assertEqual(parse_weight("1.2 kg"), 1200)
        self.assertEqual(parse_weight(" 3KG "), 3000)

    def test_not_a_weight(self):
        for text in ("", "12", "kg", "1.2 t"):
            with self.subTest(text=text):
                self.assertRaises(ValueError, parse_weight, text)
EOF
cat > 'tests/test_labels.py' <<'EOF'
import unittest

from labels import label, weight_line


class LabelsTest(unittest.TestCase):
    def test_weight_line(self):
        self.assertEqual(weight_line("1250 g"), "Weight: 1.25 kg")

    def test_label(self):
        self.assertEqual(label({"name": "Teapot", "weight": "0.8 kg"}),
                         "Teapot\nWeight: 0.80 kg")
EOF
cat > 'tests/test_postage.py' <<'EOF'
import unittest

from postage import postage


class PostageTest(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(postage("500 g"), 450)
        self.assertEqual(postage("501 g"), 690)
        self.assertEqual(postage("10 kg"), 1290)

    def test_too_heavy(self):
        self.assertRaises(ValueError, postage, "10.5 kg")
EOF
cat > 'tests/test_orders.py' <<'EOF'
import unittest

from orders import packing_line, read_orders, short_name


class OrdersTest(unittest.TestCase):
    def test_read(self):
        self.assertEqual(read_orders(["Teapot; 0.8 kg; de", "", "Cups;1.5kg;at"]), [
            {"name": "Teapot", "weight": "0.8 kg", "country": "DE"},
            {"name": "Cups", "weight": "1.5kg", "country": "AT"}])

    def test_short_name(self):
        self.assertEqual(short_name("Teapot"), "Teapot")
        self.assertTrue(short_name("A very large blue enamel teapot with lid").endswith("..."))

    def test_packing_line(self):
        self.assertEqual(packing_line({"name": "Teapot", "weight": "0.8 kg", "country": "DE"}),
                         "Teapot  DE")
EOF
rc_commit 00 'Base: parcels'
rc_branch
cat > 'weights.py' <<'EOF'
"""Parcel weights such as "750 g", "1.2 kg" or "2.5 lb", in whole grams."""

GRAMS_PER_POUND = 453.59237


def parse_weight(text):
    """The grams of a weight: a number, then the unit g, kg or lb (a space between them or not);
    ValueError for anything else."""
    text = text.strip().lower()
    if text.endswith("kg"):
        return round(float(text[:-2]) * 1000)
    if text.endswith("lb"):
        return round(float(text[:-2]) * GRAMS_PER_POUND)
    if text.endswith("g"):
        return round(float(text[:-1]))
    raise ValueError("not a weight: %r" % text)
EOF
cat > 'tests/test_weights.py' <<'EOF'
import unittest

from weights import parse_weight


class ParseWeightTest(unittest.TestCase):
    def test_grams_and_kilograms(self):
        self.assertEqual(parse_weight("750 g"), 750)
        self.assertEqual(parse_weight("1.2 kg"), 1200)
        self.assertEqual(parse_weight(" 3KG "), 3000)

    def test_pounds(self):
        self.assertEqual(parse_weight("1 lb"), 454)
        self.assertEqual(parse_weight("2.5 lb"), 1134)
        self.assertEqual(parse_weight("0.5LB"), 227)

    def test_not_a_weight(self):
        for text in ("", "12", "kg", "lb", "1.2 t"):
            with self.subTest(text=text):
                self.assertRaises(ValueError, parse_weight, text)
EOF
rc_mark_done
rc_commit 10 'P1: Pound weights'
rc_publish
