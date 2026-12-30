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

"""Unit tests for Canadiana citation adapter."""

from __future__ import annotations
import unittest

from gramps.gen.lib import Attribute, AttributeType, Citation, Source
from gramps.plugins.tool.gwizardcanadianacitesource import (
    CanadianaCitationSource,
    load_on_reg,
)


class TestCanadianaCitationSource(unittest.TestCase):
    """Test Canadiana citation scanning and identification."""

    def setUp(self) -> None:
        """Set up test citation source."""
        self.adapter = CanadianaCitationSource()

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg registers Canadiana citation source."""
        adapters = load_on_reg(None, None, None)
        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].source_id, "canadiana")

    def test_find_key_from_page(self) -> None:
        """Verify extracting Canadiana reel identifier from citation page field."""
        citation = Citation()
        citation.set_page("lac_reel_c4217")
        key = self.adapter.find_key(citation, None)
        self.assertEqual(key, "lac_reel_c4217")

    def test_find_key_from_url_attribute(self) -> None:
        """Verify extracting identifier from URL attribute."""
        citation = Citation()
        attr = Attribute()
        attr.set_type(AttributeType("URL"))
        attr.set_value("https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217/1")
        citation.add_attribute(attr)
        key = self.adapter.find_key(citation, None)
        self.assertEqual(key, "oocihm.lac_reel_c4217")

    def test_find_key_from_canadiana_source_title(self) -> None:
        """Verify recognizing Canadiana citation via source title."""
        citation = Citation()
        citation.set_page("reel-12345")
        source = Source()
        source.set_title("Canadiana / Héritage Microfilm Collection")
        key = self.adapter.find_key(citation, source)
        self.assertEqual(key, "reel-12345")
