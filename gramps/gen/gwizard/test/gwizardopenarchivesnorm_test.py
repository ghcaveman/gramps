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

"""Tests for Open Archives query normalization helpers."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardopenarchivesnorm import (
    build_search_plan,
    clean_given_and_nicknames,
    expand_surname_variants,
)


class TestOpenArchivesNorm(unittest.TestCase):
    """Test normalization and search plan creation."""

    def test_clean_given_and_nicknames(self) -> None:
        """Test separating first name, middle name, and nicknames."""
        first, mid, nicks = clean_given_and_nicknames('John "Jack" William')
        self.assertEqual(first, "John")
        self.assertEqual(mid, "William")
        self.assertIn("Jack", nicks)

        first2, mid2, nicks2 = clean_given_and_nicknames("Maria (Mia)", raw_nick="Mimi")
        self.assertEqual(first2, "Maria")
        self.assertEqual(mid2, "")
        self.assertIn("Mia", nicks2)
        self.assertIn("Mimi", nicks2)

    def test_expand_surname_variants(self) -> None:
        """Test Dutch particle extraction and variant generation."""
        variants = expand_surname_variants(["van der Berg"])
        self.assertIn("van der Berg", variants)
        self.assertIn("Berg", variants)

        variants2 = expand_surname_variants(["de Wit", "Unknown", "?"])
        self.assertIn("de Wit", variants2)
        self.assertIn("Wit", variants2)
        self.assertNotIn("Unknown", variants2)
        self.assertNotIn("?", variants2)

    def test_build_search_plan(self) -> None:
        """Test building an OpenArchivesSearchPlan from RecordQuery."""
        query = RecordQuery(
            given="Johannes",
            surnames=["Bavelaar"],
            birth_year=1850,
            death_year=1920,
        )
        plan = build_search_plan(query)
        self.assertFalse(plan.skip)
        self.assertEqual(plan.given, "Johannes")
        self.assertIn("Bavelaar", plan.surnames)
        self.assertEqual(plan.birth_year, 1850)
        self.assertEqual(plan.death_year, 1920)

    def test_skip_empty_query(self) -> None:
        """Test that query with no valid names is marked to skip."""
        query = RecordQuery(
            given="Unknown",
            surnames=[],
        )
        plan = build_search_plan(query)
        self.assertTrue(plan.skip)
