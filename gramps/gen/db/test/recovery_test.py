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
Tests for repairing Family Trees whose records cannot be loaded.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.exceptions import DbException
from gramps.gen.db.recovery import (
    check_record,
    is_tree_locked,
    repair_tree,
    scan_database,
    scan_tree,
    strip_unknown_objects,
)
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Attribute, Name, Note, Person, Surname
from gramps.gen.types import AnyHandle


def _make_tree(dirpath: str) -> tuple[AnyHandle, AnyHandle, AnyHandle]:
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
        handles.append(db.add_note(Note("An example note"), trans))
    db.close()
    with open(os.path.join(dirpath, "database.txt"), "w", encoding="utf8") as file:
        file.write("sqlite")
    return handles[0], handles[1], handles[2]


def _edit_json(
    dirpath: str,
    table: str,
    handle: AnyHandle,
    edit: Callable[[dict[str, Any]], dict[str, Any]] | None,
) -> None:
    """
    Change a record's stored JSON; with no edit function, make it invalid.
    """
    conn = sqlite3.connect(os.path.join(dirpath, "sqlite.db"))
    (json_data,) = conn.execute(
        f"SELECT json_data FROM {table} WHERE handle = ?", [handle]
    ).fetchone()
    if edit is None:
        new_json = "{not json"
    else:
        new_json = json.dumps(edit(json.loads(json_data)))
    conn.execute(
        f"UPDATE {table} SET json_data = ? WHERE handle = ?", [new_json, handle]
    )
    conn.commit()
    conn.close()


def _add_unknown_data(data: dict[str, Any]) -> dict[str, Any]:
    """
    Simulate data written by a newer Gramps: an attribute this version
    doesn't have, and an unknown object inside a list.
    """
    data["future_field"] = {"_class": "FutureThing", "value": 1}
    data["attribute_list"].append({"_class": "FutureAttribute", "value": 2})
    return data


# -------------------------------------------------------------------------
#
# RecoveryTest
#
# -------------------------------------------------------------------------
class RecoveryTest(unittest.TestCase):
    """
    Scan and repair a real SQLite Family Tree on disk.
    """

    def setUp(self) -> None:
        """
        Create a small Family Tree in a temporary directory.
        """
        self.dirpath = tempfile.mkdtemp(prefix="gramps-recovery-")
        self.person1, self.person2, self.note = _make_tree(self.dirpath)

    def tearDown(self) -> None:
        """
        Remove the temporary Family Tree.
        """
        shutil.rmtree(self.dirpath, ignore_errors=True)

    def test_healthy_tree(self) -> None:
        """
        A normal tree reports no problems.
        """
        scan = scan_tree(self.dirpath)
        self.assertFalse(scan.has_problems)
        self.assertEqual(scan.records_checked, 3)

    def test_scan_finds_problems(self) -> None:
        """
        Unknown object types and invalid JSON are both found.
        """
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        _edit_json(self.dirpath, "note", self.note, None)

        scan = scan_tree(self.dirpath)

        self.assertEqual(scan.integrity, "ok")
        self.assertEqual([p.handle for p in scan.unknown], [self.person1])
        self.assertEqual([p.handle for p in scan.unreadable], [self.note])
        self.assertEqual(
            scan.unknown_class_counts(), {"FutureThing": 1, "FutureAttribute": 1}
        )

    def test_scan_is_read_only(self) -> None:
        """
        Scanning leaves the database file byte-for-byte unchanged.
        """
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        dbfile = os.path.join(self.dirpath, "sqlite.db")
        with open(dbfile, "rb") as file:
            before = file.read()
        scan_tree(self.dirpath)
        with open(dbfile, "rb") as file:
            self.assertEqual(file.read(), before)

    def test_scan_without_file(self) -> None:
        """
        A directory with no database file is reported, not raised.
        """
        os.remove(os.path.join(self.dirpath, "sqlite.db"))
        scan = scan_tree(self.dirpath)
        self.assertTrue(scan.fatal)
        self.assertTrue(scan.has_problems)

    def test_old_storage_format(self) -> None:
        """
        A tree that still stores records as blobs must be upgraded first.
        """
        conn = sqlite3.connect(os.path.join(self.dirpath, "sqlite.db"))
        conn.execute("DROP TABLE note")
        conn.execute("CREATE TABLE note (handle TEXT, blob_data BLOB)")
        conn.commit()
        conn.close()
        self.assertTrue(scan_tree(self.dirpath).fatal)
        with self.assertRaises(DbException):
            repair_tree(self.dirpath, timestamp="OLD")

    def test_repair_unknown_data(self) -> None:
        """
        Repair removes only the unknown objects, and the tree then loads.
        """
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

    def test_backup_keeps_original(self) -> None:
        """
        The backup taken before repair still has the removed data.
        """
        _edit_json(self.dirpath, "person", self.person1, _add_unknown_data)
        result = repair_tree(self.dirpath, timestamp="T2")
        conn = sqlite3.connect(result.backup_file)
        (json_data,) = conn.execute(
            "SELECT json_data FROM person WHERE handle = ?", [self.person1]
        ).fetchone()
        conn.close()
        self.assertIn("FutureThing", json_data)

    def test_unreadable_kept_or_removed(self) -> None:
        """
        Unreadable records are deleted only when removal is requested.
        """
        _edit_json(self.dirpath, "note", self.note, None)

        result = repair_tree(self.dirpath, timestamp="T3")
        self.assertEqual(result.records_kept, 1)
        self.assertEqual(len(result.remaining.unreadable), 1)

        result = repair_tree(self.dirpath, remove_unreadable=True, timestamp="T4")
        self.assertEqual(result.records_removed, 1)
        self.assertFalse(result.remaining.has_problems)
        with open(result.report_file, encoding="utf8") as file:
            self.assertIn("{not json", file.read())

    def test_locked_tree(self) -> None:
        """
        A tree with a lock file is refused, and nothing is written.
        """
        with open(os.path.join(self.dirpath, "lock"), "w", encoding="utf8") as file:
            file.write("someone")
        self.assertTrue(is_tree_locked(self.dirpath))
        with self.assertRaises(DbException):
            repair_tree(self.dirpath, timestamp="T5")
        self.assertFalse(
            os.path.exists(os.path.join(self.dirpath, "repair-report-T5.txt"))
        )

    def test_repair_without_file(self) -> None:
        """
        Repairing a directory with no database file raises DbException.
        """
        os.remove(os.path.join(self.dirpath, "sqlite.db"))
        with self.assertRaises(DbException):
            repair_tree(self.dirpath)

    def test_scan_open_database(self) -> None:
        """
        An open database can be scanned through the database API.
        """
        _edit_json(self.dirpath, "person", self.person2, _add_unknown_data)
        db = make_database("sqlite")
        db.load(self.dirpath)
        try:
            scan = scan_database(db)
        finally:
            db.close()
        self.assertEqual([p.handle for p in scan.unknown], [self.person2])
        self.assertEqual(scan.unreadable, [])


# -------------------------------------------------------------------------
#
# RecordDataTest
#
# -------------------------------------------------------------------------
class RecordDataTest(unittest.TestCase):
    """
    Check and strip raw record data without a database.
    """

    def test_known_attribute_default(self) -> None:
        """
        An unknown object in a known attribute is replaced by its default.
        """
        data = {"_class": "Attribute", "type": {"_class": "", "value": 1}}
        new_data, removed = strip_unknown_objects(data)
        self.assertEqual(new_data["type"]["_class"], "AttributeType")
        self.assertEqual(removed[0][0], "")

    def test_unknown_record_type(self) -> None:
        """
        A record that is itself of an unknown type strips to None.
        """
        new_data, removed = strip_unknown_objects({"_class": "FutureRecord"})
        self.assertIsNone(new_data)
        self.assertEqual(len(removed), 1)

    def test_record_not_an_object(self) -> None:
        """
        Data that is not a Gramps object is unreadable.
        """
        unknown, error = check_record([1, 2, 3])
        self.assertEqual(unknown, [])
        self.assertIsNotNone(error)


if __name__ == "__main__":
    unittest.main()
