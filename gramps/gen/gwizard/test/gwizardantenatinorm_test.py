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

"""Tests for Portail Antenati query normalization helpers."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardantenatinorm import (
    build_search_plan,
    clean_given_and_nicknames,
    expand_italian_surname_variants,
    strip_accents,
)


class TestAntenatiNorm(unittest.TestCase):
    """Test normalization and search plan creation for Italian records."""

    def test_strip_accents(self) -> None:
        """Verify removing diacritics from Italian text."""
        self.assertEqual(strip_accents("Nicolò"), "Nicolo")
        self.assertEqual(strip_accents("Totò"), "Toto")

    def test_expand_italian_surname_variants(self) -> None:
        """Verify particle and unaccented variant extraction."""
        variants = expand_italian_surname_variants(["Di Caprio"])
        self.assertIn("Di Caprio", variants)
        self.assertIn("Caprio", variants)

        variants_del = expand_italian_surname_variants(["Della Valle"])
        self.assertIn("Della Valle", variants_del)
        self.assertIn("Valle", variants_del)

    def test_clean_given_and_nicknames(self) -> None:
        """Verify splitting given names and nicknames."""
        first, mid, nicks = clean_given_and_nicknames('Giuseppe "Peppe" Maria')
        self.assertEqual(first, "Giuseppe")
        self.assertEqual(mid, "Maria")
        self.assertIn("Peppe", nicks)

    def test_build_search_plan(self) -> None:
        """Verify search plan creation from RecordQuery."""
        query = RecordQuery(
            given="Giuseppe",
            surnames=["Rossi"],
            birth_year=1875,
            places=["Palermo, Sicilia, Italia"],
        )
        plan = build_search_plan(query, event_type="nascita")
        self.assertFalse(plan.skip)
        self.assertEqual(plan.nome, "Giuseppe")
        self.assertEqual(plan.cognome, "Rossi")
        self.assertEqual(plan.anno, 1875)
        self.assertEqual(plan.comune, "Palermo")
        self.assertEqual(plan.archivio, "Sicilia")
        self.assertEqual(plan.tipologia, "nascita")
