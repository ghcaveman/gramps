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
Launcher and search dialog for the GWizard Wikidata Merge flow.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import webbrowser
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# GTK modules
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
from gramps.gen.gwizard.gwizard_base import surname_text
from gramps.gen.gwizard.gwizardgedcom import format_link_summary
from gramps.gen.gwizard.gwizardwikidata import (
    WikidataGWizard,
    WikidataInterface,
    get_wikidata_id,
)
from gramps.gen.gwizard.gwizardwikidatamatch import (
    MatchQuery,
    candidate_from_entity,
    match_text,
    score_entity,
)
from gramps.gen.gwizard.gwizardwikidatanorm import (
    extract_wikidata_qid,
    is_wikidata_qid,
    wikidata_url,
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
RESPONSE_PREVIEW = 10

ID_MATCH_SORT_SCORE = 101.0


# ------------------------------------------------------------
#
# WikidataSearchDialog
#
# ------------------------------------------------------------
class WikidataSearchDialog(Gtk.Dialog):
    """
    Search dialog for querying Wikidata and initiating a merge.
    """

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
        client: Any = None,
    ) -> None:
        """Initialize the Wikidata search dialog."""
        super().__init__(
            title=_("GWizard Wikidata Merge"),
            transient_for=parent,
            modal=True,
        )
        self.set_default_size(880, 560)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or WikidataInterface()
        self.results: list[dict[str, Any]] = []

        # Target person details for match scoring
        self.target_person = None
        self.target_query = MatchQuery()
        db = getattr(dbstate, "db", None)
        if db and target_handle:
            self.target_person = db.get_person_from_handle(target_handle)
            if self.target_person:
                pname = self.target_person.get_primary_name()
                given = pname.get_first_name() or ""
                surname = surname_text(self.target_person)
                b_evt = None
                b_ref = self.target_person.get_birth_ref()
                if b_ref:
                    b_evt = db.get_event_from_handle(b_ref.ref)
                b_year = (
                    b_evt.get_date_object().get_year()
                    if b_evt and not b_evt.get_date_object().is_empty()
                    else None
                )
                d_evt = None
                d_ref = self.target_person.get_death_ref()
                if d_ref:
                    d_evt = db.get_event_from_handle(d_ref.ref)
                d_year = (
                    d_evt.get_date_object().get_year()
                    if d_evt and not d_evt.get_date_object().is_empty()
                    else None
                )
                gender_str = (
                    "male"
                    if self.target_person.get_gender() == 1
                    else ("female" if self.target_person.get_gender() == 0 else "")
                )
                self.target_query = MatchQuery(
                    given=given,
                    middle="",
                    surnames=[surname] if surname else [],
                    birth_year=b_year,
                    death_year=d_year,
                    gender=gender_str,
                )

        self._build_ui(default_query)

    def _build_ui(self, default_query: str) -> None:
        """Construct the search dialog widgets and layout."""
        content = self.get_content_area()
        content.set_spacing(8)
        content.set_margin_start(12)
        content.set_margin_end(12)
        content.set_margin_top(12)
        content.set_margin_bottom(8)

        # Header / Target info
        if self.target_person:
            pname = self.target_person.get_primary_name()
            full_name = pname.get_name()
            target_label = Gtk.Label()
            target_label.set_markup(
                _("<b>Searching Wikidata for:</b> %s")
                % GLib.markup_escape_text(full_name)
            )
            target_label.set_xalign(0.0)
            content.pack_start(target_label, False, False, 0)

        # Search Controls Grid
        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(6)

        # Given Name
        lbl_given = Gtk.Label(label=_("_First name:"), use_underline=True)
        lbl_given.set_xalign(0.0)
        self.entry_given = Gtk.Entry()
        self.entry_given.set_text(self.target_query.given)
        self.entry_given.connect("activate", self.cb_search)
        lbl_given.set_mnemonic_widget(self.entry_given)
        grid.attach(lbl_given, 0, 0, 1, 1)
        grid.attach(self.entry_given, 1, 0, 1, 1)

        # Surname
        lbl_surname = Gtk.Label(label=_("_Last name:"), use_underline=True)
        lbl_surname.set_xalign(0.0)
        self.entry_surname = Gtk.Entry()
        self.entry_surname.set_text(
            self.target_query.surnames[0] if self.target_query.surnames else ""
        )
        self.entry_surname.connect("activate", self.cb_search)
        lbl_surname.set_mnemonic_widget(self.entry_surname)
        grid.attach(lbl_surname, 2, 0, 1, 1)
        grid.attach(self.entry_surname, 3, 0, 1, 1)

        # Birth Year
        lbl_byear = Gtk.Label(label=_("_Birth year:"), use_underline=True)
        lbl_byear.set_xalign(0.0)
        self.entry_byear = Gtk.Entry()
        if self.target_query.birth_year:
            self.entry_byear.set_text(str(self.target_query.birth_year))
        self.entry_byear.connect("activate", self.cb_search)
        lbl_byear.set_mnemonic_widget(self.entry_byear)
        grid.attach(lbl_byear, 0, 1, 1, 1)
        grid.attach(self.entry_byear, 1, 1, 1, 1)

        # Death Year
        lbl_dyear = Gtk.Label(label=_("_Death year:"), use_underline=True)
        lbl_dyear.set_xalign(0.0)
        self.entry_dyear = Gtk.Entry()
        if self.target_query.death_year:
            self.entry_dyear.set_text(str(self.target_query.death_year))
        self.entry_dyear.connect("activate", self.cb_search)
        lbl_dyear.set_mnemonic_widget(self.entry_dyear)
        grid.attach(lbl_dyear, 2, 1, 1, 1)
        grid.attach(self.entry_dyear, 3, 1, 1, 1)

        # Wikidata QID or Query Box
        lbl_qid = Gtk.Label(label=_("Wikidata _QID:"), use_underline=True)
        lbl_qid.set_xalign(0.0)
        self.entry_qid = Gtk.Entry()
        existing_qid = get_wikidata_id(self.target_person) if self.target_person else ""
        if existing_qid:
            self.entry_qid.set_text(existing_qid)
        elif default_query:
            self.entry_qid.set_text(default_query)
        self.entry_qid.set_placeholder_text("Q23")
        self.entry_qid.connect("activate", self.cb_search)
        lbl_qid.set_mnemonic_widget(self.entry_qid)
        grid.attach(lbl_qid, 0, 2, 1, 1)
        grid.attach(self.entry_qid, 1, 2, 1, 1)

        # Search and Reset Buttons
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_search = Gtk.Button(label=_("_Search"), use_underline=True)
        self.btn_search.get_style_context().add_class("suggested-action")
        self.btn_search.connect("clicked", self.cb_search)

        self.btn_reset = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.btn_reset.connect("clicked", self.cb_reset)

        btn_box.pack_start(self.btn_search, False, False, 0)
        btn_box.pack_start(self.btn_reset, False, False, 0)
        grid.attach(btn_box, 3, 2, 1, 1)

        content.pack_start(grid, False, False, 0)

        # Status Label
        self.status_label = Gtk.Label()
        self.status_label.set_selectable(True)
        self.status_label.set_xalign(0.0)
        self.status_label.set_text(
            _("Enter search criteria or a Wikidata QID and click Search.")
        )
        content.pack_start(self.status_label, False, False, 0)

        # Results Table: Columns: [SortScore, ScoreStr, Name, Birth, Death, Description, QID, RawData]
        self.liststore = Gtk.ListStore(float, str, str, str, str, str, str, object)
        self.treeview = Gtk.TreeView(model=self.liststore)
        self.treeview.connect("row-activated", self.cb_row_activated)
        self.treeview.get_selection().connect("changed", self.cb_selection_changed)

        # Column 0: Match
        col_match = Gtk.TreeViewColumn(_("Match"))
        col_match.set_sort_column_id(0)
        cell_match = Gtk.CellRendererText()
        col_match.pack_start(cell_match, False)
        col_match.add_attribute(cell_match, "text", 1)
        self.treeview.append_column(col_match)

        # Column 1: Name
        col_name = Gtk.TreeViewColumn(_("Name"))
        col_name.set_sort_column_id(2)
        cell_name = Gtk.CellRendererText()
        col_name.pack_start(cell_name, True)
        col_name.add_attribute(cell_name, "text", 2)
        self.treeview.append_column(col_name)

        # Column 2: Birth
        col_birth = Gtk.TreeViewColumn(_("Birth"))
        col_birth.set_sort_column_id(3)
        cell_birth = Gtk.CellRendererText()
        col_birth.pack_start(cell_birth, False)
        col_birth.add_attribute(cell_birth, "text", 3)
        self.treeview.append_column(col_birth)

        # Column 3: Death
        col_death = Gtk.TreeViewColumn(_("Death"))
        col_death.set_sort_column_id(4)
        cell_death = Gtk.CellRendererText()
        col_death.pack_start(cell_death, False)
        col_death.add_attribute(cell_death, "text", 4)
        self.treeview.append_column(col_death)

        # Column 4: Description
        col_desc = Gtk.TreeViewColumn(_("Description"))
        col_desc.set_sort_column_id(5)
        cell_desc = Gtk.CellRendererText()
        cell_desc.set_property("ellipsize", Pango.EllipsizeMode.END)
        col_desc.pack_start(cell_desc, True)
        col_desc.add_attribute(cell_desc, "text", 5)
        self.treeview.append_column(col_desc)

        # Column 5: QID
        col_qid = Gtk.TreeViewColumn(_("Wikidata ID"))
        col_qid.set_sort_column_id(6)
        cell_qid = Gtk.CellRendererText()
        col_qid.pack_start(cell_qid, False)
        col_qid.add_attribute(cell_qid, "text", 6)
        self.treeview.append_column(col_qid)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.treeview)
        scroll.set_vexpand(True)
        content.pack_start(scroll, True, True, 0)

        # Dialog Action Area Buttons
        self.add_button(_("_Close"), Gtk.ResponseType.CLOSE)

        self.btn_preview = self.add_button(_("Pre_view..."), RESPONSE_PREVIEW)
        self.btn_preview.set_tooltip_text(
            _("Open the selected entity's Wikidata page in your web browser.")
        )
        self.btn_preview.set_sensitive(False)

        self.btn_merge = self.add_button(_("_Merge..."), RESPONSE_MERGE)
        self.btn_merge.get_style_context().add_class("suggested-action")
        self.btn_merge.set_tooltip_text(
            _(
                "Open the field-by-field merge dialog for the selected "
                "Wikidata entity."
            )
        )
        self.btn_merge.set_sensitive(False)

        self.btn_save_csv = self.add_button(_("Save as _CSV..."), RESPONSE_SAVE_CSV)
        self.btn_save_csv.set_tooltip_text(_("Save the results table as a CSV file."))

        self.connect("response", self.cb_response)
        self.show_all()

    def cb_reset(self, *args: Any) -> None:
        """Reset search fields to target person defaults."""
        self.entry_given.set_text(self.target_query.given)
        self.entry_surname.set_text(
            self.target_query.surnames[0] if self.target_query.surnames else ""
        )
        self.entry_byear.set_text(
            str(self.target_query.birth_year) if self.target_query.birth_year else ""
        )
        self.entry_dyear.set_text(
            str(self.target_query.death_year) if self.target_query.death_year else ""
        )
        existing_qid = get_wikidata_id(self.target_person) if self.target_person else ""
        self.entry_qid.set_text(existing_qid)
        self.status_label.set_text(_("Fields reset to target person."))

    def cb_search(self, *args: Any) -> None:
        """Execute Wikidata search based on input fields."""
        qid_input = self.entry_qid.get_text().strip()
        bare_qid = extract_wikidata_qid(qid_input)

        self.liststore.clear()
        self.results.clear()
        self.btn_merge.set_sensitive(False)
        self.btn_preview.set_sensitive(False)

        if bare_qid:
            self.status_label.set_text(
                _("Retrieving Wikidata entity '%s'...") % bare_qid
            )
            entity = self.client.get_entity(bare_qid)
            if entity:
                self.results = [entity]
            else:
                self.status_label.set_text(
                    _("Entity '%s' not found on Wikidata.") % bare_qid
                )
                return
        else:
            given = self.entry_given.get_text().strip()
            surname = self.entry_surname.get_text().strip()
            query_str = f"{given} {surname}".strip()
            if not query_str:
                self.status_label.set_text(
                    _("Please enter a name or a Wikidata QID to search.")
                )
                return
            self.status_label.set_text(_("Searching Wikidata for '%s'...") % query_str)
            self.results = self.client.search_entities(query_str, limit=30)

        if not self.results:
            self.status_label.set_text(_("No matching Wikidata entities found."))
            return

        # Populate liststore with match scoring
        for item in self.results:
            qid = str(item.get("id") or "").upper()
            label = str(
                (item.get("labels") or {}).get("en", {}).get("value")
                or item.get("label")
                or qid
            ).strip()
            desc = str(
                (item.get("descriptions") or {}).get("en", {}).get("value")
                or item.get("description")
                or ""
            ).strip()

            score_res = score_entity(self.target_query, item)
            score_val = (
                ID_MATCH_SORT_SCORE if qid == bare_qid else float(score_res.score)
            )
            score_display = _("ID Match") if qid == bare_qid else match_text(score_res)

            cand = candidate_from_entity(item)
            b_str = str(cand.birth_years[0]) if cand.birth_years else ""
            d_str = str(cand.death_years[0]) if cand.death_years else ""

            self.liststore.append(
                [
                    score_val,
                    score_display,
                    label,
                    b_str,
                    d_str,
                    desc,
                    qid,
                    item,
                ]
            )

        self.liststore.set_sort_column_id(0, Gtk.SortType.DESCENDING)
        self.status_label.set_text(
            ngettext(
                "Found %d candidate entity.",
                "Found %d candidate entities.",
                len(self.results),
            )
            % len(self.results)
        )

    def cb_selection_changed(self, selection: Any) -> None:
        """Update sensitivity of buttons when row selection changes."""
        model, treeiter = selection.get_selected()
        has_sel = treeiter is not None
        self.btn_merge.set_sensitive(has_sel)
        self.btn_preview.set_sensitive(has_sel)

    def cb_row_activated(self, treeview: Any, path: Any, column: Any) -> None:
        """Row double-clicked: trigger merge."""
        self.cb_merge()

    def cb_merge(self) -> None:
        """Initiate merge with the currently selected Wikidata entity."""
        model, treeiter = self.treeview.get_selection().get_selected()
        if not treeiter:
            return
        qid = model[treeiter][6]
        success, msg = merge_wikidata_entity(
            self.dbstate,
            qid,
            self.target_handle,
            parent=self,
            client=self.client,
        )
        if msg:
            self.status_label.set_text(msg)

    def cb_preview(self) -> None:
        """Open canonical Wikidata URL in browser."""
        model, treeiter = self.treeview.get_selection().get_selected()
        if not treeiter:
            return
        qid = model[treeiter][6]
        url = wikidata_url(qid)
        try:
            webbrowser.open(url)
        except Exception as exc:
            LOG.warning("Could not open URL %s: %s", url, exc)

    def cb_response(self, dialog: Any, response_id: int) -> None:
        """Handle dialog response actions."""
        if response_id == RESPONSE_MERGE:
            self.cb_merge()
        elif response_id == RESPONSE_PREVIEW:
            self.cb_preview()
        elif response_id == RESPONSE_SAVE_CSV:
            db = self.dbstate.db if self.dbstate else None
            msg = save_tree_as_csv(
                self.treeview,
                _("Save Wikidata Results as CSV"),
                results_csv_name("wikidata", db, self.target_handle),
                parent=self,
            )
            if msg:
                self.status_label.set_text(msg)
        elif response_id == Gtk.ResponseType.CLOSE:
            self.destroy()


# ------------------------------------------------------------
#
# Merge runner
#
# ------------------------------------------------------------
def merge_wikidata_entity(
    dbstate: Any,
    qid: str,
    target_handle: PersonHandle | None,
    parent: Any = None,
    client: Any = None,
    status: Callable[[str], None] | None = None,
) -> tuple[bool, str]:
    """
    Load a Wikidata entity and open the GWizard merge comparison dialog.

    :param dbstate: Active database state.
    :param qid: Wikidata Q-identifier.
    :param target_handle: Handle of open target person, or None.
    :param parent: Optional parent window.
    :param client: Optional WikidataInterface.
    :param status: Progress message callback.
    :returns: Tuple of (merged_bool, status_message).
    """
    clean_qid = extract_wikidata_qid(qid)
    if not clean_qid or not is_wikidata_qid(clean_qid):
        return False, _("Invalid Wikidata QID: %s") % qid

    db = getattr(dbstate, "db", None)
    if not db:
        return False, _("No open database available for merge.")

    gwizard = WikidataGWizard(db)
    if not gwizard.run_step(
        "connect",
        query=clean_qid,
        client=client,
        include_relatives=True,
    ):
        return False, _("Could not configure connection to Wikidata.")

    try:
        gwizard.run_step("load")
    except Exception as err:
        LOG.error("Failed to load records from Wikidata for %s: %s", clean_qid, err)
        return False, _("Failed to load records from Wikidata: %s") % str(err)

    source_db = gwizard.context.get("source_db")
    if not source_db or source_db.get_number_of_people() == 0:
        return False, _("No entity data found on Wikidata for '%s'.") % clean_qid

    source_handle: str | None = None
    for h in source_db.iter_person_handles():
        p = source_db.get_person_from_handle(h)
        if get_wikidata_id(p) == clean_qid:
            source_handle = h
            break

    if not source_handle:
        for h in source_db.iter_person_handles():
            source_handle = h
            break

    if not source_handle:
        return (
            False,
            _("Could not resolve source person for '%s'.") % clean_qid,
        )

    from gramps.gui.gwizard.gwizardwikidatamergedialog import (
        WikidataMergeDialog,
    )

    merge_dialog = WikidataMergeDialog(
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

    if response != Gtk.ResponseType.OK:
        return False, ""

    problems = format_link_summary(gwizard.context.get("link_summary", []))
    if problems:
        from gramps.gui.dialog import WarningDialog

        WarningDialog(_("Some relationships were not linked"), problems, parent=parent)

    target_name = ""
    if target_handle:
        tp = db.get_person_from_handle(target_handle)
        if tp:
            target_name = tp.get_primary_name().get_name()

    if target_name:
        return True, (
            _("Successfully merged '%(qid)s' into '%(target)s'.")
            % {"qid": clean_qid, "target": target_name}
        )
    return True, _("Successfully imported '%s' as a new person.") % clean_qid


def run_gwizard_wikidata_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """
    Run the full GWizard Wikidata merge flow.

    :param uistate: Active UI state.
    :param dbstate: Active DB state.
    :param parent: Optional parent window.
    :returns: True on completion.
    """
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

    dialog = WikidataSearchDialog(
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
