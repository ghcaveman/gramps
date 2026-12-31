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

"""Unit tests for VA Nationwide Gravesite Locator candidate matching and scoring."""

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
from ..gwizardvaopendatamatch import (
    candidate_from_record,
    extract_years,
    match_text,
    score_va_record,
)


class TestVAOpenDataMatch(unittest.TestCase):
    """Test candidate conversion and matching scores for VA burial records."""

    def test_extract_years(self) -> None:
        """Test extracting 4-digit years from dates and ints."""
        self.assertEqual(extract_years(1920), (1920, 1920))
        self.assertEqual(extract_years("1920-04-15"), (1920, 1920))
        self.assertEqual(extract_years("05/12/1945"), (1945, 1945))
        self.assertIsNone(extract_years(""))
        self.assertIsNone(extract_years(None))

    def test_candidate_from_record(self) -> None:
        """Test converting a VA record dict to RecordCandidate."""
        rec = {
            "d_first_name": "JOHN",
            "d_mid_name": "PAUL",
            "d_last_name": "SMITH",
            "d_birth_date": "1920-04-15",
            "d_death_date": "1995-11-20",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "JOHN PAUL")
        self.assertEqual(cand.surnames, ["SMITH"])
        self.assertEqual(cand.birth_years, (1920, 1920))
        self.assertEqual(cand.death_years, (1995, 1995))

    def test_score_va_record(self) -> None:
        """Test scoring a candidate record against a query."""
        rec = {
            "d_first_name": "JOHN",
            "d_last_name": "SMITH",
            "d_birth_date": "1920-04-15",
            "d_death_date": "1995-11-20",
        }
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1920,
            death_year=1995,
        )
        score = score_va_record(rec, query)
        self.assertGreaterEqual(score.score, 85)
        text = match_text(score)
        self.assertIn("%", text)
