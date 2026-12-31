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

"""Tests for scoring Canadiana records against target persons."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardcanadianamatch import (
    candidate_from_record,
    extract_years_from_text,
    match_text,
    score_canadiana_record,
)


class TestCanadianaMatch(unittest.TestCase):
    """Test candidate conversion and scoring."""

    def test_extract_years_from_text(self) -> None:
        """Verify extracting single years and date ranges from titles/descriptions."""
        self.assertEqual(
            extract_years_from_text("Paroisse de Saint-Roch : registres 1800-1850"),
            (1800, 1850),
        )
        self.assertEqual(
            extract_years_from_text("Recensement du Bas-Canada 1825"),
            (1825, 1825),
        )
        self.assertIsNone(extract_years_from_text("No dates here"))

    def test_candidate_from_record(self) -> None:
        """Verify constructing a RecordCandidate from a Canadiana record dict."""
        rec = {
            "title": "Tremblay family records : 1810-1880",
            "given_name": "Joseph",
            "surname": "Tremblay",
            "identifier": "lac_reel_c4217",
            "url": "https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217",
        }
        cand = candidate_from_record(rec)
        self.assertEqual(cand.given, "Joseph")
        self.assertIn("Tremblay", cand.surnames)
        self.assertEqual(cand.birth_years, (1810, 1880))

    def test_title_only_record(self) -> None:
        """Verify a title is judged by the person's names, not its first word."""
        query = RecordQuery(given="Joseph", surnames=["Tremblay"], birth_year=1850)
        for title, points, names in (
            ("Tremblay family papers", 35.0, []),
            ("Fonds Joseph Trémblay : 1850", 65.0, ["Tremblay"]),
            ("Paroisse de Saint-Denis : Registres 1850", 0.0, []),
            ("Tremblayville census 1851", 0.0, []),
        ):
            with self.subTest(title=title):
                record = {"title": title}
                self.assertEqual(score_canadiana_record(record, query).score, points)
                candidate = candidate_from_record(record, query)
                self.assertEqual(candidate.surnames, names)
                self.assertIsNone(candidate.birth_years)

    def test_score_record(self) -> None:
        """Verify scoring a record against a query."""
        rec = {
            "title": "Militia rolls : 1812",
            "given_name": "Joseph",
            "surname": "Tremblay",
        }
        query = RecordQuery(
            given="Joseph",
            surnames=["Tremblay"],
            birth_year=1812,
        )
        score = score_canadiana_record(rec, query)
        self.assertGreaterEqual(score.score, 80.0)
        self.assertIn("%", match_text(score))
