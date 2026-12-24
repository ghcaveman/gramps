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

"""
Unit tests for DPLA in the Multi-Archive Citation Scan's image search:
image data, citation searches by year and fetching a cited item.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citesearch import (
    IMAGE_UNKNOWN,
    IMAGE_YES,
    CitationQuery,
    image_state,
    image_urls,
)
from gramps.gen.types import CitationHandle
from gramps.plugins.tool.gwizarddplacitesource import DplaCitationSource
from gramps.plugins.tool.gwizarddplasource import DplaSource

ITEM = "0123456789abcdef0123456789abcdef"


def _doc(thumb: bool = True) -> dict:
    """A DPLA item naming John Smith."""
    doc = {
        "id": ITEM,
        "sourceResource": {
            "title": ["Portrait of John Smith"],
            "date": {"displayDate": "1890"},
            "subject": [{"name": "Smith, John, 1850-1898"}],
        },
        "isShownAt": "https://example.org/item/1",
    }
    if thumb:
        doc["object"] = "https://example.org/thumb/1.jpg"
    return doc


# ------------------------------------------------------------
#
# DplaCitationScanTest
#
# ------------------------------------------------------------
class DplaCitationScanTest(unittest.TestCase):
    """DplaSource and DplaCitationSource for the citation scan."""

    def setUp(self) -> None:
        """A source on a stand-in client."""
        self.client = MagicMock()
        self.client.search_items.return_value = {"docs": [_doc()]}
        self.client.extract_hits = lambda resp: resp.get("docs", [])
        self.source = DplaSource(client=self.client)
        self.person = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1850, death_year=1898
        )

    def test_image_is_linked(self) -> None:
        """A thumbnail means an image, linked, not downloaded."""
        match = self.source.search(self.person)[0]
        self.assertEqual(image_state(match), IMAGE_YES)
        self.assertEqual(match.data["download"], "link")
        self.assertEqual(image_urls(match), [])
        self.client.search_items.return_value = {"docs": [_doc(thumb=False)]}
        self.assertEqual(image_state(self.source.search(self.person)[0]), IMAGE_UNKNOWN)

    def test_citation_search_by_year(self) -> None:
        """One request bounded to the citation's year; no year, no request."""
        adapter = DplaCitationSource()
        found = adapter.search_citation(
            self.source,
            CitationQuery(CitationHandle("c1"), year=1890, people=[self.person]),
        )
        assert found is not None
        self.assertEqual(len(found), 1)
        kwargs = self.client.search_items.call_args.kwargs
        self.assertEqual((kwargs["start_year"], kwargs["end_year"]), ("1888", "1892"))
        calls = self.client.search_items.call_count
        self.assertIsNone(
            adapter.search_citation(
                self.source, CitationQuery(CitationHandle("c1"), people=[self.person])
            )
        )
        self.assertEqual(self.client.search_items.call_count, calls)

    def test_fetch_record(self) -> None:
        """A cited item, by ID or address; failures raise."""
        self.client.fetch_item.return_value = {"docs": [_doc()]}
        adapter = DplaCitationSource()
        key = f"https://dp.la/item/{ITEM}"
        match = adapter.fetch_record(self.source, key)
        assert match is not None
        self.assertEqual(match.key, key)
        self.assertIn("John Smith", match.label)
        self.client.fetch_item.assert_called_once_with(ITEM)
        self.client.fetch_item.return_value = None
        with self.assertRaises(RuntimeError):
            adapter.fetch_record(self.source, ITEM)
        self.assertIsNone(adapter.fetch_record(self.source, "not-an-id"))


if __name__ == "__main__":
    unittest.main()
