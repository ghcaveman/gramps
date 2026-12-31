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
from unittest.mock import Mock, patch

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
from ..gwizard_filemerge_recordscan import RecordSourceThrottled
from ..gwizardusgenweb import (
    USGENWEB_ID_ATTRIBUTE,
    USGenWebGWizard,
    USGenWebInterface,
    extract_usgenweb_id,
    get_usgenweb_id,
    page_address,
    is_usgenweb_id,
    parse_burial_line,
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
        states = [
            place.get_name().get_value()
            for place in source_db.iter_places()
            if place.get_type() == PlaceType.STATE
        ]
        self.assertEqual(states, ["Pennsylvania"])
        # When they were buried is not known.
        self.assertTrue(bur_ev.get_date_object().is_empty())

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
            resolutions={"usgenweb_id": "source"},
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

    def test_counties_of_a_person(self) -> None:
        """Where they died comes first, also from places with one flat name."""
        person = Person()
        with DbTxn("Add person", self.db) as trans:
            for kind, title in (
                (EventType.BIRTH, "Reading, Berks, Pennsylvania, USA"),
                (EventType.DEATH, "Bellaire, Belmont, Ohio, USA"),
            ):
                name = PlaceName()
                name.set_value(title)
                place = Place()
                place.set_name(name)
                event = Event()
                event.set_type(kind)
                event.set_place_handle(self.db.add_place(place, trans))
                ref = EventRef()
                ref.ref = self.db.add_event(event, trans)
                person.add_event_ref(ref)
            handle = self.db.add_person(person, trans)
        self.assertEqual(
            USGenWebInterface.detect_tree_counties(self.db, handle),
            [("Belmont", "OH"), ("Berks", "PA")],
        )

    def test_page_address(self) -> None:
        """An ID made from an address leads back to the page."""
        self.assertEqual(
            page_address("usgw:belmont.ohgenweb.org/a.html"),
            "http://belmont.ohgenweb.org/a.html",
        )
        self.assertEqual(page_address("usgw:0a1b2c3d4e5f"), "")

    def test_cemetery_list_is_not_people(self) -> None:
        """A county's table of cemeteries does not turn into burials."""
        page = (
            "<table><tr><th>Cemetery Name</th><th>Latitude</th></tr>"
            "<tr><td>Oak Hill Cemetery</td><td>40.0</td></tr></table>"
        )
        self.assertEqual(parse_cemetery_html(page), [])

    def test_id_is_copied_only_when_chosen(self) -> None:
        """Merging writes the record's ID only if its row was chosen."""
        for resolutions, expected in (
            ({}, None),
            ({"usgenweb_id": "source"}, "usgw:sample1"),
        ):
            with self.subTest(resolutions=resolutions):
                target = Person()
                with DbTxn("Add person", self.db) as trans:
                    handle = self.db.add_person(target, trans)
                gwizard = USGenWebGWizard(self.db)
                record = {
                    "identifier": "usgw:sample1",
                    "surname": "Smith",
                    "given_name": "John",
                    "url": "http://belmont.ohgenweb.org/cemeteries/a.html",
                }
                gwizard.run_step("connect", records_data=[record])
                source = gwizard.run_step("load")[0]
                applied = gwizard.run_step(
                    "apply",
                    source_person_handle=source.handle,
                    target_person_handle=handle,
                    resolutions=resolutions,
                )
                self.assertTrue(applied)
                person = self.db.get_person_from_handle(handle)
                self.assertEqual(get_usgenweb_id(person), expected)
                self.assertEqual(person.get_url_list(), [])


HOME = "http://belmont.ohgenweb.org/"
SITE: dict[str, str] = {
    HOME: """<html><title>Belmont County</title><body>
        <a href="census.html">Census</a> <a href="cemeteries/">Cemeteries</a>
        <a href="http://www.interment.net/oh/">Cemetery records elsewhere</a>
        </body></html>""",
    # A layout table around a list of cemeteries, not of people.
    HOME + "cemeteries/": """<html><title>Belmont Cemeteries</title><body>
        <a href="../census.html">Census</a> <a href="photo.jpg">Cemetery photo</a>
        <table><tr><td>Home</td><td>Search</td><td>Contact 1999</td></tr>
        <tr><td><table><tr><th>Cemetery Name</th><th>Latitude</th></tr>
        <tr><td><a href="pleasant.html">Pleasant Hill</a></td><td>40.0</td></tr>
        <tr><td><a href="walnut.html#a">Walnut Grove</a></td><td>40.1</td></tr>
        <tr><td><a href="gone.html">Gone Cemetery</a></td><td>40.2</td></tr>
        </table></td></tr></table></body></html>""",
    HOME + "cemeteries/pleasant.html": """<html><title>Pleasant Hill</title><body>
        <table><tr><td></td></tr>
        <tr><td>Smith, John C. 1840-1913 m. Mary (EWP) Civil War</td></tr>
        <tr><td>Jones, Ann 14 Feb 1848---26 Mar 1922</td></tr>
        </table></body></html>""",
    HOME + "cemeteries/walnut.html": """<html><title>Walnut Grove</title><body><ul>
        <li>Smith, Mary born 3-14-1850, died 12-25-1901, age 51 years, wife of John
        <li>Blacksmith, Peter died 1899
        </ul>Belmont County, Ohio 1998</body></html>""",
    HOME + "census.html": "<html>Smith, Wrong 1850-1900</html>",
}


class CountyCrawlTest(unittest.TestCase):
    """Reading a county's cemetery pages from its home page."""

    def setUp(self) -> None:
        """Serve the pages of SITE."""
        self.site = dict(SITE)
        self.asked: list[str] = []
        self.status: dict[str, int] = {}
        patcher = patch("requests.get", side_effect=self._get)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = USGenWebInterface(pause=0)

    def _get(self, url: str, **_kwargs: Any) -> Mock:
        """Answer as the site would."""
        self.asked.append(url)
        status = self.status.get(url, 200 if url in self.site else 404)
        return Mock(
            status_code=status,
            text=self.site.get(url, ""),
            url=url,
            headers={"Content-Type": "text/html"},
        )

    def _search(self, surname: str = "Smith", **kwargs: Any) -> list[dict[str, Any]]:
        """Search Belmont County."""
        return self.client.search_county_records(
            surname=surname, state="OH", county="Belmont", **kwargs
        )

    def test_follows_the_cemetery_list(self) -> None:
        """Burials are found two links from the home page."""
        found = self._search()
        self.assertEqual(
            [(r["surname"], r["given_name"], r["cemetery_name"]) for r in found],
            [
                ("Smith", "John C.", "Pleasant Hill"),
                ("Smith", "Mary", "Walnut Grove"),
                ("Blacksmith", "Peter", "Walnut Grove"),
            ],
        )
        self.assertEqual(found[0]["url"], HOME + "cemeteries/pleasant.html")
        self.assertEqual(
            (found[1]["birth_date"], found[1]["death_date"]),
            ("3-14-1850", "12-25-1901"),
        )

    def test_reads_only_cemetery_pages(self) -> None:
        """Other pages, other sites and pictures are left alone."""
        self._search()
        self.assertNotIn(HOME + "census.html", self.asked)
        self.assertFalse([u for u in self.asked if "interment" in u or ".jpg" in u])

    def test_each_page_is_read_once(self) -> None:
        """The next person in the county needs no page again."""
        self._search()
        asked = len(self.asked)
        self.assertEqual(len(self._search("Jones")), 1)
        self.assertEqual(len(self.asked), asked)

    def test_stop_and_go_on(self) -> None:
        """A stopped search keeps what it read and later goes on."""
        self.assertEqual(
            self._search(progress=lambda p, k, b: p < 3)[0]["url"][-13:],
            "pleasant.html",
        )
        self.assertEqual(self.client.pages_left("OH", "Belmont"), 2)
        self.assertEqual(len(self._search()), 3)
        self.assertEqual(self.asked.count(HOME), 1)

    def test_too_many_requests(self) -> None:
        """A site's pause is passed on, and the page is read afterwards."""
        page = HOME + "cemeteries/walnut.html"
        self.status[page] = 429
        with self.assertRaises(RecordSourceThrottled):
            self._search()
        del self.status[page]
        self.assertEqual(len(self._search()), 3)
        self.assertEqual(self.asked.count(HOME), 1)

    def test_no_site(self) -> None:
        """A county whose site does not open says so, and is not hammered."""
        self.site.clear()
        for _time in range(2):
            with self.assertRaisesRegex(RuntimeError, "Belmont County, OH"):
                self._search()
        self.assertEqual(self.asked.count(HOME), 1)

    def test_unknown_state(self) -> None:
        """A state without known addresses asks for the page's address."""
        with self.assertRaisesRegex(RuntimeError, "not known"):
            self.client.search_county_records(
                surname="Smith", state="TX", county="Travis"
            )
        self.assertEqual(self.asked, [])

    def test_one_page(self) -> None:
        """The address of one cemetery's page searches that page alone."""
        found = self.client.search_county_records(
            surname="Smith", url=HOME + "cemeteries/pleasant.html"
        )
        self.assertEqual(len(found), 1)

    def test_robots(self) -> None:
        """A folder the site keeps programs out of is not read."""
        self.site[HOME + "robots.txt"] = "User-agent: *\nDisallow: /cemeteries/"
        with self.assertRaisesRegex(RuntimeError, "No burials could be read"):
            self._search()
        self.assertNotIn(HOME + "cemeteries/", self.asked)

    def test_list_behind_the_archives(self) -> None:
        """The home page only links to its archives, and they to the list."""
        self.site[HOME] = """<html><body><a href="archives.html">Archives</a>
            <a href="census.html">Census</a></body></html>"""
        self.site[HOME + "archives.html"] = """<html><body>
            <a href="cemeteries/">Cemeteries</a> <a href="wills.html">Wills</a>
            </body></html>"""
        self.assertEqual(len(self._search()), 3)
        self.assertNotIn(HOME + "wills.html", self.asked)
        self.assertNotIn(HOME + "census.html", self.asked)

    def test_nothing_to_read(self) -> None:
        """A site without readable burials is not "nobody of that name"."""
        self.site[HOME] = "<html><body>Welcome</body></html>"
        with self.assertRaisesRegex(RuntimeError, "No burials could be read"):
            self._search()

    def test_several_surnames(self) -> None:
        """A maiden and a married name are searched for together."""
        found = {rec["surname"] for rec in self._search("Jones, Smith")}
        self.assertEqual(found, {"Jones", "Smith", "Blacksmith"})

    def test_given_names(self) -> None:
        """Given names match loosely, but not another name."""
        self.assertEqual(len(self._search(given_name="John William")), 1)
        self.assertEqual(self._search(given_name="Zachary"), [])

    def test_county_homes(self) -> None:
        """County names become the addresses the states use."""
        homes = USGenWebInterface.county_homes
        self.assertEqual(homes("Belmont County", "OH"), [HOME])
        self.assertEqual(homes("Ford", "KS"), ["https://www.ksgenweb.org/KSFord/"])
        self.assertEqual(homes("St. Louis", "MO")[0], "https://stlouis.mogenweb.org/")
        self.assertEqual(homes("Chester", "PA"), ["http://chester.pa-roots.com/"])


class BurialLineTest(unittest.TestCase):
    """Burials written as lines of text."""

    def test_entries(self) -> None:
        """The dates of the ways transcribers write them."""
        for line, expected in (
            ("Smith, John C. 1840-1913 m. Mary", ("Smith", "John C.", "1840", "1913")),
            (
                "SMITH, Ann 14 Feb 1848---26 Mar 1922",
                ("SMITH", "Ann", "14 Feb 1848", "26 Mar 1922"),
            ),
            ("Smith, Eli -1865", ("Smith", "Eli", "", "1865")),
            ("Smith, Ada died 9-1845, age 4", ("Smith", "Ada", "", "9-1845")),
            (
                "- Smith, Mary born 3-14-1850, died 12-25-1901, age 51",
                ("Smith", "Mary", "3-14-1850", "12-25-1901"),
            ),
            (
                "SMITH, Jane, b. Jan 2, 1801, d. 5 May 1870",
                ("SMITH", "Jane", "Jan 2, 1801", "5 May 1870"),
            ),
            # Not said to be either: only kept in the inscription.
            ("Smith, Joe 1877", ("Smith", "Joe", "", "")),
        ):
            with self.subTest(line=line):
                entry = parse_burial_line(line)
                assert entry is not None
                self.assertEqual(
                    (
                        entry["surname"],
                        entry["given_name"],
                        entry["birth_date"],
                        entry["death_date"],
                    ),
                    expected,
                )

    def test_not_entries(self) -> None:
        """Headings, addresses and notes are not burials."""
        for line in (
            "Belmont County, Ohio 1998",
            "Wheeling, Ohio 1850",
            "Updated January 5, 2025",
            "Smith, John",
            "Transcribed by Jane, July 1999",
        ):
            with self.subTest(line=line):
                self.assertIsNone(parse_burial_line(line))

    def test_dates(self) -> None:
        """Dates with hyphens, and with the day first."""
        date = usgenweb_date_to_gramps("3-14-1850")
        self.assertEqual((date.get_month(), date.get_day()), (3, 14))
        date = usgenweb_date_to_gramps("9-1845")
        self.assertEqual((date.get_year(), date.get_month()), (1845, 9))
        date = usgenweb_date_to_gramps("14-3-1850")
        self.assertEqual((date.get_month(), date.get_day()), (3, 14))
        self.assertEqual(usgenweb_date_to_gramps("Jan 2, 1801").get_year(), 1801)
