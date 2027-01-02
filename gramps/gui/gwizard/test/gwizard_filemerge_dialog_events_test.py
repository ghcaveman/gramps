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
from unittest.mock import Mock, patch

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
from gramps.gen.display.place import displayer as place_displayer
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

    def test_same_type_by_another_name_shares_a_row(self) -> None:
        """An incoming "Military" stands beside a "Military Service"."""
        military = "1 EVEN\n2 TYPE %s\n2 DATE 2 MAR 1865\n2 PLAC Ohio\n0 TRLR"
        roll = military.replace(
            "0 TRLR", "2 SOUR @S1@\n0 @S1@ SOUR\n1 TITL Muster Rolls\n0 TRLR"
        )
        self._open(
            TREE_GED.replace("0 TRLR", military % "Military Service"),
            SOURCE_GED.replace("0 TRLR", roll % "Military"),
        )
        rows = [row for row in self._rows() if "Military" in row[0] + row[2]]
        ((left, arrow, right),) = rows
        self.assertIn("Muster Rolls", left)
        self.assertIn("new source", left)
        self.assertTrue(arrow)
        self.assertIn("in tree as Military Service", right)


def cited_ged(records: list[tuple[str, str]], author: str = "") -> str:
    """Return a file whose Mary has a name and a birth citing the records."""
    cites = "".join(
        "\n2 SOUR @S%d@" % number + ("\n3 PAGE " + page if page else "")
        for number, (_title, page) in enumerate(records)
    )
    sources = "".join(
        "\n0 @S%d@ SOUR\n1 TITL %s" % (number, title)
        + ("\n1 AUTH " + author if author else "")
        for number, (title, _page) in enumerate(records)
    )
    return (
        "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Mary /Smith/%s\n1 SEX F"
        "\n1 BIRT\n2 DATE 1890%s%s\n0 TRLR\n" % (cites, cites, sources)
    )


# ------------------------------------------------------------
#
# MergeDialogSourcesTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogSourcesTest(MergeDialogTestCase):
    """Sources are offered when new, and long lists are kept short."""

    RECORDS = [("%d Ohio Census" % year, "Page 4") for year in range(1850, 1950, 10)]

    def _row(self, start: str) -> tuple[str, bool, str]:
        """
        Return the first row whose left text starts with ``start`` (a birth
        is listed again among the events).
        """
        return next(row for row in self._rows() if row[0].startswith(start))

    def _lists(self) -> list[Any]:
        """Return the "All sources" lists of the window."""
        return [
            child
            for child in self.dialog._grid.get_children()
            if isinstance(child, Gtk.Expander)
        ]

    def test_known_sources_have_no_arrow(self) -> None:
        """The same records from an author-less source bring nothing new."""
        self._open(
            cited_ged(self.RECORDS[:2], "Example.com"), cited_ged(self.RECORDS[:2])
        )
        self.assertEqual(self._arrows(), [])

    def test_a_new_source_has_an_arrow(self) -> None:
        """A record the tree lacks is offered though all else is the same."""
        self._open(cited_ged(self.RECORDS[:1]), cited_ged(self.RECORDS[:2]))
        for start in ("Name Sources", "Birth"):
            with self.subTest(start=start):
                left, arrow, _right = self._row(start)
                self.assertTrue(arrow)
                self.assertIn("new source", left)
        self.assertEqual(self._lists(), [])

    def test_long_lists_are_counted(self) -> None:
        """A long list gives its size and the new titles; the rest opens."""
        self._open(cited_ged(self.RECORDS[:8]), cited_ged(self.RECORDS))
        for start in ("Name Sources: 10, 2 of them new", "Birth: 1890"):
            with self.subTest(start=start):
                left, arrow, right = self._row(start)
                self.assertTrue(arrow)
                self.assertIn("10, 2 of them new", left)
                self.assertIn("1940 Ohio Census", left)
                self.assertNotIn("1850 Ohio Census", left)
                self.assertTrue(right.endswith("Sources: 8"), right)
        self.assertEqual(len(self._lists()), 3)
        for expander in self._lists():
            self.assertFalse(expander.get_expanded())
            incoming, tree = expander.get_child().get_children()
            lines = incoming.get_text().splitlines()
            self.assertEqual(len(lines), 10)
            self.assertEqual(
                [("new:" in line) for line in lines], [True] * 2 + [False] * 8
            )
            self.assertEqual(len(tree.get_text().splitlines()), 8)

    def test_long_list_with_nothing_new(self) -> None:
        """A long list the tree has says so and has no arrow."""
        self._open(cited_ged(self.RECORDS, "Example.com"), cited_ged(self.RECORDS))
        self.assertIn("10, all in your tree", self._row("Name Sources")[0])
        self.assertEqual(self._arrows(), [])


# ------------------------------------------------------------
#
# MergeDialogSourcesOnlyTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogSourcesOnlyTest(MergeDialogTestCase):
    """
    A birth the tree knows in more detail stays as it is, and can still get
    the sources of the incoming one.
    """

    BIRTH = "\n2 DATE 25 APR 1912\n2 PLAC %s"

    def _open_births(self, tree_place: str, incoming_place: str) -> None:
        """Open a birth of each place, the incoming one with more sources."""
        records = [("Example Index %d" % number, "Page 4") for number in range(4)]
        self._open(
            cited_ged(records[:1]).replace("\n2 DATE 1890", self.BIRTH % tree_place),
            cited_ged(records).replace("\n2 DATE 1890", self.BIRTH % incoming_place),
        )

    def _births(self) -> list[Any]:
        """Return the events of the tree's person, as they are now."""
        (handle,) = self.tree.get_person_handles()
        person = self.tree.get_person_from_handle(handle)
        return [
            self.tree.get_event_from_handle(ref.ref)
            for ref in person.get_event_ref_list()
        ]

    def _apply(self) -> None:
        """Save the choices made in the window."""
        self.gwizard.run_step(
            "apply",
            source_person_handle=self.dialog.source_handle,
            target_person_handle=self.dialog.target_handle,
            resolutions=self.dialog._resolutions,
        )

    def _place(self, event: Any) -> str:
        """Return the full text of an event's place."""
        place = self.tree.get_place_from_handle(event.get_place_handle())
        return place_displayer.display(self.tree, place)

    def test_sources_go_to_the_more_detailed_birth(self) -> None:
        """One click adds the sources; the place stays and no birth is added."""
        self._open_births("Springfield, Ohio", "Ohio")
        rows = [row for row in self._rows() if row[0].startswith("Birth")]
        self.assertEqual(len(rows), 2)
        for _left, arrow, right in rows:
            self.assertTrue(arrow)
            self.assertIn("keeps it, adds new sources", right)
        buttons = self.dialog._key_buttons["birth_event"]
        buttons[0].clicked()
        self.assertEqual([b.get_label() for b in buttons], ["\u2713 Sources"] * 2)
        self._apply()
        (birth,) = self._births()
        self.assertEqual(self._place(birth), "Springfield, Ohio")
        self.assertEqual(len(birth.get_citation_list()), 4)

    def test_alternate_is_still_the_second_click(self) -> None:
        """A second click adds the incoming birth beside the tree's."""
        self._open_births("Springfield, Ohio", "Ohio")
        buttons = self.dialog._key_buttons["birth_event"]
        buttons[0].clicked()
        buttons[0].clicked()
        self.assertEqual([b.get_label() for b in buttons], ["+ALT"] * 2)
        self._apply()
        self.assertEqual(len(self._births()), 2)

    def test_other_places_are_not_called_sources_only(self) -> None:
        """A more detailed or another incoming place gets the plain mark."""
        for tree, incoming in (
            ("Ohio", "Springfield, Ohio"),
            ("Springfield, Ohio", "Texas"),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                self._open_births(tree, incoming)
                button = self.dialog._key_buttons["birth_event"][0]
                button.clicked()
                self.assertEqual(button.get_label(), "\u2713")

    def test_a_birth_that_disagrees_says_it_is_kept_apart(self) -> None:
        """The row says so, and merging then leaves the tree's birth alone."""
        for tree, incoming, apart in (
            ("Ohio", "Springfield, Ohio", False),
            ("Springfield, Ohio", "Reno, Nevada", True),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                self._open_births(tree, incoming)
                shown = any("added as an alternate" in row[2] for row in self._rows())
                self.assertEqual(shown, apart)
                self.dialog._key_buttons["birth_event"][0].clicked()
                self._apply()
                self.assertEqual(len(self._births()), 2 if apart else 1)


# ------------------------------------------------------------
#
# MergeDialogSelectAllTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogSelectAllTest(MergeDialogTestCase):
    """All the rows can be chosen, or given up, at once."""

    def _open_mary(self) -> None:
        """Open a Mary with a new birth, residence, job and undated death."""
        incoming = (
            "1 OCCU Teacher\n1 RESI\n2 DATE 1950\n2 PLAC Ohio\n1 DEAT\n2 PLAC Ohio\n"
            "2 SOUR @S0@\n"
        )
        text = cited_ged([("Ohio Census", "Page 4")])
        self._open(cited_ged([]), text.replace("0 @S0@ SOUR", incoming + "0 @S0@ SOUR"))

    def _labels(self) -> dict[str, set[str]]:
        """Return what the buttons of each field show."""
        return {
            key: {button.get_label() for button in buttons}
            for key, buttons in self.dialog._key_buttons.items()
        }

    def test_all_then_none(self) -> None:
        """Every row is chosen but the doubtful death, and given up again."""
        self._open_mary()
        offered = set(self.dialog._key_buttons)
        self.assertIn("death_event", offered)
        self.assertGreater(len(offered), 3)
        self.dialog._btn_select_all.clicked()
        self.assertEqual(
            set(self.dialog._resolutions), offered - self.dialog._one_by_one
        )
        self.assertNotIn("death_event", self.dialog._resolutions)
        labels = self._labels()
        self.assertEqual(labels["death_event"], {"=>"})
        self.assertEqual(labels["birth_event"], {"\u2713 Sources"})
        self.dialog._btn_select_none.clicked()
        self.assertEqual(self.dialog._resolutions, {})
        self.assertEqual(set().union(*self._labels().values()), {"=>"})

    def test_choices_already_made_stay(self) -> None:
        """A birth set to +ALT and a death chosen by hand are kept."""
        self._open_mary()
        for key, clicks in (("birth_event", 2), ("death_event", 1)):
            for _click in range(clicks):
                self.dialog._key_buttons[key][0].clicked()
        self.dialog._btn_select_all.clicked()
        self.assertEqual(self.dialog._resolutions["birth_event"], "alternate")
        self.assertEqual(self.dialog._resolutions["death_event"], "source")
        self.assertEqual(self._labels()["birth_event"], {"+ALT"})

    def test_button_order_follows_the_platform(self) -> None:
        """Apply comes last, or before Cancel where that is the order."""
        settings = Gtk.Settings.get_default()
        before = settings.props.gtk_alternative_button_order
        self.addCleanup(settings.set_property, "gtk-alternative-button-order", before)
        for windows, order in (
            (False, ["Select All", "Select None", "Cancel", "Apply"]),
            (True, ["Select All", "Select None", "Apply", "Cancel"]),
        ):
            with self.subTest(windows=windows):
                settings.props.gtk_alternative_button_order = windows
                self._open_mary()
                buttons = self.dialog._btn_apply.get_parent().get_children()
                self.assertEqual([b.get_label() for b in buttons], order)

    def test_nothing_to_select(self) -> None:
        """Two equal people leave the buttons greyed out."""
        text = cited_ged([("Ohio Census", "Page 4")])
        self._open(text, text)
        self.assertFalse(self.dialog._btn_select_all.get_sensitive())
        self.assertFalse(self.dialog._btn_select_none.get_sensitive())


# ------------------------------------------------------------
#
# MergeDialogDeathTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogDeathTest(MergeDialogTestCase):
    """An undated death that cites a record may be someone else's."""

    def _warned(self, death: str) -> list[str]:
        """Return the rows with a warning for an incoming death."""
        self._open(
            "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Mary /Smith/\n0 TRLR\n",
            "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Mary /Smith/\n"
            "2 SOUR @S1@\n3 PAGE Box 12\n1 DEAT\n%s2 PLAC Ohio\n"
            "2 SOUR @S1@\n3 PAGE Box 12\n"
            "0 @S1@ SOUR\n1 TITL Example Death Certificates\n0 TRLR\n" % death,
        )
        rows = self._rows()
        self.assertIn("Death", " ".join(left for left, _a, _r in rows))
        return [left.split(":")[0] for left, _a, _r in rows if "\u26a0" in left]

    def test_undated_death(self) -> None:
        """Both death rows and the name's sources carry a warning."""
        self.assertEqual(self._warned(""), ["Name Sources", "Death", "Death"])

    def test_dated_death(self) -> None:
        """A death with a date gets none."""
        self.assertEqual(self._warned("2 DATE 1950\n"), [])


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


# A Mary with a father, whose records are filled in by the tests.
FAMILY_GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Mary /Smith/
1 SEX F
1 FAMC @F1@%(mary)s
0 @I2@ INDI
1 NAME John /Smith/
1 SEX M
1 FAMS @F1@
1 BIRT
2 DATE 1855
2 PLAC %(place)s
0 @F1@ FAM
1 HUSB @I2@
1 CHIL @I1@
0 TRLR
"""
FULL_PLACE = "Springfield, Clark, Ohio, USA"


# ------------------------------------------------------------
#
# MergeDialogRelativeTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogRelativeTest(MergeDialogTestCase):
    """A relative known in more detail opens in a window of their own."""

    def _open_family(self, tree_place: str, place: str) -> None:
        """Open Mary's window; her father John was born at these places."""
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        self.tree = cast(
            Any,
            import_as_dict(
                self._write(FAMILY_GED % {"mary": "", "place": tree_place}), User()
            ),
        )
        self.addCleanup(self.tree.close)
        self.gwizard = GedGWizard(self.tree)
        text = FAMILY_GED % {"mary": "\n1 OCCU Teacher", "place": place}
        self.gwizard.run_step("connect", gedcom_path=self._write(text))
        self.gwizard.run_step("load")
        self.incoming = self.gwizard.context["source_db"]
        self.addCleanup(self.incoming.close)
        self.dialog = GWizardMergeDialog(
            Mock(db=self.tree),
            self.gwizard,
            self._named(self.incoming, "Mary").handle,
            self._named(self.tree, "Mary").handle,
        )
        self.addCleanup(self.dialog.destroy)

    @staticmethod
    def _named(db: Any, first: str) -> Any:
        """Return the person with this first name."""
        return next(
            person
            for person in db.iter_people()
            if person.get_primary_name().get_first_name() == first
        )

    def _compare_buttons(self, dialog: Any) -> list[Any]:
        """Return the "Compare..." buttons of a merge window."""
        return [
            child
            for child in dialog._grid.get_children()
            if isinstance(child, Gtk.Button)
            and child.get_label() in ("Compare...", "\u2713 Compare...")
        ]

    def _birthplace(self) -> str:
        """Return the birthplace of the tree's John."""
        john = self._named(self.tree, "John")
        event = self.tree.get_event_from_handle(john.get_birth_ref().ref)
        place = self.tree.get_place_from_handle(event.get_place_handle())
        return str(place.get_name().get_value())

    def _click_compare(self, act: Any) -> None:
        """Click the button, with ``act`` in place of the user."""
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        (button,) = self._compare_buttons(self.dialog)
        with patch.object(GWizardMergeDialog, "run", autospec=True, side_effect=act):
            button.clicked()

    def _merge_birth(self, dialog: Any) -> Any:
        """Take the incoming birth and apply, as the user would."""
        dialog.cb_field_clicked(dialog._key_buttons["birth_event"][0], "birth_event")
        answers: list[Any] = []
        with (
            patch.object(dialog, "response", answers.append),
            patch.object(
                dialog,
                "_find_dangling_references",
                return_value={
                    kind: []
                    for kind in ("citation", "source", "note", "media", "repository")
                },
            ),
        ):
            dialog.cb_apply(dialog._btn_apply)
        return answers[0]

    def test_button_only_for_more_incoming_detail(self) -> None:
        """The father's row has the button only when there is more to take."""
        for tree_place, place, count in (
            ("Ohio, USA", FULL_PLACE, 1),
            (FULL_PLACE, "Ohio, USA", 0),
            (FULL_PLACE, FULL_PLACE, 0),
        ):
            with self.subTest(tree=tree_place, incoming=place):
                self._open_family(tree_place, place)
                self.assertEqual(len(self._compare_buttons(self.dialog)), count)

    def test_merging_the_father_keeps_the_choices(self) -> None:
        """The father is merged, and what was chosen for Mary still stands."""
        self._open_family("Ohio, USA", FULL_PLACE)
        (key,) = [k for k in self.dialog._key_buttons if k.startswith("event:")]
        self.dialog.cb_field_clicked(self.dialog._key_buttons[key][0], key)
        seen: list[Any] = []

        def merge(dialog: Any) -> Any:
            """Note who is shown, then merge the birth."""
            seen.append(dialog.source_person.get_primary_name().get_first_name())
            # Mary's window is open already, so John's does not offer her.
            seen.append(len(self._compare_buttons(dialog)))
            return self._merge_birth(dialog)

        self._click_compare(merge)
        self.assertEqual(seen, ["John", 0])
        self.assertEqual(self._birthplace(), FULL_PLACE)
        self.assertTrue(self.dialog.tree_changed)
        self.assertEqual(self._compare_buttons(self.dialog), [])
        self.assertEqual(self.dialog._resolutions, {key: "source"})
        self.assertEqual(self.dialog._key_buttons[key][0].get_label(), "\u2713")
        self.assertTrue(self.dialog._btn_apply.get_sensitive())

    def test_child_of_another_gender_is_offered_to_compare(self) -> None:
        """
        A relative who differs only in gender shares a row with the tree's,
        says so and has no arrow; merging the two there settles it.
        """
        child = (
            "0 @I3@ INDI\n1 NAME Robin /Smith/\n1 SEX %s\n1 FAMC @F2@\n"
            "0 @F2@ FAM\n1 WIFE @I1@\n1 CHIL @I3@\n0 TRLR"
        )
        family = FAMILY_GED.replace("%(mary)s", "%(mary)s\n1 FAMS @F2@")
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        values = {"mary": "", "place": FULL_PLACE}
        for path, sex in (("tree", "M"), ("incoming", "F")):
            text = (family % values).replace("0 TRLR", child % sex)
            if path == "tree":
                self.tree = cast(Any, import_as_dict(self._write(text), User()))
                self.addCleanup(self.tree.close)
                self.gwizard = GedGWizard(self.tree)
            else:
                self.gwizard.run_step("connect", gedcom_path=self._write(text))
                self.gwizard.run_step("load")
        self.incoming = self.gwizard.context["source_db"]
        self.addCleanup(self.incoming.close)
        self.dialog = GWizardMergeDialog(
            Mock(db=self.tree),
            self.gwizard,
            self._named(self.incoming, "Mary").handle,
            self._named(self.tree, "Mary").handle,
        )
        self.addCleanup(self.dialog.destroy)
        (row,) = [row for row in self._rows() if "Robin" in row[0] + row[2]]
        self.assertIn("Robin", row[0])
        self.assertIn("male in your tree and female in the file", row[2])
        self.assertEqual(self.dialog._mergeable_count, 0)
        self.assertEqual(self.dialog._missing_relatives, {})

        def take_gender(dialog: Any) -> Any:
            """Take the incoming gender and apply, as the user would."""
            dialog._key_buttons["gender"][0].clicked()
            with (
                patch.object(dialog, "response"),
                patch.object(dialog, "_find_dangling_references", return_value={}),
            ):
                dialog.cb_apply(dialog._btn_apply)
            return Gtk.ResponseType.OK

        self._click_compare(take_gender)
        self.assertEqual(self.tree.get_number_of_people(), 3)
        self.assertEqual(
            self._named(self.tree, "Robin").get_gender(),
            self._named(self.incoming, "Robin").get_gender(),
        )
        (row,) = [row for row in self._rows() if "Robin" in row[0] + row[2]]
        self.assertNotIn("male in", row[2])

    def test_select_all_waits_for_the_comparison(self) -> None:
        """
        "Select All" is greyed out until the father's window has been opened
        and closed, whether or not anything was merged there.
        """
        for act, left in (
            (self._merge_birth, []),
            (lambda _dialog: Gtk.ResponseType.CANCEL, ["\u2713 Compare..."]),
        ):
            with self.subTest(left=left):
                self._open_family("Ohio, USA", FULL_PLACE)
                select_all = self.dialog._btn_select_all
                self.assertFalse(select_all.get_sensitive())
                self.assertEqual(
                    select_all.get_label(), "Select All (1 to compare first)"
                )
                # Choosing by hand and applying need not wait.
                self.assertTrue(self.dialog._btn_apply.get_sensitive())
                self._click_compare(act)
                self.assertTrue(select_all.get_sensitive())
                self.assertEqual(select_all.get_label(), "Select All")
                self.assertEqual(
                    [b.get_label() for b in self._compare_buttons(self.dialog)], left
                )

    def test_cancelling_changes_nothing(self) -> None:
        """Closing the father's window leaves the tree and the row alone."""
        self._open_family("Ohio, USA", FULL_PLACE)
        self._click_compare(lambda _dialog: Gtk.ResponseType.CANCEL)
        self.assertEqual(self._birthplace(), "Ohio, USA")
        self.assertFalse(self.dialog.tree_changed)
        self.assertEqual(len(self._compare_buttons(self.dialog)), 1)


# ------------------------------------------------------------
#
# MergeDialogFamilyTest
#
# ------------------------------------------------------------
COUPLE_GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Mary /Smith/
1 SEX F
1 FAMS @F1@
0 @I2@ INDI
1 NAME Paul /Jones/
1 SEX M
1 FAMS @F1@
0 @I3@ INDI
1 NAME Ruth /Jones/
1 SEX F
1 BIRT
2 DATE 1912%(child)s
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I1@
1 MARR
2 DATE 1910%(chil)s
0 TRLR
"""


# ------------------------------------------------------------
#
# MergeDialogFamilyTest
#
# ------------------------------------------------------------
@unittest.skipUnless(HAS_GTK, "needs GTK and a display")
class MergeDialogFamilyTest(MergeDialogTestCase):
    """A family row names the people that merging it would link."""

    def test_the_child_to_link_is_named_beside_an_arrow(self) -> None:
        """Both families read the same, but the incoming one has Ruth."""
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        self.tree = cast(
            Any,
            import_as_dict(self._write(COUPLE_GED % {"child": "", "chil": ""}), User()),
        )
        self.addCleanup(self.tree.close)
        self.gwizard = GedGWizard(self.tree)
        incoming_ged = COUPLE_GED % {"child": "\n1 FAMC @F1@", "chil": "\n1 CHIL @I3@"}
        self.gwizard.run_step("connect", gedcom_path=self._write(incoming_ged))
        self.gwizard.run_step("load")
        self.incoming = self.gwizard.context["source_db"]
        self.addCleanup(self.incoming.close)

        def mary(db: Any) -> Any:
            """Return Mary's handle."""
            return next(
                person.handle
                for person in db.iter_people()
                if person.get_primary_name().get_first_name() == "Mary"
            )

        self.dialog = GWizardMergeDialog(
            Mock(db=self.tree), self.gwizard, mary(self.incoming), mary(self.tree)
        )
        self.addCleanup(self.dialog.destroy)

        texts: list[str] = []

        def collect(widget: Any) -> None:
            """Gather the text of every label."""
            if isinstance(widget, Gtk.Label):
                texts.append(widget.get_text())
            elif isinstance(widget, Gtk.Container):
                widget.forall(collect)

        collect(self.dialog.get_content_area())
        self.assertTrue(any("links as child: Jones, Ruth" in text for text in texts))
        self.assertTrue(
            any(key.startswith("family:") for key in self.dialog._key_buttons)
        )


if __name__ == "__main__":
    unittest.main()
