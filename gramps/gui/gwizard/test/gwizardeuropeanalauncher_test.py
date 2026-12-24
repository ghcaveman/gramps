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

"""Unit tests for GWizard Europeana launcher and search dialog."""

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
EuropeanaSearchDialog: Any
_without_nicknames: Any
_extract_person_search_defaults: Any
_married_surname: Any


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizardeuropeanalauncher")
    globals()["_extract_person_search_defaults"] = getattr(
        mod, "_extract_person_search_defaults"
    )
    globals()["_without_nicknames"] = getattr(mod, "_without_nicknames")
    globals()["_married_surname"] = getattr(mod, "_married_surname")
    globals()["EuropeanaSearchDialog"] = getattr(mod, "EuropeanaSearchDialog")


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
from gramps.gen.types import PersonHandle
from gramps.gen.lib import (
    Person,
    Name,
    Surname,
    Event,
    EventRef,
    EventType,
    Date,
    NameType,
    Place,
    PlaceName,
)


# ------------------------------------------------------------
#
# TestGwEuropeanaLauncher
#
# ------------------------------------------------------------
class TestGwEuropeanaLauncher(unittest.TestCase):
    """Test suite for gwizardeuropeanalauncher helper logic."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_status_label_is_selectable(self) -> None:
        """Europeana status and error messages use the shared selectable label."""
        client = MagicMock()
        client.usage.summary_text.return_value = "Usage"
        module = sys.modules["gramps.gui.gwizard.gwizardeuropeanalauncher"]
        with patch.object(module, "SelectableLabel") as selectable_label:
            dialog = EuropeanaSearchDialog(
                uistate=MagicMock(),
                dbstate=MagicMock(db=self.db),
                client=client,
            )

        selectable_label.assert_called_once_with(label="Usage", can_focus=True)
        self.assertIs(dialog.lbl_status, selectable_label.return_value)

    def test_without_nicknames(self) -> None:
        """Test nickname removal."""
        self.assertEqual(_without_nicknames('Johann "Cantor" Bach'), "Johann Bach")

    def test_extract_person_search_defaults(self) -> None:
        """Test defaults extraction from person."""
        person = Person()
        name = Name()
        name.set_first_name("Johann")
        s = Surname()
        s.set_surname("Bach")
        name.add_surname(s)
        person.set_primary_name(name)

        b_evt = Event()
        b_evt.set_type(EventType(EventType.BIRTH))
        dt_b = Date()
        dt_b.set_yr_mon_day(1685, 3, 21)
        b_evt.set_date_object(dt_b)

        with DbTxn("Setup Person", self.db) as trans:
            e_handle = self.db.add_event(b_evt, trans)
            ref = EventRef()
            ref.ref = e_handle
            person.set_birth_ref(ref)
            p_handle = self.db.add_person(person, trans)

        p = self.db.get_person_from_handle(p_handle)
        defaults = _extract_person_search_defaults(self.db, p)
        self.assertEqual(defaults["first_name"], "Johann")
        self.assertEqual(defaults["last_name"], "Bach")
        self.assertEqual(defaults["birth_year"], "1685")

    def test_married_surname_detection(self) -> None:
        """Test finding married surname for females."""
        person = Person()
        person.set_gender(Person.FEMALE)
        name = Name()
        name.set_first_name("Anna")
        s = Surname()
        s.set_surname("Wilcke")
        name.add_surname(s)
        person.set_primary_name(name)

        alt = Name()
        alt.set_type(NameType(NameType.MARRIED))
        s_m = Surname()
        s_m.set_surname("Bach")
        alt.add_surname(s_m)
        person.add_alternate_name(alt)

        self.assertEqual(_married_surname(self.db, person), "Bach")

    def _dialog(self, handle: PersonHandle | None = None) -> Any:
        """Return a search dialog, for the person with this handle if given."""
        client = MagicMock()
        client.usage.summary_text.return_value = "Usage"
        module = sys.modules["gramps.gui.gwizard.gwizardeuropeanalauncher"]
        with patch.object(module, "SelectableLabel"):
            return EuropeanaSearchDialog(
                uistate=MagicMock(),
                dbstate=MagicMock(db=self.db),
                target_handle=handle,
                client=client,
            )

    def _italian_person(self) -> PersonHandle:
        """Add an invented man born 1880 in Camogli (GE); return his handle."""
        person = Person()
        person.set_gender(Person.MALE)
        name = Name()
        name.set_first_name("Luigi")
        surname = Surname()
        surname.set_surname("Rossi")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Setup Person", self.db) as trans:
            place = Place()
            place_name = PlaceName()
            place_name.set_value("Camogli (GE)")
            place.set_name(place_name)
            place.set_title("Camogli (GE)")
            place_handle = self.db.add_place(place, trans)
            birth = Event()
            birth.set_type(EventType(EventType.BIRTH))
            date = Date()
            date.set_yr_mon_day(1880, 5, 1)
            birth.set_date_object(date)
            birth.set_place_handle(place_handle)
            ref = EventRef()
            ref.ref = self.db.add_event(birth, trans)
            person.set_birth_ref(ref)
            person.add_event_ref(ref)
            return self.db.add_person(person, trans)

    def test_results_listed_best_match_first(self) -> None:
        """The person's record is listed before another man of the same surname."""
        dialog = self._dialog(self._italian_person())
        dialog.store_results = MagicMock()
        hits = [
            {"id": "/1/other", "title": ["Ritratto di Angelo Rossi"], "year": ["1910"]},
            {
                "id": "/1/right",
                "title": ["Rossi, Luigi - fotografia"],
                "year": ["1910"],
                "dcDescription": ["Camogli"],
            },
        ]
        dialog._show_hits(hits)
        rows = [call.args[0] for call in dialog.store_results.append.call_args_list]
        self.assertEqual([row[6] for row in rows], ["/1/right", "/1/other"])
        self.assertTrue(rows[0][4].startswith("100%"))
        self.assertIn("Camogli", rows[0][4])
        self.assertIn("Rossi, Luigi", dialog.match_notes[1])

    def test_search_falls_back_to_surname_and_town(self) -> None:
        """With nothing for the name, the surname is searched with the towns."""
        dialog = self._dialog(self._italian_person())
        dialog.store_results = MagicMock()
        dialog.lbl_status = MagicMock()
        texts = {
            "ent_fn": "Luigi",
            "ent_nn": "Gigi",
            "ent_mn": "",
            "ent_ln": "Rossi",
            "ent_mnm": "",
        }
        for attr, text in texts.items():
            setattr(dialog, attr, MagicMock(**{"get_text.return_value": text}))
        for attr in (
            "chk_fn",
            "chk_nn",
            "chk_ln",
            "chk_mn",
            "chk_mnm",
            "chk_years",
            "chk_country",
        ):
            active = attr in ("chk_fn", "chk_ln")
            setattr(dialog, attr, MagicMock(**{"get_active.return_value": active}))
        dialog.cb_type.get_active_id.return_value = ""
        hit = {"id": "/1/town", "title": ["Rossi, Luigi"], "year": ["1910"]}
        dialog.client.search_records.side_effect = [{"items": []}, {"items": [hit]}]
        dialog.client.usage.summary_text.return_value = ""

        # ------------------------------------------------------------
        #
        # _Now
        #
        # ------------------------------------------------------------
        class _Now:
            """Stand-in for threading.Thread that runs the target at once."""

            def __init__(self, target: Any, **_kwargs: Any) -> None:
                """Keep the target."""
                self.target = target

            def start(self) -> None:
                """Run the target now."""
                self.target()

        module = sys.modules["gramps.gui.gwizard.gwizardeuropeanalauncher"]
        with (
            patch.object(module.threading, "Thread", _Now),
            patch.object(module.GLib, "idle_add", side_effect=lambda func: func()),
        ):
            dialog.cb_search(None)

        queries = [
            c.kwargs["query"] for c in dialog.client.search_records.call_args_list
        ]
        self.assertEqual(len(queries), 2)
        self.assertIn('"Rossi Luigi"', queries[0])
        self.assertEqual(queries[1], '"Rossi" AND "Camogli"')
        rows = [call.args[0] for call in dialog.store_results.append.call_args_list]
        self.assertEqual([row[6] for row in rows], ["/1/town"])
        status = dialog.lbl_status.set_text.call_args.args[0]
        self.assertIn("Camogli", status)

    def test_build_query_searches_both_name_orders(self) -> None:
        """The search covers 'Luigi Rossi', 'Rossi Luigi' and 'Louis Rossi'."""
        dialog = self._dialog()
        texts = {
            "ent_fn": "Luigi",
            "ent_nn": "Gigi",
            "ent_mn": "",
            "ent_ln": "Rossi",
            "ent_mnm": "",
        }
        for attr, text in texts.items():
            setattr(dialog, attr, MagicMock(**{"get_text.return_value": text}))
        for attr in (
            "chk_fn",
            "chk_nn",
            "chk_ln",
            "chk_mn",
            "chk_mnm",
            "chk_years",
            "chk_country",
        ):
            active = attr in ("chk_fn", "chk_ln")
            setattr(dialog, attr, MagicMock(**{"get_active.return_value": active}))
        dialog.cb_type.get_active_id.return_value = ""
        query = dialog.build_query()[0]
        for phrase in ('"Luigi Rossi"', '"Rossi Luigi"', '"Louis Rossi"'):
            self.assertIn(phrase, query)

    def _preview_dialog(self, objects: list[dict[str, Any]]) -> Any:
        """Return a window with one selected record that has these images."""
        with patch.object(EuropeanaSearchDialog, "_build_ui"):
            dialog = EuropeanaSearchDialog(
                uistate=MagicMock(), dbstate=MagicMock(db=self.db), client=MagicMock()
            )
        for name in (
            "btn_attach",
            "btn_browser",
            "btn_merge",
            "btn_preview",
            "tree_results",
            "txt_preview",
            "translate_bar",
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
            [
                {
                    "url": "https://example.org/full.jpg",
                    "preview_url": "https://example.org/small.jpg",
                    "filename": "a_full.jpg",
                    "size": 0,
                }
            ]
        )
        dialog.cb_result_selected(None)
        dialog.btn_preview.set_sensitive.assert_called_with(True)
        window = self._preview(dialog)
        window.ImagePreviewDialog.return_value.run_preview.assert_called_once()
        self.assertEqual(
            [call.args[0] for call in window.PreviewImage.call_args_list],
            ["https://example.org/full.jpg", "https://example.org/small.jpg"],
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

    def test_nickname_filled_in(self) -> None:
        """The first other first name fills the Nickname box, or nothing does."""
        person = Person()
        name = Name()
        name.set_first_name("Margaret")
        name.set_nick_name("Margaret, Peggy, Meg")
        person.set_primary_name(name)
        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["first_name"], "Margaret")
        self.assertEqual(defaults["nickname"], "Peggy")
        tooltip = EuropeanaSearchDialog._nickname_tooltip(person)
        self.assertIn("Peggy, Meg", tooltip)
        self.assertNotIn("Peggy", EuropeanaSearchDialog._nickname_tooltip(Person()))

        name.set_nick_name("")
        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["nickname"], "")

    def _name_form(self, first: bool, nickname: bool) -> Any:
        """
        Return a window for Margaret "Peggy" Smith, with First Name and
        Nickname checked as asked.
        """
        client = MagicMock()
        client.usage.summary_text.return_value = "Usage"
        with patch.object(EuropeanaSearchDialog, "_build_ui"):
            dialog = EuropeanaSearchDialog(
                MagicMock(), MagicMock(db=self.db), client=client
            )
        for name, text, checked in (
            ("fn", "Margaret", first),
            ("nn", "Peggy", nickname),
            ("mn", "Ann", False),
            ("ln", "Smith", True),
            ("mnm", "", False),
        ):
            setattr(dialog, f"ent_{name}", MagicMock(**{"get_text.return_value": text}))
            setattr(
                dialog, f"chk_{name}", MagicMock(**{"get_active.return_value": checked})
            )
        for name in (
            "chk_years",
            "ent_syear",
            "ent_eyear",
            "chk_country",
            "ent_country",
            "cb_type",
        ):
            widget = MagicMock()
            widget.get_active.return_value = False
            widget.get_text.return_value = ""
            setattr(dialog, name, widget)
        return dialog

    def test_build_query_with_nickname(self) -> None:
        """One query has the checked first names, in both name orders."""
        for first, nickname, found, missing in (
            (True, False, ['"Margaret Smith"'], ['"Peggy Smith"']),
            (False, True, ['"Peggy Smith"', '"Smith Peggy"'], ['"Margaret Smith"']),
            (True, True, ['"Margaret Smith"', '"Smith Peggy"'], []),
        ):
            with self.subTest(first=first, nickname=nickname):
                query = self._name_form(first, nickname).build_query()[0]
                for phrase in found:
                    self.assertIn(phrase, query)
                for phrase in missing:
                    self.assertNotIn(phrase, query)
        dialog = self._name_form(True, True)
        dialog.chk_mn.get_active.return_value = True
        self.assertIn('"Peggy Ann Smith"', dialog.build_query()[0])
        dialog = self._name_form(True, True)
        dialog.chk_ln.get_active.return_value = False
        self.assertEqual(dialog.build_query()[0], '"Margaret" OR "Peggy"')

    def test_reset_restores_the_terms(self) -> None:
        """
        Reset refills the boxes and the default checks, and a term's box can
        be used only while it is checked.
        """
        with patch.object(EuropeanaSearchDialog, "_build_ui"):
            dialog = EuropeanaSearchDialog(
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
            "chk_country",
            "ent_country",
            "chk_years",
            "ent_syear",
            "ent_eyear",
            "years_box",
            "cb_type",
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
        dialog.ent_eyear.set_text.assert_called_with("1970")


if __name__ == "__main__":
    unittest.main()
