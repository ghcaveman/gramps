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
Unit tests for the Library of Congress side of the Multi-Archive Citation
Scan's image search: page addresses, citation searches by date, fetching a
cited page and the image data the scan reads.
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
    IMAGE_NO,
    IMAGE_YES,
    CitationQuery,
    image_state,
    image_urls,
)
from gramps.gen.types import CitationHandle
from gramps.gen.gwizard.gwizardlocmerge import (
    full_size_image,
    loc_resource_url,
    resource_hit,
)
from gramps.plugins.tool.gwizardloccitesource import LocCitationSource
from gramps.plugins.tool.gwizardlocsource import LocSource

IIIF = (
    "https://tile.loc.gov/image-services/iiif/service:ndnp:pst:batch_x:data:"
    "sn12345678:0000:1898031201:0004/full/pct:25/0/default.jpg"
)


def _hit(date: str = "1898-03-12", image: bool = True) -> dict:
    """A loc.gov search result naming John Smith."""
    hit = {
        "title": "The Daily Herald, 1898",
        "partof_title": ["The Daily Herald"],
        "date": date,
        "shelf_id": 4,
        "number_lccn": ["sn12345678"],
        "url": f"https://www.loc.gov/resource/sn12345678/{date}/ed-1/?sp=4",
        "description": ["Obituary of John Smith, aged 48."],
        "location_state": ["pennsylvania"],
    }
    if image:
        hit["image_url"] = [IIIF]
    return hit


def _person() -> RecordQuery:
    """John Smith, 1850-1898, of Pennsylvania."""
    return RecordQuery(
        given="John",
        surnames=["Smith"],
        birth_year=1850,
        death_year=1898,
        places=["Pennsylvania"],
    )


# ------------------------------------------------------------
#
# AddressTest
#
# ------------------------------------------------------------
class AddressTest(unittest.TestCase):
    """loc_resource_url, full_size_image and resource_hit."""

    def test_resource_urls(self) -> None:
        """Legacy page URLs move to loc.gov; an LCCN alone is not a page."""
        self.assertEqual(
            loc_resource_url(
                "https://chroniclingamerica.loc.gov/lccn/sn12345678/1898-03-12/ed-1/seq-4/"
            ),
            "https://www.loc.gov/resource/sn12345678/1898-03-12/ed-1/?sp=4",
        )
        url = "https://www.loc.gov/resource/sn12345678/1898-03-12/ed-1/?sp=4"
        self.assertEqual(loc_resource_url(url), url)
        self.assertEqual(loc_resource_url("sn12345678"), "")

    def test_full_size(self) -> None:
        """IIIF images are asked for at full size."""
        self.assertIn("/full/pct:100/", full_size_image(IIIF))
        self.assertTrue(full_size_image("//tile.loc.gov/x.jpg").startswith("https:"))

    def test_resource_hit(self) -> None:
        """A resource response reads like a search hit, with its images."""
        data = {
            "item": {"title": "The Daily Herald", "date": "1898-03-12"},
            "resource": {"image": IIIF, "files": [[{"url": "https://x/a.pdf"}]]},
        }
        hit = resource_hit(
            data, "https://www.loc.gov/resource/sn1/1898-03-12/ed-1/?sp=4"
        )
        self.assertEqual(hit["title"], "The Daily Herald")
        self.assertEqual(hit["image_url"], [IIIF])
        self.assertTrue(hit["url"].endswith("?sp=4"))


# ------------------------------------------------------------
#
# SearchTest
#
# ------------------------------------------------------------
class SearchTest(unittest.TestCase):
    """LocSource image data and LocCitationSource.search_citation."""

    def setUp(self) -> None:
        """A source with a stand-in client."""
        self.client = MagicMock()
        self.client.search_pages.return_value = {"results": [_hit()]}
        self.client.extract_hits = lambda resp: resp.get("results", [])
        self.source = LocSource(client=self.client)

    def test_person_search_has_image_data(self) -> None:
        """Search results say there is an image, at full size."""
        match = self.source.search(_person())[0]
        self.assertEqual(image_state(match), IMAGE_YES)
        self.assertIn("pct:100", image_urls(match)[0])

    def test_no_image(self) -> None:
        """A page without an image says so."""
        self.client.search_pages.return_value = {"results": [_hit(image=False)]}
        match = self.source.search(_person())[0]
        self.assertEqual(image_state(match), IMAGE_NO)

    def test_citation_search_narrows_to_date(self) -> None:
        """The citation's date bounds the search; no date, no request."""
        adapter = LocCitationSource()
        query = CitationQuery(
            CitationHandle("c1"), date="1898-03-12", year=1898, people=[_person()]
        )
        found = adapter.search_citation(self.source, query)
        assert found is not None
        self.assertEqual(len(found), 1)
        kwargs = self.client.search_pages.call_args.kwargs
        self.assertEqual(
            (kwargs["start_year"], kwargs["end_year"]), ("1898-03-12",) * 2
        )
        query = CitationQuery(CitationHandle("c1"), year=1898, people=[_person()])
        adapter.search_citation(self.source, query)
        kwargs = self.client.search_pages.call_args.kwargs
        self.assertEqual((kwargs["start_year"], kwargs["end_year"]), ("1897", "1899"))
        calls = self.client.search_pages.call_count
        self.assertIsNone(
            adapter.search_citation(
                self.source, CitationQuery(CitationHandle("c1"), people=[_person()])
            )
        )
        self.assertEqual(self.client.search_pages.call_count, calls)

    def test_second_person_when_first_not_found(self) -> None:
        """Everyone on the citation is tried, in turn."""
        self.client.search_pages.side_effect = [{"results": []}, {"results": [_hit()]}]
        adapter = LocCitationSource()
        wife = RecordQuery(given="Mary", surnames=["Smith"], birth_year=1852)
        query = CitationQuery(
            CitationHandle("c1"), date="1898-03-12", people=[wife, _person()]
        )
        found = adapter.search_citation(self.source, query)
        assert found is not None
        self.assertEqual(len(found), 1)


# ------------------------------------------------------------
#
# FetchTest
#
# ------------------------------------------------------------
class FetchTest(unittest.TestCase):
    """LocCitationSource.fetch_record."""

    def test_fetch_page(self) -> None:
        """A cited page is fetched once and offered with its image."""
        client = MagicMock()
        client.fetch_page.return_value = {"item": _hit(), "resource": {"image": IIIF}}
        source = LocSource(client=client)
        key = (
            "https://chroniclingamerica.loc.gov/lccn/sn12345678/1898-03-12/ed-1/seq-4/"
        )
        match = LocCitationSource().fetch_record(source, key)
        assert match is not None
        self.assertEqual(match.key, key)
        self.assertIn("The Daily Herald", match.label)
        self.assertEqual(image_state(match), IMAGE_YES)
        client.fetch_page.assert_called_once_with(
            "https://www.loc.gov/resource/sn12345678/1898-03-12/ed-1/?sp=4"
        )

    def test_lccn_only_and_failure(self) -> None:
        """An LCCN costs no request; an unreachable site raises."""
        client = MagicMock()
        client.fetch_page.return_value = None
        source = LocSource(client=client)
        adapter = LocCitationSource()
        self.assertIsNone(adapter.fetch_record(source, "sn12345678"))
        client.fetch_page.assert_not_called()
        with self.assertRaises(RuntimeError):
            adapter.fetch_record(
                source, "https://www.loc.gov/resource/sn12345678/1898-03-12/ed-1/?sp=4"
            )


if __name__ == "__main__":
    unittest.main()
