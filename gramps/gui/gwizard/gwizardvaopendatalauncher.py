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
Launcher and search dialog for the GWizard VA Nationwide Gravesite Locator merge.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import os
from typing import Any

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
from gramps.gen.gwizard.gwizardvaopendata import (
    VAOpenDataGWizard,
    VAOpenDataInterface,
    extract_va_decedent_id,
    get_va_decedent_id,
)
from gramps.gen.gwizard.gwizardvaopendatamatch import (
    MatchQuery,
    match_text,
    score_va_record,
)
from gramps.gen.gwizard.gwizardvaopendatanorm import (
    clean_search_term,
    format_cemetery_plot,
    normalize_state,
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
# VAOpenDataSearchDialog
#
# ------------------------------------------------------------
class VAOpenDataSearchDialog(Gtk.Dialog):
    """
    Search dialog for VA Nationwide Gravesite Locator records.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
    ) -> None:
        """Initialize the VA search dialog."""
        super().__init__(
            title=_("GWizard VA Nationwide Gravesite Locator"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = VAOpenDataInterface()
        self.records: list[dict[str, Any]] = []

        self.set_default_size(950, 600)
        self._build_ui(default_query)

    def _build_ui(self, default_query: str) -> None:
        """Construct the search form, results treeview, and action buttons."""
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
        def_dyear = ""
        def_state = ""

        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    def_given = clean_search_term(str(pname.get_first_name() or ""))
                    def_surn = clean_search_term(str(surname_text(pname) or ""))

                b_ref = person.get_birth_ref()
                if b_ref:
                    ev = self.dbstate.db.get_event_from_handle(b_ref.ref)
                    if ev and ev.get_date() and ev.get_date().get_year() > 0:
                        def_byear = str(ev.get_date().get_year())

                d_ref = person.get_death_ref()
                if d_ref:
                    ev = self.dbstate.db.get_event_from_handle(d_ref.ref)
                    if ev and ev.get_date() and ev.get_date().get_year() > 0:
                        def_dyear = str(ev.get_date().get_year())
                    if ev and ev.get_place_handle():
                        pl = self.dbstate.db.get_place_from_handle(
                            ev.get_place_handle()
                        )
                        if pl and pl.get_name():
                            def_state = normalize_state(pl.get_name().get_value())

        # Row 0: Last Name & First Name
        lbl_surn = Gtk.Label(label=_("Last Name:"), xalign=0.0)
        grid.attach(lbl_surn, 0, 0, 1, 1)
        self.entry_surn = Gtk.Entry()
        self.entry_surn.set_text(def_surn or default_query)
        grid.attach(self.entry_surn, 1, 0, 1, 1)

        lbl_given = Gtk.Label(label=_("First Name:"), xalign=0.0)
        grid.attach(lbl_given, 2, 0, 1, 1)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(def_given)
        grid.attach(self.entry_given, 3, 0, 1, 1)

        # Row 1: State Filter & Decedent ID
        lbl_state = Gtk.Label(label=_("State (e.g. PA, WV):"), xalign=0.0)
        grid.attach(lbl_state, 0, 1, 1, 1)
        self.entry_state = Gtk.Entry()
        self.entry_state.set_text(def_state)
        grid.attach(self.entry_state, 1, 1, 1, 1)

        lbl_id = Gtk.Label(label=_("Decedent ID:"), xalign=0.0)
        grid.attach(lbl_id, 2, 1, 1, 1)
        self.entry_id = Gtk.Entry()
        grid.attach(self.entry_id, 3, 1, 1, 1)

        # Row 2: Birth Year & Death Year
        lbl_byear = Gtk.Label(label=_("Birth Year:"), xalign=0.0)
        grid.attach(lbl_byear, 0, 2, 1, 1)
        self.entry_byear = Gtk.Entry()
        self.entry_byear.set_text(def_byear)
        grid.attach(self.entry_byear, 1, 2, 1, 1)

        lbl_dyear = Gtk.Label(label=_("Death Year:"), xalign=0.0)
        grid.attach(lbl_dyear, 2, 2, 1, 1)
        self.entry_dyear = Gtk.Entry()
        self.entry_dyear.set_text(def_dyear)
        grid.attach(self.entry_dyear, 3, 2, 1, 1)

        # Row 3: Bulk File Export (optional local file)
        lbl_file = Gtk.Label(label=_("Or Bulk File (CSV/JSON):"), xalign=0.0)
        grid.attach(lbl_file, 0, 3, 1, 1)
        self.entry_file = Gtk.Entry()
        grid.attach(self.entry_file, 1, 3, 2, 1)

        btn_browse = Gtk.Button(label=_("Browse..."))
        btn_browse.connect("clicked", self.cb_browse_file)
        grid.attach(btn_browse, 3, 3, 1, 1)

        # Search Button
        btn_search = Gtk.Button(label=_("Search / Load"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 4, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Name, Birth, Death, Cemetery, Location, Plot, Decedent ID)
        self.store = Gtk.ListStore(int, str, str, str, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Name"), 2),
            (_("Birth"), 3),
            (_("Death"), 4),
            (_("Cemetery"), 5),
            (_("Location"), 6),
            (_("Plot"), 7),
            (_("Decedent ID"), 8),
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
        self.add_button(_("Compare / Merge"), RESPONSE_MERGE)
        self.add_button(_("Close"), Gtk.ResponseType.CLOSE)

        self.connect("response", self.cb_response)
        content.show_all()

    def cb_browse_file(self, _widget: Any = None) -> None:
        """Browse for a local bulk export file."""
        chooser = Gtk.FileChooserDialog(
            title=_("Select VA Gravesite Bulk File"),
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        chooser.add_button(_("Open"), Gtk.ResponseType.OK)

        filt = Gtk.FileFilter()
        filt.set_name(_("VA Bulk Files (*.csv, *.json, *.geojson)"))
        filt.add_pattern("*.csv")
        filt.add_pattern("*.json")
        filt.add_pattern("*.geojson")
        chooser.add_filter(filt)

        filt_all = Gtk.FileFilter()
        filt_all.set_name(_("All files"))
        filt_all.add_pattern("*")
        chooser.add_filter(filt_all)

        if chooser.run() == Gtk.ResponseType.OK:
            self.entry_file.set_text(chooser.get_filename())
        chooser.destroy()

    def cb_search(self, _widget: Any = None) -> None:
        """Execute the search against the OData endpoint or load from file."""
        file_path = self.entry_file.get_text().strip()
        last_name = self.entry_surn.get_text().strip()
        first_name = self.entry_given.get_text().strip()
        state = self.entry_state.get_text().strip()
        dec_id = self.entry_id.get_text().strip()
        by = self.entry_byear.get_text().strip()
        dy = self.entry_dyear.get_text().strip()

        if file_path and os.path.isfile(file_path):
            self.records = self.client.load_file(file_path)
        else:
            if not last_name and not dec_id:
                return
            self.records = self.client.search_records(
                last_name=last_name,
                first_name=first_name,
                state=state,
                birth_year=by,
                death_year=dy,
                decedent_id=dec_id,
                limit=50,
            )

        query = RecordQuery(
            given=first_name,
            surnames=[last_name] if last_name else [],
            birth_year=int(by) if by.isdigit() else None,
            death_year=int(dy) if dy.isdigit() else None,
            places=[state] if state else [],
        )

        self.store.clear()
        for idx, rec in enumerate(self.records):
            score = score_va_record(rec, query)
            match_str = f"{int(score.score)}%"

            first = str(rec.get("d_first_name") or rec.get("first_name") or "").strip()
            mid = str(rec.get("d_mid_name") or rec.get("middle_name") or "").strip()
            last = str(rec.get("d_last_name") or rec.get("last_name") or "").strip()
            name_disp = f"{last}, {first} {mid}".strip().rstrip(",")

            b_date = str(rec.get("d_birth_date") or rec.get("birth_date") or "").strip()
            d_date = str(rec.get("d_death_date") or rec.get("death_date") or "").strip()
            cem = str(rec.get("cem_name") or rec.get("cemetery_name") or "").strip()
            city = str(rec.get("city") or "").strip()
            st = str(rec.get("state") or "").strip()
            loc = f"{city}, {st}".strip().strip(",")

            plot = format_cemetery_plot(
                str(rec.get("section_id") or ""),
                str(rec.get("row_num") or ""),
                str(rec.get("site_num") or ""),
            )
            did = str(rec.get("decedent_id") or "").strip()

            self.store.append(
                [idx, match_str, name_disp, b_date, d_date, cem, loc, plot, did]
            )

    def cb_response(self, _dialog: Any, response_id: int) -> None:
        """Handle dialog response buttons."""
        if response_id == RESPONSE_MERGE:
            self._do_merge()
        elif response_id == RESPONSE_SAVE_CSV:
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
        merge_va_record(
            self.dbstate,
            rec,
            self.target_handle,
            parent=self,
        )

    def _do_save_csv(self) -> None:
        """Export the current search results table as a CSV file."""
        surn = self.entry_surn.get_text().strip() or "va_burials"
        db = self.dbstate.db if self.dbstate else None
        filename = results_csv_name("VA_Burials", db, self.target_handle)
        save_tree_as_csv(self.treeview, self, filename)

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "last_name": self.entry_surn.get_text().strip(),
            "first_name": self.entry_given.get_text().strip(),
            "state": self.entry_state.get_text().strip(),
            "decedent_id": self.entry_id.get_text().strip(),
            "birth_year": self.entry_byear.get_text().strip(),
            "death_year": self.entry_dyear.get_text().strip(),
            "file_path": self.entry_file.get_text().strip(),
        }


# ------------------------------------------------------------
#
# Merge and Flow Helpers
#
# ------------------------------------------------------------
def merge_va_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load a VA Gravesite Locator record and open the comparison window against the target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    gwizard = VAOpenDataGWizard(db)
    if not gwizard.run_step("connect", records_data=[record]):
        return False, _("Could not configure VA Open Data connection.")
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

    from gramps.gui.gwizard.gwizardvaopendatamergedialog import (
        VAOpenDataMergeDialog,
    )

    merge_dialog = VAOpenDataMergeDialog(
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
        return True, _("Successfully merged VA Gravesite Locator record.")
    return False, ""


def ask_vaopendata_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the VA search dialog."""
    dialog = VAOpenDataSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_vaopendata_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for VAOpenDataGWizard."""
    gwizard = VAOpenDataGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to VA Open Data.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_vaopendata_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """Run the interactive GWizard VA Nationwide Gravesite Locator merge flow."""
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

    dialog = VAOpenDataSearchDialog(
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
