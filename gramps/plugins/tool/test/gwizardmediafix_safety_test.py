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
Tests that Media Fix never loses track of a file or mixes two files up.

1. A missing file is not matched by name to a file another record uses (the
   two records would then be merged), and the Accept-all preview lists the
   merges that follow from the files it found.
2. When consolidating or undoing fails part way, the files go back to where
   the rolled-back database says they are.
3. Undo only reverses a run of the open family tree, and leaves a file alone
   when another record has started to use it.
4. A media record that points at a folder never moves the folder.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import shutil
import tempfile
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps test modules: GTK test doubles, installed before any GWizard
# module is imported.
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.test import gwizard_gtk_fakes as fakes

Gtk = fakes.install()

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Media, MediaRef, Name, Person, Surname
from gramps.gen.types import MediaHandle
from gramps.plugins.tool import gwizard_mediafix_common as gc
from gramps.plugins.tool import gwizardmediafix as mf


def setUpModule() -> None:
    """Install the GTK fakes for this module's tests."""
    fakes.install()


def tearDownModule() -> None:
    """Restore the real GTK classes for other test modules."""
    fakes.uninstall()


# ------------------------------------------------------------
#
# _DbState
#
# ------------------------------------------------------------
class _DbState:
    """Minimal stand-in for Gramps' DbState."""

    def __init__(self, db: Any) -> None:
        """Keep the database."""
        self.db = db


# ------------------------------------------------------------
#
# _SafetyTestCase
#
# ------------------------------------------------------------
class _SafetyTestCase(unittest.TestCase):
    """In-memory database, a base media folder and an outside folder."""

    def setUp(self) -> None:
        """Open a database with a base media path."""
        self.tmp = tempfile.mkdtemp()
        self.base = os.path.join(self.tmp, "MediaBase")
        self.old = os.path.join(self.tmp, "old")
        os.makedirs(self.base)
        os.makedirs(self.old)
        self.log = os.path.join(self.base, gc.MOVE_LOG_NAME)
        self.db = self.new_db()

    def tearDown(self) -> None:
        """Delete the temporary files."""
        shutil.rmtree(self.tmp, ignore_errors=True)

    def new_db(self) -> Any:
        """Open an empty family tree that uses the base media folder."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        db.set_mediapath(self.base)
        return db

    def tool(self, db: Any) -> Any:
        """Return the Media Fix tool without its window."""
        tool = mf.GWizardMediaFix.__new__(mf.GWizardMediaFix)
        tool.dbstate = _DbState(db)
        tool.window = None
        return tool

    def write(self, folder: str, name: str, text: str) -> str:
        """Create a file and return its path."""
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def add(
        self, db: Any, path: str, given: str, surname: str, checksum: str = ""
    ) -> MediaHandle:
        """Add a media record linked to a new person; return its handle."""
        with DbTxn("add", db) as trans:
            media = Media()
            media.set_path(path)
            media.set_description("%s %s" % (given, surname))
            media.set_checksum(checksum)
            handle = db.add_media(media, trans)
            person = Person()
            name = Name()
            name.set_first_name(given)
            sur = Surname()
            sur.set_surname(surname)
            name.add_surname(sur)
            person.set_primary_name(name)
            ref = MediaRef()
            ref.set_reference_handle(handle)
            person.add_media_reference(ref)
            db.add_person(person, trans)
        return handle

    def path_of(self, db: Any, handle: MediaHandle) -> str:
        """Return a record's stored path."""
        return str(db.get_media_from_handle(handle).get_path())

    def fail_commit(self, db: Any, number: int) -> Any:
        """Patch the database so its commit_media call *number* fails."""
        real = db.commit_media
        calls = {"n": 0}

        def commit(*args: Any, **kwargs: Any) -> Any:
            """Fail once, on the chosen call."""
            calls["n"] += 1
            if calls["n"] == number:
                raise OSError("disk error")
            return real(*args, **kwargs)

        return patch.object(db, "commit_media", side_effect=commit)


# ------------------------------------------------------------
#
# FileInUseTest
#
# ------------------------------------------------------------
class FileInUseTest(_SafetyTestCase):
    """A file another record uses is not matched by name alone."""

    def setUp(self) -> None:
        """One record uses scan1.jpg; another is missing its own scan1.jpg."""
        super().setUp()
        self.used = self.write(self.base, "scan1.jpg", "Smith photo")
        self.smith = self.add(self.db, "scan1.jpg", "Anna", "Smith")

    def test_accept_all_keeps_records_apart(self) -> None:
        """The missing record is held back, shown in the preview, not merged."""
        jones = self.add(self.db, "C:/Jones/scan1.jpg", "Bob", "Jones")
        plan = mf.build_accept_all_plan(self.db, self.base, True)
        self.assertEqual((plan["find"], plan["merges"]), ([], []))
        self.assertEqual(len(plan["ambiguous"]), 1)
        self.assertIn("NOT repointed", mf.format_plan(plan))

        tool = self.tool(self.db)
        self.assertEqual(tool._auto_find_missing(self.db)[0], 0)
        self.assertEqual(tool._auto_fix_references(self.db)[0], 0)
        self.assertEqual(self.path_of(self.db, jones), "C:/Jones/scan1.jpg")
        self.assertEqual(self.path_of(self.db, self.smith), "scan1.jpg")

    def test_dialog_gives_no_hint(self) -> None:
        """The Find missing media dialog explains instead of suggesting."""
        self.add(self.db, "C:/Jones/scan1.jpg", "Bob", "Jones")
        dlg = mf.FindMissingMediaDialog(dbstate=_DbState(self.db))
        self.assertEqual(dlg.rows[0]["suggested_path"], "")
        self.assertIn("already used", dlg.rows[0]["hint_text"])

    def test_look_in_folder_gives_no_match(self) -> None:
        """'Look in folder' holds the file back too."""
        result = mf.find_in_chosen_folder(
            [("h", "C:/Jones/sub/scan1.jpg", "")],
            self.base,
            {"scan1.jpg": [self.used]},
            None,
            mf.files_in_use(self.db),
        )
        # The old-folder match is still offered: it is more than a name.
        self.assertEqual(result["h"]["how"], "folder")
        nested = os.path.join(self.base, "other")
        os.makedirs(nested)
        moved = shutil.move(self.used, os.path.join(nested, "scan1.jpg"))
        result = mf.find_in_chosen_folder(
            [("h", "C:/Jones/scan1.jpg", "")],
            self.base,
            {"scan1.jpg": [moved]},
            None,
            {gc.path_key(moved)},
        )
        self.assertEqual(result["h"]["file"], "")
        self.assertIn("already uses", result["h"]["note"])

    def test_same_content_is_found_and_merge_is_previewed(self) -> None:
        """A checksum match is safe; the merge it leads to is in the preview."""
        checksum = gc.file_checksum(self.used)
        self.add(self.db, "C:/Jones/scan1.jpg", "Bob", "Jones", checksum)
        plan = mf.build_accept_all_plan(self.db, self.base, True)
        self.assertEqual(len(plan["find"]), 1)
        self.assertEqual(len(plan["merges"]), 1)
        tool = self.tool(self.db)
        self.assertEqual(tool._auto_find_missing(self.db)[0], 1)
        with patch.object(mf, "merge_into_keeper", return_value=(1, [])) as merge:
            tool._auto_fix_references(self.db)
        self.assertEqual(merge.call_count, len(plan["merges"]))


# ------------------------------------------------------------
#
# FailedMovesTest
#
# ------------------------------------------------------------
class FailedMovesTest(_SafetyTestCase):
    """Files match the database again after a failure part way."""

    def setUp(self) -> None:
        """Three records with files outside the base media folder."""
        super().setUp()
        self.files = [
            self.write(self.old, "%s.jpg" % name, name) for name in ("a", "b", "c")
        ]
        self.handles = [
            self.add(self.db, path, "Person%d" % i, "Smith")
            for i, path in enumerate(self.files)
        ]

    def assert_unchanged(self) -> None:
        """Every file and record is where it was before the run."""
        for handle, path in zip(self.handles, self.files):
            self.assertEqual(self.path_of(self.db, handle), path)
            self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.listdir(self.base), [])

    def test_accept_all_puts_files_back(self) -> None:
        """Automatic consolidation reverses its moves and says so."""
        tool = self.tool(self.db)
        with self.fail_commit(self.db, 3), self.assertLogs(mf.LOG, "ERROR"):
            self.assertEqual(tool._auto_consolidate_location(self.db), (0, []))
        self.assertIn("disk error", tool.last_consolidate_error)
        self.assertIn("nothing was changed", tool.last_consolidate_error)
        self.assert_unchanged()

    def test_dialog_puts_files_back(self) -> None:
        """The Consolidate dialog reverses its moves and says so."""
        dlg = mf.ConsolidateMediaLocationDialog(dbstate=_DbState(self.db))
        with patch.object(mf, "OkDialog") as shown:
            dlg.cb_accept_hints(MagicMock())
            with self.fail_commit(self.db, 2), self.assertLogs(mf.LOG, "ERROR"):
                dlg.cb_apply(MagicMock())
        self.assertIn("disk error", shown.call_args[0][1])
        self.assert_unchanged()

    def test_file_that_cannot_go_back_is_logged(self) -> None:
        """If putting a file back fails, the log lets Undo finish the job."""
        tool = self.tool(self.db)
        real = gc.relocate_file
        with (
            self.fail_commit(self.db, 3),
            self.assertLogs(mf.LOG, "ERROR"),
            patch.object(gc, "relocate_file", return_value=(False, "locked")),
            patch.object(mf, "relocate_file", real),
        ):
            tool._auto_consolidate_location(self.db)
        self.assertIn("Undo last file moves", tool.last_consolidate_error)
        self.assertFalse(os.path.exists(self.files[0]))
        self.assertEqual(gc.undo_logged_run(self.db, self.log), (3, 0, []))
        for path in self.files:
            self.assertTrue(os.path.isfile(path))

    def test_failed_undo_moves_files_forward_again(self) -> None:
        """A failed undo leaves the consolidated state, and can be retried."""
        self.tool(self.db)._auto_consolidate_location(self.db)
        stored = [self.path_of(self.db, h) for h in self.handles]
        with self.fail_commit(self.db, 2), self.assertRaises(OSError):
            gc.undo_logged_run(self.db, self.log)
        for handle, path in zip(self.handles, stored):
            self.assertEqual(self.path_of(self.db, handle), path)
            self.assertTrue(os.path.isfile(os.path.join(self.base, path)))
        self.assertEqual(gc.undo_logged_run(self.db, self.log), (3, 3, []))


# ------------------------------------------------------------
#
# UndoOtherTreeTest
#
# ------------------------------------------------------------
class UndoOtherTreeTest(_SafetyTestCase):
    """Undo leaves files alone that the run's own records do not use."""

    def setUp(self) -> None:
        """Consolidate one file."""
        super().setUp()
        self.src = self.write(self.old, "a.jpg", "a")
        self.handle = self.add(self.db, self.src, "Anna", "Smith")
        self.tool(self.db)._auto_consolidate_location(self.db)
        self.stored = self.path_of(self.db, self.handle)

    def test_reimported_tree_has_nothing_to_undo(self) -> None:
        """Another tree in the same folder cannot undo this tree's run."""
        other = self.new_db()
        self.add(other, self.stored, "Anna", "Smith")
        self.assertEqual(gc.undo_logged_run(other, self.log), (0, 0, []))
        self.assertTrue(os.path.isfile(os.path.join(self.base, self.stored)))
        # The run is still there for the tree it belongs to.
        self.assertEqual(gc.undo_logged_run(self.db, self.log), (1, 1, []))
        self.assertTrue(os.path.isfile(self.src))

    def test_file_used_by_a_new_record_stays(self) -> None:
        """A file a newer record also uses is not moved from under it."""
        self.add(self.db, self.stored, "Bob", "Jones")
        files, records, problems = gc.undo_logged_run(self.db, self.log)
        self.assertEqual((files, records, len(problems)), (0, 0, 1))
        self.assertEqual(self.path_of(self.db, self.handle), self.stored)
        self.assertTrue(os.path.isfile(os.path.join(self.base, self.stored)))


# ------------------------------------------------------------
#
# FolderRecordTest
#
# ------------------------------------------------------------
class FolderRecordTest(_SafetyTestCase):
    """A record that points at a folder never moves the folder."""

    def setUp(self) -> None:
        """One record points at a folder with a file in it."""
        super().setUp()
        self.album = os.path.join(self.old, "album")
        os.makedirs(self.album)
        self.inside = self.write(self.album, "a.jpg", "a")
        self.handle = self.add(self.db, self.album, "Anna", "Smith")

    def test_accept_all_reports_it(self) -> None:
        """Automatic consolidation lists the record instead."""
        tool = self.tool(self.db)
        count, problems = tool._auto_consolidate_location(self.db)
        self.assertEqual((count, len(problems)), (0, 1))
        self.assertIn("a folder, not a file", problems[0][2])
        self.assertTrue(os.path.isfile(self.inside))

    def test_dialog_refuses_it(self) -> None:
        """The Consolidate dialog lists the record as not changed."""
        dlg = mf.ConsolidateMediaLocationDialog(dbstate=_DbState(self.db))
        with patch.object(mf, "OkDialog") as shown:
            dlg.cb_accept_hints(MagicMock())
            dlg.cb_apply(MagicMock())
        self.assertIn("not a file", shown.call_args[0][1])
        self.assertEqual(self.path_of(self.db, self.handle), self.album)
        self.assertTrue(os.path.isfile(self.inside))


if __name__ == "__main__":
    unittest.main()
