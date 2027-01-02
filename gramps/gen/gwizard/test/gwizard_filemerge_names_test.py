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
Tests for given names in several languages, and for places written in more
than one way.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.datehandler import parser
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_base import (
    given_texts_agree,
    place_identity,
    score_given_names,
)
from gramps.gen.gwizard.gwizard_filemerge_names import (
    given_name_holds,
    same_given_name,
)
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.lib import (
    Event,
    EventRef,
    EventType,
    Name,
    Person,
    Place,
    PlaceName,
    PlaceRef,
    Surname,
)


# ------------------------------------------------------------
#
# GivenNamesTest
#
# ------------------------------------------------------------
class GivenNamesTest(unittest.TestCase):
    """One name in several languages."""

    def test_same_given_name(self) -> None:
        """Languages, short forms, accents and case."""
        for first, second in (
            ("Giuseppe", "Joseph"),
            ("Josef", "Giuseppe"),
            ("Johann", "Giovanni"),
            ("GIUSEPPA", "Josephine"),
            ("Wilhelm", "Bill"),
            ("José", "Joseph"),
            ("Jürgen", "jurgen"),
            ("Wm.", "William"),
            ("Jack", "John"),
            ("Jack", "James"),
        ):
            with self.subTest(first=first, second=second):
                self.assertTrue(same_given_name(first, second))
                self.assertTrue(same_given_name(second, first))

    def test_other_names_stay_apart(self) -> None:
        """Also those that share a short form, and a man and a woman."""
        for first, second in (
            ("John", "James"),
            ("Giuseppe", "Josephine"),
            ("Helena", "Magdalena"),
            ("Carl", "Otto"),
            ("Unheard", "Of"),
            ("", "John"),
        ):
            with self.subTest(first=first, second=second):
                self.assertFalse(same_given_name(first, second))

    def test_given_name_holds(self) -> None:
        """Word by word, an initial standing for a word."""
        self.assertTrue(given_name_holds("Maria Giuseppa", "Josephine"))
        self.assertTrue(given_name_holds("Maria Giuseppa", "Mary G."))
        self.assertFalse(given_name_holds("Josephine", "Maria Giuseppa"))
        self.assertFalse(given_name_holds("Mary", "Anna"))

    def test_scores(self) -> None:
        """A translated name is nearly as good as the same one."""
        self.assertEqual(score_given_names("Giuseppe", "Joseph"), 0.9)
        self.assertEqual(score_given_names("Maria Teresa", "Mary Theresa"), 0.9)
        self.assertEqual(score_given_names("Giuseppe", "Joseph A."), 0.5)
        self.assertEqual(score_given_names("Mary Elizabeth", "Mary Ann"), 0.5)
        self.assertEqual(score_given_names("John", "James"), 0.25)

    def test_given_texts_agree(self) -> None:
        """So relatives are linked through such a pair."""
        self.assertTrue(given_texts_agree(("giuseppe",), ("joseph",)))
        self.assertFalse(given_texts_agree(("giuseppe",), ("james",)))


# ------------------------------------------------------------
#
# PlacesTest
#
# ------------------------------------------------------------
class PlacesTest(unittest.TestCase):
    """A place the tree has is used, however the file writes it."""

    def setUp(self) -> None:
        """Open two empty trees."""
        self.source = self._database()
        self.tree = self._database()
        self.gwizard = GedGWizard(self.tree)
        self.gwizard.context["source_db"] = self.source

    def _database(self) -> Any:
        """Return an empty database, closed after the test."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        return db

    @staticmethod
    def _place(db: Any, name: str, inside: Any = None, title: str = "") -> Any:
        """Add a place and return it."""
        place = Place()
        place.set_name(PlaceName(value=name))
        place.set_title(title)
        if inside is not None:
            ref = PlaceRef()
            ref.ref = inside.handle
            place.add_placeref(ref)
        with DbTxn("place", db) as trans:
            db.add_place(place, trans)
        return place

    def _add_born_in(self, text: str) -> str:
        """Add an incoming person born there; return their place's handle."""
        place = self._place(self.source, text, title=text)
        event = Event()
        event.set_type(EventType.BIRTH)
        event.set_date_object(parser.parse("1880"))
        event.set_place_handle(place.handle)
        person = Person()
        name = Name()
        name.set_first_name("Carl")
        surname = Surname()
        surname.set_surname("Brenner")
        name.set_surname_list([surname])
        person.set_primary_name(name)
        with DbTxn("person", self.source) as trans:
            self.source.add_event(event, trans)
            ref = EventRef()
            ref.ref = event.handle
            person.set_birth_ref(ref)
            self.source.add_person(person, trans)
        self.gwizard.run_step(
            "apply",
            source_person_handle=person.handle,
            target_person_handle=None,
            resolutions={},
        )
        added = self.gwizard.context["person_map"][person.handle]
        birth = self.tree.get_person_from_handle(added).get_birth_ref().ref
        handle: str = self.tree.get_event_from_handle(birth).get_place_handle()
        return handle

    def test_one_place_written_many_ways(self) -> None:
        """No second place is added."""
        reno = self._place(self.tree, "Reno, Washoe, Nevada, USA")
        for text in (
            "Reno, Washoe, Nevada, United States",
            "reno,washoe,NEVADA,usa",
            "Reno, Washoe County, Nevada, USA",
            "Reno, Washoe Co., NV",
            "Reno, Washoe, , Nevada",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._add_born_in(text), reno.handle)
        self.assertEqual(self.tree.get_number_of_places(), 1)

    def test_nested_places_are_recognised(self) -> None:
        """A tree that encloses places in others has them too."""
        country = self._place(self.tree, "United States")
        state = self._place(self.tree, "Nevada", country)
        county = self._place(self.tree, "Washoe County", state)
        reno = self._place(self.tree, "Reno", county)
        self.assertEqual(self._add_born_in("Reno, Washoe, Nevada, USA"), reno.handle)
        self.assertEqual(self._add_born_in("Nevada, USA"), state.handle)

    def test_other_places_stay_apart(self) -> None:
        """A level more or less, or another name, is another place."""
        self._place(self.tree, "Reno, Washoe, Nevada, USA")
        state = self._place(
            self.tree, "New York", self._place(self.tree, "United States")
        )
        for text in (
            "Reno, Nevada, USA",
            "Washoe, Nevada, USA",
            "Washoe County, Nevada, USA",
            "Reno, Washoe, Ohio, USA",
        ):
            with self.subTest(text=text):
                count = self.tree.get_number_of_places()
                self._add_born_in(text)
                self.assertEqual(self.tree.get_number_of_places(), count + 1)
        # A bare "New York" may be the city.
        self.assertEqual(place_identity(self.tree, state)[-1], "united states")

    def test_a_short_name_with_a_full_title(self) -> None:
        """Two Renos whose titles differ are two places."""
        one = self._place(self.tree, "Reno", title="Reno, Washoe, Nevada")
        other = self._place(self.tree, "Reno", title="Reno, Parker, Texas")
        self.assertNotEqual(
            place_identity(self.tree, one), place_identity(self.tree, other)
        )
        self.assertEqual(self._add_born_in("Reno, Parker, TX, USA"), other.handle)

    def test_a_place_renamed_since_is_not_used(self) -> None:
        """What the merge remembers of the tree is checked before use."""
        reno = self._place(self.tree, "Reno, Washoe, Nevada, USA")
        self.assertEqual(self._add_born_in("Reno, Washoe, NV"), reno.handle)
        reno = self.tree.get_place_from_handle(reno.handle)
        reno.set_name(PlaceName(value="Sparks, Washoe, Nevada, USA"))
        with DbTxn("rename", self.tree) as trans:
            self.tree.commit_place(reno, trans)
        self.assertNotEqual(
            self._add_born_in("Reno, Washoe County, Nevada"), reno.handle
        )


if __name__ == "__main__":
    unittest.main()
