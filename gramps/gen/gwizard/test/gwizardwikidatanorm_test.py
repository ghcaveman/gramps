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

"""Tests for Wikidata search planning and normalization helpers."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardwikidatanorm import (
    build_search_plan,
    clean_given_and_nicknames,
    expand_surname_variants,
    extract_wikidata_qid,
    is_wikidata_qid,
    wikidata_url,
)


# ------------------------------------------------------------
#
# TestWikidataNorm
#
# ------------------------------------------------------------
class TestWikidataNorm(unittest.TestCase):
    """Test Wikidata normalization functions."""

    def test_is_wikidata_qid(self) -> None:
        """Test QID validator."""
        self.assertTrue(is_wikidata_qid("Q23"))
        self.assertTrue(is_wikidata_qid("q76"))
        self.assertTrue(is_wikidata_qid("Q1234567"))
        self.assertFalse(is_wikidata_qid("P31"))
        self.assertFalse(is_wikidata_qid("Franklin-1"))
        self.assertFalse(is_wikidata_qid(""))

    def test_extract_wikidata_qid(self) -> None:
        """Test QID extraction from URLs and strings."""
        self.assertEqual(extract_wikidata_qid("Q23"), "Q23")
        self.assertEqual(extract_wikidata_qid("q23"), "Q23")
        self.assertEqual(
            extract_wikidata_qid("https://www.wikidata.org/wiki/Q23"), "Q23"
        )
        self.assertEqual(extract_wikidata_qid("http://wikidata.org/entity/Q76"), "Q76")
        self.assertEqual(extract_wikidata_qid("Wikidata: Q42"), "Q42")
        self.assertEqual(extract_wikidata_qid("NotAQID"), "")

    def test_wikidata_url(self) -> None:
        """Test canonical URL generation."""
        self.assertEqual(wikidata_url("Q23"), "https://www.wikidata.org/wiki/Q23")
        self.assertEqual(
            wikidata_url("https://www.wikidata.org/wiki/Q76"),
            "https://www.wikidata.org/wiki/Q76",
        )

    def test_clean_given_and_nicknames(self) -> None:
        """Test parsing of given names and embedded nicknames."""
        fn, mn, nicks = clean_given_and_nicknames('George "General" Washington')
        self.assertEqual(fn, "George")
        self.assertEqual(mn, "Washington")
        self.assertIn("General", nicks)

        fn, mn, nicks = clean_given_and_nicknames("Martha (Patsy)")
        self.assertEqual(fn, "Martha")
        self.assertEqual(mn, "")
        self.assertIn("Patsy", nicks)

    def test_expand_surname_variants(self) -> None:
        """Test surname particle expansions and placeholder removals."""
        surnames = expand_surname_variants(["Unknown", "De Carolis", "O'Neill"])
        self.assertNotIn("Unknown", surnames)
        self.assertIn("De Carolis", surnames)
        self.assertIn("O'Neill", surnames)

    def test_build_search_plan(self) -> None:
        """Test building search plan from RecordQuery."""
        query = RecordQuery(
            given="George",
            middle="",
            surnames=["Washington"],
            birth_year=1732,
            death_year=1799,
            gender="male",
        )
        plan = build_search_plan(query)
        self.assertFalse(plan.skip)
        self.assertEqual(plan.given, "George")
        self.assertEqual(plan.surnames[0], "Washington")
        self.assertEqual(plan.birth_year, 1732)
        self.assertEqual(plan.death_year, 1799)
        self.assertEqual(plan.gender, "male")

    def test_build_search_plan_skips_invalid(self) -> None:
        """Test that placeholder names skip search."""
        query = RecordQuery(
            given="Unknown",
            middle="",
            surnames=["Unknown"],
        )
        plan = build_search_plan(query)
        self.assertTrue(plan.skip)


if __name__ == "__main__":
    unittest.main()
