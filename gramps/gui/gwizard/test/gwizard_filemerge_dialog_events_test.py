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
Tests for the event rows of the merge dialog: an incoming event the tree
already has, with as much detail or more, stands beside it with no arrow.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import shutil
import tempfile
import unittest
from typing import Any, cast
from unittest.mock import Mock

# -------------------------------------------------------------------------
#
# Test environment setup
#
# -------------------------------------------------------------------------
ROOT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)


def _ensure_test_resources() -> str:
    """Return a GRAMPS_RESOURCES folder, making a minimal one when needed."""
    resource_path = os.environ.get("GRAMPS_RESOURCES")
    if resource_path and os.path.exists(
        os.path.join(resource_path, "gramps", "authors.xml")
    ):
        return resource_path

    build_share = os.path.join(ROOT_DIR, "build", "share")
    if os.path.exists(os.path.join(build_share, "gramps", "authors.xml")):
        return build_share

    resource_path = tempfile.mkdtemp(prefix="gramps-resources-")
    os.makedirs(os.path.join(resource_path, "gramps", "images"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "doc", "gramps"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "locale"), exist_ok=True)

    shutil.copyfile(
        os.path.join(ROOT_DIR, "data", "authors.xml"),
        os.path.join(resource_path, "gramps", "authors.xml"),
    )
    return resource_path


os.environ["GRAMPS_RESOURCES"] = _ensure_test_resources()
os.environ["HOME"] = os.environ.get("HOME") or tempfile.mkdtemp(prefix="gramps-home-")

# -------------------------------------------------------------------------

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
try:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    _HAS_GTK = True
except (ImportError, ValueError):
    _HAS_GTK = False

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.constfunc import has_display
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.user import User

HAS_GTK = _HAS_GTK and has_display()

TREE_GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Mary /Smith/
1 SEX F
1 BIRT
2 DATE 1890
2 PLAC Italy
1 EVEN
2 TYPE Alt. Birth
2 DATE 29 OCT 1888
2 PLAC Italy
1 DEAT
2 DATE FEB 1975
2 PLAC Springfield, Ohio, United States
1 RESI
2 DATE 1920
2 PLAC Ohio, United States
1 RESI
2 DATE 1930
2 PLAC Springfield (Ward 2), Springfield, Ohio, United States
0 TRLR
"""

PICTURE_GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Mary /Smith/
2 SOUR @S1@
3 PAGE Page 6B%(picture)s
1 SEX F
1 BIRT
2 DATE 1890
2 SOUR @S1@
3 PAGE Page 6B%(picture)s
1 RESI
2 DATE 1920
2 SOUR @S1@
3 PAGE Page 6B%(picture)s
1 RESI
2 DATE 1930
0 @S1@ SOUR
1 TITL Example Census
0 TRLR
"""
PICTURE_LINES = "\n3 OBJE\n4 FILE census.jpg\n4 FORM jpg"

SOURCE_GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Mary /Smith/
1 SEX F
1 BIRT
2 DATE 29 OCT 1888
2 PLAC Italy
1 DEAT
2 DATE FEB 1975
2 PLAC Springfield
1 RESI
2 DATE 1920
2 PLAC Ohio
1 RESI
2 DATE 1930
2 PLAC Springfield
1 RESI
2 DATE 1950
2 PLAC Springfield
0 TRLR
"""


# ------------------------------------------------------------
#
# MergeDialogTestCase
#
# ------------------------------------------------------------
class MergeDialogTestCase(unittest.TestCase):
    """Opens the merge dialog for a tree and an incoming file."""

    def _open(self, tree_ged: str, source_ged: str) -> None:
        """Open the merge dialog for the only person of each file."""
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        self.tree = cast(Any, import_as_dict(self._write(tree_ged), User()))
        self.addCleanup(self.tree.close)
        self.gwizard = GedGWizard(self.tree)
        self.gwizard.run_step("connect", gedcom_path=self._write(source_ged))
        self.gwizard.run_step("load")
        self.incoming = self.gwizard.context["source_db"]
        self.addCleanup(self.incoming.close)
        (s_handle,) = self.incoming.get_person_handles()
        (t_handle,) = self.tree.get_person_handles()
        self.dialog: Any = GWizardMergeDialog(
            Mock(db=self.tree), self.gwizard, s_handle, t_handle
        )
        self.addCleanup(self.dialog.destroy)

    def _write(self, text: str) -> str:
        """Write GEDCOM text to a temporary file and return its path."""
        with tempfile.NamedTemporaryFile(
            suffix=".ged", mode="w", encoding="utf-8", delete=False
        ) as handle:
            handle.write(text)
        self.addCleanup(os.remove, handle.name)
        return handle.name

    def _rows(self) -> list[tuple[str, bool, str]]:
        """Return (left text, has an arrow, right text) for each row."""
        grid = self.dialog._grid
        rows = []
        for top in range(self.dialog._row_index):
            cells = [grid.get_child_at(column, top) for column in range(3)]
            if all(cells) and isinstance(cells[0], Gtk.Label):
                rows.append(
                    (
                        cells[0].get_text(),
                        isinstance(cells[1], Gtk.Button),
                        cells[2].get_text(),
                    )
                )
        return rows

    def _arrows(self) -> list[str]:
        """Return the left text of the rows with an arrow."""
        return [left for left, arrow, _right in self._rows() if arrow]


# ------------------------------------------------------------
#
# MergeDialogEventsTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogEventsTest(MergeDialogTestCase):
    """Arrows are offered only for what the tree lacks."""

    def setUp(self) -> None:
        """Open the merge dialog for the two Marys."""
        self._open(TREE_GED, SOURCE_GED)

    def test_only_the_new_residence_has_an_arrow(self) -> None:
        """Of all the incoming events only the 1950 residence is new."""
        arrows = self._arrows()
        self.assertEqual(len(arrows), 1, arrows)
        self.assertIn("1950", arrows[0])

    def test_known_events_stand_beside_the_tree_event(self) -> None:
        """Each known event shares its row with the tree's."""
        rows = self._rows()
        for left, right in (
            ("Residence: 1920, Ohio", "Residence: 1920, Ohio, United States"),
            ("Residence: 1930, Springfield", "Springfield (Ward 2)"),
        ):
            with self.subTest(left=left):
                (found,) = [text for start, _a, text in rows if start.startswith(left)]
                self.assertIn(right, found)
                self.assertIn("already in tree", found)

    def test_birth_names_the_alternate(self) -> None:
        """A birth held as an alternate says which event has it."""
        births = [right for left, _a, right in self._rows() if "1888" in left]
        self.assertEqual(len(births), 2)
        for right in births:
            self.assertIn("already in tree as Alt. Birth", right)


# ------------------------------------------------------------
#
# MergeDialogPictureTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogPictureTest(MergeDialogTestCase):
    """Rows that read the same get an arrow for a picture the tree lacks."""

    def test_new_pictures_have_arrows(self) -> None:
        """The name, birth and cited residence have a picture to add."""
        self._open(
            PICTURE_GED % {"picture": ""}, PICTURE_GED % {"picture": PICTURE_LINES}
        )
        arrows = self._arrows()
        self.assertTrue(all("new image" in left for left in arrows), arrows)
        self.assertFalse(any("1930" in left for left in arrows), arrows)
        for text in ("Name Sources", "1890", "1920"):
            with self.subTest(text=text):
                self.assertTrue(any(text in left for left in arrows), arrows)
        for left, _arrow, right in self._rows():
            if "new image" in left:
                self.assertNotIn("already in tree", right)

    def test_known_pictures_have_none(self) -> None:
        """Nothing is offered when the tree has the pictures."""
        ged = PICTURE_GED % {"picture": PICTURE_LINES}
        self._open(ged, ged)
        self.assertEqual(self._arrows(), [])

    def test_citation_without_a_page_is_offered(self) -> None:
        """The tree's blank citations are shown beside the incoming page."""
        blank = (PICTURE_GED % {"picture": ""}).replace("3 PAGE Page 6B\n", "")
        self._open(blank, PICTURE_GED % {"picture": PICTURE_LINES})
        rows = [row for row in self._rows() if "no page" in row[2]]
        self.assertEqual(len(rows), 2, rows)
        for left, arrow, right in rows:
            self.assertTrue(arrow)
            self.assertIn("Page 6B", left)
            self.assertIn("new image", left)
        self.assertIn("1890", rows[0][2])
        key, *_others = [
            key for key in self.dialog._key_buttons if key.startswith("blankcite:")
        ]
        self.dialog._resolutions[key] = "source"
        missing = self.dialog._find_dangling_references()
        self.assertEqual(len(missing["media"]), 1)
        self.assertEqual(missing["citation"], [])


if __name__ == "__main__":
    unittest.main()
