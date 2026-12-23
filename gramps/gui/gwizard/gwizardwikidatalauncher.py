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
import re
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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    is_surname,
    other_given_names,
    query_for_person,
)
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
from gramps.gen.lib import Person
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

# Search terms that start checked. The others are filled in from the target
# person but left out until checked. A Wikidata ID, when known, is an exact
# lookup, so it starts checked too.
SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    "nickname": False,
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "birth_year": True,
    "death_year": True,
    "qid": True,
}


# ------------------------------------------------------------
#
# Helper functions
#
# ------------------------------------------------------------
def person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """
    Return the starting text of each search term for a person.

    :param db: Active Gramps database.
    :param person: Gramps Person object.
    :returns: Dictionary with the keys of SEARCH_TERM_DEFAULTS.
    """
    query = query_for_person(db, person)
    names = [name for name in query.surnames if is_surname(name)]
    # The person's own surname comes first, unless it is missing.
    last_name = names.pop(0) if names and not query.surname_missing else ""
    return {
        "first_name": query.given,
        "nickname": query.other_givens[0] if query.other_givens else "",
        "middle_name": query.middle,
        "last_name": last_name,
        "married_name": names[0] if names else "",
        "birth_year": str(query.birth_year or ""),
        "death_year": str(query.death_year or ""),
        "qid": get_wikidata_id(person),
    }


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

        self.target_person = None
        self.default_query = default_query
        self.gender = ""
        db = getattr(dbstate, "db", None)
        if db and target_handle:
            self.target_person = db.get_person_from_handle(target_handle)
        if self.target_person:
            self.gender = {Person.MALE: "male", Person.FEMALE: "female"}.get(
                self.target_person.get_gender(), ""
            )

        self._build_ui()

    def _build_ui(self) -> None:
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

        # Search terms, in two rows: names, then the rest
        self.term_checks: dict[str, Any] = {}
        self.term_entries: dict[str, Any] = {}
        names = self._add_term_row(content)
        filters = self._add_term_row(content)
        for row, specs in ((names, self._name_terms()), (filters, self._other_terms())):
            for column, (key, label, tooltip) in enumerate(specs):
                self._add_term(row, column, key, label, tooltip)
        self.term_entries["qid"].set_placeholder_text("Q23")

        self._add_status_row(content)
        self._fill_terms()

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

    def _name_terms(self) -> list[tuple[str, str, str]]:
        """Return the (key, check label, tooltip) of each name term."""
        nickname = _(
            "Another first name of the person: a nickname, call name or "
            "alternate name from the Family Tree. Checked together with "
            "First Name, entities under either name are found (this searches "
            "twice); checked alone, only this name is searched."
        )
        others = other_given_names(self.target_person) if self.target_person else []
        if len(others) > 1:
            nickname += "\n\n" + _("Names in the Family Tree: %s.") % ", ".join(others)
        return [
            ("first_name", _("_First Name"), _("First given name.")),
            ("nickname", _("Nic_kname"), nickname),
            (
                "middle_name",
                _("M_iddle Name"),
                _(
                    "Other given names. When checked, they are searched together "
                    "with the first name or nickname, then without them if "
                    "nothing is found."
                ),
            ),
            ("last_name", _("_Last Name"), _("Surname at birth.")),
            (
                "married_name",
                _("Married _Name"),
                _(
                    "Married surname. Filled from a Married Name alternate name, "
                    "or for a woman from her husband's surname. Checked together "
                    "with Last Name, entities under either name are found (this "
                    "searches twice)."
                ),
            ),
        ]

    def _other_terms(self) -> list[tuple[str, str, str]]:
        """Return the (key, check label, tooltip) of each other term."""
        year = _(
            "Wikidata's search can't filter by year, so this only affects the "
            "match score and the order of the results. Uncheck it to leave "
            "the year out of the score."
        )
        return [
            ("birth_year", _("_Birth Year"), year),
            ("death_year", _("_Death Year"), year),
            (
                "qid",
                _("Wikidata _QID"),
                _(
                    "Wikidata ID (such as Q23) or entity address, to look up one "
                    "entity. While it is checked and filled in, the names are not "
                    "searched."
                ),
            ),
        ]

    def _add_term_row(self, content: Any) -> Any:
        """Add an empty row for search terms to the window and return it."""
        row = Gtk.Grid()
        row.set_column_spacing(8)
        row.set_row_spacing(4)
        content.pack_start(row, False, False, 0)
        return row

    def _add_term(
        self, row: Any, column: int, key: str, label: str, tooltip: str
    ) -> None:
        """
        Add a search term to a row: a check button above its text box, which
        is greyed out while the term is unchecked.
        """
        check = Gtk.CheckButton(label=label, use_underline=True)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        check.set_tooltip_text(tooltip)
        entry.set_tooltip_text(tooltip)
        check.connect("toggled", self.cb_term_toggled, key)
        entry.connect("activate", self.cb_search)
        row.attach(check, column, 0, 1, 1)
        row.attach(entry, column, 1, 1, 1)
        self.term_checks[key] = check
        self.term_entries[key] = entry

    def _add_status_row(self, content: Any) -> None:
        """
        Add the status line under the search terms, with Reset and Search at
        its end.
        """
        self.status_label = Gtk.Label()
        self.status_label.set_selectable(True)
        self.status_label.set_line_wrap(True)
        self.status_label.set_xalign(0.0)
        self.status_label.set_text(
            _("Check and fill in a name or a Wikidata QID, then click Search.")
        )

        self.btn_reset = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.btn_reset.set_tooltip_text(
            _(
                "Restore the search terms taken from the target person and "
                "the default selection."
            )
        )
        self.btn_reset.connect("clicked", self.cb_reset)

        self.btn_search = Gtk.Button(label=_("_Search"), use_underline=True)
        self.btn_search.get_style_context().add_class("suggested-action")
        self.btn_search.set_tooltip_text(
            _("Search Wikidata using the checked terms above.")
        )
        self.btn_search.connect("clicked", self.cb_search)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(self.status_label, True, True, 0)
        for button in (self.btn_reset, self.btn_search):
            button.set_valign(Gtk.Align.CENTER)
            row.pack_start(button, False, False, 0)
        content.pack_start(row, False, False, 0)

    def _fill_terms(self) -> None:
        """
        Fill in the search terms from the target person (or the default query
        when there is none), and check the ones searched by default.
        """
        defaults = dict.fromkeys(SEARCH_TERM_DEFAULTS, "")
        if self.target_person:
            defaults = person_search_defaults(self.dbstate.db, self.target_person)
        elif extract_wikidata_qid(self.default_query):
            defaults["qid"] = self.default_query.strip()
        else:
            words = self.default_query.split()
            defaults["first_name"] = words[0] if words else ""
            defaults["last_name"] = " ".join(words[1:])
        for key, checked in SEARCH_TERM_DEFAULTS.items():
            self.term_entries[key].set_text(defaults[key])
            self.term_checks[key].set_active(checked)
            self.cb_term_toggled(self.term_checks[key], key)

    def _text(self, key: str) -> str:
        """Return the text of a search term's box, checked or not."""
        return str(self.term_entries[key].get_text()).strip()

    def _term_value(self, key: str) -> str:
        """Return the text of a search term, or '' while it is unchecked."""
        return self._text(key) if self.term_checks[key].get_active() else ""

    def _match_query(self) -> MatchQuery:
        """
        Return the details to score results against: the names in the search
        boxes, checked or not, the checked years, and the target person's
        gender.
        """

        def year(key: str) -> int | None:
            """Return the year a checked term's box starts with, or None."""
            match = re.match(r"\d{3,4}(?!\d)", self._term_value(key))
            return int(match.group()) if match else None

        surnames = [self._text("last_name"), self._text("married_name")]
        nickname = self._text("nickname")
        return MatchQuery(
            given=self._text("first_name"),
            other_givens=[nickname] if nickname else [],
            middle=self._text("middle_name"),
            surnames=[name for name in dict.fromkeys(surnames) if name],
            birth_year=year("birth_year"),
            death_year=year("death_year"),
            gender=self.gender,
        )

    def _search_names(self) -> list[list[str]]:
        """
        Return the names to search. Each is a list to try in order until one
        finds something: with the middle name, when checked, then without.
        """
        firsts = [self._term_value("first_name"), self._term_value("nickname")]
        lasts = [self._term_value("last_name"), self._term_value("married_name")]
        middle = self._term_value("middle_name")
        names: list[list[str]] = []
        for first in [name for name in dict.fromkeys(firsts) if name] or [""]:
            for last in [name for name in dict.fromkeys(lasts) if name] or [""]:
                forms = [
                    " ".join(part for part in parts if part)
                    for parts in ((first, middle, last), (first, last))
                ]
                forms = [form for form in dict.fromkeys(forms) if form]
                if forms:
                    names.append(forms)
        return names

    def _find_entities(self, names: list[list[str]]) -> list[dict[str, Any]]:
        """Search each name and return the entities found, each once."""
        found: dict[str, dict[str, Any]] = {}
        for forms in names:
            for form in forms:
                entities = self.client.search_full_entities(
                    form, limit=30, raise_errors=True
                )
                for entity in entities:
                    found.setdefault(str(entity.get("id") or "").upper(), entity)
                if entities:
                    break
        return list(found.values())

    def cb_term_toggled(self, check: Any, key: str) -> None:
        """Let a term's box be used only while its check button is checked."""
        self.term_entries[key].set_sensitive(bool(check.get_active()))

    def cb_reset(self, *args: Any) -> None:
        """Restore the starting search terms and the default selection."""
        self._fill_terms()
        self.status_label.set_text(_("Search terms reset."))

    def cb_search(self, *args: Any) -> None:
        """Search Wikidata using the checked terms."""
        self.liststore.clear()
        self.results.clear()
        self.btn_merge.set_sensitive(False)
        self.btn_preview.set_sensitive(False)

        qid_text = self._term_value("qid")
        bare_qid = extract_wikidata_qid(qid_text)
        if qid_text and not bare_qid:
            self.status_label.set_text(
                _("'%s' is not a Wikidata QID such as Q23.") % qid_text
            )
            return
        names = self._search_names()
        if not bare_qid and not names:
            self.status_label.set_text(
                _("Please check and fill in a name or a Wikidata QID to search.")
            )
            return

        try:
            if bare_qid:
                entity = self.client.get_entity(bare_qid, raise_errors=True)
                self.results = [entity] if entity else []
            else:
                self.results = self._find_entities(names)
        except Exception as err:
            LOG.warning("Wikidata search failed: %s", err)
            self.status_label.set_text(_("The Wikidata search failed: %s") % err)
            return

        if not self.results:
            self.status_label.set_text(
                _("Entity '%s' not found on Wikidata.") % bare_qid
                if bare_qid
                else _("No matching Wikidata entities found.")
            )
            return

        match_query = self._match_query()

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

            if bare_qid:
                # A merged entity's old ID finds the entity it became.
                score_val, score_display = ID_MATCH_SORT_SCORE, _("ID Match")
            elif match_query.has_name():
                score_res = score_entity(match_query, item)
                score_val, score_display = float(score_res.score), match_text(score_res)
            else:
                score_val, score_display = 0.0, ""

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
        """
        Run Merge, Preview and Save as CSV without closing the window
        (Gtk.Dialog.run() returns on any other response).
        """
        if response_id == RESPONSE_MERGE:
            self.stop_emission_by_name("response")
            self.cb_merge()
        elif response_id == RESPONSE_PREVIEW:
            self.stop_emission_by_name("response")
            self.cb_preview()
        elif response_id == RESPONSE_SAVE_CSV:
            self.stop_emission_by_name("response")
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
