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

"""Unit tests for DPLA record candidate matching."""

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
from gramps.gen.gwizard.gwizarddplamatch import (
    Candidate,
    best_match,
    candidates_from_record,
    extract_year_from_text,
    match_text,
    score_candidate,
)


class TestGwDplaMatch(unittest.TestCase):
    """Test suite for gwizarddplamatch candidate extraction and scoring."""

    def test_extract_year_from_text(self) -> None:
        """Test finding years."""
        self.assertEqual(extract_year_from_text("Created in 1865 in Boston."), 1865)
        self.assertIsNone(extract_year_from_text("Undated item"))

    def test_candidate_display(self) -> None:
        """Test Candidate display formatting."""
        c = Candidate(given="Abraham", surname="Lincoln")
        self.assertEqual(c.display(), "Lincoln, Abraham")

    def test_candidates_from_record(self) -> None:
        """Test candidate extraction from parsed DPLA record."""
        parsed = {
            "title": "Portrait of Abraham Lincoln (1809-1865)",
            "year": 1865,
            "description": ["Seated portrait of Abraham Lincoln."],
        }
        candidates = candidates_from_record(parsed)
        self.assertTrue(
            any(c.given == "Abraham" and c.surname == "Lincoln" for c in candidates)
        )

    def test_score_candidate_and_best_match(self) -> None:
        """Test candidate scoring against RecordQuery."""
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        parsed = {
            "title": "Portrait of Abraham Lincoln (1809-1865)",
            "year": 1865,
            "description": ["Seated portrait of Abraham Lincoln."],
        }
        res = best_match(query, parsed)
        self.assertTrue(res.score > 80.0)
        self.assertIn("%", match_text(res))


if __name__ == "__main__":
    unittest.main()
