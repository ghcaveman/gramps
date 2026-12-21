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
Launcher and search dialog for the GWizard NARA Merge flow.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import re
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
from gramps.gen.gwizard import gwizard_filemerge_recordscan
from gramps.gen.gwizard.gwizard_base import surname_text
from gramps.gen.gwizard.gwizard_filemerge_media import base_path_configured
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.gwizard.gwizardnaramatch import (
    CENSUS_COUNTY_SCORE,
    CENSUS_SAME_COUNTY,
    CENSUS_STATE_SCORE,
    PAGE_TEXT_ONLY,
    MatchQuery,
    best_match,
    census_place_match,
    match_text,
    only_in_page_text,
    without_birth_years,
)
from gramps.gen.types import PersonHandle
from gramps.gen.lib import NameType, Person
from gramps.gen.gwizard.gwizardnaramerge import (
    AttachResult,
    format_size,
    NaraCatalogInterface,
    NaraGWizard,
    NaraRecordAttacher,
    service_problem,
    wars_of,
)
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    results_csv_name,
    save_tree_as_csv,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

# Search terms that start checked: first name and last name. The others are
# filled in from the target person but left out until checked.
SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "birth_year": False,
    "birth_place": False,
    "death_year": False,
    "death_place": False,
    "keywords": True,
}

# When Death Year is checked, records are searched up to this many years after
# the death year by default, because pension, estate and similar records are
# made after a death.
RECORD_YEARS_AFTER_DEATH = 10

# Response id of the Merge button (a non-closing action button).
RESPONSE_MERGE = 1

# Response id of the Save as CSV button (a non-closing action button).
RESPONSE_SAVE_CSV = 2

# Response id of the Preview button, which keeps the window open too.
RESPONSE_PREVIEW = 10

# Merge window sections left out when attaching a record to a person: the
# record's incoming copy of the person has no family.
ATTACH_HIDDEN_SECTIONS = ("family_relations", "children", "families")


# ------------------------------------------------------------
#
# Helper functions
#
# ------------------------------------------------------------
def _extract_person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """
    Extract default search values (names, dates, query) from a Person.

    :param db: Active Gramps database.
    :param person: Gramps Person object.
    The first word of the given name is 'first_name' and any further words
    'middle_name', leaving out nicknames written in quotes or brackets
    (Harold "Hal" Kensington gives Harold and Kensington). 'married_name' comes from a Married Name alternate name,
    or failing that (for women only) from the husband's surname in the most
    recent family.

    'birth_place' and 'death_place' are the city (the place's own name, not
    its enclosing county or country) of the birth and death events.

    :returns: Dictionary with keys 'first_name', 'middle_name', 'last_name',
        'married_name', 'query', 'birth_year', 'birth_place', 'death_year',
        'death_place'.
    """
    defaults = {
        "first_name": "",
        "middle_name": "",
        "last_name": "",
        "married_name": "",
        "query": "",
        "birth_year": "",
        "birth_place": "",
        "death_year": "",
        "death_place": "",
    }
    if not person:
        return defaults

    pname = person.get_primary_name()
    if pname:
        fn = _without_nicknames(str(pname.get_first_name() or ""))
        ln = str(surname_text(pname) or "").strip()
        given_names = fn.split()
        if given_names:
            defaults["first_name"] = given_names[0]
            defaults["middle_name"] = " ".join(given_names[1:])
        defaults["last_name"] = ln
        defaults["query"] = f"{fn} {ln}".strip() or pname.get_name().strip()
    defaults["married_name"] = _married_surname(db, person)

    # Birth year
    bref = person.get_birth_ref()
    if bref and db:
        bevt = db.get_event_from_handle(bref.ref)
        if bevt:
            bdate = bevt.get_date_object()
            if bdate and bdate.get_year() > 0:
                defaults["birth_year"] = str(bdate.get_year())
            defaults["birth_place"] = _place_city(db, bevt)

    # Death year
    dref = person.get_death_ref()
    if dref and db:
        devt = db.get_event_from_handle(dref.ref)
        if devt:
            ddate = devt.get_date_object()
            if ddate and ddate.get_year() > 0:
                defaults["death_year"] = str(ddate.get_year())
            defaults["death_place"] = _place_city(db, devt)

    return defaults


def _without_nicknames(given: str) -> str:
    """
    Return given names without nicknames written in quotes or brackets, or
    stray full stops: 'Harold "Hal" Kensington' gives 'Harold Kensington',
    'Mary Elizabeth. "Lizzie"' gives 'Mary Elizabeth'.
    """
    given = re.sub(r'"[^"]*"|\u201c[^\u201d]*\u201d|\([^)]*\)', " ", given)
    # Stray full stops and commas go too ("Mary Elizabeth." gives Elizabeth).
    words = [word.strip(".,") for word in given.split()]
    return " ".join(word for word in words if word)


def _first_name_choices(person: Any, first_name: str) -> list[str]:
    """
    Return the first names to offer for a person: ``first_name``, then the
    other first names the Family Tree has for them (none with a GWizard File
    Merge too old to list them).
    """
    other_names = getattr(gwizard_filemerge_recordscan, "other_given_names", None)
    others = other_names(person) if other_names is not None else []
    return [name for name in dict.fromkeys([first_name, *others]) if name]


def _place_city(db: Any, event: Any) -> str:
    """
    Return the city of an event's place: the place's own name, such as
    "Boston" for "Boston, Suffolk, Massachusetts, USA". '' when unknown.
    """
    handle = event.get_place_handle() if event else None
    if not handle:
        return ""
    place = db.get_place_from_handle(handle)
    if place is None:
        return ""
    name = str(place.get_name().get_value() or "").strip()
    if not name:
        # A place imported as one long title: take its first part.
        name = str(place.get_title() or "").split(",", 1)[0].strip()
    return name


def _married_surname(db: Any, person: Any) -> str:
    """
    Return the person's married surname, or '' when none is known.

    A Married Name alternate name wins. Otherwise, for a woman, the husband's
    surname from her most recent family (the last in her family list) is
    used; this is a guess, so the dialog leaves the term unchecked.
    """
    for alt_name in person.get_alternate_names():
        if int(alt_name.get_type()) == NameType.MARRIED:
            married = str(surname_text(alt_name) or "").strip()
            if married:
                return married

    if not db or person.get_gender() != Person.FEMALE:
        return ""
    for family_handle in reversed(person.get_family_handle_list()):
        family = db.get_family_from_handle(family_handle)
        if not family:
            continue
        husband_handle = family.get_father_handle()
        if not husband_handle or husband_handle == person.get_handle():
            continue
        husband = db.get_person_from_handle(husband_handle)
        if husband:
            married = str(surname_text(husband.get_primary_name()) or "").strip()
            if married:
                return married
    return ""


def _media_summary(digital_objects: list[dict[str, Any]]) -> str:
    """
    Return the Digital Media cell: 'No', the image count, or the count with
    the total size when NARA gives sizes, such as '75 (430 MB)'.
    """
    if not digital_objects:
        return _("No")
    total = sum(int(item.get("size") or 0) for item in digital_objects)
    if total:
        return _("%(count)d (%(size)s)") % {
            "count": len(digital_objects),
            "size": format_size(total),
        }
    return str(len(digital_objects))


_RECORD_YEAR = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")


def record_span(parsed: dict[str, Any]) -> tuple[int, int] | None:
    """
    Return the (first, last) year a parsed NARA record covers: the years
    in its title when it has any ("1940 Census Population Schedules",
    "Smith, Mary, Year: 1942"), otherwise its date ("1900-1991"). None
    when it has no year.
    """
    for key in ("title", "date_str"):
        # "Born: 1904" in a title is the person's birth, not the record's year.
        text = without_birth_years(str(parsed.get(key) or ""))
        years = [int(y) for y in _RECORD_YEAR.findall(text)]
        if years:
            return min(years), max(years)
    return None


def outside_years(parsed: dict[str, Any], start: str, end: str) -> bool:
    """
    Return whether a record lies wholly outside the checked years: it ends
    before ``start`` or begins after ``end`` (4-digit years, or '' for no
    limit). The catalog's own date filter does not seem to apply (a search
    for 1847-1925 returned 1930 and 1940 censuses), so the window checks.
    """
    span = record_span(parsed)
    if span is None:
        return False
    first, last = span
    if start and last < int(start):
        return True
    return bool(end) and first > int(end)


def cannot_have_served(
    parsed: dict[str, Any], birth_year: int | None, death_year: int | None
) -> bool:
    """
    Return whether a military service, pension, draft or naturalization
    record cannot be the person's by their birth and death years (see
    gwizardnaramerge.service_problem). Such records are dated by their
    series (often 1899-1927 for Civil War cards), so the year check alone
    keeps them.
    """
    return bool(service_problem(parsed, birth_year, death_year))


def _is_naid(text: str) -> bool:
    """Return whether text is a National Archives Identifier on its own."""
    return text.isdigit() and len(text) >= 5


def build_nara_query(terms: dict[str, str], exact: bool = False) -> str:
    """
    Combine search terms into one NARA keyword query.

    The catalog also searches the machine-read text of record images, so
    loose words match any page that has them anywhere, and it has no OR (a
    probe on Nov 28 found "OR" and "|" both read as AND; brackets fail). So
    with a first and a last name, the name is one exact phrase, surname
    first as catalog titles have it: ``"Grant Harold"``, or with a middle
    name ``"Grant Harold Kensington"``. With a married name too, the phrase
    uses the married surname and the birth surname is a further word
    (``"Smith Mary" Kreizer``). Places and keywords are further words, all
    of which a record must have.

    :param terms: The checked terms' text, keyed by term ('first_name',
        'middle_name', 'last_name', 'married_name', 'birth_place',
        'death_place', 'keywords'); empty or missing terms are skipped. Years
        are not part of the query; they filter by record date.
    :param exact: Search the name in the order written ("Harold Kensington
        Grant") instead of surname first.
    :returns: The query, for example '"Smith Mary" Kreizer pension'.
        Keywords that are a NAID on their own are returned alone, to find
        that record.
    """
    first = terms.get("first_name", "").strip()
    middle = terms.get("middle_name", "").strip()
    last = terms.get("last_name", "").strip()
    married = terms.get("married_name", "").strip()
    keywords = terms.get("keywords", "").strip()
    if _is_naid(keywords):
        return keywords

    parts: list[str] = []
    surname = married or last
    if first and surname:
        given = " ".join(part for part in (first, middle) if part)
        name = f"{given} {surname}" if exact else f"{surname} {given}"
        parts.append(f'"{name}"')
        if married and last:
            parts.append(last)
    else:
        # One name alone is searched as words.
        words = " ".join(part for part in (first, middle, last, married) if part)
        if words:
            parts.append(f'"{words}"' if exact and " " in words else words)
    for key in ("birth_place", "death_place"):
        place = terms.get(key, "").strip()
        quoted = f'"{place}"' if " " in place else place
        if place and quoted not in parts:
            parts.append(quoted)
    if keywords:
        parts.append(keywords)
    return " ".join(parts)


# ------------------------------------------------------------
#
# NaraSearchDialog
#
# ------------------------------------------------------------
class NaraSearchDialog(Gtk.Dialog):
    """
    Search and merge dialog querying National Archives (NARA) Catalog records
    with tabular results, allowing users to review matches and launch the
    side-by-side merge dialog.
    """

    MATERIAL_TYPES: list[tuple[str, str]] = [
        ("", _("All Materials")),
        ("textual records", _("Textual Records")),
        ("photographs", _("Photographs / Graphic Materials")),
        ("sound recordings", _("Sound Recordings")),
        ("moving images", _("Moving Images / Film")),
        ("maps", _("Maps / Cartographic")),
        (
            "architectural and engineering drawings",
            _("Architectural and Engineering Drawings"),
        ),
    ]

    def __init__(
        self,
        uistate: Any = None,
        dbstate: Any = None,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        default_query: str = "",
        client: Any = None,
    ) -> None:
        """
        Initialize the NARA search and merge dialog.

        :param uistate: Gramps UI state manager.
        :param dbstate: Gramps database state manager.
        :param target_handle: Handle of the target Gramps Person to merge into.
        :param parent: Parent GTK window for transient placement.
        :param default_query: Optional pre-filled search query.
        :param client: Optional NaraCatalogInterface client for testing.
        """
        super().__init__(
            title=str(_("GWizard NARA Merge")),
            transient_for=parent,
            modal=True,
            destroy_with_parent=True,
        )
        self.set_default_size(950, 600)
        self.set_resizable(True)

        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle

        self.api_key = _get_nara_api_key()
        self.client = client or NaraCatalogInterface(api_key=self.api_key)
        # Page text already read from NARA, by NAID, so that previewing a
        # record and then merging it costs one query, not two.
        self._page_texts: dict[str, dict[str, str]] = {}

        content = self.get_content_area()
        content.set_spacing(10)
        content.set_border_width(12)

        # -----------------------------------------------------------------
        # 1. Target Person Header
        # -----------------------------------------------------------------
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.target_label = Gtk.Label()
        self.target_label.set_xalign(0.0)
        self.target_label.set_hexpand(True)
        header_box.pack_start(self.target_label, True, True, 0)

        self.btn_change_target = Gtk.Button(
            label=_("Change Tar_get..."), use_underline=True
        )
        self.btn_change_target.set_tooltip_text(
            _("Select a different person in your Family Tree as the merge target.")
        )
        self.btn_change_target.connect("clicked", self.cb_change_target)
        header_box.pack_start(self.btn_change_target, False, False, 0)

        content.pack_start(header_box, False, False, 0)
        self._update_target_label()

        # -----------------------------------------------------------------
        # 2. Horizontal Search Criteria Grid
        # -----------------------------------------------------------------
        search_grid = Gtk.Grid()
        search_grid.set_column_spacing(8)
        search_grid.set_row_spacing(4)

        # Rows 0-1: checkable search terms. Each term has a check button
        # above its entry; an unchecked term keeps its text but is left out
        # of the query, so terms can be added or dropped with one click or
        # Alt plus the underlined letter. The checked names and the keywords
        # are combined into NARA's keyword query ("q").
        self.term_checks: dict[str, Any] = {}
        self.term_entries: dict[str, Any] = {}
        for column, (key, label, placeholder, tooltip, width) in enumerate(
            self._term_specs()
        ):
            check = Gtk.CheckButton(label=label, use_underline=True)
            check.set_tooltip_text(
                _(
                    "Include this term in the search. Unchecked terms are kept "
                    "but ignored."
                )
            )
            check.connect("toggled", self.cb_term_toggled, key)
            search_grid.attach(check, column, 0, 1, 1)

            entry = Gtk.Entry()
            if width:
                entry.set_width_chars(width)
            else:
                entry.set_hexpand(True)
            entry.set_placeholder_text(placeholder)
            entry.set_tooltip_text(tooltip)
            entry.connect("activate", self.cb_entry_activate)
            search_grid.attach(entry, column, 1, 1, 1)

            self.term_checks[key] = check
            self.term_entries[key] = entry

        self.first_name_entry = self.term_entries["first_name"]
        self.middle_name_entry = self.term_entries["middle_name"]
        self.last_name_entry = self.term_entries["last_name"]
        self.married_name_entry = self.term_entries["married_name"]
        self.query_entry = self.term_entries["keywords"]

        button_column = len(self.term_entries)
        self.btn_reset = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.btn_reset.set_tooltip_text(
            _(
                "Restore the search terms taken from the target person and "
                "the default selection (first name and last name)."
            )
        )
        self.btn_reset.connect("clicked", self.cb_reset_terms)
        search_grid.attach(self.btn_reset, button_column, 1, 1, 1)

        self.btn_search = Gtk.Button(label=_("_Search"), use_underline=True)
        self.btn_search.get_style_context().add_class("suggested-action")
        self.btn_search.set_tooltip_text(
            _("Search the National Archives Catalog using the checked terms.")
        )
        self.btn_search.connect("clicked", self.cb_search)
        search_grid.attach(self.btn_search, button_column + 1, 1, 1, 1)

        # Row 2: options under the name and date columns, as on the WikiTree
        # dialog: Exact name under the names, the years after death under
        # the death columns.
        term_keys = [key for key, *_rest in self._term_specs()]
        self.exact_check = Gtk.CheckButton(label=_("E_xact name"), use_underline=True)
        self.exact_check.set_tooltip_text(
            _(
                "Search the name in the order written, for example "
                '"Lyman Angus MacDonald". Without it the name is searched '
                'surname first, as catalog titles have it: "MacDonald Lyman '
                'Angus".'
            )
        )
        # Offered only for a target person known by another first name.
        self.given_choices: list[str] = []
        self.btn_other_name = Gtk.Button()
        self.btn_other_name.set_no_show_all(True)
        self.btn_other_name.set_tooltip_text(
            _(
                "Put another first name of this person in the First Name box: "
                "a nickname, call name or alternate name from the Family Tree. "
                "Press Search to use it; each search counts toward NARA's "
                "monthly limit."
            )
        )
        self.btn_other_name.connect("clicked", self.cb_other_name)
        name_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        name_box.pack_start(self.exact_check, False, False, 0)
        name_box.pack_start(self.btn_other_name, False, False, 0)
        search_grid.attach(name_box, 0, 2, term_keys.index("birth_year"), 1)

        after_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        after_label = Gtk.Label(label=_("Records up to"))
        after_box.pack_start(after_label, False, False, 0)
        self.after_death_spin = Gtk.SpinButton.new_with_range(0, 100, 1)
        self.after_death_spin.set_value(RECORD_YEARS_AFTER_DEATH)
        self.after_death_spin.set_tooltip_text(
            _(
                "With Death Year checked, find records dated up to this many "
                "years after the death year (pensions and estate papers come "
                "after a death)."
            )
        )
        after_box.pack_start(self.after_death_spin, False, False, 0)
        after_box.pack_start(Gtk.Label(label=_("years after death")), False, False, 0)
        search_grid.attach(after_box, term_keys.index("death_year"), 2, 2, 1)

        # Row 3: material type and online only
        filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        filter_box.pack_start(Gtk.Label(label=_("Material Type:")), False, False, 0)
        self.material_combo = Gtk.ComboBoxText()
        for code, label in self.MATERIAL_TYPES:
            self.material_combo.append(code, label)
        self.material_combo.set_active(0)
        filter_box.pack_start(self.material_combo, False, False, 0)
        self.online_check = Gtk.CheckButton(label=_("Online only"))
        self.online_check.set_tooltip_text(
            _("Restrict results to records with digitized online assets.")
        )
        self.online_check.set_active(False)
        filter_box.pack_start(self.online_check, False, False, 0)
        search_grid.attach(filter_box, 0, 3, button_column + 2, 1)

        # Row 4: maximum number of records
        adv_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        limit_label = Gtk.Label(label=_("Max Records:"))
        adv_box.pack_start(limit_label, False, False, 0)

        limit_adj = Gtk.Adjustment(value=25, lower=1, upper=100, step_increment=5)
        self.limit_spin = Gtk.SpinButton(adjustment=limit_adj, climb_rate=1, digits=0)
        adv_box.pack_start(self.limit_spin, False, False, 0)

        search_grid.attach(adv_box, 0, 4, button_column + 2, 1)

        content.pack_start(search_grid, False, False, 0)

        # -----------------------------------------------------------------
        # 3. Status Message
        # -----------------------------------------------------------------
        self.status_label = Gtk.Label()
        # Status and error messages can be selected and copied.
        self.status_label.set_selectable(True)
        self.status_label.set_xalign(0.0)
        self.status_label.set_line_wrap(True)
        self.status_label.set_text(
            _(
                "Check the terms to search on and click Search, or enter a "
                "NAID as the only keyword. Alt plus an underlined letter "
                "checks or unchecks a term."
            )
        )
        content.pack_start(self.status_label, False, False, 0)

        # -----------------------------------------------------------------
        # 4. Results Table
        # -----------------------------------------------------------------
        # Model columns:
        # 0: NAID (str)
        # 1: Title (str)
        # 2: Person creator(s), or a dash (str)
        # 3: Creator(s), own or the nearest ancestor's (str)
        # 4: Date (str)
        # 5: Material Type (str)
        # 6: Digital Media (str)
        # 7: Raw match data / hit (object)
        # 8: Can merge as a person (bool)
        # 9: Match text, such as "92%" (str)
        # 10: Match score, for sorting (float)
        self.results_store = Gtk.ListStore(
            str, str, str, str, str, str, str, object, bool, str, float
        )
        self.tree_view = Gtk.TreeView(model=self.results_store)
        self.tree_view.set_rules_hint(True)
        self.tree_view.set_enable_search(True)
        self.tree_view.set_search_column(1)

        self._build_tree_columns()

        selection = self.tree_view.get_selection()
        selection.set_mode(Gtk.SelectionMode.SINGLE)
        selection.connect("changed", self.cb_selection_changed)
        self.tree_view.connect("row-activated", self.cb_row_activated)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_min_content_height(280)
        scrolled.add(self.tree_view)
        content.pack_start(scrolled, True, True, 0)

        # -----------------------------------------------------------------
        # 5. Action Bar
        # -----------------------------------------------------------------
        # Every action button is added with add_button() and a response id,
        # never packed by hand, so GTK places them in the platform's order
        # (gtk-alternative-button-order). Help and Merge keep the window
        # open; cb_response handles them.
        btn_action_help = self.add_button(_("_Help"), Gtk.ResponseType.HELP)
        self.get_action_area().set_child_secondary(btn_action_help, True)

        self.add_button(_("_Close"), Gtk.ResponseType.CLOSE)

        # Preview: look at the selected record's images first (cb_preview).
        self.btn_preview = self.add_button(_("Pre_view..."), RESPONSE_PREVIEW)
        self.btn_preview.set_tooltip_text(
            _(
                "Look at the selected record's images before merging it. "
                "Nothing is added to your tree or media folder."
            )
        )
        self.btn_preview.set_sensitive(False)

        # Merge: review the selected record against the target person and
        # copy its citation and images onto them (cb_attach).
        self.btn_attach = self.add_button(_("_Merge..."), RESPONSE_MERGE)
        self.btn_attach.get_style_context().add_class("suggested-action")
        self.btn_attach.set_tooltip_text(
            _(
                "Review the selected NARA record against the target person and "
                "add it to them as a source and citation, with its images."
            )
        )
        self.btn_attach.set_sensitive(False)

        # Save as CSV: save the results table as shown (cb_save_csv).
        self.btn_save_csv = self.add_button(_("Save as _CSV..."), RESPONSE_SAVE_CSV)
        self.btn_save_csv.set_tooltip_text(_("Save the results table as a CSV file."))
        self.connect("response", self.cb_response)

        # Pre-populate search entries from target person or default query
        self.default_query = default_query
        self._prefill_entries(default_query=default_query)
        self._apply_default_terms()

        self.show_all()

    def _build_tree_columns(self) -> None:
        """
        Create and append column headers for the search results treeview.

        Columns have fixed starting widths (Title and Creator share what is
        left), so the headers do not jump when results arrive; text that
        does not fit is ellipsized, and every column can still be resized.
        """
        # (title, model column, starting width; 0 = expand to fill)
        cols = [
            (_("NAID"), 0, 90),
            (_("Title"), 1, 0),
            (_("Match"), 9, 120),
            (_("Person"), 2, 150),
            (_("Creator"), 3, 0),
            (_("Date"), 4, 190),
            (_("Material Type"), 5, 120),
            (_("Digital Media"), 6, 110),
        ]
        for title, col_id, width in cols:
            renderer = Gtk.CellRendererText()
            renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(title, renderer, text=col_id)
            # The Match column sorts by its numeric score.
            col.set_sort_column_id(10 if col_id == 9 else col_id)
            col.set_resizable(True)
            col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            if width:
                col.set_fixed_width(width)
            else:
                col.set_expand(True)
                col.set_min_width(150)
            self.tree_view.append_column(col)

    def _prefill_entries(self, default_query: str = "") -> None:
        """
        Pre-fill the search criteria entries from the target Person or query string.

        :param default_query: Fallback query string if no target person is set.
        """
        target_person = None
        db = self.dbstate.db if self.dbstate else None
        if self.target_handle and db:
            try:
                target_person = db.get_person_from_handle(self.target_handle)
            except Exception:
                target_person = None

        if target_person:
            defaults = _extract_person_search_defaults(db, target_person)
            for key in self.term_entries:
                if key != "keywords":
                    self.term_entries[key].set_text(defaults.get(key, ""))
            self.query_entry.set_text("")
            self.given_choices = _first_name_choices(
                target_person, defaults.get("first_name", "")
            )
        else:
            self.given_choices = []
            if default_query:
                self.query_entry.set_text(default_query.strip())
        self._update_other_name_button()

    def _next_first_name(self) -> str:
        """
        Return the person's first name after the one in the First Name box,
        going round through their names, or "" when they have only one.
        """
        if len(self.given_choices) < 2:
            return ""
        current = str(self.first_name_entry.get_text()).strip()
        if current not in self.given_choices:
            return self.given_choices[0]
        place = self.given_choices.index(current) + 1
        return self.given_choices[place % len(self.given_choices)]

    def _update_other_name_button(self) -> None:
        """Name the next first name on its button, or hide the button."""
        name = self._next_first_name()
        self.btn_other_name.set_label(_('Use "%s"') % name if name else "")
        self.btn_other_name.set_visible(bool(name))

    def cb_other_name(self, _widget: Any = None) -> None:
        """
        Put the person's next first name in the First Name box. Middle names
        go with the birth name, so they are left out with another one.
        """
        name = self._next_first_name()
        if not name:
            return
        self.first_name_entry.set_text(name)
        self.term_checks["first_name"].set_active(True)
        if name != self.given_choices[0]:
            self.term_checks["middle_name"].set_active(False)
        self._update_other_name_button()

    @staticmethod
    def _term_specs() -> list[tuple[str, str, str, str, int]]:
        """
        Return (key, check label, placeholder, entry tooltip, width) for each
        search term, in column order. A width of 0 lets the entry expand.

        The underlined letters must not clash with each other, with E_xact
        name, or with the dialog's buttons (Change Tar_get, _Reset, _Search,
        _Merge, _Help, _Close).
        """
        return [
            (
                "first_name",
                _("_First Name"),
                _("Given name"),
                _("First given name (wildcard * allowed)."),
                0,
            ),
            (
                "middle_name",
                _("Mi_ddle Name"),
                _("Other given names"),
                _("Other given names, searched after the first name."),
                10,
            ),
            (
                "last_name",
                _("_Last Name"),
                _("Surname"),
                _("Last name at birth (wildcard * allowed)."),
                0,
            ),
            (
                "married_name",
                _("Married _Name"),
                _("Married surname"),
                _(
                    "Married or other later surname, searched as an extra word. "
                    "Filled from a Married Name alternate name, or for a woman "
                    "from her husband's surname. Pension files for widows often "
                    "name both surnames."
                ),
                12,
            ),
            (
                "birth_year",
                _("_Birth Year"),
                _("YYYY"),
                _(
                    "Birth year. When checked, only records dated in or after "
                    "this year are found (the record's date, not the person's), "
                    "records the person's years rule out are left out, and the "
                    "year counts in the Match score. Uncheck it when the "
                    "tree's date is in doubt."
                ),
                6,
            ),
            (
                "birth_place",
                _("Birth Cit_y"),
                _("City"),
                _("Birth city, searched as a word in the records."),
                12,
            ),
            (
                "death_year",
                _("D_eath Year"),
                _("YYYY"),
                _(
                    "Death year. When checked, only records dated up to the "
                    "chosen number of years after it are found, records the "
                    "person's years rule out are left out, and the year "
                    "counts in the Match score."
                ),
                6,
            ),
            (
                "death_place",
                _("De_ath City"),
                _("City"),
                _("Death city, searched as a word in the records."),
                12,
            ),
            (
                "keywords",
                _("_Keywords"),
                _("Other words, or a NAID"),
                _(
                    "Other words to search for, such as pension, naturalization "
                    "or a regiment. NARA accepts AND, OR, NOT, * and "
                    '"exact phrases". A National Archives Identifier (NAID) '
                    "alone finds that record."
                ),
                0,
            ),
        ]

    def _apply_default_terms(self) -> None:
        """Check the default search terms and uncheck the rest."""
        for key, check in self.term_checks.items():
            check.set_active(SEARCH_TERM_DEFAULTS.get(key, False))
            self._sync_term_entry(key)
        self.exact_check.set_active(False)
        self.after_death_spin.set_value(RECORD_YEARS_AFTER_DEATH)

    def _sync_term_entry(self, key: str) -> None:
        """Make a term's entry editable only while it is checked."""
        self.term_entries[key].set_sensitive(bool(self.term_checks[key].get_active()))

    def _term_value(self, key: str) -> str:
        """Return a term's text, or '' when the term is unchecked."""
        if not self.term_checks[key].get_active():
            return ""
        return str(self.term_entries[key].get_text()).strip()

    def _search_query(self) -> str:
        """Return the NARA keyword query built from the checked terms."""
        terms = {key: self._term_value(key) for key in self.term_entries}
        return build_nara_query(terms, exact=bool(self.exact_check.get_active()))

    def _record_years(self) -> tuple[str, str]:
        """
        Return the (start, end) record years to filter on, each a 4-digit
        year or '': the checked birth year, and the checked death year plus
        the years after death.
        """

        def year(key: str) -> int | None:
            """Return the four-digit year typed in a term entry, or None."""
            text = self._term_value(key)
            return int(text) if len(text) == 4 and text.isdigit() else None

        birth = year("birth_year")
        death = year("death_year")
        start = str(birth) if birth else ""
        end = ""
        if death:
            end = str(death + max(0, int(self.after_death_spin.get_value_as_int())))
        return start, end

    def cb_term_toggled(self, _check: Any, key: str) -> None:
        """Enable or disable a term's entry when its check button is toggled."""
        self._sync_term_entry(key)

    def cb_reset_terms(self, _widget: Any = None) -> None:
        """Restore the starting search values and the default selection."""
        for entry in self.term_entries.values():
            entry.set_text("")
        self._prefill_entries(default_query=self.default_query)
        self._apply_default_terms()

    def _update_target_label(self) -> None:
        """
        Update the target person header label to reflect the current target handle.
        """
        db = self.dbstate.db if self.dbstate else None
        if self.target_handle and db:
            try:
                person = db.get_person_from_handle(self.target_handle)
                if person:
                    name = person.get_primary_name().get_name()
                    gid = person.get_gramps_id()
                    self.target_label.set_markup(
                        _("Merge NARA data into: <b>%(name)s</b> (%(id)s)")
                        % {"name": GLib.markup_escape_text(name), "id": gid}
                    )
                    return
            except Exception as err:
                LOG.warning(
                    "Could not resolve target person %s: %s", self.target_handle, err
                )

        self.target_label.set_markup(
            _("Merge NARA data into: <i>None (will add as a new person)</i>")
        )

    def cb_change_target(self, _widget: Any = None) -> None:
        """
        Prompt the user to choose a different target person from the Family Tree.
        """
        if not self.dbstate or not self.dbstate.db:
            return
        try:
            from gramps.gui.selectors.selectperson import SelectPerson

            sel = SelectPerson(
                self.dbstate,
                self.uistate,
                track=[],
                title=_("Select Merge Target Person"),
            )
            handle = sel.run()
            if handle:
                self.target_handle = handle
                self._update_target_label()
                self._prefill_entries()
                self._refresh_action_buttons()
        except Exception as err:
            LOG.error("Failed to select target person: %s", err)

    def cb_entry_activate(self, _widget: Gtk.Entry) -> None:
        """
        Trigger search when pressing Enter in any search entry box.
        """
        self.cb_search()

    def cb_search(self, _widget: Any = None) -> None:
        """
        Execute search against NARA Catalog API and populate the results table.
        """
        query = self._search_query()
        start_year, end_year = self._record_years()
        limit = int(self.limit_spin.get_value())
        selected_mat = self.material_combo.get_active_id() or None
        online_only = self.online_check.get_active()

        if not query:
            self.status_label.set_text(
                _("Please check and fill in a name, keyword, or NAID to search.")
            )
            return

        self.status_label.set_text(_("Searching National Archives Catalog..."))
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

        try:
            response = self.client.search_records(
                query=query,
                rows=limit,
                material_type=selected_mat,
                available_online=bool(online_only),
                start_year=start_year,
                end_year=end_year,
            )
            hits = self.client.extract_hits(response)
        except Exception as err:
            LOG.error("NARA search failed: %s", err)
            self.status_label.set_text(_("NARA search failed: %s") % str(err))
            return

        self._show_hits(hits, query)

    def _show_hits(self, hits: list[dict[str, Any]], query: str) -> None:
        """
        Fill the results table with NARA search hits and select the first.

        :param query: The query the hits came from, for the status message.
        """
        self.results_store.clear()
        self.btn_attach.set_sensitive(False)
        self.btn_preview.set_sensitive(False)

        if not hits:
            self.status_label.set_text(
                _(
                    "No matching records found in the National Archives Catalog for '%s'. "
                    "Adjust your search terms and try again."
                )
                % query
            )
            return

        match_query = self._match_query()
        # The names sent in the search; none when a NAID was asked for.
        searched_names = (
            []
            if _is_naid(query)
            else [
                name
                for name in (
                    self._term_value(key)
                    for key in (
                        "first_name",
                        "middle_name",
                        "last_name",
                        "married_name",
                    )
                )
                if name
            ]
        )
        places = self._person_places()
        # A record asked for by its NAID is always shown.
        start_year, end_year = ("", "") if _is_naid(query) else self._record_years()
        rows: list[list[Any]] = []
        outside = 0
        not_served = 0
        for hit in hits:
            parsed = NaraCatalogInterface.parse_record(hit)
            if outside_years(parsed, start_year, end_year):
                outside += 1
                continue
            if not _is_naid(query) and cannot_have_served(
                parsed, match_query.birth_year, match_query.death_year
            ):
                not_served += 1
                continue
            people = parsed["person_creators"]
            digital_str = _media_summary(parsed["digital_objects"])
            match = best_match(match_query, parsed)
            text = match_text(match)
            score = match.score
            if match.candidate is None and not match.note:
                # A census page names no one in its title: rank it by
                # whether it is for the person's county or state.
                census = census_place_match(str(parsed["title"] or ""), places)
                if census:
                    text = census
                    score = (
                        CENSUS_COUNTY_SCORE
                        if census == CENSUS_SAME_COUNTY
                        else CENSUS_STATE_SCORE
                    )
                elif only_in_page_text(searched_names, hit):
                    # Nobody to score: say why the record was found.
                    text = PAGE_TEXT_ONLY
            if people:
                person_text = "; ".join(people)
            elif match.candidate is not None:
                person_text = match.candidate.display()
            else:
                person_text = "-"

            rows.append(
                [
                    parsed["naid"],
                    parsed["title"],
                    person_text,
                    self._with_level(
                        "; ".join(parsed["creators"]), parsed["creators_from"]
                    ),
                    self._with_level(parsed["date_str"], parsed["date_from"]),
                    parsed["material_type"] or "-",
                    digital_str,
                    hit,
                    bool(people),
                    text if self._has_query(match_query) else "-",
                    score if self._has_query(match_query) else -1.0,
                ]
            )

        # Best match first; equal scores keep the catalog's order.
        rows.sort(key=lambda row: row[10], reverse=True)
        for row in rows:
            self.results_store.append(row)

        message = _(
            "Found %d matching records in the National Archives Catalog, "
            "best match first."
        ) % len(rows)
        if outside:
            message += " " + (
                _(
                    "%d more were left out, as their dates are outside the checked years."
                )
                % outside
            )
        if not_served:
            message += " " + (
                _(
                    "%d military, pension, draft or naturalization records were "
                    "left out, as the person's birth and death years rule them out."
                )
                % not_served
            )
        self.status_label.set_text(message)

        first_iter = self.results_store.get_iter_first()
        if first_iter:
            self.tree_view.get_selection().select_iter(first_iter)
            self._update_merge_button(self.results_store, first_iter)

    def cb_response(self, _dialog: Any, response: int) -> None:
        """
        Run Help and Merge without closing the window (Gtk.Dialog.run()
        returns on any other response).
        """
        if response == Gtk.ResponseType.HELP:
            self.stop_emission_by_name("response")
            self.cb_help()
        elif response == RESPONSE_MERGE:
            self.stop_emission_by_name("response")
            self.cb_attach()
        elif response == RESPONSE_PREVIEW:
            self.stop_emission_by_name("response")
            self.cb_preview()
        elif response == RESPONSE_SAVE_CSV:
            self.stop_emission_by_name("response")
            self.cb_save_csv()

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_view,
            _("Save NARA Results as CSV"),
            results_csv_name(
                "nara",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.status_label.set_text(message)

    def cb_help(self, _widget: Any = None) -> None:
        """
        Display information explaining NARA search features and filters.
        """
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=_("National Archives (NARA) Search Help"),
        )
        help_text = _(
            "<b>Search Criteria:</b>\n"
            "• <b>Search terms:</b> Names, birth and death years and cities come from "
            "the target person, laid out as on the WikiTree dialog. Check or uncheck a "
            "term (or press Alt plus its underlined letter) to add it to or drop it "
            "from the search; First and Last start checked. <b>Reset</b> restores "
            "them.\n"
            "• <b>Keywords:</b> Other words such as pension, naturalization or a "
            "regiment, or a National Archives Identifier (NAID) on its own.\n"
            "• <b>Names:</b> Searched as one exact phrase, surname first as "
            'catalog titles have it ("Grant Harold"), so records that only have '
            "the words somewhere apart are left out. With Married Name checked, "
            "the married surname is used and the birth surname must also appear.\n"
            "• <b>Exact name:</b> Searches the name in the order written "
            '("Harold Grant").\n'
            "• <b>Birth and Death Year:</b> Filter by the records' dates, not the "
            "person's: from the birth year, and up to the chosen number of years after "
            "the death year (ten by default). Checked years also leave out military, "
            "pension, draft and naturalization records the person could not be in "
            "(a Civil War soldier born in 1855, a naturalization for a child), and "
            "count in the Match score; unchecked, they do neither.\n"
            "• <b>Birth and Death City:</b> A record must also mention each checked "
            "city. Checked or not, census pages for the person's birth or death "
            'county are ranked first ("same county"), then those for the state '
            '("same state").\n'
            '• <b>Match "page text only":</b> The record\'s details name no one, '
            "and the name you searched for is only in the machine-read text of its "
            "page images. Such text is often misread, and the words can be about "
            "someone else, so look at the pages before merging.\n"
            "• <b>Material Type:</b> Narrow records to textual files, photographs, maps, etc.\n"
            "• <b>Online Only:</b> Restrict results to records with digitized online assets (images/documents).\n"
            "• Set the <b>NARA_API_KEY</b> environment variable before launching Gramps to authenticate with the catalog.\n\n"
            "<b>Preview:</b>\n"
            "Select a record and click <b>Preview...</b> to look through its images "
            "before merging. Only the image you are looking at is downloaded, to a "
            "temporary folder that is deleted when Gramps closes. <b>Find Name</b> "
            "reads the pages' machine-read text (one NARA query per record) and goes "
            "to the first page with the first and last name in the search boxes.\n\n"
            "<b>Merge:</b>\n"
            "Select a record and click <b>Merge...</b> (or double-click it) to review it: the left side "
            "shows the NARA citations the person already has, the right side this record's "
            "citation and images with their sizes and whether your tree already has them. "
            "Check the images you want and click "
            "<b>Merge</b>: NARA becomes the repository, the record's series the source, "
            "and the record a citation with its catalog link. New images are saved under "
            "the NARA folder of your media base path (one folder per NAID) and linked to "
            "the citation. Images already in your tree are linked, never added twice."
        )
        dialog.format_secondary_markup(help_text)
        dialog.run()
        dialog.destroy()

    def _match_query(self) -> MatchQuery:
        """
        Return the details to score results against: the names in the
        search boxes (filled from the target person), checked or not, and
        the years only when checked. An unchecked year is left out of the
        scores and of ruling records out (see cannot_have_served), so
        records the tree's dates would rule out can be seen when the dates
        are in doubt.
        """

        def text(key: str) -> str:
            """Return the stripped text of a search term entry."""
            return str(self.term_entries[key].get_text()).strip()

        def year(key: str) -> int | None:
            """Return the four-digit year typed in a term entry, or None."""
            value = self._term_value(key)
            return int(value) if len(value) == 4 and value.isdigit() else None

        surnames = [name for name in (text("last_name"), text("married_name")) if name]
        return MatchQuery(
            given=text("first_name"),
            middle=text("middle_name"),
            surnames=surnames,
            birth_year=year("birth_year"),
            death_year=year("death_year"),
        )

    def _person_places(self) -> list[str]:
        """
        Return the person's birth and death places, to rank census pages
        by, checked or not (they only order the results): the cities in the
        search boxes, and the full places of the target's birth and death
        events ("Philadelphia, Philadelphia, Pennsylvania, USA"), which
        give the county and state.
        """
        places = [
            str(self.term_entries[key].get_text()).strip()
            for key in ("birth_place", "death_place")
        ]
        if self._has_target():
            db = self.dbstate.db
            try:
                person = db.get_person_from_handle(self.target_handle)
                refs = (person.get_birth_ref(), person.get_death_ref())
                for ref in refs if person else ():
                    event = db.get_event_from_handle(ref.ref) if ref else None
                    if event is not None:
                        places.append(place_displayer.display_event(db, event))
            except Exception as err:
                LOG.debug("Could not read the target's places: %s", err)
        return [place for place in places if place]

    @staticmethod
    def _has_query(query: MatchQuery) -> bool:
        """Return True when there is a name to match against."""
        return bool(query.given or query.surnames)

    @staticmethod
    def _with_level(text: str, level: str) -> str:
        """
        Return text for a results cell, noting the ancestor level (such as
        "series") it was taken from; '-' when there is no text.
        """
        if not text:
            return "-"
        if not level:
            return text
        return _("%(text)s (from %(level)s)") % {"text": text, "level": level}

    def _has_target(self) -> bool:
        """Return True when a target person is set and the tree is open."""
        return bool(self.target_handle and self.dbstate and self.dbstate.db)

    def _update_merge_button(self, model: Any, tree_iter: Any) -> None:
        """
        Enable Merge for a selected record when a target person is set;
        otherwise say a target person is needed. Preview only needs a
        record with images.
        """
        self.btn_preview.set_sensitive(
            tree_iter is not None and model.get_value(tree_iter, 6) != _("No")
        )
        self.btn_attach.set_sensitive(tree_iter is not None and self._has_target())
        if tree_iter is not None and not self._has_target():
            self.status_label.set_text(
                _("Choose a target person (Change Target) to merge this record into.")
            )

    def _refresh_action_buttons(self) -> None:
        """Update Merge for the current selection."""
        model, tree_iter = self.tree_view.get_selection().get_selected()
        self._update_merge_button(model, tree_iter)

    def _record_text(self, naid: str) -> dict[str, str] | None:
        """
        Return the machine-read text of a record's images by object ID, or
        None when NARA does not return it. One API call the first time.
        """
        if naid not in self._page_texts:
            try:
                texts = self.client.fetch_record_text(naid)
            except Exception as err:
                LOG.warning("NARA page text for %s failed: %s", naid, err)
                texts = None
            if texts is None:
                return None
            self._page_texts[naid] = texts
        return self._page_texts[naid]

    def cb_preview(self, _widget: Any = None) -> None:
        """
        Look through the selected record's images, and find the searched
        name on them, without merging anything.
        """
        model, tree_iter = self.tree_view.get_selection().get_selected()
        hit = model.get_value(tree_iter, 7) if tree_iter is not None else None
        if not hit:
            return
        parsed = NaraCatalogInterface.parse_record(hit)
        objects = parsed["digital_objects"]
        if not objects:
            return
        naid = str(parsed["naid"])

        def load_texts() -> list[str] | None:
            """Return each image's text, in order. Worker thread."""
            texts = self._record_text(naid)
            if texts is None:
                return None
            return [texts.get(item["object_id"], "") for item in objects]

        from gramps.gui.gwizard.gwizard_filemerge_imagepreview import (
            ImagePreviewDialog,
            PreviewImage,
        )

        query = self._match_query()
        ImagePreviewDialog(
            [
                PreviewImage(item["url"], item["filename"], item["size"])
                for item in objects
            ],
            title=_("NAID %(naid)s: %(title)s")
            % {"naid": naid, "title": parsed["title"]},
            page_url=parsed["web_url"],
            load_texts=load_texts,
            given=query.given,
            surnames=query.surnames,
            texts_tooltip=_("Uses one NARA query per record."),
            parent=self,
            uistate=self.uistate,
        ).run_preview()

    def _page_details(
        self, person_handle: PersonHandle, parsed: dict[str, Any]
    ) -> tuple[dict[int, str], dict[int, str]]:
        """
        Read the record's page text from NARA (one API call) and return a
        description ("<title>, page 3: Claim brief") and the text of each
        page, by image index. Both are empty when there is no text.
        """
        from gramps.gen.gwizard.gwizardnarapages import classify_pages
        from gramps.gui.gwizard.gwizardnaraattachdialog import (
            page_description,
            person_names,
        )

        objects = parsed.get("digital_objects") or []
        naid = str(parsed.get("naid") or "")
        if not objects or not naid or self.client is None:
            return {}, {}
        texts = self._record_text(naid)
        if not texts:
            return {}, {}
        person = self.dbstate.db.get_person_from_handle(person_handle)
        infos = classify_pages(
            [str(item.get("filename") or "") for item in objects],
            [texts.get(str(item.get("object_id") or ""), "") for item in objects],
            person_names(person),
        )
        title = str(parsed.get("title") or naid)
        descriptions = {
            index: page_description(title, info) for index, info in enumerate(infos)
        }
        page_texts = {index: info.text for index, info in enumerate(infos)}
        return descriptions, page_texts

    def cb_attach(self, _widget: Any = None) -> None:
        """
        Open the GWizard merge window for the selected NARA record: the
        record (as an incoming copy of the target person, with its citation
        and images) on the left, the target person on the right. Arrows copy
        the citation and the chosen images; afterwards the new images can
        be downloaded.
        """
        model, tree_iter = self.tree_view.get_selection().get_selected()
        target = self.target_handle
        if tree_iter is None or not target or not self._has_target():
            return
        hit = model.get_value(tree_iter, 7)
        if not hit:
            return
        parsed = NaraCatalogInterface.parse_record(hit)

        # A record dated before the person was born (or a census after they
        # died) is not theirs: say so before anything is merged.
        problem = NaraRecordAttacher(self.dbstate.db).year_problem(target, parsed)
        if problem and not self._ask_merge_anyway(problem):
            self.status_label.set_text(_("Nothing was changed."))
            return

        from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

        self.status_label.set_text(_("Reading the record's pages from NARA..."))
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        descriptions, page_texts = self._page_details(target, parsed)

        gwizard = NaraGWizard(self.dbstate.db)
        try:
            source_handle = gwizard.load_for_person(
                target, parsed, descriptions, page_texts
            )
        except Exception as err:
            LOG.warning("Failed to load NARA record %s: %s", parsed.get("naid"), err)
            self.status_label.set_text(
                _("Could not review the NARA record: %s") % str(err)
            )
            return
        source_db = gwizard.context["source_db"]
        try:
            try:
                merge_dialog = GWizardMergeDialog(
                    self.dbstate,
                    gwizard,
                    PersonHandle(source_handle),
                    PersonHandle(target),
                    parent=self,
                    hidden_sections=ATTACH_HIDDEN_SECTIONS,
                    incoming_title=_("NARA Record: NAID %s") % parsed.get("naid", ""),
                )
            except Exception as err:
                LOG.warning("Failed to open the NARA merge window: %s", err)
                self.status_label.set_text(
                    _("Could not review the NARA record: %s") % str(err)
                )
                return
            merge_dialog.set_title(_("GWizard NARA Merge"))
            try:
                response = merge_dialog.run()
            finally:
                merge_dialog.destroy()
        finally:
            source_db.close()

        if response != Gtk.ResponseType.OK:
            self.status_label.set_text(_("Nothing was changed."))
            return
        self.status_label.set_text(self._finish_attach(target, parsed))

    def _finish_attach(
        self, person_handle: PersonHandle, parsed: dict[str, Any]
    ) -> str:
        """
        After the merge window copied a record over, offer to download the
        new images, link them to the record's citation, and return the
        status message.
        """
        attacher = NaraRecordAttacher(self.dbstate.db)
        images, online = attacher.merged_images(person_handle, parsed)
        # Without a base media path the images would land in the Pictures
        # folder, so they are not offered for download.
        no_base_path = bool(online) and not base_path_configured(self.dbstate.db)
        download = bool(online) and not no_base_path and self._ask_download(online)

        from gramps.gui.utils import ProgressMeter

        meter = None
        if download:
            meter = ProgressMeter(_("Merge NARA Record"), can_cancel=True, parent=self)
            meter.set_pass(
                _("Downloading %d images from NARA...") % len(online), len(online)
            )

        def progress(_done: int, _total: int) -> bool:
            """Step the progress meter; return False once the user cancels."""
            if meter is None:
                return True
            meter.step()
            return not meter.get_cancelled()

        try:
            result = attacher.finish_merge(
                person_handle, parsed, download=download, progress=progress
            )
        except Exception as err:
            LOG.warning("Finishing NARA record %s failed: %s", parsed.get("naid"), err)
            return _(
                "The NARA record was merged, but its images could not be "
                "downloaded or linked to its citation: %s"
            ) % str(err)
        finally:
            if meter is not None:
                meter.close()
        return self._merge_summary(
            result, len(images), len(online), download, no_base_path
        )

    def _ask_merge_anyway(self, problem: str) -> bool:
        """Show why the record may not be the person's; return True to go on."""
        question = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.YES_NO,
            text=_("This record may not be about this person"),
        )
        question.format_secondary_text("%s %s" % (problem, _("Merge it anyway?")))
        try:
            return question.run() == Gtk.ResponseType.YES
        finally:
            question.destroy()

    def _ask_download(self, online: list[Any]) -> bool:
        """Ask whether to download the images now linked by web address."""
        size = format_size(sum(image.size for image in online))
        question = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text=_("Download the NARA images?"),
        )
        question.format_secondary_text(
            _(
                "%(count)d images from this record are linked by their web "
                "address (%(size)s). Download them into your media folder now? "
                "Otherwise they stay linked to NARA's web site."
            )
            % {"count": len(online), "size": size or _("size unknown")}
        )
        try:
            return question.run() == Gtk.ResponseType.YES
        finally:
            question.destroy()

    @staticmethod
    def _merge_summary(
        result: AttachResult,
        images: int,
        online: int,
        download: bool,
        no_base_path: bool = False,
    ) -> str:
        """Return the status message after merging a record."""
        parts = [
            _("The NARA record was merged; this person has %d of its images.") % images
        ]
        if result.event_linked and result.event_type:
            parts.append(_("Their %s event cites the record.") % result.event_type)
        if result.downloaded or result.already_downloaded:
            parts.append(
                _("Images downloaded: %(new)d (already there: %(old)d).")
                % {"new": result.downloaded, "old": result.already_downloaded}
            )
        if online and not download:
            parts.append(_("%d images are linked by their web address.") % online)
        if no_base_path or result.no_base_path:
            parts.append(
                _(
                    "They were not downloaded because this family tree has no "
                    'base media path. Set "Base media path" in Edit > '
                    "Preferences > Family Tree, then merge the record again to "
                    "download them."
                )
            )
        if result.failed:
            parts.append(
                _(
                    "%d images could not be downloaded and are linked by their "
                    "web address instead."
                )
                % len(result.failed)
            )
        if result.cancelled:
            parts.append(_("Downloading was cancelled; the rest were skipped."))
        return " ".join(parts)

    def cb_selection_changed(self, selection: Gtk.TreeSelection) -> None:
        """
        Enable or disable the Merge button based on table row selection.
        """
        model, tree_iter = selection.get_selected()
        self._update_merge_button(model, tree_iter)

    def cb_row_activated(self, _tree: Any, _path: Any, _col: Any) -> None:
        """
        Handle double-clicking a row to open its merge review directly.
        """
        if self.btn_attach.get_sensitive():
            self.cb_attach()

    def get_query_parameters(self) -> dict[str, Any]:
        """
        Retrieve user-entered parameters from the dialog fields.

        :returns: Parameter dictionary for NaraGWizard.
        :rtype: dict[str, Any]
        """
        query = self._search_query()
        start_year, end_year = self._record_years()
        limit = int(self.limit_spin.get_value())
        selected_mat = self.material_combo.get_active_id() or None
        online_only = self.online_check.get_active()

        params: dict[str, Any] = {
            "query": query,
            "limit": limit,
        }
        if start_year:
            params["start_year"] = start_year
        if end_year:
            params["end_year"] = end_year
        if selected_mat:
            params["material_type"] = selected_mat
        if online_only:
            params["available_online"] = True
        return params


# ------------------------------------------------------------
#
# Launcher functions
#
# ------------------------------------------------------------
def _get_nara_api_key() -> str:
    """Return the NARA API key configured in the process environment."""
    return os.environ.get("NARA_API_KEY", "").strip()


def _show_nara_api_error(parent: Any, message: str) -> None:
    """Display an API key configuration or validation error."""
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.OK,
        text=_("Unable to validate NARA API key"),
    )
    dialog.format_secondary_text(message)
    dialog.run()
    dialog.destroy()


def open_nara_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: Any = None,
) -> bool:
    """
    Open the NARA window for a person with one record already listed and
    selected, and go straight to its merge review (the merge window with the
    record on the left and the person on the right). The NARA window stays
    open afterwards. Used by the GWizard Multi-Archive Record Scan.

    :param hit: The record as the NARA search returned it.
    :returns: True (the person may have changed).
    """
    dialog = NaraSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=person_handle,
        parent=parent,
        client=client,
    )
    parsed = NaraCatalogInterface.parse_record(hit)
    dialog._show_hits([hit], str(parsed.get("naid") or ""))

    def cb_open() -> bool:
        """Attach the record once the dialog has opened, if it can be attached."""
        if dialog.btn_attach.get_sensitive():
            dialog.cb_attach()
        return False

    GLib.idle_add(cb_open)
    try:
        dialog.run()
    finally:
        dialog.destroy()
    return True


def ask_nara_parameters(parent: Any, default_query: str = "") -> dict[str, Any] | None:
    """
    Prompt the user with the NARA search dialog.

    :param parent: Parent window.
    :param default_query: Default search query string.
    :returns: Parameter dictionary if accepted, None if canceled.
    """
    dialog = NaraSearchDialog(parent=parent, default_query=default_query)
    response = dialog.run()
    params = (
        dialog.get_query_parameters()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY)
        else None
    )
    dialog.destroy()
    return params


def load_nara_gwizard(db: Any, params: dict[str, Any]) -> Any:
    """
    Initialize and run connect and load steps for NaraGWizard.

    :param db: Active Gramps target database.
    :param params: Dictionary of parameters from NaraSearchDialog.
    :returns: Loaded NaraGWizard instance.
    :raises ValueError: If query is missing or connection fails.
    :raises RuntimeError: If loading/parsing records fails.
    """
    from gramps.gen.gwizard.gwizardnaramerge import NaraGWizard

    query = params.get("query", "").strip()
    if not query:
        raise ValueError(str(_("Search query cannot be empty.")))

    gwizard = NaraGWizard(db)
    if not gwizard.run_step("connect", **params):
        raise ValueError(str(_("Could not configure connection to NARA.")))

    try:
        gwizard.run_step("load")
    except Exception as error:
        LOG.error("Failed to load records from NARA: %s", error)
        raise RuntimeError(str(error)) from error

    return gwizard


def run_gwizard_nara_flow(uistate: Any, dbstate: Any, parent: Any = None) -> bool:
    """
    Run the full GWizard NARA merge flow:
    prompt for search terms, query NARA, display potential matches in table,
    and open field merge dialog for selected record.

    :param uistate: Active Gramps UI state manager.
    :param dbstate: Active Gramps database state manager.
    :param parent: Optional parent GTK window.
    :returns: True if the dialog completed.
    """
    if parent is None:
        try:
            parent = uistate.window
        except Exception:
            parent = None

    api_key = _get_nara_api_key()
    if not api_key:
        _show_nara_api_error(
            parent,
            _(
                "Set the NARA_API_KEY environment variable and restart Gramps "
                "before opening the NARA Merge tool."
            ),
        )
        return False

    client = NaraCatalogInterface(api_key=api_key)
    error = client.validate_api_key()
    if error:
        _show_nara_api_error(parent, error)
        return False

    active_handle = None
    try:
        active_handle = uistate.get_active("Person")
    except Exception:
        active_handle = None

    dialog = NaraSearchDialog(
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
