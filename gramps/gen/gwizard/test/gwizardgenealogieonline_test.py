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
from typing import Any
from unittest.mock import MagicMock, patch

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, Date, Person
from ..gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceSignedOut,
    RecordSourceThrottled,
)
from ..gwizardgenealogieonline import (
    GENEALOGIEONLINE_ID_ATTRIBUTE,
    TOKEN_VARIABLE,
    GenealogieOnlineGWizard,
    GenealogieOnlineInterface,
    extract_genealogieonline_id,
    genealogieonline_date_to_gramps,
    get_genealogieonline_id,
    is_genealogieonline_id,
    split_gedcom_name,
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
        self.assertFalse(is_genealogieonline_id("I12345"))
        self.assertFalse(is_genealogieonline_id("not an id"))

        url = "https://www.genealogieonline.nl/stamboom-coret/I123.php"
        self.assertEqual(extract_genealogieonline_id(url), "stamboom-coret/I123")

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

    def test_gedcom_dates(self) -> None:
        """Verify the API's GEDCOM-style dates are read."""
        about = genealogieonline_date_to_gramps("ABT 1789")
        self.assertEqual(about.get_year(), 1789)
        self.assertEqual(about.get_modifier(), Date.MOD_ABOUT)
        exact = genealogieonline_date_to_gramps("09 APR 1843")
        self.assertEqual(exact.get_ymd(), (1843, 4, 9))

    def test_split_gedcom_name(self) -> None:
        """Verify the surname is what is between the slashes."""
        for name, parts in (
            ("Anna /Smit/", ("Anna", "Smit", "")),
            ("Jan Willem /van der Berg/ jr.", ("Jan Willem", "van der Berg", "jr.")),
            ("/Smit/", ("", "Smit", "")),
            ("Anna", ("Anna", "", "")),
        ):
            with self.subTest(name=name):
                self.assertEqual(split_gedcom_name(name), parts)

    @patch("requests.get")
    def test_individuals(self, mock_get: MagicMock) -> None:
        """Verify every page is read, by name, in the documented form."""

        def answer(_url: str, params: dict[str, Any], **_kwargs: Any) -> MagicMock:
            """Return one person per page, of two pages."""
            person = {
                "id": f"I{params['page']}",
                "gedcom_name": "Anna /Smit/",
                "birth_date": "ABT 1789",
                "url": f"https://www.genealogieonline.nl/tree-a/I{params['page']}.php",
            }
            response = MagicMock(status_code=200)
            response.json.return_value = {"total_pages": 2, "individuals": [person]}
            return response

        mock_get.side_effect = answer
        client = GenealogieOnlineInterface(access_token="test_token")
        found = client.get_individuals({"id": 595, "title": "Tree A"}, name="Smit")
        self.assertEqual([rec["id"] for rec in found], ["tree-a/I1", "tree-a/I2"])
        self.assertEqual(
            (found[0]["given_name"], found[0]["surname"]), ("Anna", "Smit")
        )
        self.assertEqual(found[0]["publication"], "Tree A")
        self.assertEqual(
            mock_get.call_args.args[0],
            "https://api.genealogieonline.nl/v1/publications/595/individuals",
        )
        self.assertEqual(mock_get.call_args.kwargs["params"]["gedcom_name"], "Smit")

    @patch("requests.get")
    def test_failures_raise(self, mock_get: MagicMock) -> None:
        """Verify a failed request is not "nothing found"."""
        client = GenealogieOnlineInterface(access_token="test_token")
        for status, error in (
            (401, RecordSourceSignedOut),
            (429, RecordSourceThrottled),
            (503, RecordSourceNoAnswer),
        ):
            mock_get.return_value = MagicMock(status_code=status, headers={})
            with self.subTest(status=status), self.assertRaises(error):
                client.get_publications()

    @patch.dict("os.environ", {TOKEN_VARIABLE: ""})
    @patch("requests.get")
    def test_no_token(self, mock_get: MagicMock) -> None:
        """Verify nothing is sent without a token."""
        with self.assertRaisesRegex(RecordSourceSignedOut, TOKEN_VARIABLE):
            GenealogieOnlineInterface().get_publications()
        mock_get.assert_not_called()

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

        # Merging saves what was chosen, and only that, in the tree.
        with DbTxn("Add target person", self.db) as trans:
            handle = self.db.add_person(Person(), trans)
        for resolutions, saved in (
            ({}, 0),
            ({"goid": "source", "birth_event": "source"}, 1),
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
            self.assertEqual(bool(get_genealogieonline_id(merged)), bool(saved))
