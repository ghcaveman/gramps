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

"""Unit tests for VA Nationwide Gravesite Locator search planning and normalization."""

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
from ..gwizardvaopendatanorm import (
    build_search_plan,
    clean_search_term,
    format_cemetery_plot,
    normalize_state,
)


class TestVAOpenDataNorm(unittest.TestCase):
    """Test state normalization, plot formatting, and search planning."""

    def test_normalize_state(self) -> None:
        """Test normalizing state names to postal codes."""
        self.assertEqual(normalize_state("Pennsylvania"), "PA")
        self.assertEqual(normalize_state("pa"), "PA")
        self.assertEqual(normalize_state("West Virginia"), "WV")
        self.assertEqual(normalize_state("Kansas"), "KS")
        self.assertEqual(normalize_state("Missouri"), "MO")
        self.assertEqual(normalize_state("Ohio"), "OH")
        self.assertEqual(normalize_state("Illinois"), "IL")
        self.assertEqual(normalize_state("Minnesota"), "MN")
        self.assertEqual(normalize_state("PA, WV, OH"), "PA,WV,OH")

    def test_format_cemetery_plot(self) -> None:
        """Test formatting section, row, and site strings."""
        self.assertEqual(
            format_cemetery_plot(section_id="A", row_num="12", site_num="4"),
            "Sec. A, Row 12, Site 4",
        )
        self.assertEqual(format_cemetery_plot(section_id="14"), "Sec. 14")
        self.assertEqual(format_cemetery_plot(), "")

    def test_clean_search_term(self) -> None:
        """Test cleaning military ranks and abbreviations."""
        self.assertEqual(clean_search_term("SGT John"), "John")
        self.assertEqual(clean_search_term("PFC Smith"), "Smith")
        self.assertEqual(clean_search_term("Mary"), "Mary")
        # A name that is also a rank, where a rank is not written.
        self.assertEqual(clean_search_term("Major"), "Major")
        self.assertEqual(clean_search_term("Col"), "Col")

    def test_build_search_plan(self) -> None:
        """Test constructing search plan from a RecordQuery."""
        q = RecordQuery(
            given="SGT John Paul",
            surnames=["Smith", "Jones"],
            birth_year=1920,
            death_year=1995,
            places=["Pennsylvania, USA"],
        )
        plan = build_search_plan(q)
        self.assertFalse(plan.skip)
        self.assertEqual(plan.last_name, "Smith,Jones")
        self.assertEqual(plan.first_name, "John")
        self.assertEqual(plan.birth_year, 1920)
        self.assertEqual(plan.death_year, 1995)

        q_empty = RecordQuery(given="John", surnames=[])
        self.assertTrue(build_search_plan(q_empty).skip)
