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
Unit tests for the checks made while a media object is entered.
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
from unittest.mock import patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard import gwizard_mediafix_entry as entry
from gramps.gen.lib import (
    Citation,
    Event,
    EventRef,
    EventType,
    Family,
    Media,
    MediaRef,
    Name,
    Person,
    Place,
    Source,
    Surname,
)
from gramps.gen.utils.file import create_checksum
from gramps.gui.editors import gwizard_mediafix_entrycheck as entrycheck
from gramps.gui.gwizard import gwizard_mediafix_naming as naming
import gramps.gui.plug.report  # noqa: F401 (loaded with the real widgets)
from gramps.plugins.tool.test import gwizard_gtk_fakes

# The Media Fix modules must be imported with the fake widgets in place, as
# their own tests need; everything imported above keeps the real ones.
gwizard_gtk_fakes.install()
from gramps.plugins.tool import gwizard_mediafix_common
from gramps.plugins.tool.gwizard_mediafix_common import (
    MOVE_LOG_NAME,
    read_move_log,
    undo_logged_run,
)
from gramps.plugins.tool.gwizardmediafix import sanitize_standard_filename

gwizard_gtk_fakes.uninstall()


def make_name(surname: str, given: str) -> Name:
    """Return a name."""
    name = Name()
    name.set_first_name(given)
    part = Surname()
    part.set_surname(surname)
    name.add_surname(part)
    return name


# ------------------------------------------------------------
#
# FakeWindow
#
# ------------------------------------------------------------
class FakeWindow:
    """An editor window, as far as the window manager's tree goes."""

    def __init__(self, obj: Any) -> None:
        """Remember the object being edited."""
        self.obj = obj


# ------------------------------------------------------------
#
# FakeUiState
#
# ------------------------------------------------------------
class FakeUiState:
    """The display state with a tree of open windows."""

    def __init__(self, *objects: Any) -> None:
        """Open one window per object, each a child of the one before."""
        self.gwm = self
        self.track: list[int] = []
        self.window_tree: list[Any] = []
        level = self.window_tree
        for obj in objects:
            branch = [FakeWindow(obj)]
            level.append(branch)
            self.track.append(len(level) - 1)
            level = branch

    def set_busy_cursor(self, _busy: bool) -> None:
        """Do nothing."""


# ------------------------------------------------------------
#
# EntryTestCase
#
# ------------------------------------------------------------
class EntryTestCase(unittest.TestCase):
    """A small tree with a media folder and a download folder."""

    def setUp(self) -> None:
        """Create the folders and the tree."""
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.base = os.path.join(self.tmp, "Media")
        self.downloads = os.path.join(self.tmp, "Downloads")
        for folder in (self.base, self.downloads, os.path.join(self.tmp, "db")):
            os.mkdir(folder)
        self.db = make_database("sqlite")
        self.db.load(os.path.join(self.tmp, "db"), None)
        self.addCleanup(self.db.close)
        self.db.set_mediapath(self.base)
        for key in (entry.STORE_KEY, "behavior.addmedia-relative-path"):
            self.addCleanup(config.set, key, config.get(key))
            config.set(key, True)
        self.john = self.add_person("Smith", "John")
        self.mary = self.add_person("Jones", "Mary")

    def add(self, kind: str, obj: Any) -> Any:
        """Add an object to the tree and return it."""
        with DbTxn("add", self.db) as trans:
            getattr(self.db, "add_" + kind)(obj, trans)
        return obj

    def commit(self, kind: str, obj: Any) -> None:
        """Save a changed object."""
        with DbTxn("change", self.db) as trans:
            getattr(self.db, "commit_" + kind)(obj, trans)

    def add_person(self, surname: str, given: str) -> Person:
        """Add a person."""
        person = Person()
        person.set_primary_name(make_name(surname, given))
        added: Person = self.add("person", person)
        return added

    def add_event(self, *people: Person) -> Event:
        """Add a census of 1920 with its participants."""
        event = Event()
        event.set_type(EventType(EventType.CENSUS))
        event.get_date_object().set_yr_mon_day(1920, 1, 1)
        self.add("event", event)
        for person in people:
            ref = EventRef()
            ref.set_reference_handle(event.handle)
            person.add_event_ref(ref)
            self.commit("person", person)
        return event

    def write(self, *parts: str, text: str = "picture") -> str:
        """Write a file and return its path."""
        path = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def add_media(self, path: str, title: str = "", checksum: str = "") -> Media:
        """Add a media record."""
        media = Media()
        media.set_path(path)
        media.set_description(title)
        media.set_checksum(checksum)
        added: Media = self.add("media", media)
        return added


# ------------------------------------------------------------
#
# PathTest
#
# ------------------------------------------------------------
class PathTest(EntryTestCase):
    """Paths as they are typed and recorded."""

    def test_clean_media_path(self) -> None:
        """Quotes and spaces around a pasted path are dropped."""
        self.assertEqual(
            entry.clean_media_path(' "C:\\My Pics\\a.jpg" '), "C:\\My Pics\\a.jpg"
        )
        self.assertEqual(entry.clean_media_path("Grandma's"), "Grandma's")
        self.assertEqual(entry.clean_media_path(None), "")

    def test_recorded_path(self) -> None:
        """Only a file in the media folder gets a relative path."""
        inside = os.path.join(self.base, "sub", "a.jpg")
        outside = os.path.join(self.downloads, "a.jpg")
        self.assertEqual(
            entry.recorded_path(self.db, inside), os.path.join("sub", "a.jpg")
        )
        self.assertEqual(entry.recorded_path(self.db, inside, False), inside)
        self.assertEqual(entry.recorded_path(self.db, outside), outside)

    def test_folder_with_same_start(self) -> None:
        """ "Media2" is not inside "Media"."""
        self.assertFalse(entry.in_media_folder(self.db, self.base + "2/a.jpg"))


# ------------------------------------------------------------
#
# ExistingTest
#
# ------------------------------------------------------------
class ExistingTest(EntryTestCase):
    """Finding the record that already holds a file."""

    def test_same_path(self) -> None:
        """An absolute path finds the record with the relative one."""
        path = self.write("Media", "a.jpg")
        media = self.add_media("a.jpg")
        self.assertEqual(entry.find_existing_media(self.db, path), media.handle)
        self.assertIsNone(entry.find_existing_media(self.db, path, skip=media.handle))

    def test_same_content(self) -> None:
        """Content is compared with and without a stored checksum."""
        path = self.write("Downloads", "b.jpg")
        checksum = create_checksum(path)
        self.write("Media", "a.jpg")
        for stored in ("", checksum):
            with self.subTest(stored=stored):
                media = self.add_media("a.jpg", checksum=stored)
                found = entry.find_existing_media(self.db, path, checksum)
                self.assertEqual(found, media.handle)
                with DbTxn("remove", self.db) as trans:
                    self.db.remove_media(media.handle, trans)

    def test_different_content(self) -> None:
        """A file of the same size with other content is not a match."""
        path = self.write("Downloads", "b.jpg", text="pictur2")
        self.write("Media", "a.jpg")
        self.add_media("a.jpg")
        self.assertIsNone(
            entry.find_existing_media(self.db, path, create_checksum(path))
        )

    def test_missing_file_is_no_match(self) -> None:
        """A record whose own file is missing is not offered."""
        path = self.write("Downloads", "b.jpg")
        checksum = create_checksum(path)
        self.add_media("gone.jpg", checksum=checksum)
        self.assertIsNone(entry.find_existing_media(self.db, path, checksum))

    def test_web_address(self) -> None:
        """Web addresses are compared as written."""
        media = self.add_media("https://example.com/a.jpg")
        self.assertEqual(
            entry.find_existing_media(self.db, "https://example.com/a.jpg"),
            media.handle,
        )
        self.assertIsNone(
            entry.find_existing_media(self.db, "https://example.com/b.jpg")
        )


# ------------------------------------------------------------
#
# NameTest
#
# ------------------------------------------------------------
class NameTest(EntryTestCase):
    """The standard file name, compared with Media Fix's own."""

    def check(self, kind: str, owners: list[Any], title: str, expected: str) -> None:
        """
        Name a file for its owners, then link it to the first one and check
        that Media Fix would not rename it.
        """
        path = self.write("Downloads", "scan.JPG")
        media = Media()
        media.set_description(title)
        name = entry.standard_name(self.db, media, owners, path)
        self.assertEqual(name, expected)
        media.set_path(name)
        self.add("media", media)
        ref = MediaRef()
        ref.set_reference_handle(media.handle)
        owners[0].add_media_reference(ref)
        self.commit(kind, owners[0])
        self.assertEqual(sanitize_standard_filename(name, self.db, media), name)

    def test_person(self) -> None:
        """A person's picture starts with the person."""
        self.check(
            "person",
            [self.john],
            "Smith, John - Portrait 1905",
            "I00000_Smith_John-Portrait-1905.jpg",
        )

    def test_event_of_person(self) -> None:
        """An event's picture has the event's year."""
        event = self.add_event(self.john)
        self.check(
            "event", [event, self.john], "Census", "I00000_Smith_John-Census-1920.jpg"
        )

    def test_shared_event(self) -> None:
        """In a shared event the person the title names is used."""
        event = self.add_event(self.john, self.mary)
        self.check(
            "event",
            [event, self.john],
            "Jones, Mary - Census",
            "I00001_Jones_Mary-Census-1920.jpg",
        )

    def test_shared_event_unnamed(self) -> None:
        """Without a name in the title it is the lowest ID, as in Media Fix."""
        event = self.add_event(self.john, self.mary)
        self.check(
            "event", [event, self.mary], "Census", "I00000_Smith_John-Census-1920.jpg"
        )

    def test_family(self) -> None:
        """A family's picture has the family's ID."""
        family = Family()
        family.set_father_handle(self.john.handle)
        self.add("family", family)
        self.check("family", [family], "Wedding 1899", "F00000_Smith-Wedding-1899.jpg")

    def test_family_event(self) -> None:
        """So does a picture of a family's event."""
        family = Family()
        family.set_father_handle(self.john.handle)
        event = self.add_event()
        ref = EventRef()
        ref.set_reference_handle(event.handle)
        family.add_event_ref(ref)
        self.add("family", family)
        self.check(
            "event", [event, family], "Household", "F00000_Smith-Household-1920.jpg"
        )

    def test_citation_of_event(self) -> None:
        """A citation's picture is of the person behind its event."""
        source = self.add("source", Source())
        citation = Citation()
        citation.set_reference_handle(source.handle)
        self.add("citation", citation)
        event = self.add_event(self.john)
        event.add_citation(citation.handle)
        self.commit("event", event)
        for owners in ([citation, event, self.john], [citation]):
            with self.subTest(owners=len(owners)):
                self.check(
                    "citation", owners, "Page 3", "I00000_Smith_John-Page_3-1920.jpg"
                )

    def test_source(self) -> None:
        """A source's picture has the source's ID."""
        source = self.add("source", Source())
        self.check("source", [source], "Cover", "S00000-Cover.jpg")

    def test_keeps_own_name(self) -> None:
        """Without an owner, or with one that has no ID yet, nothing changes."""
        new = Person()
        new.set_primary_name(make_name("White", "Ann"))
        for owners in ([], [new]):
            self.assertEqual(
                entry.standard_name(self.db, Media(), owners, "/x/scan.JPG"),
                "scan.JPG",
            )


# ------------------------------------------------------------
#
# SpellingTest
#
# ------------------------------------------------------------
class SpellingTest(EntryTestCase):
    """The name a title starts with."""

    def test_misspelled(self) -> None:
        """A near miss is corrected; the rest of the title is kept."""
        self.assertEqual(
            entry.spelling_fix(self.db, [self.john], "Smyth, John - 1900 Census"),
            "Smith, John - 1900 Census",
        )

    def test_not_corrected(self) -> None:
        """The right name, another person and plain titles are left alone."""
        for title in ("Smith, John - x", "Jones, Mary - x", "Smith, Mary - x", "x"):
            with self.subTest(title=title):
                self.assertEqual(entry.spelling_fix(self.db, [self.john], title), "")

    def test_alternate_name(self) -> None:
        """An alternate name is not a misspelling."""
        self.john.add_alternate_name(make_name("Smyth", "John"))
        self.assertEqual(
            entry.spelling_fix(self.db, [self.john], "Smyth, John - x"), ""
        )


# ------------------------------------------------------------
#
# StoreTest
#
# ------------------------------------------------------------
class StoreTest(EntryTestCase):
    """Copying a file into the media folder."""

    def test_never_replaces(self) -> None:
        """A taken name is numbered; an identical file is reused."""
        taken = self.write("Media", "a.jpg", text="other")
        source = self.write("Downloads", "x.jpg")
        first = entry.store_file(self.db, source, "a.jpg")
        # Gramps' media_path() is in lower case on Windows.
        self.assertEqual(
            os.path.normcase(first),
            os.path.normcase(os.path.join(self.base, "a_2.jpg")),
        )
        self.assertEqual(entry.store_file(self.db, source, "a.jpg"), first)
        self.assertTrue(os.path.exists(source))
        with open(taken, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "other")
        self.assertEqual(sorted(os.listdir(self.base)), ["a.jpg", "a_2.jpg"])

    def test_failed_copy_leaves_nothing(self) -> None:
        """A copy that fails half way is removed."""
        source = self.write("Downloads", "x.jpg")
        with patch.object(entry.os, "rename", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                entry.store_file(self.db, source, "a.jpg")
        self.assertEqual(os.listdir(self.base), [])


# ------------------------------------------------------------
#
# CheckEntryTest
#
# ------------------------------------------------------------
class CheckEntryTest(EntryTestCase):
    """What the media forms do on OK."""

    def check(self, media: Media, path: str, *owners: Any) -> Any:
        """Run the check as the form under the owners' windows does."""
        ui = FakeUiState(*owners)
        return entrycheck.check_entry(self.db, ui, ui.track, media, path, None)[0]

    def answer(self, dialog: str, value: Any) -> Any:
        """Answer a question dialog, and return its mock."""
        patcher = patch.object(entrycheck, dialog)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        mock.return_value.run.return_value = value
        return mock

    def test_outside_file_is_stored(self) -> None:
        """The file is copied, named, and recorded with its checksum."""
        path = self.write("Downloads", "scan.jpg")
        media = Media()
        media.set_description("Portrait 1905")
        self.assertIs(self.check(media, '"%s"' % path, self.john), media)
        self.assertEqual(media.get_path(), "I00000_Smith_John-Portrait-1905.jpg")
        self.assertEqual(media.get_checksum(), create_checksum(path))
        self.assertEqual(media.get_mime_type(), "image/jpeg")
        self.assertTrue(os.path.isfile(os.path.join(self.base, media.get_path())))

    def test_not_stored_when_switched_off(self) -> None:
        """Without the check box the file stays where it is."""
        config.set(entry.STORE_KEY, False)
        path = self.write("Downloads", "scan.jpg")
        media = Media()
        self.check(media, path, self.john)
        self.assertEqual(media.get_path(), path)
        self.assertEqual(os.listdir(self.base), [])

    def test_not_stored_without_base_path(self) -> None:
        """A tree without a base media path gets no copies."""
        self.db.set_mediapath("")
        path = self.write("Downloads", "scan.jpg")
        media = Media()
        self.check(media, path, self.john)
        self.assertEqual(media.get_path(), path)

    def test_unusable_paths(self) -> None:
        """No path, a folder and a missing file are refused."""
        error = self.answer("ErrorDialog", None)
        for path in ("", ".", self.downloads, "gone.jpg"):
            with self.subTest(path=path):
                error.reset_mock()
                self.assertIsNone(self.check(Media(), path))
                error.assert_called_once()

    def test_unchanged_missing_file(self) -> None:
        """A record whose file is missing can still be edited."""
        media = self.add_media("gone.jpg", checksum="abc")
        self.assertIs(self.check(media, "gone.jpg"), media)
        self.assertEqual(media.get_checksum(), "abc")

    def test_changed_path_updates_checksum(self) -> None:
        """A path typed over the old one gets the new file's checksum."""
        media = self.add_media("gone.jpg", checksum="abc")
        path = self.write("Media", "found.png")
        self.check(media, "found.png")
        self.assertEqual(media.get_checksum(), create_checksum(path))
        self.assertEqual(media.get_mime_type(), "image/png")

    def test_duplicate(self) -> None:
        """The user decides about a file the tree already has."""
        path = self.write("Media", "a.jpg")
        old = self.add_media("a.jpg", "A <b> & c")
        question = self.answer("QuestionDialog3", True)
        found = self.check(Media(), path)
        self.assertEqual(found.handle, old.handle)
        self.assertIn("A &lt;b&gt; &amp; c", question.call_args[0][1])
        question.return_value.run.return_value = -1
        self.assertIsNone(self.check(Media(), path))
        question.return_value.run.return_value = False
        media = Media()
        self.assertIs(self.check(media, path), media)

    def test_spelling(self) -> None:
        """The title is corrected only when the user agrees."""
        path = self.write("Media", "a.jpg")
        for answer, expected in ((False, "Smyth, John - x"), (True, "Smith, John - x")):
            with self.subTest(answer=answer):
                self.answer("QuestionDialog2", answer)
                media = Media()
                media.set_description("Smyth, John - x")
                self.check(media, path, self.john)
                self.assertEqual(media.get_description(), expected)

    def test_web_address(self) -> None:
        """A web address is recorded as it is."""
        media = Media()
        self.check(media, "https://example.com/a.jpg", self.john)
        self.assertEqual(media.get_path(), "https://example.com/a.jpg")

    def test_owner_objects(self) -> None:
        """Owners come innermost first, without the media object itself."""
        event = Event()
        ui = FakeUiState(self.john, event, Media())
        self.assertEqual(entrycheck.owner_objects(ui, ui.track), [event, self.john])
        self.assertEqual(entrycheck.owner_objects(ui, []), [])


# ------------------------------------------------------------
#
# RenameTest
#
# ------------------------------------------------------------
class RenameTest(EntryTestCase):
    """Renaming a file that is already in the media folder."""

    STANDARD = "I00000_Smith_John-Portrait-1905.jpg"

    def setUp(self) -> None:
        """Know where Media Fix's move log is."""
        super().setUp()
        self.log = os.path.join(self.base, MOVE_LOG_NAME)

    def files(self) -> list[str]:
        """Return the files in the media folder, without the log."""
        return sorted(name for name in os.listdir(self.base) if name != MOVE_LOG_NAME)

    def enter(self, path: str, media: Media | None = None) -> tuple[Media, str]:
        """Save a picture of John as the forms do; return it and any problem."""
        if media is None:
            media = Media()
            media.set_description("Portrait 1905")
        ui = FakeUiState(self.john)
        entered, rename = entrycheck.check_entry(
            self.db, ui, ui.track, media, path, None
        )
        problem = entrycheck.save_media(self.db, ui, ui.track, entered, "Add", rename)
        return self.db.get_media_from_handle(entered.handle), problem

    def test_rename_and_undo(self) -> None:
        """The file is renamed, and Media Fix's undo puts it back."""
        self.write("Media", "scan.jpg")
        media, problem = self.enter("scan.jpg")
        self.assertEqual((media.get_path(), problem), (self.STANDARD, ""))
        self.assertEqual(self.files(), [self.STANDARD])
        row = read_move_log(self.log)[0]
        self.assertEqual(
            (row["action"], row["handle"], row["gramps_id"]),
            ("move", media.handle, media.get_gramps_id()),
        )
        self.assertEqual(undo_logged_run(self.db, self.log), (1, 1, []))
        self.assertEqual(self.files(), ["scan.jpg"])
        media = self.db.get_media_from_handle(media.handle)
        self.assertEqual(media.get_path(), "scan.jpg")

    def test_subfolder(self) -> None:
        """The file stays in its own folder."""
        path = self.write("Media", "1905", "scan.jpg")
        media, _problem = self.enter(path)
        self.assertEqual(media.get_path(), os.path.join("1905", self.STANDARD))

    def test_absolute_path_stays_absolute(self) -> None:
        """Without relative paths the new path is a full one too."""
        config.set("behavior.addmedia-relative-path", False)
        media, _problem = self.enter(self.write("Media", "scan.jpg"))
        self.assertEqual(media.get_path(), os.path.join(self.base, self.STANDARD))

    def test_taken_name(self) -> None:
        """A name taken by another file is numbered, and then kept."""
        self.write("Media", self.STANDARD, text="other")
        self.write("Media", "scan.jpg")
        media, _problem = self.enter("scan.jpg")
        numbered = self.STANDARD.replace(".jpg", "_2.jpg")
        self.assertEqual(media.get_path(), numbered)
        full = os.path.join(self.base, numbered)
        self.assertEqual(entry.rename_target(full, self.STANDARD), full)
        with open(os.path.join(self.base, self.STANDARD), encoding="utf-8") as file:
            self.assertEqual(file.read(), "other")

    def test_not_renamed(self) -> None:
        """Switched off, or already standard: nothing is moved or logged."""
        self.write("Media", self.STANDARD, text="standard")
        self.enter(self.STANDARD)
        config.set(entry.STORE_KEY, False)
        self.write("Media", "scan.jpg")
        self.enter("scan.jpg")
        self.assertEqual(self.files(), [self.STANDARD, "scan.jpg"])
        self.assertFalse(os.path.exists(self.log))

    def test_shared_file(self) -> None:
        """A file another record uses keeps its name."""
        self.write("Media", "scan.jpg")
        self.add_media("scan.jpg")
        with patch.object(entrycheck, "QuestionDialog3") as question:
            question.return_value.run.return_value = False
            media, problem = self.enter("scan.jpg")
        self.assertEqual((media.get_path(), problem), ("scan.jpg", ""))

    def test_copy_is_not_renamed_again(self) -> None:
        """A file just copied in keeps the name the copy was given."""
        key = "preferences.gwizardmediafix-filename-template"
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, "{id}_{orig}.{ext}")
        media, _problem = self.enter(self.write("Downloads", "scan.jpg"))
        self.assertEqual(media.get_path(), "O00000_scan.jpg")
        self.assertFalse(os.path.exists(self.log))

    def test_changed_path_of_saved_record(self) -> None:
        """Pointing a record at another file renames that file, reversibly."""
        self.write("Media", "found.jpg")
        media = self.add_media("gone.jpg", "Portrait 1905")
        media, _problem = self.enter("found.jpg", media)
        self.assertEqual(media.get_path(), self.STANDARD)
        undo_logged_run(self.db, self.log)
        media = self.db.get_media_from_handle(media.handle)
        self.assertEqual(media.get_path(), "found.jpg")

    def test_file_in_use(self) -> None:
        """When the file cannot be renamed the record is saved as it is."""
        self.write("Media", "scan.jpg")
        with patch.object(
            gwizard_mediafix_common, "relocate_file", return_value=(False, "in use")
        ):
            media, problem = self.enter("scan.jpg")
        self.assertEqual((media.get_path(), problem), ("scan.jpg", "in use"))
        self.assertFalse(os.path.exists(self.log))

    def test_log_not_writable(self) -> None:
        """Without a log entry the rename is taken back."""
        self.write("Media", "scan.jpg")
        os.mkdir(self.log)
        media, problem = self.enter("scan.jpg")
        self.assertEqual(media.get_path(), "scan.jpg")
        self.assertTrue(problem)
        self.assertEqual(self.files(), ["scan.jpg"])

    def test_failed_save(self) -> None:
        """When the database fails, the file gets its old name back."""
        self.write("Media", "scan.jpg")
        commit = self.db.commit_media

        def fail_after_rename(media: Any, trans: Any, *args: Any) -> None:
            """Fail on the commit that follows the rename."""
            if media.get_path() == self.STANDARD:
                raise RuntimeError("disk full")
            commit(media, trans, *args)

        with patch.object(self.db, "commit_media", side_effect=fail_after_rename):
            with self.assertRaises(RuntimeError):
                self.enter("scan.jpg")
        self.assertEqual(self.files(), ["scan.jpg"])
        self.assertEqual(self.db.get_number_of_media(), 0)

    def test_drop(self) -> None:
        """A file dropped from the media folder is renamed as well."""
        path = self.write("Media", "scan.jpg")
        ui = FakeUiState(self.john)
        handles = entrycheck.add_dropped_files(
            self.db, ui, ui.track, ["file://" + path]
        )
        media = self.db.get_media_from_handle(handles[0])
        self.assertEqual(media.get_path(), "I00000_Smith_John-scan.jpg")
        self.assertEqual(undo_logged_run(self.db, self.log), (1, 1, []))


# ------------------------------------------------------------
#
# PreviewTest
#
# ------------------------------------------------------------
class PreviewTest(EntryTestCase):
    """The name shown before the media object is saved."""

    def preview(
        self,
        path: str,
        *owners: Any,
        media: Media | None = None,
        store: bool = True,
    ) -> str:
        """Return the preview for a picture titled "Portrait 1905"."""
        ui = FakeUiState(*owners)
        return entrycheck.name_preview(
            self.db, ui, ui.track, media or Media(), path, "Portrait 1905", store
        )

    def test_matches_the_saved_name(self) -> None:
        """The name shown is the one the file gets, numbers included."""
        self.write("Media", "I00000_Smith_John-Portrait-1905.jpg", text="other")
        for folder in ("Downloads", "Media"):
            with self.subTest(folder=folder):
                path = self.write(folder, "scan.jpg", text=folder)
                shown = self.preview(path, self.john)
                media = Media()
                media.set_description("Portrait 1905")
                ui = FakeUiState(self.john)
                entered, rename = entrycheck.check_entry(
                    self.db, ui, ui.track, media, path, None
                )
                entrycheck.save_media(self.db, ui, ui.track, entered, "Add", rename)
                name = os.path.basename(media.get_path())
                self.assertEqual(shown, "Will be saved as: " + name)

    def test_changes_nothing(self) -> None:
        """No ID is used up, and no file or record is touched."""
        key = "preferences.gwizardmediafix-filename-template"
        self.addCleanup(config.set, key, config.get(key))
        config.set(key, "{id}_{surname}.{ext}")
        path = self.write("Downloads", "scan.jpg")
        media = Media()
        for _time in range(2):
            self.assertEqual(
                self.preview(path, self.john, media=media),
                "Will be saved as: O00000_Smith.jpg",
            )
        self.assertFalse(media.get_gramps_id())
        self.assertEqual(os.listdir(self.base), [])

    def test_reasons(self) -> None:
        """When the file keeps its name the reason is given."""
        path = self.write("Downloads", "scan.jpg")
        self.assertIn("not being added", self.preview(path))
        self.assertIn("no ID until", self.preview(path, Person()))
        self.assertIn("not clear whose", self.preview(path, Place()))
        self.assertIn("where it is", self.preview(path, self.john, store=False))
        used = self.write("Media", "used.jpg")
        media = self.add_media("used.jpg")
        self.assertIn("another media object", self.preview(used, self.john))
        self.assertIn("already", self.preview(used, self.john, media=media))
        self.db.set_mediapath("")
        self.assertEqual(self.preview(path, self.john), "")


# ------------------------------------------------------------
#
# TemplateTest
#
# ------------------------------------------------------------
class TemplateTest(unittest.TestCase):
    """Filename templates typed in Preferences."""

    def test_template_problem(self) -> None:
        """Unknown name parts and unmatched braces are found."""
        self.assertIsNone(entry.template_problem("{ref_id}_{surname}.{ext}"))
        self.assertEqual(entry.template_problem("{surnam}_{x}"), "{surnam}, {x}")
        for template in ("", "  ", "{surname", "surname}"):
            with self.subTest(template=template):
                self.assertEqual(entry.template_problem(template), "")

    def test_presets_and_help(self) -> None:
        """Every preset is valid, and every name part is explained."""
        for template, _description in naming.filename_presets():
            with self.subTest(template=template):
                self.assertIsNone(entry.template_problem(template))
        self.assertEqual(
            {token for token, _example, _meaning in naming.NAME_PARTS},
            set(entry.NAME_TOKENS),
        )
        self.assertEqual(
            naming.example_name("{ref_id}_{surname}_{given}-{doc_type}-{year}.{ext}"),
            "I00012_Smith_John-Portrait-1905.jpg",
        )


# ------------------------------------------------------------
#
# DropTest
#
# ------------------------------------------------------------
class DropTest(EntryTestCase):
    """Files dropped on a gallery or the Media view."""

    def test_drop(self) -> None:
        """
        Known files give their record, a file dropped twice is added once,
        and a folder does not stop the files after it.
        """
        old = self.add_media("a.jpg")
        known = self.write("Media", "a.jpg")
        new = self.write("Downloads", "my scan.jpg", text="new")
        uris = [
            "file://" + path.replace(" ", "%20")
            for path in (self.downloads, known, new, new)
        ]
        ui = FakeUiState(self.john)
        handles = entrycheck.add_dropped_files(self.db, ui, ui.track, uris)
        self.assertEqual(len(handles), 2)
        self.assertEqual(handles[0], old.handle)
        media = self.db.get_media_from_handle(handles[1])
        self.assertEqual(media.get_path(), "I00000_Smith_John-my_scan.jpg")
        self.assertEqual(media.get_description(), "my scan")
        self.assertEqual(self.db.get_number_of_media(), 2)


if __name__ == "__main__":
    unittest.main()
