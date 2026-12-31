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
Launcher and search dialog for the GWizard Portale Antenati Merge flow.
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
from gramps.gen.gwizard.gwizardantenati import (
    AntenatiGWizard,
    AntenatiInterface,
    record_from_link,
)
from gramps.gen.gwizard.gwizardantenatimatch import (
    match_text,
    score_antenati_record,
)
from gramps.gen.gwizard.gwizardantenatinorm import (
    clean_given_and_nicknames,
    expand_italian_surname_variants,
)
from gramps.gen.types import PersonHandle
from gramps.gui.display import display_url
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    results_csv_name,
    save_tree_as_csv,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

RESPONSE_MERGE = 1
RESPONSE_SAVE_CSV = 2
RESPONSE_BROWSE = 3


# ------------------------------------------------------------
#
# AntenatiSearchDialog
#
# ------------------------------------------------------------
class AntenatiSearchDialog(Gtk.Dialog):
    """
    Search dialog for Portale Antenati (Italian State Archives).

    Antenati can only be searched in a web browser: Search opens it there with
    the names entered here, and a record found there is added by its link.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
    ) -> None:
        """Initialize the Antenati search dialog."""
        super().__init__(
            title=_("GWizard Portale Antenati Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = AntenatiInterface()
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
        def_anno = ""
        def_comune = ""
        if self.dbstate and self.dbstate.db and self.target_handle:
            person = self.dbstate.db.get_person_from_handle(self.target_handle)
            if person:
                pname = person.get_primary_name()
                if pname:
                    first, _mid, _nicks = clean_given_and_nicknames(
                        str(pname.get_first_name() or "")
                    )
                    def_given = first
                    surns = expand_italian_surname_variants(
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
                        def_anno = str(ev.get_date_object().get_year())
                    if ev and ev.get_place_handle():
                        pl = self.dbstate.db.get_place_from_handle(
                            ev.get_place_handle()
                        )
                        if pl and pl.get_name():
                            def_comune = pl.get_name().get_value()

        # Cognome (Surname)
        lbl_surn = Gtk.Label(label=_("Cognome (Surname):"), xalign=0.0)
        grid.attach(lbl_surn, 0, 0, 1, 1)
        self.entry_surn = Gtk.Entry()
        self.entry_surn.set_text(def_surn or default_query)
        grid.attach(self.entry_surn, 1, 0, 1, 1)

        # Nome (Given Name)
        lbl_given = Gtk.Label(label=_("Nome (Given Name):"), xalign=0.0)
        grid.attach(lbl_given, 2, 0, 1, 1)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(def_given)
        grid.attach(self.entry_given, 3, 0, 1, 1)

        # Anno (Year)
        lbl_anno = Gtk.Label(label=_("Anno (Year):"), xalign=0.0)
        grid.attach(lbl_anno, 0, 1, 1, 1)
        self.entry_anno = Gtk.Entry()
        self.entry_anno.set_text(def_anno)
        grid.attach(self.entry_anno, 1, 1, 1, 1)

        # Comune / Archivio
        lbl_comune = Gtk.Label(label=_("Comune / Archive:"), xalign=0.0)
        grid.attach(lbl_comune, 2, 1, 1, 1)
        self.entry_comune = Gtk.Entry()
        self.entry_comune.set_text(def_comune)
        grid.attach(self.entry_comune, 3, 1, 1, 1)

        # Tipologia (Record type)
        lbl_tipo = Gtk.Label(label=_("Tipologia (Type):"), xalign=0.0)
        grid.attach(lbl_tipo, 0, 2, 1, 1)
        self.combo_tipo = Gtk.ComboBoxText()
        self.combo_tipo.append_text(_("Nascita (Birth)"))
        self.combo_tipo.append_text(_("Matrimonio (Marriage)"))
        self.combo_tipo.append_text(_("Morte (Death)"))
        self.combo_tipo.append_text(_("Tutte (All)"))
        self.combo_tipo.set_active(0)
        grid.attach(self.combo_tipo, 1, 2, 1, 1)

        # Search Button
        btn_search = Gtk.Button(label=_("Search in Browser"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 2, 1, 1)

        # The record found in the browser
        lbl_link = Gtk.Label(label=_("Link of the record found:"), xalign=0.0)
        grid.attach(lbl_link, 0, 3, 1, 1)
        self.entry_link = Gtk.Entry()
        self.entry_link.set_hexpand(True)
        grid.attach(self.entry_link, 1, 3, 2, 1)
        btn_add = Gtk.Button(label=_("Add Record"))
        btn_add.connect("clicked", self.cb_add)
        grid.attach(btn_add, 3, 3, 1, 1)

        lbl_help = Gtk.Label(
            label=_(
                "Search opens Portale Antenati in your browser. When you find the "
                "record, correct the fields above to what it says, paste its link "
                "and choose Add Record, then Merge."
            ),
            xalign=0.0,
        )
        lbl_help.set_line_wrap(True)
        grid.attach(lbl_help, 0, 4, 4, 1)

        content.pack_start(grid, False, False, 0)

        # Results TreeView: (Index, Match%, Title, Tipologia, Anno, Comune, ARK)
        self.store = Gtk.ListStore(int, str, str, str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

        cols = [
            (_("Match"), 1),
            (_("Title / Nome"), 2),
            (_("Tipo"), 3),
            (_("Anno"), 4),
            (_("Comune"), 5),
            (_("ARK / Link"), 6),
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
        self.add_button(_("Open in Browser"), RESPONSE_BROWSE)
        self.add_button(_("Save as CSV"), RESPONSE_SAVE_CSV)
        self.add_button(_("Merge"), RESPONSE_MERGE)
        self.add_button(_("Close"), Gtk.ResponseType.CLOSE)

        self.connect("response", self.cb_response)
        content.show_all()

    def _year(self) -> int | None:
        """Return the year entered, or None."""
        text = self.entry_anno.get_text().strip()
        return int(text) if text.isdigit() else None

    def _record_type(self) -> str:
        """Return Antenati's word for the record type chosen, '' for all."""
        index = self.combo_tipo.get_active()
        types = ("nascita", "matrimonio", "morte")
        return types[index] if 0 <= index < len(types) else ""

    def cb_search(self, _widget: Any = None) -> None:
        """Open the search in the web browser."""
        display_url(
            self.client.build_search_url(
                cognome=self.entry_surn.get_text(),
                nome=self.entry_given.get_text(),
                anno=self._year(),
                tipologia=self._record_type(),
                comune=self.entry_comune.get_text(),
            )
        )

    def cb_add(self, _widget: Any = None) -> None:
        """Add the record whose link was pasted to the list, and select it."""
        try:
            record = record_from_link(
                self.entry_link.get_text(),
                cognome=self.entry_surn.get_text().strip(),
                nome=self.entry_given.get_text().strip(),
                anno=self._year(),
                tipologia=self._record_type(),
                comune=self.entry_comune.get_text().strip(),
            )
        except ValueError as err:
            show_error(str(err), self)
            return
        self.records.append(record)
        query = target_query(
            self.dbstate.db if self.dbstate else None, self.target_handle
        )
        match = match_text(score_antenati_record(record, query)) if query else ""
        tree_iter = self.store.append(
            [
                len(self.records) - 1,
                match,
                record["title"],
                record["tipologia"],
                str(record["anno"] or ""),
                record["comune"],
                record["identifier"],
            ]
        )
        self.treeview.get_selection().select_iter(tree_iter)

    def cb_response(self, _dialog: Any, response_id: int) -> None:
        """
        Run the other buttons without closing the window
        (Gtk.Dialog.run() returns on any other response).
        """
        if response_id == RESPONSE_MERGE:
            self.stop_emission_by_name("response")
            self._do_merge()
        elif response_id == RESPONSE_SAVE_CSV:
            self.stop_emission_by_name("response")
            self._do_save_csv()
        elif response_id == RESPONSE_BROWSE:
            self.stop_emission_by_name("response")
            self._do_browse()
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
        merged, message = merge_antenati_record(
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
            _("Save Portale Antenati Results as CSV"),
            results_csv_name("antenati", db, self.target_handle),
            parent=self,
        )

    def _do_browse(self) -> None:
        """Open the selected record in the web browser, or the search."""
        rec = self._get_selected_record()
        if rec:
            display_url(rec["url"])
        else:
            self.cb_search()

    def get_query_parameters(self) -> dict[str, Any]:
        """Return dictionary of query inputs."""
        return {
            "cognome": self.entry_surn.get_text().strip(),
            "nome": self.entry_given.get_text().strip(),
            "anno": self.entry_anno.get_text().strip(),
            "comune": self.entry_comune.get_text().strip(),
            "query": self.entry_surn.get_text().strip(),
        }


# ------------------------------------------------------------
#
# Merge and Flow Helpers
#
# ------------------------------------------------------------
def show_error(message: str, parent: Any = None) -> None:
    """Show why a record could not be added or merged."""
    from gramps.gui.dialog import ErrorDialog

    ErrorDialog(_("GWizard Portale Antenati Merge"), message, parent=parent)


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


def merge_antenati_record(
    dbstate: Any,
    record: dict[str, Any],
    target_handle: PersonHandle | None,
    parent: Any = None,
) -> tuple[bool, str]:
    """
    Load an Antenati record and open the comparison window against the target person.
    """
    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    gwizard = AntenatiGWizard(db)
    # A cited record is known only by its link: the incoming person then takes
    # the target's name, so the merge window has no name difference to offer.
    query = target_query(db, target_handle) or RecordQuery()
    if not gwizard.run_step(
        "connect",
        records_data=[record],
        nome=query.given,
        cognome=query.surnames[0] if query.surnames else "",
    ):
        return False, _("Could not configure Antenati connection.")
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

    from gramps.gui.gwizard.gwizardantenatimergedialog import (
        AntenatiMergeDialog,
    )

    merge_dialog = AntenatiMergeDialog(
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
        return True, _("Successfully merged Portale Antenati record.")
    return False, ""


def ask_antenati_parameters(
    parent: Any, default_query: str = ""
) -> dict[str, Any] | None:
    """Prompt the user with the Antenati search dialog."""
    dialog = AntenatiSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_antenati_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """Initialize and run connect and load steps for AntenatiGWizard."""
    gwizard = AntenatiGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to Antenati.")))
    gwizard.run_step("load")
    return gwizard


def run_gwizard_antenati_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """Run the interactive GWizard Portale Antenati merge flow."""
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

    dialog = AntenatiSearchDialog(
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
