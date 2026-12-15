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


if __name__ == "__main__":
    unittest.main()
