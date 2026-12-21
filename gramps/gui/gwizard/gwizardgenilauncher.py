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
Launcher and search dialog for the GWizard Geni World Family Tree merge flow.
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
from gramps.gen.gwizard.gwizardgenimatch import (
    best_match,
    match_text,
)
from gramps.gen.lib import NameType, Person
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardgenimerge import (
    client_failure_text,
    GeniCatalogInterface,
    GeniGWizard,
    GeniRecordAttacher,
)
from gramps.gui.gwizard.gwizardgeniattachdialog import GeniAttachDialog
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
    "middle_name": False,
    "last_name": True,
    "married_name": False,
    "years": True,
    "location": False,
}

# TreeView column constants
COL_NAME = 0
COL_GENDER = 1
COL_BIRTH = 2
COL_DEATH = 3
COL_LOCATION = 4
COL_MATCH = 5
COL_PHOTO = 6
COL_ID = 7
COL_INDEX = 8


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
        "location": "",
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
                    defaults["location"] = str(
                        place.get_name().get_value() or ""
                    ).strip()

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
# GeniSearchDialog
#
# ------------------------------------------------------------
class GeniSearchDialog(Gtk.Dialog):
    """Interactive search and merge dialog for Geni world family tree profiles."""

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        target_handle: PersonHandle | None = None,
        parent: Any = None,
        client: GeniCatalogInterface | None = None,
    ) -> None:
        """Initialize the search and merge dialog."""
        Gtk.Dialog.__init__(
            self,
            title=_("GWizard Geni World Family Tree Merge"),
            transient_for=parent,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(950, 680)
        self.uistate = uistate
        self.dbstate = dbstate
        self.target_handle = target_handle
        self.client = client or GeniCatalogInterface()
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
        frame_params = Gtk.Frame(label=_("Search Geni World Family Tree"))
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

        vbox_params.pack_start(grid_names, False, False, 0)

        # Row 2: Birth Year, Death Year, Location
        grid_filters = Gtk.Grid()
        grid_filters.set_column_spacing(10)
        grid_filters.set_row_spacing(4)

        self.chk_byear = Gtk.CheckButton(label=_("Birth Year:"))
        self.chk_byear.set_active(bool(self.defaults["birth_year"]))
        self.ent_byear = Gtk.Entry(text=self.defaults["birth_year"])
        self.ent_byear.set_width_chars(6)
        grid_filters.attach(self.chk_byear, 0, 0, 1, 1)
        grid_filters.attach(self.ent_byear, 1, 0, 1, 1)

        self.chk_dyear = Gtk.CheckButton(label=_("Death Year:"))
        self.chk_dyear.set_active(bool(self.defaults["death_year"]))
        self.ent_dyear = Gtk.Entry(text=self.defaults["death_year"])
        self.ent_dyear.set_width_chars(6)
        grid_filters.attach(self.chk_dyear, 2, 0, 1, 1)
        grid_filters.attach(self.ent_dyear, 3, 0, 1, 1)

        self.chk_loc = Gtk.CheckButton(label=_("Location:"))
        self.chk_loc.set_active(bool(self.defaults["location"]))
        self.ent_loc = Gtk.Entry(text=self.defaults["location"])
        grid_filters.attach(self.chk_loc, 4, 0, 1, 1)
        grid_filters.attach(self.ent_loc, 5, 0, 1, 1)

        vbox_params.pack_start(grid_filters, False, False, 0)

        # Row 3: Action & Search Button
        hbox_action = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.btn_search = Gtk.Button(label=_("Search Geni"))
        self.btn_search.connect("clicked", self.cb_search)
        hbox_action.pack_end(self.btn_search, False, False, 0)

        self.spinner = Gtk.Spinner()
        hbox_action.pack_end(self.spinner, False, False, 0)

        vbox_params.pack_start(hbox_action, False, False, 0)

        # Results TreeView
        self.store_results = Gtk.ListStore(str, str, str, str, str, str, str, str, int)
        self.tree_results = Gtk.TreeView(model=self.store_results)
        # The selection, not the cursor: selecting the first result from code
        # does not move the cursor, which left the buttons disabled.
        self.tree_results.get_selection().connect("changed", self.cb_result_selected)

        r_text = Gtk.CellRendererText()
        col_name = Gtk.TreeViewColumn(_("Profile Name"), r_text, text=COL_NAME)
        col_name.set_expand(True)
        col_name.set_sort_column_id(COL_NAME)
        self.tree_results.append_column(col_name)

        col_gender = Gtk.TreeViewColumn(_("Gender"), r_text, text=COL_GENDER)
        self.tree_results.append_column(col_gender)

        col_birth = Gtk.TreeViewColumn(_("Birth"), r_text, text=COL_BIRTH)
        self.tree_results.append_column(col_birth)

        col_death = Gtk.TreeViewColumn(_("Death"), r_text, text=COL_DEATH)
        self.tree_results.append_column(col_death)

        col_loc = Gtk.TreeViewColumn(_("Location"), r_text, text=COL_LOCATION)
        self.tree_results.append_column(col_loc)

        col_match = Gtk.TreeViewColumn(_("Match"), r_text, text=COL_MATCH)
        self.tree_results.append_column(col_match)

        col_photo = Gtk.TreeViewColumn(_("Photo"), r_text, text=COL_PHOTO)
        self.tree_results.append_column(col_photo)

        col_id = Gtk.TreeViewColumn(_("Geni ID"), r_text, text=COL_ID)
        self.tree_results.append_column(col_id)

        scrolled_results = Gtk.ScrolledWindow()
        scrolled_results.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_results.add(self.tree_results)
        content.pack_start(scrolled_results, True, True, 0)

        # Status & usage footer
        self.lbl_status = Gtk.Label(label=self.client.usage.summary_text(), xalign=0)
        self.lbl_status.set_selectable(True)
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
                "Look at the profile's photo before merging or attaching it. "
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
        """Collect current form terms."""
        fn = self.ent_fn.get_text().strip() if self.chk_fn.get_active() else ""
        mn = self.ent_mn.get_text().strip() if self.chk_mn.get_active() else ""
        ln = self.ent_ln.get_text().strip() if self.chk_ln.get_active() else ""
        mnm = self.ent_mnm.get_text().strip() if self.chk_mnm.get_active() else ""

        first_name = " ".join(p for p in (fn, mn) if p)
        last_name = mnm or ln

        b_yr = self.ent_byear.get_text().strip() if self.chk_byear.get_active() else ""
        d_yr = self.ent_dyear.get_text().strip() if self.chk_dyear.get_active() else ""
        loc = self.ent_loc.get_text().strip() if self.chk_loc.get_active() else ""

        return first_name, last_name, b_yr, d_yr, loc

    def cb_search(self, widget: Any) -> None:
        """Execute a background search against Geni."""
        fn, ln, b_yr, d_yr, loc = self.build_query()
        if not fn and not ln:
            self.lbl_status.set_text(
                _("Please specify a first or last name to search.")
            )
            return

        self.btn_search.set_sensitive(False)
        self.spinner.start()
        self.store_results.clear()
        self.hits.clear()
        self.parsed_records.clear()
        self.lbl_status.set_text(_("Searching Geni World Family Tree..."))

        def cb_search_worker() -> None:
            """
            Run the Geni search in the background.
            """
            resp = self.client.search_profiles(
                first_name=fn,
                last_name=ln,
                birth_year=b_yr,
                death_year=d_yr,
                location=loc,
                rows=25,
            )

            def cb_search_finish() -> bool:
                """
                Show the search results or the failure message.
                """
                self.spinner.stop()
                self.btn_search.set_sensitive(True)
                if resp is None:
                    self.lbl_status.set_text(client_failure_text(self.client))
                    return False

                raw_hits = GeniCatalogInterface.extract_hits(resp)
                self._show_hits(raw_hits)
                self.lbl_status.set_text(
                    ngettext(
                        "Found %(count)d profile. %(usage)s",
                        "Found %(count)d profiles. %(usage)s",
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
        self.hits = raw_hits
        self.parsed_records = []

        rec_query: RecordQuery | None = None
        if self.person:
            pname = self.person.get_primary_name()
            fn = str(pname.get_first_name() or "") if pname else ""
            ln = str(surname_text(pname) or "") if pname else ""
            rec_query = RecordQuery(
                given=fn.split()[0] if fn else "",
                middle=" ".join(fn.split()[1:]) if len(fn.split()) > 1 else "",
                surnames=[ln] if ln else [],
                birth_year=(
                    int(self.defaults["birth_year"])
                    if self.defaults["birth_year"]
                    else None
                ),
                death_year=(
                    int(self.defaults["death_year"])
                    if self.defaults["death_year"]
                    else None
                ),
            )

        selected_iter = None
        for idx, hit in enumerate(raw_hits):
            parsed = GeniCatalogInterface.parse_record(hit)
            self.parsed_records.append(parsed)

            m_score_str = "-"
            if rec_query:
                m_res = best_match(rec_query, parsed)
                m_score_str = match_text(m_res)

            photo_avail = _("Yes") if parsed["image_url"] else _("No")
            b_str = str(parsed.get("birth_year") or "")
            d_str = str(parsed.get("death_year") or "")
            loc_str = parsed.get("birth_place") or parsed.get("death_place") or ""

            it = self.store_results.append(
                [
                    parsed["display_name"],
                    parsed.get("gender") or "",
                    b_str,
                    d_str,
                    loc_str,
                    m_score_str,
                    photo_avail,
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
        """Update buttons when a profile is selected."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            self.btn_attach.set_sensitive(False)
            self.btn_merge.set_sensitive(False)
            self.btn_browser.set_sensitive(False)
            self.btn_preview.set_sensitive(False)
            return

        idx = model.get_value(it, COL_INDEX)
        parsed = self.parsed_records[idx]
        self.btn_attach.set_sensitive(bool(self.target_handle))
        self.btn_merge.set_sensitive(True)
        self.btn_browser.set_sensitive(bool(parsed.get("web_url")))
        self.btn_preview.set_sensitive(bool(parsed.get("digital_objects")))

    def cb_save_csv(self, _widget: Any = None) -> None:
        """Save the results table as a CSV file."""
        message = save_tree_as_csv(
            self.tree_results,
            _("Save Geni Results as CSV"),
            results_csv_name(
                "geni",
                self.dbstate.db if self.dbstate else None,
                self.target_handle,
            ),
            parent=self,
        )
        if message:
            self.lbl_status.set_text(message)

    def cb_open_browser(self, widget: Any) -> None:
        """Open profile in web browser."""
        model, it = self.tree_results.get_selection().get_selected()
        if it:
            idx = model.get_value(it, COL_INDEX)
            url = self.parsed_records[idx].get("web_url")
            if url:
                webbrowser.open(url)

    def cb_preview(self, _widget: Any = None) -> None:
        """Look at the selected profile's photo, without merging anything."""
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

        images = [
            PreviewImage(item["url"], item["filename"], item["size"])
            for item in objects
        ]
        ImagePreviewDialog(
            images,
            title=parsed["display_name"],
            page_url=parsed.get("web_url") or "",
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
        dlg = GeniAttachDialog(
            uistate=self.uistate,
            dbstate=self.dbstate,
            person_handle=self.target_handle,
            parsed=parsed,
            parent=self,
        )
        try:
            if dlg.run() == Gtk.ResponseType.OK and dlg.result:
                self.lbl_status.set_text(_("Profile successfully attached to person."))
        finally:
            dlg.destroy()

    def cb_merge(self, widget: Any) -> None:
        """Open side-by-side merge dialog with in-memory database."""
        model, it = self.tree_results.get_selection().get_selected()
        if not it:
            return
        idx = model.get_value(it, COL_INDEX)
        hit = self.hits[idx]

        wizard = GeniGWizard(self.dbstate.db)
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


# ------------------------------------------------------------
#
# Module flow functions
#
# ------------------------------------------------------------
def open_geni_record(
    uistate: Any,
    dbstate: Any,
    person_handle: PersonHandle,
    hit: dict[str, Any],
    parent: Any = None,
    client: GeniCatalogInterface | None = None,
) -> bool:
    """Open the Geni window with a profile preloaded, ready for review."""
    dialog = GeniSearchDialog(
        uistate=uistate,
        dbstate=dbstate,
        target_handle=person_handle,
        parent=parent,
        client=client,
    )
    parsed = GeniCatalogInterface.parse_record(hit)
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


def run_gwizard_geni_flow(
    uistate: Any,
    dbstate: Any,
    parent: Any = None,
    client: GeniCatalogInterface | None = None,
) -> bool:
    """Launch the GWizard Geni World Family Tree merge flow."""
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

    dialog = GeniSearchDialog(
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
