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

"""Tests for Canadiana query normalization helpers."""

import unittest

from gramps.gen.gwizard.gwizard_base import RecordQuery
from ..gwizardcanadiananorm import (
    build_search_plan,
    clean_given_and_nicknames,
    expand_canadian_surname_variants,
    strip_accents,
)


class TestCanadianaNorm(unittest.TestCase):
    """Test normalization and search plan creation for French-Canadian records."""

    def test_strip_accents(self) -> None:
        """Verify removing diacritics from French names."""
        self.assertEqual(strip_accents("Héritage"), "Heritage")
        self.assertEqual(strip_accents("François"), "Francois")
        self.assertEqual(strip_accents("Bélanger"), "Belanger")

    def test_expand_canadian_surname_variants(self) -> None:
        """Verify dit-name, particle, and unaccented variant extraction."""
        # Dit name
        variants = expand_canadian_surname_variants(["Tremblay dit Keronack"])
        self.assertIn("Tremblay dit Keronack", variants)
        self.assertIn("Tremblay", variants)
        self.assertIn("Keronack", variants)

        # Accents
        var_acc = expand_canadian_surname_variants(["Lévesque"])
        self.assertIn("Lévesque", var_acc)
        self.assertIn("Levesque", var_acc)

        # Particle
        var_part = expand_canadian_surname_variants(["de la Durantaye"])
        self.assertIn("de la Durantaye", var_part)
        self.assertIn("Durantaye", var_part)

    def test_clean_given_and_nicknames(self) -> None:
        """Verify splitting given names and nicknames."""
        first, mid, nicks = clean_given_and_nicknames('Jean-Baptiste "Johnny" Paul')
        self.assertEqual(first, "Jean-Baptiste")
        self.assertEqual(mid, "Paul")
        self.assertIn("Johnny", nicks)

    def test_build_search_plan(self) -> None:
        """Verify search plan creation from RecordQuery."""
        query = RecordQuery(
            given="Joseph",
            surnames=["Tremblay"],
            birth_year=1810,
            death_year=1880,
            places=["Kamouraska, Bas-Canada"],
        )
        plan = build_search_plan(query)
        self.assertFalse(plan.skip)
        self.assertEqual(plan.given, "Joseph")
        self.assertIn("Tremblay", plan.surnames)
        self.assertEqual(plan.birth_year, 1810)
        self.assertEqual(plan.death_year, 1880)
        self.assertIn("Kamouraska, Bas-Canada", plan.places)
