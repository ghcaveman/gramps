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
Launcher and search dialog for the GWizard Portail Antenati Merge flow.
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
    extract_antenati_ark,
    get_antenati_ark,
)
from gramps.gen.gwizard.gwizardantenatimatch import (
    MatchQuery,
    match_text,
    score_antenati_record,
)
from gramps.gen.gwizard.gwizardantenatinorm import (
    clean_given_and_nicknames,
    expand_italian_surname_variants,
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
RESPONSE_BROWSE = 3


# ------------------------------------------------------------
#
# AntenatiSearchDialog
#
# ------------------------------------------------------------
class AntenatiSearchDialog(Gtk.Dialog):
    """
    Search dialog for Portail Antenati (Italian State Archives).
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
            title=_("GWizard Portail Antenati Merge"),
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
                    if ev and ev.get_date() and ev.get_date().get_year() > 0:
                        def_anno = str(ev.get_date().get_year())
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
        btn_search = Gtk.Button(label=_("Search"))
        btn_search.connect("clicked", self.cb_search)
        grid.attach(btn_search, 3, 2, 1, 1)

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

    def cb_search(self, _widget: Any = None) -> None:
        """Execute the search query against Portail Antenati."""
        cognome = self.entry_surn.get_text().strip()
        nome = self.entry_given.get_text().strip()
        anno_str = self.entry_anno.get_text().strip()
        comune = self.entry_comune.get_text().strip()
        anno = int(anno_str) if anno_str.isdigit() else None

        tipo_text = self.combo_tipo.get_active_text() or ""
        tipologia = "nascita"
        if "matrimonio" in tipo_text.lower():
            tipologia = "matrimonio"
        elif "morte" in tipo_text.lower():
            tipologia = "morte"

        self.records = self.client.search_records(
            cognome=cognome,
            nome=nome,
            anno=anno,
            tipologia=tipologia,
            limit=50,
        )

        query = RecordQuery(
            given=nome,
            surnames=[cognome] if cognome else [],
            birth_year=anno,
            places=[comune] if comune else [],
        )

        self.store.clear()
        for idx, rec in enumerate(self.records):
            score = score_antenati_record(rec, query)
            match_str = f"{int(score.score)}%"

            title = str(rec.get("title") or "")
            tipo = str(rec.get("tipologia") or "")
            yr = str(rec.get("anno") or "")
            com = str(rec.get("comune") or "")
            ark = str(rec.get("identifier") or rec.get("ark") or "")

            self.store.append([idx, match_str, title, tipo, yr, com, ark])

    def cb_response(self, _dialog: Any, response_id: int) -> None:
        """Handle response buttons."""
        if response_id == RESPONSE_MERGE:
            self._do_merge()
        elif response_id == RESPONSE_SAVE_CSV:
            self._do_save_csv()
        elif response_id == RESPONSE_BROWSE:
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
        merge_antenati_record(
            self.dbstate,
            rec,
            self.target_handle,
            parent=self,
        )

    def _do_save_csv(self) -> None:
        """Export the current search results table as a CSV file."""
        surn = self.entry_surn.get_text().strip() or "antenati"
        db = self.dbstate.db if self.dbstate else None
        filename = results_csv_name("Antenati", db, self.target_handle)
        save_tree_as_csv(self.treeview, self, filename)

    def _do_browse(self) -> None:
        """Open the Portale Antenati search in an external browser."""
        import webbrowser

        rec = self._get_selected_record()
        if rec and rec.get("url"):
            webbrowser.open(rec["url"])
        else:
            url = self.client.build_search_url(
                cognome=self.entry_surn.get_text().strip(),
                nome=self.entry_given.get_text().strip(),
                anno=(
                    int(self.entry_anno.get_text().strip())
                    if self.entry_anno.get_text().strip().isdigit()
                    else None
                ),
            )
            webbrowser.open(url)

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
    if not gwizard.run_step("connect", records_data=[record]):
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
        return True, _("Successfully merged Portail Antenati record.")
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
    """Run the interactive GWizard Portail Antenati merge flow."""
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
