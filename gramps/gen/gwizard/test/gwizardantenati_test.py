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

"""Tests for Portail Antenati GWizard core implementation."""

import unittest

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
        self.assertTrue(is_antenati_ark("ark:/12648/ws93j2"))
        self.assertTrue(
            is_antenati_ark("https://antenati.cultura.gov.it/ark:/12648/ws93j2")
        )
        self.assertFalse(is_antenati_ark("not an ark"))

        url = "https://antenati.cultura.gov.it/ark:/12648/ws93j2"
        self.assertEqual(extract_antenati_ark(url), "ark:/12648/ws93j2")

        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType(ANTENATI_ID_ATTRIBUTE))
        attr.set_value("ark:/12648/ws93j2")
        person.add_attribute(attr)
        self.assertEqual(get_antenati_ark(person), "ark:/12648/ws93j2")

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

    def test_iiif_manifest_url(self) -> None:
        """Verify IIIF manifest URL construction."""
        client = AntenatiInterface()
        manifest_url = client.get_iiif_manifest_url("ark:/12648/ws93j2")
        self.assertEqual(
            manifest_url,
            "https://antenati.cultura.gov.it/ark:/12648/ws93j2/manifest",
        )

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
                "identifier": "ark:/12648/ws93j2",
                "url": "https://antenati.cultura.gov.it/ark:/12648/ws93j2",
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
        self.assertEqual(get_antenati_ark(p), "ark:/12648/ws93j2")
