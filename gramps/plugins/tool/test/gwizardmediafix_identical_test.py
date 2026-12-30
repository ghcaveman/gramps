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
Tests for merging media records whose files are identical.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.test import gwizard_gtk_fakes as fakes

fakes.install()

from gramps.gen.types import MediaHandle
from gramps.plugins.tool import gwizardmediafix as mf
from gramps.plugins.tool.gw_fixmediareferencesdialog import (
    FixMediaReferencesDialog,
    find_duplicate_media_groups,
)
from gramps.plugins.tool.test import gwizardmediafix_checksum_test as base

_REF_DLG = "gramps.plugins.tool.gw_fixmediareferencesdialog.OkDialog"


def setUpModule() -> None:
    """Install the GTK fakes for this module's tests."""
    fakes.install()


def tearDownModule() -> None:
    """Restore the real GTK classes for other test modules."""
    fakes.uninstall()


# ------------------------------------------------------------
#
# IdenticalFilesTest
#
# ------------------------------------------------------------
class IdenticalFilesTest(base._ChecksumDbTest):
    """A census page was downloaded twice, under two names."""

    def setUp(self) -> None:
        """Store the page in the media folder and in another one."""
        super().setUp()
        self.other = os.path.join(self.tmp, "Downloads")
        self.outside = self.write("0042.jpg", "census page", self.other)
        self.inside = self.write("census.jpg", "census page")

    def _groups(self) -> dict[str, list[list[str]]]:
        """Return the handles of the groups found, by type."""
        found: dict[str, list[list[str]]] = {}
        for group in find_duplicate_media_groups(self.db):
            found.setdefault(group["type"], []).append(
                [rec["handle"] for rec in group["records"]]
            )
        return found

    def _pair(self) -> tuple[MediaHandle, MediaHandle]:
        """Add John's records of both files; return (outside, inside)."""
        handles = self.add_media(self.outside), self.add_media("census.jpg")
        self.link_to_person(*handles)
        return handles

    def _apply(self, choice: int) -> None:
        """Choose an action for the one row and press Apply."""
        dlg = FixMediaReferencesDialog(dbstate=self.dbstate)
        self.assertEqual(len(dlg.row_targets), 1)
        dlg.row_targets[0]["action_combo"] = MagicMock()
        dlg.row_targets[0]["action_combo"].get_active.return_value = choice
        with patch(_REF_DLG):
            dlg.cb_apply(MagicMock())

    def _person_media(self) -> list[Any]:
        """Return the handles of John's media."""
        person = next(iter(self.db.iter_people()))
        return [ref.ref for ref in person.get_media_list()]

    def test_media_folder_is_kept(self) -> None:
        """The record in the media folder is kept, even with fewer uses."""
        outside, inside = self._pair()
        self.link_to_person(outside)
        self.assertEqual(self._groups(), {"identical": [[inside, outside]]})

    def test_merge(self) -> None:
        """Merging leaves one record, one reference and both files."""
        _outside, inside = self._pair()
        self._apply(0)
        self.assertEqual(list(self.db.get_media_handles()), [inside])
        self.assertEqual(self._person_media(), [inside])
        self.assertTrue(os.path.isfile(self.outside))
        self.assertTrue(os.path.isfile(self.inside))

    def test_keep_separate(self) -> None:
        """The other choice changes nothing."""
        pair = self._pair()
        self._apply(1)
        self.assertEqual(self.db.get_number_of_media(), 2)
        self.assertEqual(self._person_media(), list(pair))

    def test_different_or_empty_files(self) -> None:
        """Files of the same size are compared by content; empty ones never."""
        handles = [self.add_media("census.jpg")]
        for name, text in (("a.jpg", "census PAGE"), ("b.jpg", ""), ("c.jpg", "")):
            self.write(name, text)
            handles.append(self.add_media(name))
        handles.append(self.add_media("missing.jpg"))
        self.link_to_person(*handles)
        self.assertEqual(self._groups(), {})

    def test_unreferenced_copy(self) -> None:
        """An unused copy is merged rather than also listed for deletion."""
        inside = self.add_media("census.jpg")
        self.link_to_person(inside)
        copy = self.add_media(self.outside)
        self.assertEqual(self._groups(), {"identical": [[inside, copy]]})

    def test_accept_all(self) -> None:
        """'Accept all hints' plans what it does, shared files included."""
        _outside, inside = self._pair()
        self.link_to_person(self.add_media(self.outside))
        plan = mf.build_accept_all_plan(self.db, self.base, True)
        self.assertEqual(len(plan["merges"]), 1)
        self.assertEqual(len(plan["identical"]), 1)
        self.assertTrue(mf.plan_has_changes(plan))
        self.assertIn("identical", mf.format_plan(plan))
        self.assertEqual(self.tool()._auto_fix_references(self.db), (2, 0, []))
        self.assertEqual(list(self.db.get_media_handles()), [inside])

    def test_report(self) -> None:
        """The report lists the identical files."""
        self._pair()
        report = mf.generate_media_fix_report(self.db)
        text = report if isinstance(report, str) else "\n".join(report)
        self.assertIn("1 pictures (2 media records)", text)
        self.assertIn("IDENTICAL FILES", text)


if __name__ == "__main__":
    base.unittest.main()
