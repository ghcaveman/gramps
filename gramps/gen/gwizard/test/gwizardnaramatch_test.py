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

"""
Unit tests for finding and scoring the people NARA records name
(gwizardnaramatch.py). The titles are real NARA catalog titles.
"""

# ------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------
import unittest

# ------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------
from ..gwizardnaramatch import (
    Candidate,
    MatchQuery,
    best_match,
    birth_year_from_age,
    candidates_from_record,
    census_place,
    census_place_match,
    in_name_range,
    jaro_winkler,
    match_text,
    name_range,
    name_similarity,
    only_in_page_text,
    prefix_index,
    score_candidate,
    sounds_alike,
    title_birth_year,
    without_birth_years,
)


def _names(title: str, note: str = "") -> list[str]:
    """Return the display names found in a title and description."""
    return [
        c.display()
        for c in candidates_from_record({"title": title, "scope_note": note})
    ]


# ------------------------------------------------------------
#
# TestSimilarity
#
# ------------------------------------------------------------
class TestSimilarity(unittest.TestCase):
    """Test the name similarity measures."""

    def test_jaro_winkler_known_values(self) -> None:
        """Verify the textbook Jaro-Winkler examples."""
        self.assertAlmostEqual(jaro_winkler("MARTHA", "MARHTA"), 0.9611, places=4)
        self.assertAlmostEqual(jaro_winkler("DWAYNE", "DUANE"), 0.84, places=4)
        self.assertAlmostEqual(jaro_winkler("DIXON", "DICKSONX"), 0.8133, places=4)
        self.assertEqual(jaro_winkler("smith", "SMITH"), 1.0)
        self.assertEqual(jaro_winkler("", "smith"), 0.0)
        self.assertEqual(jaro_winkler("abc", "xyz"), 0.0)

    def test_sound_alike_bonus(self) -> None:
        """Verify sound-alike names get the bonus, capped at 1.0."""
        self.assertTrue(sounds_alike("Schmidt", "Smith"))
        self.assertFalse(sounds_alike("Smith", "Jones"))
        self.assertGreater(
            name_similarity("Smyth", "Smith"), jaro_winkler("Smyth", "Smith")
        )
        self.assertEqual(name_similarity("Mac donald", "MacDonald"), 1.0)


# ------------------------------------------------------------
#
# TestCandidates
#
# ------------------------------------------------------------
class TestCandidates(unittest.TestCase):
    """Test finding names in real NARA titles and descriptions."""

    def test_pension_file_titles(self) -> None:
        """Verify the widow and the soldier are both found."""
        names = candidates_from_record(
            {
                "title": "Approved Pension Application File for Mary Kreizer Smith, "
                "Widow of John A Smith, Company B, 4th Maryland Infantry Regiment "
                "(Application No. WC47795)"
            }
        )
        self.assertEqual(
            [c.display() for c in names], ["Smith, Mary Kreizer", "Smith, John A"]
        )
        self.assertEqual([c.role for c in names], ["subject", "widow"])

    def test_alien_case_file_titles(self) -> None:
        """Verify "Alien Case File (A-File) for Mary Smith" names the person."""
        title = "Alien Case File (A-File) for Mary Smith"
        self.assertEqual(_names(title), ["Smith, Mary"])
        self.assertEqual(_names("Alien Case File for Mary Smith"), ["Smith, Mary"])
        query = MatchQuery(given="Mary", surnames=["Smith"])
        result = best_match(query, {"title": title})
        self.assertEqual(match_text(result), "100% (name only)")

    def test_index_and_related_titles(self) -> None:
        """Verify the common title shapes."""
        self.assertEqual(
            _names("MacDonald, Lyman Angus - 1942"), ["MacDonald, Lyman Angus"]
        )
        self.assertEqual(
            _names("Vanderhoff, John - State: Tennessee - Year: 1865"),
            ["Vanderhoff, John"],
        )
        self.assertEqual(
            _names("Records related to Jacob Vanderhoff"), ["Vanderhoff, Jacob"]
        )
        self.assertEqual(
            _names("Photograph of Arthur E. Vanderhoff"), ["Vanderhoff, Arthur E"]
        )
        self.assertEqual(
            _names("[Connecticut] Hine, Lewis - 27th Infantry, Company C"),
            ["Hine, Lewis"],
        )
        self.assertEqual(
            _names("Petition for Naturalization of Daniel John Mac donald"),
            ["Mac donald, Daniel John"],
        )

    def test_index_card_with_birth_year(self) -> None:
        """Verify capitalised index titles and the description's birth year."""
        found = candidates_from_record(
            {
                "title": "MacDONALD Angus Daniel",
                "scope_note": "Birth Year: 1915 Spouse: [Blank]",
            }
        )
        self.assertEqual(found[0].display(), "MacDONALD, Angus Daniel")
        self.assertEqual(found[0].birth_year, 1915)

    def test_description_full_names(self) -> None:
        """Verify "Full Name:" entries in a description are found."""
        self.assertIn(
            "MacDonald, Angus",
            _names(
                "Pension File Number 1590419",
                "The following names are included on this card: Full Name: MacDonald, "
                "Angus; Conflict: Civil War",
            ),
        )

    def test_titles_without_people(self) -> None:
        """Verify titles that name no person give no candidates."""
        self.assertEqual(_names("Tennessee SP Vanderhoff Tavern"), [])
        self.assertEqual(_names("Von Steuben (SSBN-632) - December 1978"), [])

    def test_draft_register_titles_name_nobody(self) -> None:
        """Verify "State, 8th Congressional District, Class ..." is no name."""
        self.assertEqual(
            _names("Ohio, 8th Congressional District, Class No. 1, L-Z (Vol. 2 of 3)"),
            [],
        )
        self.assertEqual(
            _names("New York, 13th Congressional District, Class No. 2"), []
        )
        self.assertEqual(_names("Smith, John - 1942"), ["Smith, John"])

    def test_given_names_end_at_the_next_comma(self) -> None:
        """Verify ", Year: 1942" after the given names is not a middle name."""
        self.assertEqual(_names("Smith, Mary Ann, Year: 1942"), ["Smith, Mary Ann"])
        self.assertEqual(_names("Smith, Mary Ann, Year: [BLANK]"), ["Smith, Mary Ann"])

    def test_phrases_that_are_not_names(self) -> None:
        """Verify words after "Application for" must look like a name."""
        self.assertEqual(
            _names(
                "10467, John William Smith, Application for Enrollment with the "
                "California Indians"
            ),
            [],
        )
        self.assertEqual(
            _names("Approved Pension Application File for Mary Ann Smith"),
            ["Smith, Mary Ann"],
        )

    def test_age_and_year_give_a_birth_year(self) -> None:
        """Verify "Age 32, Year: 1865" titles give a birth year of 1833."""
        found = candidates_from_record(
            {"title": "Smith, John - Age 32, Year: 1865 - First Cavalry"}
        )
        self.assertEqual(found[0].display(), "Smith, John")
        self.assertEqual(found[0].birth_year, 1833)
        self.assertIsNone(
            birth_year_from_age("Smith, John - Age [Blank], Year: [Blank] - Roll")
        )
        self.assertIsNone(birth_year_from_age("Smith, John - Year: 1865"))

    def test_index_card_ranges(self) -> None:
        """Verify "Smith, Ann - Smithers, Paul (2 of 3)" is a range, not a person."""
        title = "Smith, Ann - Smithers, Paul S. (2 of 3)"
        self.assertEqual(_names(title), [])
        inside = MatchQuery(given="Mary", surnames=["Smith"], birth_year=1845)
        before = MatchQuery(given="Aaron", surnames=["Smith"])
        after = MatchQuery(given="Mary", surnames=["Smythe"])
        self.assertTrue(in_name_range(inside, title))
        self.assertFalse(in_name_range(before, title))
        self.assertFalse(in_name_range(after, title))
        result = best_match(inside, {"title": title})
        self.assertEqual(match_text(result), "in range")
        self.assertEqual(result.score, 50.0)
        assert result.candidate is not None
        self.assertEqual(result.candidate.display(), "Smith, Ann ... Smithers, Paul S")
        self.assertEqual(
            match_text(best_match(before, {"title": title})), "not in range"
        )
        # A married surname counts too.
        married = MatchQuery(given="Mary", surnames=["Jones", "Smith"])
        self.assertTrue(in_name_range(married, title))
        # Not ranges: a name and a place, a name and a regiment.
        self.assertIsNone(name_range("Smith, Mary - New York - 1848 - File No. W271"))
        self.assertIsNone(name_range("Smith, John - 27th Infantry, Company C"))

    def test_surname_index_volumes(self) -> None:
        """Verify "Surnames starting with Smi" volumes are ranges of surnames."""
        smith = MatchQuery(given="Mary", surnames=["Smith"])
        self.assertEqual(prefix_index("Surnames starting with Smi"), "Smi")
        self.assertEqual(prefix_index("Smith, Mary - 1942"), "")
        self.assertEqual(_names("Surnames starting with Smi"), [])
        inside = best_match(smith, {"title": "Surnames starting with Smi"})
        self.assertEqual(match_text(inside), "in range")
        self.assertEqual(inside.score, 50.0)
        assert inside.candidate is not None
        self.assertEqual(inside.candidate.display(), "Smi...")
        outside = best_match(smith, {"title": "Surnames starting with McKi"})
        self.assertEqual(match_text(outside), "not in range")
        self.assertEqual(outside.score, 0.0)
        # A married surname counts too.
        married = MatchQuery(given="Mary", surnames=["Jones", "McKinley"])
        self.assertEqual(
            match_text(best_match(married, {"title": "Surnames starting with McKi"})),
            "in range",
        )

    def test_ranges_starting_with_a_bare_surname(self) -> None:
        """Verify "Smith - Smith, G. (1 of 3)" is a range of Smiths up to G."""
        title = "Smith - Smith, G. (1 of 3)"
        self.assertIsNotNone(name_range(title))
        self.assertEqual(_names(title), [])
        mary = MatchQuery(given="Annie", surnames=["Smith"])
        result = best_match(mary, {"title": title})
        self.assertEqual(match_text(result), "in range")
        assert result.candidate is not None
        self.assertEqual(result.candidate.display(), "Smith ... Smith, G")
        henry = MatchQuery(given="Henry", surnames=["Smith"])
        self.assertEqual(
            match_text(best_match(henry, {"title": title})), "not in range"
        )
        # A place after a name, or before one, is not a range.
        self.assertIsNone(name_range("Smith, John - Tennessee"))
        self.assertIsNone(name_range("Ohio - Smith, John"))
        self.assertIsNone(name_range("Smith, Anna - Hungary"))

    def test_titles_starting_with_a_year(self) -> None:
        """Verify "1862 - Smith, John H - File No. N503" names John H Smith."""
        self.assertEqual(
            _names("1862 - Smith, John H - File No. N503"), ["Smith, John H"]
        )

    def test_dependents_pension_titles(self) -> None:
        """Verify a dependents' pension file names the soldier."""
        found = candidates_from_record(
            {
                "title": "Approved Pension Application File for Dependents of "
                "John Henry Smith, Company A, 1st Infantry"
            }
        )
        self.assertEqual([c.display() for c in found], ["Smith, John Henry"])
        self.assertEqual(found[0].role, "dependents")

    def test_court_indexes_are_not_people(self) -> None:
        """Verify "Springfield, IL Civil Dockets, Index A-Z" names nobody."""
        self.assertEqual(_names("Springfield, IL Civil Dockets, Index A-Z"), [])

    def test_no_match_shows_a_dash(self) -> None:
        """Verify a named person who does not match at all shows "-"."""
        query = MatchQuery(given="Annie", surnames=["Smith"])
        result = best_match(
            query, {"title": "Petition for Naturalization of Margaret Jones"}
        )
        self.assertEqual(result.score, 0.0)
        self.assertEqual(match_text(result), "-")

    def test_court_case_titles(self) -> None:
        """Verify "U.S. v. Smith, Mary" names the defendant."""
        self.assertEqual(_names("U.S. v. Smith, Mary"), ["Smith, Mary"])
        self.assertEqual(
            _names("United States vs. John Henry Smith"), ["Smith, John Henry"]
        )
        self.assertEqual(_names("U.S. v. Smith, Mary et al."), ["Smith, Mary"])
        found = candidates_from_record({"title": "U.S. v. Smith, Mary"})
        self.assertEqual(found[0].role, "defendant")

    def test_nicknames_and_notes_after_given_names(self) -> None:
        """Verify "Smith, Mary (Polly); YOB 1901; #11151" is Mary Smith, born 1901."""
        found = candidates_from_record(
            {"title": "Smith, Mary (Polly); YOB 1901; #11151"}
        )
        self.assertEqual([c.display() for c in found], ["Smith, Mary"])
        self.assertEqual(found[0].birth_year, 1901)

    def test_born_and_naturalized_titles(self) -> None:
        """Verify "Born: 1904, Naturalized: 1953" gives the birth year only."""
        title = "SMITH, MARY - Born: 1904, Naturalized: 1953"
        found = candidates_from_record({"title": title})
        self.assertEqual([c.display() for c in found], ["SMITH, MARY"])
        self.assertEqual(found[0].birth_year, 1904)
        self.assertEqual(title_birth_year(title), 1904)
        self.assertIsNone(title_birth_year("Smith, Mary - Born: [BLANK]"))
        self.assertNotIn("1904", without_birth_years(title))
        self.assertIn("1953", without_birth_years(title))
        # The birth year is compared: a 23-year gap halves the score.
        query = MatchQuery(given="Mary", surnames=["Smith"], birth_year=1905)
        near = best_match(query, {"title": title})
        far = best_match(
            query, {"title": "SMITH, MARY - Born: 1882, Naturalized: 1957"}
        )
        self.assertTrue(near.compared_years)
        self.assertGreaterEqual(near.score, 90.0)
        self.assertLess(far.score, 60.0)

    def test_service_file_titles(self) -> None:
        """Verify Navy service-file titles, surname first before " -- "."""
        self.assertEqual(
            _names("Smith John William -- [Service Number] 0011712 -- [Box 12]"),
            ["Smith, John William"],
        )
        self.assertEqual(
            _names("Smith John -- [Service Number] 0011712"), ["Smith, John"]
        )
        self.assertEqual(_names("Muster Rolls -- [Box 12] 1918"), [])

    def test_person_creator_with_dates(self) -> None:
        """Verify a person creator's life years are used."""
        found = candidates_from_record(
            {"title": "", "person_creators": ["Lincoln, Abraham, 1809-1865"]}
        )
        self.assertEqual(found[0].display(), "Lincoln, Abraham")
        self.assertEqual((found[0].birth_year, found[0].death_year), (1809, 1865))


# ------------------------------------------------------------
#
# TestCensusPages
#
# ------------------------------------------------------------
class TestCensusPages(unittest.TestCase):
    """Census pages are ranked by the person's county and state."""

    PAGE = "Pennsylvania: PHILADELPHIA County, Enumeration District 431, Sheet 5"

    def test_census_place(self) -> None:
        """Verify the state and county come from a census page title."""
        self.assertEqual(census_place(self.PAGE), ("Pennsylvania", "PHILADELPHIA"))
        self.assertEqual(
            census_place("1950 Census Population Schedules - Texas - Fort Worth"),
            ("Texas", "Fort Worth"),
        )
        self.assertIsNone(census_place("Smith, Mary - 1942"))
        self.assertIsNone(census_place("Pennsylvania: Records of the Mint"))

    def test_same_county_and_state(self) -> None:
        """Verify county, state and no match, with full places."""
        places = ["Philadelphia", "Philadelphia, Philadelphia, Pennsylvania, USA"]
        self.assertEqual(census_place_match(self.PAGE, places), "same county")
        bucks = "Pennsylvania: BUCKS County, Enumeration District 12, Sheet 3"
        self.assertEqual(census_place_match(bucks, places), "same state")
        ohio = "Ohio: ATHENS County, Enumeration District 4, Sheet 2"
        self.assertEqual(census_place_match(ohio, places), "")
        self.assertEqual(census_place_match("Smith, Mary - 1942", places), "")

    def test_state_abbreviations_and_county_words(self) -> None:
        """Verify "Montgomery County, PA" matches a Montgomery County page."""
        page = "Pennsylvania: MONTGOMERY County, Enumeration District 7, Sheet 1"
        alabama = "Alabama: MONTGOMERY County, Enumeration District 7, Sheet 1"
        places = ["Norristown, Montgomery County, PA"]
        self.assertEqual(census_place_match(page, places), "same county")
        # The same county name in another state is not the person's county.
        self.assertEqual(census_place_match(alabama, places), "")

    def test_county_without_a_state(self) -> None:
        """Verify a county matches when the places name no state."""
        self.assertEqual(
            census_place_match(self.PAGE, ["Philadelphia, Philadelphia"]),
            "same county",
        )
        self.assertEqual(census_place_match(self.PAGE, []), "")


# ------------------------------------------------------------
#
# TestScoring
#
# ------------------------------------------------------------
class TestScoring(unittest.TestCase):
    """Test match scores."""

    def test_maiden_name_in_middle_position(self) -> None:
        """Verify a widow indexed as "Mary Kreizer Smith" matches Mary Kreizer."""
        query = MatchQuery(given="Mary", surnames=["Kreizer"])
        score, compared = score_candidate(
            query, Candidate(given="Mary", middle="Kreizer", surname="Smith")
        )
        self.assertGreaterEqual(score, 95.0)
        self.assertFalse(compared)

    def test_birth_year_fades_over_five_years(self) -> None:
        """
        Verify the birth year counts fully when equal, not at all past 5
        years, and halves the score past 10 (a different person).
        """
        query = MatchQuery(given="Angus", surnames=["MacDonald"], birth_year=1890)
        same = score_candidate(query, Candidate("Angus", "", "MacDonald", 1890))[0]
        three = score_candidate(query, Candidate("Angus", "", "MacDonald", 1893))[0]
        eight = score_candidate(query, Candidate("Angus", "", "MacDonald", 1898))[0]
        far = score_candidate(query, Candidate("Angus", "", "MacDonald", 1915))[0]
        self.assertEqual(same, 100.0)
        self.assertGreater(same, three)
        self.assertGreater(three, eight)
        self.assertAlmostEqual(eight, 72.2, places=1)
        self.assertAlmostEqual(far, 36.1, places=1)

    def test_initials_and_swapped_names(self) -> None:
        """Verify initials and a given name used as a middle name still score."""
        query = MatchQuery(given="John", surnames=["Smith"])
        initial = score_candidate(query, Candidate(given="J", surname="Smith"))[0]
        swapped = score_candidate(
            query, Candidate(given="Adam", middle="John", surname="Smith")
        )[0]
        other = score_candidate(query, Candidate(given="Peter", surname="Smith"))[0]
        self.assertGreater(initial, other)
        self.assertGreater(swapped, other)

    def test_best_match_and_text(self) -> None:
        """Verify the best person wins and the text says what was compared."""
        query = MatchQuery(
            given="John", middle="A", surnames=["Smith"], death_year=1864
        )
        record = {
            "title": "Approved Pension Application File for Mary Kreizer Smith, "
            "Widow of John A Smith, Company B"
        }
        result = best_match(query, record)
        assert result.candidate is not None
        self.assertEqual(result.candidate.display(), "Smith, John A")
        self.assertEqual(match_text(result), "100% (name only)")
        none = best_match(query, {"title": "Tennessee SP Vanderhoff Tavern"})
        self.assertIsNone(none.candidate)
        self.assertEqual(match_text(none), "-")
        self.assertEqual(
            score_candidate(MatchQuery(), Candidate(given="John")), (0.0, False)
        )

    def test_only_in_page_text(self) -> None:
        """Verify a name missing from a record's details is told apart."""

        def hit(**record: object) -> dict[str, object]:
            """Return a search hit with these record details."""
            return {"_id": "1", "_source": {"record": record}}

        names = ["Mary", "Smith"]
        dates = "September 16, 1891 - September 30, 1891"
        self.assertTrue(only_in_page_text(names, hit(title=dates)))
        # Page text that comes with the hit is not a catalog detail.
        pages = [{"objectId": "7", "extractedText": "Smith Mary 24"}]
        self.assertTrue(
            only_in_page_text(names, hit(title=dates, digitalObjects=pages))
        )
        # The name anywhere in the details, such as the series title.
        series = [{"title": "Papers of Mary Smith"}]
        self.assertFalse(only_in_page_text(names, hit(title=dates, ancestors=series)))
        self.assertFalse(only_in_page_text(["José"], hit(title="Jose's file")))
        # Nothing can be told without names or with a wildcard.
        self.assertFalse(only_in_page_text([], hit(title=dates)))
        self.assertFalse(only_in_page_text(["Sm*th"], hit(title=dates)))


if __name__ == "__main__":
    unittest.main()
