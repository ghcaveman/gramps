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
Tests for matching people by their families and by their other names.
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
from gramps.gen.gwizard.gwizard_base import CandidateMatcher, sound_key
from gramps.gen.gwizard.gwizard_filemerge_match import (
    FileMergeCandidateFinder,
    MatchSettings,
    score_percent,
)
from gramps.gen.lib import (
    ChildRef,
    Event,
    EventRef,
    EventType,
    Family,
    Name,
    Person,
    Surname,
)

MALE, FEMALE = Person.MALE, Person.FEMALE


# ------------------------------------------------------------
#
# FamilyMatchTest
#
# ------------------------------------------------------------
class FamilyMatchTest(unittest.TestCase):
    """Rank the tree's people for an incoming one."""

    def setUp(self) -> None:
        """Open two empty trees."""
        self.source = self._database()
        self.tree = self._database()

    def _database(self) -> Any:
        """Return an empty database, closed after the test."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        return db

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

    def _person(
        self,
        db: Any,
        given: str,
        surname: str,
        gender: int = MALE,
        birth: str = "",
        also: tuple[str, str] | None = None,
        nickname: str = "",
    ) -> Any:
        """Add a person, perhaps with an alternate name."""
        person = Person()
        person.set_gender(gender)
        person.set_primary_name(self._name(given, surname, nickname))
        if also:
            person.add_alternate_name(self._name(*also))
        with DbTxn("person", db) as trans:
            if birth:
                event = Event()
                event.set_type(EventType.BIRTH)
                event.set_date_object(parser.parse(birth))
                db.add_event(event, trans)
                ref = EventRef()
                ref.ref = event.handle
                person.set_birth_ref(ref)
            db.add_person(person, trans)
        return person.handle

    def _family(self, db: Any, father: Any, mother: Any, *children: Any) -> None:
        """Add a family."""
        family = Family()
        family.set_father_handle(father)
        family.set_mother_handle(mother)
        for child in children:
            ref = ChildRef()
            ref.ref = child
            family.add_child_ref(ref)
        with DbTxn("family", db) as trans:
            db.add_family(family, trans)
            for handle in (father, mother):
                if handle:
                    person = db.get_person_from_handle(handle)
                    person.add_family_handle(family.handle)
                    db.commit_person(person, trans)
            for handle in children:
                person = db.get_person_from_handle(handle)
                person.add_parent_family_handle(family.handle)
                db.commit_person(person, trans)

    def _rank(self, handle: Any) -> dict[Any, int]:
        """Return the percentage of each candidate, the best one first."""
        matcher = CandidateMatcher(self.tree)
        finder = FileMergeCandidateFinder(matcher, MatchSettings())
        for one in self.tree.iter_person_handles():
            finder.add_target(one, self.tree.get_person_from_handle(one), self.tree)
        person = self.source.get_person_from_handle(handle)
        ranked = finder.rank(matcher.profile(person, self.source), person, self.source)
        for score, one in ranked:
            self.assertEqual(
                finder.score(
                    matcher.profile(person, self.source), person, self.source, one
                ),
                score,
            )
        return {one: score_percent(score) for score, one in ranked}

    # ------------------------------------------------------------------
    # Families
    # ------------------------------------------------------------------
    def test_the_right_wife_decides_between_namesakes(self) -> None:
        """Of two undated John Kellers the one married to Clara is first."""
        john = self._person(self.source, "John", "Keller")
        self._family(
            self.source, john, self._person(self.source, "Clara", "Roth", FEMALE)
        )
        handles = []
        for wife in ("Mary", "Clara", "Anna"):
            handles.append(self._person(self.tree, "John", "Keller"))
            self._family(
                self.tree, handles[-1], self._person(self.tree, wife, "Roth", FEMALE)
            )
        ranked = self._rank(john)
        self.assertEqual(next(iter(ranked)), handles[1])
        self.assertGreater(ranked[handles[1]], ranked[handles[0]] + 10)

    def test_each_kind_of_relative_counts(self) -> None:
        """Parents and children tell namesakes apart as well."""
        for role in ("father", "mother", "child"):
            with self.subTest(role=role):
                self.source, self.tree = self._database(), self._database()

                def add(db: Any, given: str, role: str = role) -> Any:
                    """Add a John with one relative in the role."""
                    john = self._person(db, "John", "Keller")
                    gender = FEMALE if role == "mother" else MALE
                    other = self._person(db, given, "Keller", gender)
                    if role == "father":
                        self._family(db, other, None, john)
                    elif role == "mother":
                        self._family(db, None, other, john)
                    else:
                        self._family(db, john, None, other)
                    return john

                john = add(self.source, "Robin")
                wrong, right = add(self.tree, "Walter"), add(self.tree, "Robin")
                self.assertGreater(self._rank(john)[right], self._rank(john)[wrong])

    def test_a_brother_gains_nothing_from_the_same_parents(self) -> None:
        """James has John's parents, which does not make him John."""
        scores = []
        for with_parents in (False, True):
            self.source, self.tree = self._database(), self._database()
            john = self._person(self.source, "John", "Keller")
            james = self._person(self.tree, "James", "Keller")
            if with_parents:
                for db, child in ((self.source, john), (self.tree, james)):
                    self._family(
                        db,
                        self._person(db, "Carl", "Keller"),
                        self._person(db, "Clara", "Roth", FEMALE),
                        child,
                    )
            scores.append(self._rank(john)[james])
        self.assertEqual(scores[0], scores[1])

    def test_missing_relatives_say_nothing(self) -> None:
        """A tree person without a family is not marked down."""
        john = self._person(self.source, "John", "Keller", birth="1850")
        alone = self._person(self.tree, "John", "Keller", birth="1850")
        before = self._rank(john)[alone]
        self._family(
            self.source, john, self._person(self.source, "Clara", "Roth", FEMALE)
        )
        self.assertEqual(self._rank(john)[alone], before)

    # ------------------------------------------------------------------
    # Other names
    # ------------------------------------------------------------------
    def test_a_maiden_name_kept_as_alternate_is_found(self) -> None:
        """On either side."""
        for tree_side in (True, False):
            with self.subTest(tree_side=tree_side):
                self.source, self.tree = self._database(), self._database()
                dbs = [self.source, self.tree]
                plain, other = dbs if tree_side else dbs[::-1]
                one = self._person(plain, "Clara", "Roth", FEMALE, "1880")
                two = self._person(
                    other, "Clara", "Keller", FEMALE, "1880", also=("Clara", "Roth")
                )
                incoming, known = (one, two) if tree_side else (two, one)
                self.assertGreater(self._rank(incoming)[known], 80)

    def test_a_wife_under_her_husbands_surname_is_found(self) -> None:
        """Clara Roth, wife of John Keller, is the tree's Clara Keller."""
        clara = self._person(self.source, "Clara", "Roth", FEMALE, "1880")
        self._family(self.source, self._person(self.source, "John", "Keller"), clara)
        known = self._person(self.tree, "Clara", "Keller", FEMALE, "1880")
        other = self._person(self.tree, "Emma", "Keller", FEMALE, "1880")
        ranked = self._rank(clara)
        self.assertEqual(next(iter(ranked)), known)
        self.assertGreater(ranked[known], ranked.get(other, 0) + 20)

    def test_a_nickname_matches_a_given_name(self) -> None:
        """Bill is the William whose nickname is Bill."""
        bill = self._person(self.source, "Bill", "Keller", birth="1880")
        william = self._person(
            self.tree, "William", "Keller", birth="1880", nickname="Bill"
        )
        self.assertGreater(self._rank(bill)[william], 80)

    def test_letters_for_one_sound(self) -> None:
        """Koch is found as Cook, and Jacono as Iacono."""
        for one, other in (
            ("Koch", "Cook"),
            ("Jacono", "Iacono"),
            ("Wagner", "Vagner"),
        ):
            self.assertEqual(sound_key(one), sound_key(other))
        self.assertNotEqual(sound_key("Koch"), sound_key("Roth"))
        self.assertEqual(sound_key(""), "")
        koch = self._person(self.source, "Carl", "Koch", birth="1880")
        cook = self._person(self.tree, "Carl", "Cook", birth="1880")
        self.assertIn(cook, self._rank(koch))


if __name__ == "__main__":
    unittest.main()
