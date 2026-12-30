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

"""Unit tests for OpenSearch citation adapter."""

from __future__ import annotations
import unittest
from unittest.mock import Mock

from gramps.gen.lib import Attribute, AttributeType, Citation, Source
from gramps.plugins.tool.gwizardopensearchcitesource import (
    OpenSearchCitationSource,
    load_on_reg,
)


class TestOpenSearchCitationSource(unittest.TestCase):
    """Test OpenSearch citation scanning and identification."""

    def setUp(self) -> None:
        """Set up test citation source."""
        self.adapter = OpenSearchCitationSource()

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg registers OpenSearch citation source."""
        adapters = load_on_reg(None, None, None)
        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].source_id, "opensearch")

    def test_find_key_from_page(self) -> None:
        """Test extracting OpenSearch identifier from citation page field."""
        citation = Citation()
        citation.set_page("elo:7dc7b95c-07a2-4fe8-85c0-e4c48a455911")
        key = self.adapter.find_key(citation, None)
        self.assertEqual(key, "elo:7dc7b95c-07a2-4fe8-85c0-e4c48a455911")

    def test_find_key_from_url_attribute(self) -> None:
        """Test extracting identifier from URL attribute."""
        citation = Citation()
        attr = Attribute()
        attr.set_type(AttributeType("URL"))
        attr.set_value("https://www.openarchieven.nl/elo:7dc7b95c/en")
        citation.add_attribute(attr)
        key = self.adapter.find_key(citation, None)
        self.assertEqual(key, "elo:7dc7b95c")

    def test_find_key_from_opensearch_source_title(self) -> None:
        """Test recognizing OpenSearch citation via source title."""
        citation = Citation()
        citation.set_page("record-12345")
        source = Source()
        source.set_title("OpenSearch Records")
        key = self.adapter.find_key(citation, source)
        self.assertEqual(key, "record-12345")
