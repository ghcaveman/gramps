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

"""Unit tests for Europeana merge backend."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import tempfile
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import EventType, Media, Name, Person, Surname
from gramps.gen.gwizard.gwizardeuropeanamerge import (
    EUROPEANA_ID_ATTRIBUTE,
    EUROPEANA_REPOSITORY_NAME,
    EuropeanaCatalogInterface,
    EuropeanaGWizard,
    EuropeanaRecordAttacher,
    format_size,
    parse_europeana_date,
)


# ------------------------------------------------------------
#
# TestGwEuropeanaMerge
#
# ------------------------------------------------------------
class TestGwEuropeanaMerge(unittest.TestCase):
    """Test suite for EuropeanaCatalogInterface, EuropeanaGWizard, and EuropeanaRecordAttacher."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_format_size(self) -> None:
        """Test formatting sizes."""
        self.assertEqual(format_size(0), "")
        self.assertEqual(format_size(1024), "1.0 KB")
        self.assertEqual(format_size(1048576 * 2), "2.0 MB")

    def test_parse_europeana_date(self) -> None:
        """Test parsing dates."""
        d1 = parse_europeana_date(["1750-07-28"])
        self.assertIsNotNone(d1)
        assert d1 is not None
        self.assertEqual(d1.get_year(), 1750)

        d2 = parse_europeana_date("1685")
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertEqual(d2.get_year(), 1685)

    def test_europeana_catalog_parse_record(self) -> None:
        """Test parse_record normalizes raw Europeana hit."""
        raw_hit = {
            "id": "/9200518/ark__12148_btv1b84516187",
            "title": ["Portrait of Johann Sebastian Bach"],
            "dcCreator": ["Haussmann, Elias Gottlob"],
            "year": ["1750"],
            "country": ["France"],
            "dataProvider": ["Bibliothèque nationale de France"],
            "guid": "https://www.europeana.eu/item/9200518/ark__12148_btv1b84516187",
            "edmPreview": ["https://api.europeana.eu/thumbnail/test.jpg"],
            "dcDescription": ["Oil painting of J.S. Bach."],
        }
        parsed = EuropeanaCatalogInterface.parse_record(raw_hit)
        self.assertEqual(parsed["id"], "/9200518/ark__12148_btv1b84516187")
        self.assertEqual(parsed["title"], "Portrait of Johann Sebastian Bach")
        self.assertEqual(parsed["year"], 1750)
        self.assertEqual(parsed["data_provider"], "Bibliothèque nationale de France")
        self.assertEqual(parsed["country"], ["France"])
        self.assertTrue(len(parsed["digital_objects"]) >= 1)

    def test_europeana_gwizard_load(self) -> None:
        """Test EuropeanaGWizard loading hits into in-memory database."""
        raw_hit = {
            "id": "/123/item_456",
            "title": ["Johann Sebastian Bach Letter"],
            "year": ["1730"],
            "dcDescription": ["Autograph letter from J.S. Bach."],
            "dataProvider": ["Leipzig City Archive"],
        }
        wizard = EuropeanaGWizard(self.db)
        connected = wizard.connect(query="Johann Sebastian Bach", hits=[raw_hit])
        self.assertTrue(connected)

        people = wizard.load()
        self.assertTrue(len(people) >= 1)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "Johann")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Bach")

        # Keep the target DB on the wizard and expose the incoming DB to merge
        # dialogs through the shared context.
        self.assertIs(wizard.db, self.db)
        source_db = wizard.context["source_db"]
        self.assertIsNot(source_db, self.db)
        repo = next(source_db.iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), EUROPEANA_REPOSITORY_NAME)

        wizard.close()

    def test_europeana_record_attacher(self) -> None:
        """Test EuropeanaRecordAttacher attaching record to existing Person."""
        person = Person()
        name = Name()
        name.set_first_name("Johann")
        s = Surname()
        s.set_surname("Bach")
        name.add_surname(s)
        person.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            p_handle = self.db.add_person(person, trans)

        parsed = {
            "id": "/9200518/rec42",
            "title": "Johann Sebastian Bach in Leipzig",
            "date_str": "1723",
            "year": 1723,
            "data_provider": "Saxon State Archive",
            "web_url": "https://www.europeana.eu/item/9200518/rec42",
            "description": ["Documents related to cantor Johann Sebastian Bach."],
            "digital_objects": [],
        }

        mock_session = MagicMock()
        attacher = EuropeanaRecordAttacher(self.db, session=mock_session)

        review = attacher.review(p_handle, parsed)
        self.assertFalse(review.citation_on_person)

        res = attacher.attach_record(
            person_handle=p_handle,
            parsed=parsed,
            event_type=EventType(EventType.RESIDENCE),
        )
        self.assertTrue(res.repository_created)
        self.assertTrue(res.source_created)
        self.assertTrue(res.citation_created)
        self.assertTrue(res.person_linked)
        self.assertTrue(res.event_created)

        cit = self.db.get_citation_from_handle(res.citation_handle)
        self.assertIsNotNone(cit)
        assert cit is not None
        eu_attrs = [
            str(a.get_value())
            for a in cit.get_attribute_list()
            if str(a.get_type()) == EUROPEANA_ID_ATTRIBUTE
        ]
        self.assertIn("/9200518/rec42", eu_attrs)

    FULL = "https://archive.example.org/scan/12.jpg"
    SMALL = "https://api.europeana.eu/thumbnail/12.jpg"

    def _hit(self, **changes: Any) -> dict[str, Any]:
        """Return a search hit with a full image, free to save."""
        return {
            "id": "/1/a",
            "title": ["Smith, Mary"],
            "type": "IMAGE",
            "rights": ["http://creativecommons.org/publicdomain/mark/1.0/"],
            "edmIsShownBy": [self.FULL],
            "edmPreview": [self.SMALL],
            **changes,
        }

    def _media(self, **changes: Any) -> dict[str, Any]:
        """Return the image of a parsed hit."""
        parsed = EuropeanaCatalogInterface.parse_record(self._hit(**changes))
        return parsed["digital_objects"][0]

    def test_full_image_is_used(self) -> None:
        """The archive's file is used when it is an image or a PDF."""
        media = self._media()
        self.assertEqual((media["url"], media["preview_url"]), (self.FULL, self.SMALL))
        self.assertEqual(media["filename"], "_1_a_full.jpg")
        self.assertTrue(media["download"])
        self.assertFalse(
            self._media(rights=["http://rightsstatements.org/vocab/InC/1.0/"])[
                "download"
            ]
        )
        pdf = self._media(edmIsShownBy=["https://example.org/a.pdf"], type="TEXT")
        self.assertEqual(pdf["mime_type"], "application/pdf")
        for changes in (
            {"edmIsShownBy": ["https://example.org/a.mp4"]},
            {"edmIsShownBy": ["https://example.org/play?id=1"], "type": "SOUND"},
            {"edmIsShownBy": None},
        ):
            with self.subTest(changes=changes):
                media = self._media(**changes)
                self.assertEqual(media["url"], self.SMALL)
                self.assertTrue(media["download"])

    def test_search_asks_for_the_full_image(self) -> None:
        """The profile asked for has the full image's address."""
        client = EuropeanaCatalogInterface(api_key="key", usage=MagicMock())
        client.session = MagicMock()
        with patch.object(client, "_paused", return_value=False):
            client.search_records("Mary Smith")
        params = client.session.get.call_args.kwargs["params"]
        self.assertEqual(params["profile"], "rich")

    def _attach(self, session: Any, small_in_tree: bool = False, **changes: Any) -> Any:
        """Attach a hit's image to a new person; return (result, media)."""
        parsed = EuropeanaCatalogInterface.parse_record(self._hit(**changes))
        with DbTxn("Add", self.db) as trans:
            handle = self.db.add_person(Person(), trans)
            if small_in_tree:
                media = Media()
                media.set_path(self.SMALL)
                self.db.add_media(media, trans)
        attacher = EuropeanaRecordAttacher(self.db, session=session)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(attacher, "download_folder", return_value=folder),
        ):
            images = attacher.review(handle, parsed).images
            result = attacher.attach_record(handle, parsed, images_to_attach=images)
        return result, list(self.db.iter_media())

    @staticmethod
    def _session(**types: str) -> Any:
        """Return a session answering with a type per host ('' is a 404)."""

        def get(url: str, **_kwargs: Any) -> Any:
            """Answer one request."""
            kind = types["full" if "archive" in url else "small"]
            reply = MagicMock(
                status_code=200 if kind else 404, headers={"Content-Type": kind}
            )
            reply.iter_content.return_value = [b"data"]
            return reply

        return MagicMock(get=MagicMock(side_effect=get))

    def test_attach_saves_the_full_image(self) -> None:
        """The full image is saved, or the small copy when it is gone."""
        _result, media = self._attach(
            self._session(full="image/jpeg", small="image/jpeg")
        )
        self.assertTrue(media[0].get_path().endswith("_1_a_full.jpg"))

    def test_attach_falls_back_to_the_small_copy(self) -> None:
        """A dead link or a web page gives the small copy instead."""
        for number, kind in enumerate(("", "text/html"), 1):
            result, media = self._attach(
                self._session(full=kind, small="image/jpeg"), id=f"/1/{number}"
            )
            self.assertEqual(result.downloaded, 1)
            self.assertTrue(
                any(m.get_path().endswith(f"_1_{number}.jpg") for m in media)
            )

    def test_attach_links_restricted_images(self) -> None:
        """An image whose rights do not allow saving is linked only."""
        session = self._session(full="image/jpeg", small="image/jpeg")
        result, media = self._attach(session, rights=["https://example.org/InC/"])
        session.get.assert_not_called()
        self.assertEqual(media[0].get_path(), self.FULL)
        self.assertEqual((result.downloaded, result.failed), (0, []))

    def test_small_copy_in_the_tree_is_recognised(self) -> None:
        """An image an earlier version linked small is not added again."""
        session = self._session(full="image/jpeg", small="image/jpeg")
        result, media = self._attach(session, small_in_tree=True)
        self.assertEqual((len(media), result.media_linked), (1, 1))
        session.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
