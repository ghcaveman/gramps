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

"""Unit tests for DPLA query builder."""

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
from gramps.plugins.tool.gwizarddplaquerybuilder import (
    _extract_name_parts,
    _extract_us_states,
    build_dpla_queries,
    build_primary_dpla_query,
    is_valid_dpla_hit,
)


class TestGwDplaQueryBuilder(unittest.TestCase):
    """Test suite for gwizarddplaquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test name extraction."""
        names = ["Abraham /Lincoln/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Abraham", given)
        self.assertIn("Lincoln", surnames)

    def test_extract_us_states(self) -> None:
        """Test US state mapping."""
        places = ["Springfield, Illinois", "Boston, MA"]
        states = _extract_us_states(places)
        self.assertIn("Illinois", states)
        self.assertIn("Massachusetts", states)

    def test_build_dpla_queries(self) -> None:
        """Test query generation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "birth_year": 1809,
            "death_year": 1865,
            "places": ["Springfield, Illinois"],
        }
        queries = build_dpla_queries(ind)
        self.assertTrue(len(queries) >= 1)
        self.assertIn("Abraham Lincoln", queries[0]["query"])

    def test_build_primary_dpla_query(self) -> None:
        """Test primary query generation."""
        ind = {
            "names": ["George /Washington/"],
            "birth_year": 1732,
            "death_year": 1799,
        }
        primary = build_primary_dpla_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertIn("George Washington", primary["query"])

    def test_is_valid_dpla_hit(self) -> None:
        """Test hit validation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "married_surnames": set(),
        }
        self.assertTrue(is_valid_dpla_hit("Portrait of Lincoln", ind))
        self.assertFalse(is_valid_dpla_hit("Portrait of Washington", ind))


if __name__ == "__main__":
    unittest.main()
