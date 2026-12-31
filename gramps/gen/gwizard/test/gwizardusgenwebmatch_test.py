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

"""Unit tests for USGenWeb cemetery match scoring."""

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
from ..gwizardusgenwebmatch import (
    candidate_from_record,
    extract_years,
    match_text,
    score_usgenweb_record,
)


class TestUSGenWebMatch(unittest.TestCase):
    """Test candidate conversion and match scoring for USGenWeb records."""

    def test_extract_years(self) -> None:
        """Test year extraction from dates and integers."""
        self.assertEqual(extract_years(1850), (1850, 1850))
        self.assertEqual(extract_years("1850-04-12"), (1850, 1850))
        self.assertEqual(extract_years("died 1920"), (1920, 1920))
        self.assertIsNone(extract_years(""))

    def test_candidate_from_record(self) -> None:
        """Test creating a RecordCandidate from a dictionary."""
        rec = {
            "surname": "BROWN",
            "given_name": "James R.",
            "birth_date": "1840",
            "death_date": "1915-08-01",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "James R.")
        self.assertEqual(cand.surnames, ["BROWN"])
        self.assertEqual(cand.birth_years, (1840, 1840))
        self.assertEqual(cand.death_years, (1915, 1915))

    def test_score_usgenweb_record(self) -> None:
        """Test scoring a USGenWeb record against a target person query."""
        rec = {
            "surname": "BROWN",
            "given_name": "James R.",
            "birth_date": "1840",
            "death_date": "1915",
        }
        query = RecordQuery(
            given="James",
            surnames=["Brown"],
            birth_year=1840,
            death_year=1915,
        )
        score = score_usgenweb_record(rec, query)
        self.assertGreaterEqual(score.score, 85)
        text = match_text(score)
        self.assertIn("%", text)
