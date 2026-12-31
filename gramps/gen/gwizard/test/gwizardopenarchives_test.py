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

"""Tests for Open Archives GWizard core implementation."""

import unittest
from unittest.mock import MagicMock, patch

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceThrottled,
)
from ..gwizardopenarchives import (
    OPENARCHIVES_ID_ATTRIBUTE,
    OpenArchivesGWizard,
    OpenArchivesInterface,
    extract_openarchives_id,
    get_openarchives_id,
    is_openarchives_id,
    openarchives_date_to_gramps,
    records_from_a2a,
)

# The shape of Open Archives' "show" answer, with invented people.
A2A_RECORD = {
    "a2a_Person": [
        {
            "pid": "Person1",
            "a2a_PersonName": {
                "a2a_PersonNameFirstName": {"a2a_PersonNameFirstName": "Anna"},
                "a2a_PersonNamePrefixLastName": {"a2a_PersonNamePrefixLastName": "de"},
                "a2a_PersonNameLastName": {"a2a_PersonNameLastName": "Smit"},
            },
        },
        {
            "pid": "Person2",
            "a2a_PersonName": {
                "a2a_PersonNameFirstName": {"a2a_PersonNameFirstName": "Jan"},
                "a2a_PersonNameLastName": {"a2a_PersonNameLastName": "Smit"},
            },
        },
    ],
    "a2a_Event": {
        "eid": "Event1",
        "a2a_EventType": {"a2a_EventType": "Birth"},
        "a2a_EventDate": {
            "a2a_Year": {"a2a_Year": "1864"},
            "a2a_Month": {"a2a_Month": "11"},
            "a2a_Day": {"a2a_Day": "13"},
        },
        "a2a_EventPlace": {"a2a_Place": {"a2a_Place": "Leiden"}},
    },
    "a2a_RelationEP": [
        {"a2a_PersonKeyRef": "Person1", "a2a_RelationType": "Child"},
        {"a2a_PersonKeyRef": "Person2", "a2a_RelationType": "Father"},
    ],
}


class TestOpenArchivesCore(unittest.TestCase):
    """Test core Open Archives client and GWizard merge engine."""

    def setUp(self) -> None:
        """Set up in-memory target database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_id_functions(self) -> None:
        """Test identifier verification and extraction."""
        self.assertTrue(is_openarchives_id("elo:7dc7b95c-07a2-4fe8-85c0-e4c48a455911"))
        self.assertTrue(is_openarchives_id("7dc7b95c-07a2-4fe8-85c0-e4c48a455911"))
        self.assertFalse(is_openarchives_id("not an id"))

        url = "https://www.openarchieven.nl/elo:7dc7b95c-07a2-4fe8-85c0-e4c48a455911/en"
        self.assertEqual(
            extract_openarchives_id(url),
            "elo:7dc7b95c-07a2-4fe8-85c0-e4c48a455911",
        )

        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType(OPENARCHIVES_ID_ATTRIBUTE))
        attr.set_value("elo:12345")
        person.add_attribute(attr)
        self.assertEqual(get_openarchives_id(person), "elo:12345")

    def test_date_conversion(self) -> None:
        """Test converting dictionary and string dates to Gramps Date."""
        d1 = openarchives_date_to_gramps({"year": 1882, "month": 5, "day": 12})
        self.assertEqual(d1.get_year(), 1882)
        self.assertEqual(d1.get_month(), 5)
        self.assertEqual(d1.get_day(), 12)

        d2 = openarchives_date_to_gramps("1905")
        self.assertEqual(d2.get_year(), 1905)

    @patch("requests.get")
    def test_interface_search(self, mock_get: MagicMock) -> None:
        """Test OpenArchivesInterface search_person with mock response."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "response": {
                "docs": [
                    {
                        "personname": "Jacobus Bavelaar",
                        "eventdate": {"year": 1862},
                        "identifier": "elo:123",
                    }
                ]
            }
        }
        mock_get.return_value = mock_response

        client = OpenArchivesInterface()
        results = client.search_person(given_name="Jacobus", surname="Bavelaar")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["personname"], "Jacobus Bavelaar")

    @patch("requests.get")
    def test_search_filters(self, mock_get: MagicMock) -> None:
        """Test the filters are sent by the names version 1.0 of the API has."""
        mock_get.return_value = MagicMock(status_code=200)
        mock_get.return_value.json.return_value = {"response": {"docs": []}}
        client = OpenArchivesInterface()
        client.search_person("Jan", "Smit", archive=" ELO ", source_type="DTB Dopen")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["archive"], "elo")
        self.assertEqual(params["sourcetype"], "DTB Dopen")
        client.search_person("Jan", "Smit")
        params = mock_get.call_args.kwargs["params"]
        self.assertNotIn("archive", params)
        self.assertNotIn("sourcetype", params)

    @patch("requests.get")
    def test_failed_search_raises(self, mock_get: MagicMock) -> None:
        """Test a site that does not answer is not "nothing found"."""
        client = OpenArchivesInterface()
        mock_get.return_value = MagicMock(status_code=429, headers={})
        with self.assertRaises(RecordSourceThrottled):
            client.search_person("Jan", "Smit")
        mock_get.return_value = MagicMock(status_code=503, headers={})
        with self.assertRaises(RecordSourceNoAnswer):
            client.search_person("Jan", "Smit")
        answer = MagicMock(status_code=200)
        answer.json.return_value = {"error_code": 1, "error_description": "Bad name"}
        mock_get.return_value = answer
        with self.assertRaisesRegex(RuntimeError, "Bad name"):
            client.search_person("Jan", "Smit")

    @patch("requests.get")
    def test_get_record(self, mock_get: MagicMock) -> None:
        """Test a record is asked for with its archive and read per person."""
        mock_get.return_value = MagicMock(status_code=200)
        mock_get.return_value.json.return_value = [A2A_RECORD]
        client = OpenArchivesInterface()
        child, father = client.get_record("gld:1833")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual((params["archive"], params["identifier"]), ("gld", "1833"))
        self.assertEqual((child["first_name"], child["surname"]), ("Anna", "de Smit"))
        self.assertEqual(child["eventdate"]["year"], "1864")
        self.assertEqual(child["eventplace"], "Leiden")
        self.assertEqual(father["relationtype"], "Father")
        with self.assertRaises(RuntimeError):
            client.get_record("1833")

    def test_father_is_not_born_with_child(self) -> None:
        """Test only the child on a birth record gets the birth."""
        gwizard = OpenArchivesGWizard(self.db)
        records = records_from_a2a(A2A_RECORD, "gld:1833")
        gwizard.run_step("connect", records_data=records)
        types = [
            str(gwizard.incoming_db.get_event_from_handle(ref.ref).get_type())
            for person in gwizard.run_step("load")
            for ref in person.get_event_ref_list()
        ]
        self.assertEqual(types[0], "Birth")
        self.assertNotEqual(types[1], "Birth")

    def test_gwizard_load(self) -> None:
        """Test OpenArchivesGWizard loading records into transient database."""
        records = [
            {
                "personname": "Jacobus Bavelaar",
                "first_name": "Jacobus",
                "surname": "Bavelaar",
                "eventtype": "Birth",
                "eventdate": {"year": 1862, "month": 9, "day": 17},
                "eventplace": ["Leiden"],
                "identifier": "elo:7dc7b95c",
                "url": "https://www.openarchieven.nl/elo:7dc7b95c",
            }
        ]

        gwizard = OpenArchivesGWizard(self.db)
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

        loaded_person = people[0]
        self.assertEqual(loaded_person.get_primary_name().get_first_name(), "Jacobus")
        self.assertEqual(loaded_person.get_primary_name().get_surname(), "Bavelaar")
        self.assertEqual(get_openarchives_id(loaded_person), "elo:7dc7b95c")

        # Merging saves what was chosen, and only that, in the tree.
        with DbTxn("Add target person", self.db) as trans:
            handle = self.db.add_person(Person(), trans)
        for resolutions, saved in (
            ({}, 0),
            ({"osid": "source", "birth_event": "source"}, 1),
        ):
            self.assertTrue(
                gwizard.run_step(
                    "apply",
                    source_person_handle=loaded_person.handle,
                    target_person_handle=handle,
                    resolutions=resolutions,
                )
            )
            merged = self.db.get_person_from_handle(handle)
            self.assertEqual(len(merged.get_event_ref_list()), saved)
            self.assertEqual(bool(get_openarchives_id(merged)), bool(saved))
