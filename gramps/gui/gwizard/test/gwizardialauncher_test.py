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

"""Unit tests for GWizard Internet Archive launcher and search dialog."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib
import sys
import unittest
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, patch

if TYPE_CHECKING:
    from gramps.gui.gwizard.gwizardialauncher import (
        IaSearchDialog,
        _extract_person_search_defaults,
        _married_surname,
        _without_nicknames,
        candidate_person,
        open_ia_merge,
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


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)

    mod = importlib.import_module("gramps.gui.gwizard.gwizardialauncher")
    globals()["_extract_person_search_defaults"] = getattr(
        mod, "_extract_person_search_defaults"
    )
    globals()["_without_nicknames"] = getattr(mod, "_without_nicknames")
    globals()["_married_surname"] = getattr(mod, "_married_surname")
    globals()["IaSearchDialog"] = getattr(mod, "IaSearchDialog")
    globals()["candidate_person"] = getattr(mod, "candidate_person")
    globals()["open_ia_merge"] = getattr(mod, "open_ia_merge")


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
from gramps.gen.types import PersonHandle


# ------------------------------------------------------------
#
# TestGwIaLauncher
#
# ------------------------------------------------------------
class TestGwIaLauncher(unittest.TestCase):
    """Test suite for gwizardialauncher helper logic."""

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
            _without_nicknames('Samuel "The Settler" Lincoln'), "Samuel Lincoln"
        )

    def test_extract_person_search_defaults(self) -> None:
        """Test defaults extraction from person."""
        person = Person()
        name = Name()
        name.set_first_name("Samuel")
        s = Surname()
        s.set_surname("Lincoln")
        name.add_surname(s)
        person.set_primary_name(name)

        b_evt = Event()
        b_evt.set_type(EventType(EventType.BIRTH))
        dt_b = Date()
        dt_b.set_yr_mon_day(1622, 1, 1)
        b_evt.set_date_object(dt_b)

        with DbTxn("Setup Person", self.db) as trans:
            e_handle = self.db.add_event(b_evt, trans)
            ref = EventRef()
            ref.ref = e_handle
            person.set_birth_ref(ref)
            p_handle = self.db.add_person(person, trans)

        p = self.db.get_person_from_handle(p_handle)
        defaults = _extract_person_search_defaults(self.db, p)
        self.assertEqual(defaults["first_name"], "Samuel")
        self.assertEqual(defaults["last_name"], "Lincoln")
        self.assertEqual(defaults["birth_year"], "1622")

    def test_married_surname_detection(self) -> None:
        """Test finding married surname for females."""
        person = Person()
        person.set_gender(Person.FEMALE)
        name = Name()
        name.set_first_name("Martha")
        s = Surname()
        s.set_surname("Dandridge")
        name.add_surname(s)
        person.set_primary_name(name)

        alt = Name()
        alt.set_type(NameType(NameType.MARRIED))
        s_m = Surname()
        s_m.set_surname("Washington")
        alt.add_surname(s_m)
        person.add_alternate_name(alt)

        self.assertEqual(_married_surname(self.db, person), "Washington")

    def test_candidate_person(self) -> None:
        """A scan match becomes the merge window's incoming person."""
        from gramps.gen.gwizard.gwizard_base import RecordCandidate

        person = candidate_person(
            RecordCandidate(
                given="John",
                middle="Henry",
                surnames=["Smith"],
                birth_years=(1837, 1837),
            )
        )
        self.assertEqual(
            person,
            {
                "given": "John",
                "middle": "Henry",
                "surname": "Smith",
                "birth_year": 1837,
                "death_year": None,
            },
        )

    def test_open_ia_merge_destroys_dialog_and_closes_source_database(self) -> None:
        """Closing the merge window releases its dialog and source database."""
        launcher = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        wizard = MagicMock()
        wizard.load.return_value = [SimpleNamespace(handle="source-handle")]
        dialog = MagicMock()
        dialog_module = MagicMock()
        dialog_module.GWizardMergeDialog.return_value = dialog

        with (
            patch.object(launcher, "IaGWizard", return_value=wizard),
            patch.dict(
                sys.modules,
                {"gramps.gui.gwizard.gwizardmergedialog": dialog_module},
            ),
        ):
            result = open_ia_merge(
                MagicMock(db=self.db),
                PersonHandle("target-handle"),
                {"title": "Family book"},
                {"given": "John", "surname": "Smith"},
            )

        self.assertTrue(result)
        dialog.destroy.assert_called_once_with()
        wizard.close.assert_called_once_with()

    def test_fulltext_query_and_collections(self) -> None:
        """The search window searches inside books in the listed collections."""
        from types import SimpleNamespace

        def entry(text: str) -> Any:
            """
            Return a fake entry holding text.
            """
            return SimpleNamespace(get_text=lambda: text)

        def check(active: bool) -> Any:
            """
            Return a fake check button.
            """
            return SimpleNamespace(get_active=lambda: active)

        form = SimpleNamespace(
            ent_fn=entry("John"),
            chk_fn=check(True),
            ent_nn=entry("Jack"),
            chk_nn=check(False),
            ent_mn=entry("Henry"),
            chk_mn=check(False),
            ent_ln=entry("Smith"),
            chk_ln=check(True),
            ent_mnm=entry(""),
            chk_mnm=check(False),
            ent_kw=entry(""),
            chk_kw=check(False),
            ent_coll=entry("allen_county, americana"),
        )
        dialog = cast(IaSearchDialog, form)
        form.collections = lambda: IaSearchDialog.collections(dialog)
        form.first_names = lambda: IaSearchDialog.first_names(dialog)
        self.assertEqual(form.collections(), ["allen_county", "americana"])
        self.assertEqual(
            IaSearchDialog.build_fulltext_query(dialog),
            '("John Smith" OR "Smith John") AND '
            "(collection:allen_county OR collection:americana)",
        )
        form.ent_coll = entry("")
        self.assertIn("allen_county", IaSearchDialog.collections(dialog))

    def _preview_dialog(self, client: Any) -> Any:
        """Return a window with one selected book."""
        module = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        window_class = getattr(module, "IaSearchDialog")
        with patch.object(window_class, "_build_ui"):
            dialog = window_class(MagicMock(), MagicMock(db=self.db), client=client)
        for name, text in (("ent_fn", "John"), ("ent_ln", "Smith"), ("ent_mnm", "")):
            setattr(dialog, name, MagicMock(get_text=MagicMock(return_value=text)))
        for name in (
            "btn_attach",
            "btn_browser",
            "btn_merge",
            "btn_preview",
            "chk_fn",
            "chk_mnm",
            "chk_nn",
            "ent_nn",
            "lbl_status",
            "spinner",
            "tree_results",
            "txt_preview",
        ):
            setattr(dialog, name, MagicMock())
        dialog.chk_mnm.get_active.return_value = False
        dialog.chk_nn.get_active.return_value = False
        dialog.hits = [{"identifier": "smithbook", "title": "Smith Book"}]
        dialog.parsed_records = [module.IaCatalogInterface.parse_record(dialog.hits[0])]
        model = MagicMock()
        model.get_value.return_value = 0
        dialog.tree_results.get_selection().get_selected.return_value = (model, "row")
        return dialog

    def _click_preview(self, dialog: Any, chosen: int | None) -> Any:
        """Click Preview; the preview window answers with ``chosen``."""
        module = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        window = MagicMock()
        window.ImagePreviewDialog.return_value.run_preview.return_value = chosen
        name = "gramps.gui.gwizard.gwizard_filemerge_imagepreview"
        with (
            patch.dict(sys.modules, {name: window}),
            patch.object(module.GLib, "idle_add", lambda work: work()),
            patch.object(module.threading, "Thread") as thread,
        ):
            thread.side_effect = lambda target, daemon: MagicMock(start=target)
            dialog.cb_preview()
        return window

    def test_preview_opens_at_the_name_and_keeps_the_page(self) -> None:
        """The page chosen is cited; closing the preview changes nothing."""
        from gramps.gen.gwizard.gwizardiamerge import BookPages

        client = MagicMock()
        client.find_pages.return_value = BookPages(
            "smithbook",
            "https://archive.org",
            "smithbook",
            [1, 2, 5, 7],
            texts={5: "John Smith"},
            printed={5: "9"},
        )
        dialog = self._preview_dialog(client)
        window = self._click_preview(dialog, None)
        options = window.ImagePreviewDialog.call_args.kwargs
        self.assertEqual(options["found"], [2])
        self.assertEqual(options["texts"], ["", "", "John Smith", ""])
        self.assertEqual(dialog.parsed_records[0]["page_label"], "")

        self._click_preview(dialog, 2)
        self.assertEqual(dialog.parsed_records[0]["page_label"], "Page 9 (scan 5)")
        self.assertIn("Page 9", dialog.lbl_status.set_text.call_args.args[0])
        # The book was looked up once.
        client.find_pages.assert_called_once_with(
            "smithbook", ["John Smith", "Smith John"]
        )

    def test_preview_says_why_a_book_cannot_be_shown(self) -> None:
        """A book that cannot be shown gives a message that opens it online."""
        from gramps.gen.gwizard.gwizardiamerge import IaPagesError

        client = MagicMock()
        client.find_pages.side_effect = IaPagesError("no scanned pages")
        dialog = self._preview_dialog(client)
        module = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        with (
            patch.object(module.Gtk, "MessageDialog") as message,
            patch.object(module.webbrowser, "open") as browser,
        ):
            message.return_value.run.return_value = module.Gtk.ResponseType.OK
            window = self._click_preview(dialog, None)
            message.return_value.format_secondary_text.assert_called_once_with(
                "no scanned pages"
            )
            browser.assert_called_once_with("https://archive.org/details/smithbook")
            window.ImagePreviewDialog.assert_not_called()
            dialog.btn_preview.set_sensitive.assert_called_with(True)
            dialog.spinner.stop.assert_called_once()

            # A borrow-only book in the search results: nothing is asked for.
            client.find_pages.reset_mock()
            message.return_value.run.return_value = module.Gtk.ResponseType.CLOSE
            dialog.parsed_records[0]["borrow_only"] = True
            self._click_preview(dialog, None)
            client.find_pages.assert_not_called()
            text = message.return_value.format_secondary_text.call_args.args[0]
            self.assertIn("only be borrowed", text)
            browser.assert_called_once()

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

    def test_match_is_the_first_results_column(self) -> None:
        """The score comes first, where long titles cannot push it out of view."""
        module = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        window_class = getattr(module, "IaSearchDialog")
        with patch.object(module.Gtk, "TreeViewColumn") as column:
            window_class(MagicMock(), MagicMock(db=self.db), client=MagicMock())
        first = column.call_args_list[0]
        self.assertEqual(first.args[0], "Match")
        self.assertEqual(first.kwargs["text"], getattr(module, "COL_MATCH"))

    def _search_messages(self, client: Any) -> tuple[str, str]:
        """Run a search; return the status line and the text below the table."""
        dialog = self._preview_dialog(client)
        module = sys.modules["gramps.gui.gwizard.gwizardialauncher"]
        for name in ("btn_search", "chk_fulltext", "store_results"):
            setattr(dialog, name, MagicMock())
        dialog.store_results.__len__.return_value = 0
        query = '"John Smith"'
        with (
            patch.object(dialog, "build_query", return_value=(query, "", "", "x")),
            patch.object(dialog, "build_fulltext_query", return_value=query),
            patch.object(module.GLib, "idle_add", lambda work: work()),
            patch.object(module.threading, "Thread") as thread,
            patch.object(module.LOG, "exception"),
        ):
            thread.side_effect = lambda target, daemon: MagicMock(start=target)
            dialog.cb_search(None)
        dialog.spinner.stop.assert_called_once()
        dialog.btn_search.set_sensitive.assert_called_with(True)
        return (
            dialog.lbl_status.set_text.call_args.args[0],
            dialog.txt_preview.get_buffer().set_text.call_args.args[0],
        )

    def test_search_with_no_results_says_so(self) -> None:
        """An empty search names what was searched for."""
        client = MagicMock()
        client.search_fulltext.return_value = []
        status, below = self._search_messages(client)
        self.assertIn("No matching records found", status)
        self.assertIn('"John Smith"', status)
        self.assertEqual(status, below)

    def test_failed_search_says_so(self) -> None:
        """A failed search, or an unexpected error in it, is reported."""
        failed = MagicMock()
        failed.search_fulltext.return_value = None
        failed.search_records.return_value = None
        broken = MagicMock()
        broken.search_fulltext.side_effect = AttributeError("odd reply")
        for client in (failed, broken):
            with self.subTest(client=client):
                status, below = self._search_messages(client)
                self.assertIn("Search failed", status)
                self.assertEqual(status, below)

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
        tooltip = IaSearchDialog._nickname_tooltip(person)
        self.assertIn("Peggy, Meg", tooltip)
        self.assertNotIn("Peggy", IaSearchDialog._nickname_tooltip(Person()))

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
        with patch.object(IaSearchDialog, "_build_ui"):
            dialog = IaSearchDialog(MagicMock(), MagicMock(db=self.db), client=client)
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
            "ent_coll",
            "chk_kw",
            "ent_kw",
        ):
            widget = MagicMock()
            widget.get_active.return_value = False
            widget.get_text.return_value = ""
            setattr(dialog, name, widget)
        return dialog

    def test_queries_with_nickname(self) -> None:
        """One query has the checked first names; Preview looks for each."""
        margaret = ["Margaret Smith", "Smith Margaret"]
        peggy = ["Peggy Smith", "Smith Peggy"]
        for first, nickname, query, phrases in (
            (True, False, '"Margaret Smith"', margaret),
            (False, True, '"Peggy Smith"', peggy),
            (True, True, '("Margaret Smith" OR "Peggy Smith")', margaret + peggy),
            (False, False, '"Smith"', margaret),
        ):
            with self.subTest(first=first, nickname=nickname):
                dialog = self._name_form(first, nickname)
                self.assertEqual(dialog.build_query()[0], query)
                self.assertEqual(dialog.name_phrases(), phrases)
                if first or nickname:
                    forms = " OR ".join(f'"{phrase}"' for phrase in phrases)
                    self.assertTrue(
                        dialog.build_fulltext_query().startswith(f"({forms}) AND ")
                    )
        dialog = self._name_form(True, True)
        self.assertEqual(dialog.shown_first_name("Miss Peggy Smith"), "Peggy")
        self.assertEqual(dialog.shown_first_name(), "Margaret")

    def test_reset_restores_the_terms(self) -> None:
        """
        Reset refills the boxes and the default checks, and a term's box can
        be used only while it is checked.
        """
        with patch.object(IaSearchDialog, "_build_ui"):
            dialog = IaSearchDialog(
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
            "chk_kw",
            "ent_kw",
            "chk_years",
            "ent_syear",
            "ent_eyear",
            "years_box",
            "ent_coll",
            "chk_fulltext",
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
        dialog.ent_eyear.set_text.assert_called_with("")


if __name__ == "__main__":
    unittest.main()
