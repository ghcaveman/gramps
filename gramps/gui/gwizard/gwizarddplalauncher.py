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
Launcher and search dialog for the GWizard Digital Public Library of America
(DPLA) merge flow.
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
from gramps.gen.gwizard.gwizard_base import RecordQuery, surname_text
from gramps.gen.gwizard.gwizard_filemerge_recordscan import query_for_person
from gramps.gen.gwizard.gwizarddplamatch import (
    MAX_SEARCHED_NICKNAMES,
    QueryNames,
    best_match,
    dominant_us_state,
    dpla_confidence,
    dpla_name_query,
    extract_us_states,
    is_common_surname,
    normalize_state,
    query_names,
    search_window,
)
from gramps.gen.lib import NameType, Person, PlaceType
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizarddplamerge import (
    DplaCatalogInterface,
    DplaGWizard,
    DplaRecordAttacher,
)
from gramps.gui.gwizard.gwizarddplaattachdialog import DplaAttachDialog
from gramps.plugins.tool.gwizard_mediafix_common import SelectableLabel
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    results_csv_name,
    save_tree_as_csv,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

# Search term defaults
SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    # One search covers these too, so they are searched unless unchecked.
    "nickname": True,
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "years": True,
    "state": False,
    "city": False,
}

# TreeView column constants
COL_DATE = 0
COL_TITLE = 1
COL_CREATOR = 2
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
    if not name or "," in name or extract_us_states([name]):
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


def search_status(
    shown: int, total: int, start: str, end: str, state: str, city: str
) -> str:
    """
    Return the status line after a search: how many items DPLA has and
    which filters were on, with a hint when the filters left nothing (DPLA
    leaves out every item without a date or place when those are used).
    """
    filters = []
    if start or end:
        filters.append(_("years %(start)s\u2013%(end)s") % {"start": start, "end": end})
    if state:
        filters.append(_("state %s") % state)
    if city:
        filters.append(_("city %s") % city)
    if total > shown:
        text = ngettext(
            "Showing %(shown)d of %(total)d item",
            "Showing %(shown)d of %(total)d items",
            total,
        ) % {
            "shown": shown,
            "total": total,
        }
    else:
        text = ngettext("Found %d item", "Found %d items", total) % total
    if filters:
        text += " (" + ", ".join(filters) + ")"
    text += "."
    if total == 0 and filters:
        text += " " + _(
            "Items with no date or place recorded are left out when those "
            "filters are ticked; try again with fewer of them."
        )
    return text


def _extract_person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """Extract default search values from a Person object."""
    defaults = {
        "first_name": "",
        "nickname": "",
        "middle_name": "",
        "last_name": "",
        "married_name": "",
        "birth_year": "",
        "death_year": "",
        "state": "",
        "city": "",
        "start_year": "",
        "end_year": "",
        # "1" when most of the person's U.S. places are in that state
        "state_dominant": "",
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
        query = query_for_person(db, person)
        nicknames = query_names(query).nicknames
        defaults["nickname"] = ", ".join(nicknames[:MAX_SEARCHED_NICKNAMES])
        # The most named state fills the box even without a majority.
        states = extract_us_states(list(query.places))
        defaults["state"] = states[0] if states else ""
        if dominant_us_state(list(query.places)):
            defaults["state_dominant"] = "1"
        window = search_window(query)
        if window:
            defaults["start_year"] = str(window[0])
            defaults["end_year"] = str(window[1])

    return defaults


# ------------------------------------------------------------
#
# DplaSearchDialog
#
# ------------------------------------------------------------
class DplaSearchDialog(Gtk.Dialog):
    """Interactive search and merge dialog for DPLA records."""

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        client: DplaCatalogInterface | None = None,
    ) -> None:
        """Initialize the search and merge dialog."""
        Gtk.Dialog.__init__(
            self,
            title=_("GWizard Digital Public Library of America (DPLA) Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(950, 680)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or DplaCatalogInterface()
        self.hits: list[dict[str, Any]] = []
        self.parsed_records: list[dict[str, Any]] = []
        self._search_thread: threading.Thread | None = None

        self.person = (
            self.dbstate.db.get_person_from_handle(target_handle)
            if target_handle
            else None
        )
        self.defaults = _extract_person_search_defaults(self.dbstate.db, self.person)
        self.rec_query: RecordQuery | None = (
            query_for_person(self.dbstate.db, self.person) if self.person else None
        )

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

        # Search terms, in two rows: names, then the rest
        names = self._add_term_row(content)
        self.chk_fn, self.ent_fn = self._add_term(names, 0, _("First Name"))
        self.chk_nn, self.ent_nn = self._add_term(
            names, 1, _("Nickname"), tooltip=self._nickname_tooltip(self.person)
        )
        self.chk_mn, self.ent_mn = self._add_term(names, 2, _("Middle Name"))
        self.chk_ln, self.ent_ln = self._add_term(names, 3, _("Last Name"))
        self.chk_mnm, self.ent_mnm = self._add_term(names, 4, _("Married Name"))

        filters = self._add_term_row(content)
        self._add_years_term(filters, 0)
        self.chk_state, self.ent_state = self._add_term(filters, 1, _("State"))
        self.chk_city, self.ent_city = self._add_term(filters, 2, _("City"))

        self._add_status_row(content)
        self._fill_terms()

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

        col_title = Gtk.TreeViewColumn(_("Title"), r_text, text=COL_TITLE)
        col_title.set_expand(True)
        self.tree_results.append_column(col_title)

        col_creator = Gtk.TreeViewColumn(_("Creator"), r_text, text=COL_CREATOR)
        self.tree_results.append_column(col_creator)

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

        # Lower pane: Excerpt / Description
        vbox_preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_preview = Gtk.Label(
            label=f"<b>{_('Item Description / Details:')}</b>", xalign=0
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

        # Dialog Buttons
        self.btn_close = self.add_button(_("Close"), Gtk.ResponseType.CLOSE)
        self.btn_browser = Gtk.Button(label=_("View in Browser"))
        self.btn_browser.connect("clicked", self.cb_open_browser)
        self.btn_browser.set_sensitive(False)
        self.get_action_area().pack_start(self.btn_browser, False, False, 0)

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

    def _add_term_row(self, content: Any) -> Any:
        """Add an empty row for search terms to the window and return it."""
        row = Gtk.Grid()
        row.set_column_spacing(8)
        row.set_row_spacing(4)
        content.pack_start(row, False, False, 0)
        return row

    def _add_term(
        self, row: Any, column: int, label: str, box: Any = None, tooltip: str = ""
    ) -> tuple[Any, Any]:
        """
        Add a search term to a row: a check button above its box, which is
        greyed out while the term is unchecked. The box is a text box
        unless one is given.

        :returns: The check button and the box.
        """
        check = Gtk.CheckButton(label=label)
        if box is None:
            box = Gtk.Entry()
        box.set_hexpand(True)
        if tooltip:
            check.set_tooltip_text(tooltip)
            box.set_tooltip_text(tooltip)
        check.connect("toggled", self.cb_term_toggled, box)
        row.attach(check, column, 0, 1, 1)
        row.attach(box, column, 1, 1, 1)
        return check, box

    def _add_years_term(self, row: Any, column: int) -> None:
        """Add the Years term, whose box is a first and a last year."""
        self.ent_syear = Gtk.Entry()
        self.ent_eyear = Gtk.Entry()
        years = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for entry in (self.ent_syear, self.ent_eyear):
            entry.set_width_chars(6)
        years.pack_start(self.ent_syear, True, True, 0)
        years.pack_start(Gtk.Label(label="-"), False, False, 0)
        years.pack_start(self.ent_eyear, True, True, 0)
        self.chk_years, self.years_box = self._add_term(
            row, column, _("Years (Start - End)"), years
        )

    def cb_term_toggled(self, check: Any, box: Any) -> None:
        """Let a term's box be used only while its check button is checked."""
        box.set_sensitive(bool(check.get_active()))

    def _add_status_row(self, content: Any) -> None:
        """
        Add the status line under the search terms, with Reset and Search
        at its end.
        """
        self.lbl_status = SelectableLabel(
            label=self.client.usage.summary_text(), can_focus=True
        )
        self.lbl_status.set_halign(Gtk.Align.FILL)
        self.spinner = Gtk.Spinner()

        self.btn_reset = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.btn_reset.set_tooltip_text(
            _(
                "Restore the search terms taken from the target person and "
                "the default selection."
            )
        )
        self.btn_reset.connect("clicked", self.cb_reset_terms)

        self.btn_search = Gtk.Button(label=_("_Search"), use_underline=True)
        self.btn_search.get_style_context().add_class("suggested-action")
        self.btn_search.set_tooltip_text(
            _("Search DPLA using the checked terms above.")
        )
        self.btn_search.connect("clicked", self.cb_search)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(self.lbl_status, True, True, 0)
        for widget in (self.spinner, self.btn_reset, self.btn_search):
            widget.set_valign(Gtk.Align.CENTER)
            row.pack_start(widget, False, False, 0)
        content.pack_start(row, False, False, 0)

    def _fill_terms(self) -> None:
        """
        Fill in the search terms from the target person, and check the ones
        searched by default.
        """
        for check, entry, key in (
            (self.chk_fn, self.ent_fn, "first_name"),
            (self.chk_nn, self.ent_nn, "nickname"),
            (self.chk_mn, self.ent_mn, "middle_name"),
            (self.chk_ln, self.ent_ln, "last_name"),
            (self.chk_mnm, self.ent_mnm, "married_name"),
        ):
            entry.set_text(self.defaults[key])
            check.set_active(SEARCH_TERM_DEFAULTS[key])
        self.ent_syear.set_text(self.defaults["start_year"])
        self.ent_eyear.set_text(self.defaults["end_year"])
        self.chk_years.set_active(
            bool(self.defaults["start_year"] or self.defaults["end_year"])
        )
        # Common surnames are kept to the person's state, as the scan does.
        surnames = [self.defaults["last_name"], self.defaults["married_name"]]
        self.ent_state.set_text(self.defaults["state"])
        self.chk_state.set_active(
            bool(self.defaults["state_dominant"])
            and any(is_common_surname(s) for s in surnames if s)
        )
        self.ent_city.set_text(self.defaults["city"])
        self.chk_city.set_active(False)
        for check, box in (
            (self.chk_fn, self.ent_fn),
            (self.chk_nn, self.ent_nn),
            (self.chk_mn, self.ent_mn),
            (self.chk_ln, self.ent_ln),
            (self.chk_mnm, self.ent_mnm),
            (self.chk_years, self.years_box),
            (self.chk_state, self.ent_state),
            (self.chk_city, self.ent_city),
        ):
            self.cb_term_toggled(check, box)

    def cb_reset_terms(self, _widget: Any = None) -> None:
        """Restore the starting search terms and the default selection."""
        self._fill_terms()

    @staticmethod
    def _nickname_tooltip(_person: Any = None) -> str:
        """Return what the Nickname box is for."""
        return str(
            _(
                "Other first names of the person: nicknames, call names or "
                "alternate names from the Family Tree, separated by commas (at "
                "most two are searched). Checked together with First Name, "
                "records under any of them are found; checked alone, only these "
                "names are searched."
            )
        )

    def first_names(self) -> list[str]:
        """
        Return the first names to search: the First Name and the names in
        the Nickname box, as checked.
        """
        names = [self.ent_fn.get_text()] if self.chk_fn.get_active() else []
        if self.chk_nn.get_active():
            names += self.ent_nn.get_text().split(",")[:MAX_SEARCHED_NICKNAMES]
        return [name for name in dict.fromkeys(n.strip() for n in names) if name]

    def build_query(self) -> tuple[str, str, str, str, str]:
        """
        Collect current form terms. The nicknames, when checked, are more
        first names in the same query, or stand in for an unchecked one.
        """
        givens = self.first_names()
        fn = givens[0] if givens else ""
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""

        surnames = [s for s in (ln, mnm) if s]
        query_text = dpla_name_query(QueryNames(fn, mn.split(), givens[1:], surnames))
        if not query_text:
            # Only part of a name: search the words as they are.
            names = [
                " ".join(p for p in (given, mn, *surnames) if p)
                for given in givens or [""]
            ]
            query_text = names[0]
            if len(names) > 1:
                query_text = " OR ".join(f'"{name}"' for name in names)

        s_yr = self.ent_syear.get_text().strip() if self.chk_years.get_active() else ""
        e_yr = self.ent_eyear.get_text().strip() if self.chk_years.get_active() else ""
        st = self.ent_state.get_text().strip() if self.chk_state.get_active() else ""
        st = normalize_state(st)
        ct = self.ent_city.get_text().strip() if self.chk_city.get_active() else ""

        return query_text, s_yr, e_yr, st, ct

    def cb_search(self, widget: Any) -> None:
        """Execute a background search against DPLA."""
        q_text, s_yr, e_yr, st, ct = self.build_query()
        if not q_text:
            self.lbl_status.set_text(_("Please specify a name to search."))
            return

        self.btn_search.set_sensitive(False)
        self.spinner.start()
        self.store_results.clear()
        self.hits.clear()
        self.parsed_records.clear()
        self.lbl_status.set_text(_("Searching Digital Public Library of America..."))

        def cb_search_worker() -> None:
            """
            Run the DPLA search in the background.
            """
            resp = self.client.search_items(
                query=q_text,
                start_year=s_yr,
                end_year=e_yr,
                state=st,
                city=ct,
                rows=25,
            )

            def cb_search_finish() -> bool:
                """
                Show the search results or the failure message.
                """
                self.spinner.stop()
                self.btn_search.set_sensitive(True)
                if resp is None:
                    self.lbl_status.set_text(
                        _(
                            "Search failed. Check that the DPLA_API_KEY environment variable holds your API key (get a free key at https://pro.dp.la/developers/api-codex)."
                        )
                    )
                    return False

                raw_hits = DplaCatalogInterface.extract_hits(resp)
                self._show_hits(raw_hits)
                total = resp.get("count") if isinstance(resp, dict) else None
                self.lbl_status.set_text(
                    search_status(
                        len(raw_hits),
                        total if isinstance(total, int) else len(raw_hits),
                        s_yr,
                        e_yr,
                        st,
                        ct,
                    )
                    + " "
                    + self.client.usage.summary_text()
                )
                return False

            GLib.idle_add(cb_search_finish)

        self._search_thread = threading.Thread(target=cb_search_worker, daemon=True)
        self._search_thread.start()

    def _show_hits(self, raw_hits: list[dict[str, Any]], select_id: str = "") -> None:
        """Populate tree view with normalized search results."""
        self.store_results.clear()
        self.hits = raw_hits
        self.parsed_records = []

        rec_query = self.rec_query
        rows: list[tuple[float, int, dict[str, Any], str]] = []
        for idx, hit in enumerate(raw_hits):
            parsed = DplaCatalogInterface.parse_record(hit)
            self.parsed_records.append(parsed)
            confidence = -1.0
            m_score_str = "-"
            if rec_query:
                m_res = best_match(rec_query, parsed)
                if m_res.candidate is None:
                    m_score_str = m_res.note or "-"
                else:
                    confidence = dpla_confidence(rec_query, parsed, m_res)
                    m_score_str = f"{confidence:.0f}%"
                    if not m_res.compared_years:
                        m_score_str += f" ({_('name only')})"
            rows.append((confidence, idx, parsed, m_score_str))
        # Most likely first; DPLA's own order breaks ties.
        rows.sort(key=lambda row: (-row[0], row[1]))

        selected_iter = None
        for row in rows:
            idx, parsed, m_score_str = row[1], row[2], row[3]
            loc_str = ", ".join(parsed["city"] + parsed["state"])
            img_avail = _("Yes") if parsed["image_url"] else _("No")

            it = self.store_results.append(
                [
                    parsed["date_str"],
                    parsed["title"],
                    parsed["creator_str"],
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
        """Update description preview when an item is selected."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            self.btn_attach.set_sensitive(False)
            self.btn_merge.set_sensitive(False)
            self.btn_browser.set_sensitive(False)
            self.txt_preview.get_buffer().set_text("")
            return

        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        self.btn_attach.set_sensitive(bool(self.target_handle))
        self.btn_merge.set_sensitive(True)
        self.btn_browser.set_sensitive(bool(parsed.get("web_url")))

        desc = "\n\n".join(parsed.get("description") or [])
        self.txt_preview.get_buffer().set_text(desc or _("(No description available)"))

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_results,
            _("Save DPLA Results as CSV"),
            results_csv_name(
                "dpla",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.lbl_status.set_text(message)

    def cb_open_browser(self, widget: Any) -> None:
        """Open item in web browser."""
        model, it = self.tree_results.get_selection().get_selected()
        if it:
            idx = model.get_value(it, COL_INDEX)
            url = self.parsed_records[idx].get("web_url")
            if url:
                webbrowser.open(url)

    def cb_attach(self, widget: Any | None = None) -> None:
        """Open the record review and attachment dialog."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it or not self.target_handle:
            return
        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        dlg = DplaAttachDialog(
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
        """Open side-by-side merge dialog with in-memory database."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        idx = model.get_value(it, COL_INDEX)
        hit = self.hits[idx]

        wizard = DplaGWizard(self.dbstate.db)
        wizard.connect(
            query=self.ent_fn.get_text() + " " + self.ent_ln.get_text(),
            hits=[hit],
            client=self.client,
        )
        try:
            people = wizard.load()
        except Exception as err:
            self.lbl_status.set_text(_("Could not build merge record: %s") % err)
            return

        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        title = DplaCatalogInterface.parse_record(hit).get("title") or ""
        try:
            dlg = GWizardMergeDialog(
                self.dbstate,
                wizard,
                people[0].handle,
                self.target_handle or None,
                parent=self,
                # A record has no family to merge.
                hidden_sections=("family_relations", "children", "families"),
                incoming_title=_("Incoming DPLA record: %s") % title,
            )
            try:
                dlg.run()
            finally:
                dlg.destroy()
        finally:
            wizard.close()


# ------------------------------------------------------------
#
# Module flow functions
#
# ------------------------------------------------------------
def open_dpla_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: DplaCatalogInterface | None = None,
) -> bool:
    """Open the DPLA window with a record preloaded, ready for review."""
    dialog = DplaSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=person_handle,
        parent=parent,
        client=client,
    )
    parsed = DplaCatalogInterface.parse_record(hit)
    dialog._show_hits([hit], select_id=parsed.get("id", ""))

    def cb_open() -> bool:
        """
        Open the attach step once the window is showing.
        """
        if dialog.btn_attach.get_sensitive():
            dialog.cb_attach()
        return False

    GLib.idle_add(cb_open)
    try:
        dialog.run()
    finally:
        dialog.destroy()
    return True


def run_gwizard_dpla_flow(
    uistate: Any,
    dbstate: Any,
    parent: Any = None,
    client: DplaCatalogInterface | None = None,
) -> bool:
    """Launch the GWizard DPLA merge flow."""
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

    dialog = DplaSearchDialog(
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
