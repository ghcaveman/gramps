#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026       Gramps Development Team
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
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#

"""
Tests for repairing Family Trees whose records cannot be loaded.

# python3 -m unittest gramps.plugins.db.dbapi.test.recovery_test -v
"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import orjson

from gramps.gen.db import DbTxn
from gramps.gen.db.recovery import (
    is_tree_locked,
    repair_tree,
    scan_database,
    scan_tree,
    strip_unknown_objects,
)
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, Name, Note, Person, Surname


def _make_tree(dirpath):
    """
    Create a small SQLite Family Tree with two people and a note.
    """
    db = make_database("sqlite")
    db.load(dirpath)
    handles = []
    with DbTxn("create", db) as trans:
        for first, last in (("John", "Smith"), ("Mary", "Jones")):
            person = Person()
            name = Name()
            name.set_first_name(first)
            surname = Surname()
            surname.set_surname(last)
            name.add_surname(surname)
            person.set_primary_name(name)
            attribute = Attribute()
            attribute.set_value("example")
            person.add_attribute(attribute)
            handles.append(db.add_person(person, trans))
        note = Note("An example note")
        handles.append(db.add_note(note, trans))
    db.close()
    with open(os.path.join(dirpath, "database.txt"), "w", encoding="utf8") as file:
        file.write("sqlite")
    return handles


def _edit_json(dirpath, table, handle, edit):
    conn = sqlite3.connect(os.path.join(dirpath, "sqlite.db"))
    (json_data,) = conn.execute(
        "SELECT json_data FROM %s WHERE handle = ?" % table, [handle]
    ).fetchone()
    new_data = edit(orjson.loads(json_data)) if edit else "{not json"
    if not isinstance(new_data, str):
        new_data = orjson.dumps(new_data).decode()
    conn.execute(
        "UPDATE %s SET json_data = ? WHERE handle = ?" % table, [new_data, handle]
    )
    conn.commit()
    conn.close()


def _add_unknown_data(data):
    """
    Simulate data written by a newer Gramps: an attribute this version
    doesn't have, and an unknown object inside a list.
    """
    data["future_field"] = {"_class": "FutureThing", "value": 1}
    data["attribute_list"].append({"_class": "FutureAttribute", "value": 2})
    return data


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.dirpath = tempfile.mkdtemp(prefix="gramps-recovery-")
        self.person1, self.person2, self.note = _make_tree(self.dirpath)

    def tearDown(self):
        shutil.rmtree(self.dirpath, ignore_errors=True)

    def test_healthy_tree_has_no_problems(self):
        scan = scan_tree(self.dirpath)
        self.assertFalse(scan.has_problems)
        self.assertEqual(scan.records_checked, 3)

    def test_scan_finds_unknown_and_unreadable_records(self):
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        _edit_json(self.dirpath, "note", self.note, None)

        scan = scan_tree(self.dirpath)

        self.assertEqual(scan.integrity, "ok")
        self.assertEqual([p.handle for p in scan.unknown], [self.person1])
        self.assertEqual([p.handle for p in scan.unreadable], [self.note])
        self.assertEqual(
            scan.unknown_class_counts(), {"FutureThing": 1, "FutureAttribute": 1}
        )

    def test_scan_does_not_change_the_file(self):
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        dbfile = os.path.join(self.dirpath, "sqlite.db")
        with open(dbfile, "rb") as file:
            before = file.read()
        scan_tree(self.dirpath)
        with open(dbfile, "rb") as file:
            self.assertEqual(file.read(), before)

    def test_repair_removes_unknown_data_and_keeps_the_rest(self):
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)

        result = repair_tree(self.dirpath, timestamp="T1")

        self.assertEqual(result.records_fixed, 1)
        self.assertFalse(result.remaining.has_problems)
        self.assertTrue(os.path.isfile(result.backup_file))
        with open(result.report_file, encoding="utf8") as file:
            report = file.read()
        self.assertIn("FutureThing", report)
        self.assertIn("FutureAttribute", report)

        db = make_database("sqlite")
        db.load(self.dirpath)
        try:
            person = db.get_person_from_handle(self.person1)
            self.assertEqual(person.get_primary_name().get_first_name(), "John")
            self.assertEqual(len(person.get_attribute_list()), 1)
            self.assertFalse(hasattr(person, "future_field"))
        finally:
            db.close()

    def test_backup_keeps_the_original_data(self):
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        result = repair_tree(self.dirpath, timestamp="T2")
        conn = sqlite3.connect(result.backup_file)
        (json_data,) = conn.execute(
            "SELECT json_data FROM person WHERE handle = ?", [self.person1]
        ).fetchone()
        conn.close()
        self.assertIn("FutureThing", json_data)

    def test_unreadable_records_are_kept_unless_asked(self):
        _edit_json(self.dirpath, "note", self.note, None)

        result = repair_tree(self.dirpath, timestamp="T3")
        self.assertEqual(result.records_kept, 1)
        self.assertEqual(len(result.remaining.unreadable), 1)

        result = repair_tree(self.dirpath, remove_unreadable=True, timestamp="T4")
        self.assertEqual(result.records_removed, 1)
        self.assertFalse(result.remaining.has_problems)
        with open(result.report_file, encoding="utf8") as file:
            self.assertIn("{not json", file.read())

    def test_locked_tree_is_not_repaired(self):
        with open(os.path.join(self.dirpath, "lock"), "w", encoding="utf8") as file:
            file.write("someone")
        self.assertTrue(is_tree_locked(self.dirpath))
        with self.assertRaises(RuntimeError):
            repair_tree(self.dirpath)

    def test_scan_open_database(self):
        _edit_json(self.dirpath, "person", self.person2, _add_unknown_data)
        db = make_database("sqlite")
        db.load(self.dirpath)
        try:
            scan = scan_database(db)
        finally:
            db.close()
        self.assertEqual([p.handle for p in scan.unknown], [self.person2])
        self.assertEqual(scan.unreadable, [])


class StripUnknownObjectsTest(unittest.TestCase):
    def test_unknown_value_in_known_attribute_gets_default(self):
        data = {
            "_class": "Attribute",
            "type": {"_class": "", "value": 1},
            "value": "x",
        }
        new_data, removed = strip_unknown_objects(data)
        self.assertEqual(new_data["type"]["_class"], "AttributeType")
        self.assertEqual(removed[0][0], "")

    def test_unknown_record_type(self):
        new_data, removed = strip_unknown_objects({"_class": "FutureRecord"})
        self.assertIsNone(new_data)
        self.assertEqual(len(removed), 1)


if __name__ == "__main__":
    unittest.main()
