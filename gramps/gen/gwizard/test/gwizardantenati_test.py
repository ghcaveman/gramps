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

"""Tests for Portale Antenati GWizard core implementation."""

import unittest

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, Person
from ..gwizardantenati import (
    ANTENATI_ID_ATTRIBUTE,
    AntenatiGWizard,
    AntenatiInterface,
    antenati_date_to_gramps,
    extract_antenati_ark,
    get_antenati_ark,
    is_antenati_ark,
    record_from_link,
)


class TestAntenatiCore(unittest.TestCase):
    """Test core Antenati interface and GWizard merge engine."""

    def setUp(self) -> None:
        """Set up in-memory target database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_ark_functions(self) -> None:
        """Verify ARK checking and extraction."""
        self.assertTrue(is_antenati_ark("ark:/12657/ws93j2"))
        self.assertTrue(
            is_antenati_ark("https://antenati.cultura.gov.it/ark:/12657/ws93j2")
        )
        self.assertFalse(is_antenati_ark("not an ark"))

        url = "https://antenati.cultura.gov.it/ark:/12657/ws93j2"
        self.assertEqual(extract_antenati_ark(url), "ark:/12657/ws93j2")

        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType(ANTENATI_ID_ATTRIBUTE))
        attr.set_value("ark:/12657/ws93j2")
        person.add_attribute(attr)
        self.assertEqual(get_antenati_ark(person), "ark:/12657/ws93j2")

    def test_date_conversion(self) -> None:
        """Verify converting date strings to Gramps Date."""
        d = antenati_date_to_gramps("1888")
        self.assertEqual(d.get_year(), 1888)

    def test_build_search_url(self) -> None:
        """Verify URL generation for Portale Antenati."""
        client = AntenatiInterface()
        url = client.build_search_url(
            cognome="Rossi",
            nome="Giuseppe",
            anno=1875,
            tipologia="nascita",
            comune="Palermo",
        )
        self.assertIn("cognome=Rossi", url)
        self.assertIn("nome=Giuseppe", url)
        self.assertIn("anno=1875", url)
        self.assertIn("tipologia=nascita", url)
        self.assertIn("comune=Palermo", url)

    def test_real_links(self) -> None:
        """Verify register and page links are read, and other archives' are not."""
        base = "https://antenati.cultura.gov.it/ark:/12657/an_ua19944535"
        ark = "ark:/12657/an_ua19944535"
        for link, expected in (
            (base, ark),
            (f"{base}/w9DWR8x", f"{ark}/w9DWR8x"),
            (f"{base}/?lang=en", ark),
            (f"{base}/manifest", ark),
            ("https://www.familysearch.org/ark:/61903/1:1:ABCD", None),
        ):
            with self.subTest(link=link):
                self.assertEqual(extract_antenati_ark(link), expected)

    def test_record_from_link(self) -> None:
        """Verify a record needs a real link: a search is not a record."""
        record = record_from_link("ark:/12657/an_ua1", "Rossi", "Giuseppe", 1875)
        self.assertEqual(record["identifier"], "ark:/12657/an_ua1")
        self.assertTrue(record["url"].endswith("/ark:/12657/an_ua1"))
        for link in ("", "search:Rossi_Giuseppe", AntenatiInterface.BASE_URL):
            with self.subTest(link=link), self.assertRaises(ValueError):
                record_from_link(link, "Rossi", "Giuseppe", 1875)

    def test_cited_record_has_no_invented_event(self) -> None:
        """Verify a record known only by its link brings no event."""
        gwizard = AntenatiGWizard(self.db)
        records = [record_from_link("ark:/12657/an_ua1")]
        gwizard.run_step("connect", records_data=records, nome="Anna", cognome="Rossi")
        person = gwizard.run_step("load")[0]
        self.assertEqual(person.get_event_ref_list(), [])
        self.assertEqual(person.get_primary_name().get_first_name(), "Anna")

    def test_gwizard_load(self) -> None:
        """Verify AntenatiGWizard loading records into transient database."""
        records = [
            {
                "title": "Rossi Giuseppe - Nascita 1875",
                "nome": "Giuseppe",
                "cognome": "Rossi",
                "anno": 1875,
                "tipologia": "Nascita",
                "comune": "Palermo",
                "identifier": "ark:/12657/ws93j2",
                "url": "https://antenati.cultura.gov.it/ark:/12657/ws93j2",
            }
        ]

        gwizard = AntenatiGWizard(self.db)
        connected = gwizard.run_step("connect", records_data=records)
        self.assertTrue(connected)

        people = gwizard.run_step("load")
        self.assertEqual(len(people), 1)

        source_db = gwizard.incoming_db
        self.assertIsNotNone(source_db)
        self.assertEqual(source_db.get_number_of_people(), 1)
        self.assertEqual(source_db.get_number_of_events(), 1)
        self.assertEqual(source_db.get_number_of_sources(), 1)
        self.assertEqual(source_db.get_number_of_citations(), 1)
        self.assertEqual(source_db.get_number_of_places(), 1)

        p = people[0]
        self.assertEqual(p.get_primary_name().get_first_name(), "Giuseppe")
        self.assertEqual(p.get_primary_name().get_surname(), "Rossi")
        self.assertEqual(get_antenati_ark(p), "ark:/12657/ws93j2")

        # Merging saves what was chosen, and only that, in the tree.
        with DbTxn("Add target person", self.db) as trans:
            handle = self.db.add_person(Person(), trans)
        for resolutions, saved in (
            ({}, 0),
            ({"antenati_ark": "source", "birth_event": "source"}, 1),
        ):
            self.assertTrue(
                gwizard.run_step(
                    "apply",
                    source_person_handle=p.handle,
                    target_person_handle=handle,
                    resolutions=resolutions,
                )
            )
            merged = self.db.get_person_from_handle(handle)
            self.assertEqual(len(merged.get_event_ref_list()), saved)
            self.assertEqual(bool(get_antenati_ark(merged)), bool(saved))
