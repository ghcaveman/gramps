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
Tests that a merge keeps what the tree holds: a birth or death that disagrees
becomes an alternate event, relatives are not linked through a pair of people
with different first names, and records that fail to copy are reported.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import unittest
from typing import Any
from unittest.mock import patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.datehandler import parser
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_base import given_names_agree
from gramps.gen.gwizard.gwizard_filemerge_events import dates_conflict
from gramps.gen.gwizard.gwizardgedcom import (
    GedGWizard,
    format_link_preview,
    merge_problems,
)
from gramps.gen.lib import (
    ChildRef,
    Event,
    EventRef,
    EventType,
    Family,
    Media,
    MediaRef,
    Name,
    Person,
    Place,
    PlaceName,
    Surname,
)


# ------------------------------------------------------------
#
# KeepDataTest
#
# ------------------------------------------------------------
class KeepDataTest(unittest.TestCase):
    """Merge people made in memory and look at what the tree then holds."""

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

    def _person(
        self, db: Any, given: str, surname: str, birth: str = "", place: str = ""
    ) -> Any:
        """Add a man, with a birth when a date or place is given."""
        person = Person()
        person.set_gender(Person.MALE)
        person.set_primary_name(self._name(given, surname))
        with DbTxn("add", db) as trans:
            if birth or place:
                event = Event()
                event.set_type(EventType.BIRTH)
                event.set_date_object(parser.parse(birth))
                if place:
                    where = Place()
                    where.set_name(PlaceName(value=place))
                    db.add_place(where, trans)
                    event.set_place_handle(where.handle)
                db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.set_birth_ref(ref)
            db.add_person(person, trans)
        return person.handle

    @staticmethod
    def _name(given: str, surname: str, nickname: str = "") -> Name:
        """Return a name."""
        name = Name()
        name.set_first_name(given)
        name.set_nick_name(nickname)
        part = Surname()
        part.set_surname(surname)
        name.set_surname_list([part])
        return name

    def _father_and_child(self, db: Any, father: Any, child: Any) -> None:
        """Add a family of two."""
        family = Family()
        family.set_father_handle(father)
        ref = ChildRef()
        ref.ref = child
        family.add_child_ref(ref)
        with DbTxn("family", db) as trans:
            db.add_family(family, trans)
            person = db.get_person_from_handle(father)
            person.add_family_handle(family.handle)
            db.commit_person(person, trans)
            person = db.get_person_from_handle(child)
            person.add_parent_family_handle(family.handle)
            db.commit_person(person, trans)

    def _births(self, handle: Any) -> list[tuple[str, str]]:
        """Return the date and place of each birth of a tree person."""
        found = []
        for ref in self.tree.get_person_from_handle(handle).get_event_ref_list():
            event = self.tree.get_event_from_handle(ref.ref)
            where = event.get_place_handle()
            found.append(
                (
                    str(event.get_date_object()),
                    (
                        self.tree.get_place_from_handle(where).get_name().get_value()
                        if where
                        else ""
                    ),
                )
            )
        return found

    def _merge_birth(
        self, tree: tuple[str, str], incoming: tuple[str, str], times: int = 1
    ) -> list[tuple[str, str]]:
        """Merge one birth into another and return the tree person's births."""
        source = self._person(self.source, "Carl", "Brenner", *incoming)
        target = self._person(self.tree, "Carl", "Brenner", *tree)
        for _time in range(times):
            self.gwizard.run_step(
                "apply",
                source_person_handle=source,
                target_person_handle=target,
                resolutions={"birth_event": "source"},
            )
        return self._births(target)

    # ------------------------------------------------------------------
    # Births that disagree
    # ------------------------------------------------------------------
    def test_a_birth_a_year_off_is_added_beside_the_trees(self) -> None:
        """Dates in two years that follow each other are two dates."""
        births = self._merge_birth(("12 Mar 1850", ""), ("5 Jan 1851", ""), times=2)
        self.assertEqual(births, [("1850-03-12", ""), ("1851-01-05", "")])

    def test_another_place_is_added_beside_the_trees(self) -> None:
        """The tree's place is not replaced by one of equal detail."""
        births = self._merge_birth(
            ("12 Mar 1850", "Reno, Nevada"), ("12 Mar 1850", "Dayton, Ohio"), times=2
        )
        self.assertEqual(
            births, [("1850-03-12", "Reno, Nevada"), ("1850-03-12", "Dayton, Ohio")]
        )

    def test_a_fuller_birth_still_completes_the_trees(self) -> None:
        """More detail about the same birth goes into the one event."""
        births = self._merge_birth(
            ("1850", "Reno, Nevada"), ("12 Mar 1850", "Reno, Washoe, Nevada")
        )
        self.assertEqual(births, [("1850-03-12", "Reno, Washoe, Nevada")])

    def test_a_vaguer_birth_changes_nothing(self) -> None:
        """Less detail about the same birth leaves the tree's as it is."""
        births = self._merge_birth(
            ("12 Mar 1850", "Reno, Washoe, Nevada"), ("about 1850", "Nevada")
        )
        self.assertEqual(births, [("1850-03-12", "Reno, Washoe, Nevada")])

    def test_a_shared_birth_that_is_copied_keeps_its_picture(self) -> None:
        """The copy made of an event others share has the tree's picture."""
        target = self._person(self.tree, "Carl", "Brenner", "1850")
        twin = self._person(self.tree, "Otto", "Brenner")
        birth = self.tree.get_person_from_handle(target).get_birth_ref()
        with DbTxn("share", self.tree) as trans:
            media = Media()
            media.set_path("page.png")
            self.tree.add_media(media, trans)
            event = self.tree.get_event_from_handle(birth.ref)
            ref = MediaRef()
            ref.ref = media.handle
            event.add_media_reference(ref)
            self.tree.commit_event(event, trans)
            person = self.tree.get_person_from_handle(twin)
            person.add_event_ref(birth)
            self.tree.commit_person(person, trans)
        self.gwizard.run_step(
            "apply",
            source_person_handle=self._person(
                self.source, "Carl", "Brenner", "12 Mar 1850"
            ),
            target_person_handle=target,
            resolutions={"birth_event": "source"},
        )
        own = self.tree.get_person_from_handle(target).get_birth_ref().ref
        self.assertNotEqual(own, birth.ref)
        pictures = self.tree.get_event_from_handle(own).get_media_list()
        self.assertEqual([ref.ref for ref in pictures], [media.handle])

    def test_dates_conflict(self) -> None:
        """Only dates that cannot be made into one conflict."""
        for tree, incoming, expected in (
            ("1850", "12 Mar 1850", False),
            ("12 Mar 1850", "1850", False),
            ("12 Mar 1850", "12 Mar 1850", False),
            ("", "1850", False),
            ("1850", "", False),
            ("about 1850", "12 Mar 1851", False),
            ("between 1840 and 1845", "1842", False),
            ("before 1851", "12 Mar 1850", False),
            ("1850", "1851", True),
            ("12 Mar 1850", "13 Mar 1850", True),
            ("about 1850", "1853", True),
            ("about 1850", "before 1851", True),
            ("before 1851", "1860", True),
            ("between 1840 and 1845", "1850", True),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                self.assertEqual(
                    dates_conflict(parser.parse(tree), parser.parse(incoming)),
                    expected,
                )

    # ------------------------------------------------------------------
    # Relatives with another first name
    # ------------------------------------------------------------------
    def _add_son(self) -> tuple[Any, Any, Any]:
        """
        Pair an incoming John with the tree's James, as the compare window
        does by itself, and set up John's son to be added.
        """
        john = self._person(self.source, "John", "Keller")
        son = self._person(self.source, "Walter", "Keller", "1881")
        self._father_and_child(self.source, john, son)
        james = self._person(self.tree, "James", "Keller")
        self.gwizard.context["pair_map"] = {john: james, son: None}
        return john, son, james

    def _apply_son(self, son: Any) -> None:
        """Add the son as a new person, with any missing relatives."""
        self.gwizard.run_step(
            "apply",
            source_person_handle=son,
            target_person_handle=None,
            resolutions={},
            add_missing_relatives=True,
        )

    def test_james_does_not_become_the_father_for_john(self) -> None:
        """Nor is John added while the user has not decided on James."""
        john, son, james = self._add_son()
        preview = format_link_preview(self.gwizard.link_preview(son))
        self.assertIn("may be Keller, James", preview)
        self._apply_son(son)
        self.assertEqual(self.tree.get_number_of_families(), 0)
        self.assertEqual(self.tree.get_number_of_people(), 2)
        problems = merge_problems(self.gwizard.context)
        assert problems is not None
        self.assertIn("another first name", problems[1])
        self.assertEqual(self.gwizard.near_match(john), james)

    def test_a_pair_the_user_chose_is_linked(self) -> None:
        """The user may know that John and James are one person."""
        john, son, james = self._add_son()
        self.gwizard.context["chosen_pairs"] = {john: james}
        preview = format_link_preview(self.gwizard.link_preview(son))
        self.assertIn("in your tree as Keller, James", preview)
        self._apply_son(son)
        family = next(iter(self.tree.iter_families()))
        self.assertEqual(family.get_father_handle(), james)

    def test_not_a_match_lets_john_be_added(self) -> None:
        """Once the user refused James, John is a new person."""
        john, son, james = self._add_son()
        self.gwizard.context["pair_map"][john] = None
        self.gwizard.context["chosen_pairs"] = {john: None}
        self._apply_son(son)
        family = next(iter(self.tree.iter_families()))
        self.assertNotEqual(family.get_father_handle(), james)
        self.assertEqual(self.tree.get_number_of_people(), 3)

    def test_given_names_agree(self) -> None:
        """A shared initial or middle name is not enough."""
        for first, second, expected in (
            ("John", "John Henry", True),
            ("J.", "John", True),
            ("Catherine", "Katherine", True),
            ("Anna Maria", "Maria Anna", True),
            ("", "John", True),
            ("John", "James", False),
            ("John A.", "James A.", False),
            ("Mary Ann", "Sarah Ann", False),
        ):
            with self.subTest(first=first, second=second):
                people = []
                for given in (first, second):
                    person = Person()
                    person.set_primary_name(self._name(given, "Keller"))
                    people.append(person)
                self.assertEqual(given_names_agree(*people), expected)

    def test_a_nickname_counts_as_a_given_name(self) -> None:
        """Bill is William when the tree says so."""
        bill, william = Person(), Person()
        bill.set_primary_name(self._name("Bill", "Keller"))
        william.set_primary_name(self._name("William", "Keller", "Bill"))
        self.assertTrue(given_names_agree(bill, william))

    # ------------------------------------------------------------------
    # Records that cannot be copied
    # ------------------------------------------------------------------
    def test_a_failed_copy_is_reported(self) -> None:
        """The user is told which place the merge left out."""
        son = self._person(self.source, "Walter", "Keller", "1881", "Reno, Nevada")
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        with patch.object(self.tree, "add_place", side_effect=ValueError("broken")):
            self._apply_son(son)
        problems = merge_problems(self.gwizard.context)
        assert problems is not None
        self.assertEqual(problems[0], "Some details were not copied")
        self.assertIn("Place: Reno, Nevada", problems[1])

    def test_a_clean_merge_reports_nothing(self) -> None:
        """Nothing is shown when everything was copied."""
        self._apply_son(
            self._person(self.source, "Walter", "Keller", "1881", "Reno, Nevada")
        )
        self.assertIsNone(merge_problems(self.gwizard.context))


if __name__ == "__main__":
    unittest.main()
