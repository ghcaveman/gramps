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
Launcher and search dialog for the GWizard Internet Archive Genealogy merge flow.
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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    other_given_names,
    query_for_person,
)
from gramps.gen.gwizard.gwizardiamatch import (
    best_match,
    match_text,
    record_candidate,
)
from gramps.gen.lib import NameType, Person
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardiamerge import (
    PAGE_KEY,
    BookPages,
    IaCatalogInterface,
    IaGWizard,
    IaPagesError,
    borrow_only_text,
    IaRecordAttacher,
)
from gramps.gui.gwizard.gwizardiaattachdialog import IaAttachDialog
from gramps.plugins.tool.gwizard_mediafix_common import SelectableLabel
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    results_csv_name,
    save_tree_as_csv,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

# Collections searched unless the Collection box says otherwise.
DEFAULT_COLLECTIONS = ("allen_county", "genealogy", "americana")

# Search term defaults
SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    "nickname": False,
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "years": True,
    "keywords": False,
}

# TreeView column constants
COL_YEAR = 0
COL_TITLE = 1
COL_CREATOR = 2
COL_IDENTIFIER = 3
COL_MATCH = 4
COL_MEDIA = 5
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
        "nickname": "",
        "middle_name": "",
        "last_name": "",
        "married_name": "",
        "birth_year": "",
        "death_year": "",
        "keywords": "",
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
    others = [
        name
        for name in other_given_names(person)
        if name.casefold() != defaults["first_name"].casefold()
    ]
    defaults["nickname"] = others[0] if others else ""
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
# IaSearchDialog
#
# ------------------------------------------------------------
class IaSearchDialog(Gtk.Dialog):
    """Interactive search and merge dialog for Internet Archive genealogy records."""

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        client: IaCatalogInterface | None = None,
    ) -> None:
        """Initialize the search and merge dialog."""
        Gtk.Dialog.__init__(
            self,
            title=_("GWizard Internet Archive Genealogy Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(950, 680)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or IaCatalogInterface()
        self.hits: list[dict[str, Any]] = []
        self.parsed_records: list[dict[str, Any]] = []
        self._search_thread: threading.Thread | None = None
        # Pages already looked up, by identifier and the phrases looked for.
        self._book_pages: dict[tuple[str, ...], BookPages] = {}
        self._finding = False
        self._closed = False
        self.connect("destroy", self.cb_destroy)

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
        self.ent_coll = Gtk.Entry()
        self.ent_coll.set_width_chars(30)
        self.ent_coll.set_hexpand(True)
        self.ent_coll.set_tooltip_text(
            _("Internet Archive collections to search, separated by commas.")
        )
        filters.attach(Gtk.Label(label=_("Collection"), xalign=0), 1, 0, 1, 1)
        filters.attach(self.ent_coll, 1, 1, 1, 1)
        self.chk_kw, self.ent_kw = self._add_term(filters, 2, _("Keywords / Title"))

        self.chk_fulltext = Gtk.CheckButton(label=_("Search inside books"))
        self.chk_fulltext.set_tooltip_text(
            _(
                "Search the text of the books, not just their titles and "
                "descriptions. Years are not used for this search, as many "
                "books have no publication year; the passages' own dates "
                "are scored instead."
            )
        )
        content.pack_start(self.chk_fulltext, False, False, 0)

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
        # Long titles and author lists are cut short with "..." so that they
        # cannot push the other columns out of the window.
        r_long = Gtk.CellRendererText()
        r_long.set_property("ellipsize", Pango.EllipsizeMode.END)

        col_match = Gtk.TreeViewColumn(_("Match"), r_text, text=COL_MATCH)
        # Rows are numbered best match first.
        col_match.set_sort_column_id(COL_INDEX)
        self.tree_results.append_column(col_match)

        col_year = Gtk.TreeViewColumn(_("Year/Date"), r_text, text=COL_YEAR)
        col_year.set_sort_column_id(COL_YEAR)
        self.tree_results.append_column(col_year)

        col_title = Gtk.TreeViewColumn(_("Title"), r_long, text=COL_TITLE)
        col_title.set_expand(True)
        col_title.set_min_width(200)
        col_title.set_resizable(True)
        self.tree_results.append_column(col_title)

        col_author = Gtk.TreeViewColumn(_("Author / Creator"), r_long, text=COL_CREATOR)
        col_author.set_min_width(150)
        col_author.set_resizable(True)
        self.tree_results.append_column(col_author)

        col_media = Gtk.TreeViewColumn(_("Media"), r_text, text=COL_MEDIA)
        self.tree_results.append_column(col_media)

        col_ident = Gtk.TreeViewColumn(_("Identifier"), r_long, text=COL_IDENTIFIER)
        col_ident.set_min_width(130)
        col_ident.set_resizable(True)
        self.tree_results.append_column(col_ident)

        scrolled_results = Gtk.ScrolledWindow()
        scrolled_results.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_results.add(self.tree_results)
        vpaned.pack1(scrolled_results, True, False)

        # Lower pane: Excerpt / Description
        vbox_preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_preview = Gtk.Label(
            label=f"<b>{_('Item Description / Excerpt:')}</b>", xalign=0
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

        self.btn_preview = Gtk.Button(label=_("Preview..."))
        self.btn_preview.set_tooltip_text(
            _(
                "Open the book at the page that names the person, and choose "
                "the page to cite. About five Internet Archive requests per book."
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

    @staticmethod
    def _nickname_tooltip(person: Any = None) -> str:
        """
        Return what the Nickname box is for, with the person's other first
        names when there are several (the box holds one).
        """
        text = _(
            "Another first name of the person: a nickname, call name or "
            "alternate name from the Family Tree. Checked together with "
            "First Name, records under either name are found; checked alone, "
            "only this name is searched."
        )
        names = other_given_names(person) if person is not None else []
        if len(names) > 1:
            text += "\n\n" + _("Names in the Family Tree: %s.") % ", ".join(names)
        return str(text)

    def first_names(self) -> list[str]:
        """
        Return the first names to search: the checked ones of First Name and
        Nickname, or none.
        """
        names = [
            entry.get_text().strip()
            for check, entry in (
                (self.chk_fn, self.ent_fn),
                (self.chk_nn, self.ent_nn),
            )
            if check.get_active()
        ]
        return [name for name in dict.fromkeys(names) if name]

    def shown_first_name(self, text: str = "") -> str:
        """
        Return the first name to look for or show: the searched one that is
        in ``text``, else the first searched, else the First Name box.
        """
        names = self.first_names() or [self.ent_fn.get_text().strip()]
        return next((n for n in names if n.casefold() in text.casefold()), names[0])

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
            _("Search Internet Archive using the checked terms above.")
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
        self.ent_syear.set_text(self.defaults["birth_year"])
        # Left open: the year searched is the item's publication year, and
        # family histories are often printed long after a death.
        self.ent_eyear.set_text("")
        self.chk_years.set_active(
            bool(self.defaults["birth_year"] or self.defaults["death_year"])
        )
        self.ent_coll.set_text(", ".join(DEFAULT_COLLECTIONS))
        self.ent_kw.set_text("")
        self.chk_kw.set_active(False)
        self.chk_fulltext.set_active(True)
        for check, box in (
            (self.chk_fn, self.ent_fn),
            (self.chk_nn, self.ent_nn),
            (self.chk_mn, self.ent_mn),
            (self.chk_ln, self.ent_ln),
            (self.chk_mnm, self.ent_mnm),
            (self.chk_years, self.years_box),
            (self.chk_kw, self.ent_kw),
        ):
            self.cb_term_toggled(check, box)

    def cb_reset_terms(self, _widget: Any = None) -> None:
        """Restore the starting search terms and the default selection."""
        self._fill_terms()

    def build_query(self) -> tuple[str, str, str, str]:
        """Collect current form terms and build query string."""
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""

        surname = mnm or ln
        names = [
            " ".join(p for p in (given, mn, surname) if p)
            for given in self.first_names() or [""]
        ]
        phrases = [f'"{name}"' for name in names if name]
        query_parts: list[str] = []
        if len(phrases) > 1:
            query_parts.append(f"({' OR '.join(phrases)})")
        elif phrases:
            query_parts.append(phrases[0])

        kw = self.ent_kw.get_text().strip() if self.chk_kw.get_active() else ""
        if kw:
            query_parts.append(f"({kw})")

        query_text = " AND ".join(query_parts) if query_parts else "*:*"
        s_yr = self.ent_syear.get_text().strip() if self.chk_years.get_active() else ""
        e_yr = self.ent_eyear.get_text().strip() if self.chk_years.get_active() else ""
        coll = " OR ".join(self.collections())

        return query_text, s_yr, e_yr, coll

    def collections(self) -> list[str]:
        """Return the collections typed in the Collection box."""
        text = self.ent_coll.get_text()
        found = [c for c in re.split(r"[\s,;]+|\bOR\b", text) if c.strip()]
        return found or list(DEFAULT_COLLECTIONS)

    def build_fulltext_query(self) -> str:
        """
        Return the query for searching inside books: the name either way
        round ("John Smith" or "Smith, John"), under the first name, the
        nickname or either as checked, any keywords, and the
        collections. Returns "" when there is no name or keyword.
        """
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""
        surname = mnm or ln
        forms: list[str] = []
        for name in self.first_names() or [""]:
            given = " ".join(p for p in (name, mn) if p)
            if given and surname:
                forms += [f'"{given} {surname}"', f'"{surname} {given}"']
            elif given or surname:
                forms.append(f'"{given or surname}"')
        parts: list[str] = []
        if len(forms) > 1:
            parts.append(f"({' OR '.join(forms)})")
        elif forms:
            parts.append(forms[0])
        kw = self.ent_kw.get_text().strip() if self.chk_kw.get_active() else ""
        if kw:
            parts.append(f"({kw})")
        if not parts:
            return ""
        colls = " OR ".join(f"collection:{c}" for c in self.collections())
        return " AND ".join(parts + [f"({colls})"])

    def cb_search(self, widget: Any) -> None:
        """Execute a background search against Internet Archive."""
        q_text, s_yr, e_yr, coll = self.build_query()
        if not q_text and not coll:
            self.lbl_status.set_text(_("Please specify a name or keyword to search."))
            return

        self.btn_search.set_sensitive(False)
        self.spinner.start()
        self.store_results.clear()
        self.hits.clear()
        self.parsed_records.clear()
        self.lbl_status.set_text(_("Searching Internet Archive..."))
        self.txt_preview.get_buffer().set_text("")

        fulltext = self.build_fulltext_query() if self.chk_fulltext.get_active() else ""

        def cb_search_worker() -> None:
            """
            Search in the background, inside books first when asked.
            """
            hits: list[dict[str, Any]] | None = None
            how = _("titles and descriptions")
            try:
                if fulltext:
                    hits = self.client.search_fulltext(fulltext, rows=25)
                    how = _("inside books")
                if hits is None:
                    resp = self.client.search_records(
                        query=q_text,
                        collection=coll,
                        mediatype="texts",
                        start_year=s_yr,
                        end_year=e_yr,
                        rows=25,
                    )
                    if resp is not None:
                        hits = IaCatalogInterface.extract_hits(resp)
                        how = _("titles and descriptions")
            except Exception as err:  # the window must always get an answer
                LOG.exception("Internet Archive search failed: %s", err)
                hits = None

            def cb_search_finish() -> bool:
                """
                Show the search results or the failure message.
                """
                self.spinner.stop()
                self.btn_search.set_sensitive(True)
                if hits is None:
                    self._show_message(
                        _("Search failed or timed out. Please try again.")
                    )
                    return False

                self._show_hits(hits)
                if not hits:
                    self._show_message(
                        _(
                            "No matching records found in the Internet Archive "
                            "for %(query)s, searching %(how)s. Names are searched "
                            "exactly as spelled; adjust your search terms and "
                            "try again."
                        )
                        % {"query": q_text, "how": how}
                    )
                    return False

                self.lbl_status.set_text(
                    ngettext(
                        "Found %(count)d item searching %(how)s. %(usage)s",
                        "Found %(count)d items searching %(how)s. %(usage)s",
                        len(hits),
                    )
                    % {
                        "count": len(hits),
                        "how": how,
                        "usage": self.client.usage.summary_text(),
                    }
                )
                return False

            GLib.idle_add(cb_search_finish)

        self._search_thread = threading.Thread(target=cb_search_worker, daemon=True)
        self._search_thread.start()

    def _show_message(self, message: str) -> None:
        """Say why the results table is empty, below it and in the status line."""
        self.txt_preview.get_buffer().set_text(message)
        self.lbl_status.set_text(message)

    def _show_hits(self, raw_hits: list[dict[str, Any]], select_id: str = "") -> None:
        """Populate the tree view with normalized search results."""
        self.store_results.clear()
        self.parsed_records = []

        rec_query: RecordQuery | None = None
        if self.person:
            rec_query = query_for_person(self.dbstate.db, self.person)

        scored: list[tuple[float, int, dict[str, Any], str]] = []
        for idx, hit in enumerate(raw_hits):
            parsed = IaCatalogInterface.parse_record(hit)
            m_score = -1.0
            m_score_str = "-"
            if rec_query:
                m_res = best_match(rec_query, parsed)
                m_score = m_res.score if m_res.candidate is not None else -1.0
                m_score_str = match_text(m_res)
            scored.append((m_score, idx, parsed, m_score_str))
        # Best matches first; Internet Archive's own order (downloads) breaks ties.
        scored.sort(key=lambda row: (-row[0], row[1]))

        selected_iter = None
        self.hits = [raw_hits[row[1]] for row in scored]
        for idx, (_score, _orig, parsed, m_score_str) in enumerate(scored):
            self.parsed_records.append(parsed)

            media_avail = _("Yes") if parsed["image_url"] else _("No")
            if parsed["borrow_only"]:
                media_avail = _("Borrow only")

            it = self.store_results.append(
                [
                    parsed["date_str"],
                    parsed["title"],
                    parsed["creator_str"],
                    parsed["identifier"],
                    m_score_str,
                    media_avail,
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
            return

        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        self.btn_attach.set_sensitive(bool(self.target_handle))
        self.btn_merge.set_sensitive(True)
        self.btn_browser.set_sensitive(bool(parsed.get("web_url")))
        self.btn_preview.set_sensitive(not self._finding)

        passages = [
            "\u2022 " + re.sub(r"\{\{\{|\}\}\}", "", text)
            for text in parsed.get("snippets") or []
        ]
        parts = []
        if parsed.get("page_label"):
            parts.append(_("Page chosen: %s") % parsed["page_label"])
        if passages:
            parts.append(_("Passages:") + "\n" + "\n".join(passages))
        parts.extend(parsed.get("description") or [])
        self.txt_preview.get_buffer().set_text(
            "\n\n".join(parts) or _("(No description available)")
        )

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_results,
            _("Save Internet Archive Results as CSV"),
            results_csv_name(
                "internetarchive",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.lbl_status.set_text(message)

    def cb_open_browser(self, widget: Any) -> None:
        """Open item details in web browser."""
        model, it = self.tree_results.get_selection().get_selected()
        if it:
            idx = model.get_value(it, COL_INDEX)
            url = self.parsed_records[idx].get("web_url")
            if url:
                webbrowser.open(url)

    def cb_destroy(self, _widget: Any = None) -> None:
        """Note that the window is gone, for work still running."""
        self._closed = True

    def name_phrases(self) -> list[str]:
        """
        Return the name in the boxes both ways round, to look for in a book:
        under each first name searched, or First Name when neither was.
        """
        married = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""
        surname = married or self.ent_ln.get_text().strip()
        phrases: list[str] = []
        for given in self.first_names() or [self.ent_fn.get_text().strip()]:
            if given and surname:
                phrases += [f"{given} {surname}", f"{surname} {given}"]
            elif given or surname:
                phrases.append(given or surname)
        return phrases

    def cb_preview(self, _widget: Any = None) -> None:
        """Find the pages of the selected book that name the person."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it or self._finding:
            return
        index = model.get_value(it, COL_INDEX)
        hit = self.hits[index]
        web_url = str(self.parsed_records[index].get("web_url") or "")
        if self.parsed_records[index].get("borrow_only"):
            # Known from the search: no need to ask for the book.
            self._explain(borrow_only_text(), web_url)
            return
        identifier = str(hit.get("identifier") or "")
        phrases = self.name_phrases()
        key = (identifier, *phrases)
        if key in self._book_pages:
            self._show_pages(hit, self._book_pages[key])
            return

        self._finding = True
        self.btn_preview.set_sensitive(False)
        self.spinner.start()
        self.lbl_status.set_text(_("Looking for the name inside the book..."))

        def cb_find_worker() -> None:
            """Look inside the book in the background."""
            pages: BookPages | None = None
            problem = ""
            try:
                pages = self.client.find_pages(identifier, phrases)
            except IaPagesError as err:
                problem = str(err)
            except Exception as err:
                LOG.warning("Could not look inside %s: %s", identifier, err)
                problem = _("Could not look inside the book: %s") % err

            def cb_find_finish() -> bool:
                """Open the preview, or say why not."""
                self._finding = False
                if self._closed:
                    return False
                self.spinner.stop()
                self.btn_preview.set_sensitive(True)
                self.lbl_status.set_text(self.client.usage.summary_text())
                if problem:
                    self._explain(problem, web_url)
                if pages is not None:
                    self._book_pages[key] = pages
                    self._show_pages(hit, pages)
                return False

            GLib.idle_add(cb_find_finish)

        threading.Thread(target=cb_find_worker, daemon=True).start()

    def _explain(self, problem: str, web_url: str) -> None:
        """Say why a book cannot be previewed, and offer to open it online."""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.NONE,
            text=_("This book cannot be previewed"),
        )
        dialog.format_secondary_text(problem)
        dialog.add_button(_("_Close"), Gtk.ResponseType.CLOSE)
        if web_url:
            dialog.add_button(_("View in _Browser"), Gtk.ResponseType.OK)
        try:
            response = dialog.run()
        finally:
            dialog.destroy()
        if response == Gtk.ResponseType.OK:
            webbrowser.open(web_url)

    def _show_pages(self, hit: dict[str, Any], pages: BookPages) -> None:
        """Show a book's pages, and note the page the user chooses to cite."""
        from gramps.gui.gwizard.gwizard_filemerge_imagepreview import (
            ImagePreviewDialog,
            PreviewImage,
        )

        found = [i for i, leaf in enumerate(pages.leaves) if leaf in pages.texts]
        chosen = ImagePreviewDialog(
            [
                PreviewImage(pages.image_url(leaf), pages.label(leaf))
                for leaf in pages.leaves
            ],
            title=str(hit.get("title") or pages.identifier),
            page_url=pages.web_url(pages.leaves[found[0] if found else 0]),
            texts=[pages.texts.get(leaf, "") for leaf in pages.leaves],
            found=found,
            found_message=(
                _("Pages with the name: %d.") % len(found)
                if found
                else _("The name was not found inside this book.")
            ),
            given=self.shown_first_name("\n".join(pages.texts.values())),
            surnames=[self.ent_ln.get_text(), self.ent_mnm.get_text()],
            choose_label=_("_Use This Page"),
            choose_tooltip=_("Cite this page, with its picture, when you merge."),
            parent=self,
            uistate=self.uistate,
        ).run_preview()
        # A new search may have replaced the results in the meantime.
        index = next((i for i, item in enumerate(self.hits) if item is hit), None)
        if chosen is None or index is None:
            return
        hit[PAGE_KEY] = pages.page(pages.leaves[chosen])
        self.parsed_records[index] = IaCatalogInterface.parse_record(hit)
        self.cb_result_selected(None)
        self.lbl_status.set_text(
            _("%s will be cited. Click Merge or Review & Attach.")
            % self.parsed_records[index]["page_label"]
        )

    def cb_attach(self, widget: Any | None = None) -> None:
        """Open the record review and attachment dialog."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it or not self.target_handle:
            return
        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        dlg = IaAttachDialog(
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
        """Open the side-by-side merge window for the selected item."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        idx = model.get_value(it, COL_INDEX)
        hit = self.hits[idx]
        person: dict[str, Any] = {
            "given": self.shown_first_name(),
            "surname": self.ent_ln.get_text().strip(),
        }
        if self.person:
            best = best_match(
                query_for_person(self.dbstate.db, self.person),
                self.parsed_records[idx],
            )
            if best.candidate is not None and not best.candidate.surname_only:
                person = candidate_person(record_candidate(best.candidate))
        try:
            open_ia_merge(
                self.dbstate,
                self.target_handle,
                hit,
                person,
                parent=self,
                client=self.client,
            )
        except Exception as err:
            LOG.warning("Could not open the IA merge", exc_info=True)
            self.lbl_status.set_text(_("Could not build merge record: %s") % err)


# ------------------------------------------------------------
#
# Module flow functions
#
# ------------------------------------------------------------
def candidate_person(candidate: RecordCandidate) -> dict[str, Any]:
    """Return the person a record shows, as IaGWizard's ``person`` details."""
    return {
        "given": candidate.given,
        "middle": candidate.middle,
        "surname": candidate.surnames[0] if candidate.surnames else "",
        "birth_year": candidate.birth_years[0] if candidate.birth_years else None,
        "death_year": candidate.death_years[0] if candidate.death_years else None,
    }


def open_ia_merge(
    dbstate: Any,
    person_handle: PersonHandle | None,
    hit: dict[str, Any],
    person: dict[str, Any],
    parent: Any = None,
    client: IaCatalogInterface | None = None,
) -> bool:
    """
    Open the side-by-side merge window: the person as the Internet Archive
    record shows them (with the record cited) against person_handle.
    """
    from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

    wizard = IaGWizard(dbstate.db)
    try:
        name = " ".join(
            str(person.get(key) or "") for key in ("given", "surname")
        ).strip()
        wizard.connect(query=name, hits=[hit], person=person, client=client)
        people = wizard.load()
        dlg = GWizardMergeDialog(
            dbstate,
            wizard,
            people[0].handle,
            person_handle or None,
            parent=parent,
            hidden_sections=("family_relations", "children", "families"),
            incoming_title=_("Internet Archive: %s")
            % (hit.get("title") or hit.get("identifier") or ""),
        )
        try:
            dlg.run()
        finally:
            dlg.destroy()
    finally:
        wizard.close()
    return True


def open_ia_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: IaCatalogInterface | None = None,
    candidate: RecordCandidate | None = None,
) -> bool:
    """
    Open the merge window for a record found by the Multi-Archive Record
    Scan. ``candidate`` is the person the scan read from the record.
    """
    if candidate is not None:
        person = candidate_person(candidate)
    else:
        db_person = dbstate.db.get_person_from_handle(person_handle)
        query = query_for_person(dbstate.db, db_person)
        person = {"given": query.given, "surname": (query.surnames or [""])[0]}
    return open_ia_merge(
        dbstate, person_handle, hit, person, parent=parent, client=client
    )


def run_gwizard_ia_flow(
    uistate: Any,
    dbstate: Any,
    parent: Any = None,
    client: IaCatalogInterface | None = None,
) -> bool:
    """Launch the GWizard Internet Archive Genealogy merge flow."""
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

    dialog = IaSearchDialog(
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
