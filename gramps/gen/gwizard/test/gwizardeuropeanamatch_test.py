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

"""Unit tests for Europeana record candidate matching."""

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
from gramps.gen.gwizard.gwizardeuropeanamatch import (
    OTHER_GIVEN_CAP,
    SURNAME_ONLY_CAP,
    Candidate,
    best_match,
    candidates_from_record,
    european_towns,
    extract_year_from_text,
    given_name_forms,
    match_reasons,
    match_text,
    record_candidate,
    same_given_name,
    score_candidate,
)


# ------------------------------------------------------------
#
# TestGwEuropeanaMatch
#
# ------------------------------------------------------------
class TestGwEuropeanaMatch(unittest.TestCase):
    """Test suite for gwizardeuropeanamatch candidate extraction and scoring."""

    def test_extract_year_from_text(self) -> None:
        """Test finding years."""
        self.assertEqual(extract_year_from_text("Created in 1750 in Paris."), 1750)
        self.assertIsNone(extract_year_from_text("Undated item"))

    def test_candidate_display(self) -> None:
        """Test Candidate display formatting."""
        c = Candidate(given="Johann", middle="Sebastian", surname="Bach")
        self.assertEqual(c.display(), "Bach, Johann Sebastian")

    def test_candidates_from_record(self) -> None:
        """Test candidate extraction from parsed Europeana record."""
        parsed = {
            "title": "Portrait of Johann Sebastian Bach (1685-1750)",
            "year": 1750,
            "description": ["Painting of Johann Sebastian Bach."],
        }
        candidates = candidates_from_record(parsed)
        self.assertTrue(
            any(c.given == "Johann" and c.surname == "Bach" for c in candidates)
        )

    def test_score_candidate_and_best_match(self) -> None:
        """Test candidate scoring against RecordQuery."""
        query = RecordQuery(
            given="Johann",
            middle="Sebastian",
            surnames=["Bach"],
            birth_year=1685,
            death_year=1750,
        )
        parsed = {
            "title": "Portrait of Johann Sebastian Bach (1685-1750)",
            "year": 1750,
            "description": ["Painting of Johann Sebastian Bach."],
        }
        res = best_match(query, parsed)
        self.assertTrue(res.score > 80.0)
        self.assertIn("%", match_text(res))


def _luigi() -> RecordQuery:
    """Return an invented Italian-born person to match records against."""
    return RecordQuery(
        given="Luigi",
        surnames=["Rossi"],
        birth_year=1880,
        death_year=1950,
        gender="male",
        places=["Camogli (GE)", "Boston, Massachusetts, USA"],
    )


# ------------------------------------------------------------
#
# TestGwEuropeanaMatchingRules
#
# ------------------------------------------------------------
class TestGwEuropeanaMatchingRules(unittest.TestCase):
    """Matching rules for European catalogue records."""

    def test_other_person_with_same_surname_scores_low(self) -> None:
        """'Angelo Rossi' is not taken as 'Luigi Rossi'."""
        res = best_match(_luigi(), {"title": "Ritratto di Angelo Rossi", "year": 1915})
        self.assertIsNotNone(res.candidate)
        assert res.candidate is not None
        self.assertEqual(res.candidate.given, "Angelo")
        self.assertLess(res.score, 50.0)

    def test_surname_only_is_capped(self) -> None:
        """A record naming only the family scores at most SURNAME_ONLY_CAP."""
        res = best_match(_luigi(), {"title": "Fratelli Rossi, cantiere", "year": 1905})
        self.assertLessEqual(res.score, SURNAME_ONLY_CAP)
        self.assertIn("surname only", match_text(res))

    def test_surname_as_ordinary_word(self) -> None:
        """'Fontana di Trevi' and 'la fontana' do not name the Fontana family."""
        query = RecordQuery(given="Luigi", surnames=["Fontana"], birth_year=1880)
        for title in ("Fontana di Trevi", "Disegno della fontana del paese"):
            res = best_match(query, {"title": title, "year": 1905})
            self.assertIsNone(res.candidate, title)

    def test_surname_of_someone_else(self) -> None:
        """A record about another Fontana is not a surname-only match."""
        query = RecordQuery(given="Luigi", surnames=["Fontana"], birth_year=1880)
        for record in (
            {
                "title": "Veduta del porto",
                "description": ["lit. Fontana, 1905"],
                "creators": ["Fontana, Giuseppe"],
            },
            {"title": "Veduta del porto / G. Fontana", "year": 1905},
        ):
            res = best_match(query, record)
            self.assertNotIn("surname only", match_text(res), record)
            self.assertLessEqual(res.score, OTHER_GIVEN_CAP, record)
        res = best_match(query, {"title": "Veduta del porto / L. Fontana"})
        self.assertIn("surname only", match_text(res))

    def test_printer_and_town_are_not_the_person(self) -> None:
        """'lit. Fontana' is a firm and 'Fontana, Genova' names no Genova."""
        query = RecordQuery(
            given="Luigi", surnames=["Fontana"], places=["Genova, Italia"]
        )
        for text in ("Genova : lit. Fontana", "Tipografia Fontana"):
            res = best_match(query, {"title": "Veduta", "description": [text]})
            self.assertIsNone(res.candidate, text)
        res = best_match(
            query, {"title": "Veduta.", "description": ["Fontana, Genova"]}
        )
        self.assertIn("surname only", match_text(res))

    def test_catalogue_order_and_italian_titles(self) -> None:
        """'Rossi, Luigi' and 'Ritratto di Luigi Rossi' are the person."""
        for title in (
            "Rossi, Luigi - fotografia",
            "ROSSI Luigi",
            "Ritratto di Luigi Rossi",
        ):
            res = best_match(_luigi(), {"title": title, "year": 1910})
            self.assertGreaterEqual(res.score, 90.0, title)

    def test_name_in_another_language(self) -> None:
        """'Louis Rossi' counts as 'Luigi Rossi'."""
        res = best_match(_luigi(), {"title": "Lettre de Louis Rossi", "year": 1912})
        self.assertGreaterEqual(res.score, 90.0)
        self.assertIn("Louis is the same name", match_reasons(res))

    def test_double_name_abbreviation(self) -> None:
        """'Giobatta' is the traditional short form of 'Giovanni Battista'."""
        query = RecordQuery(given="Giovanni", middle="Battista", surnames=["Rossi"])
        res = best_match(query, {"title": "Rossi Giobatta, capitano", "year": 1890})
        self.assertGreaterEqual(res.score, 90.0)
        assert res.candidate is not None
        rec = record_candidate(res.candidate, query)
        self.assertEqual((rec.given, rec.middle), ("Giovanni", "Battista"))

    def test_record_before_birth_is_marked_down(self) -> None:
        """A record dated decades before the person's birth is not theirs."""
        res = best_match(_luigi(), {"title": "Luigi Rossi", "year": 1820})
        self.assertLess(res.score, 50.0)
        self.assertIn("before birth", match_reasons(res))

    def test_home_town_adds_to_the_score(self) -> None:
        """A record naming the person's European town scores higher."""
        query = _luigi()
        query.birth_year = None
        query.death_year = None
        other = {"title": "Famiglia Rossi", "year": 1910}
        plain = best_match(query, other).score
        with_town = best_match(query, dict(other, description=["Camogli"]))
        self.assertGreater(with_town.score, plain)
        self.assertEqual(with_town.place, "Camogli")
        self.assertIn("Camogli", match_text(with_town))

    def test_creator_written_surname_first(self) -> None:
        """A creator 'Rossi, Luigi, 1880-1950' is Luigi Rossi with his dates."""
        cands = candidates_from_record(
            {"title": "Veduta del porto", "creators": ["Rossi, Luigi, 1880-1950"]}
        )
        creator = [c for c in cands if c.role == "creator"][0]
        self.assertEqual((creator.given, creator.surname), ("Luigi", "Rossi"))
        self.assertEqual((creator.birth_year, creator.death_year), (1880, 1950))

    def test_name_forms(self) -> None:
        """Given names are known in several languages."""
        self.assertEqual(given_name_forms("Luigi")[0], "Luigi")
        self.assertIn("Louis", given_name_forms("Luigi"))
        self.assertIn("Giobatta", given_name_forms("Giovanni", "Battista"))
        self.assertTrue(same_given_name("Giuseppe", "Joseph"))
        self.assertTrue(same_given_name("Stéphane", "stefano"))
        self.assertFalse(same_given_name("Luigi", "Mario"))
        self.assertEqual(given_name_forms(""), [])

    def test_european_towns(self) -> None:
        """Towns are read from the usual ways European places are written."""
        towns = european_towns(
            [
                "Camogli (GE)",
                "Genova Nervi, Cappella Verdi",
                "Lyon, Rhône, France",
                "Italy",
                "Boston, Massachusetts, USA",
            ]
        )
        self.assertEqual(towns, ["Camogli", "Genova Nervi", "Genova", "Nervi", "Lyon"])

    def test_score_candidate_with_record(self) -> None:
        """score_candidate takes the record into account when given one."""
        cand = Candidate(given="Luigi", surname="Rossi")
        alone, _compared = score_candidate(_luigi(), cand)
        older, _compared = score_candidate(_luigi(), cand, {"title": "x", "year": 1800})
        self.assertGreater(alone, older)

    def test_giuseppa_is_a_known_form(self) -> None:
        """Giuseppa is in the same group as Giuseppina and Josefa."""
        self.assertTrue(same_given_name("Giuseppa", "Josefa"))
        self.assertTrue(same_given_name("Giuseppina", "Giuseppa"))
        self.assertIn("Josephine", given_name_forms("Giuseppa")[:4])


if __name__ == "__main__":
    unittest.main()
