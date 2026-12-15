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


# ------------------------------------------------------------
#
# TestGwLocMatch
#
# ------------------------------------------------------------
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

    def test_evidence_read_next_to_name_only(self) -> None:
        """Dates elsewhere on the page are not the person's."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1840)
        parsed = {
            "year": 1890,
            "description": [
                "Mrs. Brown died yesterday, aged 81. John Smith was elected "
                "to the school board."
            ],
        }
        res = best_match(query, parsed)
        assert res.candidate is not None
        self.assertIsNone(res.candidate.death_year)
        self.assertIsNone(res.candidate.birth_year)

    def test_age_and_parents_next_to_name(self) -> None:
        """An age and parents printed with the name are scored."""
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1840,
            death_year=1912,
            father_first_name="William",
        )
        parsed = {
            "year": 1912,
            "description": [
                "The funeral of John Smith, aged 72, son of William and Ann "
                "Smith, will be held Friday."
            ],
        }
        res = best_match(query, parsed)
        assert res.candidate is not None
        self.assertEqual(res.candidate.birth_year, 1840)
        self.assertEqual(res.candidate.death_year, 1912)
        self.assertEqual(res.candidate.father_given, "William")
        self.assertGreaterEqual(res.score, 95.0)

    def test_longer_name_is_someone_else(self) -> None:
        """A name printed inside a longer name gives no match."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1840)
        for text in ("Henry John Smith was elected.", "John Smith Jennings, merchant."):
            res = best_match(query, {"year": 1890, "description": [text]})
            self.assertIsNone(res.candidate, text)

    def test_title_before_name_allowed(self) -> None:
        """A title such as Mayor or Dr. may stand before the name."""
        query = RecordQuery(given="John", surnames=["Smith"])
        res = best_match(
            query, {"year": 1890, "description": ["Mayor John Smith spoke."]}
        )
        assert res.candidate is not None
        self.assertFalse(res.candidate.unseen)

    def test_name_not_in_excerpt(self) -> None:
        """A page whose excerpt lacks the name scores below a seen mention."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1840)
        res = best_match(
            query, {"year": 1890, "description": ["6 PURPORTED LOVE AFFAIRS"]}
        )
        assert res.candidate is not None
        self.assertTrue(res.candidate.unseen)
        self.assertLessEqual(res.score, 80.0)
        self.assertIn("name not shown", match_text(res))

    def test_page_before_birth(self) -> None:
        """A page printed before the person was born is no match."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1840)
        res = best_match(
            query, {"year": 1830, "description": ["John Smith, merchant."]}
        )
        self.assertEqual(res.score, 0.0)

    def _wife_query(self) -> RecordQuery:
        """Return a married woman's query with her husband's name."""
        query = RecordQuery(
            given="Mary",
            surnames=["Jones", "Brown"],
            birth_year=1850,
            death_year=1920,
            gender="female",
        )
        query.spouses = [("John", "Brown")]
        return query

    def test_wife_named_by_husband(self) -> None:
        """ "Mrs. John Brown" is the wife, with her dates read next to it."""
        res = best_match(
            self._wife_query(),
            {
                "year": 1920,
                "description": [
                    "The funeral of Mrs. John Brown, aged 70, was held Monday."
                ],
            },
        )
        assert res.candidate is not None
        self.assertEqual(res.candidate.spouse_name, "John Brown")
        self.assertEqual(res.candidate.birth_year, 1850)
        self.assertEqual(res.candidate.death_year, 1920)
        self.assertEqual(res.score, 90.0)
        self.assertIn("as Mrs. John Brown", match_text(res))

    def test_widow_and_middle_initial(self) -> None:
        """ "widow of the late John Brown" and "Mrs. John R. Brown" count."""
        for text in (
            "Mrs. John R. Brown entertained the club.",
            "the widow of the late John Brown was present.",
        ):
            res = best_match(self._wife_query(), {"year": 1900, "description": [text]})
            assert res.candidate is not None, text
            self.assertEqual(res.candidate.spouse_name, "John Brown")

    def test_wife_pattern_not_for_longer_name_or_men(self) -> None:
        """ "Mrs. John Brown Smith" is someone else; men are not matched as wives."""
        res = best_match(
            self._wife_query(),
            {"year": 1900, "description": ["Mrs. John Brown Smith visited."]},
        )
        self.assertIsNone(res.candidate)
        man = RecordQuery(given="John", surnames=["Brown"], gender="male")
        man.spouses = [("Mary", "Jones")]
        res = best_match(
            man, {"year": 1900, "description": ["Mrs. Mary Jones called."]}
        )
        assert res.candidate is not None
        self.assertEqual(res.candidate.spouse_name, "")


if __name__ == "__main__":
    unittest.main()
