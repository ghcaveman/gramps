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

"""
Unit tests for pairing an incoming person's events with the tree person's.

The incoming places are stored as FamilySearch gives them, each level its
own place enclosed by the next; the tree's hold the whole path in one name.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import shutil
import tempfile
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Test environment setup
#
# -------------------------------------------------------------------------
ROOT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)


def _ensure_test_resources() -> str:
    """Return a GRAMPS_RESOURCES folder, making a minimal one when needed."""
    resource_path = os.environ.get("GRAMPS_RESOURCES")
    if resource_path and os.path.exists(
        os.path.join(resource_path, "gramps", "authors.xml")
    ):
        return resource_path

    build_share = os.path.join(ROOT_DIR, "build", "share")
    if os.path.exists(os.path.join(build_share, "gramps", "authors.xml")):
        return build_share

    resource_path = tempfile.mkdtemp(prefix="gramps-resources-")
    os.makedirs(os.path.join(resource_path, "gramps", "images"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "doc", "gramps"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "locale"), exist_ok=True)

    shutil.copyfile(
        os.path.join(ROOT_DIR, "data", "authors.xml"),
        os.path.join(resource_path, "gramps", "authors.xml"),
    )
    return resource_path


os.environ["GRAMPS_RESOURCES"] = _ensure_test_resources()
os.environ["HOME"] = os.environ.get("HOME") or tempfile.mkdtemp(prefix="gramps-home-")

# -------------------------------------------------------------------------

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_base import (
    compare_place_specificity,
    place_covers,
    place_holds,
    places_agree,
    place_parts,
)
from gramps.gen.gwizard.gwizard_filemerge_events import (
    adds_nothing,
    pair_events,
    person_event_handles,
)
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.lib import (
    Citation,
    Date,
    Event,
    EventRef,
    EventType,
    Name,
    Person,
    Place,
    PlaceName,
    PlaceRef,
    Source,
    Surname,
)
from gramps.gen.types import EventHandle

PATH = ("Springfield", "Springfield", "Ohio", "United States")


# ------------------------------------------------------------
#
# EventPairingTest
#
# ------------------------------------------------------------
class EventPairingTest(unittest.TestCase):
    """The same event is recognized however its place is stored."""

    def setUp(self) -> None:
        """Make an empty tree and an empty incoming database."""
        self.tree: Any = make_database("sqlite")
        self.tree.load(":memory:")
        self.incoming: Any = make_database("sqlite")
        self.incoming.load(":memory:")
        self.addCleanup(self.tree.close)
        self.addCleanup(self.incoming.close)
        self.tree_person = self._person(self.tree)
        self.s_person = self._person(self.incoming)
        self.gwizard = GedGWizard(self.tree)
        self.gwizard.context["source_db"] = self.incoming

    @staticmethod
    def _person(db: Any) -> Any:
        """Add a John Smith to a database."""
        name = Name()
        name.set_first_name("John")
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        person = Person()
        person.set_primary_name(name)
        with DbTxn("person", db) as trans:
            db.add_person(person, trans)
        return person

    @staticmethod
    def _place(db: Any, levels: tuple[str, ...]) -> str:
        """Add a place whose levels enclose each other; return its handle."""
        handle = ""
        with DbTxn("place", db) as trans:
            for level in reversed(levels):
                place = Place()
                place.set_name(PlaceName(value=level))
                place.set_title(level)
                place.set_latitude("40.0")
                place.set_longitude("-83.0")
                if handle:
                    ref = PlaceRef()
                    ref.ref = handle
                    place.add_placeref(ref)
                handle = db.add_place(place, trans)
        return handle

    def _event(
        self,
        db: Any,
        event_type: Any,
        date: tuple[int, int, int],
        *levels: str,
        source: str = "",
        description: str = "",
        page: str = "",
    ) -> EventHandle:
        """Give the database's John an event; return its handle."""
        person = self.tree_person if db is self.tree else self.s_person
        event = Event()
        event.set_type(event_type)
        day = Date()
        day.set_yr_mon_day(*date)
        event.set_date_object(day)
        event.set_description(description)
        if levels:
            event.set_place_handle(self._place(db, levels))
        with DbTxn("event", db) as trans:
            if source:
                record = Source()
                record.set_title(source)
                db.add_source(record, trans)
                citation = Citation()
                citation.set_reference_handle(record.handle)
                citation.set_page(page)
                event.add_citation(db.add_citation(citation, trans))
            db.add_event(event, trans)
            ref = EventRef()
            ref.ref = event.handle
            if event_type == EventType.BIRTH and person.get_birth_ref() is None:
                person.set_birth_ref(ref)
            elif event_type == EventType.DEATH and person.get_death_ref() is None:
                person.set_death_ref(ref)
            else:
                person.add_event_ref(ref)
            db.commit_person(person, trans)
        return event.handle

    def _pairs(self) -> list[tuple[Any, Any]]:
        """Return the paired events of the two Johns."""
        return pair_events(
            self.incoming,
            person_event_handles(self.incoming, self.s_person),
            self.tree,
            person_event_handles(self.tree, self.tree_person),
        )

    def _known(self, s_handle: EventHandle, t_handle: EventHandle) -> bool:
        """Return whether the tree's event has all of the incoming one."""
        return adds_nothing(
            self.tree,
            self.tree.get_event_from_handle(t_handle),
            self.incoming,
            self.incoming.get_event_from_handle(s_handle),
        )

    def _apply(self, **resolutions: str) -> Any:
        """Merge the incoming John as chosen; return the tree's."""
        self.assertTrue(
            self.gwizard.run_step(
                "apply",
                source_person_handle=self.s_person.handle,
                target_person_handle=self.tree_person.handle,
                resolutions={
                    key.replace("event_", "event:", 1): value
                    for key, value in resolutions.items()
                },
            )
        )
        return self.tree.get_person_from_handle(self.tree_person.handle)

    # ------------------------------------------------------------------
    # places
    # ------------------------------------------------------------------
    def _covers(self, tree: tuple[str, ...], incoming: tuple[str, ...]) -> bool:
        """Return whether the tree's place covers the incoming one."""
        return place_covers(
            self.tree.get_place_from_handle(self._place(self.tree, tree)),
            self.incoming.get_place_from_handle(self._place(self.incoming, incoming)),
            self.tree,
            self.incoming,
        )

    def test_burial_without_a_date_is_the_dated_one(self) -> None:
        """A burial pairs when one side lacks the date, not with another year."""
        tree = self._event(self.tree, EventType.BURIAL, (0, 0, 0), *PATH)
        incoming = self._event(self.incoming, EventType.BURIAL, (1978, 0, 0), *PATH)

        self.assertEqual(self._pairs(), [(incoming, tree)])

    def test_burial_in_a_cemetery_is_the_one_in_its_town(self) -> None:
        """A cemetery in a town pairs with a burial that names only the town."""
        tree = self._event(
            self.tree, EventType.BURIAL, (0, 0, 0), "Oak Cemetery, Dayton, Clark, Ohio"
        )
        incoming = self._event(
            self.incoming,
            EventType.BURIAL,
            (0, 0, 0),
            "Dayton, Clark County, Ohio, United States of America",
        )

        self.assertEqual(self._pairs(), [(incoming, tree)])

    def test_burials_in_two_years_stay_apart(self) -> None:
        """A burial of 1950 is not that of 1978."""
        tree = self._event(self.tree, EventType.BURIAL, (1950, 0, 0), *PATH)
        incoming = self._event(self.incoming, EventType.BURIAL, (1978, 0, 0), *PATH)

        self.assertCountEqual(self._pairs(), [(incoming, None), (None, tree)])

    def test_place_parts_same_for_both_ways_of_storing(self) -> None:
        """Enclosed places and one long name give the same levels."""
        nested = self.tree.get_place_from_handle(self._place(self.tree, PATH))
        flat = self.tree.get_place_from_handle(
            self._place(self.tree, ("Springfield, Springfield, Ohio, USA",))
        )
        self.assertEqual(place_parts(self.tree, nested), place_parts(self.tree, flat))

    def test_place_parts_writes_abbreviations_in_full(self) -> None:
        """States in capitals and "Co." are written in full."""
        for text, expected in (
            ("Reno, NV", ["reno", "nevada"]),
            ("Reno, N.V., USA", ["reno", "nevada", "united states"]),
            ("Washoe CO NV", ["washoe county", "nevada"]),
            ("Washoe CO, NV", ["washoe county", "nevada"]),
            ("Denver, CO", ["denver", "colorado"]),
            ("Casa La, Italy", ["casa la", "italy"]),
            ("OR", ["or"]),
        ):
            with self.subTest(text=text):
                place = self.tree.get_place_from_handle(self._place(self.tree, (text,)))
                self.assertEqual(place_parts(self.tree, place), expected)

    def test_place_holds(self) -> None:
        """Only places that cannot be the same one are in conflict."""
        for tree, incoming, expected in (
            ("Springfield, Ohio", "Dayton, OH", True),
            ("Ohio, USA", "Ohio City, Kansas", True),
            ("Clark CO OH", "Clark, Ohio", False),
            ("Clark County, Ohio", "Springfield, Clark, Ohio", False),
            ("City Hospital, Dayton, OH", "Dayton, Dayton, Ohio, USA", False),
            ("Dayton Ohio", "Dayton, Ohio, United States", False),
            ("", "Dayton, Ohio", False),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                first = self.tree.get_place_from_handle(self._place(self.tree, (tree,)))
                second = self.incoming.get_place_from_handle(
                    self._place(self.incoming, (incoming,))
                )
                self.assertEqual(
                    not (
                        place_holds(first, second, self.tree, self.incoming)
                        or place_holds(second, first, self.incoming, self.tree)
                    ),
                    expected,
                )

    def test_place_covers(self) -> None:
        """A place covers one whose levels it names in the same order."""
        full = "Springfield (Ward 2), Springfield, Ohio, United States"
        for tree, incoming, expected in (
            ((full,), PATH, True),
            # The city and its county written once.
            (("Springfield, Ohio, United States",), PATH, True),
            (("Ohio, United States",), ("Ohio", "United States"), True),
            ((full,), ("Ohio", "United States"), True),
            ((full,), ("United States",), True),
            ((full,), (), True),
            # "County" is optional, and so is the country in the exact place.
            (
                ("Oak Cemetery, Springfield, Clark, Ohio",),
                ("Springfield, Clark County, Ohio, USA",),
                True,
            ),
            (("Springfield, Clark, Ohio",), ("Clark, Ohio, United States",), True),
            (("Springfield, Ohio",), ("Springfield County, Ohio",), False),
            (("Springfield, Ohio",), ("Springfield, Clark, Ohio, USA",), False),
            (("Springfield, Ohio",), ("Springfield, Canada",), False),
            (("Ohio",), ("Ohio", "United States"), False),
            (("Dayton, Ohio, United States",), PATH, False),
            (("Springfield, Illinois, United States",), PATH, False),
            (("Springfield",), PATH, False),
            # Census wards and districts, however they are written.
            (
                ("Springfield Ward 16 Dist 48 (2nd Enum), Springfield, Ohio",),
                PATH[:3],
                True,
            ),
            (
                ("Springfield city Ward 23, Springfield, Ohio",),
                ("Springfield Ward 23, Springfield, Ohio",),
                True,
            ),
            (
                ("Springfield Ward 23, Springfield, Ohio",),
                ("Springfield city Ward 23, Springfield, Ohio",),
                True,
            ),
            (
                ("Springfield 3rd Ward, Clark, Ohio",),
                ("Springfield Ward 3, Ohio",),
                True,
            ),
            (
                ("Springfield District 0878, Clark, Ohio",),
                ("Springfield (Districts 0751-1000), Clark, Ohio",),
                True,
            ),
            (
                ("Springfield (Districts 0751-1000), Clark, Ohio",),
                ("Springfield District 0878, Clark, Ohio",),
                False,
            ),
            (("Springfield Ward 2, Ohio",), ("Springfield Ward 23, Ohio",), False),
            (
                ("Springfield, Clark, Ohio",),
                ("Springfield Ward 2, Clark, Ohio",),
                False,
            ),
            # "City" belongs to the name when no ward follows it.
            (("Ohio City, Van Wert, Ohio",), ("Ohio, Van Wert, Ohio",), False),
            (("Kansas City Ward 5",), ("Kansas",), False),
            # The city is not the state of the same name.
            (("Albany, New York, United States",), ("New York",), False),
            (
                ("Albany, New York, United States",),
                ("New York", "New York", "United States"),
                False,
            ),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                if incoming:
                    self.assertIs(self._covers(tree, incoming), expected)
                else:
                    self.assertTrue(place_covers(None, None, self.tree, self.incoming))

    def test_places_agree(self) -> None:
        """Places agree unless their towns, or two wards, are different."""
        for first, second, expected in (
            ("Reno Ward 2, Nevada", "Reno (Districts 1-250), Washoe, Nevada", True),
            ("Reno Ward 2, Nevada", "Reno Ward 3, Washoe, Nevada", False),
            ("Reno District 300, Nevada", "Reno (Districts 1-250), Nevada", False),
            ("Reno (North), Nevada", "Reno (South), Nevada", False),
            ("Reno Ward 2, Nevada", "Sparks (Districts 1-250), Nevada", False),
            ("Reno Ward 2, Nevada", "Reno (Districts 1-250), Texas", False),
            ("Reno", "Reno", False),
        ):
            with self.subTest(first=first, second=second):
                one = self.tree.get_place_from_handle(self._place(self.tree, (first,)))
                two = self.incoming.get_place_from_handle(
                    self._place(self.incoming, (second,))
                )
                self.assertIs(
                    places_agree(one, two, self.tree, self.incoming), expected
                )

    def test_nested_place_is_not_more_specific(self) -> None:
        """Coordinates do not make a state more detailed than a city in it."""
        tree = self.tree.get_place_from_handle(
            self._place(self.tree, ("Dayton, Ohio, United States",))
        )
        incoming = self.incoming.get_place_from_handle(
            self._place(self.incoming, ("Ohio", "United States"))
        )
        self.assertEqual(
            compare_place_specificity(incoming, tree, self.incoming, self.tree), -1
        )

    # ------------------------------------------------------------------
    # pairing
    # ------------------------------------------------------------------
    def test_fuller_tree_places_pair_and_add_nothing(self) -> None:
        """Yearly residences pair with the tree's fuller ones."""
        expected = []
        for year, levels, flat in (
            (1920, ("Ohio", "United States"), "Ohio, United States"),
            (1930, PATH, "Springfield (Ward 2), Springfield, Ohio, United States"),
            (1940, PATH, "Springfield, Springfield, Ohio, United States"),
        ):
            expected.append(
                (
                    self._event(
                        self.incoming, EventType.RESIDENCE, (year, 0, 0), *levels
                    ),
                    self._event(
                        self.tree,
                        EventType.RESIDENCE,
                        (year, 0, 0),
                        flat,
                        source="Census",
                    ),
                )
            )
        self.assertEqual(self._pairs(), expected)
        for s_handle, t_handle in expected:
            self.assertTrue(self._known(s_handle, t_handle))

    # (year, incoming place, tree place, place after merging) of censuses
    # that Ancestry and FamilySearch place differently.
    CENSUSES = (
        (
            1870,
            "Springfield Ward 16 Dist 48 (2nd Enum), Springfield, Ohio, USA",
            "Springfield, Springfield, Ohio, United States",
            "Springfield Ward 16 Dist 48 (2nd Enum), Springfield, Ohio, USA",
        ),
        (
            1900,
            "Springfield Ward 23, Springfield, Ohio, USA",
            "Springfield city Ward 23, Springfield, Ohio, United States",
            "Springfield city Ward 23, Springfield, Ohio, United States",
        ),
        (
            1910,
            "Springfield Ward 23, Springfield, Ohio, USA",
            "Springfield (Districts 0001-0250), Springfield, Ohio, United States",
            "Springfield (Districts 0001-0250), Springfield, Ohio, United States",
        ),
        (
            1930,
            "Springfield, Springfield, Ohio, USA",
            "Springfield (Districts 0751-1000), Springfield, Ohio, United States",
            "Springfield (Districts 0751-1000), Springfield, Ohio, United States",
        ),
    )

    def test_censuses_merge_into_one_residence(self) -> None:
        """
        A census both sides have, each with details the other lacks, is one
        residence that ends up with the details and sources of both.
        """
        text = "Marital Status: Married; Relation to Head: Wife"
        expected = []
        for year, s_place, t_place, _merged in self.CENSUSES:
            expected.append(
                (
                    self._event(
                        self.incoming,
                        EventType.RESIDENCE,
                        (year, 0, 0),
                        s_place,
                        source=f"{year} Census",
                        description=text,
                    ),
                    self._event(
                        self.tree,
                        EventType.RESIDENCE,
                        (year, 0, 0),
                        t_place,
                        source="Family Tree",
                    ),
                )
            )
        self.assertEqual(self._pairs(), expected)
        person = self._apply(**{"event_" + pair[0]: "source" for pair in expected})
        self.assertEqual(
            [ref.ref for ref in person.get_event_ref_list()],
            [pair[1] for pair in expected],
        )
        for (_s_handle, t_handle), census in zip(expected, self.CENSUSES):
            with self.subTest(year=census[0]):
                event = self.tree.get_event_from_handle(t_handle)
                place = self.tree.get_place_from_handle(event.get_place_handle())
                self.assertEqual(place.get_name().get_value(), census[3])
                self.assertEqual(event.get_description(), text)
                self.assertEqual(len(event.get_citation_list()), 2)

    def test_two_homes_in_one_year_stay_apart(self) -> None:
        """Other wards, or other descriptions, are not the same residence."""
        ward = "Springfield Ward %d, Springfield, Ohio"
        self._event(self.incoming, EventType.RESIDENCE, (1900, 0, 0), ward % 2)
        self._event(self.tree, EventType.RESIDENCE, (1900, 0, 0), ward % 23)
        self._event(
            self.incoming,
            EventType.RESIDENCE,
            (1910, 0, 0),
            ward % 2,
            description="Boarder",
        )
        self._event(
            self.tree, EventType.RESIDENCE, (1910, 0, 0), *PATH, description="Head"
        )
        self.assertTrue(all(None in pair for pair in self._pairs()))

    def test_same_ward_is_paired_first(self) -> None:
        """Of two tree residences in a year, the one in the ward is chosen."""
        incoming = self._event(
            self.incoming,
            EventType.RESIDENCE,
            (1900, 0, 0),
            "Springfield Ward 23, Springfield, Ohio",
            description="Wife",
        )
        town = self._event(
            self.tree, EventType.RESIDENCE, (1900, 0, 0), "Springfield, Ohio"
        )
        same = self._event(
            self.tree,
            EventType.RESIDENCE,
            (1900, 0, 0),
            "Springfield city Ward 23, Springfield, Ohio",
        )
        self.assertCountEqual(self._pairs(), [(incoming, same), (None, town)])

    def test_other_year_or_place_stays_apart(self) -> None:
        """A residence in another year, or another town, is not the same."""
        self._event(self.incoming, EventType.RESIDENCE, (1920, 0, 0), *PATH)
        self._event(self.incoming, EventType.RESIDENCE, (0, 0, 0), *PATH)
        self._event(
            self.tree, EventType.RESIDENCE, (1921, 0, 0), "Springfield, Ohio, USA"
        )
        self._event(self.tree, EventType.RESIDENCE, (1920, 0, 0), "Dayton, Ohio, USA")
        self.assertTrue(all(None in pair for pair in self._pairs()))
        self.assertEqual(len(self._pairs()), 4)

    # A census as Ancestry and FamilySearch place it, one with the township.
    HOME = "Medway, Clark, Ohio, USA"
    FULL_HOME = "Medway, Bethel Township, Clark, Ohio, United States"

    def test_census_day_pairs_with_its_year(self) -> None:
        """ "1950" and "12 Apr 1950" in one town are one residence."""
        for s_date, t_date, s_place, t_place in (
            ((1950, 0, 0), (1950, 4, 12), self.HOME, self.FULL_HOME),
            ((1950, 4, 12), (1950, 0, 0), self.FULL_HOME, self.HOME),
            ((1950, 4, 0), (1950, 4, 12), self.FULL_HOME, self.HOME),
        ):
            with self.subTest(incoming=s_date, tree=t_date):
                self.setUp()
                incoming = self._event(
                    self.incoming,
                    EventType.RESIDENCE,
                    s_date,
                    s_place,
                    source="1950 Census",
                )
                tree = self._event(
                    self.tree,
                    EventType.RESIDENCE,
                    t_date,
                    t_place,
                    source="Family Tree",
                )
                other = self._event(
                    self.tree, EventType.RESIDENCE, (1949, 0, 0), self.FULL_HOME
                )
                self.assertCountEqual(self._pairs(), [(incoming, tree), (None, other)])
                self.assertFalse(self._known(incoming, tree))
                person = self._apply(**{"event_" + incoming: "source"})
                self.assertEqual(
                    [ref.ref for ref in person.get_event_ref_list()], [tree, other]
                )
                event = self.tree.get_event_from_handle(tree)
                date = event.get_date_object()
                self.assertEqual(
                    (date.get_year(), date.get_month(), date.get_day()), (1950, 4, 12)
                )
                place = self.tree.get_place_from_handle(event.get_place_handle())
                self.assertEqual(place.get_name().get_value(), self.FULL_HOME)
                self.assertEqual(len(event.get_citation_list()), 2)

    def test_census_day_not_known_to_be_the_year_stays_apart(self) -> None:
        """Two candidates, another town, text or type keep residences apart."""
        home = EventType.RESIDENCE
        for name, event_type, s_text, days, place in (
            ("two", home, "", ((1950, 4, 12), (1950, 9, 1)), self.FULL_HOME),
            ("town", home, "", ((1950, 4, 12),), "Enon, Clark, Ohio, USA"),
            ("year", home, "", ((1951, 4, 12),), self.FULL_HOME),
            ("text", home, "Boarder", ((1950, 4, 12),), self.FULL_HOME),
            ("type", EventType.OCCUPATION, "", ((1950, 4, 12),), self.FULL_HOME),
        ):
            with self.subTest(name):
                self.setUp()
                self._event(
                    self.incoming,
                    event_type,
                    (1950, 0, 0),
                    self.HOME,
                    description=s_text,
                )
                for day in days:
                    self._event(
                        self.tree,
                        event_type,
                        day,
                        place,
                        description="Head" if s_text else "",
                    )
                self.assertTrue(all(None in pair for pair in self._pairs()))

    def test_birth_in_a_county_with_or_without_the_word(self) -> None:
        """ "Clark, Ohio" and "Clark County, Ohio" are one birth, not two."""
        county = "Clark County, Ohio, United States of America"
        for s_place, t_place in (("Clark, Ohio", county), (county, "Clark, Ohio")):
            for event_type in (EventType.BIRTH, EventType.DEATH):
                with self.subTest(incoming=s_place, type=event_type):
                    self.setUp()
                    day = (1937, 10, 20)
                    cited = {"source": "1940 Census", "page": "Page: 12A"}
                    incoming = self._event(
                        self.incoming, event_type, day, s_place, **cited
                    )
                    tree = self._event(self.tree, event_type, day, t_place, **cited)
                    self.assertEqual(self._pairs(), [(incoming, tree)])
                    self.assertTrue(self._known(incoming, tree))

    def test_residence_in_a_county_may_be_a_town(self) -> None:
        """A residence in "Clark, Ohio" is not known to be in the county."""
        self._event(self.incoming, EventType.RESIDENCE, (1937, 0, 0), "Clark, Ohio")
        self._event(self.tree, EventType.RESIDENCE, (1937, 0, 0), "Clark County, Ohio")
        self.assertTrue(all(None in pair for pair in self._pairs()))

    def test_births_in_two_counties_stay_apart(self) -> None:
        """Births on one day in different counties are not the same."""
        day = (1937, 10, 20)
        self._event(self.incoming, EventType.BIRTH, day, "Clark, Ohio")
        self._event(self.tree, EventType.BIRTH, day, "Greene County, Ohio")
        self.assertTrue(all(None in pair for pair in self._pairs()))

    # A draft card, cited as RootsMagic and Ancestry name its source.
    CARD = "World War II Draft Registration Cards, 1942"
    CARD_PAGE = (
        "The National Archives At St. Louis; St. Louis, Missouri; World War Ii "
        "Draft Cards (Fourth Registration) For the State of Ohio; Record Group "
        "Number: 147; Series Number: M1951"
    )

    def _undated(self, db: Any, place: str, text: str = "", **cited: str) -> Any:
        """Give the database's John a residence without a date."""
        return self._event(
            db, EventType.RESIDENCE, (0, 0, 0), place, description=text, **cited
        )

    def test_undated_residences_of_one_record_pair(self) -> None:
        """Without dates, citing the same page makes two residences one."""
        place = "Springfield City, Ohio, USA"
        head = "Relation to Head of House: Head"
        for s_text, t_text, known in (("", head, True), (head, "", False)):
            with self.subTest(incoming=s_text, tree=t_text):
                self.setUp()
                incoming = self._undated(
                    self.incoming,
                    place,
                    s_text,
                    source="U.S., " + self.CARD,
                    page=self.CARD_PAGE,
                )
                tree = self._undated(
                    self.tree, place, t_text, source=self.CARD, page=self.CARD_PAGE
                )
                self.assertEqual(self._pairs(), [(incoming, tree)])
                self.assertIs(self._known(incoming, tree), known)
                person = self._apply(**{"event_" + incoming: "source"})
                self.assertEqual([r.ref for r in person.get_event_ref_list()], [tree])
                event = self.tree.get_event_from_handle(tree)
                self.assertEqual(event.get_description(), head)
                self.assertEqual(len(event.get_citation_list()), 1)

    def test_undated_residences_not_known_to_be_one_stay_apart(self) -> None:
        """Another page, no page, another town or a date keeps them apart."""
        place = "Springfield, Ohio, USA"
        card = {"source": self.CARD, "page": self.CARD_PAGE}
        for name, t_place, date, cited in (
            ("uncited", place, (0, 0, 0), {}),
            ("page", place, (0, 0, 0), {"source": self.CARD, "page": "Page 4"}),
            ("no page", place, (0, 0, 0), {"source": self.CARD}),
            ("town", "Dayton, Ohio, USA", (0, 0, 0), card),
            ("dated", place, (1942, 0, 0), card),
        ):
            with self.subTest(name):
                self.setUp()
                self._undated(
                    self.incoming,
                    place,
                    source=self.CARD,
                    page="" if name == "no page" else self.CARD_PAGE,
                )
                self._event(
                    self.tree,
                    EventType.RESIDENCE,
                    date,
                    t_place,
                    description="Head",
                    **cited,
                )
                self.assertTrue(all(None in pair for pair in self._pairs()))

    def test_birth_pairs_with_alternate_birth(self) -> None:
        """An incoming birth the tree holds as "Alt. Birth" is recognized."""
        birth = self._event(self.incoming, EventType.BIRTH, (1888, 10, 29), "Italy")
        primary = self._event(self.tree, EventType.BIRTH, (1890, 0, 0), "Italy")
        alternate = self._event(self.tree, "Alt. Birth", (1888, 10, 29), "Italy")
        self.assertCountEqual(self._pairs(), [(birth, alternate), (None, primary)])
        self.assertTrue(self._known(birth, alternate))

    def test_birth_and_death_come_first(self) -> None:
        """
        Birth, alternate birth, death and alternate death lead the list,
        and any other type is followed by its alternate.
        """
        cemetery = self._event(self.tree, "Alt. Burial", (1898, 4, 27), "Ohio")
        burial = self._event(self.incoming, EventType.BURIAL, (1898, 4, 28), "Ohio")
        census = self._event(self.incoming, EventType.CENSUS, (1880, 0, 0), "Ohio")
        baptism = self._event(self.tree, EventType.BAPTISM, (1822, 0, 0), "Ohio")
        alt_death = self._event(self.tree, "Alternate Death", (1897, 0, 0), "Ohio")
        s_death = self._event(self.incoming, EventType.DEATH, (1898, 4, 25), "Ohio")
        t_death = self._event(self.tree, EventType.DEATH, (1898, 4, 25), "Ohio")
        alt_birth = self._event(self.incoming, "Alt. Birth", (1820, 0, 0), "Ohio")
        t_birth = self._event(self.tree, EventType.BIRTH, (1822, 0, 0), "Ohio")
        s_birth = self._event(self.incoming, EventType.BIRTH, (1821, 0, 0), "Ohio")
        self.assertEqual(
            self._pairs(),
            [
                (s_birth, None),
                (None, t_birth),
                (alt_birth, None),
                (s_death, t_death),
                (None, alt_death),
                (None, baptism),
                (burial, None),
                (None, cemetery),
                (census, None),
            ],
        )

    def test_military_names_are_one_type(self) -> None:
        """Ancestry's "Military" pairs with the tree's "Military Service"."""
        place = "Springfield, Ohio, USA"
        undated = self._event(self.incoming, "Military", (0, 0, 0), "Ohio")
        dated = self._event(self.incoming, "Military", (1865, 3, 2), place)
        t_run_on = self._event(self.tree, "MilitaryService", (1865, 3, 2), *PATH)
        t_undated = self._event(self.tree, EventType.MILITARY_SERV, (0, 0, 0), "Ohio")
        t_dated = self._event(self.tree, EventType.MILITARY_SERV, (1865, 3, 2), place)
        self.assertCountEqual(
            self._pairs(),
            [(undated, t_undated), (dated, t_dated), (None, t_run_on)],
        )
        self.assertTrue(self._known(undated, t_undated))
        self.assertTrue(self._known(dated, t_dated))

    def test_christening_and_baptism_are_one_type(self) -> None:
        """One church record is one event; another day is another event."""
        incoming = self._event(
            self.incoming,
            EventType.BAPTISM,
            (1904, 8, 28),
            "Ohio",
            source="Church Records",
        )
        later = self._event(self.incoming, EventType.BAPTISM, (1921, 8, 27), "Ohio")
        tree = self._event(
            self.tree, EventType.CHRISTEN, (1904, 8, 28), "Ohio", source="Index"
        )
        self.assertCountEqual(self._pairs(), [(incoming, tree), (later, None)])
        person = self._apply(**{"event_" + incoming: "source"})
        self.assertEqual([r.ref for r in person.get_event_ref_list()], [tree])
        event = self.tree.get_event_from_handle(tree)
        self.assertEqual(event.get_type(), EventType.CHRISTEN)
        self.assertEqual(len(event.get_citation_list()), 2)

    def test_same_spelling_of_a_type_pairs_first(self) -> None:
        """Of two like events, the one with the same type name is chosen."""
        s_first = self._event(self.incoming, "Military", (1865, 3, 2), "Ohio")
        s_second = self._event(
            self.incoming, EventType.MILITARY_SERV, (1865, 3, 2), "Ohio"
        )
        t_second = self._event(self.tree, EventType.MILITARY_SERV, (1865, 3, 2), "Ohio")
        t_first = self._event(self.tree, "Military", (1865, 3, 2), "Ohio")
        self.assertCountEqual(self._pairs(), [(s_first, t_first), (s_second, t_second)])

    def test_other_military_types_stay_apart(self) -> None:
        """A draft registration is not military service."""
        self._event(self.incoming, "Military", (1917, 6, 5), "Ohio")
        self._event(self.tree, "Military Draft Registration", (1917, 6, 5), "Ohio")
        self.assertTrue(all(None in pair for pair in self._pairs()))

    def test_new_source_still_has_something_to_add(self) -> None:
        """An incoming citation the tree's event lacks keeps the arrow."""
        incoming = self._event(
            self.incoming, EventType.RESIDENCE, (1920, 0, 0), *PATH, source="Directory"
        )
        tree = self._event(
            self.tree,
            EventType.RESIDENCE,
            (1920, 0, 0),
            "Springfield, Ohio, USA",
            source="Census",
        )
        self.assertEqual(self._pairs(), [(incoming, tree)])
        self.assertFalse(self._known(incoming, tree))

    # ------------------------------------------------------------------
    # merging
    # ------------------------------------------------------------------
    def test_merge_adds_source_to_paired_event(self) -> None:
        """Merging a paired event keeps the tree's place and adds the source."""
        incoming = self._event(
            self.incoming,
            EventType.RESIDENCE,
            (1920, 0, 0),
            "Ohio",
            "United States",
            source="Directory",
        )
        tree = self._event(
            self.tree,
            EventType.RESIDENCE,
            (1920, 0, 0),
            "Ohio, United States",
            source="Census",
        )
        person = self._apply(**{"event_" + incoming: "source"})
        self.assertEqual([r.ref for r in person.get_event_ref_list()], [tree])
        event = self.tree.get_event_from_handle(tree)
        place = self.tree.get_place_from_handle(event.get_place_handle())
        self.assertEqual(place.get_name().get_value(), "Ohio, United States")
        self.assertEqual(len(event.get_citation_list()), 2)

    def test_merge_keeps_the_tree_type_name(self) -> None:
        """A "Military" event goes into the tree's, which keeps its type."""
        incoming = self._event(
            self.incoming, "Military", (1865, 3, 2), "Ohio", source="Muster Rolls"
        )
        tree = self._event(
            self.tree, EventType.MILITARY_SERV, (1865, 3, 2), "Ohio", source="Index"
        )
        person = self._apply(**{"event_" + incoming: "source"})
        self.assertEqual([r.ref for r in person.get_event_ref_list()], [tree])
        event = self.tree.get_event_from_handle(tree)
        self.assertEqual(event.get_type(), EventType.MILITARY_SERV)
        self.assertEqual(len(event.get_citation_list()), 2)

    def test_merge_takes_fuller_incoming_place(self) -> None:
        """A more detailed incoming event improves the tree's, not doubles it."""
        incoming = self._event(self.incoming, EventType.RESIDENCE, (1920, 0, 0), *PATH)
        tree = self._event(self.tree, EventType.RESIDENCE, (1920, 0, 0), "Ohio, USA")
        self.assertEqual(self._pairs(), [(incoming, tree)])
        self.assertFalse(self._known(incoming, tree))
        person = self._apply(**{"event_" + incoming: "source"})
        self.assertEqual([r.ref for r in person.get_event_ref_list()], [tree])
        event = self.tree.get_event_from_handle(tree)
        place = self.tree.get_place_from_handle(event.get_place_handle())
        self.assertEqual(
            place_parts(self.tree, place),
            ["springfield", "springfield", "ohio", "united states"],
        )

    def test_merge_leaves_shared_event_alone(self) -> None:
        """An event a relative shares keeps its place; a copy is added."""
        incoming = self._event(self.incoming, EventType.RESIDENCE, (1920, 0, 0), *PATH)
        tree = self._event(self.tree, EventType.RESIDENCE, (1920, 0, 0), "Ohio, USA")
        other = self._person(self.tree)
        ref = EventRef()
        ref.ref = tree
        other.add_event_ref(ref)
        with DbTxn("share", self.tree) as trans:
            self.tree.commit_person(other, trans)
        person = self._apply(**{"event_" + incoming: "source"})
        self.assertEqual(len(person.get_event_ref_list()), 2)
        event = self.tree.get_event_from_handle(tree)
        place = self.tree.get_place_from_handle(event.get_place_handle())
        self.assertEqual(place.get_name().get_value(), "Ohio, USA")

    def test_merged_birth_does_not_double_the_alternate(self) -> None:
        """Merging a birth held as "Alt. Birth" adds no third birth."""
        self._event(
            self.incoming, EventType.BIRTH, (1888, 10, 29), "Italy", source="Register"
        )
        self._event(self.tree, EventType.BIRTH, (1890, 0, 0), "Italy")
        alternate = self._event(self.tree, "Alt. Birth", (1888, 10, 29), "Italy")
        person = self._apply(birth_event="source")
        self.assertEqual(len(person.get_event_ref_list()), 2)
        event = self.tree.get_event_from_handle(alternate)
        self.assertEqual(len(event.get_citation_list()), 1)

    def test_compare_reports_a_match(self) -> None:
        """The compare step does not list a pair the tree has in full."""
        self._event(self.incoming, EventType.DEATH, (1975, 2, 0), *PATH)
        self._event(self.tree, EventType.DEATH, (1975, 2, 0), "Springfield, Ohio, USA")
        self._event(self.incoming, EventType.RESIDENCE, (1920, 0, 0), *PATH)
        self._event(
            self.tree, EventType.RESIDENCE, (1920, 0, 0), "Springfield, Ohio, USA"
        )
        self._event(self.incoming, "Military", (1865, 3, 2), "Ohio")
        self._event(self.tree, EventType.MILITARY_SERV, (1865, 3, 2), "Ohio")
        rows = self.gwizard.run_step(
            "compare",
            source_person_handle=self.s_person.handle,
            target_person_handle=self.tree_person.handle,
        )
        self.assertEqual({row.status for row in rows}, {"match"})


if __name__ == "__main__":
    unittest.main()
