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

"""Unit tests for GWizard Canadiana launcher and merge dialogs."""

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
ask_canadiana_parameters: Any
load_canadiana_gwizard: Any
merge_canadiana_record: Any
run_gwizard_canadiana_flow: Any
CanadianaSearchDialog: Any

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
    global ask_canadiana_parameters, load_canadiana_gwizard
    global merge_canadiana_record, run_gwizard_canadiana_flow
    global CanadianaSearchDialog

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    from gramps.gui.gwizard import gwizardcanadianalauncher as launcher

    ask_canadiana_parameters = launcher.ask_canadiana_parameters
    load_canadiana_gwizard = launcher.load_canadiana_gwizard
    merge_canadiana_record = launcher.merge_canadiana_record
    run_gwizard_canadiana_flow = launcher.run_gwizard_canadiana_flow
    CanadianaSearchDialog = launcher.CanadianaSearchDialog


def tearDownModule() -> None:
    """Restore modules after test suite finishes."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    _SAVED_MODULES.clear()


class TestCanadianaLauncher(unittest.TestCase):
    """Test Canadiana launcher and flow functions."""

    def test_load_canadiana_gwizard(self) -> None:
        """Verify load_canadiana_gwizard executes connect and load steps."""
        from gramps.gen.db.utils import make_database

        db = make_database("sqlite")
        db.load(":memory:")
        try:
            records = [
                {
                    "title": "Tremblay records",
                    "identifier": "lac_reel_c4217",
                }
            ]
            gwizard = load_canadiana_gwizard(db, {"records_data": records})
            self.assertIsNotNone(gwizard)
            self.assertIsNotNone(gwizard.incoming_db)
            self.assertEqual(gwizard.incoming_db.get_number_of_people(), 1)
        finally:
            db.close()

    def test_search_dialog_query_parameters(self) -> None:
        """Verify extracting query parameters from CanadianaSearchDialog."""
        dialog = CanadianaSearchDialog(default_query="Tremblay")
        dialog.entry_query.get_text = Mock(return_value="Tremblay")
        dialog.entry_given.get_text = Mock(return_value="Joseph")
        dialog.entry_surn.get_text = Mock(return_value="Tremblay")
        dialog.entry_place.get_text = Mock(return_value="Kamouraska")

        params = dialog.get_query_parameters()
        self.assertEqual(params["query"], "Tremblay")
        self.assertEqual(params["given_name"], "Joseph")
        self.assertEqual(params["surname"], "Tremblay")
        self.assertEqual(params["place"], "Kamouraska")

    def test_failed_search_is_reported(self) -> None:
        """Verify a failed search says so, not an empty list."""
        dialog = CanadianaSearchDialog(default_query="Smit")
        for entry in (dialog.entry_given, dialog.entry_surn):
            entry.get_text = Mock(return_value="Smit")
        for name in ("entry_query", "entry_place", "entry_byear", "entry_dyear"):
            if hasattr(dialog, name):
                getattr(dialog, name).get_text = Mock(return_value="")
        dialog.client = Mock()
        dialog.client.search_records.side_effect = RuntimeError("too many requests")
        with patch("gramps.gui.gwizard.gwizardcanadianalauncher.show_error") as shown:
            dialog.cb_search()
        shown.assert_called_once_with("too many requests", dialog)
        self.assertEqual(dialog.records, [])

    @patch("gramps.gui.gwizard.gwizardcanadianamergedialog.CanadianaMergeDialog")
    def test_merge_canadiana_record(self, mock_dialog_cls: MagicMock) -> None:
        """Verify merge_canadiana_record runs the merge dialog."""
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
                "title": "Tremblay records",
                "identifier": "lac_reel_c4217",
            }
            ok, msg = merge_canadiana_record(dbstate, record, None)
            self.assertTrue(ok)
            mock_dialog_cls.assert_called_once()
        finally:
            db.close()

    def test_window_for_a_dated_person(self) -> None:
        """The search window opens for a person with a birth date."""
        from gramps.gen.db import DbTxn
        from gramps.gen.db.utils import make_database
        from gramps.gen.lib import Event, EventRef, EventType, Person

        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        with DbTxn("Add person", db) as trans:
            event = Event()
            event.set_type(EventType.BIRTH)
            event.get_date_object().set_yr_mon_day(1875, 3, 2)
            ref = EventRef()
            ref.set_reference_handle(db.add_event(event, trans))
            person = Person()
            person.set_birth_ref(ref)
            handle = db.add_person(person, trans)
        dialog = CanadianaSearchDialog(dbstate=Mock(db=db), target_handle=handle)
        self.assertEqual(dialog.target_handle, handle)
