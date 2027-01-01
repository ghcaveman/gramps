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
"""Unit tests for splitting a source that mixes kinds of record."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps test modules: GTK test doubles (shared with the Media Fix tests)
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.test import gwizard_gtk_fakes

# Install before importing a GWizard module, so its dialogs subclass the fakes.
Gtk = gwizard_gtk_fakes.install()


def setUpModule() -> None:
    """Put the fake widgets back on Gtk for this module's tests."""
    gwizard_gtk_fakes.install()


def tearDownModule() -> None:
    """Restore Gtk so other Gramps tests see the real widgets."""
    gwizard_gtk_fakes.uninstall()


# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Citation, Note, Repository, RepoRef, Source
from gramps.gen.types import CitationHandle, SourceHandle
from gramps.plugins.tool.gw_sourcesfixdialog import SourceFixDialog, auto_fix_sources
from gramps.plugins.tool.gw_splitsourcedialog import SplitSourceDialog
from gramps.plugins.tool.gwizardcitationsplitsource import (
    build_split_rows,
    split_sources,
    suggest_split_title,
)

MARRIAGES = "Ohio, Marriage Records, 1867-1952"
DEATHS = "Ohio, Death Records, 1867-1952"


# ------------------------------------------------------------
#
# SplitSourceTest
#
# ------------------------------------------------------------
class SplitSourceTest(unittest.TestCase):
    """A marriage source with two death records in it."""

    def setUp(self) -> None:
        """Open an in-memory database with the mixed source."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        with DbTxn("setup", self.db) as trans:
            repository = Repository()
            repository.set_name("Archive")
            ref = RepoRef()
            ref.set_reference_handle(self.db.add_repository(repository, trans))
            source = Source()
            source.set_title(MARRIAGES)
            source.set_author("Clerk")
            source.set_publication_info("Columbus, 2015")
            source.add_repo_reference(ref)
            for text in ("Marriage Records of Ohio", "Death Records of Ohio", "Seen"):
                note = Note(text)
                source.add_note(self.db.add_note(note, trans))
            self.source = SourceHandle(self.db.add_source(source, trans))
            self.wedding, self.death_1, self.death_2 = (
                self._citation(trans, page)
                for page in ("Marriage Records; 5", "Death Records; 7", "Death Records")
            )

    def tearDown(self) -> None:
        """Close the database."""
        self.db.close()

    def _citation(self, trans: DbTxn, page: str) -> CitationHandle:
        """Add a citation of the mixed source."""
        citation = Citation()
        citation.set_reference_handle(self.source)
        citation.set_page(page)
        return CitationHandle(self.db.add_citation(citation, trans))

    def _title(self, handle: CitationHandle) -> str:
        """Return the title of the source of a citation."""
        citation = self.db.get_citation_from_handle(handle)
        source = self.db.get_source_from_handle(citation.get_reference_handle())
        return str(source.get_title())

    def _notes(self, source: Source) -> list[str]:
        """Return the texts of a source's notes."""
        return [
            self.db.get_note_from_handle(handle).get()
            for handle in source.get_note_list()
        ]

    def test_suggested_title(self) -> None:
        """The kind of record in the title is replaced."""
        self.assertEqual(suggest_split_title(MARRIAGES, "death"), DEATHS)
        self.assertEqual(
            suggest_split_title("Ohio, Marriages, 1800-1900", "birth"),
            "Ohio, Births, 1800-1900",
        )
        self.assertEqual(
            suggest_split_title("1900 Census", "death"), "1900 Census (death)"
        )

    def test_split_to_a_new_source(self) -> None:
        """Only the odd citations and their note move, and one undo reverts it."""
        (row,) = build_split_rows(self.db)
        self.assertEqual(
            {citation["handle"] for citation in row["citations"]},
            {self.death_1, self.death_2},
        )
        moved = split_sources(
            self.db, [(self.source, [self.death_1, self.death_2], row["new_title"])]
        )
        self.assertEqual(moved, 2)
        self.assertEqual(self._title(self.wedding), MARRIAGES)
        self.assertEqual(self._title(self.death_1), DEATHS)
        handle = self.db.get_citation_from_handle(self.death_1).get_reference_handle()
        new = self.db.get_source_from_handle(handle)
        self.assertEqual(new.get_author(), "Clerk")
        self.assertEqual(new.get_publication_info(), "Columbus, 2015")
        self.assertEqual(len(new.get_reporef_list()), 1)
        self.assertEqual(self._notes(new), ["Death Records of Ohio"])
        old = self.db.get_source_from_handle(self.source)
        self.assertEqual(self._notes(old), ["Marriage Records of Ohio", "Seen"])
        self.assertEqual(build_split_rows(self.db), [])
        self.db.undo()
        self.assertEqual(self._title(self.death_1), MARRIAGES)
        self.assertEqual(self.db.get_number_of_sources(), 1)

    def test_split_to_a_source_that_is_there(self) -> None:
        """A source with the title is used again."""
        with DbTxn("deaths", self.db) as trans:
            source = Source()
            source.set_title(DEATHS)
            handle = self.db.add_source(source, trans)
        split_sources(self.db, [(self.source, [self.death_1], DEATHS)])
        citation = self.db.get_citation_from_handle(self.death_1)
        self.assertEqual(citation.get_reference_handle(), handle)
        self.assertEqual(self.db.get_number_of_sources(), 2)

    def test_split_to_itself_changes_nothing(self) -> None:
        """No title, or the old one, is no source to move to."""
        for title in ("", MARRIAGES):
            self.assertEqual(
                split_sources(self.db, [(self.source, [self.death_1], title)]), 0
            )
        self.assertEqual(self.db.get_number_of_sources(), 1)

    def test_never_automatic(self) -> None:
        """Accept all hints does not split, nor join the two again."""
        auto_fix_sources(self.db)
        self.assertEqual(self._title(self.death_1), MARRIAGES)
        split_sources(self.db, [(self.source, [self.death_1, self.death_2], DEATHS)])
        auto_fix_sources(self.db)
        self.assertEqual(self._title(self.death_1), DEATHS)
        self.assertEqual(self._title(self.wedding), MARRIAGES)

    def _apply(self, dialog: SplitSourceDialog) -> Any:
        """Press Apply; return the heading of the message shown."""
        with patch("gramps.plugins.tool.gw_splitsourcedialog.OkDialog") as shown:
            dialog.cb_apply(MagicMock())
        return shown.call_args.args[0]

    def test_dialog(self) -> None:
        """Only ticked rows move, once, and only to another title."""
        dialog = SplitSourceDialog(SimpleNamespace(db=self.db))
        self.assertEqual(self._apply(dialog), "Nothing to apply")
        dialog.cb_accept_hints(MagicMock())
        entry = dialog.row_targets[0]["entry"]
        entry.set_text(MARRIAGES)
        self.assertEqual(self._apply(dialog), "Another title is needed")
        self.assertEqual(self._title(self.death_1), MARRIAGES)
        entry.set_text(DEATHS)
        for target in dialog.row_targets:
            if target["citation"] == self.death_2:
                target["check"].set_active(False)
        self.assertEqual(self._apply(dialog), "Sources split")
        self.assertEqual(self._title(self.death_1), DEATHS)
        self.assertEqual(self._title(self.death_2), MARRIAGES)
        self.assertEqual(self._apply(dialog), "Nothing to apply")

    def test_button_in_fix_sources(self) -> None:
        """Fix Sources offers it only while a source is mixed."""
        dialog = SourceFixDialog("Fix Sources", SimpleNamespace(db=self.db))
        self.assertIn("(1)", dialog.split_button.get_label())

        def split(_dialog: SplitSourceDialog) -> None:
            """Split the source, as the user would in the dialog."""
            split_sources(
                self.db, [(self.source, [self.death_1, self.death_2], DEATHS)]
            )

        with patch.object(SplitSourceDialog, "show_dialog", split):
            dialog.cb_split_sources(MagicMock())
        self.assertFalse(dialog.split_button.get_sensitive())


if __name__ == "__main__":
    unittest.main()
