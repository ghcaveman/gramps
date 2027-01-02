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
Tests for finding out whom a change to the tree concerns.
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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_base import CandidateMatcher
from gramps.gen.gwizard.gwizard_filemerge_match import (
    SCOPES,
    FileMergeCandidateFinder,
    MatchSettings,
)
from gramps.gen.gwizard.gwizard_filemerge_refresh import (
    TreeChanges,
    concerned_people,
    with_family,
)
from gramps.gen.lib import (
    ChildRef,
    Citation,
    Event,
    EventRef,
    Family,
    Name,
    Person,
    Source,
    Surname,
)


# ------------------------------------------------------------
#
# RefreshTest
#
# ------------------------------------------------------------
class RefreshTest(unittest.TestCase):
    """Change a small tree and see who is found."""

    def setUp(self) -> None:
        """Make four generations, father to son."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        self.line = [self._person(name, "Keller") for name in ("A", "B", "C", "D")]
        for father, son in zip(self.line, self.line[1:]):
            self._family(father, son)
        self.changes = TreeChanges(self.db)
        self.addCleanup(self.changes.close)

    def _person(self, given: str, surname: str) -> Any:
        """Add a person and return the handle."""
        person = Person()
        person.set_primary_name(self._name(given, surname))
        with DbTxn("person", self.db) as trans:
            self.db.add_person(person, trans)
        return person.handle

    @staticmethod
    def _name(given: str, surname: str) -> Name:
        """Return a name."""
        name = Name()
        name.set_first_name(given)
        part = Surname()
        part.set_surname(surname)
        name.set_surname_list([part])
        return name

    def _family(self, father: Any, son: Any) -> None:
        """Add the family of a father and son."""
        family = Family()
        family.set_father_handle(father)
        ref = ChildRef()
        ref.ref = son
        family.add_child_ref(ref)
        with DbTxn("family", self.db) as trans:
            self.db.add_family(family, trans)
            person = self.db.get_person_from_handle(father)
            person.add_family_handle(family.handle)
            self.db.commit_person(person, trans)
            person = self.db.get_person_from_handle(son)
            person.add_parent_family_handle(family.handle)
            self.db.commit_person(person, trans)

    def _rename(self, handle: Any, given: str, surname: str) -> None:
        """Give a person another name."""
        person = self.db.get_person_from_handle(handle)
        person.set_primary_name(self._name(given, surname))
        with DbTxn("rename", self.db) as trans:
            self.db.commit_person(person, trans)

    def test_a_changed_person_is_found_once(self) -> None:
        """Asking takes the changes, so the next time there are none."""
        self._rename(self.line[1], "Bert", "Keller")
        self.assertEqual(self.changes.take_people(), {self.line[1]})
        self.assertEqual(self.changes.take_people(), set())

    def test_a_changed_citation_leads_to_its_people(self) -> None:
        """A citation of an event concerns everyone who has the event."""
        source, citation, event = Source(), Citation(), Event()
        with DbTxn("event", self.db) as trans:
            self.db.add_source(source, trans)
            citation.set_reference_handle(source.handle)
            self.db.add_citation(citation, trans)
            event.add_citation(citation.handle)
            self.db.add_event(event, trans)
            for handle in self.line[:2]:
                person = self.db.get_person_from_handle(handle)
                ref = EventRef()
                ref.ref = event.handle
                person.add_event_ref(ref)
                self.db.commit_person(person, trans)
        self.changes.clear()
        citation.set_page("page 5")
        with DbTxn("page", self.db) as trans:
            self.db.commit_citation(citation, trans)
        self.assertEqual(self.changes.take_people(), set(self.line[:2]))

    def test_an_undone_change_is_found(self) -> None:
        """Undo changes the tree as well."""
        self._rename(self.line[1], "Bert", "Keller")
        self.changes.clear()
        self.db.undo()
        self.assertEqual(self.changes.take_people(), {self.line[1]})

    def test_a_rebuild_means_unknown(self) -> None:
        """After an import, say, anyone may have changed."""
        self.db.request_rebuild()
        self.assertIsNone(self.changes.take_people())
        self.assertEqual(self.changes.take_people(), set())

    def test_nothing_is_heard_after_closing(self) -> None:
        """A closed window no longer listens."""
        self.changes.close()
        self._rename(self.line[1], "Bert", "Keller")
        self.assertEqual(self.changes.take_people(), set())

    def test_families_by_steps(self) -> None:
        """Each step reaches one family further."""
        self.assertEqual(
            with_family(self.db, self.line[:1], steps=2), set(self.line[:3])
        )

    def test_concerned_people(self) -> None:
        """A match lost concerns people up to two families away."""
        pairs = {handle: handle for handle in self.line}
        self.assertEqual(
            concerned_people(self.db, self.db, set(), pairs, dict(pairs)), set()
        )
        alone = self._person("Z", "Roth")
        old = dict(pairs) | {alone: alone}
        new = dict(old) | {alone: None}
        self.assertEqual(concerned_people(self.db, self.db, set(), old, new), {alone})
        self.assertEqual(
            concerned_people(self.db, self.db, {self.line[0]}, old, old),
            set(self.line),
        )

    def test_a_relative_who_changes_changes_the_match(self) -> None:
        """Renaming a son changes what his father is matched by."""
        finder = FileMergeCandidateFinder(CandidateMatcher(self.db), MatchSettings())
        for handle in self.db.iter_person_handles():
            finder.add_target(handle, self.db.get_person_from_handle(handle), self.db)
        self._rename(self.line[1], "Bert", "Keller")
        near = with_family(self.db, {self.line[1]})
        moved, _keys = finder.update_targets(near, self.db)
        self.assertEqual(moved, set(self.line[:3]))
        self.assertEqual(finder.family(self.line[0]).children[0].names, ("bert",))

    def test_an_updated_index_ranks_like_a_new_one(self) -> None:
        """After people change, are added or go, every scope agrees."""
        sources = [
            self.db.get_person_from_handle(self._person(*name))
            for name in (("John", "Keller"), ("Anna", "Roth"), ("Otto", "Stone"))
        ]
        for scope in SCOPES:
            with self.subTest(scope=scope):
                target = self._person("John", "Keller")
                matcher = CandidateMatcher(self.db)
                settings = MatchSettings(scope=scope, max_shown=3)
                finder = FileMergeCandidateFinder(matcher, settings)
                for handle in self.db.iter_person_handles():
                    finder.add_target(
                        handle, self.db.get_person_from_handle(handle), self.db
                    )
                self.assertEqual(finder.update_targets([target], self.db)[0], set())
                for name in (("Anna", "Roth"), ("Otto", "Stein"), None):
                    before = {
                        one.handle: finder.rank(matcher.profile(one), one, self.db)
                        for one in sources
                    }
                    if name:
                        self._rename(target, *name)
                    else:
                        with DbTxn("remove", self.db) as trans:
                            self.db.remove_person(target, trans)
                    moved, keys = finder.update_targets([target], self.db)
                    self.assertEqual(moved, {target})
                    fresh = FileMergeCandidateFinder(matcher, settings)
                    for handle in self.db.iter_person_handles():
                        fresh.add_target(
                            handle, self.db.get_person_from_handle(handle), self.db
                        )
                    for one in sources:
                        profile = matcher.profile(one)
                        wanted = fresh.rank(profile, one, self.db)
                        self.assertEqual(finder.rank(profile, one, self.db), wanted)
                        if wanted != before[one.handle]:
                            self.assertTrue(
                                finder.rank_may_change(
                                    profile,
                                    one,
                                    self.db,
                                    before[one.handle],
                                    moved,
                                    keys,
                                )
                            )


if __name__ == "__main__":
    unittest.main()
