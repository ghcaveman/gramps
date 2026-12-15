#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  Kevin White
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""Unit tests for Chronicling America query builder."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.gwizardlocquerybuilder import (
    _extract_name_parts,
    _extract_us_states,
    _place_state,
    loc_year_window,
    build_loc_queries,
    build_primary_loc_query,
    is_valid_loc_hit,
    normalize_state,
    primary_state,
)


# ------------------------------------------------------------
#
# TestGwLocQueryBuilder
#
# ------------------------------------------------------------
class TestGwLocQueryBuilder(unittest.TestCase):
    """Test suite for gwizardlocquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test extraction of cleaned given variants and surnames."""
        names = ['Harold "Hal" Kensington /White/', "H. K. /White/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Harold Kensington", given)
        self.assertIn("White", surnames)

    def test_normalize_and_primary_state(self) -> None:
        """States are sent in full; the most named state is the primary one."""
        for text in ("PA", "pa", "Pa.", "pennsylvania", "Pensylvania"):
            self.assertEqual(normalize_state(text), "Pennsylvania")
        self.assertEqual(normalize_state(" Lower Saxony "), "Lower Saxony")
        self.assertEqual(
            primary_state(["Erie, PA", "Erie, Pennsylvania", "Salem, Oregon"]),
            "Pennsylvania",
        )
        self.assertEqual(primary_state(["Genova"]), "")

    def test_extract_us_states(self) -> None:
        """Test recognition and normalization of US states from place strings."""
        places = [
            "Springfield, Sangamon, Illinois, USA",
            "Columbus, OH",
            "Paris, France",
        ]
        states = _extract_us_states(places)
        self.assertIn("Illinois", states)
        self.assertIn("Ohio", states)
        self.assertNotIn("France", states)

    def test_build_loc_queries(self) -> None:
        """Test generating query dicts for an individual."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 1809,
            "death_year": 1865,
            "places": ["Springfield, Illinois"],
        }
        queries = build_loc_queries(ind)
        self.assertTrue(len(queries) >= 1)
        q0 = queries[0]
        self.assertEqual(q0["qs"], "Abraham Lincoln")
        self.assertEqual(q0["ops"], "PHRASE")
        self.assertEqual(q0["start_year"], "1809")
        self.assertEqual(q0["end_year"], "1875")
        self.assertEqual(q0["state"], "illinois")

    def test_build_primary_loc_query(self) -> None:
        """Test single primary query generation."""
        ind = {
            "names": ["George /Washington/"],
            "birth_year": 1732,
            "death_year": 1799,
            "places": ["Mount Vernon, Virginia"],
        }
        primary = build_primary_loc_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertIn("George Washington", primary["qs"])

    def test_is_valid_loc_hit(self) -> None:
        """Test filtering out unrelated or out-of-lifespan hits."""
        ind = {
            "names": ["Mary /White/"],
            "married_surnames": {"Smith"},
            "birth_year": 1850,
            "death_year": 1920,
        }
        # Hit with matching surname and lifespan
        valid = is_valid_loc_hit(
            "The Daily Star (1910)", ind, snippet="Mary White was present."
        )
        self.assertTrue(valid)

        # Hit published way after death
        outdated = is_valid_loc_hit(
            "The Daily Star (1955)", ind, snippet="Mary White mentioned."
        )
        self.assertFalse(outdated)

        # The name need not be in the excerpt: loc.gov's phrase search
        # already found it on the page, and the excerpt is the top of the
        # page, not the words around the name.
        unseen = is_valid_loc_hit(
            "The Daily Star (1910)", ind, snippet="John Anderson won."
        )
        self.assertTrue(unseen)
        self.assertFalse(is_valid_loc_hit("", ind, page_year=1849))
        self.assertTrue(is_valid_loc_hit("", ind, page_year=1925))

    def test_formal_name_first_then_married_and_initials(self) -> None:
        """Formal first name leads; married name and initials come later."""
        queries = [
            (q["qs"], q.get("state", ""))
            for q in build_loc_queries(
                {
                    "names": ['Mary "Polly" Ann /Jones/'],
                    "married_surnames": {"Brown"},
                    "birth_year": 1850,
                    "death_year": 1920,
                    "places": ["Bangor Maine"],
                }
            )
        ]
        self.assertEqual(queries[0], ("Mary Jones", "maine"))
        self.assertEqual(queries[1], ("Mary Brown", "maine"))
        self.assertEqual(queries[2], ("Mary Jones", ""))
        self.assertIn(("M A Jones", "maine"), queries)
        self.assertLess(
            queries.index(("Mary Brown", "maine")),
            queries.index(("Polly Jones", "maine")),
        )

    def test_place_state(self) -> None:
        """States written without commas or misspelled are still found."""
        self.assertEqual(_place_state("Bangor Maine"), "Maine")
        self.assertEqual(_place_state("Reading, Pennslyvania"), "Pennsylvania")
        self.assertEqual(_place_state("Maine, Cook, Illinois"), "Illinois")
        self.assertEqual(_place_state("Ovada, AL, Italy"), "")

    def test_year_window(self) -> None:
        """Pages are searched from birth to ten years after death, 1770-1963."""
        self.assertEqual(
            loc_year_window({"birth_year": 1850, "death_year": 1920}), (1850, 1930)
        )
        self.assertEqual(loc_year_window({"birth_year": 1950}), (1950, 1963))
        self.assertEqual(loc_year_window({"estimated_birth_year": 1850}), (1830, 1960))
        self.assertIsNone(loc_year_window({"birth_year": 1600, "death_year": 1650}))
        self.assertIsNone(loc_year_window({}))

    def test_wife_named_by_husband(self) -> None:
        """A married woman is also searched as "Mrs" with her husband's name."""
        queries = [
            (q["qs"], q.get("state", ""))
            for q in build_loc_queries(
                {
                    "names": ["Mary /Jones/"],
                    "sex": "F",
                    "married_surnames": {"Brown"},
                    "spouses": [("John", "Brown"), ("", "Gray")],
                    "birth_year": 1850,
                    "places": ["Erie, Pennsylvania"],
                }
            )
        ]
        self.assertEqual(
            queries[:3],
            [
                ("Mary Jones", "pennsylvania"),
                ("Mrs John Brown", "pennsylvania"),
                ("Mary Brown", "pennsylvania"),
            ],
        )
        self.assertNotIn("Mrs  Gray", [q for q, _st in queries])
        men = build_loc_queries(
            {
                "names": ["John /Brown/"],
                "sex": "M",
                "spouses": [("Mary", "Jones")],
                "birth_year": 1850,
            }
        )
        self.assertEqual([q["qs"] for q in men], ["John Brown"])


if __name__ == "__main__":
    unittest.main()
