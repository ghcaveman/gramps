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
    is_valid_europeana_hit,
)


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


if __name__ == "__main__":
    unittest.main()
