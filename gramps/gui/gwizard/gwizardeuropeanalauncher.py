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
Launcher and search dialog for the GWizard Europeana merge flow.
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
from gramps.gen.gwizard.gwizardeuropeanamatch import (
    best_match,
    european_towns,
    match_reasons,
    match_text,
)
from gramps.gen.lib import NameType, Person
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardeuropeanamerge import (
    EuropeanaCatalogInterface,
    EuropeanaGWizard,
    EuropeanaRecordAttacher,
)
from gramps.gui.gwizard.gwizardeuropeanaattachdialog import EuropeanaAttachDialog
from gramps.gui.gwizard.gwizardeuropeanatranslatebar import (
    TranslateBar,
    text_with_translation,
)
from gramps.plugins.tool.gwizardeuropeanaquerybuilder import (
    MAX_TOWNS,
    name_query,
    search_given_forms,
    town_query,
)
from gramps.plugins.tool.gwizard_mediafix_common import SelectableLabel
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    OtherNameButton,
    results_csv_name,
    save_tree_as_csv,
)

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
    "country": False,
}

# TreeView column constants
COL_DATE = 0
COL_TITLE = 1
COL_CREATOR = 2
COL_COUNTRY = 3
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


def _extract_person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """Extract default search values from a Person object."""
    defaults = {
        "first_name": "",
        "middle_name": "",
        "last_name": "",
        "married_name": "",
        "birth_year": "",
        "death_year": "",
        "country": "",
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

    dref = person.get_death_ref()
    if dref and db:
        devt = db.get_event_from_handle(dref.ref)
        if devt:
            ddate = devt.get_date_object()
            if ddate and ddate.get_year() > 0:
                defaults["death_year"] = str(ddate.get_year())

    return defaults


# ------------------------------------------------------------
#
# EuropeanaSearchDialog
#
# ------------------------------------------------------------
class EuropeanaSearchDialog(Gtk.Dialog):
    """Interactive search and merge dialog for Europeana cultural heritage records."""

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        client: EuropeanaCatalogInterface | None = None,
    ) -> None:
        """Initialize search and merge dialog."""
        Gtk.Dialog.__init__(
            self,
            title=_("GWizard Europeana Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(950, 680)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or EuropeanaCatalogInterface()
        self.hits: list[dict[str, Any]] = []
        self.parsed_records: list[dict[str, Any]] = []
        self.match_notes: list[str] = []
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
        frame_params = Gtk.Frame(label=_("Search Europeana Cultural Heritage"))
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

        # Row 2: Years, Country, Media type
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
            str(int(self.defaults["death_year"]) + 20)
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

        self.chk_country = Gtk.CheckButton(label=_("Country:"))
        self.chk_country.set_active(False)
        self.ent_country = Gtk.Entry(text="")
        grid_filters.attach(self.chk_country, 2, 0, 1, 1)
        grid_filters.attach(self.ent_country, 3, 0, 1, 1)

        lbl_type = Gtk.Label(label=_("Media Type:"), xalign=0)
        self.cb_type = Gtk.ComboBoxText()
        self.cb_type.append("", _("All types"))
        self.cb_type.append("TEXT", _("Texts / Books"))
        self.cb_type.append("IMAGE", _("Images / Portraits"))
        self.cb_type.set_active(0)
        grid_filters.attach(lbl_type, 4, 0, 1, 1)
        grid_filters.attach(self.cb_type, 5, 0, 1, 1)

        vbox_params.pack_start(grid_filters, False, False, 0)

        # Row 3: Action & Search Button
        hbox_action = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.btn_search = Gtk.Button(label=_("Search Europeana"))
        self.btn_search.connect("clicked", self.cb_search)
        hbox_action.pack_end(self.btn_search, False, False, 0)

        self.spinner = Gtk.Spinner()
        hbox_action.pack_end(self.spinner, False, False, 0)

        vbox_params.pack_start(hbox_action, False, False, 0)

        # Results Paned view
        vpaned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        vpaned.set_position(230)
        content.pack_start(vpaned, True, True, 0)

        # Results TreeView
        self.store_results = Gtk.ListStore(str, str, str, str, str, str, str, int)
        self.tree_results = Gtk.TreeView(model=self.store_results)
        # The selection, not the cursor: selecting the first result from code
        # does not move the cursor, which left the buttons disabled.
        self.tree_results.get_selection().connect("changed", self.cb_result_selected)

        def add_column(
            title: str, column: int, width: int = 0, expand: bool = False
        ) -> Gtk.TreeViewColumn:
            """
            Add a column; long texts are cut short ("...") so that every
            column stays in view. The full text is in the details below.
            """
            renderer = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(title, renderer, text=column)
            col.set_resizable(True)
            if width:
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width(width)
                col.set_min_width(80)
            col.set_expand(expand)
            self.tree_results.append_column(col)
            return col

        add_column(_("Date/Year"), COL_DATE).set_sort_column_id(COL_DATE)
        add_column(_("Match"), COL_MATCH)
        add_column(_("Title"), COL_TITLE, width=420, expand=True)
        add_column(_("Creator"), COL_CREATOR, width=200)
        add_column(_("Country"), COL_COUNTRY, width=110)
        add_column(_("Preview"), COL_IMAGE)
        self.tree_results.set_tooltip_column(COL_TITLE)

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

        self.translate_bar = TranslateBar(self.cb_translated, self.cb_status)
        vbox_preview.pack_start(self.translate_bar.box, False, False, 0)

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
                "Look at the record's image before merging or attaching it. "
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

    def build_query(self) -> tuple[str, str, str, str, str]:
        """
        Collect current form terms. The name is searched given name first
        and surname first, and in its other-language forms ("Luigi Rossi"
        OR "Rossi Luigi" OR "Louis Rossi" ...), as catalogues write it.
        """
        fn = self.ent_fn.get_text().strip() if self.chk_fn.get_active() else ""
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""

        surname = mnm or ln
        if fn and surname:
            forms = search_given_forms(fn, mn)
            if mn:
                # The middle name was asked for: keep it in every form.
                forms = [f"{fn} {mn}"] + [f for f in forms if " " in f]
            query_text = name_query(forms, surname)
        else:
            names = [p for p in (fn, mn, surname) if p]
            query_text = f'"{" ".join(names)}"' if names else ""

        s_yr = self.ent_syear.get_text().strip() if self.chk_years.get_active() else ""
        e_yr = self.ent_eyear.get_text().strip() if self.chk_years.get_active() else ""
        country = (
            self.ent_country.get_text().strip() if self.chk_country.get_active() else ""
        )
        itype = self.cb_type.get_active_id() or ""

        return query_text, s_yr, e_yr, country, itype

    def _town_search(self) -> tuple[str, list[str]]:
        """
        Return the fallback query the Record Scan also uses: the surname with
        the person's European towns (empty without a surname or towns), and
        those towns.
        """
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""
        surname = mnm or ln
        query = self._record_query()
        towns = european_towns(list(query.places)) if query is not None else []
        if not (surname and towns):
            return "", []
        return town_query(surname, towns), towns[:MAX_TOWNS]

    def cb_search(self, widget: Any) -> None:
        """
        Execute a background search against Europeana: the name first and,
        when that finds nothing, the surname with the person's European
        towns, as the Record Scan does.
        """
        q_text, s_yr, e_yr, country, itype = self.build_query()
        if not q_text:
            self.lbl_status.set_text(_("Please specify a name to search."))
            return
        town_text, towns = self._town_search()

        self.btn_search.set_sensitive(False)
        self.spinner.start()
        self.store_results.clear()
        self.hits.clear()
        self.parsed_records.clear()
        self.lbl_status.set_text(_("Searching Europeana Cultural Heritage..."))

        def search(text: str) -> dict[str, Any] | None:
            """
            Run one Europeana search with the dialog's filters.
            """
            return self.client.search_records(
                query=text,
                start_year=s_yr,
                end_year=e_yr,
                country=country,
                item_type=itype,
                rows=25,
            )

        def cb_search_worker() -> None:
            """
            Search in the background, retrying by town if nothing is found.
            """
            resp = search(q_text)
            by_town = False
            if (
                resp is not None
                and town_text
                and not EuropeanaCatalogInterface.extract_hits(resp)
            ):
                town_resp = search(town_text)
                if town_resp is not None:
                    resp, by_town = town_resp, True

            def cb_search_finish() -> bool:
                """
                Show the search results or the failure message.
                """
                self.spinner.stop()
                self.btn_search.set_sensitive(True)
                if resp is None:
                    self.lbl_status.set_text(
                        _(
                            "Search failed. Check that the EUROPEANA_API_KEY environment variable holds your API key (get a free key at https://pro.europeana.eu/page/get-api)."
                        )
                    )
                    return False

                raw_hits = EuropeanaCatalogInterface.extract_hits(resp)
                self._show_hits(raw_hits)
                if by_town:
                    found = ngettext(
                        "No records with the name; found %(count)d naming "
                        "the surname with %(towns)s.",
                        "No records with the name; found %(count)d naming "
                        "the surname with %(towns)s.",
                        len(raw_hits),
                    ) % {"count": len(raw_hits), "towns": ", ".join(towns)}
                else:
                    found = ngettext(
                        "Found %d record.", "Found %d records.", len(raw_hits)
                    ) % len(raw_hits)
                self.lbl_status.set_text(f"{found} {self.client.usage.summary_text()}")
                return False

            GLib.idle_add(cb_search_finish)

        self._search_thread = threading.Thread(target=cb_search_worker, daemon=True)
        self._search_thread.start()

    def _record_query(self) -> RecordQuery | None:
        """
        Return the person's details for scoring: names (with married
        surnames), years, gender, parents and places, as the Record Scan
        uses them; None without a person.
        """
        if not self.person:
            return None
        try:
            return query_for_person(self.dbstate.db, self.person)
        except Exception:
            LOG.warning("Could not read the person's details", exc_info=True)
        pname = self.person.get_primary_name()
        fn = str(pname.get_first_name() or "") if pname else ""
        ln = str(surname_text(pname) or "") if pname else ""
        return RecordQuery(
            given=fn.split()[0] if fn else "",
            middle=" ".join(fn.split()[1:]),
            surnames=[ln] if ln else [],
            birth_year=int(self.defaults["birth_year"] or 0) or None,
            death_year=int(self.defaults["death_year"] or 0) or None,
        )

    def _show_hits(self, raw_hits: list[dict[str, Any]], select_id: str = "") -> None:
        """Populate tree view with normalized search results."""
        self.store_results.clear()
        self.hits = raw_hits
        self.parsed_records = []
        self.match_notes = []

        rec_query = self._record_query()

        rows = []
        for idx, hit in enumerate(raw_hits):
            parsed = EuropeanaCatalogInterface.parse_record(hit)
            self.parsed_records.append(parsed)
            m_res = best_match(rec_query, parsed) if rec_query else None
            self.match_notes.append(match_reasons(m_res) if m_res else "")
            rows.append((m_res.score if m_res else 0.0, idx, parsed, m_res))
        # Best matches first; Europeana's own order among equal scores.
        rows.sort(key=lambda row: (-row[0], row[1]))

        selected_iter = None
        for _score, idx, parsed, m_res in rows:
            country_str = ", ".join(parsed["country"])
            img_avail = _("Yes") if parsed["image_url"] else _("No")
            m_score_str = match_text(m_res) if m_res else "-"

            it = self.store_results.append(
                [
                    parsed["date_str"],
                    parsed["title"],
                    parsed["creator_str"],
                    country_str,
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
            self.btn_preview.set_sensitive(False)
            self.txt_preview.get_buffer().set_text("")
            self.translate_bar.set_record(None)
            return

        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        self.btn_attach.set_sensitive(bool(self.target_handle))
        self.btn_merge.set_sensitive(True)
        self.btn_browser.set_sensitive(bool(parsed.get("web_url")))
        self.btn_preview.set_sensitive(bool(parsed.get("digital_objects")))
        self.translate_bar.set_record(parsed)
        self._show_preview(idx)

    def cb_status(self, message: str) -> None:
        """Show a message, or the query count when it is empty."""
        self.lbl_status.set_text(message or self.client.usage.summary_text())

    def cb_translated(self, _parsed: dict[str, Any]) -> None:
        """Show a finished translation if its record is still selected."""
        model, it = self.tree_results.get_selection().get_selected()
        if it:
            self._show_preview(model.get_value(it, COL_INDEX))

    def _show_preview(self, idx: int) -> None:
        """Show a record's match and description, with any translation."""
        parsed = self.parsed_records[idx]
        desc = "\n\n".join(parsed.get("description") or [])
        notes = self.match_notes[idx] if idx < len(self.match_notes) else ""
        text = text_with_translation(parsed, desc or _("(No description available)"))
        if notes:
            text = _("Match: %s") % notes + "\n\n" + text
        self.txt_preview.get_buffer().set_text(text)

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_results,
            _("Save Europeana Results as CSV"),
            results_csv_name(
                "europeana",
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

    def cb_preview(self, _widget: Any = None) -> None:
        """Look at the selected record's image, without merging anything."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        parsed = self.parsed_records[model.get_value(it, COL_INDEX)]
        objects = parsed.get("digital_objects") or []
        if not objects:
            return

        from gramps.gui.gwizard.gwizard_filemerge_imagepreview import (
            ImagePreviewDialog,
            PreviewImage,
        )

        images = []
        for item in objects:
            images.append(PreviewImage(item["url"], item["filename"], item["size"]))
            # Europeana's small copy, for when the archive's own file has
            # gone or cannot be shown.
            small = item.get("preview_url") or ""
            if small and small != item["url"]:
                images.append(PreviewImage(small, _("Europeana's small copy")))
        ImagePreviewDialog(
            images,
            title=parsed["title"],
            page_url=parsed.get("web_url") or "",
            parent=self,
            uistate=self.uistate,
        ).run_preview()

    def cb_attach(self, widget: Any | None = None) -> None:
        """Open record review and attachment dialog."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it or not self.target_handle:
            return
        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        dlg = EuropeanaAttachDialog(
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
            # It may have been translated there.
            self._show_preview(idx)

    def cb_merge(self, widget: Any) -> None:
        """Open side-by-side merge dialog with in-memory database."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        idx = model.get_value(it, COL_INDEX)
        hit = self.hits[idx]
        parsed = self.parsed_records[idx]
        translation = parsed.get("translation")

        wizard = EuropeanaGWizard(self.dbstate.db)
        wizard.connect(
            query=self.ent_fn.get_text() + " " + self.ent_ln.get_text(),
            hits=[hit],
            client=self.client,
            translations={parsed["id"]: translation} if translation else {},
        )
        try:
            people = wizard.load()
        except Exception as err:
            self.lbl_status.set_text(_("Could not build merge record: %s") % err)
            return

        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        dlg = GWizardMergeDialog(
            self.dbstate,
            wizard,
            people[0].handle,
            self.target_handle or None,
            parent=self,
        )
        try:
            dlg.run()
        finally:
            dlg.destroy()
            wizard.close()


# ------------------------------------------------------------
#
# Module flow functions
#
# ------------------------------------------------------------
def open_europeana_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: EuropeanaCatalogInterface | None = None,
) -> bool:
    """Open Europeana window with a record preloaded."""
    dialog = EuropeanaSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=person_handle,
        parent=parent,
        client=client,
    )
    parsed = EuropeanaCatalogInterface.parse_record(hit)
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


def run_gwizard_europeana_flow(
    uistate: Any,
    dbstate: Any,
    parent: Any = None,
    client: EuropeanaCatalogInterface | None = None,
) -> bool:
    """Launch the GWizard Europeana merge flow."""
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

    dialog = EuropeanaSearchDialog(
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
