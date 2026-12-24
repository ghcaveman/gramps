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
Unit tests for the NARA side of the Multi-Archive Citation Scan's image
search: image data from search results, citation searches by year and
fetching a cited NAID.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import copy
import unittest
from unittest.mock import Mock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citesearch import (
    IMAGE_NO,
    IMAGE_UNKNOWN,
    IMAGE_YES,
    CitationQuery,
    image_state,
    image_urls,
)
from gramps.gen.types import CitationHandle
from gramps.gen.gwizard.gwizardnaramerge import NaraCatalogInterface, image_data
from gramps.plugins.tool.gwizardnaracitesource import NaraCitationSource
from gramps.plugins.tool.gwizardnarasource import NaraSource
from gramps.plugins.tool.test.gwizardnarasource_test import _fixture


def _hit() -> dict:
    """The first record of the saved pension search."""
    return copy.deepcopy(
        _fixture("nara_search_pension.json")["body"]["hits"]["hits"][0]
    )


# ------------------------------------------------------------
#
# ImageDataTest
#
# ------------------------------------------------------------
class ImageDataTest(unittest.TestCase):
    """image_data."""

    def test_images_listed(self) -> None:
        """A record listing its pictures has images, in page order."""
        data = image_data(_hit())
        self.assertTrue(data["image"])
        self.assertEqual(len(data["image_urls"]), 2)
        self.assertTrue(data["image_urls"][0].endswith("00001.jpg"))

    def test_none_or_unknown(self) -> None:
        """An empty list means none; no list means unknown."""
        hit = _hit()
        hit["_source"]["record"]["digitalObjects"] = []
        self.assertEqual(image_data(hit), {"image": False})
        del hit["_source"]["record"]["digitalObjects"]
        self.assertEqual(image_data(hit), {})


# ------------------------------------------------------------
#
# NaraCitationScanTest
#
# ------------------------------------------------------------
class NaraCitationScanTest(unittest.TestCase):
    """NaraSource and NaraCitationSource for the citation scan."""

    def setUp(self) -> None:
        """A source on a client answering with the saved pension search."""
        self.client = Mock()
        self.client.search_records.return_value = _fixture("nara_search_pension.json")
        self.client.extract_hits.side_effect = NaraCatalogInterface.extract_hits
        self.source = NaraSource(client=self.client)
        self.person = RecordQuery(
            given="Mary", middle="", surnames=["Kreizer"], birth_year=1840
        )

    def test_search_results_carry_images(self) -> None:
        """Person search results say they have images."""
        matches = self.source.search(self.person)
        self.assertTrue(matches)
        self.assertEqual(image_state(matches[0]), IMAGE_YES)
        self.assertTrue(image_urls(matches[0]))

    def test_citation_search_by_year(self) -> None:
        """One request, bounded to the citation's year; no year, no request."""
        adapter = NaraCitationSource()
        query = CitationQuery(CitationHandle("c1"), year=1890, people=[self.person])
        found = adapter.search_citation(self.source, query)
        assert found is not None
        self.assertTrue(found)
        self.assertEqual(self.client.search_records.call_count, 1)
        kwargs = self.client.search_records.call_args.kwargs
        self.assertEqual((kwargs["start_year"], kwargs["end_year"]), ("1888", "1892"))
        self.assertIsNone(
            adapter.search_citation(
                self.source, CitationQuery(CitationHandle("c1"), people=[self.person])
            )
        )
        self.assertEqual(self.client.search_records.call_count, 1)

    def test_fetch_record(self) -> None:
        """A cited NAID is fetched with its images; a failure raises."""
        hit = _hit()
        naid = str(hit["_source"]["record"]["naId"])
        self.client.fetch_record.return_value = hit
        match = NaraCitationSource().fetch_record(self.source, naid)
        assert match is not None
        self.assertEqual(match.key, naid)
        self.assertIn(f"NAID {naid}", match.label)
        self.assertEqual(image_state(match), IMAGE_YES)
        self.client.fetch_record.return_value = None
        with self.assertRaises(RuntimeError):
            NaraCitationSource().fetch_record(self.source, naid)
        self.assertIsNone(NaraCitationSource().fetch_record(self.source, "abc"))

    def test_states(self) -> None:
        """Unknown and no-image records read as such."""
        hit = _hit()
        hit["_source"]["record"]["digitalObjects"] = []
        self.client.fetch_record.return_value = hit
        naid = str(hit["_source"]["record"]["naId"])
        match = NaraCitationSource().fetch_record(self.source, naid)
        assert match is not None
        self.assertEqual(image_state(match), IMAGE_NO)
        del hit["_source"]["record"]["digitalObjects"]
        match = NaraCitationSource().fetch_record(self.source, naid)
        assert match is not None
        self.assertEqual(image_state(match), IMAGE_UNKNOWN)


# ------------------------------------------------------------
#
# SiteDownTest
#
# ------------------------------------------------------------
class SiteDownTest(unittest.TestCase):
    """A maintenance page stops NARA for the rest of the scan."""

    def test_maintenance_page(self) -> None:
        """An HTML page where JSON is expected means the site is down."""
        page = Mock(status_code=200, headers={"Content-Type": "text/html"})
        self.assertTrue(NaraCatalogInterface.is_site_down(page))
        unavailable = Mock(status_code=503, headers={})
        self.assertTrue(NaraCatalogInterface.is_site_down(unavailable))
        answer = Mock(status_code=200, headers={"Content-Type": "application/json"})
        self.assertFalse(NaraCatalogInterface.is_site_down(answer))

    def test_search_and_fetch_raise_unavailable(self) -> None:
        """The source and the adapter raise RecordSourceUnavailable."""
        from gramps.plugins.tool.gwizardnarasource import RecordSourceUnavailable

        client = Mock()
        client.search_records.return_value = None
        client.fetch_record.return_value = None
        client.site_down = True
        source = NaraSource(client=client)
        person = RecordQuery(given="Mary", surnames=["Kreizer"], birth_year=1840)
        with self.assertRaises(RecordSourceUnavailable):
            source.search(person)
        with self.assertRaises(RecordSourceUnavailable):
            NaraCitationSource().fetch_record(source, "12345")
        client.site_down = False
        with self.assertRaises(RuntimeError) as caught:
            source.search(person)
        self.assertNotIsInstance(caught.exception, RecordSourceUnavailable)


if __name__ == "__main__":
    unittest.main()
