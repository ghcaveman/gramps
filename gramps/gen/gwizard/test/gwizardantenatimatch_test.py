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

"""Tests for scoring Portale Antenati records against target persons."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardantenatimatch import (
    candidate_from_record,
    extract_year_from_record,
    match_text,
    score_antenati_record,
)


class TestAntenatiMatch(unittest.TestCase):
    """Test candidate conversion and scoring."""

    def test_extract_year_from_record(self) -> None:
        """Verify extracting year from integer, string, or title."""
        self.assertEqual(extract_year_from_record({"anno": 1875}), (1875, 1875))
        self.assertEqual(
            extract_year_from_record({"title": "Atto di nascita 1888"}),
            (1888, 1888),
        )
        self.assertIsNone(extract_year_from_record({}))

    def test_candidate_from_record(self) -> None:
        """Verify constructing a RecordCandidate from an Antenati record dict."""
        rec = {
            "title": "Rossi Giuseppe - Nascita 1875",
            "nome": "Giuseppe",
            "cognome": "Rossi",
            "anno": 1875,
            "tipologia": "Nascita",
            "ark": "ark:/12648/ws93j2",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "Giuseppe")
        self.assertIn("Rossi", cand.surnames)
        self.assertEqual(cand.birth_years, (1875, 1875))

    def test_year_of_other_records(self) -> None:
        """Verify a year is a birth or death only on a record of one."""
        for kind, birth, death in (
            ("nascita", (1875, 1875), None),
            ("morte", None, (1875, 1875)),
            ("matrimonio", None, None),
            ("", None, None),
        ):
            with self.subTest(kind=kind):
                candidate = candidate_from_record({"anno": 1875, "tipologia": kind})
                self.assertEqual(candidate.birth_years, birth)
                self.assertEqual(candidate.death_years, death)

    def test_score_record(self) -> None:
        """Verify scoring a record against a query."""
        rec = {
            "nome": "Giuseppe",
            "cognome": "Rossi",
            "anno": 1875,
            "tipologia": "Nascita",
        }
        query = RecordQuery(
            given="Giuseppe",
            surnames=["Rossi"],
            birth_year=1875,
        )
        score = score_antenati_record(rec, query)
        self.assertGreaterEqual(score.score, 80.0)
        self.assertIn("%", match_text(score))
