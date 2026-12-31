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

"""Tests for Genealogie Online GWizard core implementation."""

import unittest
from unittest.mock import MagicMock, patch

from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, Person
from ..gwizardgenealogieonline import (
    GENEALOGIEONLINE_ID_ATTRIBUTE,
    GenealogieOnlineGWizard,
    GenealogieOnlineInterface,
    extract_genealogieonline_id,
    genealogieonline_date_to_gramps,
    get_genealogieonline_id,
    is_genealogieonline_id,
)


class TestGenealogieOnlineCore(unittest.TestCase):
    """Test core Genealogie Online interface and GWizard merge engine."""

    def setUp(self) -> None:
        """Set up in-memory target database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_id_functions(self) -> None:
        """Verify individual identifier checking and extraction."""
        self.assertTrue(is_genealogieonline_id("coret/I123"))
        self.assertTrue(is_genealogieonline_id("I12345"))
        self.assertFalse(is_genealogieonline_id("not an id"))

        url = "https://www.genealogieonline.nl/stamboom-coret/I123.php"
        self.assertEqual(extract_genealogieonline_id(url), "stamboom-coret/I123.php")

        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType(GENEALOGIEONLINE_ID_ATTRIBUTE))
        attr.set_value("coret/I123")
        person.add_attribute(attr)
        self.assertEqual(get_genealogieonline_id(person), "coret/I123")

    def test_date_conversion(self) -> None:
        """Verify converting date dict/strings to Gramps Date."""
        d = genealogieonline_date_to_gramps({"year": 1860, "month": 5, "day": 12})
        self.assertEqual(d.get_year(), 1860)
        self.assertEqual(d.get_month(), 5)
        self.assertEqual(d.get_day(), 12)

    @patch("requests.get")
    def test_interface_endpoints(self, mock_get: MagicMock) -> None:
        """Verify GenealogieOnlineInterface publications and individuals calls."""
        mock_resp_pubs = MagicMock()
        mock_resp_pubs.status_code = 200
        mock_resp_pubs.json.return_value = [{"id": "pub_1", "title": "Stamboom Coret"}]

        mock_resp_inds = MagicMock()
        mock_resp_inds.status_code = 200
        mock_resp_inds.json.return_value = [
            {"id": "I1", "given_name": "Jan", "surname": "Coret"}
        ]

        mock_get.side_effect = [mock_resp_pubs, mock_resp_inds]

        client = GenealogieOnlineInterface(access_token="test_token")
        pubs = client.get_publications()
        self.assertEqual(len(pubs), 1)
        self.assertEqual(pubs[0]["title"], "Stamboom Coret")

        inds = client.get_individuals("pub_1")
        self.assertEqual(len(inds), 1)
        self.assertEqual(inds[0]["given_name"], "Jan")

    def test_gwizard_load(self) -> None:
        """Verify GenealogieOnlineGWizard loading records into transient database."""
        records = [
            {
                "id": "coret/I1",
                "given_name": "Jan",
                "surname": "Coret",
                "gender": "male",
                "birth_date": "1860-05-12",
                "birth_place": "Rotterdam",
                "url": "https://www.genealogieonline.nl/stamboom-coret/I1.php",
                "images": ["https://images.genealogieonline.nl/coret/p1.jpg"],
            }
        ]

        gwizard = GenealogieOnlineGWizard(self.db)
        connected = gwizard.run_step(
            "connect",
            publication_id="stamboom-coret",
            publication_title="Stamboom Coret",
            records_data=records,
        )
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
        self.assertEqual(source_db.get_number_of_media(), 1)

        p = people[0]
        self.assertEqual(p.get_primary_name().get_first_name(), "Jan")
        self.assertEqual(p.get_primary_name().get_surname(), "Coret")
        self.assertEqual(get_genealogieonline_id(p), "coret/I1")
