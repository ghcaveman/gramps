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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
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
    build_ia_queries,
    build_primary_ia_query,
    is_valid_ia_hit,
)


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


if __name__ == "__main__":
    unittest.main()
