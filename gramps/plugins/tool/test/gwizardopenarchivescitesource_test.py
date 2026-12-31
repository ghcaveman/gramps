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

"""Unit tests for Open Archives citation adapter."""

from __future__ import annotations
import unittest
from unittest.mock import Mock

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_filemerge_citationscan import CitationItem
from gramps.gen.gwizard.gwizard_filemerge_citeids import (
    ROUTE_MAYBE,
    ROUTE_NO,
    ROUTE_YES,
    TYPE_CENSUS,
    TYPE_CHURCH,
    TYPE_TREE,
)
from gramps.gen.gwizard.gwizardopenarchives import OPENARCHIVES_SOURCE_TITLE
from gramps.gen.lib import Citation, Source, SrcAttribute
from gramps.gen.types import CitationGrampsID, CitationHandle
from gramps.plugins.tool.gwizardopenarchivescitesource import (
    OpenArchivesCitationSource,
    load_on_reg,
)


class TestOpenArchivesCitationSource(unittest.TestCase):
    """Test Open Archives citation scanning and identification."""

    def setUp(self) -> None:
        """Set up test citation source."""
        self.adapter = OpenArchivesCitationSource()
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close the database."""
        self.db.close()

    def _citation(self, page: str, title: str) -> Citation:
        """Return a citation of a new source with this title."""
        source = Source()
        source.set_title(title)
        citation = Citation()
        citation.set_page(page)
        with DbTxn("Add source", self.db) as trans:
            citation.set_reference_handle(self.db.add_source(source, trans))
        return citation

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg registers Open Archives citation source."""
        adapters = load_on_reg(None, None, None)
        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].source_id, "openarchives")

    def test_record_keys(self) -> None:
        """Test the records a citation cites are found, and only those."""
        url = "https://www.openarchieven.nl/elo:7dc7b95c/en"
        for page, title, keys in (
            ("elo:7dc7b95c", OPENARCHIVES_SOURCE_TITLE, ["elo:7dc7b95c"]),
            (url, "Civil registration", ["elo:7dc7b95c"]),
            ("film:123", "Family Bible", []),
        ):
            with self.subTest(page=page, title=title):
                citation = self._citation(page, title)
                self.assertEqual(self.adapter.record_keys(self.db, citation), keys)

    def test_record_keys_from_attribute(self) -> None:
        """Test an address in an attribute is found."""
        citation = self._citation("p. 4", "Civil registration")
        attr = SrcAttribute()
        attr.set_type("URL")
        attr.set_value("https://www.openarchieven.nl/elo:7dc7b95c/en")
        citation.add_attribute(attr)
        self.assertEqual(self.adapter.record_keys(self.db, citation), ["elo:7dc7b95c"])

    def test_route(self) -> None:
        """Only the citations this archive may help with are searched for."""
        for places, title, kind, level in (
            (["Leiden, Zuid-Holland, Netherlands"], "", TYPE_CHURCH, ROUTE_YES),
            (["Leiden, Zuid-Holland"], "", TYPE_CENSUS, ROUTE_MAYBE),
            (["Virginia, Free State, Nederland"], "", TYPE_CENSUS, ROUTE_MAYBE),
            ([], "Belgium, Births, 1800-1900", TYPE_CENSUS, ROUTE_MAYBE),
            (["Holland, Ottawa, Michigan, USA"], "", TYPE_CHURCH, ROUTE_NO),
            (["Reading, Pennsylvania"], "Dutch Reformed", TYPE_CHURCH, ROUTE_NO),
            (["Leiden, Netherlands"], "", TYPE_TREE, ROUTE_NO),
            ([], "", TYPE_CENSUS, ROUTE_NO),
        ):
            with self.subTest(places=places, title=title, kind=kind):
                item = CitationItem(CitationHandle("c"), CitationGrampsID("C1"))
                item.places = places
                item.source_title = title
                item.record_type = kind
                self.assertEqual(self.adapter.route(item), level)
                item.record_keys = {self.adapter.source_id: ["x"]}
                self.assertEqual(self.adapter.route(item), ROUTE_YES)
