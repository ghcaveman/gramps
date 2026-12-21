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

"""Unit tests for GWizard DPLA launcher and search dialog."""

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


# ------------------------------------------------------------
#
# DummyLabel
#
# ------------------------------------------------------------
class DummyLabel:
    """Minimal GTK label fake with selectable state for UI tests."""

    def __init__(self, *_args: Any, **kwargs: Any) -> None:
        """Store the initial label text."""
        self.selectable = False
        self.text = kwargs.get("label", "")

    def set_selectable(self, selectable: bool) -> None:
        """Record whether label text can be selected."""
        self.selectable = selectable

    def set_text(self, text: str) -> None:
        """Store updated label text."""
        self.text = text

    def __getattr__(self, _name: str) -> Any:
        """Provide no-op GTK methods not needed by these tests."""
        return MagicMock()


_STUB_MODULES: dict[str, Any] = {}
_gi = MagicMock()
_gi_repo = MagicMock()
_glib = MagicMock()
_glib.markup_escape_text = lambda s: str(s)
_gi_repo.GLib = _glib

_gtk = MagicMock()
_gtk.Dialog = DummyDialog
_gtk.Label = DummyLabel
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
        or name == "gramps.plugins.tool.gwizard_mediafix_common"
    )


_SAVED_MODULES: dict[str, Any] = {}
DplaSearchDialog: Any
SelectableLabel: Any
_extract_person_search_defaults: Callable[[Any, Any], dict[str, str]]
_married_surname: Callable[[Any, Any], str]
_city_name: Callable[[Any, Any], str]
search_status: Callable[..., str]
_without_nicknames: Callable[[str], str]


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizarddplalauncher")
    globals()["_extract_person_search_defaults"] = getattr(
        mod, "_extract_person_search_defaults"
    )
    globals()["_without_nicknames"] = getattr(mod, "_without_nicknames")
    globals()["_married_surname"] = getattr(mod, "_married_surname")
    globals()["_city_name"] = getattr(mod, "_city_name")
    globals()["search_status"] = getattr(mod, "search_status")
    globals()["DplaSearchDialog"] = getattr(mod, "DplaSearchDialog")
    globals()["SelectableLabel"] = getattr(mod, "SelectableLabel")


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
# TestGwDplaLauncher
#
# ------------------------------------------------------------
class TestGwDplaLauncher(unittest.TestCase):
    """Test suite for gwizarddplalauncher helper logic."""

    def test_status_uses_selectable_label(self) -> None:
        """DPLA search and error status text can be selected and copied."""
        dialog = DplaSearchDialog(
            uistate=MagicMock(),
            dbstate=MagicMock(db=self.db),
            client=MagicMock(),
        )

        self.assertIsInstance(dialog.lbl_status, SelectableLabel)
        self.assertTrue(dialog.lbl_status.selectable)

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

        place = Place()
        place.get_name().set_value("Hardin County")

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
        self.assertEqual(defaults["first_name"], "Abraham")
        self.assertEqual(defaults["last_name"], "Lincoln")
        self.assertEqual(defaults["birth_year"], "1809")
        # A county is not a city: the City box stays empty.
        self.assertEqual(defaults["city"], "")
        # Searched from birth to a lifespan after it; no state is known.
        self.assertEqual(defaults["start_year"], "1809")
        self.assertEqual(defaults["end_year"], "1904")
        self.assertEqual(defaults["state"], "")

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
        flat = self._place("Erie, Pennsylvania", PlaceType.UNKNOWN)
        plain = self._place("Springfield", PlaceType.UNKNOWN)
        named_county = self._place("Erie County", PlaceType.UNKNOWN)
        state = self._place("Pennsylvania", PlaceType.UNKNOWN)
        get = self.db.get_place_from_handle
        self.assertEqual(_city_name(self.db, get(city)), "Erie")
        self.assertEqual(_city_name(self.db, get(street)), "Erie")
        self.assertEqual(_city_name(self.db, get(county)), "")
        self.assertEqual(_city_name(self.db, get(flat)), "")
        self.assertEqual(_city_name(self.db, get(plain)), "Springfield")
        self.assertEqual(_city_name(self.db, get(named_county)), "")
        self.assertEqual(_city_name(self.db, get(state)), "")

    def test_state_filled_without_majority(self) -> None:
        """The most named state fills the box; a majority ticks it."""
        person = Person()
        name = Name()
        name.set_first_name("Walter")
        surname = Surname()
        surname.set_surname("Green")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Setup Person", self.db) as trans:
            for title, year in (("Erie, PA", 1880), ("Salem, Oregon", 1950)):
                place = Place()
                place.set_title(title)
                place.get_name().set_value(title)
                event = Event()
                event.set_type(EventType(EventType.RESIDENCE))
                date = Date()
                date.set_year(year)
                event.set_date_object(date)
                event.set_place_handle(self.db.add_place(place, trans))
                ref = EventRef()
                ref.ref = self.db.add_event(event, trans)
                person.add_event_ref(ref)
            handle = self.db.add_person(person, trans)
        defaults = _extract_person_search_defaults(
            self.db, self.db.get_person_from_handle(handle)
        )
        self.assertIn(defaults["state"], ("Oregon", "Pennsylvania"))
        self.assertEqual(defaults["state_dominant"], "")

    def test_search_status(self) -> None:
        """The status line names the filters and explains an empty result."""
        text = search_status(0, 0, "1880", "1950", "Pennsylvania", "")
        self.assertIn("years 1880\u20131950", text)
        self.assertIn("state Pennsylvania", text)
        self.assertIn("fewer", text)
        self.assertEqual(search_status(3, 3, "", "", "", ""), "Found 3 items.")
        self.assertIn("Showing 25 of 140", search_status(25, 140, "", "", "", ""))
        self.assertNotIn("fewer", search_status(0, 0, "", "", "", ""))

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

    def test_reset_restores_the_terms(self) -> None:
        """
        Reset refills the boxes and the default checks, and a term's box can
        be used only while it is checked.
        """
        with patch.object(DplaSearchDialog, "_build_ui"):
            dialog = DplaSearchDialog(
                MagicMock(), MagicMock(db=self.db), client=MagicMock()
            )
        for name in (
            "chk_fn",
            "ent_fn",
            "chk_nn",
            "ent_nn",
            "chk_mn",
            "ent_mn",
            "chk_ln",
            "ent_ln",
            "chk_mnm",
            "ent_mnm",
            "chk_state",
            "ent_state",
            "chk_city",
            "ent_city",
            "chk_years",
            "ent_syear",
            "ent_eyear",
            "years_box",
        ):
            setattr(dialog, name, MagicMock())
        dialog.defaults["first_name"] = "Margaret"
        dialog.defaults["death_year"] = "1950"
        dialog.chk_fn.get_active.return_value = True
        dialog.chk_mn.get_active.return_value = False
        dialog.cb_reset_terms()
        dialog.ent_fn.set_text.assert_called_with("Margaret")
        dialog.chk_fn.set_active.assert_called_with(True)
        dialog.chk_mn.set_active.assert_called_with(False)
        dialog.ent_fn.set_sensitive.assert_called_with(True)
        dialog.ent_mn.set_sensitive.assert_called_with(False)

    def test_nicknames_are_a_search_term(self) -> None:
        """The tree's nicknames fill the box and are searched while checked."""
        person = Person()
        name = Name()
        name.set_first_name("Margaret")
        name.set_nick_name("Peggy, Meg")
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        person.set_primary_name(name)
        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["nickname"], "Peggy, Meg")

        with patch.object(DplaSearchDialog, "_build_ui"):
            dialog = DplaSearchDialog(
                MagicMock(), MagicMock(db=self.db), client=MagicMock()
            )
        for key, text, checked in (
            ("fn", "Margaret", True),
            ("nn", "Peggy, Meg", True),
            ("mn", "", False),
            ("ln", "Smith", True),
            ("mnm", "", False),
            ("state", "", False),
            ("city", "", False),
        ):
            entry = MagicMock(**{"get_text.return_value": text})
            check = MagicMock(**{"get_active.return_value": checked})
            setattr(dialog, f"ent_{key}", entry)
            setattr(dialog, f"chk_{key}", check)
        dialog.chk_years = MagicMock(**{"get_active.return_value": False})
        for first, nickname, query in (
            (
                True,
                True,
                '"Margaret Smith" OR "Smith, Margaret" OR "Peggy Smith" '
                'OR "Meg Smith"',
            ),
            (True, False, '"Margaret Smith" OR "Smith, Margaret"'),
            (False, True, '"Peggy Smith" OR "Smith, Peggy" OR "Meg Smith"'),
        ):
            with self.subTest(first=first, nickname=nickname):
                dialog.chk_fn.get_active.return_value = first
                dialog.chk_nn.get_active.return_value = nickname
                self.assertEqual(dialog.build_query()[0], query)
        dialog.chk_ln.get_active.return_value = False
        self.assertEqual(dialog.build_query()[0], '"Peggy" OR "Meg"')


if __name__ == "__main__":
    unittest.main()
