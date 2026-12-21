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

"""Unit tests for GWizard Geni launcher and search dialog."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib
import sys
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# GTK stubbing for headless or non-GTK test environments
#
# -------------------------------------------------------------------------


# ------------------------------------------------------------
#
# DummyDialog
#
# ------------------------------------------------------------
class DummyDialog:
    """Stand-in for Gtk.Dialog."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Set up the fake dialog."""
        self._content_area = MagicMock()
        self._action_area = MagicMock()
        self.default_size: tuple[int, int] | None = None
        self.resizable: bool | None = None
        self.title: str = ""
        self.border_width: int = 0
        self.buttons: dict[int, Any] = {}
        self.handlers: dict[str, Any] = {}

    def connect(self, signal: str, handler: Any) -> None:
        """Stand-in for Gtk.Dialog.connect()."""
        self.handlers[signal] = handler

    def get_content_area(self) -> Any:
        """Stand-in for Gtk.Dialog.get_content_area()."""
        return self._content_area

    def get_action_area(self) -> Any:
        """Stand-in for Gtk.Dialog.get_action_area()."""
        return self._action_area

    def set_default_size(self, w: int, h: int) -> None:
        """Stand-in for Gtk.Dialog.set_default_size()."""
        self.default_size = (w, h)

    def set_resizable(self, r: bool) -> None:
        """Stand-in for Gtk.Dialog.set_resizable()."""
        self.resizable = r

    def set_title(self, title: str) -> None:
        """Stand-in for Gtk.Dialog.set_title()."""
        self.title = title

    def set_border_width(self, width: int) -> None:
        """Stand-in for Gtk.Dialog.set_border_width()."""
        self.border_width = width

    def add_button(self, text: str, response: int) -> Any:
        """Stand-in for Gtk.Dialog.add_button()."""
        btn = MagicMock()
        btn.label = text
        self.buttons[response] = btn
        return btn

    def show_all(self) -> None:
        """Stand-in for Gtk.Dialog.show_all()."""
        pass


_STUB_MODULES: dict[str, Any] = {}
_gi = MagicMock()
_gi_repo = MagicMock()
_glib = MagicMock()
_glib.markup_escape_text = lambda s: str(s)
_gi_repo.GLib = _glib

_gtk = MagicMock()
_gtk.Dialog = DummyDialog
_gtk.DialogFlags.DESTROY_WITH_PARENT = 1
_gtk.DialogFlags.MODAL = 2
_gtk.ResponseType.OK = 1
_gtk.ResponseType.CANCEL = 2
_gtk.ResponseType.CLOSE = 3
_gtk.Orientation.VERTICAL = 1
_gtk.Orientation.HORIZONTAL = 0
_gtk.PolicyType.AUTOMATIC = 1
_gtk.WrapMode.WORD = 1

_gi_repo.Gtk = _gtk
_gi_repo.Pango = MagicMock()
_gi.repository = _gi_repo

_STUB_MODULES.update(
    {
        "gi": _gi,
        "gi.repository": _gi_repo,
        "gi.repository.GLib": _glib,
        "gi.repository.Gtk": _gtk,
        "gi.repository.Pango": _gi_repo.Pango,
    }
)


def _uses_gtk(name: str) -> bool:
    """Return True if the module imports GTK and must be stubbed."""
    if ".test." in name or name.endswith(".test"):
        return False
    return (
        name in ("gi", "gramps.gui")
        or name.startswith("gi.")
        or name.startswith("gramps.gui.")
    )


_SAVED_MODULES: dict[str, Any] = {}
_extract_person_search_defaults: Any
_without_nicknames: Any
_married_surname: Any
GeniSearchDialog: Any
Gtk: Any


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizardgenilauncher")
    globals()["_extract_person_search_defaults"] = getattr(
        mod, "_extract_person_search_defaults"
    )
    globals()["_without_nicknames"] = getattr(mod, "_without_nicknames")
    globals()["_married_surname"] = getattr(mod, "_married_surname")
    globals()["GeniSearchDialog"] = getattr(mod, "GeniSearchDialog")
    globals()["Gtk"] = getattr(mod, "Gtk")


def tearDownModule() -> None:
    """Restore the real modules."""
    for name in list(sys.modules):
        if name in _STUB_MODULES or _uses_gtk(name):
            del sys.modules[name]
    sys.modules.update(_SAVED_MODULES)


# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import (
    Person,
    Name,
    Surname,
    Event,
    EventRef,
    EventType,
    Date,
    NameType,
)


# ------------------------------------------------------------
#
# TestGwGeniLauncher
#
# ------------------------------------------------------------
class TestGwGeniLauncher(unittest.TestCase):
    """Test suite for gwizardgenilauncher helper logic."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_without_nicknames(self) -> None:
        """Test nickname removal."""
        self.assertEqual(
            _without_nicknames('Abraham "Honest Abe" Lincoln'), "Abraham Lincoln"
        )

    def test_extract_person_search_defaults(self) -> None:
        """Test defaults extraction from person."""
        person = Person()
        name = Name()
        name.set_first_name("Abraham")
        s = Surname()
        s.set_surname("Lincoln")
        name.add_surname(s)
        person.set_primary_name(name)

        b_evt = Event()
        b_evt.set_type(EventType(EventType.BIRTH))
        dt_b = Date()
        dt_b.set_yr_mon_day(1809, 2, 12)
        b_evt.set_date_object(dt_b)

        with DbTxn("Setup Person", self.db) as trans:
            e_handle = self.db.add_event(b_evt, trans)
            ref = EventRef()
            ref.ref = e_handle
            person.set_birth_ref(ref)
            p_handle = self.db.add_person(person, trans)

        p = self.db.get_person_from_handle(p_handle)
        defaults = _extract_person_search_defaults(self.db, p)
        self.assertEqual(defaults["first_name"], "Abraham")
        self.assertEqual(defaults["last_name"], "Lincoln")
        self.assertEqual(defaults["birth_year"], "1809")

    def test_married_surname_detection(self) -> None:
        """Test finding married surname for females."""
        person = Person()
        person.set_gender(Person.FEMALE)
        name = Name()
        name.set_first_name("Mary")
        s = Surname()
        s.set_surname("Todd")
        name.add_surname(s)
        person.set_primary_name(name)

        alt = Name()
        alt.set_type(NameType(NameType.MARRIED))
        s_m = Surname()
        s_m.set_surname("Lincoln")
        alt.add_surname(s_m)
        person.add_alternate_name(alt)

        self.assertEqual(_married_surname(self.db, person), "Lincoln")

    def test_status_label_is_selectable(self) -> None:
        """Geni status and error messages can be copied."""
        client = MagicMock()
        client.usage.summary_text.return_value = "Usage summary"
        with patch.object(Gtk, "Label"):
            dialog = GeniSearchDialog(
                uistate=MagicMock(),
                dbstate=MagicMock(),
                client=client,
            )

        dialog.lbl_status.set_selectable.assert_called_once_with(True)

    def _preview_dialog(self, objects: list[dict[str, Any]]) -> Any:
        """Return a window with one selected record that has these images."""
        with patch.object(GeniSearchDialog, "_build_ui"):
            dialog = GeniSearchDialog(
                uistate=MagicMock(), dbstate=MagicMock(db=self.db), client=MagicMock()
            )
        for name in (
            "btn_attach",
            "btn_browser",
            "btn_merge",
            "btn_preview",
            "tree_results",
        ):
            setattr(dialog, name, MagicMock())
        dialog.parsed_records = [
            {
                "title": "Mary Smith",
                "display_name": "Mary Smith",
                "web_url": "https://example.org/1",
                "digital_objects": objects,
            }
        ]
        model = MagicMock()
        model.get_value.return_value = 0
        dialog.tree_results.get_selection().get_selected.return_value = (model, "row")
        return dialog

    def _preview(self, dialog: Any) -> Any:
        """Click Preview and return the stand-in for the preview module."""
        window = MagicMock()
        module = "gramps.gui.gwizard.gwizard_filemerge_imagepreview"
        with patch.dict(sys.modules, {module: window}):
            dialog.cb_preview()
        return window

    def test_preview(self) -> None:
        """Preview shows the selected record's image, and needs one."""
        dialog = self._preview_dialog(
            [{"url": "https://example.org/p.jpg", "filename": "p.jpg", "size": 0}]
        )
        dialog.cb_result_selected(None)
        dialog.btn_preview.set_sensitive.assert_called_with(True)
        window = self._preview(dialog)
        window.ImagePreviewDialog.return_value.run_preview.assert_called_once()
        self.assertEqual(
            [call.args[0] for call in window.PreviewImage.call_args_list],
            ["https://example.org/p.jpg"],
        )

        dialog = self._preview_dialog([])
        dialog.cb_result_selected(None)
        dialog.btn_preview.set_sensitive.assert_called_with(False)
        self._preview(dialog).ImagePreviewDialog.assert_not_called()

    def test_married_surname_without_a_husband(self) -> None:
        """A family with no husband is passed over for an earlier one."""
        from gramps.gen.lib import Family

        husband = Person()
        surname = Surname()
        surname.set_surname("Smith")
        husband.get_primary_name().add_surname(surname)
        wife = Person()
        wife.set_gender(Person.FEMALE)
        with DbTxn("Add", self.db) as trans:
            wife.add_family_handle(self.db.add_family(Family(), trans))
            self.assertEqual(_married_surname(self.db, wife), "")

            family = Family()
            family.set_father_handle(self.db.add_person(husband, trans))
            handles = [self.db.add_family(family, trans)]
            wife.set_family_handle_list(handles + wife.get_family_handle_list())
        self.assertEqual(_married_surname(self.db, wife), "Smith")


if __name__ == "__main__":
    unittest.main()
