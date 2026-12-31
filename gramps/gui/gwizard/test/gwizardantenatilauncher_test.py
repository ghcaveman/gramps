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

"""Unit tests for GWizard Portale Antenati launcher and merge dialogs."""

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
ask_antenati_parameters: Any
load_antenati_gwizard: Any
merge_antenati_record: Any
run_gwizard_antenati_flow: Any
AntenatiSearchDialog: Any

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
    global ask_antenati_parameters, load_antenati_gwizard
    global merge_antenati_record, run_gwizard_antenati_flow
    global AntenatiSearchDialog

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    from gramps.gui.gwizard import gwizardantenatilauncher as launcher

    ask_antenati_parameters = launcher.ask_antenati_parameters
    load_antenati_gwizard = launcher.load_antenati_gwizard
    merge_antenati_record = launcher.merge_antenati_record
    run_gwizard_antenati_flow = launcher.run_gwizard_antenati_flow
    AntenatiSearchDialog = launcher.AntenatiSearchDialog


def tearDownModule() -> None:
    """Restore modules after test suite finishes."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    _SAVED_MODULES.clear()


class TestAntenatiLauncher(unittest.TestCase):
    """Test Antenati launcher and flow functions."""

    def test_load_antenati_gwizard(self) -> None:
        """Verify load_antenati_gwizard executes connect and load steps."""
        from gramps.gen.db.utils import make_database

        db = make_database("sqlite")
        db.load(":memory:")
        try:
            records = [
                {
                    "title": "Rossi Giuseppe - Nascita",
                    "nome": "Giuseppe",
                    "cognome": "Rossi",
                    "identifier": "ark:/12657/ws93j2",
                }
            ]
            gwizard = load_antenati_gwizard(db, {"records_data": records})
            self.assertIsNotNone(gwizard)
            self.assertIsNotNone(gwizard.incoming_db)
            self.assertEqual(gwizard.incoming_db.get_number_of_people(), 1)
        finally:
            db.close()

    def test_search_dialog_query_parameters(self) -> None:
        """Verify extracting query parameters from AntenatiSearchDialog."""
        dialog = AntenatiSearchDialog(default_query="Rossi")
        dialog.entry_surn.get_text = Mock(return_value="Rossi")
        dialog.entry_given.get_text = Mock(return_value="Giuseppe")
        dialog.entry_anno.get_text = Mock(return_value="1875")
        dialog.entry_comune.get_text = Mock(return_value="Palermo")

        params = dialog.get_query_parameters()
        self.assertEqual(params["cognome"], "Rossi")
        self.assertEqual(params["nome"], "Giuseppe")
        self.assertEqual(params["anno"], "1875")
        self.assertEqual(params["comune"], "Palermo")

    def _dialog(self, link: str) -> Any:
        """Return a search dialog filled in, with this link."""
        dialog = AntenatiSearchDialog()
        for entry, text in (
            (dialog.entry_surn, "Rossi"),
            (dialog.entry_given, "Giuseppe"),
            (dialog.entry_anno, "1875"),
            (dialog.entry_comune, "Palermo"),
            (dialog.entry_link, link),
        ):
            entry.get_text = Mock(return_value=text)
        dialog.combo_tipo.get_active = Mock(return_value=3)
        return dialog

    def test_search_opens_browser(self) -> None:
        """Verify Search opens the site and adds no record of its own."""
        dialog = self._dialog("")
        with patch("gramps.gui.gwizard.gwizardantenatilauncher.display_url") as shown:
            dialog.cb_search()
        self.assertIn("cognome=Rossi", shown.call_args.args[0])
        self.assertNotIn("tipologia", shown.call_args.args[0])
        self.assertEqual(dialog.records, [])

    def test_add_record(self) -> None:
        """Verify only a real link adds a record."""
        dialog = self._dialog("https://antenati.cultura.gov.it/")
        with patch("gramps.gui.gwizard.gwizardantenatilauncher.show_error") as shown:
            dialog.cb_add()
        shown.assert_called_once()
        self.assertEqual(dialog.records, [])
        dialog = self._dialog("https://antenati.cultura.gov.it/ark:/12657/an_ua1")
        dialog.cb_add()
        self.assertEqual(dialog.records[0]["identifier"], "ark:/12657/an_ua1")
        self.assertEqual(dialog.records[0]["tipologia"], "")

    @patch("gramps.gui.gwizard.gwizardantenatimergedialog.AntenatiMergeDialog")
    def test_merge_antenati_record(self, mock_dialog_cls: MagicMock) -> None:
        """Verify merge_antenati_record runs the merge dialog."""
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
                "title": "Rossi Giuseppe - Nascita",
                "nome": "Giuseppe",
                "cognome": "Rossi",
                "identifier": "ark:/12657/ws93j2",
            }
            ok, msg = merge_antenati_record(dbstate, record, None)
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
        dialog = AntenatiSearchDialog(dbstate=Mock(db=db), target_handle=handle)
        self.assertEqual(dialog.target_handle, handle)
