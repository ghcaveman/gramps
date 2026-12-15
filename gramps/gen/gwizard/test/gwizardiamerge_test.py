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
from gramps.gen.gwizard.gwizardiamerge import (
    IA_ID_ATTRIBUTE,
    IA_REPOSITORY_NAME,
    IaCatalogInterface,
    IaGWizard,
    IaRecordAttacher,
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


if __name__ == "__main__":
    unittest.main()
