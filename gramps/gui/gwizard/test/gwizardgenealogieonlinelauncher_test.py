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

"""Unit tests for GWizard Genealogie Online launcher and merge dialogs."""

from __future__ import annotations
import sys
import unittest
from typing import Any
from unittest.mock import MagicMock, Mock, patch


# -------------------------------------------------------------------------
#
# GTK stubbing for headless or non-GTK test environments
#
# -------------------------------------------------------------------------
class DummyDialog:
    """Stand-in for Gtk.Dialog."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Set up dummy dialog."""
        self._content_area = MagicMock()
        self.buttons: dict[int, Any] = {}

    def get_content_area(self) -> Any:
        """Stand-in for get_content_area."""
        return self._content_area

    def set_default_size(self, w: int, h: int) -> None:
        """Stand-in for set_default_size."""
        pass

    def add_button(self, text: str, response: int) -> Any:
        """Stand-in for add_button."""
        btn = MagicMock()
        self.buttons[response] = btn
        return btn

    def show_all(self) -> None:
        """Stand-in for show_all."""
        pass

    def destroy(self) -> None:
        """Stand-in for destroy."""
        pass

    def run(self) -> int:
        """Stand-in for run."""
        return 1

    def connect(self, signal: str, callback: Any) -> None:
        """Stand-in for connect."""
        pass


# Imported from the launcher by setUpModule, once GTK is stubbed.
ask_genealogieonline_parameters: Any
load_genealogieonline_gwizard: Any
merge_genealogieonline_record: Any
run_gwizard_genealogieonline_flow: Any
GenealogieOnlineSearchDialog: Any

_SAVED_MODULES: dict[str, Any] = {}
_STUB_MODULES: dict[str, Any] = {}

_gi = MagicMock()
_gi_repo = MagicMock()
_glib = MagicMock()
_glib.markup_escape_text = lambda s: str(s)
_gi_repo.GLib = _glib

_gtk = MagicMock()
_gtk.Dialog = DummyDialog
_gtk.Entry = lambda: MagicMock()
_gtk.ComboBoxText = lambda: MagicMock()
_gtk.DialogFlags.DESTROY_WITH_PARENT = 1
_gtk.DialogFlags.MODAL = 2
_gtk.ResponseType.OK = 1
_gtk.ResponseType.CANCEL = 2
_gtk.ResponseType.CLOSE = 3
_gtk.SelectionMode.SINGLE = 1
_gtk.PolicyType.AUTOMATIC = 1

_gi_repo.Gtk = _gtk
_gi.repository = _gi_repo

_STUB_MODULES.update(
    {
        "gi": _gi,
        "gi.repository": _gi_repo,
        "gi.repository.GLib": _glib,
        "gi.repository.Gtk": _gtk,
    }
)


def _uses_gtk(name: str) -> bool:
    """Return True if module name imports GTK."""
    if ".test." in name or name.endswith(".test"):
        return False
    return name.startswith("gi") or "gui" in name


def setUpModule() -> None:
    """Set up GTK stubbing before importing launcher."""
    global ask_genealogieonline_parameters, load_genealogieonline_gwizard
    global merge_genealogieonline_record, run_gwizard_genealogieonline_flow
    global GenealogieOnlineSearchDialog

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    from gramps.gui.gwizard import gwizardgenealogieonlinelauncher as launcher

    ask_genealogieonline_parameters = launcher.ask_genealogieonline_parameters
    load_genealogieonline_gwizard = launcher.load_genealogieonline_gwizard
    merge_genealogieonline_record = launcher.merge_genealogieonline_record
    run_gwizard_genealogieonline_flow = launcher.run_gwizard_genealogieonline_flow
    GenealogieOnlineSearchDialog = launcher.GenealogieOnlineSearchDialog


def tearDownModule() -> None:
    """Restore modules after test suite finishes."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    _SAVED_MODULES.clear()


class TestGenealogieOnlineLauncher(unittest.TestCase):
    """Test Genealogie Online launcher and flow functions."""

    def test_load_genealogieonline_gwizard(self) -> None:
        """Verify load_genealogieonline_gwizard executes connect and load steps."""
        from gramps.gen.db.utils import make_database

        db = make_database("sqlite")
        db.load(":memory:")
        try:
            records = [
                {
                    "given_name": "Jan",
                    "surname": "Coret",
                    "id": "I1",
                }
            ]
            gwizard = load_genealogieonline_gwizard(
                db,
                {"publication_id": "coret_tree", "records_data": records},
            )
            self.assertIsNotNone(gwizard)
            self.assertIsNotNone(gwizard.incoming_db)
            self.assertEqual(gwizard.incoming_db.get_number_of_people(), 1)
        finally:
            db.close()

    def test_search_dialog_query_parameters(self) -> None:
        """Verify extracting query parameters from GenealogieOnlineSearchDialog."""
        dialog = GenealogieOnlineSearchDialog(default_query="Coret")
        dialog.combo_pubs.get_active_id = Mock(return_value="coret_tree")
        dialog.entry_given.get_text = Mock(return_value="Jan")
        dialog.entry_surn.get_text = Mock(return_value="Coret")

        params = dialog.get_query_parameters()
        self.assertEqual(params["publication_id"], "coret_tree")
        self.assertEqual(params["given_name"], "Jan")
        self.assertEqual(params["surname"], "Coret")

    def test_failed_search_is_reported(self) -> None:
        """Verify a failed request says so, not an empty list."""
        dialog = GenealogieOnlineSearchDialog()
        dialog.client = Mock()
        dialog.client.get_publications.side_effect = RuntimeError("token expired")
        with patch(
            "gramps.gui.gwizard.gwizardgenealogieonlinelauncher.show_error"
        ) as shown:
            dialog.cb_search()
        shown.assert_called_once_with("token expired", dialog)
        self.assertEqual(dialog.records, [])

    def test_best_match_first(self) -> None:
        """Verify results are found by surname and listed best first."""
        dialog = GenealogieOnlineSearchDialog()
        blank = {"birth_date": "", "death_date": "", "birth_place": ""}
        dialog.client = Mock()
        dialog.client.get_publications.return_value = [{"id": 5, "title": "Tree A"}]
        dialog.client.get_individuals.return_value = [
            {
                "id": f"a/I{n}",
                "given_name": g,
                "surname": "Smit",
                "death_place": "",
                **blank,
            }
            for n, g in enumerate(("Pieter", "Anna"))
        ]
        dialog.combo_pubs.get_active_id = Mock(return_value="5")
        dialog.entry_given.get_text = Mock(return_value="Anna")
        dialog.entry_surn.get_text = Mock(return_value="Smit")
        dialog.cb_search()
        self.assertEqual(
            [rec["given_name"] for rec in dialog.records], ["Anna", "Pieter"]
        )
        self.assertEqual(dialog.client.get_individuals.call_args.kwargs["name"], "Smit")

    @patch(
        "gramps.gui.gwizard.gwizardgenealogieonlinemergedialog.GenealogieOnlineMergeDialog"
    )
    def test_merge_genealogieonline_record(self, mock_dialog_cls: MagicMock) -> None:
        """Verify merge_genealogieonline_record runs the merge dialog."""
        mock_instance = MagicMock()
        mock_instance.run.return_value = 1  # Gtk.ResponseType.OK
        mock_dialog_cls.return_value = mock_instance

        from gramps.gen.db.utils import make_database

        db = make_database("sqlite")
        db.load(":memory:")
        dbstate = Mock()
        dbstate.db = db

        try:
            record = {
                "given_name": "Jan",
                "surname": "Coret",
                "id": "I1",
            }
            ok, msg = merge_genealogieonline_record(dbstate, record, None)
            self.assertTrue(ok)
            mock_dialog_cls.assert_called_once()
        finally:
            db.close()
