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

"""Unit tests for Internet Archive record candidate matching."""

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
from gramps.gen.gwizard.gwizardiamatch import (
    Candidate,
    best_match,
    candidates_from_record,
    extract_year_from_text,
    match_text,
    score_candidate,
)


# ------------------------------------------------------------
#
# TestGwIaMatch
#
# ------------------------------------------------------------
class TestGwIaMatch(unittest.TestCase):
    """Test suite for gwizardiamatch candidate extraction and scoring."""

    def test_extract_year_from_text(self) -> None:
        """Test finding 4-digit years."""
        self.assertEqual(
            extract_year_from_text("Published in 1908 by the society."), 1908
        )
        self.assertIsNone(extract_year_from_text("Undated book"))

    def test_candidate_display(self) -> None:
        """Test Candidate display formatting."""
        c = Candidate(given="Samuel", surname="Lincoln")
        self.assertEqual(c.display(), "Lincoln, Samuel")

    def test_candidates_from_genealogy_title(self) -> None:
        """Test candidate extraction from book titles."""
        parsed = {
            "title": "Genealogy of the Lincoln family : an account of the descendants of Samuel Lincoln (1637-1920)",
            "year": 1920,
            "description": ["Descendants of Samuel Lincoln of Hingham."],
        }
        candidates = candidates_from_record(parsed)
        self.assertTrue(
            any(c.given == "Samuel" and c.surname == "Lincoln" for c in candidates)
        )
        # 1637-1920 spans a family, not a life, so it gives no years.
        headline = [c for c in candidates if c.given == "Samuel"][0]
        self.assertIsNone(headline.birth_year)
        self.assertIsNone(headline.death_year)

    def test_score_candidate_and_best_match(self) -> None:
        """Test candidate scoring against RecordQuery."""
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        parsed = {
            "title": "Life and Works of Abraham Lincoln (1809-1865)",
            "year": 1907,
            "description": ["Biography of Abraham Lincoln."],
        }
        res = best_match(query, parsed)
        self.assertTrue(res.score > 80.0)
        self.assertIn("%", match_text(res))

    def test_surname_only_item_scored_as_lead(self) -> None:
        """A family history naming only the surname is not a 100% match."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1820)
        parsed = {
            "title": "The Smith family genealogy",
            "year": 1905,
            "description": [],
        }
        res = best_match(query, parsed)
        assert res.candidate is not None
        self.assertTrue(res.candidate.surname_only)
        self.assertLessEqual(res.score, 60.0)
        self.assertIn("surname only", match_text(res))

    def test_name_match_does_not_borrow_tree_years(self) -> None:
        """Years count only when the item itself gives them."""
        query = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1820, death_year=1890
        )
        parsed = {"title": "Memoir of John Smith", "year": 1895, "description": []}
        res = best_match(query, parsed)
        self.assertFalse(res.compared_years)
        self.assertIn("name only", match_text(res))

    def test_named_item_beats_surname_only_item(self) -> None:
        """An item naming the person scores above one naming only the family."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1820)
        named = best_match(
            query,
            {"title": "Memoir of John Smith (1820-1890)", "description": []},
        )
        family = best_match(
            query, {"title": "The Smith family genealogy", "description": []}
        )
        self.assertGreater(named.score, family.score)

    def test_wrong_years_not_hidden_by_surname_lead(self) -> None:
        """A named person with conflicting years keeps their low score."""
        query = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1820, death_year=1890
        )
        res = best_match(
            query, {"title": "Memoir of John Smith (1760-1830)", "description": []}
        )
        assert res.candidate is not None
        self.assertFalse(res.candidate.surname_only)
        self.assertLess(res.score, 50.0)

    def test_snippet_with_dates_and_parents(self) -> None:
        """A passage's own dates and parents decide the score."""
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1837,
            father_first_name="William",
        )
        parsed = {
            "title": "The Smith family record",
            "snippets": ["{{{John Smith}}}, son of William and Ann, b. Aug. 30, 1837"],
        }
        res = best_match(query, parsed)
        assert res.candidate is not None
        self.assertEqual(res.candidate.birth_year, 1837)
        self.assertEqual(res.candidate.father_given, "William")
        self.assertEqual(res.candidate.mother_given, "Ann")
        self.assertGreaterEqual(res.score, 95.0)
        self.assertNotIn("name only", match_text(res))

    def test_snippet_wrong_parents_lower_score(self) -> None:
        """Different parents in the passage pull the score down."""
        query = RecordQuery(
            given="John", surnames=["Smith"], father_first_name="William"
        )
        parsed = {"snippets": ["{{{John Smith}}}, son of Robert and Ann"]}
        self.assertLess(best_match(query, parsed).score, 80.0)

    def test_snippet_longer_name_rejected(self) -> None:
        """A name inside a longer name is someone else."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1855)
        for text in (
            "Henry {{{John Smith}}}; born 1837",
            "{{{John Smith}}} Jennings Jr.",
            "1541 Robert {{{Smith John}}} parish",
        ):
            res = best_match(query, {"snippets": [text]})
            self.assertIsNone(res.candidate, text)

    def test_snippet_surname_first_index_entry(self) -> None:
        """An index entry "Smith, John" is read surname first."""
        query = RecordQuery(given="John", surnames=["Smith"])
        res = best_match(query, {"snippets": ["Beam, Ann; {{{Smith, John}}}; Wolf"]})
        assert res.candidate is not None
        self.assertEqual(
            (res.candidate.given, res.candidate.surname), ("John", "Smith")
        )

    def test_snippet_other_era(self) -> None:
        """A passage dated long before the birth is a namesake."""
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1855)
        res = best_match(
            query, {"snippets": ["Constable, {{{John Smith}}}. March 26 1676."]}
        )
        assert res.candidate is not None
        self.assertTrue(res.candidate.era_conflict)
        self.assertLess(res.score, 50.0)

    def test_daughter_abbreviation_not_death(self) -> None:
        """'d. of' means daughter of, not died."""
        query = RecordQuery(given="Mary", surnames=["Smith"], birth_year=1840)
        res = best_match(
            query, {"snippets": ["{{{Mary Smith}}}, d. of John and Ann, b. 1840"]}
        )
        assert res.candidate is not None
        self.assertIsNone(res.candidate.death_year)
        self.assertEqual(res.candidate.birth_year, 1840)

    @staticmethod
    def _wife() -> RecordQuery:
        """Return a married woman's query with her husband's name."""
        query = RecordQuery(
            given="Mary", surnames=["Jones", "Brown"], birth_year=1850, gender="female"
        )
        query.spouses = [("John", "Brown")]
        return query

    def test_spouse_next_to_name_confirms(self) -> None:
        """The right spouse in the passage scores above a different one."""
        right = best_match(
            self._wife(), {"snippets": ["{{{Mary Jones}}}, b. 1850; m. John Brown"]}
        )
        wrong = best_match(
            self._wife(), {"snippets": ["{{{Mary Jones}}}, b. 1850; m. Peter Gray"]}
        )
        assert right.candidate is not None
        self.assertEqual(right.candidate.spouse_surname, "Brown")
        self.assertGreater(right.score, wrong.score)
        man = RecordQuery(given="John", surnames=["Brown"], birth_year=1848)
        man.spouses = [("Mary", "Jones")]
        res = best_match(
            man, {"snippets": ["{{{John Brown}}}, b. 1848, married Mary Jones"]}
        )
        assert res.candidate is not None
        self.assertEqual(res.candidate.spouse_given, "Mary")

    def test_wife_named_by_husband(self) -> None:
        """ "Mrs. John Brown" and "widow of John Brown" are the wife."""
        for text in (
            "Present were {{{Mrs. John Brown}}}, b. 1850, and others",
            "the widow of {{{John Brown}}} was present",
        ):
            res = best_match(self._wife(), {"snippets": [text]})
            assert res.candidate is not None, text
            self.assertEqual(res.candidate.spouse_name, "John Brown")
            self.assertIn("as Mrs. John Brown", match_text(res))
        alone = best_match(
            self._wife(), {"snippets": ["{{{John Brown}}} sold his farm"]}
        )
        self.assertLess(alone.score, 50.0)
        longer = best_match(
            self._wife(), {"snippets": ["{{{Mrs. John Brown}}} Smith visited"]}
        )
        self.assertIsNone(longer.candidate)


if __name__ == "__main__":
    unittest.main()
