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
Launcher and search dialog for the GWizard USGenWeb Cemetery Inscriptions merge.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import threading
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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    married_surnames,
    query_for_person,
)
from gramps.gen.gwizard.gwizardusgenweb import (
    USGenWebGWizard,
    USGenWebInterface,
)
from gramps.gen.gwizard.gwizardusgenwebmatch import score_usgenweb_record
from gramps.gen.gwizard.gwizardusgenwebnorm import (
    clean_county_name,
    normalize_state,
)
from gramps.gen.types import PersonHandle
from gramps.gui.dialog import ErrorDialog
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
# USGenWebSearchDialog
#
# ------------------------------------------------------------
class USGenWebSearchDialog(Gtk.Dialog):
    """
    Search dialog for county-level USGenWeb cemetery transcriptions.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
        page_url: str = "",
    ) -> None:
        """Initialize the USGenWeb search dialog."""
        super().__init__(
            title=_("GWizard USGenWeb Cemetery Inscriptions"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = USGenWebInterface()
        self.records: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._searching = False
        self._closing = False

        self.set_default_size(950, 600)
        self._build_ui(default_query)
        self.entry_url.set_text(page_url)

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
        def_surn = default_query
        def_county = ""
        def_state = ""

        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    def_given = str(pname.get_first_name() or "").strip()
                    if not def_surn:
                        # A wife is buried under her married name.
                        names = [
                            str(surname_text(pname) or "").strip(),
                            *married_surnames(self.dbstate.db, person),
                        ]
                        def_surn = ", ".join(n for n in dict.fromkeys(names) if n)

            detected = self.client.detect_tree_counties(
                self.dbstate.db, self.target_handle
            )
            if detected:
                def_county, def_state = detected[0]

        # Row 0: Surname & Given Name
        lbl_surn = Gtk.Label(label=_("Surname:"), xalign=0.0)
        grid.attach(lbl_surn, 0, 0, 1, 1)
        self.entry_surn = Gtk.Entry()
        self.entry_surn.set_text(def_surn)
        self.entry_surn.set_tooltip_text(
            _("Several names, such as a maiden and a married one: Smith, Jones")
        )
        grid.attach(self.entry_surn, 1, 0, 1, 1)

        lbl_given = Gtk.Label(label=_("Given Name:"), xalign=0.0)
        grid.attach(lbl_given, 2, 0, 1, 1)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(def_given)
        grid.attach(self.entry_given, 3, 0, 1, 1)

        # Row 1: State & County
        lbl_state = Gtk.Label(label=_("State (e.g. PA, WV, OH):"), xalign=0.0)
        grid.attach(lbl_state, 0, 1, 1, 1)
        self.entry_state = Gtk.Entry()
        self.entry_state.set_text(def_state)
        grid.attach(self.entry_state, 1, 1, 1, 1)

        lbl_county = Gtk.Label(label=_("County:"), xalign=0.0)
        grid.attach(lbl_county, 2, 1, 1, 1)
        self.entry_county = Gtk.Entry()
        self.entry_county.set_text(def_county)
        grid.attach(self.entry_county, 3, 1, 1, 1)

        # Row 2: Direct County Cemetery URL (Optional)
        lbl_url = Gtk.Label(
            label=_("Cemetery page or list address (optional):"), xalign=0.0
        )
        grid.attach(lbl_url, 0, 2, 1, 1)
        self.entry_url = Gtk.Entry()
        grid.attach(self.entry_url, 1, 2, 3, 1)

        # Search Button
        self.status_label = Gtk.Label(xalign=0.0)
        grid.attach(self.status_label, 0, 3, 3, 1)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        buttons.set_halign(Gtk.Align.END)
        self.btn_stop = Gtk.Button(label=_("Stop"))
        self.btn_stop.set_sensitive(False)
        self.btn_stop.connect("clicked", self.cb_stop)
        buttons.pack_start(self.btn_stop, False, False, 0)
        self.btn_search = Gtk.Button(label=_("Search"))
        self.btn_search.connect("clicked", self.cb_search)
        buttons.pack_start(self.btn_search, False, False, 0)
        grid.attach(buttons, 3, 3, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Name, Birth, Death, Cemetery, County, State, Inscription)
        self.store = Gtk.ListStore(int, str, str, str, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Name"), 2),
            (_("Birth"), 3),
            (_("Death"), 4),
            (_("Cemetery"), 5),
            (_("County"), 6),
            (_("State"), 7),
            (_("Inscription / Remarks"), 8),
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

    def cb_search(self, _widget: Any = None) -> None:
        """Execute the search against the county cemetery page or URL."""
        surn = self.entry_surn.get_text().strip()
        given = self.entry_given.get_text().strip()
        state = normalize_state(self.entry_state.get_text().strip())
        county = clean_county_name(self.entry_county.get_text().strip())
        url = self.entry_url.get_text().strip()

        if self._searching:
            return
        if not url and not (state and county):
            self.status_label.set_text(
                _("Fill in a state and county, or the address of a page.")
            )
            return

        if not self._run_search(
            {
                "surname": surn,
                "given_name": given,
                "state": state,
                "county": county,
                "url": url,
                "limit": 200,
            }
        ):
            return

        query = RecordQuery(
            given=given,
            surnames=[name.strip() for name in surn.split(",") if name.strip()],
            places=[county, state] if (county or state) else [],
        )
        if self.dbstate and self.dbstate.db and self.target_handle:
            # Of two burials of one name, the person's years tell which.
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                known = query_for_person(self.dbstate.db, person)
                query.birth_year = known.birth_year
                query.death_year = known.death_year
        self.records.sort(
            key=lambda rec: score_usgenweb_record(rec, query).score, reverse=True
        )

        self.store.clear()
        for idx, rec in enumerate(self.records):
            score = score_usgenweb_record(rec, query)
            match_str = f"{int(score.score)}%"

            first = str(rec.get("given_name") or "").strip()
            last = str(rec.get("surname") or "").strip()
            name_disp = f"{last}, {first}".strip().rstrip(",")

            b_date = str(rec.get("birth_date") or "").strip()
            d_date = str(rec.get("death_date") or "").strip()
            cem = str(rec.get("cemetery_name") or "").strip()
            co = str(rec.get("county") or "").strip()
            st = str(rec.get("state") or "").strip()
            inscr = str(rec.get("inscription") or "").strip()

            self.store.append(
                [idx, match_str, name_disp, b_date, d_date, cem, co, st, inscr]
            )

    def _run_search(self, params: dict[str, Any]) -> bool:
        """
        Search on a worker thread, as reading a county's pages for the first
        time takes minutes, while the window shows progress and can stop it.
        Return False if there is nothing to list or the window was closed.
        """
        found: list[dict[str, Any]] = []
        errors: list[Exception] = []
        counts = [0, 0, 0]
        self._stop = threading.Event()

        def progress(pages: int, known: int, burials: int) -> bool:
            """Note how far the search is (called on the worker thread)."""
            counts[:] = [pages, known, burials]
            return not self._stop.is_set()

        def work() -> None:
            """Run the search on the worker thread."""
            try:
                found.extend(
                    self.client.search_county_records(progress=progress, **params)
                )
            except Exception as err:
                errors.append(err)

        self._searching = True
        self.records = []
        self.store.clear()
        self.btn_search.set_sensitive(False)
        self.btn_stop.set_sensitive(True)
        self.status_label.set_text(_("Opening the county's site..."))
        worker = threading.Thread(target=work, name="gwizard-usgenweb", daemon=True)
        worker.start()
        while worker.is_alive():
            if counts[0] and not self._stop.is_set():
                self.status_label.set_text(
                    _(
                        "Reading cemetery pages: {pages} of {known} so far, "
                        "{burials} burials"
                    ).format(pages=counts[0], known=counts[1], burials=counts[2])
                )
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            worker.join(0.05)
        self._searching = False
        if self._closing:
            return False
        self.btn_search.set_sensitive(True)
        self.btn_stop.set_sensitive(False)
        if errors:
            self.status_label.set_text("")
            LOG.warning("USGenWeb search failed: %s", errors[0])
            ErrorDialog(_("USGenWeb search failed"), str(errors[0]), parent=self)
            return False
        self.records = found
        left = self.client.pages_left(
            state=params["state"], county=params["county"], url=params["url"]
        )
        status = ngettext(
            "{number_of} burial found.", "{number_of} burials found.", len(found)
        ).format(number_of=len(found))
        if left:
            status += " " + ngettext(
                "{number_of} page was not read; search again to go on.",
                "{number_of} pages were not read; search again to go on.",
                left,
            ).format(number_of=left)
        self.status_label.set_text(status)
        return True

    def cb_stop(self, _widget: Any = None) -> None:
        """Stop the search after the page it is reading."""
        self._stop.set()
        self.btn_stop.set_sensitive(False)
        self.status_label.set_text(_("Stopping..."))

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
            self._closing = True
            self._stop.set()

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
        merged, message = merge_usgenweb_record(
            self.dbstate,
            rec,
            self.target_handle,
            parent=self,
        )
        if not merged and message:
            ErrorDialog(_("GWizard USGenWeb Cemetery Merge"), message, parent=self)

    def _do_save_csv(self) -> None:
        """Export the current search results table as a CSV file."""
        db = self.dbstate.db if self.dbstate else None
        save_tree_as_csv(
            self.treeview,
            _("Save USGenWeb Results as CSV"),
            results_csv_name("usgenweb", db, self.target_handle),
            parent=self,
        )

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "surname": self.entry_surn.get_text().strip(),
            "given_name": self.entry_given.get_text().strip(),
            "state": self.entry_state.get_text().strip(),
            "county": self.entry_county.get_text().strip(),
            "page_url": self.entry_url.get_text().strip(),
        }


# ------------------------------------------------------------
#
# Merge and Flow Helpers
#
# ------------------------------------------------------------
def merge_usgenweb_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load a USGenWeb cemetery record and open the comparison window against the target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")
    if not (record.get("surname") or record.get("given_name")):
        return False, _("This record has no name to merge.")

    gwizard = USGenWebGWizard(db)
    if not gwizard.run_step("connect", records_data=[record]):
        return False, _("Could not configure USGenWeb connection.")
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

    from gramps.gui.gwizard.gwizardusgenwebmergedialog import (
        USGenWebMergeDialog,
    )

    merge_dialog = USGenWebMergeDialog(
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
        return True, _("Successfully merged USGenWeb cemetery record.")
    return False, ""


def ask_usgenweb_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the USGenWeb search dialog."""
    dialog = USGenWebSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_usgenweb_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for USGenWebGWizard."""
    gwizard = USGenWebGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to USGenWeb.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_usgenweb_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """Run the interactive GWizard USGenWeb Cemetery Inscriptions merge flow."""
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

    dialog = USGenWebSearchDialog(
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
