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

"""Unit tests for Portale Antenati citation adapter."""

from __future__ import annotations
import unittest

from gramps.gen.db.utils import make_database
from gramps.gen.lib import Citation, SrcAttribute
from gramps.plugins.tool.gwizardantenaticitesource import (
    AntenatiCitationSource,
    load_on_reg,
)


class TestAntenatiCitationSource(unittest.TestCase):
    """Test Antenati citation scanning and identification."""

    def setUp(self) -> None:
        """Set up test citation source."""
        self.adapter = AntenatiCitationSource()
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close the database."""
        self.db.close()

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg registers Antenati citation source."""
        adapters = load_on_reg(None, None, None)
        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].source_id, "antenati")

    def test_record_keys(self) -> None:
        """Verify Antenati ARKs are found in the page, and only those."""
        base = "https://antenati.cultura.gov.it/ark:/12657"
        for page, keys in (
            ("ark:/12657/an_ua1", ["ark:/12657/an_ua1"]),
            (f"n. 12, {base}/an_ua1/w9DWR8x", ["ark:/12657/an_ua1/w9DWR8x"]),
            ("https://www.familysearch.org/ark:/61903/1:1:ABCD", []),
            ("p. 12", []),
        ):
            with self.subTest(page=page):
                citation = Citation()
                citation.set_page(page)
                self.assertEqual(self.adapter.record_keys(self.db, citation), keys)

    def test_record_keys_from_attribute(self) -> None:
        """Verify an address in an attribute is found."""
        citation = Citation()
        attr = SrcAttribute()
        attr.set_type("URL")
        attr.set_value("https://antenati.cultura.gov.it/ark:/12657/an_ua1")
        citation.add_attribute(attr)
        self.assertEqual(
            self.adapter.record_keys(self.db, citation), ["ark:/12657/an_ua1"]
        )
