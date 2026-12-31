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

"""Unit tests for USGenWeb search planning and normalization."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardusgenwebnorm import (
    build_search_plan,
    clean_county_name,
    normalize_state,
)


class TestUSGenWebNorm(unittest.TestCase):
    """Test county/state normalization and search planning."""

    def test_normalize_state(self) -> None:
        """Test normalizing state text to 2-letter postal code."""
        self.assertEqual(normalize_state("Pennsylvania"), "PA")
        self.assertEqual(normalize_state("wv"), "WV")
        self.assertEqual(normalize_state("Ohio"), "OH")
        self.assertEqual(normalize_state("Illinois"), "IL")
        self.assertEqual(normalize_state("Missouri"), "MO")
        self.assertEqual(normalize_state("Kansas"), "KS")
        self.assertEqual(normalize_state("Minnesota"), "MN")

    def test_clean_county_name(self) -> None:
        """Test stripping county suffixes."""
        self.assertEqual(clean_county_name("Lancaster County"), "Lancaster")
        self.assertEqual(clean_county_name("allegheny county"), "Allegheny")
        self.assertEqual(clean_county_name("Chester"), "Chester")

    def test_build_search_plan(self) -> None:
        """Test building search plan from a RecordQuery."""
        q = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1845,
            death_year=1912,
            places=["Lancaster County, Pennsylvania, USA"],
        )
        plan = build_search_plan(q)
        self.assertFalse(plan.skip)
        self.assertEqual(plan.surname, "Smith")
        self.assertEqual(plan.given_name, "John")
        self.assertEqual(plan.county, "Lancaster")
        self.assertEqual(plan.state, "PA")

        q_empty = RecordQuery(given="John", surnames=[])
        self.assertTrue(build_search_plan(q_empty).skip)
