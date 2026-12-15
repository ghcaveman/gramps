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

"""Unit tests for GWizard DPLA attach dialog."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib
import sys
import unittest
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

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
        self.buttons: dict[int, Any] = {}

    def get_content_area(self) -> Any:
        """Stand-in for Gtk.Dialog.get_content_area()."""
        return self._content_area

    def set_default_size(self, w: int, h: int) -> None:
        """Stand-in for Gtk.Dialog.set_default_size()."""
        pass

    def add_button(self, text: str, response: int) -> Any:
        """Stand-in for Gtk.Dialog.add_button()."""
        btn = MagicMock()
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
_gtk.Orientation.VERTICAL = 1
_gtk.Orientation.HORIZONTAL = 0
_gtk.PolicyType.AUTOMATIC = 1
_gtk.WrapMode.WORD = 1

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
    """Return True if the module imports GTK and must be stubbed."""
    if ".test." in name or name.endswith(".test"):
        return False
    return (
        name in ("gi", "gramps.gui")
        or name.startswith("gi.")
        or name.startswith("gramps.gui.")
    )


_SAVED_MODULES: dict[str, Any] = {}
status_text: Callable[[str], str]
DplaAttachDialog: Any
target_person_text: Callable[[Any, str], str]


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizarddplaattachdialog")
    globals()["status_text"] = getattr(mod, "status_text")
    globals()["DplaAttachDialog"] = getattr(mod, "DplaAttachDialog")
    globals()["target_person_text"] = getattr(mod, "target_person_text")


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
from gramps.gen.gwizard.gwizarddplamerge import (
    IMAGE_IN_TREE,
    IMAGE_LINKED,
    IMAGE_NEW,
)


# ------------------------------------------------------------
#
# TestGwDplaAttachDialog
#
# ------------------------------------------------------------
class TestGwDplaAttachDialog(unittest.TestCase):
    """Test suite for gwizarddplaattachdialog status text."""

    def test_status_text(self) -> None:
        """Test status formatting."""
        self.assertEqual(status_text(IMAGE_LINKED), "Already attached")
        self.assertEqual(status_text(IMAGE_IN_TREE), "In your tree (will be linked)")
        self.assertEqual(status_text(IMAGE_NEW), "New")

    def test_target_person_text(self) -> None:
        """The banner names the person, their ID and life years."""
        from gramps.gen.db.txn import DbTxn
        from gramps.gen.db.utils import make_database
        from gramps.gen.lib import Date, Event, EventRef, EventType, Name, Person
        from gramps.gen.lib import Surname

        db = make_database("sqlite")
        db.load(":memory:")
        person = Person()
        name = Name()
        name.set_first_name("Oswin")
        surname = Surname()
        surname.set_surname("Thackeray")
        name.add_surname(surname)
        person.set_primary_name(name)
        person.set_gramps_id("I0042")
        birth = Event()
        birth.set_type(EventType(EventType.BIRTH))
        date = Date()
        date.set_year(1851)
        birth.set_date_object(date)
        with DbTxn("Add", db) as trans:
            ref = EventRef()
            ref.ref = db.add_event(birth, trans)
            person.set_birth_ref(ref)
            person.add_event_ref(ref)
            handle = db.add_person(person, trans)

        text = target_person_text(db, handle)
        self.assertIn("Thackeray", text)
        self.assertIn("Oswin", text)
        self.assertIn("[I0042]", text)
        self.assertTrue(text.endswith("1851\u2013"))
        self.assertEqual(target_person_text(db, ""), "Unknown")
        db.close()

    def test_dialog_has_target_and_preview(self) -> None:
        """The window builds with the banner and the preview buttons."""
        from gramps.gen.gwizard.gwizarddplamerge import ImageStatus, RecordReview

        review = RecordReview()
        review.images.append(ImageStatus(0, "x_img", "x.jpg", 0, "https://x", ""))
        attacher = MagicMock()
        attacher.review.return_value = review
        attacher.preview_path.return_value = ""
        dbstate = MagicMock()
        dbstate.db.get_person_from_handle.return_value = None
        parsed = {"id": "x", "title": "Mill workers", "web_url": "https://dp.la/x"}
        dialog = DplaAttachDialog(None, dbstate, "h1", parsed, attacher=attacher)
        self.assertTrue(hasattr(dialog, "btn_preview"))
        self.assertTrue(hasattr(dialog, "btn_online"))
        selection = dialog.tree_images.get_selection.return_value
        selection.get_selected.return_value = (None, None)
        # With no row selected, the first image is previewed.
        self.assertIs(dialog.selected_image(), review.images[0])


if __name__ == "__main__":
    unittest.main()
