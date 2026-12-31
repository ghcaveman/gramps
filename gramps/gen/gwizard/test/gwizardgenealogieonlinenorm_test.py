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

"""Tests for Genealogie Online query normalization helpers."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardgenealogieonlinenorm import (
    build_search_plan,
    clean_given_and_nicknames,
    expand_dutch_surname_variants,
    strip_accents,
)


class TestGenealogieOnlineNorm(unittest.TestCase):
    """Test normalization and search plan creation for Genealogie Online."""

    def test_strip_accents(self) -> None:
        """Verify removing diacritics from text."""
        self.assertEqual(strip_accents("Hélène"), "Helene")

    def test_expand_dutch_surname_variants(self) -> None:
        """Verify Dutch particle expansion."""
        variants = expand_dutch_surname_variants(["van der Berg"])
        self.assertIn("van der Berg", variants)
        self.assertIn("Berg", variants)

        variants_de = expand_dutch_surname_variants(["de Wit"])
        self.assertIn("de Wit", variants_de)
        self.assertIn("Wit", variants_de)

    def test_clean_given_and_nicknames(self) -> None:
        """Verify splitting given names and nicknames."""
        first, mid, nicks = clean_given_and_nicknames('Johannes "Jan" Willem')
        self.assertEqual(first, "Johannes")
        self.assertEqual(mid, "Willem")
        self.assertIn("Jan", nicks)

    def test_build_search_plan(self) -> None:
        """Verify search plan creation from RecordQuery."""
        query = RecordQuery(
            given="Jan",
            surnames=["Coret"],
            birth_year=1860,
            death_year=1930,
        )
        plan = build_search_plan(query, publication_id="coret_tree")
        self.assertFalse(plan.skip)
        self.assertEqual(plan.given, "Jan")
        self.assertIn("Coret", plan.surnames)
        self.assertEqual(plan.birth_year, 1860)
        self.assertEqual(plan.death_year, 1930)
        self.assertEqual(plan.publication_id, "coret_tree")
