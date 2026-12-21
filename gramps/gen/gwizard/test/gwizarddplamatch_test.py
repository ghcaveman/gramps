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
    MatchResult,
    best_match,
    candidates_from_record,
    dominant_us_state,
    dpla_confidence,
    dpla_name_query,
    extract_us_states,
    extract_year_from_text,
    find_name_mentions,
    is_foreign_only,
    item_years,
    match_text,
    normalize_state,
    query_names,
    score_candidate,
    search_window,
)


# ------------------------------------------------------------
#
# TestGwDplaMatch
#
# ------------------------------------------------------------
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

    def test_surname_alone_is_not_a_candidate(self) -> None:
        """A shared surname, or the surname as a word, names nobody."""
        query = RecordQuery(given="Walter", surnames=["Green"], birth_year=1880)
        for title in (
            "Green River landscape",
            "Portrait of Edna Green",
            "walter green fields",
            "Greenfield, Walter",
        ):
            parsed = {"title": title, "year": 1910}
            cands = candidates_from_record(parsed, query=query)
            self.assertFalse(
                any(c.surname == "Green" and c.given == "Walter" for c in cands),
                title,
            )
            self.assertLess(best_match(query, parsed).score, 70.0, title)

    def test_name_inside_a_longer_name(self) -> None:
        """A name that is part of someone else's longer name is not found."""
        names = query_names(RecordQuery(given="Oswin", surnames=["Thackeray", "Quill"]))
        for text in (
            "Oswin Thackeray Pottery Lamps advertisement",
            "Bust portrait of Oswin Thackeray Ovington",
            "The works of Stewart Oswin Thackeray",
            "Brambleton, Oswin Thackeray; video recording",
            "Edna Thackeray, Oswin Pellew and others",
        ):
            self.assertEqual(find_name_mentions(text, names), [], text)
        for text in (
            "Portrait of Oswin Thackeray",
            "Miss Oswin Thackeray at the shore",
            "Oswin Thackeray Papers",
            "Oswin Thackeray Quill",
            "Thackeray, Oswin",
        ):
            self.assertTrue(find_name_mentions(text, names), text)

    def test_life_dates_after_a_nickname(self) -> None:
        """Life dates after a quoted nickname are still read."""
        names = query_names(RecordQuery(given="Lettie", surnames=["Brambleton"]))
        found = find_name_mentions('Brambleton, Lettie Ann "Lou", 1840-1904', names)
        self.assertEqual((found[0].birth_year, found[0].death_year), (1840, 1904))

    def test_record_dates_rule_out_the_person(self) -> None:
        """A namesake's life dates anywhere in the record reject it."""
        query = RecordQuery(
            given="Oswin", surnames=["Thackeray"], birth_year=1905, death_year=1992
        )
        parsed = {
            "title": "Oswin Thackeray of Selborne",
            "creators": ["Thackeray, Oswin, 1720-1793"],
            "year": 1907,
        }
        self.assertEqual(dpla_confidence(query, parsed, best_match(query, parsed)), 0)

    def test_creator_and_age(self) -> None:
        """Creators score lower; items from before age 10 are rejected."""
        query = RecordQuery(given="Oswin", surnames=["Thackeray"], birth_year=1880)
        subject = {"title": "Oswin Thackeray at the mill", "year": 1910}
        creator = {
            "title": "Mill notes",
            "creators": ["Thackeray, Oswin"],
            "year": 1910,
        }
        child = {"title": "Oswin Thackeray at the mill", "year": 1885}
        conf_subject = dpla_confidence(query, subject, best_match(query, subject))
        conf_creator = dpla_confidence(query, creator, best_match(query, creator))
        self.assertGreater(conf_subject, conf_creator)
        self.assertLess(conf_creator, 70.0)
        self.assertEqual(dpla_confidence(query, child, best_match(query, child)), 0)

    def test_common_name_alone_is_not_enough(self) -> None:
        """A common surname with only the name falls below the scan's 70%."""
        query = RecordQuery(given="Walter", surnames=["Green"], birth_year=1880)
        parsed = {"title": "Walter Green", "year": 1910}
        self.assertLess(dpla_confidence(query, parsed, best_match(query, parsed)), 70)

    def test_other_people_are_not_candidates(self) -> None:
        """With a person to match, other names in the record are ignored."""
        query = RecordQuery(given="Oswin", surnames=["Thackeray"])
        parsed = {"title": "Portrait of Edna Pellew", "year": 1910}
        self.assertEqual(candidates_from_record(parsed, query=query), [])
        self.assertTrue(candidates_from_record(parsed))

    def test_name_forms_found(self) -> None:
        """Given Surname, Given M. Surname, Surname, Given and capitals."""
        names = query_names(
            RecordQuery(given="Oswin", middle="Hale", surnames=["Thackeray"])
        )
        for text in (
            "Oswin Thackeray at the mill",
            "Oswin H. Thackeray house",
            "Oswin Hale Thackeray",
            "Thackeray, Oswin H.",
            "THACKERAY, OSWIN",
        ):
            self.assertTrue(find_name_mentions(text, names), text)

    def test_nickname_counts_as_given_name(self) -> None:
        """A quoted nickname in the tree finds the person under it."""
        query = RecordQuery(
            given="Lettie", middle='"Lou"', surnames=["Brambleton"], birth_year=1890
        )
        names = query_names(query)
        self.assertEqual(names.given, "Lettie")
        self.assertEqual(names.nicknames, ["Lou"])
        self.assertEqual(names.middle, [])
        found = find_name_mentions("Lou Brambleton with her class", names)
        self.assertEqual(found[0].given, "Lettie")

    def test_subject_heading_life_dates(self) -> None:
        """Life dates beside a name in a subject heading are compared."""
        query = RecordQuery(
            given="Oswin", surnames=["Thackeray"], birth_year=1851, death_year=1922
        )
        parsed = {
            "title": "Letters, 1880-1890",
            "subjects": ["Thackeray, Oswin (Oswin Hale), 1851-1922"],
            "year": 1880,
            "year_end": 1890,
        }
        result = best_match(query, parsed)
        self.assertTrue(result.compared_years)
        self.assertGreater(dpla_confidence(query, parsed, result), 95.0)

    def test_item_dates_are_not_life_dates(self) -> None:
        """A date range away from the name is not taken as birth and death."""
        query = RecordQuery(given="Oswin", surnames=["Thackeray"], birth_year=1851)
        parsed = {"title": "Oswin Thackeray photographs, 1890-1895", "year": 1890}
        result = best_match(query, parsed)
        self.assertIsNotNone(result.candidate)
        self.assertFalse(result.compared_years)

    def test_confidence_rejects_item_before_birth(self) -> None:
        """An item that ends before the person was born is not about them."""
        query = RecordQuery(given="Oswin", surnames=["Thackeray"], birth_year=1900)
        parsed = {"title": "Oswin Thackeray", "year": 1850, "year_end": 1860}
        self.assertEqual(dpla_confidence(query, parsed, best_match(query, parsed)), 0)

    def test_confidence_place_and_common_surname(self) -> None:
        """The item's state counts; a common surname needs more than a name."""
        query = RecordQuery(
            given="Walter",
            surnames=["Green"],
            birth_year=1880,
            death_year=1950,
            places=["Erie, Pennsylvania, United States"],
        )
        same = {"title": "Walter Green", "year": 1910, "state": ["Pennsylvania"]}
        other = {"title": "Walter Green", "year": 1910, "state": ["Oregon"]}
        unknown = {"title": "Walter Green", "year": 1910}
        conf_same = dpla_confidence(query, same, best_match(query, same))
        conf_other = dpla_confidence(query, other, best_match(query, other))
        conf_unknown = dpla_confidence(query, unknown, best_match(query, unknown))
        self.assertGreater(conf_same, conf_unknown)
        self.assertGreater(conf_unknown, conf_other)
        self.assertLess(conf_other, 70.0)

    def test_confidence_middle_initial_conflict(self) -> None:
        """A different middle initial counts against the match."""
        query = RecordQuery(
            given="Oswin", middle="Hale", surnames=["Thackeray"], birth_year=1851
        )
        same = {"title": "Oswin H. Thackeray", "year": 1880}
        other = {"title": "Oswin J. Thackeray", "year": 1880}
        self.assertGreater(
            dpla_confidence(query, same, best_match(query, same)),
            dpla_confidence(query, other, best_match(query, other)) + 20,
        )

    def test_confidence_without_candidate(self) -> None:
        """No recognized name has no confidence."""
        query = RecordQuery(given="Oswin", surnames=["Thackeray"])
        self.assertEqual(dpla_confidence(query, {}, MatchResult()), 0.0)

    def test_item_years(self) -> None:
        """Item spans come from the year, end year and date text."""
        self.assertEqual(item_years({"year": 1890, "year_end": 1905}), (1890, 1905))
        self.assertEqual(item_years({"date_str": "circa 1900-1910"}), (1900, 1910))
        self.assertIsNone(item_years({}))

    def test_us_states(self) -> None:
        """The rightmost state of a place counts; trailing states too."""
        self.assertEqual(
            extract_us_states(
                [
                    "Maine, Cook, Illinois, United States",
                    "Bangor Maine",
                    "Erie PA",
                    "Erie, Pa",
                    "Lake in the Hills",
                ]
            ),
            ["Pennsylvania", "Illinois", "Maine"],
        )
        self.assertEqual(
            dominant_us_state(["Erie, PA", "Erie, PA", "Salem, Oregon"]),
            "Pennsylvania",
        )
        self.assertEqual(dominant_us_state(["Erie, PA", "Salem, Oregon"]), "")

    def test_normalize_state(self) -> None:
        """Abbreviations and any case become DPLA's full state name."""
        for text in ("PA", "Pa.", "pa", "pennsylvania", " Pennsylvania "):
            self.assertEqual(normalize_state(text), "Pennsylvania")
        self.assertEqual(normalize_state("Lower Saxony"), "Lower Saxony")
        self.assertEqual(normalize_state(""), "")

    def test_is_foreign_only(self) -> None:
        """People with only places outside the U.S. are recognized."""
        self.assertTrue(is_foreign_only(["Genova", "Borgo (AL)", "Lyon, France"]))
        self.assertFalse(is_foreign_only(["Genova", "Erie, Pennsylvania"]))
        self.assertFalse(is_foreign_only(["Same Place"]))
        self.assertFalse(is_foreign_only([]))

    def test_dpla_name_query(self) -> None:
        """All name forms are joined into one OR search."""
        names = query_names(
            RecordQuery(
                given="Lettie",
                middle='Ann "Lou"',
                surnames=["Brambleton", "Quill"],
            )
        )
        text = dpla_name_query(names)
        for phrase in (
            '"Lettie Brambleton"',
            '"Brambleton, Lettie"',
            '"Lettie A Brambleton"',
            '"Lou Brambleton"',
            '"Lettie Quill"',
        ):
            self.assertIn(phrase, text)
        self.assertEqual(text.count(" OR "), 7)
        self.assertEqual(dpla_name_query(query_names(RecordQuery(given="Lettie"))), "")

    def test_dpla_name_query_length(self) -> None:
        """A long set of names stays within DPLA's 200-character limit."""
        names = query_names(
            RecordQuery(
                given="Wilhelmina",
                middle='Alexandrina Josephine "Mina"',
                surnames=["Featherstonehaugh", "Brambleton-Quillfeather", "Ashcombe"],
            )
        )
        text = dpla_name_query(names)
        self.assertLessEqual(len(text), 200)
        self.assertTrue(text.startswith('"Wilhelmina Featherstonehaugh"'))
        self.assertTrue(text.endswith('"'))

    def test_search_window_odd_estimates(self) -> None:
        """Estimates far off still give four-digit years, or no search."""
        window = search_window(RecordQuery(estimated_birth_year=900))
        assert window is not None
        self.assertGreaterEqual(window[0], 1000)
        self.assertGreaterEqual(window[1], window[0])
        self.assertIsNone(search_window(RecordQuery(estimated_birth_year=2400)))

    def test_search_window(self) -> None:
        """Birth to some years after death, or a lifespan after birth."""
        self.assertEqual(
            search_window(RecordQuery(birth_year=1850, death_year=1900)), (1850, 1930)
        )
        self.assertEqual(search_window(RecordQuery(birth_year=1800)), (1800, 1895))
        self.assertEqual(
            search_window(RecordQuery(estimated_birth_year=1800)), (1790, 1895)
        )
        self.assertIsNone(search_window(RecordQuery(given="Lettie")))

    def test_other_first_names_are_nicknames(self) -> None:
        """The person's other first names are searched and matched."""
        query = RecordQuery(given="Margaret", surnames=["Brown"], birth_year=1895)
        if not hasattr(query, "other_givens"):
            self.skipTest("needs a GWizard File Merge with other_givens")
        query.other_givens = ["Peggy", "Meg", "Daisy"]
        names = query_names(query)
        self.assertEqual(names.nicknames, ["Peggy", "Meg", "Daisy"])
        text = dpla_name_query(names)
        self.assertIn('"Peggy Brown"', text)
        self.assertNotIn('"Daisy Brown"', text)
        best = best_match(query, {"title": "Portrait of Peggy Brown"})
        assert best.candidate is not None
        self.assertEqual(best.score, 100.0)


if __name__ == "__main__":
    unittest.main()
