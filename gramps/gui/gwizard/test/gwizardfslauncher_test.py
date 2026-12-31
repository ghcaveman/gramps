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
Unit tests for the GWizard FamilySearch launcher and search dialog.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import shutil
import sys
import tempfile
import types
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Test environment setup
#
# -------------------------------------------------------------------------
ROOT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)


def _ensure_test_resources() -> str:
    """Return a Gramps resource folder for the tests, making one if needed."""
    resource_path = os.environ.get("GRAMPS_RESOURCES")
    if resource_path and os.path.exists(
        os.path.join(resource_path, "gramps", "authors.xml")
    ):
        return resource_path

    build_share = os.path.join(ROOT_DIR, "build", "share")
    if os.path.exists(os.path.join(build_share, "gramps", "authors.xml")):
        return build_share

    resource_path = tempfile.mkdtemp(prefix="gramps-resources-")
    os.makedirs(os.path.join(resource_path, "gramps", "images"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "doc", "gramps"), exist_ok=True)
    os.makedirs(os.path.join(resource_path, "locale"), exist_ok=True)

    shutil.copyfile(
        os.path.join(ROOT_DIR, "data", "authors.xml"),
        os.path.join(resource_path, "gramps", "authors.xml"),
    )
    return resource_path


os.environ["GRAMPS_RESOURCES"] = _ensure_test_resources()
os.environ["HOME"] = os.environ.get("HOME") or tempfile.mkdtemp(prefix="gramps-home-")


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
        self.destroyed = False
        self.stopped_signal: str | None = None

    def connect(self, signal: str, handler: Any) -> None:
        """Record the handler for a signal."""
        self.handlers[signal] = handler

    def stop_emission_by_name(self, signal: str) -> None:
        """Record a stopped signal."""
        self.stopped_signal = signal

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

    def add_button(self, text: str, response: int) -> Any:
        """Add a fake button for this response."""
        button = MagicMock()
        button.label = text
        button.get_style_context.return_value = MagicMock()
        self.buttons[response] = button
        return button

    def show_all(self) -> None:
        """Do nothing; the fake dialog is never shown."""
        pass

    def run(self) -> int:
        """Return the first custom response."""
        return 1

    def destroy(self) -> None:
        """Record that the dialog was destroyed."""
        self.destroyed = True


def _gtk_stub_modules() -> dict[str, Any]:
    """Return stand-in modules for GTK and the Gramps GUI."""
    gi = MagicMock()
    gi_repo = MagicMock()

    glib = MagicMock()
    glib.markup_escape_text = lambda s: str(s)

    gtk = MagicMock()
    gtk.Dialog = DummyDialog

    def _check_button(*_args: Any, **_kwargs: Any) -> Any:
        """Return a fake check button that remembers its state."""
        button = MagicMock()
        active = {"value": False}
        button.get_active.side_effect = lambda: active["value"]
        button.set_active.side_effect = lambda value: active.__setitem__("value", value)
        return button

    gtk.Entry.side_effect = lambda *a, **k: MagicMock(**{"get_text.return_value": ""})
    gtk.Label.side_effect = lambda *a, **k: MagicMock()
    gtk.Button.side_effect = lambda *a, **k: MagicMock(
        get_style_context=lambda: MagicMock()
    )
    gtk.CheckButton.side_effect = _check_button
    gtk.Box.side_effect = lambda *a, **k: MagicMock()
    gtk.Grid.side_effect = lambda *a, **k: MagicMock()
    gtk.TreeView.side_effect = lambda *a, **k: MagicMock()
    gtk.ScrolledWindow.side_effect = lambda *a, **k: MagicMock()
    gtk.ListStore.side_effect = lambda *a, **k: MagicMock()
    gtk.CellRendererText.side_effect = lambda *a, **k: MagicMock()
    gtk.TreeViewColumn.side_effect = lambda *a, **k: MagicMock()
    gtk.ResponseType.OK = 1
    gtk.ResponseType.CANCEL = 2
    gtk.ResponseType.CLOSE = 3
    gtk.ResponseType.APPLY = 5
    gtk.SelectionMode.SINGLE = 1
    gtk.PolicyType.AUTOMATIC = 1
    gtk.Orientation.HORIZONTAL = 0
    gtk.Orientation.VERTICAL = 1
    gtk.events_pending.return_value = False

    gi.repository = gi_repo
    gi_repo.GLib = glib
    gi_repo.Gtk = gtk
    return {
        "gi": gi,
        "gi.repository": gi_repo,
        "gi.repository.GLib": glib,
        "gi.repository.Gtk": gtk,
        # gramps.gui.fs.manager imports grampsgui, whose pygobject check
        # fails against these stubs and calls sys.exit(), ending the whole
        # test run. Marking it unavailable sends manager down its existing
        # no-GUI path instead.
        "gramps.gui.grampsgui": None,
    }


def _uses_gtk(name: str) -> bool:
    """Return True if the module needs GTK and must be stubbed."""
    if ".test." in name or name.endswith(".test"):
        return False
    return (
        name in ("gi", "gramps.gui")
        or name.startswith("gi.")
        or name.startswith("gramps.gui.")
    )


_SAVED_MODULES: dict[str, Any] = {}

# How the names of the search terms for relatives start.
RELATIVES = ("father", "mother", "spouse")

_extract_person_search_defaults: Any = None
FamilySearchSearchDialog: Any = None
merge_familysearch_person: Any = None
run_gwizard_familysearch_flow: Any = None
FamilySearchMergeDialog: Any = None


def setUpModule() -> None:
    """Import the launcher under the GTK stand-ins."""
    global _extract_person_search_defaults, FamilySearchSearchDialog
    global merge_familysearch_person, run_gwizard_familysearch_flow
    global FamilySearchMergeDialog

    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [name for name in sys.modules if _uses_gtk(name)]:
        del sys.modules[name]
    sys.modules.update(_gtk_stub_modules())

    import gramps.gui.gwizard.gwizardfslauncher as launcher
    import gramps.gui.gwizard.gwizardfsmergedialog as mergedialog

    _extract_person_search_defaults = launcher._extract_person_search_defaults
    FamilySearchSearchDialog = launcher.FamilySearchSearchDialog
    merge_familysearch_person = launcher.merge_familysearch_person
    run_gwizard_familysearch_flow = launcher.run_gwizard_familysearch_flow
    FamilySearchMergeDialog = mergedialog.FamilySearchMergeDialog


def tearDownModule() -> None:
    """Put back the modules the stand-ins replaced."""
    for name in [name for name in sys.modules if _uses_gtk(name)]:
        del sys.modules[name]
    sys.modules.update(_SAVED_MODULES)


# ------------------------------------------------------------
#
# TestFamilySearchLauncher
#
# ------------------------------------------------------------
class TestFamilySearchLauncher(unittest.TestCase):
    """
    Tests for person search defaults, search dialog, and merge launcher.
    """

    def test_extract_person_search_defaults_empty(self) -> None:
        """Check no person gives empty search terms."""
        defaults = _extract_person_search_defaults(None, None)
        self.assertEqual(defaults["first_name"], "")
        self.assertEqual(defaults["last_name"], "")
        self.assertEqual(defaults["fs_id"], "")

    def test_extract_person_search_defaults_populated(self) -> None:
        """Check the search terms are filled in from the person."""
        from gramps.gen.lib import Attribute, Event, EventRef, EventType, Name, Person

        p = Person()
        name = Name()
        name.set_first_name("Abraham")
        name.get_primary_surname().set_surname("Lincoln")
        p.set_primary_name(name)

        attr = Attribute()
        attr.set_type("_FSFTID")
        attr.set_value("ABRA-LNC")
        p.add_attribute(attr)

        mock_db = MagicMock()
        defaults = _extract_person_search_defaults(mock_db, p)
        self.assertEqual(defaults["first_name"], "Abraham")
        self.assertEqual(defaults["last_name"], "Lincoln")
        self.assertEqual(defaults["fs_id"], "ABRA-LNC")

    def test_search_dialog_init_and_search(self) -> None:
        """Check the search window lists the results."""
        mock_client = MagicMock()
        mock_client.search_person.return_value = [
            {"fsid": "ABRA-LNC", "name": "Abraham Lincoln", "life": "1809-1865"}
        ]

        dlg = FamilySearchSearchDialog(
            uistate=MagicMock(),
            dbstate=MagicMock(),
            target_handle="dummy_handle",
            client=mock_client,
        )
        self.assertIsNotNone(dlg)

        # Trigger search
        dlg.fs_id_entry.get_text.return_value = "ABRA-LNC"
        dlg.cb_search()
        self.assertIn("1", dlg.status_label.set_text.call_args[0][0])

    def test_search_by_id_shows_profile_and_keeps_dialog_open(self) -> None:
        """Check a search by ID shows the profile and keeps the window open."""
        mock_client = MagicMock()
        mock_client.search_person.return_value = [
            {"fsid": "ABRA-LNC", "name": "Abraham Lincoln", "life": "1809-1865"}
        ]
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = "ABRA-LNC"

        dlg.cb_search()

        mock_client.search_person.assert_called_once_with(query="ABRA-LNC")
        dlg.store.append.assert_called_once_with(
            [
                "ABRA-LNC",
                "Abraham Lincoln",
                "",
                "",
                "",
                "",
                "",
                "100% (FamilySearch ID)",
                101.0,
                "",
                "",
                "",
            ]
        )
        # The search adds no buttons to the action bar.
        self.assertEqual(
            [button.label for button in dlg.buttons.values()],
            ["_Close", "Compare / _Merge...", "Save as _CSV..."],
        )
        dlg.merge_button.set_sensitive.assert_any_call(False)

    def test_search_by_name_still_runs_with_prefilled_id(self) -> None:
        """Check a name search still runs when an ID is filled in."""
        mock_client = MagicMock()
        mock_client.search_person.side_effect = [
            [{"fsid": "WALT-SCH", "name": "Walter Schmidt", "life": "1900-1980"}],
            [{"fsid": "ABRA-LNC", "name": "Abraham Lincoln", "life": "1809-1865"}],
        ]
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = "ABRA-LNC"
        dlg.given_name_entry.get_text.return_value = "Walter"
        dlg.surname_entry.get_text.return_value = "Schmidt"
        dlg.birth_year_entry.get_text.return_value = "1900"

        dlg.cb_search()

        self.assertEqual(mock_client.search_person.call_count, 2)
        mock_client.search_person.assert_any_call(
            first_name="Walter",
            last_name="Schmidt",
            birth_date="1900",
            death_date="",
            gender="",
            birth_place="",
            death_place="",
            limit=25,
        )
        mock_client.search_person.assert_any_call(query="ABRA-LNC")
        rows = [call.args[0] for call in dlg.store.append.call_args_list]
        # The profile looked up by ID comes first, then the name results.
        self.assertEqual([row[0] for row in rows], ["ABRA-LNC", "WALT-SCH"])
        self.assertEqual(rows[0][7:9], ["100% (FamilySearch ID)", 101.0])
        self.assertEqual(
            rows[1][:7], ["WALT-SCH", "Walter Schmidt", "", "", "", "", ""]
        )

    def _henry_dialog(self, client: Any) -> Any:
        """Return a search dialog filled in for a Walter Schmidt born 1890."""
        dlg = FamilySearchSearchDialog(client=client)
        dlg.fs_id_entry.get_text.return_value = "WSCH-890"
        dlg.given_name_entry.get_text.return_value = "Walter"
        dlg.surname_entry.get_text.return_value = "Schmidt"
        dlg.birth_year_entry.get_text.return_value = "1890"
        dlg.term_entries["gender"].get_text.return_value = "Male"
        return dlg

    def test_results_are_listed_best_match_first(self) -> None:
        """Check results are listed best match first."""
        mock_client = MagicMock()
        mock_client.search_person.side_effect = [
            [
                {
                    "fsid": "AAAA-001",
                    "name": "Walter Schmidt",
                    "gender": "Female",
                    "birth_date": "11 March 1890",
                },
                {
                    "fsid": "AAAA-002",
                    "name": "Walter Schmidt",
                    "gender": "Male",
                    "birth_date": "1894",
                },
                {
                    "fsid": "AAAA-003",
                    "name": "Walter Schmidt",
                    "gender": "Male",
                    "birth_date": "2 May 1890",
                },
                {
                    "fsid": "AAAA-004",
                    "name": "Martin Walter Schmidt",
                    "gender": "Male",
                    "birth_date": "1890",
                },
            ],
            [
                {
                    "fsid": "WSCH-890",
                    "name": "Walter Schmidt",
                    "gender": "Male",
                    "life": "1890-1966",
                }
            ],
        ]
        dlg = self._henry_dialog(mock_client)

        dlg.cb_search()

        rows = [call.args[0] for call in dlg.store.append.call_args_list]
        self.assertEqual(
            [row[0] for row in rows],
            ["WSCH-890", "AAAA-003", "AAAA-004", "AAAA-002", "AAAA-001"],
        )
        self.assertEqual(rows[0][7], "100% (FamilySearch ID)")
        self.assertEqual(rows[1][7:9], ["100%", 100.0])
        scores = [row[8] for row in rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertIn("best match first", dlg.status_label.set_text.call_args[0][0])

    def test_id_profile_found_by_name_is_still_first(self) -> None:
        """Check the ID's profile stays first when the name search finds it too."""
        mock_client = MagicMock()
        mock_client.search_person.side_effect = [
            [
                {"fsid": "AAAA-003", "name": "Walter Schmidt", "birth_date": "1890"},
                {"fsid": "WSCH-890", "name": "Hank Smith", "birth_date": "1850"},
            ],
            [{"fsid": "WSCH-890", "name": "Hank Smith", "birth_date": "1850"}],
        ]
        dlg = self._henry_dialog(mock_client)

        dlg.cb_search()

        rows = [call.args[0] for call in dlg.store.append.call_args_list]
        self.assertEqual([row[0] for row in rows], ["WSCH-890", "AAAA-003"])
        self.assertEqual(rows[0][7], "100% (FamilySearch ID)")

    def test_match_column_sorts_by_score(self) -> None:
        """Check the Match column sorts by score."""
        from gi.repository import Gtk

        Gtk.TreeViewColumn.reset_mock()
        dlg = FamilySearchSearchDialog(client=MagicMock())
        titles = [call.args[0] for call in Gtk.TreeViewColumn.call_args_list]
        self.assertEqual(titles[2], "Match")
        columns = [call.args[0] for call in dlg.tree_view.append_column.call_args_list]
        columns[2].set_sort_column_id.assert_called_once_with(8)

    def test_relatives_are_searched_and_shown(self) -> None:
        """Check checked relatives are sent, and break a tie between namesakes."""
        client = MagicMock()
        client.search_person.return_value = [
            {
                "fsid": "TEST-" + code,
                "name": "Walter Schmidt",
                "birth_date": "1890",
                "parents": [
                    {"name": father + " Schmidt", "given": father, "gender": "male"}
                ],
                "spouses": [{"name": "Ann Jones", "given": "Ann", "gender": "female"}],
            }
            for code, father in (("BAD", "Edward"), ("GOOD", "Peter"))
        ]
        dlg = self._henry_dialog(client)
        dlg.fs_id_entry.get_text.return_value = ""
        dlg.term_entries["father_given"].get_text.return_value = "Peter"
        dlg.term_entries["mother_given"].get_text.return_value = "Mary"
        dlg.term_checks["mother_given"].set_active(False)

        dlg.cb_search()

        sent = client.search_person.call_args.kwargs["relatives"]
        self.assertEqual(sent["father_given"], "Peter")
        self.assertEqual(sent["mother_given"], "")
        rows = [call.args[0] for call in dlg.store.append.call_args_list]
        self.assertEqual([row[0] for row in rows], ["TEST-GOOD", "TEST-BAD"])
        self.assertEqual(rows[0][9:11], ["Peter Schmidt", "Ann Jones"])
        self.assertEqual(rows[0][8], 100.0)

    def test_relatives_filled_in_from_the_tree(self) -> None:
        """Check the parents and spouse are read, and placeholders left out."""
        from gramps.gen.lib import Family, Person

        def person(given: str, surname: str) -> Person:
            """Return a person with this name."""
            found = Person()
            found.set_handle(given)
            found.get_primary_name().set_first_name(given)
            found.get_primary_name().get_primary_surname().set_surname(surname)
            return found

        def family(handle: str, father: str, mother: str) -> Family:
            """Return a family of these two."""
            found = Family()
            found.set_handle(handle)
            found.set_father_handle(father)
            found.set_mother_handle(mother)
            return found

        john = person("John", "Smith")
        john.add_parent_family_handle("parents")
        john.add_family_handle("marriage")
        people = {
            "John": john,
            "Peter": person("Peter", "Smith"),
            "Unknown": person("Unknown", "Unknown"),
            "Mary": person("Mary", "Jones"),
        }
        families = {
            "parents": family("parents", "Peter", "Unknown"),
            "marriage": family("marriage", "John", "Mary"),
        }
        db = MagicMock()
        db.get_person_from_handle.side_effect = people.get
        db.get_family_from_handle.side_effect = families.get
        defaults = _extract_person_search_defaults(db, john)
        self.assertEqual(
            {key: defaults[key] for key in defaults if key[:6] in RELATIVES},
            {
                "father_given": "Peter",
                "father_surname": "Smith",
                "mother_given": "",
                "mother_surname": "",
                "spouse_given": "Mary",
                "spouse_surname": "Jones",
            },
        )

    def test_gender_is_searched_by_default(self) -> None:
        """Check gender is a search term by default."""
        dlg = FamilySearchSearchDialog(client=MagicMock())
        self.assertTrue(dlg.term_checks["gender"].get_active())

    def test_middle_name_is_included_only_when_checked(self) -> None:
        """Check the middle name is searched only when checked."""
        mock_client = MagicMock()
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = ""
        dlg.given_name_entry.get_text.return_value = "Walter"
        dlg.middle_name_entry.get_text.return_value = "James"
        dlg.surname_entry.get_text.return_value = "Schmidt"
        dlg.birth_year_entry.get_text.return_value = ""

        dlg.cb_search()

        mock_client.search_person.assert_called_once_with(
            first_name="Walter",
            last_name="Schmidt",
            birth_date="",
            death_date="",
            gender="",
            birth_place="",
            death_place="",
            limit=25,
        )
        mock_client.reset_mock()
        dlg.term_checks["middle_name"].set_active(True)
        dlg.cb_search()
        mock_client.search_person.assert_called_once_with(
            first_name="Walter James",
            last_name="Schmidt",
            birth_date="",
            death_date="",
            gender="",
            birth_place="",
            death_place="",
            limit=25,
        )

    def test_place_only_search_is_sent_to_familysearch(self) -> None:
        """Check a search with only a place is sent."""
        mock_client = MagicMock()
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = ""
        dlg.term_checks["death_place"].set_active(True)
        dlg.term_entries["death_place"].get_text.return_value = "Boston"

        dlg.cb_search()

        mock_client.search_person.assert_called_once_with(
            first_name="",
            last_name="",
            birth_date="",
            death_date="",
            gender="",
            birth_place="",
            death_place="Boston",
            limit=25,
        )

    def test_search_requires_familysearch_login(self) -> None:
        """Check searching asks for a FamilySearch login first."""
        mock_client = MagicMock()
        mock_client.is_authenticated.return_value = False
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = ""
        dlg.surname_entry.get_text.return_value = "Schmidt"

        with patch("gramps.gui.gwizard.gwizardfslauncher.ErrorDialog") as error_dialog:
            dlg.cb_search()

        error_dialog.assert_called_once()
        self.assertIn("Authentication Failed", error_dialog.call_args.args[0])
        self.assertIn("Failed authentication", error_dialog.call_args.args[1])
        self.assertIn("Family Trees", error_dialog.call_args.args[1])
        self.assertIn("FamilySearch Sign in...", error_dialog.call_args.args[1])
        mock_client.search_person.assert_not_called()

    def test_api_authentication_failure_shows_popup(self) -> None:
        """Check an authentication failure shows a message."""
        from gramps.gen.gwizard.gwizardfamilysearch import (
            FamilySearchAuthenticationError,
        )

        mock_client = MagicMock()
        mock_client.is_authenticated.return_value = True
        mock_client.search_person.side_effect = FamilySearchAuthenticationError(
            "Failed authentication with FamilySearch."
        )
        dlg = FamilySearchSearchDialog(client=mock_client)
        dlg.fs_id_entry.get_text.return_value = ""
        dlg.surname_entry.get_text.return_value = "Schmidt"

        with patch("gramps.gui.gwizard.gwizardfslauncher.ErrorDialog") as error_dialog:
            dlg.cb_search()

        error_dialog.assert_called_once()
        self.assertIn("Authentication Failed", error_dialog.call_args.args[0])
        self.assertIn("Failed authentication", error_dialog.call_args.args[1])
        dlg.search_button.set_sensitive.assert_called_with(True)

    def test_compare_without_selection_keeps_dialog_open(self) -> None:
        """Check Compare without a selection keeps the window open."""
        dlg = FamilySearchSearchDialog()
        dlg.tree_view.get_selection.return_value.get_selected.return_value = (
            dlg.store,
            None,
        )

        dlg.cb_merge()

        self.assertIn(
            "select",
            dlg.status_label.set_text.call_args[0][0].lower(),
        )

    def test_compare_response_is_intercepted(self) -> None:
        """Check the Compare response does not close the window."""
        dlg = FamilySearchSearchDialog()
        with patch.object(dlg, "cb_merge") as merge:
            dlg.cb_response(dlg, 1)

        self.assertEqual(dlg.stopped_signal, "response")
        merge.assert_called_once_with()

    def test_merge_familysearch_person_invalid_id(self) -> None:
        """Check an invalid ID is refused."""
        applied, msg = merge_familysearch_person(None, "", None)
        self.assertFalse(applied)
        self.assertIn("valid", msg.lower())

    def test_merge_familysearch_person_does_not_apply_twice(self) -> None:
        """Check the merge dialog's successful Apply is not repeated."""
        source_db = MagicMock()
        source_db.get_number_of_people.return_value = 1
        source_db.iter_person_handles.return_value = ["source"]
        gwizard = MagicMock()
        gwizard.context = {"source_db": source_db}
        dialog = MagicMock()
        dialog.run.return_value = 1

        with (
            patch("gramps.gui.gwizard.gwizardfslauncher.FamilySearchGWizard") as wizard,
            patch(
                "gramps.gui.gwizard.gwizardfslauncher.FamilySearchMergeDialog",
                return_value=dialog,
            ),
            patch(
                "gramps.gui.gwizard.gwizardfslauncher.get_familysearch_id",
                return_value="ABRA-LNC",
            ),
        ):
            wizard.return_value = gwizard
            merged, message = merge_familysearch_person(
                MagicMock(db=MagicMock()), "ABRA-LNC", None
            )

        self.assertTrue(merged)
        self.assertIn("Successfully merged", message)
        self.assertEqual(
            [call.args[0] for call in gwizard.run_step.call_args_list],
            ["connect", "load"],
        )
        dialog.destroy.assert_called_once_with()

    def _merge_linked(
        self, target: str | None, owners: list[str], answer: bool = False
    ) -> tuple[Any, Any, Any]:
        """
        Merge TEST-111 into this target while these people are linked to it;
        return the question, the merge dialog class and the wizard.
        """
        source_db = MagicMock()
        source_db.iter_person_handles.return_value = ["source"]
        gwizard = MagicMock()
        gwizard.context = {"source_db": source_db}
        launcher = "gramps.gui.gwizard.gwizardfslauncher."
        with (
            patch(launcher + "FamilySearchGWizard", return_value=gwizard),
            patch(launcher + "FamilySearchMergeDialog") as dialog,
            patch(launcher + "get_familysearch_id", return_value="TEST-111"),
            patch(launcher + "linked_people", return_value={"TEST-111": owners}),
            patch(launcher + "ask_copyable_question", return_value=answer) as ask,
        ):
            merge_familysearch_person(MagicMock(), "TEST-111", target)
        return ask, dialog, gwizard

    def test_merge_asks_when_linked_to_someone_else(self) -> None:
        """Check nothing is downloaded or merged when the user says no."""
        ask, dialog, gwizard = self._merge_linked("target", ["other"])
        ask.assert_called_once()
        gwizard.run_step.assert_not_called()
        dialog.assert_not_called()

        ask, dialog, _gwizard = self._merge_linked("target", ["other"], answer=True)
        self.assertEqual(dialog.call_args.kwargs["target_handle"], "target")

    def test_merge_does_not_ask_about_the_person_itself(self) -> None:
        """Check merging a person's own profile again asks nothing."""
        ask, dialog, _gwizard = self._merge_linked("target", ["target"])
        ask.assert_not_called()
        dialog.assert_called_once()

    def test_merge_without_target_uses_the_linked_person(self) -> None:
        """Check the person linked to the profile is chosen over a name match."""
        ask, dialog, gwizard = self._merge_linked(None, ["linked"])
        ask.assert_not_called()
        gwizard.match.assert_not_called()
        self.assertEqual(dialog.call_args.kwargs["target_handle"], "linked")

    def test_results_show_who_is_linked(self) -> None:
        """Check the Linked to column names the person, or says it is this one."""
        client = MagicMock()
        client.search_person.return_value = [
            {"fsid": fsid, "name": "Walter Schmidt"}
            for fsid in ("TEST-111", "TEST-222", "TEST-333")
        ]
        dbstate = MagicMock()
        other = dbstate.db.get_person_from_handle.return_value
        other.get_primary_name.return_value.get_name.return_value = "Schmidt, Walter"
        other.get_gramps_id.return_value = "I0002"
        with patch(
            "gramps.gui.gwizard.gwizardfslauncher.linked_people",
            return_value={"TEST-111": ["target"], "TEST-222": ["other"]},
        ):
            dlg = FamilySearchSearchDialog(
                client=client, dbstate=dbstate, target_handle="target"
            )
            dlg.fs_id_entry.get_text.return_value = ""
            dlg.surname_entry.get_text.return_value = "Schmidt"
            dlg.cb_search()
        rows = [call.args[0] for call in dlg.store.append.call_args_list]
        self.assertEqual(
            {row[0]: row[11] for row in rows},
            {
                "TEST-111": "This person",
                "TEST-222": "Schmidt, Walter [I0002]",
                "TEST-333": "",
            },
        )

    def test_merge_warns_about_missing_details(self) -> None:
        """Check a profile without all its notes and sources says so."""
        source_db = MagicMock()
        source_db.iter_person_handles.return_value = ["source"]
        gwizard = MagicMock()
        gwizard.context = {"source_db": source_db, "load_failures": 1}
        launcher = "gramps.gui.gwizard.gwizardfslauncher."
        with (
            patch(launcher + "FamilySearchGWizard", return_value=gwizard),
            patch(launcher + "FamilySearchMergeDialog"),
            patch(launcher + "get_familysearch_id", return_value="TEST-111"),
            patch(launcher + "WarningDialog") as warning,
        ):
            merge_familysearch_person(MagicMock(), "TEST-111", None)
        warning.assert_called_once()

    def test_buttons_do_nothing_while_loading(self) -> None:
        """Check a second Compare / Merge or a search waits for the first."""
        client = MagicMock()
        dlg = FamilySearchSearchDialog(client=client)
        selection = dlg.tree_view.get_selection.return_value
        selection.get_selected.return_value = (MagicMock(), object())
        calls: list[str] = []

        def load(*_args: Any, **_kwargs: Any) -> tuple[bool, str]:
            """Press the buttons again while the profile loads."""
            calls.append("load")
            dlg.cb_merge()
            dlg.cb_search()
            return False, ""

        with patch(
            "gramps.gui.gwizard.gwizardfslauncher.merge_familysearch_person", load
        ):
            dlg.cb_merge()
            dlg.cb_merge()
        self.assertEqual(calls, ["load", "load"])
        client.search_person.assert_not_called()

    def _apply_with_ids(
        self, tree_id: str, incoming_id: str, answer: bool | None
    ) -> tuple[Any, Any, Any]:
        """
        Click Apply with these IDs, giving ``answer`` to the question; return
        the question, the shared apply and the wizard context.
        """
        dialog = FamilySearchMergeDialog.__new__(FamilySearchMergeDialog)
        dialog.gwizard = MagicMock(context={})
        dialog.target_handle = "target"
        dialog.source_handle = "source"
        dialog.target_db = MagicMock()
        dialog.source_db = MagicMock()
        module = "gramps.gui.gwizard.gwizardfsmergedialog."
        with (
            patch(module + "get_familysearch_id", side_effect=[tree_id, incoming_id]),
            patch(module + "ask_change_fs_id", return_value=answer) as ask,
            patch(module + "GWizardMergeDialog.cb_apply") as apply,
        ):
            dialog.cb_apply(MagicMock())
        return ask, apply, dialog.gwizard.context

    def test_apply_asks_when_ids_differ(self) -> None:
        """Check the answer decides whether the ID is changed."""
        for answer in (True, False):
            ask, apply, context = self._apply_with_ids("TEST-999", "TEST-111", answer)
            ask.assert_called_once()
            apply.assert_called_once()
            self.assertEqual(context["replace_fs_id"], answer)

    def test_apply_cancelled_when_ids_differ(self) -> None:
        """Check Cancel goes back to the merge window with nothing merged."""
        _ask, apply, _context = self._apply_with_ids("TEST-999", "TEST-111", None)
        apply.assert_not_called()

    def test_apply_does_not_ask_needlessly(self) -> None:
        """Check nothing is asked for the same ID, or a person without one."""
        for tree_id in ("TEST-111", ""):
            ask, apply, _context = self._apply_with_ids(tree_id, "TEST-111", None)
            ask.assert_not_called()
            apply.assert_called_once()

    def test_run_gwizard_familysearch_flow(self) -> None:
        """Check the flow opens the search window for the active person."""
        mock_uistate = MagicMock()
        mock_uistate.get_active.return_value = "handle_123"
        mock_dbstate = MagicMock()

        with patch(
            "gramps.gui.gwizard.gwizardfslauncher.FamilySearchSearchDialog"
        ) as dialog_class:
            success = run_gwizard_familysearch_flow(mock_uistate, mock_dbstate)

        self.assertTrue(success)
        dialog = dialog_class.return_value
        dialog.show_all.assert_called_once_with()
        dialog.run.assert_called_once_with()
        dialog.destroy.assert_called_once_with()

    def test_nickname_filled_in(self) -> None:
        """The first other first name fills the Nickname box."""
        from gramps.gen.lib import Name, Person

        person = Person()
        name = Name()
        name.set_first_name("Margaret")
        name.set_nick_name("Peggy, Meg")
        person.set_primary_name(name)
        defaults = _extract_person_search_defaults(MagicMock(), person)
        self.assertEqual(defaults["nickname"], "Peggy")
        tooltip = FamilySearchSearchDialog._nickname_tooltip(person)
        self.assertIn("Peggy, Meg", tooltip)

    def test_search_with_nickname(self) -> None:
        """
        The nickname is searched in place of the first name or as well as
        it, and a profile found under both is listed once.
        """
        found = {
            "Margaret": [{"fsid": "AAAA-001", "name": "Margaret Smith"}],
            "Peggy": [
                {"fsid": "AAAA-001", "name": "Margaret Smith"},
                {"fsid": "AAAA-002", "name": "Peggy Smith"},
            ],
        }
        for first, nickname, names, ids in (
            (True, False, ["Margaret"], ["AAAA-001"]),
            (False, True, ["Peggy"], ["AAAA-001", "AAAA-002"]),
            (True, True, ["Margaret", "Peggy"], ["AAAA-001", "AAAA-002"]),
        ):
            with self.subTest(first=first, nickname=nickname):
                client = MagicMock()
                client.search_person.side_effect = lambda **options: found[
                    options["first_name"]
                ]
                dlg = FamilySearchSearchDialog(client=client)
                self.assertFalse(dlg.term_checks["nickname"].get_active())
                dlg.given_name_entry.get_text.return_value = "Margaret"
                dlg.nickname_entry.get_text.return_value = "Peggy"
                dlg.surname_entry.get_text.return_value = "Smith"
                dlg.term_checks["first_name"].set_active(first)
                dlg.term_checks["nickname"].set_active(nickname)
                dlg.cb_search()
                calls = client.search_person.call_args_list
                self.assertEqual([c.kwargs["first_name"] for c in calls], names)
                rows = [call.args[0] for call in dlg.store.append.call_args_list]
                self.assertEqual(sorted(row[0] for row in rows), ids)


if __name__ == "__main__":
    unittest.main()
