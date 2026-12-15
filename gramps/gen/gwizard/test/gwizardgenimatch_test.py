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

"""Unit tests for Geni profile candidate matching."""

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
from gramps.gen.gwizard.gwizardgenimatch import (
    Candidate,
    best_match,
    candidates_from_record,
    extract_year_from_text,
    match_text,
    score_candidate,
)


# ------------------------------------------------------------
#
# TestGwGeniMatch
#
# ------------------------------------------------------------
class TestGwGeniMatch(unittest.TestCase):
    """Test suite for gwizardgenimatch candidate extraction and scoring."""

    def test_extract_year_from_text(self) -> None:
        """Test finding years."""
        self.assertEqual(extract_year_from_text("Born 1809 in Hodgenville."), 1809)
        self.assertIsNone(extract_year_from_text("Undated"))

    def test_candidate_display(self) -> None:
        """Test Candidate display formatting."""
        c = Candidate(given="Abraham", surname="Lincoln")
        self.assertEqual(c.display(), "Lincoln, Abraham")

    def test_candidates_from_record(self) -> None:
        """Test candidate extraction from parsed Geni profile."""
        parsed = {
            "first_name": "Mary",
            "middle_name": "Ann",
            "last_name": "Lincoln",
            "maiden_name": "Todd",
            "birth_year": 1818,
            "death_year": 1882,
            "birth_place": "Lexington, Kentucky",
        }
        candidates = candidates_from_record(parsed)
        self.assertEqual(len(candidates), 2)
        c_primary = candidates[0]
        self.assertEqual(c_primary.given, "Mary")
        self.assertEqual(c_primary.surname, "Lincoln")
        c_maiden = candidates[1]
        self.assertEqual(c_maiden.surname, "Todd")

    def test_score_candidate_and_best_match(self) -> None:
        """Test candidate scoring against RecordQuery."""
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        parsed = {
            "first_name": "Abraham",
            "last_name": "Lincoln",
            "birth_year": 1809,
            "death_year": 1865,
            "birth_place": "Hardin County, Kentucky",
        }
        res = best_match(query, parsed)
        self.assertEqual(res.score, 100.0)
        self.assertEqual(match_text(res), "100%")


if __name__ == "__main__":
    unittest.main()
