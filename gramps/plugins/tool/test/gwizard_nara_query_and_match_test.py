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

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import json
import os
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery, score_record
from gramps.gen.gwizard.gwizardnaramatch import best_match, record_candidate
from gramps.gen.gwizard.gwizardnaramerge import NaraCatalogInterface
from gramps.plugins.tool import gwizardnaraquerybuilder as qb

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_fixture_records() -> dict[str, dict]:
    """Load raw NARA records from naid_raw_fixtures.json if present, else use stubs."""
    for folder in (_HERE, os.path.dirname(_HERE)):
        fixture_path = os.path.join(folder, "naid_raw_fixtures.json")
        if os.path.isfile(fixture_path):
            with open(fixture_path, encoding="utf-8") as f:
                return json.load(f)

    return {
        "900000101": {
            "naId": 900000101,
            "title": "[Pennsylvania] Hennings, Jonathan W - 214th Infantry, Company K",
            "levelOfDescription": "fileUnit",
            "scopeAndContentNote": (
                "The volunteer's Enlistment Rank is listed as Pvt, "
                "and the Discharge Rank is listed as Pvt."
            ),
        },
        "900000102": {
            "naId": 900000102,
            "title": "Enrollee Files: Decarolis, Mario Edward THRU Dedow, William Clifford",
            "levelOfDescription": "fileUnit",
            "scopeAndContentNote": None,
        },
    }


FIXTURES = _load_fixture_records()


# ------------------------------------------------------------
#
# TestGWizardNaraQueryAndMatch
#
# ------------------------------------------------------------
class TestGWizardNaraQueryAndMatch(unittest.TestCase):
    """Tests for NARA query generation, roll filtering, and ground-truth matches."""

    def test_build_nara_queries_hennings_includes_middle_initial_and_state(
        self,
    ) -> None:
        """Check the queries include the middle initial and the state."""
        ind = {
            "names": ["Jonathan William /Hennings/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 1847,
            "death_year": 1930,
            "places": ["Montgomery, Pennsylvania", "Philadelphia, Pennsylvania"],
            "tags": {"BIRT", "DEAT", "MILITARYSERVICE", "PENSION"},
        }
        queries = qb.build_nara_queries(ind)
        q_strings = [q["q"] for q in queries]

        self.assertEqual(q_strings[0], "Jonathan W Hennings Pennsylvania")
        self.assertIn("Jonathan William Hennings", q_strings)
        self.assertIn("Jonathan Hennings", q_strings)
        for q in q_strings:
            self.assertNotIn("(", q)
            self.assertNotIn(")", q)
            self.assertNotIn('"', q)

    def test_build_nara_queries_strips_nicknames_and_handles_aka(self) -> None:
        """Check the queries drop nicknames and search a.k.a. names."""
        ind = {
            "names": ['Alphonse "Fred" /Altobelli/', "Alfonso Fred /Altobelli/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 1885,
            "death_year": 1943,
            "places": ["Philadelphia, Pennsylvania, USA"],
            "tags": {"BIRT", "DEAT", "IMMI", "NATU"},
        }
        queries = qb.build_nara_queries(ind)
        q_strings = [q["q"] for q in queries]

        self.assertTrue(any("Fred Altobelli" in q for q in q_strings))
        self.assertTrue(any("Alphonse Altobelli" in q for q in q_strings))
        for q in q_strings:
            self.assertNotIn('"', q)

    def test_build_nara_queries_skips_post_1955_and_foreign_only(self) -> None:
        """Check people born after 1955 or only abroad get no queries."""
        post_1955 = {
            "names": ["Edoardo /Bagnara/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 2022,
            "death_year": None,
            "places": ["Genova"],
            "tags": {"BIRT"},
        }
        foreign_only = {
            "names": ["Carlo /Pittorino/"],
            "married_surnames": set(),
            "sex": "M",
            "birth_year": 1910,
            "death_year": 1991,
            "places": ["Genova"],
            "tags": {"BIRT", "DEAT"},
        }
        self.assertEqual(qb.build_nara_queries(post_1955), [])
        self.assertEqual(qb.build_nara_queries(foreign_only), [])

    def test_is_valid_nara_hit_filters_range_folders_and_rolls(self) -> None:
        """Check range folders and microfilm rolls are not valid hits."""
        ind_pittorino = {
            "names": ["Luigi /Pittorino/", "Louis /Pittorino/"],
            "married_surnames": set(),
            "birth_year": 1898,
            "death_year": 1981,
        }
        noise_titles = [
            "Di Pietri, Mariano THRU Polesello, Silvio [2 of 2]",
            "1910-1929: Pitcairn, Raymond THRU Plantin, Paul",
            "Naturalization Index, 1927-1966, Pittorino-Pizzuto",
            "Morning Reports for October 1943: Roll 599 (3 of 3)",
            "FICHE_655",
            "New York: NEW YORK County, Enumeration District 205, Sheet No. 6B",
        ]
        for title in noise_titles:
            with self.subTest(title=title):
                self.assertFalse(
                    qb.is_valid_nara_hit(
                        title, ind_pittorino, scope_note="Pittorino, Louis"
                    )
                )

    def test_is_valid_nara_hit_rejects_post_death_docket(self) -> None:
        """Check a docket from after the death is not a valid hit."""
        ind_mario = {
            "names": ["Mario E /Decarolis/"],
            "married_surnames": set(),
            "birth_year": 1922,
            "death_year": 1976,
        }
        self.assertFalse(
            qb.is_valid_nara_hit(
                "Docket No. 02-2162: In the Matter of Mario Decarolis "
                "and the U.S. Postal Service, Post Office: Phoenix, Arizona, "
                "December 23, 2002",
                ind_mario,
            )
        )

    def test_ground_truth_naid_900000101_jonathan_hennings(self) -> None:
        """Check the known match for a Civil War soldier's record."""
        raw_rec = FIXTURES["900000101"]
        parsed = NaraCatalogInterface.parse_record({"_source": {"record": raw_rec}})

        ind = {
            "names": ["Jonathan William /Hennings/"],
            "married_surnames": set(),
            "birth_year": 1847,
            "death_year": 1930,
        }
        self.assertTrue(
            qb.is_valid_nara_hit(
                str(parsed.get("title") or ""),
                ind,
                str(parsed.get("scope_note") or ""),
            )
        )

        query = RecordQuery(
            given="Jonathan",
            middle="William",
            surnames=["Hennings"],
            birth_year=1847,
            death_year=1930,
            gender="male",
        )
        best = best_match(query, parsed)
        self.assertIsNotNone(best.candidate)
        assert best.candidate is not None
        cand = record_candidate(best.candidate)
        score = score_record(query, cand).score
        self.assertGreaterEqual(score, 80.0)

    def test_ground_truth_naid_900000102_mario_decarolis(self) -> None:
        """Check the known match for an enrollee file record."""
        raw_rec = FIXTURES["900000102"]
        parsed = NaraCatalogInterface.parse_record({"_source": {"record": raw_rec}})

        ind = {
            "names": ["Mario E /Decarolis/"],
            "married_surnames": set(),
            "birth_year": 1922,
            "death_year": 1976,
        }
        self.assertTrue(
            qb.is_valid_nara_hit(
                str(parsed.get("title") or ""),
                ind,
                str(parsed.get("scope_note") or ""),
            )
        )


if __name__ == "__main__":
    unittest.main()
