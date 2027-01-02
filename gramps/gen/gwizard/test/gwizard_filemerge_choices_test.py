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
Tests for keeping the user's decisions between two openings of a file.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import json
import logging
import os
import tempfile
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.datehandler import parser
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard import gwizard_filemerge_choices
from gramps.gen.gwizard.gwizard_filemerge_choices import SavedChoices, choices_path
from gramps.gen.lib import (
    ChildRef,
    Event,
    EventRef,
    EventType,
    Family,
    Name,
    Person,
    Surname,
    Url,
)


# ------------------------------------------------------------
#
# ChoicesTest
#
# ------------------------------------------------------------
class ChoicesTest(unittest.TestCase):
    """Save decisions about one export and read them for another."""

    def setUp(self) -> None:
        """Make a folder to save in."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "sub", "tree.json")

    def _export(self) -> Any:
        """Return an empty database that stands for an incoming file."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        return db

    @staticmethod
    def _person(
        db: Any,
        given: str,
        number: str,
        birth: str = "",
        ancestry: str = "",
        father: Any = None,
    ) -> Any:
        """Add a Keller, perhaps with an Ancestry page and a father."""
        person = Person()
        person.set_gramps_id(number)
        name = Name()
        name.set_first_name(given)
        surname = Surname()
        surname.set_surname("Keller")
        name.set_surname_list([surname])
        person.set_primary_name(name)
        if ancestry:
            url = Url()
            url.set_path(
                "https://www.ancestry.com/family-tree/person/tree/%s/person/%s/facts"
                % tuple(ancestry.split("/"))
            )
            person.add_url(url)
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
            if father:
                family = Family()
                family.set_father_handle(father)
                child = ChildRef()
                child.ref = person.handle
                family.add_child_ref(child)
                db.add_family(family, trans)
                person.add_parent_family_handle(family.handle)
                db.commit_person(person, trans)
        return person.handle

    def _save(self, db: Any, handle: Any, match: str, file_name: str = "a.ged") -> None:
        """Save a picked match for a person."""
        saved = SavedChoices(self.path, db, file_name)
        choice = saved.choice(handle)
        choice.chosen, choice.match = True, match
        self.assertTrue(saved.save())

    def _matches(self, db: Any, file_name: str = "b.ged") -> dict[Any, str | None]:
        """Return the matches read for a file's people."""
        saved = SavedChoices(self.path, db, file_name)
        return {handle: one.match for handle, one in saved.by_person.items()}

    def test_everything_decided_comes_back(self) -> None:
        """Opening the same file again."""
        db = self._export()
        john = self._person(db, "John", "I1", "1850")
        self._person(db, "Carl", "I2", "1850")
        saved = SavedChoices(self.path, db, "a.ged")
        choice = saved.choice(john)
        choice.chosen, choice.rejected, choice.merged = True, ["t1", "t2"], "t3"
        self.assertTrue(saved.save())
        again = SavedChoices(self.path, db, "a.ged")
        self.assertEqual(again.by_person, {john: choice})
        self.assertEqual(again.count(), 1)

    def test_an_ancestry_id_outlives_a_new_number(self) -> None:
        """RootsMagic numbers people anew; a corrected name does no harm."""
        old, new = self._export(), self._export()
        self._save(old, self._person(old, "John", "I1", ancestry="7/100"), "t1")
        self._person(new, "John", "I1", ancestry="7/200")
        john = self._person(new, "John Henry", "I2", "1850", ancestry="7/100")
        self.assertEqual(self._matches(new), {john: "t1"})

    def test_two_people_of_one_ancestry_tree_are_never_confused(self) -> None:
        """Though all else is the same."""
        old, new = self._export(), self._export()
        self._save(old, self._person(old, "John", "I1", "1850", "7/100"), "t1")
        self._person(new, "John", "I1", "1850", "7/200")
        self.assertEqual(self._matches(new, "a.ged"), {})

    def test_birth_and_parents_outlive_a_new_number(self) -> None:
        """Without Ancestry IDs."""
        old, new = self._export(), self._export()
        for db, number in ((old, "I5"), (new, "I9")):
            father = self._person(db, "Carl", "F" + number)
            john = self._person(db, "John", number, "1850", father=father)
            if db is old:
                self._save(db, john, "t1")
        self.assertEqual(self._matches(new), {john: "t1"})

    def test_a_bare_name_counts_only_in_the_same_file(self) -> None:
        """I1 John Keller of another file can be anyone."""
        old, new = self._export(), self._export()
        self._save(old, self._person(old, "John", "I1"), "t1")
        john = self._person(new, "John", "I1")
        self.assertEqual(self._matches(new, "b.ged"), {})
        self.assertEqual(self._matches(new, "a.ged"), {john: "t1"})

    def test_people_of_other_files_are_kept(self) -> None:
        """Saving, or forgetting, for one file leaves the others' alone."""
        first, second = self._export(), self._export()
        john = self._person(first, "John", "I1", "1850")
        carl = self._person(second, "Carl", "I1", "1850")
        self._save(first, john, "t1")
        self._save(second, carl, "t2")
        saved = SavedChoices(self.path, second, "a.ged")
        saved.forget()
        self.assertTrue(saved.save())
        self.assertEqual(self._matches(first), {john: "t1"})
        self.assertEqual(self._matches(second), {})

    def test_forgetting_one_person(self) -> None:
        """Someone else's stays."""
        db = self._export()
        john, carl = self._person(db, "John", "I1"), self._person(db, "Carl", "I2")
        self._save(db, john, "t1")
        self._save(db, carl, "t2")
        saved = SavedChoices(self.path, db, "a.ged")
        saved.forget(john)
        saved.save()
        self.assertEqual(self._matches(db, "a.ged"), {carl: "t2"})

    def test_a_damaged_file_is_set_aside(self) -> None:
        """It is renamed, and a new one is begun."""
        os.makedirs(os.path.dirname(self.path))
        for text in ("{", "[]", '{"version": 1, "people": [{"no": 1}]}'):
            with self.subTest(text=text):
                with open(self.path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                logging.disable(logging.WARNING)
                self.addCleanup(logging.disable, logging.NOTSET)
                db = self._export()
                self._save(db, self._person(db, "John", "I1"), "t1")
                self.assertEqual(len(self._matches(db, "a.ged")), 1)
                with open(self.path + ".bad", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), text)

    def test_a_file_of_a_later_version_is_left_alone(self) -> None:
        """It is neither used nor overwritten."""
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"version": 99, "people": []}, handle)
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        db = self._export()
        self._save(db, self._person(db, "John", "I1"), "t1")
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["version"], 99)

    def test_a_failed_save_is_reported(self) -> None:
        """Here the folder's place is taken by a file."""
        with open(os.path.dirname(self.path), "w", encoding="utf-8"):
            pass
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.assertFalse(SavedChoices(self.path, self._export(), "a.ged").save())

    def test_the_file_is_named_after_the_tree(self) -> None:
        """A tree in memory has none."""
        self.assertEqual(choices_path(self._export()), "")
        folder = tempfile.gettempdir()
        db = MagicMock()
        db.get_save_path.return_value = folder
        db.get_dbid.return_value = "6a/5 b"
        with patch.object(gwizard_filemerge_choices, "USER_DATA", folder):
            self.assertEqual(
                choices_path(db),
                os.path.join(folder, "gwizard", "filemerge", "6a_5_b.json"),
            )


if __name__ == "__main__":
    unittest.main()
