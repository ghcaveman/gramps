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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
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
from gramps.gen.lib import Person, Name, Surname, EventType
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
        self.assertTrue(len(parsed["digital_objects"]) >= 1)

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
        self.assertIs(wizard.context["source_db"], wizard.db)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "Abraham")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Lincoln")

        # Verify in-memory repository and source
        repo = next(wizard.db.iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), LOC_REPOSITORY_NAME)

        source = next(wizard.db.iter_sources(), None)
        self.assertIsNotNone(source)
        assert source is not None
        self.assertEqual(source.get_title(), "The Evening Star")

        # Verify citation
        cit = next(wizard.db.iter_citations(), None)
        self.assertIsNotNone(cit)
        assert cit is not None
        self.assertIn("1865-04-15", cit.get_page())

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


if __name__ == "__main__":
    unittest.main()
