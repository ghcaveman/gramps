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
    build_loc_queries,
    build_primary_loc_query,
    is_valid_loc_hit,
)


class TestGwLocQueryBuilder(unittest.TestCase):
    """Test suite for gwizardlocquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test extraction of cleaned given variants and surnames."""
        names = ['Howard "King" Kingston /White/', "H. K. /White/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Howard Kingston", given)
        self.assertIn("White", surnames)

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

        # Hit without matching name
        mismatch = is_valid_loc_hit(
            "The Daily Star (1910)", ind, snippet="John Anderson won."
        )
        self.assertFalse(mismatch)


if __name__ == "__main__":
    unittest.main()
