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
import importlib
import sys
import unittest
from typing import Any
from unittest.mock import MagicMock, Mock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Date,
    Event,
    EventRef,
    EventType,
    Name,
    NameType,
    Person,
    Surname,
)


# ------------------------------------------------------------
#
# FakeEntry
#
# ------------------------------------------------------------
class FakeEntry(MagicMock):
    """Gtk.Entry that remembers its text."""

    _text = ""

    def set_text(self, text: str) -> None:
        """Store the text."""
        self._text = text

    def get_text(self) -> str:
        """Return the stored text."""
        return self._text


# ------------------------------------------------------------
#
# FakeCheck
#
# ------------------------------------------------------------
class FakeCheck(MagicMock):
    """Gtk.CheckButton that remembers whether it is checked."""

    _active = False

    def set_active(self, active: bool) -> None:
        """Store the state."""
        self._active = active

    def get_active(self) -> bool:
        """Return the stored state."""
        return self._active


# ------------------------------------------------------------
#
# DummyDialog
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
        self.stopped_signals: list[str] = []

    def connect(self, signal: str, handler: Any) -> None:
        """Record signal handler."""
        self.handlers[signal] = handler

    def stop_emission_by_name(self, signal: str) -> None:
        """Record a stopped signal."""
        self.stopped_signals.append(signal)

    def get_content_area(self) -> Any:
        """Return content area mock."""
        return self._content_area

    def get_action_area(self) -> Any:
        """Return action area mock."""
        return self._action_area

    def set_default_size(self, width: int, height: int) -> None:
        """Set size mock."""

    def add_button(self, text: str, response: int) -> Any:
        """Add mock button."""
        button = MagicMock()
        button.label = text
        self.buttons[response] = button
        return button

    def show_all(self) -> None:
        """Show dialog mock."""

    def destroy(self) -> None:
        """Destroy mock."""


def _gtk_stub_modules() -> dict[str, Any]:
    """Build mock GTK modules."""
    gi = MagicMock()
    gi_repo = MagicMock()

    glib = MagicMock()
    glib.markup_escape_text = str

    gtk = MagicMock()
    gtk.Dialog = DummyDialog
    gtk.Entry.side_effect = lambda *a, **k: FakeEntry()
    gtk.CheckButton.side_effect = lambda *a, **k: FakeCheck()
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
# The launcher module, imported by setUpModule with GTK stubbed out.
LAUNCHER: Any = None


def setUpModule() -> None:
    """Import launcher under GTK stub."""
    global LAUNCHER

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [name for name in sys.modules if _uses_gtk(name)]:
        del sys.modules[name]
    sys.modules.update(_gtk_stub_modules())

    LAUNCHER = importlib.import_module("gramps.gui.gwizard.gwizardwikidatalauncher")


def tearDownModule() -> None:
    """Restore sys.modules."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    _SAVED_MODULES.clear()


# ------------------------------------------------------------
#
# Test data
#
# ------------------------------------------------------------
def _year_claim(year: int) -> dict[str, Any]:
    """Return a Wikidata date claim with year precision."""
    value = {"time": f"+{year}-00-00T00:00:00Z", "precision": 9}
    return {"mainsnak": {"datavalue": {"type": "time", "value": value}}}


def _dialog_for_mary() -> Any:
    """Return a search dialog for Mary Ann "Polly" Smith, later Jones."""
    db = make_database("sqlite")
    db.load(":memory:")
    person = Person()
    person.set_gender(Person.FEMALE)
    for given, last, name_type in (
        ("Mary Ann", "Smith", NameType.BIRTH),
        ("Mary", "Jones", NameType.MARRIED),
    ):
        surname = Surname()
        surname.set_surname(last)
        name = Name()
        name.set_first_name(given)
        name.set_type(name_type)
        name.add_surname(surname)
        if name_type == NameType.BIRTH:
            name.set_nick_name("Polly")
            person.set_primary_name(name)
        else:
            person.add_alternate_name(name)
    birth = Event()
    birth.set_type(EventType.BIRTH)
    date = Date()
    date.set_yr_mon_day(1850, 1, 2)
    birth.set_date_object(date)
    with DbTxn("Add person", db) as trans:
        db.add_event(birth, trans)
        ref = EventRef()
        ref.set_reference_handle(birth.get_handle())
        person.set_birth_ref(ref)
        db.add_person(person, trans)
    return LAUNCHER.WikidataSearchDialog(
        dbstate=Mock(db=db), target_handle=person.get_handle(), client=Mock()
    )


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
        dialog = LAUNCHER.WikidataSearchDialog(client=client)
        self.assertIsNotNone(dialog)
        self.assertIsNotNone(dialog.btn_search)
        self.assertIsNotNone(dialog.btn_merge)

    def test_terms_from_target_person(self) -> None:
        """The boxes are filled from the person; only the main ones are checked."""
        dialog = _dialog_for_mary()
        self.assertEqual(
            {key: entry.get_text() for key, entry in dialog.term_entries.items()},
            {
                "first_name": "Mary",
                "nickname": "Polly",
                "middle_name": "Ann",
                "last_name": "Smith",
                "married_name": "Jones",
                "birth_year": "1850",
                "death_year": "",
                "qid": "",
            },
        )
        self.assertEqual(
            [key for key, check in dialog.term_checks.items() if check.get_active()],
            ["first_name", "last_name", "birth_year", "death_year", "qid"],
        )

    def test_reset_restores_terms(self) -> None:
        """Reset puts back both the text and the check buttons."""
        dialog = _dialog_for_mary()
        dialog.term_entries["last_name"].set_text("Smythe")
        dialog.term_checks["last_name"].set_active(False)
        dialog.term_checks["nickname"].set_active(True)
        dialog.cb_reset()
        self.assertEqual(dialog.term_entries["last_name"].get_text(), "Smith")
        self.assertTrue(dialog.term_checks["last_name"].get_active())
        self.assertFalse(dialog.term_checks["nickname"].get_active())

    def test_search_names(self) -> None:
        """Only checked names are searched, the middle name as a first try."""
        dialog = _dialog_for_mary()
        self.assertEqual(dialog._search_names(), [["Mary Smith"]])
        for key in ("nickname", "middle_name", "married_name"):
            dialog.term_checks[key].set_active(True)
        self.assertEqual(
            dialog._search_names(),
            [
                ["Mary Ann Smith", "Mary Smith"],
                ["Mary Ann Jones", "Mary Jones"],
                ["Polly Ann Smith", "Polly Smith"],
                ["Polly Ann Jones", "Polly Jones"],
            ],
        )

    def test_find_entities(self) -> None:
        """A name's next form is tried only when nothing was found."""
        client = Mock()
        found = {"A X": [], "A": [{"id": "Q1"}], "B X": [{"id": "Q1"}, {"id": "Q2"}]}
        client.search_full_entities.side_effect = lambda name, **_kw: found[name]
        dialog = LAUNCHER.WikidataSearchDialog(client=client)
        result = dialog._find_entities([["A X", "A"], ["B X", "B"]])
        self.assertEqual([entity["id"] for entity in result], ["Q1", "Q2"])

    def test_score_uses_boxes(self) -> None:
        """Results are scored on what is typed, not on the stored person."""
        dialog = _dialog_for_mary()
        dialog.term_entries["birth_year"].set_text("1861")
        dialog.term_entries["last_name"].set_text("Smythe")
        query = dialog._match_query()
        self.assertEqual(query.birth_year, 1861)
        self.assertEqual(query.surnames, ["Smythe", "Jones"])
        self.assertEqual(query.middle, "Ann")
        self.assertEqual(query.gender, "female")
        dialog.term_checks["birth_year"].set_active(False)
        self.assertIsNone(dialog._match_query().birth_year)

    def test_default_query(self) -> None:
        """Without a person, a default query fills the QID or the names."""
        dialog = LAUNCHER.WikidataSearchDialog(client=Mock(), default_query="Q23")
        self.assertEqual(dialog.term_entries["qid"].get_text(), "Q23")
        dialog = LAUNCHER.WikidataSearchDialog(
            client=Mock(), default_query="John Smith"
        )
        self.assertEqual(dialog._search_names(), [["John Smith"]])

    def test_search_problems_are_shown(self) -> None:
        """A bad QID, no terms and a failed request each show a message."""
        client = Mock()
        client.search_full_entities.side_effect = OSError("offline")
        dialog = LAUNCHER.WikidataSearchDialog(client=client)
        dialog.cb_search()
        self.assertIn("fill in", dialog.status_label.set_text.call_args.args[0])
        dialog.term_entries["qid"].set_text("George")
        dialog.cb_search()
        self.assertIn("not a", dialog.status_label.set_text.call_args.args[0])
        client.get_entity.assert_not_called()
        dialog.term_checks["qid"].set_active(False)
        dialog.term_entries["last_name"].set_text("Smith")
        dialog.cb_search()
        self.assertIn("offline", dialog.status_label.set_text.call_args.args[0])

    def test_action_buttons_keep_window_open(self) -> None:
        """Merge, Preview and Save as CSV stop the response; Close does not."""
        dialog = LAUNCHER.WikidataSearchDialog(client=Mock())
        for response, method in (
            (LAUNCHER.RESPONSE_MERGE, "cb_merge"),
            (LAUNCHER.RESPONSE_PREVIEW, "cb_preview"),
        ):
            dialog.stopped_signals.clear()
            with patch.object(dialog, method) as action:
                dialog.cb_response(dialog, response)
            action.assert_called_once_with()
            self.assertEqual(dialog.stopped_signals, ["response"])

        dialog.stopped_signals.clear()
        with patch.object(LAUNCHER, "save_tree_as_csv", return_value=None):
            dialog.cb_response(dialog, LAUNCHER.RESPONSE_SAVE_CSV)
        self.assertEqual(dialog.stopped_signals, ["response"])

        dialog.stopped_signals.clear()
        dialog.cb_response(dialog, 3)
        self.assertEqual(dialog.stopped_signals, [])

    def test_search_dialog_cb_search(self) -> None:
        """Verify search callback queries client."""
        client = Mock()
        client.search_full_entities.return_value = [
            {
                "id": "Q23",
                "label": "George Washington",
                "description": "First US President",
                "claims": {"P569": [_year_claim(1732)], "P570": [_year_claim(1799)]},
            }
        ]
        dialog = LAUNCHER.WikidataSearchDialog(client=client)
        dialog.term_entries["first_name"].set_text("George")
        dialog.term_entries["last_name"].set_text("Washington")

        dialog.cb_search()
        client.search_full_entities.assert_called_once()
        self.assertEqual(len(dialog.results), 1)
        row = dialog.liststore.append.call_args.args[0]
        self.assertEqual(row[3:5], ["1732", "1799"])

    def test_merge_wikidata_entity_invalid_qid(self) -> None:
        """Verify error message for invalid QID."""
        dbstate = Mock()
        success, msg = LAUNCHER.merge_wikidata_entity(dbstate, "InvalidID", None)
        self.assertFalse(success)
        self.assertIn("Invalid", msg)


if __name__ == "__main__":
    unittest.main()
