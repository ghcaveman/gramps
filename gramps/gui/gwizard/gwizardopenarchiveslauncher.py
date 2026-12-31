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
Launcher and search dialog for the GWizard Open Archives Merge flow.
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
from gi.repository import Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordQuery, surname_text
from gramps.gen.gwizard.gwizardopenarchives import (
    SOURCE_TYPES,
    OpenArchivesGWizard,
    OpenArchivesInterface,
    extract_openarchives_id,
    get_openarchives_id,
)
from gramps.gen.gwizard.gwizardopenarchivesmatch import (
    MatchQuery,
    match_text,
    score_openarchives_record,
)
from gramps.gen.gwizard.gwizardopenarchivesnorm import (
    clean_given_and_nicknames,
    expand_surname_variants,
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
# OpenArchivesSearchDialog
#
# ------------------------------------------------------------
class OpenArchivesSearchDialog(Gtk.Dialog):
    """
    Search dialog for Open Archives genealogical records.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
    ) -> None:
        """Initialize the Open Archives search dialog."""
        super().__init__(
            title=_("GWizard Open Archives Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = OpenArchivesInterface()
        self.records: list[dict[str, Any]] = []

        self.set_default_size(850, 550)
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

        # Prepopulate from target person if available
        def_given = ""
        def_surn = ""
        def_byear = ""
        def_dyear = ""
        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    first, _mid, _nicks = clean_given_and_nicknames(
                        str(pname.get_first_name() or "")
                    )
                    def_given = first
                    surns = expand_surname_variants([str(surname_text(pname) or "")])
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
                death_ref = person.get_death_ref()
                if death_ref:
                    ev = self.dbstate.db.get_event_from_handle(death_ref.ref)
                    if (
                        ev
                        and ev.get_date_object()
                        and ev.get_date_object().get_year() > 0
                    ):
                        def_dyear = str(ev.get_date_object().get_year())

        # Given Name
        lbl_given = Gtk.Label(label=_("Given Name:"), xalign=0.0)
        grid.attach(lbl_given, 0, 0, 1, 1)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(def_given)
        grid.attach(self.entry_given, 1, 0, 1, 1)

        # Surname
        lbl_surn = Gtk.Label(label=_("Surname:"), xalign=0.0)
        grid.attach(lbl_surn, 2, 0, 1, 1)
        self.entry_surn = Gtk.Entry()
        self.entry_surn.set_text(def_surn or default_query)
        grid.attach(self.entry_surn, 3, 0, 1, 1)

        # Birth Year
        lbl_byear = Gtk.Label(label=_("Birth Year:"), xalign=0.0)
        grid.attach(lbl_byear, 0, 1, 1, 1)
        self.entry_byear = Gtk.Entry()
        self.entry_byear.set_text(def_byear)
        grid.attach(self.entry_byear, 1, 1, 1, 1)

        # Death Year
        lbl_dyear = Gtk.Label(label=_("Death Year:"), xalign=0.0)
        grid.attach(lbl_dyear, 2, 1, 1, 1)
        self.entry_dyear = Gtk.Entry()
        self.entry_dyear.set_text(def_dyear)
        grid.attach(self.entry_dyear, 3, 1, 1, 1)

        # Partner
        lbl_partner = Gtk.Label(label=_("Partner Surname:"), xalign=0.0)
        grid.attach(lbl_partner, 0, 2, 1, 1)
        self.entry_partner = Gtk.Entry()
        grid.attach(self.entry_partner, 1, 2, 1, 1)

        # Record Type
        lbl_type = Gtk.Label(label=_("Record Type:"), xalign=0.0)
        grid.attach(lbl_type, 2, 2, 1, 1)
        self.combo_type = Gtk.ComboBoxText()
        self.combo_type.append("", _("All"))
        for source_type, label in SOURCE_TYPES:
            self.combo_type.append(source_type, label)
        self.combo_type.set_active(0)
        grid.attach(self.combo_type, 3, 2, 1, 1)

        # Archive
        lbl_archive = Gtk.Label(label=_("Archive Code:"), xalign=0.0)
        grid.attach(lbl_archive, 0, 3, 1, 1)
        self.entry_archive = Gtk.Entry()
        self.entry_archive.set_tooltip_text(
            _(
                "Search one archive only, by its code: the one in brackets "
                "after its name in the results, such as elo. Leave it empty to "
                "search them all."
            )
        )
        grid.attach(self.entry_archive, 1, 3, 1, 1)

        # Search Button
        btn_search = Gtk.Button(label=_("Search"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 3, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Name, Event, Date, Place, Source)
        # Column types: int, str, str, str, str, str, str
        self.store = Gtk.ListStore(int, str, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Name"), 2),
            (_("Event / Role"), 3),
            (_("Date"), 4),
            (_("Place"), 5),
            (_("Source"), 6),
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
        """Execute the search query against Open Archives."""
        given = self.entry_given.get_text().strip()
        surn = self.entry_surn.get_text().strip()
        byear_str = self.entry_byear.get_text().strip()
        dyear_str = self.entry_dyear.get_text().strip()
        partner_surn = self.entry_partner.get_text().strip()

        byear = int(byear_str) if byear_str.isdigit() else None
        dyear = int(dyear_str) if dyear_str.isdigit() else None

        self.store.clear()
        self.records = []
        try:
            self.records = self.client.search_person(
                given_name=given,
                surname=surn,
                birth_year=byear,
                death_year=dyear,
                partner_surname=partner_surn,
                limit=50,
                archive=self.entry_archive.get_text().strip(),
                source_type=self.combo_type.get_active_id() or "",
            )
        except RuntimeError as err:
            show_error(str(err), self)
            return

        query = RecordQuery(
            given=given,
            surnames=[surn] if surn else [],
            birth_year=byear,
            death_year=dyear,
        )

        for idx, rec in enumerate(self.records):
            score = score_openarchives_record(rec, query)
            match_str = f"{int(score.score)}%"

            name = str(rec.get("personname") or rec.get("name") or "")
            if not name:
                name = f"{rec.get('first_name', '')} {rec.get('surname', '')}".strip()

            event = str(rec.get("eventtype") or rec.get("sourcetype") or "")
            if rec.get("relationtype"):
                event = f"{event} ({rec['relationtype']})"
            date_val = rec.get("eventdate") or rec.get("birth_date") or ""
            date_str = str(
                date_val.get("year") if isinstance(date_val, dict) else date_val
            )
            place_val = rec.get("eventplace") or rec.get("birth_place") or ""
            place_str = (
                ", ".join(place_val) if isinstance(place_val, list) else str(place_val)
            )
            source_str = str(rec.get("archive") or rec.get("archive_org") or "")
            if rec.get("archive_code"):
                source_str = f"{source_str} ({rec['archive_code']})".strip()

            self.store.append(
                [idx, match_str, name, event, date_str, place_str, source_str]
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
        merged, message = merge_openarchives_record(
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
            _("Save Open Archives Results as CSV"),
            results_csv_name("openarchives", db, self.target_handle),
            parent=self,
        )

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "given_name": self.entry_given.get_text().strip(),
            "surname": self.entry_surn.get_text().strip(),
            "birth_year": self.entry_byear.get_text().strip(),
            "death_year": self.entry_dyear.get_text().strip(),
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

    ErrorDialog(_("GWizard Open Archives Merge"), message, parent=parent)


def merge_openarchives_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load an Open Archives record and open the comparison window against the target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    gwizard = OpenArchivesGWizard(db)
    if not gwizard.run_step("connect", records_data=[record]):
        return False, _("Could not configure Open Archives connection.")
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

    from gramps.gui.gwizard.gwizardopenarchivesmergedialog import (
        OpenArchivesMergeDialog,
    )

    merge_dialog = OpenArchivesMergeDialog(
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
        return True, _("Successfully merged Open Archives record.")
    return False, ""


def ask_openarchives_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the Open Archives search dialog."""
    dialog = OpenArchivesSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_openarchives_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for OpenArchivesGWizard."""
    gwizard = OpenArchivesGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to Open Archives.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_openarchives_flow(
    uistate: Any, dbstate: Any, parent: Any = None
) -> bool:
    """Run the interactive GWizard Open Archives merge flow."""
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

    dialog = OpenArchivesSearchDialog(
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
