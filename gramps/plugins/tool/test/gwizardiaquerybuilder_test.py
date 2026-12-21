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

"""Unit tests for Internet Archive query builder."""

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
from gramps.plugins.tool.gwizardiaquerybuilder import (
    _extract_name_parts,
    _extract_us_states,
    _place_state,
    _primary_state,
    build_ia_fulltext_queries,
    build_ia_queries,
    build_primary_ia_query,
    is_valid_ia_hit,
)


# ------------------------------------------------------------
#
# TestGwIaQueryBuilder
#
# ------------------------------------------------------------
class TestGwIaQueryBuilder(unittest.TestCase):
    """Test suite for gwizardiaquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test name extraction."""
        names = ["Samuel /Lincoln/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Samuel", given)
        self.assertIn("Lincoln", surnames)

    def test_extract_us_states(self) -> None:
        """Test state mapping."""
        places = ["Hingham, Plymouth, Massachusetts", "Norfolk, VA"]
        states = _extract_us_states(places)
        self.assertIn("Massachusetts", states)
        self.assertIn("Virginia", states)

    def test_build_ia_queries(self) -> None:
        """Test generating query dicts."""
        ind = {
            "names": ["Samuel /Lincoln/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 1622,
            "death_year": 1690,
            "places": ["Hingham, Massachusetts"],
        }
        queries = build_ia_queries(ind)
        self.assertTrue(len(queries) >= 1)
        q0 = queries[0]
        self.assertIn("Samuel Lincoln", q0["query"])
        self.assertEqual(q0["collection"], "genealogy")

    def test_build_primary_ia_query(self) -> None:
        """Test single primary query generation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "birth_year": 1809,
            "death_year": 1865,
        }
        primary = build_primary_ia_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertIn("Abraham Lincoln", primary["query"])

    def test_is_valid_ia_hit(self) -> None:
        """Test filtering irrelevant hits."""
        ind = {
            "names": ["Samuel /Lincoln/"],
            "married_surnames": set(),
        }
        valid = is_valid_ia_hit("Genealogy of the Lincoln family", ind)
        self.assertTrue(valid)

        invalid = is_valid_ia_hit("History of the Adams family", ind)
        self.assertFalse(invalid)

    def test_place_state_without_commas(self) -> None:
        """A state written after the town with no comma is still found."""
        self.assertEqual(_place_state("Springfield Illinois"), "Illinois")
        self.assertEqual(_place_state("Dover DE"), "Delaware")
        self.assertEqual(_place_state("Elmira New York"), "New York")

    def test_place_state_ignores_town_named_after_state(self) -> None:
        """Only the most general part names the state."""
        self.assertEqual(_place_state("Maine, Cook, Illinois, USA"), "Illinois")

    def test_place_state_foreign_province(self) -> None:
        """A foreign province code is not read as a U.S. state."""
        self.assertEqual(_place_state("Ovada, AL, Italy"), "")
        self.assertEqual(_place_state("Ovada (AL)"), "")
        self.assertEqual(_place_state("Lyon, France"), "")

    def test_place_state_misspelled_and_trailing_text(self) -> None:
        """Misspelled states and text after the country still resolve."""
        self.assertEqual(_place_state("Reading, Pennslyvania"), "Pennsylvania")
        self.assertEqual(
            _place_state("Easton, Ohio, USA MEMORIAL ID 12345"),
            "Ohio",
        )

    def test_primary_state_most_common(self) -> None:
        """The state named most often is the one searched on."""
        places = ["Columbus, Ohio", "Dayton, Ohio", "Tampa, Florida"]
        self.assertEqual(_primary_state(places), "Ohio")
        self.assertEqual(_primary_state(["Lyon, France"]), "")

    def test_formal_name_searched_before_nickname(self) -> None:
        """The formal first name leads; nicknames are tried later."""
        given, _surnames = _extract_name_parts(
            ['Mary "Polly" Ann /Jones/'], married_surnames=set()
        )
        self.assertEqual(given[0], "Mary")
        self.assertIn("Polly", given)
        queries = [
            q["query"]
            for q in build_ia_queries(
                {"names": ['Mary "Polly" Ann /Jones/'], "birth_year": 1850}
            )
        ]
        self.assertEqual(queries[0], '"Mary Jones"')
        self.assertIn('"Polly Jones"', queries)

    def test_middle_initial_not_in_first_query(self) -> None:
        """Titles rarely carry a middle initial, so it is not searched first."""
        queries = build_ia_queries(
            {"names": ["John Robert /Smith/"], "birth_year": 1820}
        )
        self.assertEqual(queries[0]["query"], '"John Smith"')
        self.assertIn('"John R Smith"', [q["query"] for q in queries])

    def test_married_surname_queried(self) -> None:
        """A married surname gets its own query after the birth surname."""
        queries = [
            q["query"]
            for q in build_ia_queries(
                {
                    "names": ["Mary /Jones/"],
                    "married_surnames": {"Brown"},
                    "birth_year": 1850,
                }
            )
        ]
        self.assertLess(queries.index('"Mary Jones"'), queries.index('"Mary Brown"'))

    def test_publication_years_left_open(self) -> None:
        """Items printed long after the death are not filtered out."""
        query = build_primary_ia_query(
            {"names": ["John /Smith/"], "birth_year": 1750, "death_year": 1820}
        )
        assert query is not None
        self.assertEqual(query["start_year"], "1750")
        self.assertNotIn("end_year", query)
        death_only = build_primary_ia_query(
            {"names": ["John /Smith/"], "death_year": 1820}
        )
        assert death_only is not None
        self.assertEqual(death_only["start_year"], "1720")

    def test_estimated_birth_year_widens_window(self) -> None:
        """A birth estimated from relatives starts the search earlier."""
        query = build_primary_ia_query(
            {"names": ["John /Smith/"], "estimated_birth_year": 1850}
        )
        assert query is not None
        self.assertEqual(query["start_year"], "1830")
        self.assertNotIn("end_year", query)

    def test_known_years_win_over_estimate(self) -> None:
        """A real birth year is used even when an estimate is present."""
        query = build_primary_ia_query(
            {
                "names": ["John /Smith/"],
                "birth_year": 1852,
                "estimated_birth_year": 1850,
            }
        )
        assert query is not None
        self.assertEqual(query["start_year"], "1852")

    def test_build_ia_fulltext_queries(self) -> None:
        """Full-text queries try both name orders, the state, then married names."""
        queries = build_ia_fulltext_queries(
            {
                "names": ["Mary Ann /Jones/"],
                "married_surnames": {"Brown"},
                "places": ["Columbus, Ohio"],
            }
        )
        self.assertEqual(len(queries), 4)
        self.assertTrue(queries[0].startswith('("Mary Jones" OR "Jones Mary")'))
        self.assertIn('AND "Ohio"', queries[0])
        self.assertIn("collection:allen_county", queries[0])
        self.assertIn('"Mary Brown"', queries[1])
        self.assertIn('AND "Ohio"', queries[1])
        self.assertNotIn("Ohio", queries[2])
        self.assertEqual(build_ia_fulltext_queries({"names": []}), [])

    def test_fulltext_wife_named_by_husband(self) -> None:
        """A married woman is also searched by her husband's name."""
        queries = build_ia_fulltext_queries(
            {
                "names": ["Mary /Jones/"],
                "sex": "F",
                "married_surnames": {"Brown"},
                "spouses": [("John", "Brown"), ("", "Gray")],
                "places": ["Erie, Pennsylvania"],
            }
        )
        self.assertTrue(queries[0].startswith('("Mary Jones"'))
        self.assertTrue(
            queries[1].startswith(
                '("Mrs John Brown" OR "wife of John Brown" OR "widow of John Brown")'
            )
        )
        self.assertIn('"Mary Brown"', queries[2])
        self.assertNotIn("Gray", " ".join(queries))
        men = build_ia_fulltext_queries(
            {"names": ["John /Brown/"], "sex": "M", "spouses": [("Mary", "Jones")]}
        )
        self.assertNotIn("Mrs", " ".join(men))

    def test_other_first_names_share_the_query(self) -> None:
        """Other first names go in the same query as the birth name."""
        ind = {
            "names": ["Margaret /Brown/"],
            "married_surnames": {"Green"},
            "birth_year": 1895,
            "other_givens": ["Peggy"],
        }
        first, married = build_ia_fulltext_queries(ind)
        for form in ('"Margaret Brown"', '"Brown Margaret"', '"Peggy Brown"'):
            self.assertIn(form, first)
        self.assertIn('"Peggy Green"', married)
        primary = build_primary_ia_query(ind)
        assert primary is not None
        self.assertEqual(primary["query"], '("Margaret Brown" OR "Peggy Brown")')


if __name__ == "__main__":
    unittest.main()
