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

"""Unit tests for Chronicling America record candidate matching."""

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
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizardlocmatch import (
    Candidate,
    best_match,
    candidates_from_record,
    extract_year_from_text,
    match_text,
    score_candidate,
)


class TestGwLocMatch(unittest.TestCase):
    """Test suite for gwizardlocmatch scoring and candidate extraction."""

    def test_extract_year_from_text(self) -> None:
        """Test year regex extraction."""
        self.assertEqual(
            extract_year_from_text("Published on November 20, 1924."), 1924
        )
        self.assertEqual(extract_year_from_text("Issue of 1865"), 1865)
        self.assertIsNone(extract_year_from_text("No year here."))

    def test_candidate_display(self) -> None:
        """Test Candidate.display format."""
        c1 = Candidate(given="Abraham", surname="Lincoln")
        self.assertEqual(c1.display(), "Lincoln, Abraham")
        c2 = Candidate(given="John", middle="Fitzgerald", surname="Kennedy")
        self.assertEqual(c2.display(), "Kennedy, John Fitzgerald")
        c3 = Candidate(surname="Smith")
        self.assertEqual(c3.display(), "Smith")

    def test_candidates_from_record_with_query(self) -> None:
        """Test extracting candidate directly from OCR snippet matching query."""
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        parsed = {
            "title": "The Daily Star, April 16, 1865",
            "year": 1865,
            "date_str": "1865-04-16",
            "ocr_text": [
                "EXTRA EDITION. The tragic death of Abraham Lincoln occurred this morning.",
            ],
            "city": ["Washington"],
            "state": ["District of Columbia"],
        }
        candidates = candidates_from_record(parsed, query=query)
        self.assertTrue(len(candidates) >= 1)
        c = candidates[0]
        self.assertEqual(c.given, "Abraham")
        self.assertEqual(c.surname, "Lincoln")
        self.assertEqual(c.death_year, 1865)

    def test_candidates_from_obituary_headline(self) -> None:
        """Test extracting names from obituary / death headlines."""
        parsed = {
            "title": "Evening News, October 12, 1910",
            "year": 1910,
            "ocr_text": ["Funeral of William Wallace will take place Friday."],
        }
        candidates = candidates_from_record(parsed)
        self.assertTrue(
            any(c.given == "William" and c.surname == "Wallace" for c in candidates)
        )

    def test_score_candidate_and_best_match(self) -> None:
        """Test scoring of candidate against RecordQuery."""
        query = RecordQuery(
            given="Mary",
            middle="Ann",
            surnames=["White"],
            birth_year=1840,
            death_year=1915,
        )
        cand = Candidate(
            given="Mary",
            middle="Ann",
            surname="White",
            birth_year=1840,
            death_year=1915,
        )
        score, compared_years = score_candidate(query, cand)
        self.assertEqual(score, 100.0)
        self.assertTrue(compared_years)

        parsed = {
            "title": "Morning Journal, June 10, 1915",
            "year": 1915,
            "ocr_text": [
                "Obituary of Mary Ann White who passed away in her 75th year."
            ],
        }
        res = best_match(query, parsed)
        self.assertTrue(res.score > 85.0)
        self.assertIn("%", match_text(res))


if __name__ == "__main__":
    unittest.main()
