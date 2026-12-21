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
Launcher and search dialog for the GWizard Library of Congress Chronicling
America merge flow.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import re
import threading
import webbrowser
from typing import Any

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
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    surname_text,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import query_for_person
from gramps.gen.gwizard.gwizardlocmatch import (
    best_match,
    match_text,
)
from gramps.gen.lib import NameType, Person, PlaceType
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardlocmerge import (
    LocCatalogInterface,
    LocGWizard,
    LocRecordAttacher,
)
from gramps.gui.gwizard.gwizardlocattachdialog import LocAttachDialog
from gramps.plugins.tool.gwizard_mediafix_common import SelectableLabel
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    OtherNameButton,
    results_csv_name,
    save_tree_as_csv,
)
from gramps.plugins.tool.gwizardlocquerybuilder import normalize_state, primary_state

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

# Search term defaults
SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "years": True,
    "state": False,
    "city": False,
    "title": False,
}

# TreeView column constants
COL_DATE = 0
COL_NEWSPAPER = 1
COL_PAGE = 2
COL_LOCATION = 3
COL_MATCH = 4
COL_IMAGE = 5
COL_ID = 6
COL_INDEX = 7


def _without_nicknames(given: str) -> str:
    """Strip quoted or bracketed nicknames from given names."""
    given = re.sub(r'"[^"]*"|\u201c[^\u201d]*\u201d|\([^)]*\)', " ", given)
    words = [w.strip(".,") for w in given.split()]
    return " ".join(w for w in words if w)


def _married_surname(db: Any, person: Any) -> str:
    """Return a woman's married surname if found in alternate names or families."""
    if not person:
        return ""
    for alt_name in person.get_alternate_names():
        if int(alt_name.get_type()) == NameType.MARRIED:
            married = str(surname_text(alt_name) or "").strip()
            if married:
                return married
    gender = getattr(person, "get_gender", lambda: None)()
    if gender == Person.FEMALE:
        # The most recent family first; a family may have no husband.
        for fam_handle in reversed(person.get_family_handle_list() if db else []):
            fam = db.get_family_from_handle(fam_handle)
            husb_handle = fam.get_father_handle() if fam else None
            if not husb_handle or husb_handle == person.get_handle():
                continue
            husb = db.get_person_from_handle(husb_handle)
            if husb and husb.get_primary_name():
                married = str(surname_text(husb.get_primary_name()) or "").strip()
                if married:
                    return married
    return ""


# Place types whose name is a city to search on.
CITY_PLACE_TYPES = (
    PlaceType.CITY,
    PlaceType.TOWN,
    PlaceType.VILLAGE,
    PlaceType.HAMLET,
    PlaceType.BOROUGH,
    PlaceType.MUNICIPALITY,
)
# Place types inside a city: the city is looked for further up.
INSIDE_CITY_TYPES = (
    PlaceType.STREET,
    PlaceType.NUMBER,
    PlaceType.BUILDING,
    PlaceType.NEIGHBORHOOD,
    PlaceType.FARM,
)
# Places of no type whose name ends in one of these are not cities.
_NOT_CITY_WORDS = ("county", "township", "parish", "district", "ward", "co.")


def _untyped_city(name: str) -> str:
    """
    Return a place name of no type when it reads as a city: one name, not
    a state or a county ("Springfield", not "Montgomery, Pennsylvania").
    """
    low = name.casefold()
    # A state, or a name ending in one ("Bangor Maine"), is not one name.
    if not name or "," in name or primary_state([name]):
        return ""
    if any(low.endswith(word) for word in _NOT_CITY_WORDS):
        return ""
    return name


def _city_name(db: Any, place: Any) -> str:
    """
    Return the city, town or village a place is (or is in, for a street or
    building), by its own name only; "" when the place is not one, such
    as a county or a place written as one name ("Montgomery, Pennsylvania").
    """
    seen: set[str] = set()
    while place is not None and place.get_handle() not in seen:
        seen.add(place.get_handle())
        ptype = int(place.get_type())
        name = str(place.get_name().get_value() or "").strip()
        if ptype in CITY_PLACE_TYPES:
            return name
        if ptype in (PlaceType.UNKNOWN, PlaceType.CUSTOM, PlaceType.LOCALITY):
            return _untyped_city(name)
        if ptype not in INSIDE_CITY_TYPES:
            return ""
        refs = place.get_placeref_list()
        place = db.get_place_from_handle(refs[0].ref) if refs else None
    return ""


def _extract_person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """Extract default search values from a Person object."""
    defaults = {
        "first_name": "",
        "middle_name": "",
        "last_name": "",
        "married_name": "",
        "birth_year": "",
        "death_year": "",
        "state": "",
        "city": "",
        "newspaper_title": "",
    }
    if not person:
        return defaults

    pname = person.get_primary_name()
    if pname:
        fn = _without_nicknames(str(pname.get_first_name() or ""))
        ln = str(surname_text(pname) or "").strip()
        tokens = fn.split()
        if tokens:
            defaults["first_name"] = tokens[0]
            defaults["middle_name"] = " ".join(tokens[1:])
        defaults["last_name"] = ln
    defaults["married_name"] = _married_surname(db, person)

    bref = person.get_birth_ref()
    if bref and db:
        bevt = db.get_event_from_handle(bref.ref)
        if bevt:
            bdate = bevt.get_date_object()
            if bdate and bdate.get_year() > 0:
                defaults["birth_year"] = str(bdate.get_year())
            p_handle = bevt.get_place_handle()
            if p_handle:
                place = db.get_place_from_handle(p_handle)
                if place:
                    defaults["city"] = _city_name(db, place)

    dref = person.get_death_ref()
    if dref and db:
        devt = db.get_event_from_handle(dref.ref)
        if devt:
            ddate = devt.get_date_object()
            if ddate and ddate.get_year() > 0:
                defaults["death_year"] = str(ddate.get_year())

    if db:
        # The state the person's places name most often fills the box.
        defaults["state"] = primary_state(list(query_for_person(db, person).places))

    return defaults


# ------------------------------------------------------------
#
# LocSearchDialog
#
# ------------------------------------------------------------
class LocSearchDialog(Gtk.Dialog):
    """Interactive search and merge dialog for Chronicling America newspapers."""

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        client: LocCatalogInterface | None = None,
    ) -> None:
        """Initialize the search and merge dialog."""
        Gtk.Dialog.__init__(
            self,
            title=_("GWizard Chronicling America (Library of Congress) Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(950, 680)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or LocCatalogInterface()
        self.hits: list[dict[str, Any]] = []
        self.parsed_records: list[dict[str, Any]] = []
        self._search_thread: threading.Thread | None = None

        self.person = (
            self.dbstate.db.get_person_from_handle(target_handle)
            if target_handle
            else None
        )
        self.defaults = _extract_person_search_defaults(self.dbstate.db, self.person)

        self._build_ui()

    def _build_ui(self) -> None:
        """Construct GTK layout widgets."""
        content = self.get_content_area()
        content.set_spacing(8)
        content.set_margin_top(8)
        content.set_margin_bottom(8)
        content.set_margin_start(10)
        content.set_margin_end(10)

        # Target person banner
        if self.person:
            pname = self.person.get_primary_name()
            p_display = pname.get_name() if pname else _("Unknown")
            lbl_banner = Gtk.Label(xalign=0)
            lbl_banner.set_markup(
                f"<b>{_('Target Person:')}</b> {GLib.markup_escape_text(p_display)}"
            )
            content.pack_start(lbl_banner, False, False, 0)

        # Search parameters frame
        frame_params = Gtk.Frame(label=_("Search Historic Newspapers"))
        vbox_params = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        vbox_params.set_margin_top(6)
        vbox_params.set_margin_bottom(6)
        vbox_params.set_margin_start(8)
        vbox_params.set_margin_end(8)
        frame_params.add(vbox_params)
        content.pack_start(frame_params, False, False, 0)

        # Row 1: First name, Middle name, Last name, Married name
        grid_names = Gtk.Grid()
        grid_names.set_column_spacing(10)
        grid_names.set_row_spacing(4)

        self.chk_fn = Gtk.CheckButton(label=_("First Name:"))
        self.chk_fn.set_active(SEARCH_TERM_DEFAULTS["first_name"])
        self.ent_fn = Gtk.Entry(text=self.defaults["first_name"])
        grid_names.attach(self.chk_fn, 0, 0, 1, 1)
        grid_names.attach(self.ent_fn, 1, 0, 1, 1)

        self.chk_mn = Gtk.CheckButton(label=_("Middle Name:"))
        self.chk_mn.set_active(SEARCH_TERM_DEFAULTS["middle_name"])
        self.ent_mn = Gtk.Entry(text=self.defaults["middle_name"])
        grid_names.attach(self.chk_mn, 2, 0, 1, 1)
        grid_names.attach(self.ent_mn, 3, 0, 1, 1)

        self.chk_ln = Gtk.CheckButton(label=_("Last Name:"))
        self.chk_ln.set_active(SEARCH_TERM_DEFAULTS["last_name"])
        self.ent_ln = Gtk.Entry(text=self.defaults["last_name"])
        grid_names.attach(self.chk_ln, 4, 0, 1, 1)
        grid_names.attach(self.ent_ln, 5, 0, 1, 1)

        self.chk_mnm = Gtk.CheckButton(label=_("Married Name:"))
        self.chk_mnm.set_active(SEARCH_TERM_DEFAULTS["married_name"])
        self.ent_mnm = Gtk.Entry(text=self.defaults["married_name"])
        grid_names.attach(self.chk_mnm, 6, 0, 1, 1)
        grid_names.attach(self.ent_mnm, 7, 0, 1, 1)

        # Under the First Name box, for someone known by another first name.
        self.other_name = OtherNameButton(self.ent_fn, self.chk_fn, self.chk_mn)
        self.other_name.set_person(self.person, self.defaults["first_name"])
        grid_names.attach(self.other_name.widget, 1, 1, 1, 1)

        vbox_params.pack_start(grid_names, False, False, 0)

        # Row 2: Years, State, City, Newspaper title
        grid_filters = Gtk.Grid()
        grid_filters.set_column_spacing(10)
        grid_filters.set_row_spacing(4)

        self.chk_years = Gtk.CheckButton(label=_("Years (Start - End):"))
        has_years = bool(self.defaults["birth_year"] or self.defaults["death_year"])
        self.chk_years.set_active(has_years)
        self.ent_syear = Gtk.Entry(text=self.defaults["birth_year"])
        self.ent_syear.set_width_chars(6)
        lbl_dash = Gtk.Label(label="-")
        e_year = (
            str(int(self.defaults["death_year"]) + 5)
            if self.defaults["death_year"]
            else ""
        )
        self.ent_eyear = Gtk.Entry(text=e_year)
        self.ent_eyear.set_width_chars(6)

        hbox_y = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        hbox_y.pack_start(self.ent_syear, False, False, 0)
        hbox_y.pack_start(lbl_dash, False, False, 0)
        hbox_y.pack_start(self.ent_eyear, False, False, 0)

        grid_filters.attach(self.chk_years, 0, 0, 1, 1)
        grid_filters.attach(hbox_y, 1, 0, 1, 1)

        self.chk_state = Gtk.CheckButton(label=_("State:"))
        self.chk_state.set_active(False)
        self.ent_state = Gtk.Entry(text=self.defaults["state"])
        grid_filters.attach(self.chk_state, 2, 0, 1, 1)
        grid_filters.attach(self.ent_state, 3, 0, 1, 1)

        self.chk_city = Gtk.CheckButton(label=_("City:"))
        self.chk_city.set_active(False)
        self.ent_city = Gtk.Entry(text=self.defaults["city"])
        grid_filters.attach(self.chk_city, 4, 0, 1, 1)
        grid_filters.attach(self.ent_city, 5, 0, 1, 1)

        self.chk_title = Gtk.CheckButton(label=_("Newspaper Title:"))
        self.chk_title.set_active(False)
        self.ent_title = Gtk.Entry(text="")
        grid_filters.attach(self.chk_title, 6, 0, 1, 1)
        grid_filters.attach(self.ent_title, 7, 0, 1, 1)

        vbox_params.pack_start(grid_filters, False, False, 0)

        # Row 3: Operator & Search Button
        hbox_action = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.chk_phrase = Gtk.CheckButton(label=_("Search as exact phrase"))
        self.chk_phrase.set_active(True)
        hbox_action.pack_start(self.chk_phrase, False, False, 0)

        self.btn_search = Gtk.Button(label=_("Search Chronicling America"))
        self.btn_search.connect("clicked", self.cb_search)
        hbox_action.pack_end(self.btn_search, False, False, 0)

        self.spinner = Gtk.Spinner()
        hbox_action.pack_end(self.spinner, False, False, 0)

        vbox_params.pack_start(hbox_action, False, False, 0)

        # Results Paned view
        vpaned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        vpaned.set_position(280)
        content.pack_start(vpaned, True, True, 0)

        # Results TreeView
        self.store_results = Gtk.ListStore(str, str, str, str, str, str, str, int)
        self.tree_results = Gtk.TreeView(model=self.store_results)
        # The selection, not the cursor: selecting the first result from code
        # does not move the cursor, which left the buttons disabled.
        self.tree_results.get_selection().connect("changed", self.cb_result_selected)

        r_text = Gtk.CellRendererText()
        col_date = Gtk.TreeViewColumn(_("Date"), r_text, text=COL_DATE)
        col_date.set_sort_column_id(COL_DATE)
        self.tree_results.append_column(col_date)

        col_paper = Gtk.TreeViewColumn(_("Newspaper"), r_text, text=COL_NEWSPAPER)
        col_paper.set_expand(True)
        self.tree_results.append_column(col_paper)

        col_page = Gtk.TreeViewColumn(_("Page"), r_text, text=COL_PAGE)
        self.tree_results.append_column(col_page)

        col_loc = Gtk.TreeViewColumn(_("Location"), r_text, text=COL_LOCATION)
        self.tree_results.append_column(col_loc)

        col_match = Gtk.TreeViewColumn(_("Match"), r_text, text=COL_MATCH)
        self.tree_results.append_column(col_match)

        col_img = Gtk.TreeViewColumn(_("Image"), r_text, text=COL_IMAGE)
        self.tree_results.append_column(col_img)

        scrolled_results = Gtk.ScrolledWindow()
        scrolled_results.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_results.add(self.tree_results)
        vpaned.pack1(scrolled_results, True, False)

        # Lower pane: Excerpt / Snippet
        vbox_preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_preview = Gtk.Label(
            label=f"<b>{_('Article Snippet / Transcription:')}</b>", xalign=0
        )
        lbl_preview.set_use_markup(True)
        vbox_preview.pack_start(lbl_preview, False, False, 0)

        self.txt_preview = Gtk.TextView()
        self.txt_preview.set_editable(False)
        self.txt_preview.set_wrap_mode(Gtk.WrapMode.WORD)
        scrolled_preview = Gtk.ScrolledWindow()
        scrolled_preview.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_preview.add(self.txt_preview)
        vbox_preview.pack_start(scrolled_preview, True, True, 0)
        vpaned.pack2(vbox_preview, False, False)

        # Status & usage footer
        self.lbl_status = SelectableLabel(
            label=self.client.usage.summary_text(),
            can_focus=True,
            max_width_chars=80,
        )
        content.pack_start(self.lbl_status, False, False, 0)

        # Dialog Buttons
        self.btn_close = self.add_button(_("Close"), Gtk.ResponseType.CLOSE)
        self.btn_browser = Gtk.Button(label=_("View in Browser"))
        self.btn_browser.connect("clicked", self.cb_open_browser)
        self.btn_browser.set_sensitive(False)
        self.get_action_area().pack_start(self.btn_browser, False, False, 0)

        self.btn_preview = Gtk.Button(label=_("Preview..."))
        self.btn_preview.set_tooltip_text(
            _(
                "Look at the page at full size before merging or attaching it. "
                "Nothing is added to your tree or media folder."
            )
        )
        self.btn_preview.connect("clicked", self.cb_preview)
        self.btn_preview.set_sensitive(False)
        self.get_action_area().pack_start(self.btn_preview, False, False, 0)

        self.btn_merge = Gtk.Button(label=_("Merge"))
        self.btn_merge.connect("clicked", self.cb_merge)
        self.btn_merge.set_sensitive(False)
        self.get_action_area().pack_start(self.btn_merge, False, False, 0)

        self.btn_attach = Gtk.Button(label=_("Review & Attach"))
        self.btn_attach.connect("clicked", self.cb_attach)
        self.btn_attach.set_sensitive(False)
        self.get_action_area().pack_start(self.btn_attach, False, False, 0)

        self.btn_save_csv = Gtk.Button(label=_("Save as CSV..."))
        self.btn_save_csv.set_tooltip_text(_("Save the results table as a CSV file."))
        self.btn_save_csv.connect("clicked", self.cb_save_csv)
        self.get_action_area().pack_start(self.btn_save_csv, False, False, 0)

        self.show_all()

    def build_query(self) -> tuple[str, str, str, str, str, str, str]:
        """Collect current form terms and build query parameters."""
        fn = self.ent_fn.get_text().strip() if self.chk_fn.get_active() else ""
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""

        surname = mnm or ln
        names = [p for p in (fn, mn, surname) if p]
        query_text = " ".join(names)

        s_yr = self.ent_syear.get_text().strip() if self.chk_years.get_active() else ""
        e_yr = self.ent_eyear.get_text().strip() if self.chk_years.get_active() else ""
        st = self.ent_state.get_text().strip() if self.chk_state.get_active() else ""
        st = normalize_state(st)
        ct = self.ent_city.get_text().strip() if self.chk_city.get_active() else ""
        tp = self.ent_title.get_text().strip() if self.chk_title.get_active() else ""
        ops = "PHRASE" if self.chk_phrase.get_active() else "AND"

        return query_text, s_yr, e_yr, st, ct, tp, ops

    def cb_search(self, widget: Any) -> None:
        """Execute a background search against Chronicling America."""
        q_text, s_yr, e_yr, st, ct, tp, ops = self.build_query()
        if not q_text and not tp:
            self.lbl_status.set_text(
                _("Please specify a name or newspaper title to search.")
            )
            return

        self.btn_search.set_sensitive(False)
        self.spinner.start()
        self.store_results.clear()
        self.hits.clear()
        self.parsed_records.clear()
        self.lbl_status.set_text(
            _("Searching Library of Congress Chronicling America...")
        )

        def cb_search_worker() -> None:
            """
            Run the newspaper search in the background.
            """
            resp = self.client.search_pages(
                query=q_text,
                start_year=s_yr,
                end_year=e_yr,
                state=st,
                city=ct,
                newspaper_title=tp,
                rows=25,
                ops=ops,
            )

            def cb_search_finish() -> bool:
                """
                Show the search results or the failure message.
                """
                self.spinner.stop()
                self.btn_search.set_sensitive(True)
                if resp is None:
                    self.lbl_status.set_text(
                        _("Search failed or timed out. Please try again.")
                    )
                    return False

                raw_hits = LocCatalogInterface.extract_hits(resp)
                self._show_hits(raw_hits)
                self.lbl_status.set_text(
                    ngettext(
                        "Found %(count)d page. %(usage)s",
                        "Found %(count)d pages. %(usage)s",
                        len(raw_hits),
                    )
                    % {
                        "count": len(raw_hits),
                        "usage": self.client.usage.summary_text(),
                    }
                )
                return False

            GLib.idle_add(cb_search_finish)

        self._search_thread = threading.Thread(target=cb_search_worker, daemon=True)
        self._search_thread.start()

    def _show_hits(self, raw_hits: list[dict[str, Any]], select_id: str = "") -> None:
        """Populate the tree view with normalized search results."""
        self.store_results.clear()
        self.parsed_records = []

        rec_query: RecordQuery | None = None
        if self.person:
            rec_query = query_for_person(self.dbstate.db, self.person)

        rows: list[tuple[float, int, dict[str, Any], str]] = []
        for idx, hit in enumerate(raw_hits):
            parsed = LocCatalogInterface.parse_record(hit)
            score = -1.0
            m_score_str = "-"
            if rec_query:
                m_res = best_match(rec_query, parsed)
                score = m_res.score if m_res.candidate is not None else -1.0
                m_score_str = match_text(m_res)
                parsed["match_snippet"] = (
                    m_res.candidate.snippet if m_res.candidate is not None else ""
                )
            rows.append((score, idx, parsed, m_score_str))
        # Best matches first; loc.gov's own order breaks ties.
        rows.sort(key=lambda row: (-row[0], row[1]))
        self.hits = [raw_hits[row[1]] for row in rows]

        selected_iter = None
        for idx, (_score, _orig, parsed, m_score_str) in enumerate(rows):
            self.parsed_records.append(parsed)

            loc_str = ", ".join(parsed["city"] + parsed["state"])
            img_avail = _("Yes") if parsed["image_url"] else _("No")

            it = self.store_results.append(
                [
                    parsed["date_str"],
                    parsed["newspaper_title"],
                    f"Page {parsed['page']}",
                    loc_str,
                    m_score_str,
                    img_avail,
                    parsed["id"],
                    idx,
                ]
            )
            if select_id and parsed["id"] == select_id:
                selected_iter = it

        if selected_iter:
            self.tree_results.get_selection().select_iter(selected_iter)
        elif len(self.store_results) > 0:
            self.tree_results.get_selection().select_path(Gtk.TreePath.new_first())

    def cb_result_selected(self, _selection: Any) -> None:
        """Update excerpt preview when a record is selected."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            self.btn_attach.set_sensitive(False)
            self.btn_merge.set_sensitive(False)
            self.btn_browser.set_sensitive(False)
            self.btn_preview.set_sensitive(False)
            self.txt_preview.get_buffer().set_text("")
            return

        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        self.btn_attach.set_sensitive(bool(self.target_handle))
        self.btn_merge.set_sensitive(True)
        self.btn_browser.set_sensitive(bool(parsed.get("web_url")))
        self.btn_preview.set_sensitive(bool(parsed.get("digital_objects")))

        parts = []
        if parsed.get("match_snippet"):
            parts.append(_("Text around the name:") + "\n" + parsed["match_snippet"])
        parts.extend(parsed.get("ocr_text") or [])
        self.txt_preview.get_buffer().set_text(
            "\n\n".join(parts) or _("(No OCR excerpt available)")
        )

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_results,
            _("Save Library of Congress Results as CSV"),
            results_csv_name(
                "libraryofcongress",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.lbl_status.set_text(message)

    def cb_open_browser(self, widget: Any) -> None:
        """Open the persistent article URL in default web browser."""
        model, it = self.tree_results.get_selection().get_selected()
        if it:
            idx = model.get_value(it, COL_INDEX)
            url = self.parsed_records[idx].get("web_url")
            if url:
                webbrowser.open(url)

    def cb_preview(self, _widget: Any = None) -> None:
        """Look at the selected page at full size, without merging anything."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        parsed = self.parsed_records[model.get_value(it, COL_INDEX)]
        objects = parsed.get("digital_objects") or []
        if not objects:
            return
        # The page's text comes with the search result, when loc.gov sends
        # it: finding the name in it takes no request.
        page_text = "\n".join(parsed.get("full_text") or [])

        from gramps.gui.gwizard.gwizard_filemerge_imagepreview import (
            ImagePreviewDialog,
            PreviewImage,
        )

        ImagePreviewDialog(
            [
                PreviewImage(item["url"], item["filename"], item["size"])
                for item in objects
            ],
            title=_("%(newspaper)s, %(date)s, Page %(page)s")
            % {
                "newspaper": parsed["newspaper_title"],
                "date": parsed["date_str"],
                "page": parsed["page"],
            },
            page_url=parsed.get("web_url") or "",
            load_texts=(lambda: [page_text]) if page_text else None,
            given=self.ent_fn.get_text().strip(),
            surnames=[self.ent_ln.get_text(), self.ent_mnm.get_text()],
            parent=self,
            uistate=self.uistate,
        ).run_preview()

    def cb_attach(self, widget: Any | None = None) -> None:
        """Open the record review and attachment dialog."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it or not self.target_handle:
            return
        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        dlg = LocAttachDialog(
            uistate=self.uistate,
            dbstate=self.dbstate,
            person_handle=self.target_handle,
            parsed=parsed,
            parent=self,
        )
        try:
            if dlg.run() == Gtk.ResponseType.OK and dlg.result:
                self.lbl_status.set_text(_("Record successfully attached to person."))
        finally:
            dlg.destroy()

    def cb_merge(self, widget: Any) -> None:
        """Open the side-by-side merge window for the selected page."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        idx = model.get_value(it, COL_INDEX)
        hit = self.hits[idx]
        person: dict[str, Any] = {
            "given": self.ent_fn.get_text().strip(),
            "surname": self.ent_ln.get_text().strip(),
        }
        if self.person:
            best = best_match(
                query_for_person(self.dbstate.db, self.person),
                self.parsed_records[idx],
            )
            if best.candidate is not None:
                person = {
                    "given": best.candidate.given,
                    "middle": best.candidate.middle,
                    "surname": best.candidate.surname,
                    "birth_year": best.candidate.birth_year,
                    "death_year": best.candidate.death_year,
                    "snippet": best.candidate.snippet,
                }
        try:
            open_loc_merge(
                self.dbstate,
                self.target_handle,
                hit,
                person,
                parent=self,
                client=self.client,
            )
        except Exception as err:
            LOG.warning("Could not open the LOC merge", exc_info=True)
            self.lbl_status.set_text(_("Could not build merge record: %s") % err)


# ------------------------------------------------------------
#
# Module flow functions
#
# ------------------------------------------------------------
def candidate_person(candidate: RecordCandidate, snippet: str = "") -> dict[str, Any]:
    """Return the person a page shows, as LocGWizard's ``person`` details."""
    return {
        "given": candidate.given,
        "middle": candidate.middle,
        "surname": candidate.surnames[0] if candidate.surnames else "",
        "birth_year": candidate.birth_years[0] if candidate.birth_years else None,
        "death_year": candidate.death_years[0] if candidate.death_years else None,
        "snippet": snippet,
    }


def open_loc_merge(
    dbstate: Any,
    person_handle: PersonHandle | None,
    hit: dict[str, Any],
    person: dict[str, Any],
    parent: Any = None,
    client: LocCatalogInterface | None = None,
) -> bool:
    """
    Open the side-by-side merge window: the person as the newspaper page
    shows them (with the page cited) against person_handle.
    """
    from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

    wizard = LocGWizard(dbstate.db)
    name = " ".join(str(person.get(key) or "") for key in ("given", "surname")).strip()
    wizard.connect(query=name, hits=[hit], person=person, client=client)
    people = wizard.load()
    parsed = LocCatalogInterface.parse_record(hit)
    dlg = GWizardMergeDialog(
        dbstate,
        wizard,
        people[0].handle,
        person_handle or None,
        parent=parent,
        hidden_sections=("family_relations", "children", "families"),
        incoming_title=_("Library of Congress: %s")
        % ", ".join(
            p for p in (parsed.get("newspaper_title"), parsed.get("date_str")) if p
        ),
    )
    try:
        dlg.run()
    finally:
        dlg.destroy()
    return True


def open_loc_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: LocCatalogInterface | None = None,
    candidate: RecordCandidate | None = None,
    snippet: str = "",
) -> bool:
    """
    Open the merge window for a page found by the Multi-Archive Record
    Scan. ``candidate`` is the person the scan read from the page.
    """
    if candidate is not None:
        person = candidate_person(candidate, snippet)
    else:
        db_person = dbstate.db.get_person_from_handle(person_handle)
        query = query_for_person(dbstate.db, db_person)
        person = {"given": query.given, "surname": (query.surnames or [""])[0]}
    return open_loc_merge(
        dbstate, person_handle, hit, person, parent=parent, client=client
    )


def run_gwizard_loc_flow(
    uistate: Any,
    dbstate: Any,
    parent: Any = None,
    client: LocCatalogInterface | None = None,
) -> bool:
    """
    Launch the GWizard Library of Congress Chronicling America merge flow.

    :param uistate: Active Gramps UI state manager.
    :param dbstate: Active Gramps database state manager.
    :param parent: Parent window.
    :param client: Optional client instance.
    :returns: True on completion.
    """
    if parent is None:
        try:
            parent = uistate.window
        except Exception:
            parent = None

    active_handle: PersonHandle | None = None
    try:
        active_handle = uistate.get_active("Person")
    except Exception:
        active_handle = None

    dialog = LocSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=active_handle,
        parent=parent,
        client=client,
    )
    try:
        dialog.run()
    finally:
        dialog.destroy()
    return True
