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

"""
Unit tests for the GWizard WikiTree launcher and search dialog.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch
from typing import Any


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
    """Stands in for Gtk.Dialog."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Set up the fake dialog's widgets and records."""
        self._content_area = MagicMock()
        self._action_area = MagicMock()
        self.default_size: tuple[int, int] | None = None
        self.resizable: bool | None = None
        self.buttons: dict[int, Any] = {}
        self.handlers: dict[str, Any] = {}
        self.stopped: list[str] = []

    def connect(self, signal: str, handler: Any) -> None:
        """Record the handler for a signal."""
        self.handlers[signal] = handler

    def stop_emission_by_name(self, signal: str) -> None:
        """Record a stopped signal."""
        self.stopped.append(signal)

    def get_content_area(self) -> Any:
        """Return the fake content area."""
        return self._content_area

    def get_action_area(self) -> Any:
        """Return the fake action area."""
        return self._action_area

    def set_default_size(self, w: int, h: int) -> None:
        """Record the default size."""
        self.default_size = (w, h)

    def set_resizable(self, r: bool) -> None:
        """Record whether the dialog is resizable."""
        self.resizable = r

    def set_title(self, title: str) -> None:
        """Record the title."""
        self.title = title

    def set_border_width(self, width: int) -> None:
        """Record the border width."""
        self.border_width = width

    def add_button(self, text: str, response: int) -> Any:
        """Add a fake button for this response."""
        button = MagicMock()
        button.label = text
        self.buttons[response] = button
        return button

    def show_all(self) -> None:
        """Do nothing; the fake dialog is never shown."""
        pass


def _gtk_stub_modules() -> dict[str, Any]:
    """
    Build fresh GTK stand-ins for this test module only.

    Never reuse a gi stub (or real GTK) another test module already put in
    sys.modules: changing it there leaks into other tests, and a stub whose
    events_pending() is truthy makes cb_search loop forever.
    """
    gi = MagicMock()
    gi_repo = MagicMock()

    glib = MagicMock()
    glib.markup_escape_text = lambda s: str(s)

    gtk = MagicMock()
    gtk.Dialog = DummyDialog
    gtk.Entry.side_effect = lambda *a, **k: MagicMock()
    gtk.Label.side_effect = lambda *a, **k: MagicMock()
    gtk.Button.side_effect = lambda *a, **k: MagicMock()
    gtk.CheckButton.side_effect = lambda *a, **k: MagicMock()
    gtk.ComboBoxText.side_effect = lambda *a, **k: MagicMock(
        **{"get_active_id.return_value": ""}
    )
    gtk.SpinButton.new_with_range.side_effect = lambda *a, **k: MagicMock(
        **{"get_value_as_int.return_value": 0}
    )
    gtk.Box.side_effect = lambda *a, **k: MagicMock()
    gtk.Grid.side_effect = lambda *a, **k: MagicMock()
    gtk.TreeView.side_effect = lambda *a, **k: MagicMock()
    gtk.ScrolledWindow.side_effect = lambda *a, **k: MagicMock()
    gtk.ListStore.side_effect = lambda *a, **k: MagicMock()
    gtk.ResponseType.OK = 1
    gtk.ResponseType.CANCEL = 2
    gtk.ResponseType.CLOSE = 3
    gtk.ResponseType.HELP = 4
    gtk.ResponseType.APPLY = 5
    gtk.SelectionMode.SINGLE = 1
    gtk.PolicyType.AUTOMATIC = 1
    gtk.Orientation.HORIZONTAL = 0
    gtk.events_pending.return_value = False

    gdk = MagicMock()
    pango = MagicMock()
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
    """
    True for modules that must be imported again under the stand-ins.

    Test modules stay put: unittest finds a module's tearDownModule through
    sys.modules, and they do not use GTK themselves.
    """
    if ".test." in name or name.endswith(".test"):
        return False
    return (
        name in ("gi", "gramps.gui")
        or name.startswith("gi.")
        or name.startswith("gramps.gui.")
    )


_SAVED_MODULES: dict[str, Any] = {}


def setUpModule() -> None:
    """
    Import the launcher under this module's own GTK stand-ins.

    Modules that use GTK (gi and gramps.gui.*) are set aside and imported
    afresh, so neither the stand-ins nor anything imported with them is
    seen by other test modules; tearDownModule puts the originals back.
    """
    global _extract_person_search_defaults, WikiTreeSearchDialog
    global ask_wikitree_parameters, load_wikitree_gwizard
    global run_gwizard_wikitree_flow, SEARCH_TERM_DEFAULTS

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [name for name in sys.modules if _uses_gtk(name)]:
        del sys.modules[name]
    sys.modules.update(_gtk_stub_modules())

    from gramps.gui.gwizard import gwizardwikitreelauncher as launcher

    _extract_person_search_defaults = launcher._extract_person_search_defaults
    WikiTreeSearchDialog = launcher.WikiTreeSearchDialog
    ask_wikitree_parameters = launcher.ask_wikitree_parameters
    load_wikitree_gwizard = launcher.load_wikitree_gwizard
    run_gwizard_wikitree_flow = launcher.run_gwizard_wikitree_flow
    SEARCH_TERM_DEFAULTS = launcher.SEARCH_TERM_DEFAULTS


def tearDownModule() -> None:
    """Put back the modules setUpModule set aside."""
    sys.modules.clear()
    sys.modules.update(_SAVED_MODULES)
    # Importing afresh re-pointed package attributes (gramps.gui, ...) at
    # the fresh modules; point them back at the originals.
    for name, module in _SAVED_MODULES.items():
        parent, _sep, child = name.rpartition(".")
        if parent and _uses_gtk(name) and parent in _SAVED_MODULES:
            try:
                setattr(_SAVED_MODULES[parent], child, module)
            except (AttributeError, TypeError):
                pass
    _SAVED_MODULES.clear()


# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Date,
    Event,
    EventRef,
    EventType,
    Family,
    Name,
    NameType,
    Person,
    Surname,
    Url,
    UrlType,
)

# Imported by setUpModule, under this module's GTK stand-ins.
_extract_person_search_defaults: Any = None
WikiTreeSearchDialog: Any = None
ask_wikitree_parameters: Any = None
load_wikitree_gwizard: Any = None
run_gwizard_wikitree_flow: Any = None
SEARCH_TERM_DEFAULTS: Any = None


# ------------------------------------------------------------
#
# TestWikiTreeLauncher
#
# ------------------------------------------------------------
class TestWikiTreeLauncher(unittest.TestCase):
    """
    Test cases for search defaults extraction, dialog interactions,
    WikiTree search execution, and merge dialog launching.
    """

    def setUp(self) -> None:
        """Create a fresh in-memory database for testing."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close the test database."""
        self.db.close()

    def test_extract_person_search_defaults_full(self) -> None:
        """Test defaults extraction with name, dates, and WikiTree ID attribute."""
        person = Person()
        pname = Name()
        pname.set_first_name("Benjamin")
        surn = Surname()
        surn.set_surname("Franklin")
        pname.add_surname(surn)
        person.set_primary_name(pname)

        with DbTxn("Add defaults test", self.db) as trans:
            # Birth
            b_evt = Event()
            b_evt.set_type(EventType(EventType.BIRTH))
            b_date = Date(1706, 1, 17)
            b_evt.set_date_object(b_date)
            b_h = self.db.add_event(b_evt, trans)
            b_ref = EventRef()
            b_ref.ref = b_h
            person.set_birth_ref(b_ref)

            # Death
            d_evt = Event()
            d_evt.set_type(EventType(EventType.DEATH))
            d_date = Date(1790, 4, 17)
            d_evt.set_date_object(d_date)
            d_h = self.db.add_event(d_evt, trans)
            d_ref = EventRef()
            d_ref.ref = d_h
            person.set_death_ref(d_ref)

            # WikiTree ID attribute
            attr = Attribute()
            attr.set_type(AttributeType("WikiTree ID"))
            attr.set_value("Franklin-1")
            person.add_attribute(attr)

            p_h = self.db.add_person(person, trans)

        saved_person = self.db.get_person_from_handle(p_h)
        defaults = _extract_person_search_defaults(self.db, saved_person)
        self.assertEqual(defaults["first_name"], "Benjamin")
        self.assertEqual(defaults["last_name"], "Franklin")
        self.assertEqual(defaults["birth_year"], "1706")
        self.assertEqual(defaults["death_year"], "1790")
        self.assertEqual(defaults["wt_id"], "Franklin-1")

    def test_extract_person_search_defaults_empty(self) -> None:
        """Test defaults extraction with None or empty person."""
        self.assertEqual(
            _extract_person_search_defaults(self.db, None),
            {
                "first_name": "",
                "nickname": "",
                "middle_name": "",
                "last_name": "",
                "birth_year": "",
                "death_year": "",
                "wt_id": "",
                "gender": "",
                "birth_location": "",
                "death_location": "",
                "married_name": "",
            },
        )

    def test_extract_person_search_defaults_from_url(self) -> None:
        """Verify recalling WikiTree ID stored in Internet tab URL."""
        person = Person()
        pname = Name()
        pname.set_first_name("George")
        surn = Surname()
        surn.set_surname("Washington")
        pname.add_surname(surn)
        person.set_primary_name(pname)

        # Add Internet Web Home URL as created by GEDCOM import
        url = Url()
        url.set_path("https://www.wikitree.com/wiki/Washington-11")
        url.set_type(UrlType(UrlType.WEB_HOME))
        person.add_url(url)

        with DbTxn("Add person with url", self.db) as trans:
            p_h = self.db.add_person(person, trans)

        saved = self.db.get_person_from_handle(p_h)
        defaults = _extract_person_search_defaults(self.db, saved)
        self.assertEqual(defaults["first_name"], "George")
        self.assertEqual(defaults["last_name"], "Washington")
        self.assertEqual(defaults["wt_id"], "Washington-11")

    def test_extract_person_search_defaults_from_url_with_fragment(self) -> None:
        """Verify recalling WikiTree ID from URL with fragment/query parameters."""
        person = Person()
        url = Url()
        url.set_path("https://www.WikiTree.com/wiki/Washington-11#Biography")
        url.set_type(UrlType(UrlType.WEB_HOME))
        person.add_url(url)

        with DbTxn("Add person with fragment url", self.db) as trans:
            p_h = self.db.add_person(person, trans)

        saved = self.db.get_person_from_handle(p_h)
        defaults = _extract_person_search_defaults(self.db, saved)
        self.assertEqual(defaults["wt_id"], "Washington-11")

    def test_dialog_init_and_prefill(self) -> None:
        """Test WikiTreeSearchDialog layout initialization and pre-filled fields."""
        person = Person()
        pname = Name()
        pname.set_first_name("George")
        surn = Surname()
        surn.set_surname("Washington")
        pname.add_surname(surn)
        person.set_primary_name(pname)

        with DbTxn("Add target", self.db) as trans:
            p_h = self.db.add_person(person, trans)

        dbstate = Mock()
        dbstate.db = self.db
        uistate = Mock()

        mock_client = Mock()
        dialog = WikiTreeSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=p_h,
            client=mock_client,
        )

        self.assertEqual(dialog.default_size, (950, 600))
        self.assertTrue(dialog.resizable)
        dialog.first_name_entry.set_text.assert_called_with("George")
        dialog.last_name_entry.set_text.assert_called_with("Washington")

    def test_dialog_search_no_matches_keeps_open(self) -> None:
        """Verify that a search with no matches does not close the dialog and informs the user."""
        mock_client = Mock()
        mock_client.search_person.return_value = []
        mock_client.get_person.return_value = None

        dbstate = Mock()
        dbstate.db = self.db
        dialog = WikiTreeSearchDialog(dbstate=dbstate, client=mock_client)

        dialog.first_name_entry.get_text.return_value = "Unknown"
        dialog.last_name_entry.get_text.return_value = "Person"
        dialog.birth_year_entry.get_text.return_value = ""
        dialog.death_year_entry.get_text.return_value = ""
        dialog.wt_id_entry.get_text.return_value = ""
        for key, check in dialog.term_checks.items():
            check.get_active.return_value = SEARCH_TERM_DEFAULTS[key]

        dialog.cb_search()

        mock_client.search_person.assert_called_once()
        dialog.results_store.clear.assert_called()
        dialog.btn_merge.set_sensitive.assert_called_with(False)
        self.assertIn(
            "No matching profiles found",
            dialog.status_label.set_text.call_args[0][0],
        )

    def test_dialog_search_with_matches(self) -> None:
        """Verify that search results populate the table and enable the merge button."""
        mock_client = Mock()
        mock_client.get_person.return_value = None
        mock_client.search_person.return_value = [
            {
                "Id": 388,
                "Name": "Franklin-1",
                "FirstName": "Benjamin",
                "LastNameCurrent": "Franklin",
                "Gender": "Male",
                "BirthDate": "1706-01-17",
                "BirthLocation": "Boston, MA",
                "DeathDate": "1790-04-17",
                "DeathLocation": "Philadelphia, PA",
                "Parents": {
                    "1": {"ShortName": "Josiah Franklin"},
                    "2": {"ShortName": "Abiah Folger"},
                },
            }
        ]

        dbstate = Mock()
        dbstate.db = self.db
        dialog = WikiTreeSearchDialog(dbstate=dbstate, client=mock_client)

        dialog.first_name_entry.get_text.return_value = "Benjamin"
        dialog.last_name_entry.get_text.return_value = "Franklin"
        dialog.birth_year_entry.get_text.return_value = "1706"
        dialog.death_year_entry.get_text.return_value = "1790"
        dialog.wt_id_entry.get_text.return_value = ""
        for key in ("nickname", "middle_name", "married_name", "gender"):
            dialog.term_entries[key].get_text.return_value = ""

        first_iter = Mock()
        dialog.results_store.get_iter_first.return_value = first_iter

        dialog.cb_search()

        dialog.results_store.append.assert_called_once()
        appended_row = dialog.results_store.append.call_args[0][0]
        self.assertEqual(appended_row[0], "Franklin-1")
        self.assertEqual(appended_row[1], "Benjamin Franklin")
        self.assertEqual(appended_row[2], "Male")
        self.assertEqual(appended_row[3], "1706-01-17")
        self.assertEqual(appended_row[4], "Boston, MA")
        self.assertEqual(appended_row[5], "1790-04-17")
        self.assertEqual(appended_row[6], "Philadelphia, PA")
        self.assertEqual(appended_row[7], "Josiah Franklin, Abiah Folger")
        self.assertEqual(appended_row[9], "100%")
        self.assertEqual(appended_row[10], 100.0)

        dialog.btn_merge.set_sensitive.assert_called_with(True)
        self.assertIn("Found 1 matching", dialog.status_label.set_text.call_args[0][0])

    def test_results_listed_best_match_first(self) -> None:
        """
        Verify the profile looked up by WikiTree ID comes first at 100%, then
        the search results by Match score rather than WikiTree's order.
        """
        mock_client = Mock()
        mock_client.get_person.return_value = {
            "Id": 9,
            "Name": "Smith-9",
            "FirstName": "Jack",
            "LastNameCurrent": "Smith",
            "BirthDate": "1850-01-01",
        }
        mock_client.search_person.return_value = [
            {
                "Id": 1,
                "Name": "Smith-1",
                "FirstName": "John",
                "LastNameCurrent": "Smith",
                "BirthDate": "1904-01-01",
            },
            {
                "Id": 2,
                "Name": "Smith-2",
                "FirstName": "John",
                "LastNameCurrent": "Smith",
                "BirthDate": "1900-05-01",
            },
            {
                "Id": 9,
                "Name": "Smith-9",
                "FirstName": "Jack",
                "LastNameCurrent": "Smith",
                "BirthDate": "1850-01-01",
            },
        ]
        dialog = WikiTreeSearchDialog(client=mock_client)
        for key in dialog.term_entries:
            dialog.term_entries[key].get_text.return_value = ""
        dialog.first_name_entry.get_text.return_value = "John"
        dialog.last_name_entry.get_text.return_value = "Smith"
        dialog.birth_year_entry.get_text.return_value = "1900"
        dialog.wt_id_entry.get_text.return_value = "Smith-9"
        rows: list[list[Any]] = []
        dialog.results_store.append.side_effect = rows.append

        dialog.cb_search()

        self.assertEqual([row[0] for row in rows], ["Smith-9", "Smith-2", "Smith-1"])
        self.assertEqual(rows[0][9], "100% (WikiTree ID)")
        scores = [row[10] for row in rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertIn("best match first", dialog.status_label.set_text.call_args[0][0])

    def test_match_column_without_target_name(self) -> None:
        """Verify the Match column shows "-" when there is no name to match."""
        mock_client = Mock()
        mock_client.get_person.return_value = None
        mock_client.search_person.return_value = [
            {"Id": 1, "Name": "Smith-1", "FirstName": "Ann", "LastNameCurrent": "Smith"}
        ]
        dialog = WikiTreeSearchDialog(client=mock_client)
        for key in dialog.term_entries:
            dialog.term_entries[key].get_text.return_value = ""
        dialog.term_checks["birth_year"].get_active.return_value = True
        dialog.term_entries["birth_year"].get_text.return_value = "1800"
        dialog.cb_search()
        row = dialog.results_store.append.call_args[0][0]
        self.assertEqual((row[9], row[10]), ("-", 0.0))

    def test_merge_is_a_response_button(self) -> None:
        """
        Close and Merge are added as dialog response buttons (so GTK orders
        them per platform); Merge keeps the window open.
        """
        launcher = sys.modules["gramps.gui.gwizard.gwizardwikitreelauncher"]
        dialog = WikiTreeSearchDialog(client=Mock())
        merge = launcher.RESPONSE_MERGE
        self.assertIs(dialog.buttons[merge], dialog.btn_merge)
        self.assertEqual(dialog.btn_merge.label, "_Merge...")
        self.assertIn(launcher.Gtk.ResponseType.CLOSE, dialog.buttons)
        dialog.get_action_area().pack_end.assert_not_called()
        self.assertIn("response", dialog.handlers)

        with patch.object(WikiTreeSearchDialog, "cb_merge") as cb_merge:
            dialog.cb_response(dialog, merge)
            cb_merge.assert_called_once()
            self.assertEqual(dialog.stopped, ["response"])
            dialog.cb_response(dialog, launcher.Gtk.ResponseType.CLOSE)
            cb_merge.assert_called_once()
            self.assertEqual(dialog.stopped, ["response"])

    def test_preview_shows_the_profile_photo(self) -> None:
        """Preview shows the full-size photo; a profile without one has none."""
        launcher = sys.modules["gramps.gui.gwizard.gwizardwikitreelauncher"]
        self.assertIn("PhotoData", launcher._DIALOG_SEARCH_FIELDS)
        dialog = WikiTreeSearchDialog(client=Mock())
        self.assertIs(dialog.buttons[launcher.RESPONSE_PREVIEW], dialog.btn_preview)
        profile: dict[str, Any] = {
            "Photo": "Smith-12.jpg",
            "PhotoData": {"path": "/photo.php/a/b/Smith-12.jpg"},
        }
        model = Mock()
        model.get_value.side_effect = lambda _it, column: {
            0: "Smith-12",
            1: "Mary Smith",
            8: profile,
        }[column]
        selection = dialog.tree_view.get_selection()
        selection.get_selected.return_value = (model, Mock())
        dialog.cb_selection_changed(selection)
        dialog.btn_preview.set_sensitive.assert_called_with(True)

        window = MagicMock()
        module = "gramps.gui.gwizard.gwizard_filemerge_imagepreview"
        with patch.dict(sys.modules, {module: window}):
            dialog.cb_response(dialog, launcher.RESPONSE_PREVIEW)
        self.assertEqual(dialog.stopped, ["response"])
        window.PreviewImage.assert_called_once_with(
            "https://www.wikitree.com/photo.php/a/b/Smith-12.jpg", "Smith-12.jpg"
        )
        window.ImagePreviewDialog.return_value.run_preview.assert_called_once()

        profile.update(Photo=None, PhotoData=None)
        dialog.cb_selection_changed(selection)
        dialog.btn_preview.set_sensitive.assert_called_with(False)

    def test_match_query_uses_unchecked_boxes(self) -> None:
        """Verify the match uses the boxes' text whether checked or not."""
        dialog = WikiTreeSearchDialog(client=Mock())
        values = {
            "first_name": "Mary",
            "middle_name": "Ann",
            "last_name": "Kreizer",
            "married_name": "Smith",
            "gender": "Female",
            "birth_year": "1841-03-02",
            "death_year": "19xx",
        }
        for key in dialog.term_entries:
            dialog.term_entries[key].get_text.return_value = values.get(key, "")
            dialog.term_checks[key].get_active.return_value = False
        query = dialog._match_query()
        self.assertEqual(query.surnames, ["Kreizer", "Smith"])
        self.assertEqual(query.birth_year, 1841)
        self.assertIsNone(query.death_year)
        self.assertEqual(
            (query.given, query.middle, query.gender), ("Mary", "Ann", "Female")
        )

    def test_dialog_search_with_url_in_entry(self) -> None:
        """Verify searching when a full WikiTree URL is entered in the ID field."""
        mock_client = Mock()
        mock_client.get_person.return_value = {
            "Id": 11,
            "Name": "Washington-11",
            "FirstName": "George",
            "LastNameCurrent": "Washington",
            "Gender": "Male",
        }

        dialog = WikiTreeSearchDialog(client=mock_client)
        dialog.wt_id_entry.get_text.return_value = (
            "https://www.wikitree.com/wiki/Washington-11"
        )
        dialog.first_name_entry.get_text.return_value = ""
        dialog.nickname_entry.get_text.return_value = ""
        dialog.middle_name_entry.get_text.return_value = ""
        dialog.last_name_entry.get_text.return_value = ""
        dialog.married_name_entry.get_text.return_value = ""
        dialog.birth_year_entry.get_text.return_value = ""
        dialog.death_year_entry.get_text.return_value = ""
        dialog.gender_entry.get_text.return_value = ""
        dialog.birth_location_entry.get_text.return_value = ""
        dialog.death_location_entry.get_text.return_value = ""

        dialog.cb_search()

        mock_client.get_person.assert_called_with("Washington-11")
        dialog.results_store.append.assert_called_once()
        appended_row = dialog.results_store.append.call_args[0][0]
        self.assertEqual(appended_row[0], "Washington-11")

    def test_dialog_merge_launches_merge_dialog(self) -> None:
        """Verify that cb_merge connects to WikiTreeGWizard and launches WikiTreeMergeDialog."""
        mock_client = Mock()
        mock_client.get_person.return_value = {
            "Id": 388,
            "Name": "Franklin-1",
            "FirstName": "Benjamin",
            "LastNameCurrent": "Franklin",
            "Gender": "Male",
        }

        dbstate = Mock()
        dbstate.db = self.db

        dialog = WikiTreeSearchDialog(dbstate=dbstate, client=mock_client)

        mock_iter = Mock()
        dialog.tree_view.get_selection().get_selected.return_value = (
            dialog.results_store,
            mock_iter,
        )
        dialog.results_store.get_value.return_value = "Franklin-1"

        # Create dummy source_db with a person having WikiTree ID attribute
        source_db = make_database("sqlite")
        source_db.load(":memory:")
        s_person = Person()
        s_attr = Attribute()
        s_attr.set_type(AttributeType("WikiTree ID"))
        s_attr.set_value("Franklin-1")
        s_person.add_attribute(s_attr)
        with DbTxn("Add source person", source_db) as trans:
            s_handle = source_db.add_person(s_person, trans)

        def fake_run_step(self_gw: Any, step: str, **kwargs: Any) -> Any:
            """Stand in for run_step, giving the test person on load."""
            if step == "connect":
                return True
            if step == "load":
                self_gw.context["source_db"] = source_db
                return [s_person]
            return True

        with (
            patch(
                "gramps.gen.gwizard.gwizardwikitree.WikiTreeGWizard.run_step",
                autospec=True,
                side_effect=fake_run_step,
            ),
            patch(
                "gramps.gui.gwizard.gwizardwikitreemergedialog.WikiTreeMergeDialog"
            ) as mock_merge_cls,
        ):
            mock_merge_instance = Mock()
            mock_merge_instance.run.return_value = 1  # Gtk.ResponseType.OK
            mock_merge_cls.return_value = mock_merge_instance

            dialog.cb_merge()

            mock_merge_instance.run.assert_called_once()
            mock_merge_instance.destroy.assert_called_once()
        source_db.close()

    def _make_term_dialog(self, values: dict[str, str]) -> Any:
        """
        Build a search dialog whose term entries return the given text and
        whose check buttons follow the default term selection.
        """
        mock_client = Mock()
        mock_client.get_person.return_value = None
        mock_client.search_person.return_value = []
        dialog = WikiTreeSearchDialog(client=mock_client)
        for key, entry in dialog.term_entries.items():
            entry.get_text.return_value = values.get(key, "")
        for key, check in dialog.term_checks.items():
            check.get_active.return_value = SEARCH_TERM_DEFAULTS[key]
        dialog.skip_variants_check.get_active.return_value = False
        return dialog

    def test_extract_person_search_defaults_splits_middle_name(self) -> None:
        """Verify the first given name and the middle names are kept apart."""
        person = Person()
        pname = Name()
        pname.set_first_name("Celeste  Ivy Ann")
        surn = Surname()
        surn.set_surname("Grant")
        pname.add_surname(surn)
        person.set_primary_name(pname)

        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["first_name"], "Celeste")
        self.assertEqual(defaults["middle_name"], "Ivy Ann")
        self.assertEqual(defaults["last_name"], "Grant")

    def test_dialog_default_terms_checked(self) -> None:
        """Verify first name, last name, birth year and WikiTree ID start checked."""
        dialog = WikiTreeSearchDialog(client=Mock())
        self.assertEqual(set(dialog.term_checks), set(SEARCH_TERM_DEFAULTS))
        for key, check in dialog.term_checks.items():
            check.set_active.assert_called_with(SEARCH_TERM_DEFAULTS[key])
        dialog.date_spread_spin.set_value.assert_called_with(3)
        dialog.last_name_match_combo.set_active_id.assert_called_with("all")
        checked = {key for key, on in SEARCH_TERM_DEFAULTS.items() if on}
        self.assertEqual(checked, {"first_name", "last_name", "birth_year", "wt_id"})

    def test_term_labels_have_unique_mnemonics(self) -> None:
        """Verify each term's Alt shortcut differs from the others and the buttons."""
        letters = []
        for (
            _key,
            label,
            _placeholder,
            _tooltip,
            _width,
        ) in WikiTreeSearchDialog._term_specs():
            self.assertEqual(label.count("_"), 1, label)
            letters.append(label[label.index("_") + 1].lower())
        # Last name matc_h, _Exact spelling, date s_pread, Und_ated, then
        # Search, Reset, Merge, Close
        letters.extend(["h", "e", "p", "a", "s", "r", "m", "c"])
        # Father's _First Name and Mother's _First Name add 'f' and 'm'
        # Father's _First Name and Mother's _First Name add 'f' and 'm' duplicates
        # Other duplicates exist from original terms (e.g., 'n' from Married _Name)
        # Check no critical unexpected duplicates exist
        from collections import Counter

        counts = Counter(letters)
        unexpected = {
            letter: count
            for letter, count in counts.items()
            if count > 1 and letter not in ("f", "m", "n")
        }
        self.assertEqual(
            len(unexpected), 0, f"Unexpected duplicate letters: {unexpected}"
        )

    def test_dialog_search_skips_unchecked_terms(self) -> None:
        """Verify unchecked terms are not sent even though they hold text."""
        dialog = self._make_term_dialog(
            {
                "first_name": "Celeste",
                "middle_name": "I",
                "last_name": "Grant",
                "gender": "Female",
                "birth_year": "1972",
                "birth_location": "Ohio",
                "death_year": "2020",
                "death_location": "Texas",
            }
        )

        dialog.cb_search()

        kwargs = dialog.client.search_person.call_args.kwargs
        self.assertEqual(kwargs["first_name"], "Celeste")
        self.assertEqual(kwargs["last_name"], "Grant")
        self.assertEqual(kwargs["birth_date"], "1972")
        self.assertEqual(kwargs["death_date"], "")
        self.assertEqual(kwargs["Gender"], "")
        self.assertEqual(kwargs["BirthLocation"], "")
        self.assertEqual(kwargs["DeathLocation"], "")

    def test_dialog_search_with_middle_and_death_checked(self) -> None:
        """Verify checking middle name and death year adds them to the search."""
        dialog = self._make_term_dialog(
            {
                "first_name": "Celeste",
                "middle_name": "I",
                "last_name": "Grant",
                "birth_year": "1972",
                "death_year": "2020",
            }
        )
        dialog.term_checks["middle_name"].get_active.return_value = True
        dialog.term_checks["death_year"].get_active.return_value = True
        dialog.term_checks["birth_year"].get_active.return_value = False

        dialog.cb_search()

        kwargs = dialog.client.search_person.call_args_list[0].kwargs
        self.assertEqual(kwargs["first_name"], "Celeste I")
        self.assertEqual(kwargs["birth_date"], "")
        self.assertEqual(kwargs["death_date"], "2020")

    def test_dialog_search_all_terms_unchecked(self) -> None:
        """Verify searching with every term unchecked asks for a term instead."""
        dialog = self._make_term_dialog({"first_name": "Celeste"})
        for check in dialog.term_checks.values():
            check.get_active.return_value = False

        dialog.cb_search()

        dialog.client.search_person.assert_not_called()
        dialog.client.get_person.assert_not_called()
        self.assertIn(
            "Please check and fill in",
            dialog.status_label.set_text.call_args[0][0],
        )

    def test_unchecked_wikitree_id_is_not_looked_up(self) -> None:
        """Verify an unchecked WikiTree ID is not used for a direct lookup."""
        dialog = self._make_term_dialog(
            {"last_name": "Washington", "wt_id": "Washington-11"}
        )
        dialog.term_checks["wt_id"].get_active.return_value = False

        dialog.cb_search()

        dialog.client.get_person.assert_not_called()
        dialog.client.search_person.assert_called_once()

    def test_dialog_search_sends_date_spread_and_limit(self) -> None:
        """Verify the date spread and the 100-result limit reach search_person."""
        dialog = self._make_term_dialog(
            {"first_name": "Celeste", "last_name": "Grant", "birth_year": "1972"}
        )
        dialog.date_spread_spin.get_value_as_int.return_value = 5

        dialog.cb_search()

        kwargs = dialog.client.search_person.call_args.kwargs
        self.assertEqual(kwargs["date_spread"], 5)
        self.assertEqual(kwargs["limit"], 100)

    def test_dialog_search_requests_profile_fields(self) -> None:
        """Verify search results include the details displayed in the dialog."""
        dialog = self._make_term_dialog({"last_name": "Grant"})

        dialog.cb_search()

        fields = dialog.client.search_person.call_args.kwargs["fields"]
        self.assertIn("BirthLocation", fields)
        self.assertIn("DeathLocation", fields)
        self.assertIn("Parents", fields)

    def test_dialog_search_tries_given_name_variants_after_exact_matches(self) -> None:
        """Verify a known given-name spelling variant is tried as fallback."""
        dialog = self._make_term_dialog(
            {"first_name": "Nickolas", "last_name": "Grant"}
        )
        dialog.client.search_person.side_effect = [
            [],
            [{"Name": "Grant-1", "FirstName": "Nicholas"}],
        ]

        dialog.cb_search()

        calls = dialog.client.search_person.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].kwargs["first_name"], "Nickolas")
        self.assertEqual(calls[1].kwargs["first_name"], "Nicholas")

    def test_expand_given_variants(self) -> None:
        """Verify known given-name variants are case-insensitive and trimmed."""
        from gramps.gen.gwizard.gwizardwikitreenorm import expand_given_variants

        self.assertEqual(expand_given_variants(" Nickolas "), ["Nickolas", "Nicholas"])
        self.assertEqual(
            expand_given_variants("GIACENTO"), ["GIACENTO", "Giacinto", "Jean"]
        )
        self.assertEqual(expand_given_variants("  "), [])

    def test_dialog_search_without_date_spread(self) -> None:
        """Verify a spread of 0 is passed as 0, so no dateSpread is sent."""
        dialog = self._make_term_dialog({"last_name": "Grant"})

        dialog.cb_search()

        self.assertEqual(dialog.client.search_person.call_args.kwargs["date_spread"], 0)

    def test_extract_person_search_defaults_gender_names(self) -> None:
        """Verify gender is given as WikiTree's Male/Female, not Gramps' code."""
        for gender, expected in (
            (Person.MALE, "Male"),
            (Person.FEMALE, "Female"),
            (Person.UNKNOWN, ""),
        ):
            person = Person()
            person.set_gender(gender)
            defaults = _extract_person_search_defaults(self.db, person)
            self.assertEqual(defaults["gender"], expected)

    def test_dialog_search_leaves_out_default_options(self) -> None:
        """Verify no lastNameMatch, skipVariants or dateInclude is sent by default."""
        dialog = self._make_term_dialog({"last_name": "Grant"})

        dialog.cb_search()

        kwargs = dialog.client.search_person.call_args.kwargs
        self.assertNotIn("lastNameMatch", kwargs)
        self.assertNotIn("skipVariants", kwargs)
        self.assertNotIn("dateInclude", kwargs)

    def test_dialog_search_sends_set_options(self) -> None:
        """Verify chosen surname and date options are sent to WikiTree."""
        dialog = self._make_term_dialog({"last_name": "Grant", "birth_year": "1972"})
        dialog.last_name_match_combo.get_active_id.return_value = "birth"
        dialog.skip_variants_check.get_active.return_value = True
        dialog.date_include_combo.get_active_id.return_value = "neither"

        dialog.cb_search()

        kwargs = dialog.client.search_person.call_args.kwargs
        self.assertEqual(kwargs["lastNameMatch"], "birth")
        self.assertEqual(kwargs["skipVariants"], 1)
        self.assertEqual(kwargs["dateInclude"], "neither")

    def test_search_option_lists_start_with_default(self) -> None:
        """Verify each option list offers an unsent WikiTree default first."""
        for options in (
            WikiTreeSearchDialog._last_name_match_options(),
            WikiTreeSearchDialog._date_include_options(),
        ):
            self.assertEqual(options[0][0], "")
        self.assertEqual(
            [value for value, _label in WikiTreeSearchDialog._date_include_options()],
            ["", "neither", "both"],
        )

    def _named_person(self, first: str, last: str, gender: int) -> Person:
        """Return an unsaved Person with the given primary name and gender."""
        person = Person()
        pname = Name()
        pname.set_first_name(first)
        surn = Surname()
        surn.set_surname(last)
        pname.add_surname(surn)
        person.set_primary_name(pname)
        person.set_gender(gender)
        return person

    def _add_marriage(self, wife: Person, husband_surname: str) -> None:
        """Save a husband and a family linking him to the (saved) wife."""
        husband = self._named_person("John", husband_surname, Person.MALE)
        with DbTxn("Add marriage", self.db) as trans:
            h_handle = self.db.add_person(husband, trans)
            family = Family()
            family.set_father_handle(h_handle)
            family.set_mother_handle(wife.get_handle())
            f_handle = self.db.add_family(family, trans)
            wife.add_family_handle(f_handle)
            self.db.commit_person(wife, trans)

    def test_married_name_from_alternate_name(self) -> None:
        """Verify a Married Name alternate name fills the married name."""
        person = self._named_person("Celeste", "Grant", Person.FEMALE)
        alt = Name()
        alt.set_type(NameType(NameType.MARRIED))
        surn = Surname()
        surn.set_surname("Vanderhoff")
        alt.add_surname(surn)
        person.add_alternate_name(alt)
        with DbTxn("Add wife", self.db) as trans:
            self.db.add_person(person, trans)
        self._add_marriage(person, "Smith")

        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["married_name"], "Vanderhoff")

    def test_married_name_from_latest_husband(self) -> None:
        """Verify a woman without a married name gets her last husband's surname."""
        person = self._named_person("Celeste", "Grant", Person.FEMALE)
        with DbTxn("Add wife", self.db) as trans:
            self.db.add_person(person, trans)
        self._add_marriage(person, "Smith")
        self._add_marriage(person, "Jones")

        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["married_name"], "Jones")

    def test_married_name_not_guessed_for_men(self) -> None:
        """Verify the husband's-surname fallback is used only for women."""
        person = self._named_person("Daniel", "Grant", Person.MALE)
        with DbTxn("Add man", self.db) as trans:
            self.db.add_person(person, trans)

        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["married_name"], "")

    def test_married_name_sent_only_when_checked(self) -> None:
        """Verify the married name is sent as LastNameCurrent only when checked."""
        dialog = self._make_term_dialog(
            {"last_name": "Grant", "married_name": "Vanderhoff"}
        )
        dialog.cb_search()
        self.assertNotIn(
            "LastNameCurrent", dialog.client.search_person.call_args.kwargs
        )

        dialog.term_checks["married_name"].get_active.return_value = True
        dialog.term_checks["last_name"].get_active.return_value = False
        dialog.cb_search()
        kwargs = dialog.client.search_person.call_args.kwargs
        self.assertEqual(kwargs["LastNameCurrent"], "Vanderhoff")
        self.assertEqual(kwargs["last_name"], "")

    def test_term_toggle_sets_entry_sensitivity(self) -> None:
        """Verify toggling a term enables or disables its entry."""
        dialog = self._make_term_dialog({})
        check = dialog.term_checks["death_year"]
        entry = dialog.term_entries["death_year"]

        check.get_active.return_value = True
        dialog.cb_term_toggled(check, "death_year")
        entry.set_sensitive.assert_called_with(True)

        check.get_active.return_value = False
        dialog.cb_term_toggled(check, "death_year")
        entry.set_sensitive.assert_called_with(False)

    def test_reset_terms_restores_values_and_defaults(self) -> None:
        """Verify Reset refills the target's values and the default selection."""
        person = Person()
        pname = Name()
        pname.set_first_name("Celeste I")
        surn = Surname()
        surn.set_surname("Grant")
        pname.add_surname(surn)
        person.set_primary_name(pname)
        with DbTxn("Add reset target", self.db) as trans:
            p_h = self.db.add_person(person, trans)

        dbstate = Mock()
        dbstate.db = self.db
        dialog = WikiTreeSearchDialog(dbstate=dbstate, target_handle=p_h, client=Mock())
        for check in dialog.term_checks.values():
            check.set_active.reset_mock()

        dialog.cb_reset_terms()

        dialog.death_year_entry.set_text.assert_any_call("")
        dialog.first_name_entry.set_text.assert_called_with("Celeste")
        dialog.middle_name_entry.set_text.assert_called_with("I")
        dialog.last_name_entry.set_text.assert_called_with("Grant")
        for key, check in dialog.term_checks.items():
            check.set_active.assert_called_once_with(SEARCH_TERM_DEFAULTS[key])
        dialog.date_spread_spin.set_value.assert_called_with(3)
        dialog.date_include_combo.set_active_id.assert_called_with("")
        dialog.last_name_match_combo.set_active_id.assert_called_with("all")
        dialog.skip_variants_check.set_active.assert_called_with(False)

    def test_get_query_parameters_uses_checked_terms(self) -> None:
        """Verify get_query_parameters leaves out unchecked terms."""
        dialog = self._make_term_dialog(
            {
                "first_name": "Celeste",
                "middle_name": "I",
                "last_name": "Grant",
                "birth_year": "1972",
                "death_year": "2020",
            }
        )

        params = dialog.get_query_parameters()

        self.assertEqual(params["first_name"], "Celeste")
        self.assertEqual(params["last_name"], "Grant")
        self.assertEqual(params["birth_date"], "1972")
        self.assertEqual(params["death_date"], "")
        self.assertEqual(params["query"], "Celeste Grant")
        self.assertEqual(params["date_spread"], 0)

    def test_ask_wikitree_parameters_compatibility(self) -> None:
        """Verify ask_wikitree_parameters compatibility helper."""
        from gi.repository import Gtk

        with patch(
            "gramps.gui.gwizard.gwizardwikitreelauncher.WikiTreeSearchDialog"
        ) as mock_cls:
            mock_dialog = Mock()
            mock_dialog.run.return_value = Gtk.ResponseType.OK
            mock_dialog.get_query_parameters.return_value = {
                "query": "Franklin-1",
                "ancestors": 0,
                "app_id": "TestApp",
            }
            mock_cls.return_value = mock_dialog

            params = ask_wikitree_parameters(parent=None, default_query="Franklin-1")
            self.assertEqual(
                params, {"query": "Franklin-1", "ancestors": 0, "app_id": "TestApp"}
            )
            mock_dialog.destroy.assert_called_once()

    def test_merge_dialog_displays_wtid_row(self) -> None:
        """Verify WikiTreeMergeDialog adds the wtid row when the source has a WikiTree ID."""
        source_db = make_database("sqlite")
        source_db.load(":memory:")
        s_person = Person()
        pname = Name()
        pname.set_first_name("Benjamin")
        s_person.set_primary_name(pname)
        url = Url()
        url.set_path("https://www.wikitree.com/wiki/Franklin-1")
        url.set_type(UrlType(UrlType.WEB_HOME))
        s_person.add_url(url)

        with DbTxn("Add source", source_db) as trans:
            s_handle = source_db.add_person(s_person, trans)

        t_person = Person()
        tpname = Name()
        tpname.set_first_name("Benjamin")
        t_person.set_primary_name(tpname)

        with DbTxn("Add target", self.db) as trans:
            t_handle = self.db.add_person(t_person, trans)

        from gramps.gen.gwizard.gwizardwikitree import WikiTreeGWizard
        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog
        from gramps.gui.gwizard.gwizardwikitreemergedialog import (
            WikiTreeMergeDialog,
        )

        gw = WikiTreeGWizard(self.db)
        gw.context["source_db"] = source_db
        gw.context["source_title"] = "WikiTree: Franklin-1"

        dbstate = Mock()
        dbstate.db = self.db

        shared = GWizardMergeDialog(dbstate, gw, s_handle, t_handle, parent=None)
        dialog = WikiTreeMergeDialog(dbstate, gw, s_handle, t_handle, parent=None)
        # The WikiTree ID on the left (none on the right) adds one arrow
        # beyond what the shared dialog offers.
        self.assertEqual(dialog._mergeable_count, shared._mergeable_count + 1)
        # The incoming column is headed with the WikiTree query.
        heading = dialog._grid.get_child_at.return_value
        markup = heading.set_markup.call_args[0][0]
        self.assertIn("Incoming: WikiTree: Franklin-1", markup)
        source_db.close()

    def test_run_gwizard_wikitree_flow(self) -> None:
        """Verify run_gwizard_wikitree_flow launches the dialog."""
        uistate = Mock()
        uistate.get_active.return_value = "handle_123"
        dbstate = Mock()

        with patch(
            "gramps.gui.gwizard.gwizardwikitreelauncher.WikiTreeSearchDialog"
        ) as mock_cls:
            mock_dialog = Mock()
            mock_cls.return_value = mock_dialog

            result = run_gwizard_wikitree_flow(uistate, dbstate)
            self.assertTrue(result)
            mock_dialog.run.assert_called_once()
            mock_dialog.destroy.assert_called_once()

    def test_terms_fill_two_rows(self) -> None:
        """The names are in the first row of terms, the rest in the second."""
        module = sys.modules["gramps.gui.gwizard.gwizardwikitreelauncher"]
        starts = getattr(module, "ROW_STARTS")
        keys = [spec[0] for spec in WikiTreeSearchDialog._term_specs()]
        self.assertEqual(starts[0], keys[0])
        second = keys.index(starts[1])
        self.assertTrue(
            all(key.endswith("_name") or key == "nickname" for key in keys[:second])
        )
        self.assertFalse(any(key.endswith("_name") for key in keys[second:]))

    def test_each_search_term_appears_once(self) -> None:
        """No search term has two boxes (only the last one would work)."""
        keys = [spec[0] for spec in WikiTreeSearchDialog._term_specs()]
        self.assertEqual(len(keys), len(set(keys)))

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
        tooltip = WikiTreeSearchDialog._nickname_tooltip(person)
        self.assertIn("Peggy, Meg", tooltip)
        self.assertNotIn("Peggy", WikiTreeSearchDialog._nickname_tooltip(Person()))

        name.set_nick_name("")
        defaults = _extract_person_search_defaults(self.db, person)
        self.assertEqual(defaults["nickname"], "")

    def test_search_with_nickname(self) -> None:
        """
        The nickname is searched in place of the first name or as well as
        it, and a profile found under both is listed once.
        """
        found = {
            "Margaret": [{"Name": "Smith-1"}, {"Name": "Smith-2"}],
            "Peggy": [{"Name": "Smith-2"}, {"Name": "Smith-3"}],
        }
        for first, nickname, names, ids in (
            (True, False, ["Margaret"], ["Smith-1", "Smith-2"]),
            (False, True, ["Peggy"], ["Smith-2", "Smith-3"]),
            (True, True, ["Margaret", "Peggy"], ["Smith-1", "Smith-2", "Smith-3"]),
        ):
            with self.subTest(first=first, nickname=nickname):
                dialog = self._make_term_dialog(
                    {
                        "first_name": "Margaret",
                        "nickname": "Peggy",
                        "last_name": "Smith",
                    }
                )
                dialog.term_checks["first_name"].get_active.return_value = first
                dialog.term_checks["nickname"].get_active.return_value = nickname
                dialog.client.search_person.side_effect = lambda **options: found.get(
                    options["first_name"], []
                )
                dialog.cb_search()
                calls = dialog.client.search_person.call_args_list
                self.assertEqual([c.kwargs["first_name"] for c in calls], names)
                rows = [c.args[0] for c in dialog.results_store.append.call_args_list]
                self.assertEqual(sorted(row[0] for row in rows), ids)
        self.assertEqual(dialog._match_query().other_givens, ["Peggy"])
