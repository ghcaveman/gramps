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
Unit tests for Europeana in the Multi-Archive Citation Scan's image search:
image data and rights, full records, citation searches by year and
fetching a cited record.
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
    IMAGE_YES,
    CitationQuery,
    image_state,
    image_urls,
)
from gramps.gen.types import CitationHandle
from gramps.gen.gwizard.gwizardeuropeanamerge import image_data, record_hit
from gramps.plugins.tool.gwizardeuropeanacitesource import EuropeanaCitationSource
from gramps.plugins.tool.gwizardeuropeanasource import EuropeanaSource

FREE = "http://creativecommons.org/publicdomain/mark/1.0/"
IN_COPYRIGHT = "http://rightsstatements.org/vocab/InC/1.0/"


def _hit(rights: str = FREE) -> dict:
    """A Europeana record naming Luigi Rossi."""
    return {
        "id": "/9200518/item123",
        "title": ["Rossi, Luigi - fotografia"],
        "year": ["1910"],
        "dcDescription": ["Camogli"],
        "guid": "https://www.europeana.eu/item/9200518/item123",
        "edmIsShownBy": ["https://example.org/full/123.jpg"],
        "edmPreview": ["https://example.org/preview/123.jpg"],
        "rights": [rights],
    }


# ------------------------------------------------------------
#
# ImageDataTest
#
# ------------------------------------------------------------
class ImageDataTest(unittest.TestCase):
    """image_data and record_hit."""

    def test_rights_decide_download(self) -> None:
        """Public domain media is downloaded; in-copyright media is linked."""
        self.assertEqual(image_data(_hit())["download"], "file")
        self.assertEqual(image_data(_hit(IN_COPYRIGHT))["download"], "link")
        self.assertEqual(
            image_data(_hit())["image_url"], "https://example.org/full/123.jpg"
        )
        self.assertEqual(image_data({"id": "/1/x"}), {})

    def test_full_record(self) -> None:
        """A record API answer reads like a search hit."""
        data = {
            "object": {
                "about": "/9200518/item123",
                "proxies": [{"dcTitle": {"it": ["Ritratto"]}}],
                "aggregations": [
                    {
                        "edmIsShownBy": "https://example.org/full/123.jpg",
                        "edmRights": {"def": [FREE]},
                    }
                ],
                "europeanaAggregation": {"edmPreview": "https://example.org/p.jpg"},
            }
        }
        hit = record_hit(data)
        self.assertEqual(hit["id"], "/9200518/item123")
        self.assertEqual(hit["title"], ["Ritratto"])
        self.assertEqual(image_data(hit)["download"], "file")


# ------------------------------------------------------------
#
# EuropeanaCitationScanTest
#
# ------------------------------------------------------------
class EuropeanaCitationScanTest(unittest.TestCase):
    """EuropeanaSource and EuropeanaCitationSource for the citation scan."""

    def setUp(self) -> None:
        """A source on a stand-in client."""
        self.client = MagicMock()
        self.client.search_records.return_value = {"items": [_hit()]}
        self.client.extract_hits = lambda resp: resp.get("items", [])
        self.source = EuropeanaSource(client=self.client)
        self.person = RecordQuery(
            given="Luigi", surnames=["Rossi"], birth_year=1880, places=["Camogli"]
        )

    def test_search_results_carry_images(self) -> None:
        """Search results say they have media."""
        match = self.source.search(self.person)[0]
        self.assertEqual(image_state(match), IMAGE_YES)
        self.assertEqual(image_urls(match), ["https://example.org/full/123.jpg"])

    def test_citation_search_by_year(self) -> None:
        """One request bounded to the citation's year."""
        adapter = EuropeanaCitationSource()
        adapter.search_citation(
            self.source,
            CitationQuery(CitationHandle("c1"), year=1910, people=[self.person]),
        )
        kwargs = self.client.search_records.call_args.kwargs
        self.assertEqual((kwargs["start_year"], kwargs["end_year"]), ("1908", "1912"))

    def test_fetch_record(self) -> None:
        """A cited record by its ID or address; failures raise."""
        self.client.fetch_record.return_value = {
            "object": {"about": "/9200518/item123", "aggregations": [{}]}
        }
        adapter = EuropeanaCitationSource()
        key = "https://www.europeana.eu/en/item/9200518/item123"
        match = adapter.fetch_record(self.source, key)
        assert match is not None
        self.assertEqual(match.key, key)
        self.client.fetch_record.assert_called_once_with("/9200518/item123")
        self.client.fetch_record.return_value = None
        with self.assertRaises(RuntimeError):
            adapter.fetch_record(self.source, "/9200518/item123")
        self.assertIsNone(adapter.fetch_record(self.source, "nothing"))


if __name__ == "__main__":
    unittest.main()
