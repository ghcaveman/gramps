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

"""Tests for scoring Genealogie Online records against target persons."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardgenealogieonlinematch import (
    candidate_from_record,
    extract_years,
    match_text,
    score_genealogieonline_record,
)


class TestGenealogieOnlineMatch(unittest.TestCase):
    """Test candidate conversion and scoring."""

    def test_extract_years(self) -> None:
        """Verify extracting year from integer, string, or dict."""
        self.assertEqual(extract_years(1860), (1860, 1860))
        self.assertEqual(extract_years({"jaar": 1860}), (1860, 1860))
        self.assertEqual(extract_years("1860-05-12"), (1860, 1860))
        self.assertEqual(extract_years("BET 1800 AND 1805"), (1800, 1805))
        self.assertIsNone(extract_years(None))

    def test_candidate_from_record(self) -> None:
        """Verify constructing a RecordCandidate from a Genealogie Online record dict."""
        rec = {
            "first_name": "Jan",
            "surname": "Coret",
            "birth_year": 1860,
            "death_year": 1930,
            "id": "I123",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "Jan")
        self.assertIn("Coret", cand.surnames)
        self.assertEqual(cand.birth_years, (1860, 1860))
        self.assertEqual(cand.death_years, (1930, 1930))

    def test_score_record(self) -> None:
        """Verify scoring a record against a query."""
        rec = {
            "voornaam": "Jan",
            "achternaam": "Coret",
            "geboortejaar": 1860,
        }
        query = RecordQuery(
            given="Jan",
            surnames=["Coret"],
            birth_year=1860,
        )
        score = score_genealogieonline_record(rec, query)
        self.assertGreaterEqual(score.score, 80.0)
        self.assertIn("%", match_text(score))
