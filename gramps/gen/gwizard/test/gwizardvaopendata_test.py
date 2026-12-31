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

"""Unit tests for VA Nationwide Gravesite Locator GWizard and Open Data client."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import tempfile
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, AttributeType, EventType, Person, PlaceType
from ..gwizardvaopendata import (
    VA_ID_ATTRIBUTE,
    VAOpenDataGWizard,
    VAOpenDataInterface,
    extract_va_decedent_id,
    get_va_decedent_id,
    is_va_decedent_id,
    va_date_to_gramps,
)

SAMPLE_VA_RECORDS: list[dict[str, Any]] = [
    {
        "decedent_id": "8421099",
        "d_first_name": "JOHN",
        "d_mid_name": "PAUL",
        "d_last_name": "SMITH",
        "d_birth_date": "1920-04-15",
        "d_death_date": "1995-11-20",
        "cem_name": "NATIONAL MEMORIAL CEMETERY OF ARIZONA",
        "cem_addr_one": "23029 NORTH CAVE CREEK ROAD",
        "city": "PHOENIX",
        "state": "AZ",
        "section_id": "14",
        "row_num": "C",
        "site_num": "104",
        "branch": "US ARMY",
        "rank": "SGT",
        "war": "WORLD WAR II",
    },
    {
        "decedent_id": "8421100",
        "d_first_name": "MARY",
        "d_mid_name": "ANN",
        "d_last_name": "SMITH",
        "d_birth_date": "05/12/1922",
        "d_death_date": "10/08/2005",
        "cem_name": "NATIONAL MEMORIAL CEMETERY OF ARIZONA",
        "city": "PHOENIX",
        "state": "AZ",
        "section_id": "14",
        "row_num": "C",
        "site_num": "104",
        "relationship": "WIFE",
    },
]


# ------------------------------------------------------------
#
# TestVAOpenData
#
# ------------------------------------------------------------
class TestVAOpenData(unittest.TestCase):
    """Test VA Open Data identifiers, OData filter building, and GWizard loading."""

    def setUp(self) -> None:
        """Create test in-memory database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_id_helpers(self) -> None:
        """Test decedent identifier recognition and extraction."""
        self.assertTrue(is_va_decedent_id("8421099"))
        self.assertTrue(is_va_decedent_id("VA-8421099"))
        self.assertFalse(is_va_decedent_id(""))
        self.assertFalse(is_va_decedent_id("not-an-id"))

        self.assertEqual(extract_va_decedent_id("8421099"), "8421099")
        self.assertEqual(
            extract_va_decedent_id(
                "https://gravelocator.cem.va.gov/index.html?cemetery=&id=8421099"
            ),
            "8421099",
        )
        self.assertEqual(
            extract_va_decedent_id(
                "https://data.va.gov/resource/burial?decedent_id=8421099"
            ),
            "8421099",
        )
        self.assertEqual(
            extract_va_decedent_id("VA Decedent ID: 8421099 in plot 104"),
            "8421099",
        )

        p = Person()
        attr = Attribute()
        attr.set_type(AttributeType((AttributeType.CUSTOM, VA_ID_ATTRIBUTE)))
        attr.set_value("8421099")
        p.add_attribute(attr)
        self.assertEqual(get_va_decedent_id(p), "8421099")

    def test_date_conversion(self) -> None:
        """Test date string parsing for ISO and US dates."""
        d1 = va_date_to_gramps("1920-04-15")
        self.assertEqual(d1.get_year(), 1920)
        self.assertEqual(d1.get_month(), 4)
        self.assertEqual(d1.get_day(), 15)

        d2 = va_date_to_gramps("05/12/1922")
        self.assertEqual(d2.get_year(), 1922)
        self.assertEqual(d2.get_month(), 5)
        self.assertEqual(d2.get_day(), 12)

        d3 = va_date_to_gramps("1945")
        self.assertEqual(d3.get_year(), 1945)

        empty_date = va_date_to_gramps("")
        self.assertTrue(empty_date.is_empty())

    def test_odata_filter_construction(self) -> None:
        """Test constructing OData v4 $filter queries."""
        client = VAOpenDataInterface()
        f1 = client.build_odata_filter(
            last_name="Smith",
            first_name="John",
            state="PA",
            birth_year=1920,
            death_year=1995,
        )
        self.assertIn("d_last_name eq 'Smith'", f1)
        self.assertIn("startswith(d_first_name, 'John')", f1)
        self.assertIn("state eq 'PA'", f1)
        self.assertIn("year(d_birth_date) eq 1920", f1)
        self.assertIn("year(d_death_date) eq 1995", f1)

        f_id = client.build_odata_filter(decedent_id="8421099")
        self.assertEqual(f_id, "decedent_id eq 8421099")

        f_multi = client.build_odata_filter(state="PA, WV")
        self.assertIn("state eq 'PA' or state eq 'WV'", f_multi)

    def test_gwizard_load_and_merge(self) -> None:
        """Test loading VA records into in-memory source_db and applying merge."""
        gwizard = VAOpenDataGWizard(self.db)
        connected = gwizard.run_step("connect", records_data=SAMPLE_VA_RECORDS)
        self.assertTrue(connected)

        loaded_people = gwizard.run_step("load")
        self.assertEqual(len(loaded_people), 2)

        source_db = gwizard.incoming_db
        self.assertIsNotNone(source_db)
        assert source_db is not None

        people = list(source_db.iter_people())
        self.assertEqual(len(people), 2)

        p0 = people[0]
        self.assertEqual(p0.get_primary_name().get_first_name(), "JOHN PAUL")
        self.assertEqual(p0.get_primary_name().get_surname(), "SMITH")

        # Birth & Death
        b_ref = p0.get_birth_ref()
        self.assertIsNotNone(b_ref)
        assert b_ref is not None
        b_ev = source_db.get_event_from_handle(b_ref.ref)
        self.assertEqual(b_ev.get_date_object().get_year(), 1920)

        d_ref = p0.get_death_ref()
        self.assertIsNotNone(d_ref)
        assert d_ref is not None
        d_ev = source_db.get_event_from_handle(d_ref.ref)
        self.assertEqual(d_ev.get_date_object().get_year(), 1995)

        # Burial event with structured place
        bur_events = [
            source_db.get_event_from_handle(r.ref)
            for r in p0.get_event_ref_list()
            if source_db.get_event_from_handle(r.ref).get_type() == EventType.BURIAL
        ]
        self.assertEqual(len(bur_events), 1)
        bur_ev = bur_events[0]
        self.assertIn("Section 14", bur_ev.get_description())
        self.assertIn("Row C", bur_ev.get_description())
        self.assertIn("Site 104", bur_ev.get_description())

        # Verify cemetery place hierarchy
        self.assertIsNotNone(bur_ev.get_place_handle())
        cem_pl = source_db.get_place_from_handle(bur_ev.get_place_handle())
        self.assertEqual(str(cem_pl.get_type()), "Cemetery")
        self.assertEqual(
            cem_pl.get_name().get_value(), "NATIONAL MEMORIAL CEMETERY OF ARIZONA"
        )

        # Military service event
        mil_events = [
            source_db.get_event_from_handle(r.ref)
            for r in p0.get_event_ref_list()
            if source_db.get_event_from_handle(r.ref).get_type()
            == EventType.MILITARY_SERV
        ]
        self.assertEqual(len(mil_events), 1)
        self.assertIn("SGT", mil_events[0].get_description())
        self.assertIn("US ARMY", mil_events[0].get_description())

        # Decedent ID & URL
        self.assertEqual(get_va_decedent_id(p0), "8421099")
        urls = [u.get_path() for u in p0.get_url_list()]
        self.assertTrue(any("id=8421099" in u for u in urls))

        # Test apply
        with DbTxn("Add target person", self.db) as trans:
            target = Person()
            target.set_handle("target_handle")
            self.db.add_person(target, trans)

        applied = gwizard._apply(
            target_person_handle="target_handle",
            source_person_handle=p0.handle,
            resolutions={},
        )
        self.assertTrue(applied)
        updated_target = self.db.get_person_from_handle("target_handle")
        self.assertIsNotNone(updated_target)
        assert updated_target is not None
        self.assertEqual(get_va_decedent_id(updated_target), "8421099")

    def test_bulk_file_loading(self) -> None:
        """Test loading bulk CSV export file."""
        csv_content = (
            "decedent_id,d_first_name,d_mid_name,d_last_name,d_birth_date,d_death_date,cem_name,city,state,section_id,row_num,site_num\n"
            "990011,GEORGE,A,WASHINGTON,1925-01-01,1980-05-05,INDIANAPOLIS NATIONAL CEMETERY,INDIANAPOLIS,IN,B,2,42\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        ) as tf:
            tf.write(csv_content)
            temp_path = tf.name

        try:
            records = VAOpenDataInterface.load_file(temp_path)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["decedent_id"], "990011")
            self.assertEqual(records[0]["d_first_name"], "GEORGE")
            self.assertEqual(records[0]["cem_name"], "INDIANAPOLIS NATIONAL CEMETERY")
        finally:
            if os.path.isfile(temp_path):
                os.remove(temp_path)
