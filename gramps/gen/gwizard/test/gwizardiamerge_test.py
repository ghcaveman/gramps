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

"""Unit tests for Internet Archive merge backend."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import json
import tempfile
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

import requests

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import Person, Name, Surname, EventType
from gramps.gen.gwizard.gwizardiamerge import (
    IA_ID_ATTRIBUTE,
    PAGE_KEY,
    IA_REPOSITORY_NAME,
    IaCatalogInterface,
    IaGWizard,
    IaPagesError,
    IaRecordAttacher,
    IaTemporaryError,
    format_size,
    parse_ia_date,
)


# ------------------------------------------------------------
#
# TestGwIaMerge
#
# ------------------------------------------------------------
class TestGwIaMerge(unittest.TestCase):
    """Test suite for IaCatalogInterface, IaGWizard, and IaRecordAttacher."""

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
        self.assertEqual(format_size(1048576 * 5), "5.0 MB")

    def test_parse_ia_date(self) -> None:
        """Test parsing dates."""
        d1 = parse_ia_date("1908-05-10")
        self.assertIsNotNone(d1)
        assert d1 is not None
        self.assertEqual(d1.get_year(), 1908)

        d2 = parse_ia_date("1850")
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertEqual(d2.get_year(), 1850)

    def test_ia_catalog_parse_record(self) -> None:
        """Test parse_record normalizes raw search doc."""
        raw_doc = {
            "identifier": "vitalrecordsofli00linco",
            "title": "Vital records of Lincoln, Massachusetts, to the year 1850",
            "creator": "Lincoln, Mass. [from old catalog]",
            "date": "1908",
            "publisher": "Boston, Mass., Pub. by the New-England historic genealogical society",
            "description": ["Vital records of Lincoln to 1850."],
        }
        parsed = IaCatalogInterface.parse_record(raw_doc)
        self.assertEqual(parsed["identifier"], "vitalrecordsofli00linco")
        self.assertEqual(parsed["year"], 1908)
        self.assertEqual(
            parsed["web_url"], "https://archive.org/details/vitalrecordsofli00linco"
        )
        self.assertTrue(len(parsed["digital_objects"]) >= 1)

    def test_extract_fulltext_hits(self) -> None:
        """Full-text hits become item dicts carrying their passages."""
        response = {
            "response": {
                "body": {
                    "hits": {
                        "total": 1,
                        "returned": 1,
                        "hits": [
                            {
                                "fields": {
                                    "identifier": "smithfamilyrec00smit",
                                    "title": "The Smith family record",
                                    "year": 1916,
                                    "collection": ["allen_county"],
                                },
                                "highlight": {"text": ["{{{John Smith}}}, b. 1837"]},
                            },
                            {"fields": {}},
                        ],
                    }
                }
            }
        }
        hits = IaCatalogInterface.extract_fulltext_hits(response)
        assert hits is not None
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["snippets"], ["{{{John Smith}}}, b. 1837"])
        parsed = IaCatalogInterface.parse_record(hits[0])
        self.assertEqual(parsed["year"], 1916)
        self.assertEqual(parsed["snippets"], ["{{{John Smith}}}, b. 1837"])
        self.assertIsNone(IaCatalogInterface.extract_fulltext_hits({"error": "x"}))

    def test_search_fulltext_failure_returns_none(self) -> None:
        """A failed full-text search returns None so callers can fall back."""
        client = IaCatalogInterface(usage=MagicMock(**{"blocked.return_value": False}))
        client.session = MagicMock()
        client.session.get.return_value = MagicMock(status_code=503, text="busy")
        self.assertIsNone(client.search_fulltext('"John Smith"'))

    def test_search_fulltext_temporary_failure(self) -> None:
        """With raise_temporary, failures worth asking again about are raised."""
        client = IaCatalogInterface(usage=MagicMock(**{"blocked.return_value": False}))
        client.session = MagicMock()
        answers: list[tuple[Any, bool]] = [
            (requests.ReadTimeout("slow"), False),
            (requests.ConnectionError("offline"), False),
            ([MagicMock(status_code=503, text="busy")], False),
            ([MagicMock(status_code=429, text="slow down")], True),
        ]
        for answer, paused in answers:
            client.session.get.side_effect = answer
            with self.assertRaises(IaTemporaryError) as caught:
                client.search_fulltext('"John Smith"', raise_temporary=True)
            self.assertEqual(caught.exception.paused, paused)

        # The service being gone or refusing the query is not temporary.
        client.session.get.side_effect = [MagicMock(status_code=404, text="gone")]
        self.assertIsNone(client.search_fulltext('"John Smith"', raise_temporary=True))

        # Without raise_temporary a timeout still returns None.
        client.session.get.side_effect = requests.ReadTimeout("slow")
        self.assertIsNone(client.search_fulltext('"John Smith"'))

    def test_ia_gwizard_load(self) -> None:
        """Test IaGWizard loading hits into in-memory Gramps database."""
        raw_doc = {
            "identifier": "lincolngenealogy00linc",
            "title": "Lincoln Genealogy",
            "creator": "Waldo Lincoln",
            "date": "1923",
            "description": ["Family history of Lincoln descendants."],
        }
        wizard = IaGWizard(self.db)
        connected = wizard.connect(query="Waldo Lincoln", hits=[raw_doc])
        self.assertTrue(connected)

        people = wizard.load()
        self.assertTrue(len(people) >= 1)
        self.assertIs(wizard.context["source_db"], wizard.db)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "Waldo")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Lincoln")

        # Verify repository and source
        repo = next(wizard.db.iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), IA_REPOSITORY_NAME)

        source = next(wizard.db.iter_sources(), None)
        self.assertIsNotNone(source)
        assert source is not None
        self.assertEqual(source.get_title(), "Lincoln Genealogy")

        wizard.close()

    def test_ia_gwizard_load_person_from_passage(self) -> None:
        """The incoming person carries the passage's name and dates only."""
        raw_doc = {
            "identifier": "smithfamilyrec00smit",
            "title": "The Smith family record",
            "date": "1916",
            "snippets": ["{{{John Smith}}}, son of William, b. Aug. 30, 1837"],
        }
        wizard = IaGWizard(self.db)
        wizard.connect(
            query="John Smith",
            hits=[raw_doc],
            person={"given": "John", "surname": "Smith", "birth_year": 1837},
        )
        person = wizard.load()[0]
        self.assertEqual(person.get_primary_name().get_first_name(), "John")
        birth = wizard.db.get_event_from_handle(person.get_birth_ref().ref)
        self.assertEqual(birth.get_date_object().get_year(), 1837)
        self.assertIsNone(person.get_death_ref())
        # The 1916 publication date is not an event of the person.
        years = [
            wizard.db.get_event_from_handle(ref.ref).get_date_object().get_year()
            for ref in person.get_event_ref_list()
        ]
        self.assertNotIn(1916, years)
        citation = next(wizard.db.iter_citations())
        note = wizard.db.get_note_from_handle(citation.get_note_list()[0])
        self.assertIn("John Smith, son of William", note.get())
        self.assertNotIn("{{{", note.get())
        wizard.close()

    def test_ia_record_attacher(self) -> None:
        """Test IaRecordAttacher attaching record to existing Person."""
        person = Person()
        name = Name()
        name.set_first_name("Samuel")
        s = Surname()
        s.set_surname("Lincoln")
        name.add_surname(s)
        person.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            p_handle = self.db.add_person(person, trans)

        parsed = {
            "title": "History of Hingham, Massachusetts",
            "date_str": "1893",
            "year": 1893,
            "identifier": "historyofhingham01hing",
            "creator_str": "Hingham Committee",
            "web_url": "https://archive.org/details/historyofhingham01hing",
            "description": [
                "Historical accounts of early settlers including Samuel Lincoln."
            ],
            "digital_objects": [],
        }

        mock_session = MagicMock()
        attacher = IaRecordAttacher(self.db, session=mock_session)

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
        ia_attrs = [
            str(a.get_value())
            for a in cit.get_attribute_list()
            if str(a.get_type()) == IA_ID_ATTRIBUTE
        ]
        self.assertIn("historyofhingham01hing", ia_attrs)


# Replies in the shape Internet Archive gives: scans 0, 3 and 4 are not shown.
_SCANDATA = (
    "<book><pageData>"
    + "".join(
        f'<page leafNum="{leaf}"><addToAccessFormats>'
        f"{str(leaf not in (0, 3, 4)).lower()}</addToAccessFormats></page>"
        for leaf in range(9)
    )
    + "</pageData></book>"
)
_INSIDE = {
    "indexed": True,
    "matches": [
        {
            "text": "See  <IA_FTS_MATCH>John  Smith</IA_FTS_MATCH>,  Jr.",
            "par": [{"page": 7, "page_width": 1762, "l": 1, "t": 2, "r": 3, "b": 4}],
        },
        {"text": "a scan nobody sees", "par": [{"page": 3}]},
    ],
}


# ------------------------------------------------------------
#
# TestBookPages
#
# ------------------------------------------------------------
class TestBookPages(unittest.TestCase):
    """Test finding, citing and saving the page of a book."""

    def setUp(self) -> None:
        """Make a client whose requests are answered here."""
        self.volumes = ["smithbook"]
        self.details: dict[str, Any] = {}
        self.urls: list[tuple[str, Any]] = []
        self.client = IaCatalogInterface(usage=MagicMock())
        self.client.usage.blocked = MagicMock(return_value=False)  # type: ignore
        self.client.session = MagicMock(get=MagicMock(side_effect=self._answer))
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)

    def _answer(self, url: str, params: Any = None, **_kwargs: Any) -> Any:
        """Answer one request."""
        self.urls.append((url, params))
        reply: Any = None
        if "/metadata/" in url:
            reply = {
                "server": "ia1.us.archive.org",
                "dir": "/5/items/smithbook",
                "metadata": self.details,
                "files": [{"name": f"{name}_djvu.xml"} for name in self.volumes],
            }
        elif "inside.php" in url:
            wanted = params["doc"] == self.volumes[-1] and params["q"] == '"John Smith"'
            reply = _INSIDE if wanted else {"matches": []}
        elif url.endswith("_page_numbers.json"):
            reply = {
                "pages": [
                    {"leafNum": 7, "pageNumber": "12"},
                    {"leafNum": 8, "pageNumber": ""},
                ]
            }
        text = _SCANDATA if reply is None else json.dumps(reply)
        answer = MagicMock(status_code=200, content=text.encode())
        answer.json.return_value = reply
        answer.iter_content.return_value = [b"picture"]
        return answer

    def test_pages_are_asked_for_by_scan(self) -> None:
        """The search's scan number is kept, though scans are not shown."""
        pages = self.client.find_pages("smithbook", ["John Smith", "Smith John"])
        self.assertEqual(pages.leaves, [1, 2, 5, 6, 7, 8])
        self.assertEqual(pages.texts, {7: "See John Smith, Jr."})
        self.assertEqual(
            pages.image_url(7),
            "https://archive.org/download/smithbook/page/leaf7_w2000.jpg",
        )
        self.assertEqual(
            pages.web_url(7), "https://archive.org/details/smithbook/page/n4"
        )
        self.assertEqual(pages.label(7), "Page 12 (scan 7)")
        self.assertEqual(pages.label(8), "Scan 8")
        self.assertEqual(len(self.urls), 5)

    def test_volume_with_the_name_is_used(self) -> None:
        """An item of several volumes gives the one that has the name."""
        self.volumes = ["volume 1", "volume 2"]
        pages = self.client.find_pages("smithbook", ["John Smith"])
        self.assertEqual(pages.volume, "volume 2")
        self.assertIn("/smithbook/volume%202/page/leaf7", pages.image_url(7))
        self.assertEqual(pages.page(7)["key"], "volume 2/leaf7")

    def test_books_that_cannot_be_shown(self) -> None:
        """Borrow-only books and items without scans say why, and no more."""
        self.details = {"access-restricted-item": "true"}
        with self.assertRaisesRegex(IaPagesError, "borrowed"):
            self.client.find_pages("smithbook", ["John Smith"])
        self.assertEqual(len(self.urls), 1)
        # One that does not say so refuses the search instead.
        self.details = {}
        refused = MagicMock(status_code=403)
        session: Any = self.client.session
        answer = session.get.side_effect
        session.get.side_effect = lambda url, **kwargs: (
            refused if "inside.php" in url else answer(url, **kwargs)
        )
        with self.assertRaisesRegex(IaPagesError, "borrowed"):
            self.client.find_pages("smithbook", ["John Smith"])
        session.get.side_effect = answer
        self.volumes = []
        with self.assertRaises(IaPagesError):
            self.client.find_pages("smithbook", ["John Smith"])

    def test_search_hits_say_when_a_book_is_borrow_only(self) -> None:
        """The collections in a search hit tell lending books apart."""
        for collection, expected in (
            (["internetarchivebooks", "printdisabled", "inlibrary"], True),
            ("inlibrary", True),
            (["allen_county", "genealogy"], False),
            (None, False),
        ):
            with self.subTest(collection=collection):
                parsed = IaCatalogInterface.parse_record(
                    {"identifier": "smithbook", "collection": collection}
                )
                self.assertEqual(parsed["borrow_only"], expected)

    def _parsed(self, leaf: int | None) -> dict[str, Any]:
        """Return the book as a search hit, with a page chosen."""
        hit: dict[str, Any] = {"identifier": "smithbook", "title": "Smith Book"}
        if leaf is not None:
            pages = self.client.find_pages("smithbook", ["John Smith"])
            hit[PAGE_KEY] = pages.page(leaf)
        return IaCatalogInterface.parse_record(hit)

    def test_attach_saves_and_cites_the_page(self) -> None:
        """Each page has a citation; the same page is not cited twice."""
        with DbTxn("Add", self.db) as trans:
            handles = [self.db.add_person(Person(), trans) for _number in range(4)]
        attacher = IaRecordAttacher(self.db, session=self.client.session)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(attacher, "download_folder", return_value=folder),
        ):
            cited = []
            for handle, leaf in zip(handles, (7, 7, 8, None)):
                parsed = self._parsed(leaf)
                images = attacher.review(handle, parsed).images
                result = attacher.attach_record(handle, parsed, images_to_attach=images)
                cited.append(result.citation_handle)
        self.assertEqual(cited[0], cited[1])
        self.assertEqual(len(set(cited)), 3)
        citation = self.db.get_citation_from_handle(cited[0])
        self.assertEqual(citation.get_page(), "Page 12 (scan 7), Identifier smithbook")
        values = [str(a.get_value()) for a in citation.get_attribute_list()]
        self.assertIn("https://archive.org/details/smithbook/page/n4", values)
        note = self.db.get_note_from_handle(citation.get_note_list()[0])
        self.assertIn("See John Smith, Jr.", note.get())
        media = self.db.get_media_from_handle(citation.get_media_list()[0].ref)
        self.assertTrue(media.get_path().endswith("smithbook_leaf7.jpg"))
        self.assertEqual(self.db.get_number_of_media(), 3)
        # One source for the book, whatever the page.
        self.assertEqual(self.db.get_number_of_sources(), 1)

    def test_merge_cites_the_page(self) -> None:
        """The merge window's citation is for the page chosen."""
        pages = self.client.find_pages("smithbook", ["John Smith"])
        hit = {
            "identifier": "smithbook",
            "title": "Smith Book",
            PAGE_KEY: pages.page(7),
        }
        wizard = IaGWizard(self.db)
        wizard.connect(query="John Smith", hits=[hit])
        wizard.load()
        source_db = wizard.context["source_db"]
        citation = next(source_db.iter_citations())
        self.assertIn("Page 12", citation.get_page())
        self.assertEqual(
            [m.get_path() for m in source_db.iter_media()], [pages.image_url(7)]
        )
        wizard.close()


if __name__ == "__main__":
    unittest.main()
