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

"""Unit tests for GWizard Library of Congress launcher and search dialog."""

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
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

if TYPE_CHECKING:
    from gramps.gui.gwizard.gwizardloclauncher import (
        _extract_person_search_defaults,
        _married_surname,
        _without_nicknames,
        candidate_person,
    )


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
_city_name: Callable[[Any, Any], str]
LocSearchDialog: Any


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizardloclauncher")
    globals()["_extract_person_search_defaults"] = getattr(
        mod, "_extract_person_search_defaults"
    )
    globals()["candidate_person"] = getattr(mod, "candidate_person")
    globals()["_without_nicknames"] = getattr(mod, "_without_nicknames")
    globals()["_married_surname"] = getattr(mod, "_married_surname")
    globals()["_city_name"] = getattr(mod, "_city_name")
    globals()["LocSearchDialog"] = getattr(mod, "LocSearchDialog")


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
    Place,
    PlaceRef,
    PlaceType,
    NameType,
)


# ------------------------------------------------------------
#
# TestGwLocLauncher
#
# ------------------------------------------------------------
class TestGwLocLauncher(unittest.TestCase):
    """Test suite for gwizardloclauncher helper logic and defaults extraction."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_without_nicknames(self) -> None:
        """Test stripping quoted nicknames."""
        self.assertEqual(
            _without_nicknames('Harold "Hal" Kensington'), "Harold Kensington"
        )
        self.assertEqual(_without_nicknames("Mary (Mollie) White"), "Mary White")
        self.assertEqual(_without_nicknames("John Smith."), "John Smith")

    def test_extract_person_search_defaults(self) -> None:
        """Test extracting names, years, and places from Person."""
        person = Person()
        name = Name()
        name.set_first_name("Thomas H.")
        s = Surname()
        s.set_surname("Miller")
        name.add_surname(s)
        person.set_primary_name(name)

        b_evt = Event()
        b_evt.set_type(EventType(EventType.BIRTH))
        dt_b = Date()
        dt_b.set_yr_mon_day(1840, 5, 12)
        b_evt.set_date_object(dt_b)

        place = Place()
        place.set_title("Springfield, Illinois, USA")
        place.get_name().set_value("Springfield")

        with DbTxn("Setup Person", self.db) as trans:
            pl_handle = self.db.add_place(place, trans)
            b_evt.set_place_handle(pl_handle)
            e_handle = self.db.add_event(b_evt, trans)
            ref = EventRef()
            ref.ref = e_handle
            person.set_birth_ref(ref)
            p_handle = self.db.add_person(person, trans)

        p = self.db.get_person_from_handle(p_handle)
        defaults = _extract_person_search_defaults(self.db, p)
        self.assertEqual(defaults["first_name"], "Thomas")
        self.assertEqual(defaults["middle_name"], "H")
        self.assertEqual(defaults["last_name"], "Miller")
        self.assertEqual(defaults["birth_year"], "1840")
        self.assertEqual(defaults["city"], "Springfield")

    def _place(self, name: str, ptype: int, parent: str = "") -> str:
        """Add a place, inside ``parent`` when given; return its handle."""
        place = Place()
        place.get_name().set_value(name)
        place.set_type(PlaceType(ptype))
        if parent:
            ref = PlaceRef()
            ref.ref = parent
            place.add_placeref(ref)
        with DbTxn("Add Place", self.db) as trans:
            return self.db.add_place(place, trans)

    def test_city_name(self) -> None:
        """Only a city, town or village (or a place inside one) fills City."""
        county = self._place("Erie County", PlaceType.COUNTY)
        city = self._place("Erie", PlaceType.CITY, county)
        street = self._place("State Street", PlaceType.STREET, city)
        get = self.db.get_place_from_handle
        self.assertEqual(_city_name(self.db, get(city)), "Erie")
        self.assertEqual(_city_name(self.db, get(street)), "Erie")
        self.assertEqual(_city_name(self.db, get(county)), "")
        for name, expected in (
            ("Springfield", "Springfield"),
            ("Erie, Pennsylvania", ""),
            ("Erie County", ""),
            ("Pennsylvania", ""),
            ("Bangor Maine", ""),
        ):
            handle = self._place(name, PlaceType.UNKNOWN)
            self.assertEqual(_city_name(self.db, get(handle)), expected, name)

    def test_state_default(self) -> None:
        """The state the person's places name most often fills the box."""
        person = Person()
        name = Name()
        name.set_first_name("Walter")
        surname = Surname()
        surname.set_surname("Green")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Setup Person", self.db) as trans:
            for title in ("Erie, PA", "Erie, Pennsylvania", "Salem, Oregon"):
                place = Place()
                place.set_title(title)
                place.get_name().set_value(title)
                event = Event()
                event.set_type(EventType(EventType.RESIDENCE))
                event.set_place_handle(self.db.add_place(place, trans))
                ref = EventRef()
                ref.ref = self.db.add_event(event, trans)
                person.add_event_ref(ref)
            handle = self.db.add_person(person, trans)
        defaults = _extract_person_search_defaults(
            self.db, self.db.get_person_from_handle(handle)
        )
        self.assertEqual(defaults["state"], "Pennsylvania")
        # A county-and-state place name is not put in City.
        self.assertEqual(defaults["city"], "")

    def test_married_surname_detection(self) -> None:
        """Test finding married surname for females."""
        person = Person()
        person.set_gender(Person.FEMALE)
        name = Name()
        name.set_first_name("Helen")
        s = Surname()
        s.set_surname("Vance")
        name.add_surname(s)
        person.set_primary_name(name)

        alt = Name()
        alt.set_type(NameType(NameType.MARRIED))
        s_m = Surname()
        s_m.set_surname("Smith")
        alt.add_surname(s_m)
        person.add_alternate_name(alt)

        self.assertEqual(_married_surname(self.db, person), "Smith")

    def test_candidate_person(self) -> None:
        """A scan match becomes the merge window's incoming person."""
        from gramps.gen.gwizard.gwizard_base import RecordCandidate

        person = candidate_person(
            RecordCandidate(
                given="John",
                surnames=["Smith"],
                birth_years=(1840, 1840),
                death_years=(1912, 1912),
            ),
            "The funeral of John Smith, aged 72",
        )
        self.assertEqual(person["surname"], "Smith")
        self.assertEqual(person["birth_year"], 1840)
        self.assertEqual(person["death_year"], 1912)
        self.assertEqual(person["snippet"], "The funeral of John Smith, aged 72")

    def _dialog(self, **record: Any) -> Any:
        """Return a window with one selected page."""
        dbstate = MagicMock()
        dbstate.db = self.db
        with patch.object(LocSearchDialog, "_build_ui"):
            dialog = LocSearchDialog(MagicMock(), dbstate, client=MagicMock())
        for widget in (
            "btn_attach",
            "btn_browser",
            "btn_merge",
            "btn_preview",
            "ent_fn",
            "ent_ln",
            "ent_mnm",
            "tree_results",
            "txt_preview",
        ):
            setattr(dialog, widget, MagicMock())
        dialog.parsed_records = [
            {
                "newspaper_title": "The Gazette",
                "date_str": "1912-03-04",
                "page": 2,
                "web_url": "https://www.loc.gov/resource/a/",
                "digital_objects": [
                    {"url": "https://example.org/p2.jpg", "filename": "p2", "size": 0}
                ],
                **record,
            }
        ]
        dialog.ent_fn.get_text.return_value = "John"
        dialog.ent_ln.get_text.return_value = "Smith"
        dialog.ent_mnm.get_text.return_value = ""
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

    def test_preview_shows_the_page(self) -> None:
        """Preview gets the page's image, and its text when there is some."""
        dialog = self._dialog(full_text=["Mr. John Smith"])
        dialog.cb_result_selected(None)
        dialog.btn_preview.set_sensitive.assert_called_with(True)
        window = self._preview(dialog)
        window.PreviewImage.assert_called_once_with(
            "https://example.org/p2.jpg", "p2", 0
        )
        window.ImagePreviewDialog.return_value.run_preview.assert_called_once()
        options = window.ImagePreviewDialog.call_args.kwargs
        self.assertEqual(options["given"], "John")
        self.assertEqual(options["load_texts"](), ["Mr. John Smith"])

        window = self._preview(self._dialog(full_text=[]))
        self.assertIsNone(window.ImagePreviewDialog.call_args.kwargs["load_texts"])

    def test_preview_needs_an_image(self) -> None:
        """A page without an image cannot be previewed."""
        dialog = self._dialog(digital_objects=[])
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
