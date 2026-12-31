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

"""Unit tests for USGenWeb cemetery transcriptions GWizard and parser."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Event,
    EventRef,
    EventType,
    Person,
    Place,
    PlaceName,
    PlaceRef,
    PlaceType,
)
from ..gwizardusgenweb import (
    USGENWEB_ID_ATTRIBUTE,
    USGenWebGWizard,
    USGenWebInterface,
    extract_usgenweb_id,
    get_usgenweb_id,
    is_usgenweb_id,
    parse_cemetery_html,
    usgenweb_date_to_gramps,
)

SAMPLE_HTML_TABLE = """
<html>
<body>
<h2>Spring Grove Cemetery Inscriptions</h2>
<table border="1">
  <tr>
    <th>Deceased Name</th>
    <th>Birth Date</th>
    <th>Death Date</th>
    <th>Cemetery</th>
    <th>Inscription / Remarks</th>
  </tr>
  <tr>
    <td>SMITH, John P.</td>
    <td>1845-03-10</td>
    <td>1912-11-04</td>
    <td>Spring Grove Cemetery</td>
    <td>Co. H 12th PA Cav. Rest in peace.</td>
  </tr>
  <tr>
    <td>SMITH, Mary Ellen</td>
    <td>04/18/1850</td>
    <td>09/22/1925</td>
    <td>Spring Grove Cemetery</td>
    <td>Wife of John P. Smith</td>
  </tr>
</table>
</body>
</html>
"""


# ------------------------------------------------------------
#
# TestUSGenWeb
#
# ------------------------------------------------------------
class TestUSGenWeb(unittest.TestCase):
    """Test USGenWeb identifiers, HTML parser, and GWizard loading."""

    def setUp(self) -> None:
        """Create test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_id_helpers(self) -> None:
        """Test identifier recognition and extraction."""
        self.assertTrue(is_usgenweb_id("usgw:pagenweb.org/lancaster/cemetery"))
        self.assertTrue(is_usgenweb_id("https://www.ohgenweb.org/cuyahoga/cem/"))
        self.assertFalse(is_usgenweb_id(""))
        self.assertFalse(is_usgenweb_id("https://example.com/cemetery"))

        self.assertEqual(
            extract_usgenweb_id(
                "https://www.pagenweb.org/~chester/cemetery/oakhill.html"
            ),
            "usgw:www.pagenweb.org/~chester/cemetery/oakhill.html",
        )
        self.assertEqual(
            extract_usgenweb_id("USGenWeb Record: lancaster:cem12"),
            "usgw:lancaster:cem12",
        )

        p = Person()
        attr = Attribute()
        attr.set_type(AttributeType((AttributeType.CUSTOM, USGENWEB_ID_ATTRIBUTE)))
        attr.set_value("usgw:allegheny:123")
        p.add_attribute(attr)
        self.assertEqual(get_usgenweb_id(p), "usgw:allegheny:123")

    def test_date_conversion(self) -> None:
        """Test cemetery date parsing for ISO and US dates."""
        d1 = usgenweb_date_to_gramps("1845-03-10")
        self.assertEqual(d1.get_year(), 1845)
        self.assertEqual(d1.get_month(), 3)
        self.assertEqual(d1.get_day(), 10)

        d2 = usgenweb_date_to_gramps("04/18/1850")
        self.assertEqual(d2.get_year(), 1850)
        self.assertEqual(d2.get_month(), 4)
        self.assertEqual(d2.get_day(), 18)

        d3 = usgenweb_date_to_gramps("1912")
        self.assertEqual(d3.get_year(), 1912)

        d_empty = usgenweb_date_to_gramps("Unknown")
        self.assertTrue(d_empty.is_empty())

    def test_parse_cemetery_html(self) -> None:
        """Test extracting records from an HTML table."""
        records = parse_cemetery_html(
            SAMPLE_HTML_TABLE,
            source_url="https://www.pagenweb.org/~lancaster/cemetery/spring_grove.html",
            default_cemetery="Spring Grove Cemetery",
            county="Lancaster",
            state="PA",
        )
        self.assertEqual(len(records), 2)

        r0 = records[0]
        self.assertEqual(r0["surname"], "SMITH")
        self.assertEqual(r0["given_name"], "John P.")
        self.assertEqual(r0["birth_date"], "1845-03-10")
        self.assertEqual(r0["death_date"], "1912-11-04")
        self.assertEqual(r0["cemetery_name"], "Spring Grove Cemetery")
        self.assertIn("12th PA Cav", r0["inscription"])
        self.assertEqual(r0["county"], "Lancaster")
        self.assertEqual(r0["state"], "PA")

    def test_gwizard_load_and_merge(self) -> None:
        """Test loading cemetery records into source_db and merging."""
        records = [
            {
                "identifier": "usgw:sample1",
                "surname": "SMITH",
                "given_name": "John P.",
                "birth_date": "1845-03-10",
                "death_date": "1912-11-04",
                "cemetery_name": "Spring Grove Cemetery",
                "inscription": "Co. H 12th PA Cav.",
                "county": "Lancaster",
                "state": "PA",
                "url": "https://www.pagenweb.org/~lancaster/cemetery/spring_grove.html",
            }
        ]

        gwizard = USGenWebGWizard(self.db)
        connected = gwizard.run_step("connect", records_data=records)
        self.assertTrue(connected)

        loaded_people = gwizard.run_step("load")
        self.assertEqual(len(loaded_people), 1)

        source_db = gwizard.incoming_db
        self.assertIsNotNone(source_db)
        assert source_db is not None

        p0 = loaded_people[0]
        self.assertEqual(p0.get_primary_name().get_first_name(), "John P.")
        self.assertEqual(p0.get_primary_name().get_surname(), "SMITH")

        # Events
        b_ref = p0.get_birth_ref()
        self.assertIsNotNone(b_ref)
        assert b_ref is not None
        b_ev = source_db.get_event_from_handle(b_ref.ref)
        self.assertEqual(b_ev.get_date_object().get_year(), 1845)

        d_ref = p0.get_death_ref()
        self.assertIsNotNone(d_ref)
        assert d_ref is not None
        d_ev = source_db.get_event_from_handle(d_ref.ref)
        self.assertEqual(d_ev.get_date_object().get_year(), 1912)

        bur_events = [
            source_db.get_event_from_handle(r.ref)
            for r in p0.get_event_ref_list()
            if source_db.get_event_from_handle(r.ref).get_type() == EventType.BURIAL
        ]
        self.assertEqual(len(bur_events), 1)
        bur_ev = bur_events[0]
        self.assertIsNotNone(bur_ev.get_place_handle())
        cem_pl = source_db.get_place_from_handle(bur_ev.get_place_handle())
        self.assertEqual(str(cem_pl.get_type()), "Cemetery")
        self.assertEqual(cem_pl.get_name().get_value(), "Spring Grove Cemetery")

        # Citation has inscription transcript note
        cit_list = p0.get_citation_list()
        self.assertEqual(len(cit_list), 1)
        cit = source_db.get_citation_from_handle(cit_list[0])
        note_list = cit.get_note_list()
        self.assertEqual(len(note_list), 1)
        note = source_db.get_note_from_handle(note_list[0])
        self.assertIn("12th PA Cav", note.get())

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
        self.assertEqual(get_usgenweb_id(updated_target), "usgw:sample1")

    def test_detect_tree_counties(self) -> None:
        """Test auto-detecting (county, state) pairs from places."""
        with DbTxn("Add Places", self.db) as trans:
            us_p = Place()
            us_p.set_type(PlaceType(PlaceType.COUNTRY))
            us_pn = PlaceName()
            us_pn.set_value("United States")
            us_p.set_name(us_pn)
            us_h = self.db.add_place(us_p, trans)

            pa_p = Place()
            pa_p.set_type(PlaceType(PlaceType.STATE))
            pa_pn = PlaceName()
            pa_pn.set_value("PA")
            pa_p.set_name(pa_pn)
            pref1 = PlaceRef()
            pref1.ref = us_h
            pa_p.set_placeref_list([pref1])
            pa_h = self.db.add_place(pa_p, trans)

            co_p = Place()
            co_p.set_type(PlaceType(PlaceType.COUNTY))
            co_pn = PlaceName()
            co_pn.set_value("Lancaster County")
            co_p.set_name(co_pn)
            pref2 = PlaceRef()
            pref2.ref = pa_h
            co_p.set_placeref_list([pref2])
            co_h = self.db.add_place(co_p, trans)

            person = Person()
            ev = Event()
            ev.set_place_handle(co_h)
            ev_h = self.db.add_event(ev, trans)
            eref = EventRef()
            eref.ref = ev_h
            person.add_event_ref(eref)
            p_h = self.db.add_person(person, trans)

        detected = USGenWebInterface.detect_tree_counties(self.db, p_h)
        self.assertEqual(len(detected), 1)
        self.assertEqual(detected[0], ("Lancaster", "PA"))
