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

"""Tests for scoring OpenSearch records against target persons."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardopensearchmatch import (
    candidate_from_record,
    extract_years,
    match_text,
    score_opensearch_record,
)


class TestOpenSearchMatch(unittest.TestCase):
    """Test candidate conversion and scoring."""

    def test_extract_years(self) -> None:
        """Test extracting years from integers, strings, and dicts."""
        self.assertEqual(extract_years(1890), (1890, 1890))
        self.assertEqual(extract_years("Born 1905 in Leiden"), (1905, 1905))
        self.assertEqual(extract_years({"year": 1875}), (1875, 1875))
        self.assertEqual(extract_years({"a2a_Year": "1862"}), (1862, 1862))
        self.assertIsNone(extract_years(None))
        self.assertIsNone(extract_years(""))

    def test_candidate_from_record(self) -> None:
        """Test parsing an OpenSearch record dict into a RecordCandidate."""
        rec = {
            "personname": "Jacobus Bavelaar",
            "eventdate": {"year": 1862},
            "eventplace": ["Leiden"],
            "url": "https://www.openarchieven.nl/elo:123",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "Jacobus")
        self.assertIn("Bavelaar", cand.surnames)
        self.assertEqual(cand.birth_years, (1862, 1862))

    def test_score_record_exact(self) -> None:
        """Test matching score for matching person and birth year."""
        rec = {
            "first_name": "Jacobus",
            "surname": "Bavelaar",
            "birth_date": "1862-09-17",
        }
        query = RecordQuery(
            given="Jacobus",
            surnames=["Bavelaar"],
            birth_year=1862,
        )
        score = score_opensearch_record(rec, query)
        self.assertGreaterEqual(score.score, 80.0)
        self.assertIn("%", match_text(score))
