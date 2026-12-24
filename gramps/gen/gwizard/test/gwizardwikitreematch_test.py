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
"""Tests for scoring WikiTree profiles against the target person."""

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
from ..gwizardwikitreematch import (
    MatchQuery,
    candidate_from_profile,
    jaro_winkler,
    match_text,
    score_profile,
)

FRANKLIN = {
    "Name": "Franklin-1",
    "FirstName": "Benjamin",
    "LastNameAtBirth": "Franklin",
    "LastNameCurrent": "Franklin",
    "Gender": "Male",
    "BirthDate": "1706-01-17",
    "DeathDate": "1790-04-17",
}


# ------------------------------------------------------------
#
# TestWikiTreeMatch
#
# ------------------------------------------------------------
class TestWikiTreeMatch(unittest.TestCase):
    """Test the Match column score."""

    def test_jaro_winkler(self) -> None:
        """Verify the textbook values."""
        self.assertAlmostEqual(jaro_winkler("MARTHA", "MARHTA"), 0.961, places=3)
        self.assertEqual(jaro_winkler("same", "SAME"), 1.0)
        self.assertEqual(jaro_winkler("", "x"), 0.0)

    def test_exact_match(self) -> None:
        """Verify a profile matching on every part scores 100%."""
        query = MatchQuery("Benjamin", "", ["Franklin"], 1706, 1790, gender="Male")
        result = score_profile(query, FRANKLIN)
        self.assertEqual(result.score, 100.0)
        self.assertEqual(match_text(result), "100%")

    def test_years_fade(self) -> None:
        """
        Verify the score drops as the birth year moves away: no birth-year
        credit past 5 years, and the score halved past 10 (a different
        person).
        """
        near = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1708), FRANKLIN)
        eight = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1714), FRANKLIN)
        far = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1720), FRANKLIN)
        self.assertLess(near.score, 100.0)
        self.assertGreater(near.score, eight.score)
        self.assertAlmostEqual(eight.score, 65 / 90 * 100, places=1)
        self.assertAlmostEqual(far.score, 65 / 90 * 100 / 2, places=1)

    def test_name_only(self) -> None:
        """Verify a profile without dates is marked name only."""
        profile = dict(FRANKLIN, BirthDate="0000-00-00", DeathDate="")
        result = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1706), profile)
        self.assertEqual(match_text(result), "100% (name only)")

    def test_decade_only_dates(self) -> None:
        """Verify a private profile's decade counts the years inside it."""
        profile = dict(FRANKLIN, BirthDate="", BirthDateDecade="1700s")
        inside = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1706), profile)
        outside = score_profile(MatchQuery("Benjamin", "", ["Franklin"], 1712), profile)
        self.assertEqual(inside.score, 100.0)
        self.assertLess(outside.score, 100.0)

    def test_married_surname_matches(self) -> None:
        """Verify a target's married name matches the profile's current name."""
        profile = {
            "FirstName": "Mary",
            "LastNameAtBirth": "Kreizer",
            "LastNameCurrent": "Smith",
            "LastNameOther": "Smyth, Schmidt",
        }
        self.assertEqual(
            candidate_from_profile(profile).surnames,
            ["Kreizer", "Smith", "Smyth", "Schmidt"],
        )
        result = score_profile(MatchQuery("Mary", "", ["Jones", "Smith"]), profile)
        self.assertEqual(result.score, 100.0)

    def test_sound_alike_names(self) -> None:
        """Verify spelling variants score high and other surnames low."""
        profile = dict(FRANKLIN, BirthDate="")
        variant = score_profile(MatchQuery("Benjamin", "", ["Frankline"]), profile)
        other = score_profile(MatchQuery("Benjamin", "", ["Fletcher"]), profile)
        self.assertGreater(variant.score, 95.0)
        self.assertLess(other.score, 85.0)

    def test_different_gender_halves_score(self) -> None:
        """Verify a known gender that differs halves the score."""
        query = MatchQuery("Benjamin", "", ["Franklin"], 1706, 1790, gender="Female")
        self.assertEqual(score_profile(query, FRANKLIN).score, 50.0)
        query.gender = ""
        self.assertEqual(score_profile(query, FRANKLIN).score, 100.0)

    def test_first_name_with_middle(self) -> None:
        """Verify a first name holding two names is split."""
        candidate = candidate_from_profile({"FirstName": "Mary Ann"})
        self.assertEqual((candidate.given, candidate.middle), ("Mary", "Ann"))

    def test_initial_and_middle_name(self) -> None:
        """Verify initials and middle names adjust the given-name score."""
        profile = {"FirstName": "John", "MiddleName": "Adam", "LastNameAtBirth": "Doe"}
        same = score_profile(MatchQuery("John", "Adam", ["Doe"]), profile).score
        initial = score_profile(MatchQuery("J", "", ["Doe"]), profile).score
        other = score_profile(MatchQuery("John", "Robert", ["Doe"]), profile).score
        self.assertEqual(same, 100.0)
        self.assertLess(initial, same)
        self.assertLess(other, same)

    def test_nothing_to_compare(self) -> None:
        """Verify a profile with none of the target's parts scores 0."""
        result = score_profile(MatchQuery(birth_year=1800), {"FirstName": "Ann"})
        self.assertEqual(result.score, 0.0)
        self.assertFalse(MatchQuery().has_name())


# ------------------------------------------------------------
#
# ParentNamesTest
#
# ------------------------------------------------------------
class ParentNamesTest(unittest.TestCase):
    """Reading the parents' given names from a profile."""

    def test_parents_by_id(self) -> None:
        """Father and Mother Ids tell the parents apart."""
        from ..gwizardwikitreematch import candidate_from_profile, parent_names

        profile = {
            "FirstName": "Peter",
            "Father": 11,
            "Mother": 12,
            "Parents": {
                "12": {"Id": 12, "FirstName": "Mary"},
                "11": {"Id": 11, "FirstName": "John"},
            },
        }
        self.assertEqual(parent_names(profile), ("John", "Mary"))
        cand = candidate_from_profile(profile)
        self.assertEqual((cand.father_given, cand.mother_given), ("John", "Mary"))

    def test_parents_by_gender_and_list(self) -> None:
        """Without Ids the parent's gender decides; a list works too."""
        from ..gwizardwikitreematch import parent_names

        profile = {
            "Parents": [
                {"FirstName": "Mary", "Gender": "Female"},
                {"RealName": "Jack", "Gender": "Male"},
            ]
        }
        self.assertEqual(parent_names(profile), ("Jack", "Mary"))

    def test_no_parents(self) -> None:
        """Private (null) or absent parents give no names."""
        from ..gwizardwikitreematch import missing_parent_ids, parent_names

        self.assertEqual(parent_names({"Father": None, "Mother": 0}), ("", ""))
        self.assertEqual(missing_parent_ids({"Father": None, "Mother": 0}), [])

    def test_missing_parent_ids(self) -> None:
        """Ids whose profiles are not included still need looking up."""
        from ..gwizardwikitreematch import missing_parent_ids

        profile = {"Father": 11, "Mother": 12, "Parents": {"11": {"Id": 11}}}
        self.assertEqual(missing_parent_ids(profile), ["12"])


if __name__ == "__main__":
    unittest.main()
