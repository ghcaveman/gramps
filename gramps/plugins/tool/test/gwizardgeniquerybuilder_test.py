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

"""Unit tests for Geni query builder."""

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
from gramps.plugins.tool.gwizardgeniquerybuilder import (
    _extract_name_parts,
    build_geni_queries,
    build_primary_geni_query,
    is_valid_geni_hit,
)


# ------------------------------------------------------------
#
# TestGwGeniQueryBuilder
#
# ------------------------------------------------------------
class TestGwGeniQueryBuilder(unittest.TestCase):
    """Test suite for gwizardgeniquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test name extraction."""
        names = ["Abraham /Lincoln/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Abraham", given)
        self.assertIn("Lincoln", surnames)

    def test_build_geni_queries(self) -> None:
        """Test query dictionary generation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "birth_year": 1809,
            "death_year": 1865,
        }
        queries = build_geni_queries(ind)
        self.assertTrue(len(queries) >= 1)
        q0 = queries[0]
        self.assertEqual(q0["first_name"], "Abraham")
        self.assertEqual(q0["last_name"], "Lincoln")
        self.assertEqual(q0["birth_year"], "1809")
        self.assertEqual(q0["death_year"], "1865")

    def test_build_primary_geni_query(self) -> None:
        """Test primary query generation."""
        ind = {
            "names": ["George /Washington/"],
            "birth_year": 1732,
            "death_year": 1799,
        }
        primary = build_primary_geni_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertEqual(primary["first_name"], "George")
        self.assertEqual(primary["last_name"], "Washington")

    def test_is_valid_geni_hit(self) -> None:
        """Test hit validation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "married_surnames": set(),
        }
        self.assertTrue(is_valid_geni_hit("Abraham Lincoln, 16th US President", ind))
        self.assertFalse(is_valid_geni_hit("George Washington", ind))

    def test_birth_name_before_nickname(self) -> None:
        """A quoted nickname is searched after the birth name, not instead."""
        ind = {"names": ['Margaret "Peggy" /Brown/'], "birth_year": 1895}
        names = [q["first_name"] for q in build_geni_queries(ind)]
        self.assertEqual(names, ["Margaret", "Peggy"])
        primary = build_primary_geni_query(ind)
        assert primary is not None
        self.assertEqual(primary["first_name"], "Margaret")


if __name__ == "__main__":
    unittest.main()
