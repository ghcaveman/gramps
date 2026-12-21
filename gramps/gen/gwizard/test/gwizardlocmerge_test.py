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

"""Unit tests for Chronicling America Library of Congress merge backend."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import tempfile
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import EventType, Media, Name, Person, Surname
from gramps.gen.gwizard.gwizardlocmerge import (
    LCCN_ATTRIBUTE,
    LOC_REPOSITORY_NAME,
    LOC_URL_ATTRIBUTE,
    LocCatalogInterface,
    LocGWizard,
    LocRecordAttacher,
    format_size,
    parse_loc_date,
)


# ------------------------------------------------------------
#
# TestGwLocMerge
#
# ------------------------------------------------------------
class TestGwLocMerge(unittest.TestCase):
    """Test suite for LocCatalogInterface, LocGWizard, and LocRecordAttacher."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_format_size(self) -> None:
        """Test file size formatting."""
        self.assertEqual(format_size(0), "")
        self.assertEqual(format_size(500), "500 B")
        self.assertEqual(format_size(2048), "2.0 KB")
        self.assertEqual(format_size(1048576 * 3), "3.0 MB")

    def test_parse_loc_date(self) -> None:
        """Test parsing date string into Gramps Date object."""
        d1 = parse_loc_date("1924-11-20")
        self.assertIsNotNone(d1)
        assert d1 is not None
        self.assertEqual(d1.get_year(), 1924)
        self.assertEqual(d1.get_month(), 11)
        self.assertEqual(d1.get_day(), 20)

        d2 = parse_loc_date("1865")
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertEqual(d2.get_year(), 1865)

    def test_loc_catalog_parse_record(self) -> None:
        """Test parse_record normalizes raw hit from Chronicling America."""
        raw_hit = {
            "title": "Image 6 of Imperial Valley press (El Centro, Calif.), November 20, 1924",
            "date": "1924-11-20",
            "number_lccn": ["sn92070146"],
            "shelf_id": 6,
            "location_city": ["el centro"],
            "location_state": ["california"],
            "url": "https://www.loc.gov/resource/sn92070146/1924-11-20/ed-1/?sp=6",
            "image_url": [
                "https://tile.loc.gov/image-services/iiif/service:ndnp/full/pct:12.5/0/default.jpg",
            ],
            "description": ["6 PURPORTED LOVE AFFAIRS OF WOODROW WILSON"],
        }
        parsed = LocCatalogInterface.parse_record(raw_hit)
        self.assertEqual(parsed["lccn"], "sn92070146")
        self.assertEqual(parsed["newspaper_title"], "Imperial Valley press")
        self.assertEqual(parsed["date_str"], "1924-11-20")
        self.assertEqual(parsed["page"], 6)
        self.assertEqual(parsed["state"], ["california"])
        self.assertEqual(parsed["city"], ["el centro"])
        self.assertEqual(len(parsed["digital_objects"]), 1)
        # The page is saved at full size, not at the search result's size.
        self.assertEqual(
            parsed["digital_objects"][0]["url"],
            "https://tile.loc.gov/image-services/iiif/service:ndnp"
            "/full/pct:100/0/default.jpg",
        )
        # A name of its own: a small copy saved earlier is not reused.
        self.assertEqual(
            parsed["digital_objects"][0]["filename"],
            "sn92070146_19241120_p6_full.jpg",
        )

    def test_captcha_page_counts_as_rate_limit(self) -> None:
        """An HTML page in place of JSON is loc.gov's rate-limit block."""
        usage = MagicMock()
        usage.blocked.return_value = False
        client = LocCatalogInterface(usage=usage)
        client.MIN_GAP_SECONDS = 0.0
        client.session = MagicMock()
        client.session.get.return_value = MagicMock(
            status_code=200, headers={"Content-Type": "text/html"}, text="captcha"
        )
        self.assertIsNone(client.search_pages("John Smith"))
        self.assertEqual(usage.record.call_args.args[1], 429)

    def test_no_request_while_blocked(self) -> None:
        """While blocked, no request is sent (it would extend the block)."""
        usage = MagicMock()
        usage.blocked.return_value = True
        client = LocCatalogInterface(usage=usage)
        client.session = MagicMock()
        self.assertIsNone(client.search_pages("John Smith"))
        client.session.get.assert_not_called()

    def test_loc_gwizard_load(self) -> None:
        """Test LocGWizard loading hits into in-memory Gramps database."""
        raw_hit = {
            "title": "Image 1 of The Evening Star (Washington, D.C.), April 15, 1865",
            "date": "1865-04-15",
            "number_lccn": ["sn83045462"],
            "shelf_id": 1,
            "partof_title": ["The Evening Star"],
            "url": "https://www.loc.gov/resource/sn83045462/1865-04-15/ed-1/?sp=1",
            "description": [
                "President Abraham Lincoln assassinated at Ford's Theatre."
            ],
        }
        wizard = LocGWizard(self.db)
        connected = wizard.connect(query="Abraham Lincoln", hits=[raw_hit])
        self.assertTrue(connected)

        people = wizard.load()
        self.assertTrue(len(people) >= 1)
        # The pages load into their own database; the tree is untouched.
        self.assertIs(wizard.db, self.db)
        self.assertIsNot(wizard.context["source_db"], self.db)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "Abraham")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Lincoln")

        # Verify in-memory repository and source
        repo = next(wizard.context["source_db"].iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), LOC_REPOSITORY_NAME)

        source = next(wizard.context["source_db"].iter_sources(), None)
        self.assertIsNotNone(source)
        assert source is not None
        self.assertEqual(source.get_title(), "The Evening Star")

        # Verify citation
        cit = next(wizard.context["source_db"].iter_citations(), None)
        self.assertIsNotNone(cit)
        assert cit is not None
        self.assertIn("1865-04-15", cit.get_page())

        wizard.close()

    def test_loc_gwizard_load_person_from_page(self) -> None:
        """The incoming person carries the page's name and dates only."""
        raw_hit = {
            "title": "Image 3 of The Gazette (Erie, Pa.), June 5, 1912",
            "date": "1912-06-05",
            "number_lccn": ["sn12345678"],
            "shelf_id": 3,
            "partof_title": ["The Gazette"],
            "url": "https://www.loc.gov/resource/sn12345678/1912-06-05/ed-1/?sp=3",
            "description": ["The funeral of John Smith, aged 72, will be held."],
        }
        wizard = LocGWizard(self.db)
        wizard.connect(
            query="John Smith",
            hits=[raw_hit],
            person={
                "given": "John",
                "surname": "Smith",
                "birth_year": 1840,
                "death_year": 1912,
                "snippet": "The funeral of John Smith, aged 72",
            },
        )
        person = wizard.load()[0]
        source_db = wizard.context["source_db"]
        birth = source_db.get_event_from_handle(person.get_birth_ref().ref)
        self.assertEqual(birth.get_date_object().get_year(), 1840)
        death = source_db.get_event_from_handle(person.get_death_ref().ref)
        self.assertEqual(death.get_date_object().get_year(), 1912)
        # The page's date is not turned into an event of its own.
        self.assertEqual(len(person.get_event_ref_list()), 2)
        citation = next(source_db.iter_citations())
        note = source_db.get_note_from_handle(citation.get_note_list()[0])
        self.assertIn("The funeral of John Smith, aged 72", note.get())
        wizard.close()

    def test_loc_gwizard_load_headline_stranger_not_used(self) -> None:
        """With a person to merge, other names on the page are not loaded."""
        raw_hit = {
            "title": "The Gazette, June 5, 1912",
            "date": "1912-06-05",
            "number_lccn": ["sn12345678"],
            "description": ["Death of Thomas Miller. John Smith attended."],
        }
        wizard = LocGWizard(self.db)
        wizard.connect(
            query="John Smith",
            hits=[raw_hit],
            person={"given": "John", "surname": "Smith"},
        )
        people = wizard.load()
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0].get_primary_name().get_first_name(), "John")
        wizard.close()

    def test_loc_record_attacher(self) -> None:
        """Test LocRecordAttacher attaching record to existing Person."""
        # Create person in active DB
        person = Person()
        name = Name()
        name.set_first_name("Thomas")
        s = Surname()
        s.set_surname("Miller")
        name.add_surname(s)
        person.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            p_handle = self.db.add_person(person, trans)

        parsed = {
            "title": "The Gazette, March 4, 1912",
            "newspaper_title": "The Gazette",
            "date_str": "1912-03-04",
            "year": 1912,
            "page": 2,
            "lccn": "sn84024345",
            "web_url": "https://www.loc.gov/resource/sn84024345/1912-03-04/ed-1/?sp=2",
            "ocr_text": ["Obituary of Thomas Miller, aged 80, who died yesterday."],
            "digital_objects": [],
        }

        # Mock session to avoid actual network download
        mock_session = MagicMock()
        attacher = LocRecordAttacher(self.db, session=mock_session)

        # Review
        review = attacher.review(p_handle, parsed)
        self.assertFalse(review.citation_on_person)

        # Attach
        res = attacher.attach_record(
            person_handle=p_handle,
            parsed=parsed,
            event_type=EventType(EventType.DEATH),
        )
        self.assertTrue(res.repository_created)
        self.assertTrue(res.source_created)
        self.assertTrue(res.citation_created)
        self.assertTrue(res.person_linked)
        self.assertTrue(res.event_created)

        # Verify DB contents
        updated_person = self.db.get_person_from_handle(p_handle)
        self.assertTrue(len(updated_person.get_citation_list()) >= 1)
        self.assertIsNotNone(updated_person.get_death_ref())

        cit = self.db.get_citation_from_handle(res.citation_handle)
        self.assertIsNotNone(cit)
        assert cit is not None
        lccn_attrs = [
            str(a.get_value())
            for a in cit.get_attribute_list()
            if str(a.get_type()) == LCCN_ATTRIBUTE
        ]
        self.assertIn("sn84024345", lccn_attrs)

    def test_page_linked_at_a_reduced_size_is_recognised(self) -> None:
        """A page an earlier version linked small is not added again."""
        small = "https://tile.loc.gov/image-services/iiif/a/full/pct:25/0/default.jpg"
        parsed = LocCatalogInterface.parse_record(
            {
                "title": "The Gazette",
                "date": "1912-03-04",
                "number_lccn": ["sn12345678"],
                "shelf_id": 2,
                "image_url": [small],
            }
        )
        media = Media()
        media.set_path(small)
        with DbTxn("Add", self.db) as trans:
            person_handle = self.db.add_person(Person(), trans)
            media_handle = self.db.add_media(media, trans)
        session = MagicMock()
        attacher = LocRecordAttacher(self.db, session=session)
        images = attacher.review(person_handle, parsed).images
        self.assertEqual(images[0].media_handle, media_handle)
        result = attacher.attach_record(person_handle, parsed, images_to_attach=images)
        self.assertEqual((result.media_added, result.media_linked), (0, 1))
        session.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
