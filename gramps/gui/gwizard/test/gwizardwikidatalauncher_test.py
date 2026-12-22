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

"""Unit tests for the GWizard Wikidata launcher and search dialog."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import sys
import unittest
from typing import Any
from unittest.mock import MagicMock, Mock


# ------------------------------------------------------------
#
# DummyDialog for GTK Stand-in
#
# ------------------------------------------------------------
class DummyDialog:
    """Mock Gtk.Dialog for headless testing."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Set up dummy dialog widgets."""
        self._content_area = MagicMock()
        self._action_area = MagicMock()
        self.buttons: dict[int, Any] = {}
        self.handlers: dict[str, Any] = {}

    def connect(self, signal: str, handler: Any) -> None:
        """Record signal handler."""
        self.handlers[signal] = handler

    def get_content_area(self) -> Any:
        """Return content area mock."""
        return self._content_area

    def get_action_area(self) -> Any:
        """Return action area mock."""
        return self._action_area

    def set_default_size(self, w: int, h: int) -> None:
        """Set size mock."""
        pass

    def add_button(self, text: str, response: int) -> Any:
        """Add mock button."""
        button = MagicMock()
        button.label = text
        self.buttons[response] = button
        return button

    def show_all(self) -> None:
        """Show dialog mock."""
        pass

    def destroy(self) -> None:
        """Destroy mock."""
        pass


def _gtk_stub_modules() -> dict[str, Any]:
    """Build mock GTK modules."""
    gi = MagicMock()
    gi_repo = MagicMock()

    glib = MagicMock()
    glib.markup_escape_text = lambda s: str(s)

    gtk = MagicMock()
    gtk.Dialog = DummyDialog
    gtk.Entry.side_effect = lambda *a, **k: MagicMock()
    gtk.Label.side_effect = lambda *a, **k: MagicMock()
    gtk.Button.side_effect = lambda *a, **k: MagicMock()
    gtk.Box.side_effect = lambda *a, **k: MagicMock()
    gtk.Grid.side_effect = lambda *a, **k: MagicMock()
    gtk.TreeView.side_effect = lambda *a, **k: MagicMock()
    gtk.TreeViewColumn.side_effect = lambda *a, **k: MagicMock()
    gtk.CellRendererText.side_effect = lambda *a, **k: MagicMock()
    gtk.ScrolledWindow.side_effect = lambda *a, **k: MagicMock()
    gtk.ListStore.side_effect = lambda *a, **k: MagicMock()
    gtk.ResponseType.OK = 1
    gtk.ResponseType.CANCEL = 2
    gtk.ResponseType.CLOSE = 3
    gtk.PolicyType.AUTOMATIC = 1
    gtk.Orientation.HORIZONTAL = 0
    gtk.SortType.DESCENDING = 1

    gdk = MagicMock()
    pango = MagicMock()
    pango.EllipsizeMode.END = 3

    gi.repository = gi_repo
    gi_repo.GLib = glib
    gi_repo.Gtk = gtk
    gi_repo.Gdk = gdk
    gi_repo.Pango = pango
    return {
        "gi": gi,
        "gi.repository": gi_repo,
        "gi.repository.GLib": glib,
        "gi.repository.Gtk": gtk,
        "gi.repository.Gdk": gdk,
        "gi.repository.Pango": pango,
    }


def _uses_gtk(name: str) -> bool:
    """True for modules using GTK."""
    if ".test." in name or name.endswith(".test"):
        return False
    return (
        name in ("gi", "gramps.gui")
        or name.startswith("gi.")
        or name.startswith("gramps.gui.")
    )


_SAVED_MODULES: dict[str, Any] = {}


def setUpModule() -> None:
    """Import launcher under GTK stub."""
    global WikidataSearchDialog, merge_wikidata_entity, run_gwizard_wikidata_flow

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [name for name in sys.modules if _uses_gtk(name)]:
        del sys.modules[name]
    sys.modules.update(_gtk_stub_modules())

    from gramps.gui.gwizard import gwizardwikidatalauncher as launcher

    WikidataSearchDialog = launcher.WikidataSearchDialog
    merge_wikidata_entity = launcher.merge_wikidata_entity
    run_gwizard_wikidata_flow = launcher.run_gwizard_wikidata_flow


def tearDownModule() -> None:
    """Restore sys.modules."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    _SAVED_MODULES.clear()


# ------------------------------------------------------------
#
# TestWikidataLauncher
#
# ------------------------------------------------------------
class TestWikidataLauncher(unittest.TestCase):
    """Test Wikidata search dialog and launcher flow."""

    def test_search_dialog_init(self) -> None:
        """Verify search dialog initializes without crashing."""
        client = Mock()
        dialog = WikidataSearchDialog(client=client)
        self.assertIsNotNone(dialog)
        self.assertIsNotNone(dialog.btn_search)
        self.assertIsNotNone(dialog.btn_merge)

    def test_search_dialog_cb_search(self) -> None:
        """Verify search callback queries client."""
        client = Mock()
        client.search_entities.return_value = [
            {
                "id": "Q23",
                "label": "George Washington",
                "description": "First US President",
            }
        ]
        dialog = WikidataSearchDialog(client=client)
        dialog.entry_given.get_text.return_value = "George"
        dialog.entry_surname.get_text.return_value = "Washington"
        dialog.entry_qid.get_text.return_value = ""

        dialog.cb_search()
        client.search_entities.assert_called_once()
        self.assertEqual(len(dialog.results), 1)

    def test_merge_wikidata_entity_invalid_qid(self) -> None:
        """Verify error message for invalid QID."""
        dbstate = Mock()
        success, msg = merge_wikidata_entity(dbstate, "InvalidID", None)
        self.assertFalse(success)
        self.assertIn("Invalid", msg)


if __name__ == "__main__":
    unittest.main()
