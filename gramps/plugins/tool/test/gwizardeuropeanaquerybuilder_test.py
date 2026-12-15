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

"""Unit tests for Europeana query builder."""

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
from gramps.plugins.tool.gwizardeuropeanaquerybuilder import (
    _extract_name_parts,
    build_europeana_queries,
    build_primary_europeana_query,
    has_european_tie,
    is_valid_europeana_hit,
    name_query,
    town_query,
)


# ------------------------------------------------------------
#
# TestGwEuropeanaQueryBuilder
#
# ------------------------------------------------------------
class TestGwEuropeanaQueryBuilder(unittest.TestCase):
    """Test suite for gwizardeuropeanaquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test name extraction."""
        names = ["Johann /Bach/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Johann", given)
        self.assertIn("Bach", surnames)

    def test_build_europeana_queries(self) -> None:
        """Test query generation."""
        ind = {
            "names": ["Johann /Bach/"],
            "birth_year": 1685,
            "death_year": 1750,
        }
        queries = build_europeana_queries(ind)
        self.assertTrue(len(queries) >= 1)
        self.assertIn("Johann Bach", queries[0]["query"])

    def test_build_primary_europeana_query(self) -> None:
        """Test primary query generation."""
        ind = {
            "names": ["Wolfgang /Mozart/"],
            "birth_year": 1756,
            "death_year": 1791,
        }
        primary = build_primary_europeana_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertIn("Wolfgang Mozart", primary["query"])

    def test_is_valid_europeana_hit(self) -> None:
        """Test hit validation."""
        ind = {
            "names": ["Johann /Bach/"],
            "married_surnames": set(),
        }
        self.assertTrue(is_valid_europeana_hit("Portrait of Bach", ind))
        self.assertFalse(is_valid_europeana_hit("Portrait of Mozart", ind))

    def test_formal_name_before_nickname(self) -> None:
        """The formal given name is searched before a nickname."""
        given, _surnames = _extract_name_parts(
            ["Giovanni Battista (Gianni) /Rossi/"], married_surnames=set()
        )
        self.assertEqual(given[0], "Giovanni")
        self.assertLess(given.index("Giovanni Battista"), given.index("Gianni"))
        queries = build_europeana_queries(
            {"names": ["Giovanni Battista (Gianni) /Rossi/"], "birth_year": 1850}
        )
        self.assertIn('"Giovanni Battista Rossi"', queries[0]["query"])
        self.assertIn('"Giovanni Rossi"', queries[0]["query"])
        self.assertIn('"Giobatta Rossi"', queries[0]["query"])
        self.assertEqual(queries[-1]["query"], '"Gianni Rossi"')

    def test_name_query_both_orders_and_languages(self) -> None:
        """One query covers given-first, surname-first and other languages."""
        query = name_query(["Luigi", "Louis"], "Rossi")
        for phrase in (
            '"Luigi Rossi"',
            '"Rossi Luigi"',
            '"Louis Rossi"',
            '"Rossi Louis"',
        ):
            self.assertIn(phrase, query)
        self.assertTrue(query.startswith("(") and " OR " in query)

    def test_town_query(self) -> None:
        """The surname is searched with the person's towns in all languages."""
        query = town_query("Rossi", ["Genova"])
        self.assertTrue(query.startswith('"Rossi" AND ('))
        self.assertIn('"Genoa"', query)
        self.assertEqual(town_query("Rossi", []), "")

    def test_queries_use_towns_married_names_and_years(self) -> None:
        """Towns and married names get their own queries; years frame them."""
        queries = build_europeana_queries(
            {
                "names": ["Maria /Colombo/"],
                "married_surnames": {"Verdi"},
                "death_year": 1930,
                "places": ["Camogli (GE)", "Boston, Massachusetts, USA"],
            }
        )
        texts = [q["query"] for q in queries]
        self.assertIn('"Colombo Maria"', texts[0])
        self.assertEqual(texts[1], '"Colombo" AND "Camogli"')
        self.assertIn('"Maria Verdi"', texts[2])
        self.assertTrue(all("creator" not in q for q in queries))
        self.assertEqual(queries[0]["start_year"], "1840")
        self.assertEqual(queries[0]["end_year"], "1950")

    def test_has_european_tie(self) -> None:
        """A place in Europe is recognised in its usual written forms."""
        self.assertTrue(has_european_tie({"places": ["Camogli (GE)"]}))
        self.assertTrue(has_european_tie({"places": ["Genova"]}))
        self.assertTrue(has_european_tie({"places": ["Lyon, France"]}))
        self.assertTrue(has_european_tie({"places": ["Manchester (UK)"]}))
        self.assertFalse(has_european_tie({"places": ["Boston, Massachusetts, USA"]}))
        self.assertFalse(has_european_tie({"places": []}))

    def test_american_towns_with_european_names(self) -> None:
        """Venice, Florida and Paris, Texas are not in Europe."""
        for place in (
            "Venice, Florida",
            "Rome, Georgia",
            "Paris, Texas",
            "Naples, Florida, USA",
        ):
            self.assertFalse(has_european_tie({"places": [place]}), place)
        self.assertTrue(has_european_tie({"places": ["Guildford, Surrey"]}))


if __name__ == "__main__":
    unittest.main()
