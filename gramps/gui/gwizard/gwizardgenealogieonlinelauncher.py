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
Launcher and tree browser dialog for the GWizard Genealogie Online Merge flow.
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
from gramps.gen.gwizard.gwizardgenealogieonline import (
    GenealogieOnlineGWizard,
    GenealogieOnlineInterface,
)
from gramps.gen.gwizard.gwizardgenealogieonlinematch import (
    match_text,
    score_genealogieonline_record,
)
from gramps.gen.gwizard.gwizardgenealogieonlinenorm import (
    clean_given_and_nicknames,
    expand_dutch_surname_variants,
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

# Most people one search lists.
SEARCH_LIMIT = 500


# ------------------------------------------------------------
#
# GenealogieOnlineSearchDialog
#
# ------------------------------------------------------------
class GenealogieOnlineSearchDialog(Gtk.Dialog):
    """
    Search dialog for the family trees the user has published on Genealogie
    Online: the site's API does not search other people's trees.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
    ) -> None:
        """Initialize the Genealogie Online dialog."""
        super().__init__(
            title=_("GWizard Genealogie Online Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = GenealogieOnlineInterface()
        self.publications: list[dict[str, Any]] = []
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
        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    first, _mid, _nicks = clean_given_and_nicknames(
                        str(pname.get_first_name() or "")
                    )
                    def_given = first
                    surns = expand_dutch_surname_variants(
                        [str(surname_text(pname) or "")]
                    )
                    def_surn = surns[0] if surns else ""

        # Publication Selector
        lbl_pub = Gtk.Label(label=_("Publication (Tree):"), xalign=0.0)
        grid.attach(lbl_pub, 0, 0, 1, 1)
        self.combo_pubs = Gtk.ComboBoxText()
        grid.attach(self.combo_pubs, 1, 0, 2, 1)
        btn_load_pubs = Gtk.Button(label=_("Refresh Trees"))
        btn_load_pubs.connect("clicked", self.cb_refresh_pubs)
        grid.attach(btn_load_pubs, 3, 0, 1, 1)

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
        self.entry_surn.set_text(def_surn or default_query)
        grid.attach(self.entry_surn, 3, 1, 1, 1)

        # Search Button
        btn_search = Gtk.Button(label=_("Find Individuals"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 2, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Name, Birth, Death, Place, ID)
        self.store = Gtk.ListStore(int, str, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Name"), 2),
            (_("Birth"), 3),
            (_("Death"), 4),
            (_("Place"), 5),
            (_("Identifier"), 6),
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

    def cb_refresh_pubs(self, _widget: Any = None) -> None:
        """Fetch the user's publications and list them."""
        self.combo_pubs.remove_all()
        self.publications = []
        try:
            self.publications = self.client.get_publications()
        except RuntimeError as err:
            show_error(str(err), self)
            return
        for pub in self.publications:
            pub_id = str(pub.get("id") or "")
            self.combo_pubs.append(pub_id, f"{pub.get('title') or pub_id} ({pub_id})")
        if self.publications:
            self.combo_pubs.set_active(0)
        else:
            show_error(_("You have no family trees on Genealogie Online."), self)

    def cb_search(self, _widget: Any = None) -> None:
        """Find people in the selected publication, best match first."""
        self.store.clear()
        self.records = []
        if not self.publications:
            self.cb_refresh_pubs()
        pub_id = self.combo_pubs.get_active_id() or ""
        publication = next(
            (p for p in self.publications if str(p.get("id") or "") == pub_id), None
        )
        if publication is None:
            return
        given = self.entry_given.get_text().strip()
        surn = self.entry_surn.get_text().strip()
        try:
            found = self.client.get_individuals(
                publication, name=surn or given, limit=SEARCH_LIMIT
            )
        except RuntimeError as err:
            show_error(str(err), self)
            return

        target = target_query(
            self.dbstate.db if self.dbstate else None, self.target_handle
        )
        query = RecordQuery(
            given=given,
            surnames=[surn] if surn else [],
            birth_year=target.birth_year if target else None,
            death_year=target.death_year if target else None,
        )
        scored = [(score_genealogieonline_record(rec, query), rec) for rec in found]
        scored.sort(key=lambda pair: pair[0].score, reverse=True)
        self.records = [rec for _score, rec in scored]
        for idx, (score, rec) in enumerate(scored):
            self.store.append(
                [
                    idx,
                    match_text(score),
                    f"{rec['given_name']} {rec['surname']}".strip(),
                    rec["birth_date"],
                    rec["death_date"],
                    rec["birth_place"] or rec["death_place"],
                    rec["id"],
                ]
            )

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
        merged, message = merge_genealogieonline_record(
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
            _("Save Genealogie Online Results as CSV"),
            results_csv_name("genealogieonline", db, self.target_handle),
            parent=self,
        )

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "publication_id": self.combo_pubs.get_active_id() or "",
            "given_name": self.entry_given.get_text().strip(),
            "surname": self.entry_surn.get_text().strip(),
            "query": self.entry_surn.get_text().strip(),
        }


# ------------------------------------------------------------
#
# Merge and Flow Helpers
#
# ------------------------------------------------------------
def show_error(message: str, parent: Any = None) -> None:
    """Show why a search or merge could not be done."""
    from gramps.gui.dialog import ErrorDialog

    ErrorDialog(_("GWizard Genealogie Online Merge"), message, parent=parent)


def _event_year(db: Any, ref: Any) -> int | None:
    """Return the year of an event reference, or None."""
    event = db.get_event_from_handle(ref.ref) if ref else None
    return (event.get_date_object().get_year() or None) if event else None


def target_query(db: Any, target_handle: PersonHandle | None) -> RecordQuery | None:
    """Return the target person's name and years to score by, None without one."""
    person = db.get_person_from_handle(target_handle) if db and target_handle else None
    if person is None:
        return None
    name = person.get_primary_name()
    surname = str(surname_text(name) or "")
    return RecordQuery(
        given=str(name.get_first_name() or ""),
        surnames=[surname] if surname else [],
        birth_year=_event_year(db, person.get_birth_ref()),
        death_year=_event_year(db, person.get_death_ref()),
    )


def merge_genealogieonline_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load a Genealogie Online record and open comparison window against target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    gwizard = GenealogieOnlineGWizard(db)
    # A cited person is known only by ID: the incoming person then takes the
    # target's name, so the merge window has no name difference to offer.
    query = target_query(db, target_handle) or RecordQuery()
    if not gwizard.run_step(
        "connect",
        records_data=[record],
        publication_title=str(record.get("publication") or ""),
        given_name=query.given,
        surname=query.surnames[0] if query.surnames else "",
    ):
        return False, _("Could not configure Genealogie Online connection.")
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

    from gramps.gui.gwizard.gwizardgenealogieonlinemergedialog import (
        GenealogieOnlineMergeDialog,
    )

    merge_dialog = GenealogieOnlineMergeDialog(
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
        return True, _("Successfully merged Genealogie Online record.")
    return False, ""


def ask_genealogieonline_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the Genealogie Online search dialog."""
    dialog = GenealogieOnlineSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_genealogieonline_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for GenealogieOnlineGWizard."""
    gwizard = GenealogieOnlineGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to Genealogie Online.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_genealogieonline_flow(
    uistate: Any, dbstate: Any, parent: Any = None
) -> bool:
    """Run the interactive GWizard Genealogie Online merge flow."""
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

    dialog = GenealogieOnlineSearchDialog(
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
