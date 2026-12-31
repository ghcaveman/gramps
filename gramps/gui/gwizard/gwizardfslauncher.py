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
Launcher and search dialog for the GWizard FamilySearch Merge flow.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    other_given_names,
    spouse_names,
)
from gramps.gen.gwizard.gwizardfamilysearch import (
    RELATIVE_TERMS,
    FamilySearchAuthenticationError,
    FamilySearchGWizard,
    FamilySearchInterface,
    extract_familysearch_id,
    get_familysearch_id,
    is_familysearch_id,
    linked_people,
)
from gramps.gen.gwizard.gwizardfsmatch import (
    ID_MATCH_SORT_SCORE,
    id_match_text,
    known_given,
    known_surname,
    match_text,
    relatives_text,
    score_with_relatives,
)
from gramps.gen.types import PersonHandle
from gramps.gen.lib import NameType, Person
from gramps.gui.dialog import ErrorDialog, WarningDialog
from gramps.gui.fs.manager import get_session
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    ask_copyable_question,
    results_csv_name,
    save_tree_as_csv,
)
from .gwizardfsmergedialog import FamilySearchMergeDialog

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

RESPONSE_MERGE = 1

# Response id of the Save as CSV button (a non-closing action button).
RESPONSE_SAVE_CSV = 2

SEARCH_TERM_DEFAULTS: dict[str, bool] = {
    "first_name": True,
    "nickname": False,
    "middle_name": False,
    "last_name": True,
    "gender": True,
    "birth_year": True,
    "birth_place": False,
    "death_year": False,
    "death_place": False,
    "fs_id": True,
    "father_given": True,
    "father_surname": True,
    "mother_given": True,
    "mother_surname": True,
    "spouse_given": True,
    "spouse_surname": True,
}


# ------------------------------------------------------------
#
# Helper functions
#
# ------------------------------------------------------------
def _relative_defaults(db: Any, person: Any) -> dict[str, str]:
    """
    Return the names of the person's parents (main family) and first spouse,
    by search term. Placeholders such as "Unknown" are left out.
    """
    found: dict[str, str] = {}
    family_handle = person.get_main_parents_family_handle()
    family = db.get_family_from_handle(family_handle) if family_handle else None
    if family:
        for role, handle in (
            ("father", family.get_father_handle()),
            ("mother", family.get_mother_handle()),
        ):
            parent = db.get_person_from_handle(handle) if handle else None
            if parent:
                name = parent.get_primary_name()
                found[role + "_given"] = known_given(str(name.get_first_name() or ""))
                found[role + "_surname"] = known_surname(surname_text(name))
    for given, surname in spouse_names(db, person):
        found["spouse_given"] = known_given(given)
        found["spouse_surname"] = known_surname(surname)
        if found["spouse_given"] or found["spouse_surname"]:
            break
    return found


def _extract_person_search_defaults(db: Any, person: Any) -> dict[str, str]:
    """
    Extract default search values (names, dates, FSID) from a Person.
    """
    defaults = {
        "first_name": "",
        "nickname": "",
        "middle_name": "",
        "last_name": "",
        "gender": "",
        "birth_year": "",
        "death_year": "",
        "fs_id": "",
        "birth_place": "",
        "death_place": "",
        **dict.fromkeys(RELATIVE_TERMS, ""),
    }
    if not person:
        return defaults
    if db:
        try:
            defaults.update(_relative_defaults(db, person))
        except Exception:
            LOG.warning("Could not read the person's relatives", exc_info=True)

    pname = person.get_primary_name()
    if pname:
        given_names = str(pname.get_first_name() or "").split()
        if given_names:
            defaults["first_name"] = given_names[0]
            defaults["middle_name"] = " ".join(given_names[1:])
        defaults["last_name"] = str(surname_text(pname) or "").strip()
        others = [
            name
            for name in other_given_names(person)
            if name.casefold() != defaults["first_name"].casefold()
        ]
        defaults["nickname"] = others[0] if others else ""

    defaults["fs_id"] = get_familysearch_id(person)
    defaults["gender"] = {
        Person.MALE: "Male",
        Person.FEMALE: "Female",
    }.get(person.get_gender(), "")

    bref = person.get_birth_ref()
    if bref and db:
        try:
            bevt = db.get_event_from_handle(bref.ref)
            if bevt:
                bdate = bevt.get_date_object()
                if bdate:
                    try:
                        byear = int(bdate.get_year())
                        if byear > 0:
                            defaults["birth_year"] = str(byear)
                    except (TypeError, ValueError):
                        pass
                bplace = bevt.get_place_handle()
                if bplace:
                    bplace_obj = db.get_place_from_handle(bplace)
                    if bplace_obj:
                        defaults["birth_place"] = str(
                            bplace_obj.get_name().get_value() or ""
                        ).strip()
        except Exception:
            pass

    dref = person.get_death_ref()
    if dref and db:
        try:
            devt = db.get_event_from_handle(dref.ref)
            if devt:
                ddate = devt.get_date_object()
                if ddate:
                    try:
                        dyear = int(ddate.get_year())
                        if dyear > 0:
                            defaults["death_year"] = str(dyear)
                    except (TypeError, ValueError):
                        pass
                dplace = devt.get_place_handle()
                if dplace:
                    dplace_obj = db.get_place_from_handle(dplace)
                    if dplace_obj:
                        defaults["death_place"] = str(
                            dplace_obj.get_name().get_value() or ""
                        ).strip()
        except Exception:
            pass

    return defaults


# ------------------------------------------------------------
#
# merge_familysearch_person
#
# ------------------------------------------------------------
def _person_text(db: Any, handle: PersonHandle) -> str:
    """Return a tree person's name and Gramps ID, such as "John Smith [I0001]"."""
    person = db.get_person_from_handle(handle)
    name = person.get_primary_name().get_name()
    return f"{name} [{person.get_gramps_id()}]"


def _confirm_second_link(
    db: Any, fsid: str, others: list[PersonHandle], parent: Any
) -> bool:
    """
    Ask whether to merge a profile that other people in the tree are linked
    to, and return the answer.
    """
    return ask_copyable_question(
        _("This FamilySearch profile is already linked to someone else"),
        _(
            "%(fsid)s is linked to: %(people)s.\n\n"
            "This may be the same person twice in your family tree, or one of "
            "the links may be wrong. If you go on, more than one person can end "
            "up with the details and FamilySearch ID of this profile.\n\n"
            "Merge it anyway?"
        )
        % {
            "fsid": fsid,
            "people": ", ".join(_person_text(db, handle) for handle in others),
        },
        parent=parent,
    )


def merge_familysearch_person(
    dbstate: Any,
    fsid: str,
    target_handle: PersonHandle | None,
    parent: Any = None,
    client: Any = None,
    session: Any = None,
    status: Callable[[str], None] | None = None,
) -> tuple[bool, str]:
    """
    Load a FamilySearch profile and open the side-by-side merge dialog.

    Asks first when someone else in the tree is linked to the profile.

    :param target_handle: Handle of target person in tree. With None it is
        the person linked to the profile, else the best match, else the
        profile is added as a new person.
    :returns: Tuple of (applied, message).
    """

    def show(text: str) -> None:
        """Pass a status message to the caller, if it asked for them."""
        if status is not None:
            status(text)

    clean_fsid = extract_familysearch_id(fsid) or fsid.strip().upper()
    if not clean_fsid:
        return False, _("A valid FamilySearch ID is required.")

    db = dbstate.db if dbstate else None
    if not db:
        return False, _("No open database available for merge.")

    resolved_target: str | None = target_handle
    if resolved_target:
        try:
            if not db.get_person_from_handle(resolved_target):
                resolved_target = None
        except Exception:
            resolved_target = None
    owners = linked_people(db).get(clean_fsid, [])
    if owners and not resolved_target:
        resolved_target = owners[0]
    others = [handle for handle in owners if handle != resolved_target]
    if others and not _confirm_second_link(db, clean_fsid, others, parent):
        return False, _("%s was not merged.") % clean_fsid

    show(_("Loading details for '%s' from FamilySearch...") % clean_fsid)

    try:
        gwizard = FamilySearchGWizard(db)
        if not gwizard.run_step(
            "connect",
            query=clean_fsid,
            fsid=clean_fsid,
            client=client,
            session=session,
            include_spouses=True,
            include_notes=True,
            include_sources=True,
            progress=status,
        ):
            return False, _("Could not configure connection to FamilySearch.")
        gwizard.run_step("load")
    except Exception as err:
        LOG.error(
            "Failed to load records from FamilySearch for %s: %s", clean_fsid, err
        )
        return False, _("Failed to load records from FamilySearch: %s") % str(err)

    source_db = gwizard.context.get("source_db")
    if not source_db or source_db.get_number_of_people() == 0:
        return False, _("No profile data found on FamilySearch for '%s'.") % clean_fsid

    source_handle: PersonHandle | None = None
    for h in source_db.iter_person_handles():
        p = source_db.get_person_from_handle(h)
        if get_familysearch_id(p) == clean_fsid:
            source_handle = h
            break

    if not source_handle:
        handles = list(source_db.iter_person_handles())
        if handles:
            source_handle = handles[0]

    if not source_handle:
        return False, _("No matching incoming person found in staging database.")

    if gwizard.context.get("load_failures"):
        WarningDialog(
            _("Some notes or sources could not be loaded"),
            _(
                "FamilySearch did not give all the notes and sources of %s. You "
                "can merge what is shown, or cancel and try again later."
            )
            % clean_fsid,
            parent=parent,
        )

    if not resolved_target:
        matches = gwizard.match(PersonHandle(source_handle))
        if matches:
            resolved_target = matches[0].get("handle")

    dialog = FamilySearchMergeDialog(
        dbstate=dbstate,
        gwizard=gwizard,
        source_handle=PersonHandle(source_handle),
        target_handle=PersonHandle(resolved_target) if resolved_target else None,
        parent=parent,
    )

    try:
        dialog.show_all()
        response = dialog.run()
        if response in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY):
            return True, _("Successfully merged FamilySearch data.")
        return False, ""
    finally:
        dialog.destroy()


# ------------------------------------------------------------
#
# FamilySearchSearchDialog
#
# ------------------------------------------------------------
class FamilySearchSearchDialog(Gtk.Dialog):
    """
    Search and merge dialog querying FamilySearch profiles with tabular results.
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
        """
        Initialize the FamilySearch search and merge dialog.
        """
        super().__init__(
            title=str(_("GWizard FamilySearch Merge")),
            transient_for=parent,
            modal=True,
            destroy_with_parent=True,
        )
        self.set_default_size(1200, 660)
        self.set_resizable(True)

        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or FamilySearchInterface()
        # True while a profile loads: the window is redrawn meanwhile, so its
        # buttons could be used again.
        self._loading = False

        content = self.get_content_area()
        content.set_spacing(10)
        content.set_border_width(12)

        # 1. Target person header
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.target_label = Gtk.Label()
        self.target_label.set_xalign(0.0)
        self.target_label.set_hexpand(True)
        header_box.pack_start(self.target_label, True, True, 0)
        content.pack_start(header_box, False, False, 0)
        self._update_target_label()

        # 2. Search terms
        search_grid = Gtk.Grid()
        search_grid.set_column_spacing(8)
        search_grid.set_row_spacing(4)
        self.term_checks: dict[str, Any] = {}
        self.term_entries: dict[str, Any] = {}
        # The relatives stand in a row of their own, below the person's terms.
        relative_grid = Gtk.Grid()
        relative_grid.set_column_spacing(8)
        relative_grid.set_row_spacing(4)
        placed = [
            (search_grid, index % 5, index // 5, spec)
            for index, spec in enumerate(self._term_specs())
        ] + [
            (relative_grid, index, 0, spec)
            for index, spec in enumerate(self._relative_specs())
        ]
        for grid, column, line, spec in placed:
            key, label, placeholder, tooltip, width = spec
            check = Gtk.CheckButton(label=label, use_underline=True)
            check.set_tooltip_text(
                _("Include this term in the search. Unchecked terms are kept.")
            )
            check.connect("toggled", self.cb_term_toggled, key)

            entry = Gtk.Entry()
            if width:
                entry.set_width_chars(width)
            else:
                entry.set_hexpand(True)
            entry.set_placeholder_text(placeholder)
            entry.set_tooltip_text(tooltip)
            entry.connect("activate", self.cb_entry_activate)

            field_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            field_box.set_hexpand(True)
            field_box.pack_start(check, False, False, 0)
            field_box.pack_start(entry, False, False, 0)
            grid.attach(field_box, column, line, 1, 1)

            self.term_checks[key] = check
            self.term_entries[key] = entry

        self.given_name_entry = self.term_entries["first_name"]
        self.nickname_entry = self.term_entries["nickname"]
        self.middle_name_entry = self.term_entries["middle_name"]
        self.surname_entry = self.term_entries["last_name"]
        self.birth_year_entry = self.term_entries["birth_year"]
        self.fs_id_entry = self.term_entries["fs_id"]

        # Reset and Search stand at the end of the status line, below.
        self.reset_button = Gtk.Button(label=_("_Reset"), use_underline=True)
        self.reset_button.set_tooltip_text(
            _("Restore the search terms and default selections.")
        )
        self.reset_button.connect("clicked", self.cb_reset_terms)

        self.search_button = Gtk.Button(label=_("_Search"), use_underline=True)
        self.search_button.get_style_context().add_class("suggested-action")
        self.search_button.set_tooltip_text(
            _("Search FamilySearch using the checked terms above.")
        )
        self.search_button.connect("clicked", self.cb_search)

        content.pack_start(search_grid, False, False, 0)
        content.pack_start(relative_grid, False, False, 0)

        # 3. Search status and help, with Reset and Search at its end
        self.status_label = Gtk.Label(label="")
        self.status_label.set_xalign(0.0)
        self.status_label.set_line_wrap(True)
        self.status_label.set_selectable(True)
        self.status_label.set_text(
            _(
                "Check the terms to search on and click Search, or look up "
                "directly by FamilySearch ID."
            )
        )
        status_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_box.pack_start(self.status_label, True, True, 0)
        for button in (self.reset_button, self.search_button):
            button.set_valign(Gtk.Align.CENTER)
            status_box.pack_start(button, False, False, 0)
        content.pack_start(status_box, False, False, 0)

        # 4. Search results
        # Model columns:
        # 0: FamilySearch ID (str)
        # 1: Name (str)
        # 2: Gender (str)
        # 3: Birth Date (str)
        # 4: Birth Place (str)
        # 5: Death Date (str)
        # 6: Death Place (str)
        # 7: Match (str), such as "92%" or "100% (FamilySearch ID)"
        # 8: Match score (float), for sorting the Match column
        # 9: Parents (str)
        # 10: Spouses (str)
        # 11: Linked to (str), the tree people linked to the profile
        self.store = Gtk.ListStore(
            str, str, str, str, str, str, str, str, float, str, str, str
        )
        self.tree_view = Gtk.TreeView(model=self.store)
        self.tree_view.set_headers_visible(True)
        self.tree_view.set_vexpand(True)
        self.tree_view.set_enable_search(True)
        self.tree_view.set_search_column(1)
        self.tree_view.connect("row-activated", self.cb_row_activated)

        for col_title, col_idx, width in (
            (_("FamilySearch ID"), 0, 110),
            (_("Name"), 1, 180),
            (_("Match"), 7, 70),
            (_("Gender"), 2, 65),
            (_("Birth Date"), 3, 110),
            (_("Birth Place"), 4, 150),
            (_("Death Date"), 5, 110),
            (_("Death Place"), 6, 150),
            (_("Parents"), 9, 170),
            (_("Spouse"), 10, 130),
            (_("Linked to"), 11, 120),
        ):
            renderer = Gtk.CellRendererText()
            expand = col_idx in (1, 4, 6, 9, 10, 11)
            if expand:
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(col_title, renderer, text=col_idx)
            col.set_min_width(width)
            col.set_resizable(True)
            col.set_expand(expand)
            # The Match column sorts by its numeric score.
            col.set_sort_column_id(8 if col_idx == 7 else col_idx)
            self.tree_view.append_column(col)

        selection = self.tree_view.get_selection()
        selection.set_mode(Gtk.SelectionMode.SINGLE)
        selection.connect("changed", self.cb_selection_changed)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        scroll.add(self.tree_view)
        scroll.set_min_content_height(280)
        content.pack_start(scroll, True, True, 0)

        # 5. Action bar
        self.add_button(_("_Close"), Gtk.ResponseType.CLOSE)
        self.merge_button = self.add_button(_("Compare / _Merge..."), RESPONSE_MERGE)
        self.merge_button.get_style_context().add_class("suggested-action")
        self.merge_button.set_tooltip_text(
            _("Open the field-by-field merge dialog for the selected profile.")
        )
        self.merge_button.set_sensitive(False)

        # Save as CSV: save the results table as shown (cb_save_csv).
        self.btn_save_csv = self.add_button(_("Save as _CSV..."), RESPONSE_SAVE_CSV)
        self.btn_save_csv.set_tooltip_text(_("Save the results table as a CSV file."))
        self.connect("response", self.cb_response)

        self.default_query = default_query
        self._prefill_entries(default_query=default_query)
        self._apply_default_terms()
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
            "First Name, records under either name are found (this searches "
            "twice); checked alone, only this name is searched."
        )
        names = other_given_names(person) if person is not None else []
        if len(names) > 1:
            text += "\n\n" + _("Names in the Family Tree: %s.") % ", ".join(names)
        return str(text)

    @staticmethod
    def _term_specs() -> list[tuple[str, str, str, str, int]]:
        """Return the FamilySearch search fields and their entry hints."""
        return [
            (
                "first_name",
                _("_First Name"),
                _("Given name"),
                _("First given name."),
                0,
            ),
            (
                "nickname",
                _("_Nickname"),
                _("Other first name"),
                FamilySearchSearchDialog._nickname_tooltip(),
                12,
            ),
            (
                "middle_name",
                _("M_iddle Name"),
                _("Other given names"),
                _("Other given names, searched with the first name or nickname."),
                12,
            ),
            (
                "last_name",
                _("_Last Name"),
                _("Surname"),
                _("Surname."),
                0,
            ),
            (
                "gender",
                _("_Gender"),
                _("Male or Female"),
                _("Filter by gender."),
                10,
            ),
            (
                "birth_year",
                _("_Birth Year"),
                _("YYYY or YYYY-MM-DD"),
                _("Birth year or date."),
                14,
            ),
            (
                "birth_place",
                _("Birth L_ocation"),
                _("Place"),
                _("Filter by birth place."),
                16,
            ),
            (
                "death_year",
                _("_Death Year"),
                _("YYYY or YYYY-MM-DD"),
                _("Filter by death year or date."),
                14,
            ),
            (
                "death_place",
                _("Death Loca_tion"),
                _("Place"),
                _("Filter by death place."),
                16,
            ),
            (
                "fs_id",
                _("FamilySearch _ID"),
                _("ID or profile URL"),
                _("Exact FamilySearch ID for direct lookup."),
                18,
            ),
        ]

    @staticmethod
    def _relative_specs() -> list[tuple[str, str, str, str, int]]:
        """Return the search fields for relatives, as in _term_specs."""
        surname = _("Surname")
        given = _("Given name")
        return [
            (
                "father_given",
                _("Father's First Name"),
                given,
                _("The father's given names."),
                14,
            ),
            (
                "father_surname",
                _("Father's Last Name"),
                surname,
                _("The father's surname."),
                14,
            ),
            (
                "mother_given",
                _("Mother's First Name"),
                given,
                _("The mother's given names."),
                14,
            ),
            (
                "mother_surname",
                _("Mother's Last Name"),
                surname,
                _("The mother's surname, usually her maiden name on FamilySearch."),
                14,
            ),
            (
                "spouse_given",
                _("Spouse's First Name"),
                given,
                _("The given name of a husband or wife."),
                14,
            ),
            (
                "spouse_surname",
                _("Spouse's Last Name"),
                surname,
                _(
                    "The surname of a husband or wife; a wife is usually under "
                    "her maiden name on FamilySearch."
                ),
                14,
            ),
        ]

    def _apply_default_terms(self) -> None:
        """Check the default search terms and disable unchecked entries."""
        for key, check in self.term_checks.items():
            check.set_active(SEARCH_TERM_DEFAULTS.get(key, False))
            self._sync_term_entry(key)

    def _sync_term_entry(self, key: str) -> None:
        """Enable a search entry only while its term is checked."""
        self.term_entries[key].set_sensitive(self.term_checks[key].get_active())

    def _term_value(self, key: str) -> str:
        """Return a checked search term's text."""
        if not self.term_checks[key].get_active():
            return ""
        return str(self.term_entries[key].get_text()).strip()

    def _search_givens(self) -> list[str]:
        """
        Return the given names to search, one for each search to make: First
        Name and Nickname as checked, each with the middle name when that is
        checked. One empty name when there are none.
        """
        first_names = [self._term_value("first_name"), self._term_value("nickname")]
        middle_name = self._term_value("middle_name")
        names = [name for name in dict.fromkeys(first_names) if name] or [""]
        return [" ".join(p for p in (name, middle_name) if p) for name in names]

    def _match_query(self) -> RecordQuery:
        """
        Return the details to score results against: the names, years, gender
        and relatives in the search boxes (filled from the target person),
        checked or not.
        """

        def text(key: str) -> str:
            """Return the stripped text of a search term entry."""
            return str(self.term_entries[key].get_text()).strip()

        def year(key: str) -> int | None:
            """Return the four-digit year typed in a term entry, or None."""
            value = text(key)[:4]
            return int(value) if len(value) == 4 and value.isdigit() else None

        surname = text("last_name")
        return RecordQuery(
            given=text("first_name"),
            other_givens=[name for name in (text("nickname"),) if name],
            middle=text("middle_name"),
            surnames=[surname] if surname else [],
            birth_year=year("birth_year"),
            death_year=year("death_year"),
            gender=text("gender").casefold(),
            father_first_name=text("father_given"),
            mother_first_name=text("mother_given"),
            spouses=[(text("spouse_given"), text("spouse_surname"))],
        )

    @staticmethod
    def _ranked_rows(
        results: list[dict[str, Any]], fs_id: str, query: RecordQuery
    ) -> list[list[Any]]:
        """
        Return the results as store rows, best match first: the profile
        looked up by FamilySearch ID at 100%, then the rest by their match
        score. Equal scores keep FamilySearch's own order. Each profile is
        listed once.
        """
        id_row: list[Any] | None = None
        scored: list[tuple[float, list[Any]]] = []
        seen: set[str] = set()
        for res in results:
            fid = res.get("fsid")
            if not fid or fid in seen:
                continue
            seen.add(fid)
            row = [
                fid,
                res.get("name") or "",
                res.get("gender") or "",
                res.get("birth_date") or "",
                res.get("birth_place") or "",
                res.get("death_date") or "",
                res.get("death_place") or "",
            ]
            relatives = [relatives_text(res, kind) for kind in ("parents", "spouses")]
            if fs_id and fid == fs_id:
                id_row = row + [id_match_text(), ID_MATCH_SORT_SCORE] + relatives
            elif query.has_name():
                result = score_with_relatives(query, res)
                match = [match_text(result), result.score]
                scored.append((result.score, row + match + relatives))
            else:
                scored.append((-1.0, row + ["-", -1.0] + relatives))
        scored.sort(key=lambda item: item[0], reverse=True)
        rows = [row for _score, row in scored]
        return [id_row] + rows if id_row else rows

    def _linked_texts(self) -> dict[str, str]:
        """
        Return the tree people linked to each FamilySearch ID, as text for
        the "Linked to" column.
        """
        db = self.dbstate.db if self.dbstate else None
        if not db:
            return {}
        try:
            return {
                fsid: "; ".join(
                    (
                        _("This person")
                        if handle == self.target_handle
                        else _person_text(db, handle)
                    )
                    for handle in handles
                )
                for fsid, handles in linked_people(db).items()
            }
        except Exception:
            LOG.warning("Could not read the linked people", exc_info=True)
            return {}

    def _update_target_label(self) -> None:
        """
        Update the target person header label.
        """
        db = self.dbstate.db if self.dbstate else None
        if self.target_handle and db:
            try:
                person = db.get_person_from_handle(self.target_handle)
                if person:
                    name = person.get_primary_name().get_name()
                    gid = person.get_gramps_id()
                    self.target_label.set_markup(
                        _("Merge FamilySearch data into: <b>%(name)s</b> (%(id)s)")
                        % {"name": GLib.markup_escape_text(name), "id": gid}
                    )
                    return
            except Exception as err:
                LOG.warning(
                    "Could not resolve target person %s: %s",
                    self.target_handle,
                    err,
                )

        self.target_label.set_markup(
            _("Merge FamilySearch data into: <i>None (will add as a new person)</i>")
        )

    def _prefill_entries(self, default_query: str = "") -> None:
        """
        Fill in search fields from the active target person or default query.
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
            self.given_name_entry.set_text(defaults["first_name"])
            self.nickname_entry.set_text(defaults["nickname"])
            self.nickname_entry.set_tooltip_text(self._nickname_tooltip(target_person))
            self.middle_name_entry.set_text(defaults["middle_name"])
            self.surname_entry.set_text(defaults["last_name"])
            self.term_entries["gender"].set_text(defaults["gender"])
            self.birth_year_entry.set_text(defaults["birth_year"])
            self.term_entries["birth_place"].set_text(defaults["birth_place"])
            self.term_entries["death_year"].set_text(defaults["death_year"])
            self.term_entries["death_place"].set_text(defaults["death_place"])
            self.fs_id_entry.set_text(defaults["fs_id"])
            for key in RELATIVE_TERMS:
                self.term_entries[key].set_text(defaults[key])
        elif default_query:
            query = default_query.strip()
            extracted_id = extract_familysearch_id(query)
            if extracted_id:
                self.fs_id_entry.set_text(extracted_id)
            else:
                self.given_name_entry.set_text(query)

    def cb_term_toggled(self, _check: Gtk.CheckButton, key: str) -> None:
        """Enable or disable a search entry when its check button is toggled."""
        self._sync_term_entry(key)

    def cb_reset_terms(self, _widget: Any = None) -> None:
        """Restore the initial search values and default term selections."""
        for entry in self.term_entries.values():
            entry.set_text("")
        self._prefill_entries(default_query=self.default_query)
        self._apply_default_terms()
        self.store.clear()
        self.merge_button.set_sensitive(False)
        self.status_label.set_text(
            _(
                "Check the terms to search on and click Search, or look up "
                "directly by FamilySearch ID."
            )
        )

    def cb_entry_activate(self, _widget: Gtk.Entry) -> None:
        """
        Trigger search on Enter.
        """
        self.cb_search()

    def _show_authentication_error(self, message: str | None = None) -> None:
        """Show the FamilySearch authentication failure dialog."""
        error_message = message or _(
            "Failed authentication with FamilySearch. In the Family Trees "
            "menu, choose FamilySearch Sign in..., then search again."
        )
        self.status_label.set_text(error_message)
        ErrorDialog(
            _("FamilySearch Authentication Failed"),
            error_message,
            parent=self,
        )

    def cb_search(self, _widget: Any = None) -> None:
        """
        Execute search against FamilySearch.
        """
        if self._loading:
            return
        fs_id = extract_familysearch_id(self._term_value("fs_id"))
        givens = self._search_givens()
        given = "".join(givens)
        surname = self._term_value("last_name")
        gender = self._term_value("gender")
        birth = self._term_value("birth_year")
        birth_place = self._term_value("birth_place")
        death = self._term_value("death_year")
        death_place = self._term_value("death_place")
        relatives = {key: self._term_value(key) for key in RELATIVE_TERMS}
        # Sent only when there are some.
        extra: dict[str, Any] = (
            {"relatives": relatives} if any(relatives.values()) else {}
        )

        if not (
            fs_id
            or extra
            or given
            or surname
            or gender
            or birth
            or birth_place
            or death
            or death_place
        ):
            self.status_label.set_text(
                _(
                    "Please check and fill in a name, date, place, gender, "
                    "or FamilySearch ID."
                )
            )
            return

        if not self.client.is_authenticated():
            self._show_authentication_error()
            return

        self.status_label.set_text(_("Searching FamilySearch..."))
        self.search_button.set_sensitive(False)
        self.store.clear()
        self.merge_button.set_sensitive(False)

        def _pump() -> None:
            """Let GTK redraw the window while the search runs."""
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)

        _pump()

        results: list[dict[str, Any]] = []
        try:
            if (
                given
                or extra
                or surname
                or birth
                or gender
                or birth_place
                or death
                or death_place
            ):
                for name in givens:
                    results.extend(
                        self.client.search_person(
                            first_name=name,
                            last_name=surname,
                            birth_date=birth,
                            death_date=death,
                            gender=gender,
                            birth_place=birth_place,
                            death_place=death_place,
                            limit=25,
                            **extra,
                        )
                    )
            if fs_id:
                results.extend(self.client.search_person(query=fs_id))
        except FamilySearchAuthenticationError as err:
            self._show_authentication_error(str(err))
            self.search_button.set_sensitive(True)
            return
        except Exception as err:
            self.status_label.set_text(
                _("Search failed: %(error)s") % {"error": str(err)}
            )
            self.search_button.set_sensitive(True)
            return

        rows = self._ranked_rows(results, fs_id, self._match_query())
        linked = self._linked_texts()
        for row in rows:
            self.store.append(row + [linked.get(row[0], "")])

        count = len(rows)
        if count > 0:
            self.status_label.set_text(
                _(
                    "Found %(count)d matching profiles, best match first. "
                    "Select a profile and click Compare / Merge."
                )
                % {"count": count}
            )
            selection = self.tree_view.get_selection()
            selection.select_path(0)
        else:
            self.status_label.set_text(_("No FamilySearch people found."))

        self.search_button.set_sensitive(True)

    def cb_selection_changed(self, selection: Gtk.TreeSelection) -> None:
        """Enable Compare / Merge only when a result is selected."""
        _model, tree_iter = selection.get_selected()
        self.merge_button.set_sensitive(tree_iter is not None)

    def cb_response(self, _dialog: Any, response: int) -> None:
        """Run Compare / Merge without closing the search dialog."""
        if self._loading:
            self.stop_emission_by_name("response")
        elif response == RESPONSE_MERGE:
            self.stop_emission_by_name("response")
            self.cb_merge()
        elif response == RESPONSE_SAVE_CSV:
            self.stop_emission_by_name("response")
            self.cb_save_csv()

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_view,
            _("Save FamilySearch Results as CSV"),
            results_csv_name(
                "familysearch",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.status_label.set_text(message)

    def cb_row_activated(
        self, _tree: Gtk.TreeView, _path: Gtk.TreePath, _col: Gtk.TreeViewColumn
    ) -> None:
        """
        Double-clicking a row triggers Compare/Merge.
        """
        if self.merge_button.get_sensitive():
            self.cb_merge()

    def cb_merge(self, _widget: Any = None) -> None:
        """
        Load the selected FamilySearch person and open the merge dialog.
        """
        selection = self.tree_view.get_selection()
        model, tree_iter = selection.get_selected()
        if not tree_iter:
            self.status_label.set_text(
                _("Search for and select a FamilySearch person first.")
            )
            return

        fs_id = model.get_value(tree_iter, 0)
        if not fs_id:
            return

        if self._loading:
            return
        self._loading = True
        try:
            merged, message = merge_familysearch_person(
                self.dbstate,
                fs_id,
                self.target_handle,
                parent=self,
                client=self.client,
                status=self._show_status,
            )
        finally:
            self._loading = False
        if merged:
            linked = self._linked_texts()
            for row in self.store:
                row[11] = linked.get(row[0], "")
        if merged and self.target_handle:
            self._prefill_entries()
        if message:
            self.status_label.set_text(message)

    def _show_status(self, text: str) -> None:
        """
        Show a progress message.
        """
        self.status_label.set_text(text)
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)


# ------------------------------------------------------------
#
# run_gwizard_familysearch_flow
#
# ------------------------------------------------------------
def run_gwizard_familysearch_flow(
    uistate: Any, dbstate: Any, parent: Any = None
) -> bool:
    """
    Launch the GWizard FamilySearch search and merge flow.
    """
    active_handle = uistate.get_active("Person") if uistate else None
    # Get the active session to ensure auth state is preserved
    session = get_session(dbstate=dbstate, uistate=uistate)
    dialog = FamilySearchSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=active_handle,
        parent=parent,
        client=FamilySearchInterface(session=session),
    )
    try:
        dialog.show_all()
        dialog.run()
    finally:
        dialog.destroy()
    return True
