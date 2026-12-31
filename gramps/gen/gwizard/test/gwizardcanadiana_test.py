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

"""Tests for Canadiana GWizard core implementation."""

import unittest
from unittest.mock import MagicMock, patch

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceThrottled,
)
from ..gwizardcanadiana import (
    CANADIANA_ID_ATTRIBUTE,
    CanadianaGWizard,
    CanadianaInterface,
    extract_canadiana_id,
    get_canadiana_id,
    is_canadiana_id,
)

SAMPLE_HTML = """
<section class="search-item">
  <h3>
    <a href="https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217">
      British Military and Naval records. C-4217
    </a>
  </h3>
  <div>732 images, 0 with full-text search</div>
  <div class="collapse">
    <dl>
      <dt>Identifier</dt>
      <dd>C-4217<br>lac_reel_c4217</dd>
      <dt>Document source</dt>
      <dd>Library and Archives Canada</dd>
    </dl>
  </div>
</section>
"""


class TestCanadianaCore(unittest.TestCase):
    """Test core Canadiana client and GWizard merge engine."""

    def setUp(self) -> None:
        """Set up in-memory target database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_id_functions(self) -> None:
        """Verify reel identifier checking and extraction."""
        self.assertTrue(is_canadiana_id("C-4217"))
        self.assertTrue(is_canadiana_id("lac_reel_c4217"))
        self.assertTrue(is_canadiana_id("oocihm.lac_reel_c4217"))
        self.assertFalse(is_canadiana_id("not an id"))

        url = "https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217/1"
        self.assertEqual(extract_canadiana_id(url), "oocihm.lac_reel_c4217")

        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType(CANADIANA_ID_ATTRIBUTE))
        attr.set_value("C-4217")
        person.add_attribute(attr)
        self.assertEqual(get_canadiana_id(person), "C-4217")

    def test_parse_search_html(self) -> None:
        """Verify parsing structured record items from search results HTML."""
        client = CanadianaInterface()
        records = client.parse_search_html(SAMPLE_HTML)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertIn("British Military", rec["title"])
        self.assertEqual(rec["identifier"], "C-4217")
        self.assertEqual(rec["image_count"], 732)
        self.assertEqual(rec["document_source"], "Library and Archives Canada")

    @patch("requests.get")
    def test_interface_search(self, mock_get: MagicMock) -> None:
        """Verify CanadianaInterface search_records with mock request."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_HTML
        mock_get.return_value = mock_response

        client = CanadianaInterface()
        results = client.search_records("Military")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["identifier"], "C-4217")

    @patch("requests.get")
    def test_failed_search_raises(self, mock_get: MagicMock) -> None:
        """Verify a site that does not answer is not "nothing found"."""
        client = CanadianaInterface()
        mock_get.return_value = MagicMock(status_code=429, headers={"Retry-After": "9"})
        with self.assertRaises(RecordSourceThrottled) as caught:
            client.search_records("Military")
        self.assertIsNotNone(caught.exception.retry_after)
        mock_get.return_value = MagicMock(status_code=503, headers={})
        with self.assertRaises(RecordSourceNoAnswer):
            client.search_records("Military")
        mock_get.side_effect = ConnectionError("down")
        with self.assertRaises(RecordSourceNoAnswer):
            client.search_records("Military")

    def test_title_is_not_a_name(self) -> None:
        """Verify a reel's title does not become the person's name."""
        records = [{"title": "Militia rolls : 1812", "identifier": "C-4217"}]
        gwizard = CanadianaGWizard(self.db)
        gwizard.run_step("connect", records_data=records)
        name = gwizard.run_step("load")[0].get_primary_name()
        self.assertEqual((name.get_first_name(), name.get_surname()), ("", ""))

    def test_gwizard_load(self) -> None:
        """Verify CanadianaGWizard loading records into in-memory transient database."""
        records = [
            {
                "title": "Paroisse de Saint-Roch : registres 1820-1840",
                "given_name": "Joseph",
                "surname": "Tremblay",
                "identifier": "lac_reel_c4217",
                "url": "https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217",
                "images": ["https://image-uab.canadiana.ca/iiif/2/sample/default.jpg"],
            }
        ]

        gwizard = CanadianaGWizard(self.db)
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
        self.assertEqual(source_db.get_number_of_media(), 1)

        p = people[0]
        self.assertEqual(p.get_primary_name().get_first_name(), "Joseph")
        self.assertEqual(p.get_primary_name().get_surname(), "Tremblay")
        self.assertEqual(get_canadiana_id(p), "lac_reel_c4217")

        # Merging saves what was chosen, and only that, in the tree.
        with DbTxn("Add target person", self.db) as trans:
            handle = self.db.add_person(Person(), trans)
        event = p.get_event_ref_list()[0].ref
        for resolutions, saved in (
            ({}, 0),
            ({"canid": "source", f"event:{event}": "source"}, 1),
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
            self.assertEqual(bool(get_canadiana_id(merged)), bool(saved))
