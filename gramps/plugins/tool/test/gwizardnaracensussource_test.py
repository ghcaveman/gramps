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
Tests for finding 1940 and 1950 census pages (gwizardnaracensus and
gwizardnaracensussource). Nothing is downloaded: the archives' lists are
made up here in their own format.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import io
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock
from urllib.parse import parse_qs, urlparse

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.constfunc import has_display
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_citationscan import read_citation
from gramps.gen.gwizard.gwizard_filemerge_citeids import ROUTE_NO, ROUTE_YES
from gramps.gen.gwizard.gwizard_filemerge_citesearch import image_urls
from gramps.gen.gwizard.gwizardnaracensus import (
    CensusClient,
    CensusPage,
    page_index,
    read_census_page,
)
from gramps.gen.user import User
from gramps.plugins.tool.gwizardnaracensussource import (
    SOURCE_ID,
    CensusCitationSource,
    CensusRecordSource,
    attach_page,
    load_on_reg,
)

T1940 = "1940 United States Federal Census"
T1950 = "1950 United States Federal Census"
P1940 = (
    "Year: 1940; Census Place: Springfield, Kent, Ohio; Roll: m-t0627-03706; "
    "Page: 12A; Enumeration District: 51-615"
)
P1950 = (
    "National Archives at Washington, DC; Washington, D.C.; Seventeenth Census "
    "of the United States, 1950; Year: 1950; Census Place: Springfield, Kent, "
    "Ohio; Roll: 86; Page: 3; Enumeration District: 46-367"
)
FOLDER_1950 = "1950census/111-Ohio/111-Ohio-002960"


# ------------------------------------------------------------
#
# FakeArchive
#
# ------------------------------------------------------------
class FakeArchive:
    """Answers like the archives' buckets for a few made-up files."""

    def __init__(self) -> None:
        """Two counties, a 1940 district of 26 images and a 1950 one of 12."""
        base = "population-schedules/oh/"
        self.files = {
            "1940": [
                base + "kent-county/ed/51-615/m-t0627-03706-%05d.jpg" % number
                for number in range(284, 310)
            ]
            + [
                base + "kent-county/ed/51-6150/m-t0627-03706-00900.jpg",
                base + "st.-clair-county/ed/9-1/m-t0627-00001-00005.jpg",
            ],
            "1950": [
                FOLDER_1950 + "/111-Ohio-002960-%04d.jpg" % number
                for number in range(1, 13)
            ],
        }
        self.index = {
            "state": "Ohio",
            "county/city": [
                {
                    "name": "Kent",
                    "enumeration": [
                        {
                            "ed": "46-367",
                            "roll": "86",
                            "schedule_image": {"folder": FOLDER_1950, "files": []},
                        }
                    ],
                }
            ],
        }
        self.asked: list[str] = []

    def __call__(self, request: Any, timeout: float = 0) -> io.BytesIO:
        """Answer a request, two results at a time."""
        url = urlparse(request.full_url)
        self.asked.append(request.full_url)
        year = url.netloc[len("nara-") :][:4]
        if url.path != "/":
            return io.BytesIO(json.dumps(self.index).encode())
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        prefix = query["prefix"]
        names = [name for name in self.files[year] if name.startswith(prefix)]
        tag, inner = "Contents", "Key"
        if query.get("delimiter"):
            tag, inner = "CommonPrefixes", "Prefix"
            names = sorted(
                {prefix + name[len(prefix) :].split("/")[0] + "/" for name in names}
            )
        start = int(query.get("continuation-token") or 0)
        shown = names[start : start + 20]
        more = (
            "<NextContinuationToken>%d</NextContinuationToken>" % (start + 20)
            if len(names) > start + 20
            else ""
        )
        items = "".join(
            "<%s><%s>%s</%s><Size>5</Size></%s>" % (tag, inner, name, inner, tag)
            for name in shown
        )
        return io.BytesIO(
            (
                '<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws'
                '.com/doc/2006-03-01/">%s%s</ListBucketResult>' % (items, more)
            ).encode()
        )


# ------------------------------------------------------------
#
# ReadCensusPageTest
#
# ------------------------------------------------------------
class ReadCensusPageTest(unittest.TestCase):
    """Reading the page out of a citation."""

    def test_ancestry_citations(self) -> None:
        """Ancestry's wording gives everything."""
        self.assertEqual(
            read_census_page(T1940, P1940),
            CensusPage("1940", "oh", "kent", "51-615", "12A"),
        )
        self.assertEqual(
            read_census_page(T1950, P1950),
            CensusPage("1950", "oh", "kent", "46-367", "3"),
        )

    def test_other_wording(self) -> None:
        """A FamilySearch-like citation is understood too."""
        found = read_census_page(
            "United States Census, 1940",
            "John Smith, Springfield, Kent County, Ohio; enumeration district "
            "(ED) 84-1604b, sheet 7A, Washington, D.C.: National Archives",
        )
        assert found is not None
        self.assertEqual(
            (found.state, found.county.split()[-1], found.district, found.page),
            ("oh", "kent", "84-1604B", "7A"),
        )

    def test_west_virginia_is_not_virginia(self) -> None:
        """The longer name of a state wins."""
        found = read_census_page(T1940, "West Virginia, ED 1-2, sheet 3B")
        assert found is not None
        self.assertEqual(found.state, "wv")

    def test_not_a_page_that_can_be_found(self) -> None:
        """Other years, other records and incomplete pages give nothing."""
        for title, page in (
            ("1930 United States Federal Census", P1940.replace("1940", "1930")),
            ("Ohio Death Certificates, 1940", "Page: 12A; ED 51-615"),
            (T1940, ""),
            (T1940, P1940.replace("Enumeration District: 51-615", "")),
            (T1940, P1940.replace("Page: 12A; ", "")),
            (T1940, P1940.replace("Ohio", "Atlantis")),
        ):
            with self.subTest(title=title, page=page):
                self.assertIsNone(read_census_page(title, page))

    def test_key_round_trip(self) -> None:
        """A key gives its page back; a NAID is no key."""
        page = read_census_page(T1940, P1940)
        assert page is not None
        self.assertEqual(CensusPage.from_key(page.key), page)
        self.assertIsNone(CensusPage.from_key("12345"))

    def test_page_index(self) -> None:
        """Sheets have two sides in 1940; a cover comes first in 1950."""
        for year, page, index in (
            ("1940", "1A", 0),
            ("1940", "3A", 4),
            ("1940", "12B", 23),
            ("1940", "61A", 25),
            ("1950", "3", 3),
            ("1950", "71", 25),
        ):
            with self.subTest(year=year, page=page):
                self.assertEqual(page_index(year, page, 26), index)


# ------------------------------------------------------------
#
# CensusSourceTest
#
# ------------------------------------------------------------
class CensusSourceTest(unittest.TestCase):
    """The scan's side: from a citation to its image."""

    def setUp(self) -> None:
        """Make a source that asks a made-up archive."""
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.archive = FakeArchive()
        self.adapter = self._adapter()
        self.source = CensusRecordSource()

    def _adapter(self) -> CensusCitationSource:
        """Return a new citation source with the test's folder."""
        return CensusCitationSource(CensusClient(self.archive, self.folder))

    def _read(self, title: str, page: str, picture: str = "") -> Any:
        """Return John Smith's citation as the scan reads it."""
        lines = ["0 HEAD", "1 CHAR UTF-8", "0 @I1@ INDI", "1 NAME John /Smith/"]
        lines += ["1 BIRT", "2 DATE 1900", "2 SOUR @S1@", "3 PAGE %s" % page]
        if picture:
            lines += ["3 OBJE", "4 FILE %s" % picture, "4 FORM jpg"]
        lines += ["0 @S1@ SOUR", "1 TITL %s" % title, "0 TRLR"]
        path = os.path.join(self.folder, "tree.ged")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        self.db = cast(Any, import_as_dict(path, User()))
        self.addCleanup(self.db.close)
        (handle_,) = list(self.db.iter_citation_handles())
        return read_citation(self.db, handle_, {SOURCE_ID: self.adapter})

    def _fetch(self, item: Any) -> Any:
        """Fetch the record the citation names."""
        (key,) = item.record_keys[SOURCE_ID]
        return self.adapter.fetch_record(self.source, key)

    def test_1940_page(self) -> None:
        """Sheet 12A is the 23rd image of its district, and no other's."""
        item = self._read(T1940, P1940)
        self.assertEqual(self.adapter.route(item), ROUTE_YES)
        match = self._fetch(item)
        (url,) = image_urls(match)
        self.assertTrue(url.endswith("/ed/51-615/m-t0627-03706-00306.jpg"), url)
        self.assertIn("23 of 26", match.label)

    def test_1950_page(self) -> None:
        """Page 3 is the fourth image; the state's index is read once."""
        item = self._read(T1950, P1950)
        (url,) = image_urls(self._fetch(item))
        self.assertTrue(url.endswith("-002960-0004.jpg"), url)
        self.adapter = self._adapter()
        self._fetch(item)
        read = [asked for asked in self.archive.asked if "metadata" in asked]
        self.assertEqual(len(read), 1)

    def test_county_with_a_dot(self) -> None:
        """St. Clair is found under the archives' spelling."""
        page = "Census Place: Troy, Saint Clair, Ohio; Page: 1A; "
        for county in ("St. Clair", "St Clair", "Saint Clair"):
            with self.subTest(county=county):
                item = self._read(
                    T1940,
                    page.replace("Saint Clair", county) + "Enumeration District: 9-1",
                )
                self.assertIsNotNone(self._fetch(item))

    def test_unknown_district(self) -> None:
        """A district the archives do not have gives no record."""
        item = self._read(T1940, P1940.replace("51-615", "51-999"))
        self.assertIsNone(self._fetch(item))

    def test_unreachable_archive_raises(self) -> None:
        """No answer is not 'nothing found', so it is asked again later."""
        item = self._read(T1940, P1940)
        client = CensusClient(mock.Mock(side_effect=OSError("down")), self.folder)
        self.adapter = CensusCitationSource(client)
        with self.assertRaises(OSError):
            self._fetch(item)

    def test_other_citations_are_left_alone(self) -> None:
        """A citation of something else is not asked about."""
        item = self._read("Example Church Records", "Page 3")
        self.assertEqual(item.record_keys, {})
        self.assertEqual(self.adapter.route(item), ROUTE_NO)

    def test_attach_fills_the_missing_file(self) -> None:
        """The image takes the place of the citation's missing file."""
        item = self._read(T1940, P1940, "/gone/1940 Census(430).jpg")
        self.assertEqual(len(item.missing_media), 1)
        page = CensusPage.from_key(item.record_keys[SOURCE_ID][0])
        assert page is not None
        images = self.adapter.client.find(page)
        assert images is not None
        picture = os.path.join(self.folder, "preview.jpg")
        with open(picture, "wb") as handle:
            handle.write(b"\xff\xd8\xff picture")
        media_dir = os.path.join(self.folder, "media")
        os.makedirs(media_dir)
        self.db.set_mediapath(media_dir)
        with mock.patch(
            "gramps.gen.gwizard.gwizard_filemerge_imagefetch.staging_dir",
            return_value=os.path.join(self.folder, "staging"),
        ):
            attach_page(self.db, item, images, images.index, picture)
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.handle, item.missing_media[0].handle)
        full = os.path.join(media_dir, media.get_path())
        self.assertTrue(os.path.isfile(full), full)
        self.assertTrue(os.path.isfile(picture))

    @unittest.skipUnless(has_display(), "needs a display")
    def test_choosing_another_page(self) -> None:
        """The preview opens at the likely page; the one chosen is attached."""
        item = self._read(T1940, P1940)
        dialog = mock.Mock()
        dialog.run_preview.return_value = 23
        preview = "gramps.gui.gwizard.gwizard_filemerge_imagepreview."
        with (
            mock.patch(preview + "ImagePreviewDialog", return_value=dialog) as made,
            mock.patch(preview + "PREVIEW_CACHE.get", return_value="page.jpg"),
            mock.patch(
                "gramps.plugins.tool.gwizardnaracensussource.attach_page"
            ) as attached,
        ):
            state = cast(Any, SimpleNamespace(db=self.db))
            key = item.record_keys[SOURCE_ID][0]
            self.assertTrue(self.adapter.open_for_citation(state, None, item, key))
            dialog.run_preview.return_value = None
            self.assertFalse(self.adapter.open_for_citation(state, None, item, key))
        self.assertEqual(len(made.call_args.args[0]), 26)
        self.assertEqual(dialog.show_index.call_args.args[0], 22)
        attached.assert_called_once()
        self.assertEqual(attached.call_args.args[3:], (23, "page.jpg"))

    def test_registration(self) -> None:
        """Each category gets its own half of the source."""
        (record,) = load_on_reg(
            None, None, SimpleNamespace(category="GWizardRecordSource")
        )
        (citation,) = load_on_reg(
            None, None, SimpleNamespace(category="GWizardCitationSource")
        )
        self.assertIsInstance(record, CensusRecordSource)
        self.assertIsInstance(citation, CensusCitationSource)
        self.assertTrue(record.citations_only)
        self.assertEqual(record.available(), (True, ""))


if __name__ == "__main__":
    unittest.main()
