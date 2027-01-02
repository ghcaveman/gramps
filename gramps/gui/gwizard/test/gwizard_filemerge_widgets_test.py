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
Unit tests for the shared GWizard widgets: saving a results table as CSV.
The tests need a display and are skipped without one.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import csv
import os
import sys
import tempfile
import unittest
from typing import Any
from unittest.mock import patch


def _has_gtk_display() -> bool:
    """Return True only if a real Gtk display is available."""
    if sys.platform not in ("win32", "darwin"):
        if not os.environ.get("DISPLAY") or os.environ.get("GDK_BACKEND") == "-":
            return False
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        return bool(Gtk.init_check([])[0])
    except Exception:
        return False


_HAS_GTK_DISPLAY = _has_gtk_display()


# ------------------------------------------------------------
#
# SaveTreeCsvTest
#
# ------------------------------------------------------------
@unittest.skipUnless(_HAS_GTK_DISPLAY, "needs a Gtk display")
class SaveTreeCsvTest(unittest.TestCase):
    """write_tree_csv and save_tree_as_csv."""

    def setUp(self) -> None:
        """A temporary folder for the CSV files."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "results.csv")

    def _read(self) -> list[list[str]]:
        """Rows of the saved CSV file."""
        with open(self.path, newline="", encoding="utf-8") as handle:
            return list(csv.reader(handle))

    def _results_tree(self) -> Any:
        """A sorted results table with a hidden column and a computed one."""
        from gi.repository import Gtk

        store = Gtk.ListStore(str, str, int)
        store.append(["Smith", "Boston, MA", 2])
        store.append(["Jones", 'The "Gazette"', 1])
        tree = Gtk.TreeView(model=store)
        tree.append_column(Gtk.TreeViewColumn("Name", Gtk.CellRendererText(), text=0))
        # A header widget instead of a title.
        place = Gtk.TreeViewColumn("", Gtk.CellRendererText(), markup=1)
        place.set_widget(Gtk.Label(label="Place"))
        tree.append_column(place)
        # A column whose text comes from a cell data function.
        renderer = Gtk.CellRendererText()
        score = Gtk.TreeViewColumn("Match", renderer)
        score.set_cell_data_func(
            renderer,
            lambda _col, cell, model, row, _data: cell.set_property(
                "text", f"{model[row][2] * 10}%"
            ),
        )
        tree.append_column(score)
        hidden = Gtk.TreeViewColumn("ID", Gtk.CellRendererText(), text=0)
        hidden.set_visible(False)
        tree.append_column(hidden)
        store.set_sort_column_id(0, Gtk.SortType.ASCENDING)
        return tree

    def test_rows_as_shown(self) -> None:
        """Visible columns, header titles, shown text and sort order are saved."""
        from gramps.gui.gwizard.gwizard_filemerge_widgets import write_tree_csv

        self.assertEqual(write_tree_csv(self._results_tree(), self.path), 2)
        self.assertEqual(
            self._read(),
            [
                ["Name", "Place", "Match"],
                ["Jones", 'The "Gazette"', "10%"],
                ["Smith", "Boston, MA", "20%"],
            ],
        )

    def test_child_rows(self) -> None:
        """Child rows of a tree follow their parent."""
        from gi.repository import Gtk
        from gramps.gui.gwizard.gwizard_filemerge_widgets import write_tree_csv

        store = Gtk.TreeStore(str)
        parent = store.append(None, ["Parent"])
        store.append(parent, ["Child"])
        store.append(None, ["Next"])
        tree = Gtk.TreeView(model=store)
        tree.append_column(Gtk.TreeViewColumn("Value", Gtk.CellRendererText(), text=0))
        self.assertEqual(write_tree_csv(tree, self.path), 3)
        self.assertEqual(self._read(), [["Value"], ["Parent"], ["Child"], ["Next"]])

    def test_empty_table(self) -> None:
        """An empty table saves just its header."""
        from gi.repository import Gtk
        from gramps.gui.gwizard.gwizard_filemerge_widgets import write_tree_csv

        tree = Gtk.TreeView(model=Gtk.ListStore(str))
        tree.append_column(Gtk.TreeViewColumn("Value", Gtk.CellRendererText(), text=0))
        self.assertEqual(write_tree_csv(tree, self.path), 0)
        self.assertEqual(self._read(), [["Value"]])

    def test_save_uses_report_save_path(self) -> None:
        """The save dialog is the shared report one; the status names the file."""
        from gramps.gui.gwizard import gwizard_filemerge_widgets as widgets

        with patch.object(
            widgets, "choose_report_save_path", return_value=self.path
        ) as choose:
            message = widgets.save_tree_as_csv(
                self._results_tree(), "Save", "results.csv"
            )
        choose.assert_called_once_with("Save", "results.csv", parent=None)
        self.assertIsNotNone(message)
        self.assertIn(self.path, str(message))
        self.assertEqual(len(self._read()), 3)

    def test_save_cancelled(self) -> None:
        """Cancelling the save dialog writes nothing."""
        from gramps.gui.gwizard import gwizard_filemerge_widgets as widgets

        with patch.object(widgets, "choose_report_save_path", return_value=None):
            message = widgets.save_tree_as_csv(
                self._results_tree(), "Save", "results.csv"
            )
        self.assertIsNone(message)
        self.assertFalse(os.path.exists(self.path))

    def test_save_failure_reported(self) -> None:
        """A save that fails is shown in an error dialog, not raised."""
        from gramps.gui.gwizard import gwizard_filemerge_widgets as widgets

        bad_path = os.path.join(self.tmp.name, "missing", "results.csv")
        with (
            patch.object(widgets, "choose_report_save_path", return_value=bad_path),
            patch.object(widgets, "show_copyable_error") as error,
        ):
            message = widgets.save_tree_as_csv(
                self._results_tree(), "Save", "results.csv"
            )
        self.assertIsNone(message)
        error.assert_called_once()


# ------------------------------------------------------------
#
# ButtonOrderTest
#
# ------------------------------------------------------------
@unittest.skipUnless(_HAS_GTK_DISPLAY, "needs a Gtk display")
class ButtonOrderTest(unittest.TestCase):
    """order_dialog_buttons follows gtk-alternative-button-order."""

    def _order(
        self, windows: bool, buttons: list[tuple[str, int]], help_response: Any = None
    ) -> list[str]:
        """Return the labels of a dialog's buttons, in the order shown."""
        from gi.repository import Gtk
        from gramps.gui.gwizard.gwizard_filemerge_widgets import order_dialog_buttons

        settings = Gtk.Settings.get_default()
        before = settings.props.gtk_alternative_button_order
        self.addCleanup(settings.set_property, "gtk-alternative-button-order", before)
        settings.props.gtk_alternative_button_order = windows
        dialog = Gtk.Dialog()
        self.addCleanup(dialog.destroy)
        for label, response in buttons:
            dialog.add_button(label, response)
        order_dialog_buttons(dialog, help_response)
        area = dialog.get_action_area()
        children = area.get_children()
        # GTK shows the secondary ones first.
        children.sort(key=lambda child: not area.get_child_secondary(child))
        return [child.get_label() for child in children]

    def test_two_buttons(self) -> None:
        """OK stands after Cancel on Linux and before it on Windows."""
        from gi.repository import Gtk

        buttons = [
            ("Cancel", int(Gtk.ResponseType.CANCEL)),
            ("OK", int(Gtk.ResponseType.OK)),
        ]
        self.assertEqual(self._order(False, buttons), ["Cancel", "OK"])
        self.assertEqual(self._order(True, buttons), ["OK", "Cancel"])

    def test_help_comes_last_on_windows(self) -> None:
        """Help is first on Linux, and at the far right on Windows."""
        from gi.repository import Gtk

        for response, given in ((int(Gtk.ResponseType.HELP), None), (6, 6)):
            with self.subTest(response=response):
                buttons = [
                    ("Help", response),
                    ("Close", int(Gtk.ResponseType.CLOSE)),
                    ("Export", 1),
                    ("Merge", 2),
                ]
                self.assertEqual(
                    self._order(False, buttons, given),
                    ["Help", "Close", "Export", "Merge"],
                )
                self.assertEqual(
                    self._order(True, buttons, given),
                    ["Merge", "Export", "Close", "Help"],
                )


if __name__ == "__main__":
    unittest.main()
