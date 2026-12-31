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
Launcher and search dialog for the GWizard Canadiana Merge flow.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import GLib
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordQuery, surname_text
from gramps.gen.gwizard.gwizardcanadiana import (
    CanadianaGWizard,
    CanadianaInterface,
    extract_canadiana_id,
    get_canadiana_id,
)
from gramps.gen.gwizard.gwizardcanadianamatch import (
    MatchQuery,
    match_text,
    score_canadiana_record,
)
from gramps.gen.gwizard.gwizardcanadiananorm import (
    clean_given_and_nicknames,
    expand_canadian_surname_variants,
)
from gramps.gen.types import PersonHandle
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    results_csv_name,
    save_tree_as_csv,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

RESPONSE_MERGE = 1
RESPONSE_SAVE_CSV = 2


# ------------------------------------------------------------
#
# CanadianaSearchDialog
#
# ------------------------------------------------------------
class CanadianaSearchDialog(Gtk.Dialog):
    """
    Search dialog for Canadiana and Héritage archival collections.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
    ) -> None:
        """Initialize the Canadiana search dialog."""
        super().__init__(
            title=_("GWizard Canadiana Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = CanadianaInterface()
        self.records: list[dict[str, Any]] = []

        self.set_default_size(880, 560)
        self._build_ui(default_query)

    def _build_ui(self, default_query: str) -> None:
        """Construct the search form, results list, and action buttons."""
        content = self.get_content_area()
        grid = Gtk.Grid()
        grid.set_column_spacing(8)
        grid.set_row_spacing(6)
        grid.set_margin_start(12)
        grid.set_margin_end(12)
        grid.set_margin_top(12)
        grid.set_margin_bottom(12)

        def_given = ""
        def_surn = ""
        def_byear = ""
        def_place = ""
        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    first, _mid, _nicks = clean_given_and_nicknames(
                        str(pname.get_first_name() or "")
                    )
                    def_given = first
                    surns = expand_canadian_surname_variants(
                        [str(surname_text(pname) or "")]
                    )
                    def_surn = surns[0] if surns else ""
                birth_ref = person.get_birth_ref()
                if birth_ref:
                    ev = self.dbstate.db.get_event_from_handle(birth_ref.ref)
                    if (
                        ev
                        and ev.get_date_object()
                        and ev.get_date_object().get_year() > 0
                    ):
                        def_byear = str(ev.get_date_object().get_year())
                    if ev and ev.get_place_handle():
                        pl = self.dbstate.db.get_place_from_handle(
                            ev.get_place_handle()
                        )
                        if pl and pl.get_name():
                            def_place = pl.get_name().get_value()

        # Query
        lbl_query = Gtk.Label(label=_("Search Query:"), xalign=0.0)
        grid.attach(lbl_query, 0, 0, 1, 1)
        self.entry_query = Gtk.Entry()
        initial_q = default_query or f"{def_given} {def_surn}".strip() or ""
        self.entry_query.set_text(initial_q)
        grid.attach(self.entry_query, 1, 0, 3, 1)

        # Given Name
        lbl_given = Gtk.Label(label=_("Given Name:"), xalign=0.0)
        grid.attach(lbl_given, 0, 1, 1, 1)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(def_given)
        grid.attach(self.entry_given, 1, 1, 1, 1)

        # Surname
        lbl_surn = Gtk.Label(label=_("Surname:"), xalign=0.0)
        grid.attach(lbl_surn, 2, 1, 1, 1)
        self.entry_surn = Gtk.Entry()
        self.entry_surn.set_text(def_surn)
        grid.attach(self.entry_surn, 3, 1, 1, 1)

        # Location / Parish
        lbl_place = Gtk.Label(label=_("Parish / Place:"), xalign=0.0)
        grid.attach(lbl_place, 0, 2, 1, 1)
        self.entry_place = Gtk.Entry()
        self.entry_place.set_text(def_place)
        grid.attach(self.entry_place, 1, 2, 1, 1)

        # Search Button
        btn_search = Gtk.Button(label=_("Search"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 2, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Title, Identifier, Images, Source)
        self.store = Gtk.ListStore(int, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Title"), 2),
            (_("Reel / ID"), 3),
            (_("Images"), 4),
            (_("Repository"), 5),
        ]
        for title, col_idx in cols:
            renderer = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(title, renderer, text=col_idx)
            col.set_resizable(True)
            self.treeview.append_column(col)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.treeview)
        content.pack_start(scroll, True, True, 0)

        # Action Buttons
        self.add_button(_("Save as CSV"), RESPONSE_SAVE_CSV)
        self.add_button(_("Merge"), RESPONSE_MERGE)
        self.add_button(_("Close"), Gtk.ResponseType.CLOSE)

        self.connect("response", self.cb_response)
        content.show_all()

    def cb_search(self, _widget: Any = None) -> None:
        """Execute the search query against Canadiana / Héritage."""
        q = self.entry_query.get_text().strip()
        given = self.entry_given.get_text().strip()
        surn = self.entry_surn.get_text().strip()
        place = self.entry_place.get_text().strip()

        if not q:
            parts = [p for p in (given, surn, place) if p]
            q = " ".join(parts)

        if not q:
            return

        self.store.clear()
        self.records = []
        try:
            self.records = self.client.search_records(query=q, limit=50)
        except RuntimeError as err:
            show_error(str(err), self)
            return

        query = RecordQuery(
            given=given,
            surnames=[surn] if surn else [],
            places=[place] if place else [],
        )

        for idx, rec in enumerate(self.records):
            score = score_canadiana_record(rec, query)
            match_str = f"{int(score.score)}%"
            title = str(rec.get("title") or "")
            ident = str(rec.get("identifier") or "")
            img_count = str(rec.get("image_count") or "")
            src = str(rec.get("document_source") or "")

            self.store.append([idx, match_str, title, ident, img_count, src])

    def cb_response(self, _dialog: Any, response_id: int) -> None:
        """
        Run Merge and Save as CSV without closing the window
        (Gtk.Dialog.run() returns on any other response).
        """
        if response_id == RESPONSE_MERGE:
            self.stop_emission_by_name("response")
            self._do_merge()
        elif response_id == RESPONSE_SAVE_CSV:
            self.stop_emission_by_name("response")
            self._do_save_csv()
        elif response_id in (Gtk.ResponseType.CLOSE, Gtk.ResponseType.DELETE_EVENT):
            self.destroy()

    def _get_selected_record(self) -> dict[str, Any] | None:
        """Return the dictionary of the selected record."""
        model, tree_iter = self.treeview.get_selection().get_selected()
        if not tree_iter:
            return None
        idx = model[tree_iter][0]
        if 0 <= idx < len(self.records):
            return self.records[idx]
        return None

    def _do_merge(self) -> None:
        """Merge the currently selected record."""
        rec = self._get_selected_record()
        if not rec:
            return
        merged, message = merge_canadiana_record(
            self.dbstate,
            rec,
            self.target_handle,
            parent=self,
        )
        if not merged and message:
            show_error(message, self)

    def _do_save_csv(self) -> None:
        """Export the current search results table as a CSV file."""
        db = self.dbstate.db if self.dbstate else None
        save_tree_as_csv(
            self.treeview,
            _("Save Canadiana Results as CSV"),
            results_csv_name("canadiana", db, self.target_handle),
            parent=self,
        )

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "query": self.entry_query.get_text().strip(),
            "given_name": self.entry_given.get_text().strip(),
            "surname": self.entry_surn.get_text().strip(),
            "place": self.entry_place.get_text().strip(),
        }


# ------------------------------------------------------------
#
# Merge and Flow Helpers
#
# ------------------------------------------------------------
def show_error(message: str, parent: Any = None) -> None:
    """Show why a search or merge could not be done."""
    from gramps.gui.dialog import ErrorDialog

    ErrorDialog(_("GWizard Canadiana Merge"), message, parent=parent)


def target_names(db: Any, target_handle: PersonHandle | None) -> tuple[str, str]:
    """Return the target person's (given names, surname), '' without one."""
    person = db.get_person_from_handle(target_handle) if target_handle else None
    if person is None:
        return "", ""
    name = person.get_primary_name()
    return str(name.get_first_name() or ""), str(surname_text(name) or "")


def merge_canadiana_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load a Canadiana record and open the comparison window against the target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    gwizard = CanadianaGWizard(db)
    # A reel's title names no person: the incoming person takes the target's
    # name, so the merge window has no name difference to offer.
    given, surname = target_names(db, target_handle)
    if not gwizard.run_step(
        "connect", records_data=[record], given_name=given, surname=surname
    ):
        return False, _("Could not configure Canadiana connection.")
    gwizard.run_step("load")

    source_db = gwizard.incoming_db
    if not source_db or source_db.get_number_of_people() == 0:
        return False, _("No record data loaded.")

    source_handle = None
    for h in source_db.iter_person_handles():
        source_handle = h
        break

    if not source_handle:
        return False, _("Could not resolve source person.")

    from gramps.gui.gwizard.gwizardcanadianamergedialog import (
        CanadianaMergeDialog,
    )

    merge_dialog = CanadianaMergeDialog(
        dbstate,
        gwizard,
        PersonHandle(source_handle),
        target_handle,
        parent=parent,
    )
    try:
        response = merge_dialog.run()
    finally:
        merge_dialog.destroy()

    if response == Gtk.ResponseType.OK:
        return True, _("Successfully merged Canadiana record.")
    return False, ""


def ask_canadiana_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the Canadiana search dialog."""
    dialog = CanadianaSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_canadiana_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for CanadianaGWizard."""
    gwizard = CanadianaGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to Canadiana.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_canadiana_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """Run the interactive GWizard Canadiana merge flow."""
    if parent is None:
        try:
            parent = uistate.window
        except Exception:
            parent = None

    active_handle = None
    try:
        active_handle = uistate.get_active("Person")
    except Exception:
        active_handle = None

    dialog = CanadianaSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=active_handle,
        parent=parent,
    )
    try:
        dialog.run()
    finally:
        dialog.destroy()
    return True
