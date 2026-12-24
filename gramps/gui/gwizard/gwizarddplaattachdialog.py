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
Review window for attaching a Digital Public Library of America (DPLA) record
to an existing person in the family tree.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import threading
import webbrowser
from typing import Any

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
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import EventType
from gramps.gen.types import PersonHandle
from gramps.gen.utils.db import get_birth_or_fallback, get_death_or_fallback
from gramps.gen.gwizard.gwizarddplamerge import (
    IMAGE_IN_TREE,
    IMAGE_LINKED,
    IMAGE_NEW,
    AttachResult,
    DplaRecordAttacher,
    RecordReview,
    format_size,
)
from gramps.gen.gwizard.gwizarddplapages import classify_page
from gramps.gui.utils import open_file_with_default_application

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

COL_SELECTED = 0
COL_NUMBER = 1
COL_FILENAME = 2
COL_SIZE = 3
COL_STATUS = 4
COL_INDEX = 5


def target_person_text(db: Any, person_handle: PersonHandle) -> str:
    """
    Return the person a record will be attached to, as "Name [ID], 1850-1920",
    so the right person can be checked before attaching.
    """
    person = db.get_person_from_handle(person_handle) if person_handle else None
    if person is None:
        return _("Unknown")
    text = name_displayer.display(person) or _("Unknown")
    if person.get_gramps_id():
        text += f" [{person.get_gramps_id()}]"
    years = []
    for event in (get_birth_or_fallback(db, person), get_death_or_fallback(db, person)):
        year = event.get_date_object().get_year() if event else 0
        years.append(str(year) if year else "")
    if any(years):
        text += ", " + "\u2013".join(years)
    return text


def status_text(status: str) -> str:
    """Format status label for an image/asset."""
    if status == IMAGE_LINKED:
        return _("Already attached")
    if status == IMAGE_IN_TREE:
        return _("In your tree (will be linked)")
    return _("New")


# ------------------------------------------------------------
#
# DplaAttachDialog
#
# ------------------------------------------------------------
class DplaAttachDialog(Gtk.Dialog):
    """
    Dialog for previewing a DPLA record, selecting images/assets to download,
    choosing an associated genealogical event, and attaching source and citation.
    """

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        person_handle: PersonHandle,
        parsed: dict[str, Any],
        parent: Any = None,
        attacher: DplaRecordAttacher | None = None,
    ) -> None:
        """Initialize the review and attach dialog."""
        title = _("Attach DPLA Record — %(title)s") % {
            "title": parsed.get("title") or _("Record")
        }
        Gtk.Dialog.__init__(
            self,
            title=title,
            transient_for=parent,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(850, 600)
        self.uistate = uistate
        self.dbstate = dbstate
        self.person_handle = person_handle
        self.parsed = parsed
        self.attacher = attacher or DplaRecordAttacher(dbstate.db)
        self.review = self.attacher.review(person_handle, parsed)
        self.selected_indices: set[int] = {
            img.index for img in self.review.images if img.status != IMAGE_LINKED
        }
        self.result: AttachResult | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        """Construct GTK layout widgets."""
        content_area = self.get_content_area()
        content_area.set_spacing(10)
        content_area.set_margin_top(10)
        content_area.set_margin_bottom(10)
        content_area.set_margin_start(10)
        content_area.set_margin_end(10)

        # Target person banner, as in the DPLA Merge window
        lbl_target = Gtk.Label(xalign=0)
        lbl_target.set_markup(
            f"<b>{_('Target Person:')}</b> "
            + GLib.markup_escape_text(
                target_person_text(self.dbstate.db, self.person_handle)
            )
        )
        content_area.pack_start(lbl_target, False, False, 0)

        # Header
        vbox_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_title = Gtk.Label(xalign=0)
        lbl_title.set_markup(
            f"<b>{GLib.markup_escape_text(str(self.parsed.get('title') or ''))}</b>"
        )
        vbox_top.pack_start(lbl_title, False, False, 0)

        sub_info = [
            self.parsed.get("data_provider")
            and f"{_('Institution:')} {self.parsed['data_provider']}",
            self.parsed.get("date_str") and f"{_('Date:')} {self.parsed['date_str']}",
            self.parsed.get("id") and f"{_('ID:')} {self.parsed['id'][:12]}...",
        ]
        lbl_sub = Gtk.Label(label=" | ".join(i for i in sub_info if i), xalign=0)
        vbox_top.pack_start(lbl_sub, False, False, 0)
        content_area.pack_start(vbox_top, False, False, 0)

        # Event association selector
        hbox_evt = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_evt = Gtk.Label(label=_("Associate with event:"), xalign=0)
        hbox_evt.pack_start(lbl_evt, False, False, 0)

        self.cb_event_type = Gtk.ComboBoxText()
        self.cb_event_type.append("NONE", _("None (Citation only)"))
        self.cb_event_type.append("BIRTH", _("Birth record"))
        self.cb_event_type.append("DEATH", _("Death / Burial record"))
        self.cb_event_type.append("CENSUS", _("Census / Government document"))
        self.cb_event_type.append("MILITARY", _("Military service"))
        self.cb_event_type.append("RESIDENCE", _("Residence / Local history"))
        self.cb_event_type.append("RECORD", _("Historical Record / Document"))

        desc_text = " ".join(self.parsed.get("description") or [])
        page_cat = classify_page(f"{self.parsed.get('title')} {desc_text}")
        if "Government" in page_cat:
            self.cb_event_type.set_active_id("CENSUS")
        elif "Local" in page_cat:
            self.cb_event_type.set_active_id("RESIDENCE")
        else:
            self.cb_event_type.set_active_id("RECORD")

        hbox_evt.pack_start(self.cb_event_type, False, False, 0)
        content_area.pack_start(hbox_evt, False, False, 0)

        # Paned container: Left = Images / Media, Right = Description
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(400)
        content_area.pack_start(paned, True, True, 0)

        # Left: Files
        vbox_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_imgs = Gtk.Label(label=f"<b>{_('Digital Objects / Media:')}</b>", xalign=0)
        lbl_imgs.set_use_markup(True)
        vbox_left.pack_start(lbl_imgs, False, False, 0)

        self.store_images = Gtk.ListStore(bool, int, str, str, str, int)
        for img in self.review.images:
            selected = img.index in self.selected_indices
            self.store_images.append(
                [
                    selected,
                    img.index + 1,
                    img.filename or f"item_{img.index + 1}.jpg",
                    format_size(img.size) or _("Online"),
                    status_text(img.status),
                    img.index,
                ]
            )

        treeview = Gtk.TreeView(model=self.store_images)
        self.tree_images = treeview
        treeview.connect("row-activated", self.cb_row_activated)
        r_toggle = Gtk.CellRendererToggle()
        r_toggle.connect("toggled", self.cb_image_toggled)
        col_sel = Gtk.TreeViewColumn(_("Select"), r_toggle, active=COL_SELECTED)
        treeview.append_column(col_sel)

        r_num = Gtk.CellRendererText()
        col_num = Gtk.TreeViewColumn(_("Item"), r_num, text=COL_NUMBER)
        treeview.append_column(col_num)

        r_txt = Gtk.CellRendererText()
        col_file = Gtk.TreeViewColumn(_("File / Asset"), r_txt, text=COL_FILENAME)
        col_file.set_expand(True)
        treeview.append_column(col_file)

        col_stat = Gtk.TreeViewColumn(_("Status"), r_txt, text=COL_STATUS)
        treeview.append_column(col_stat)

        scrolled_left = Gtk.ScrolledWindow()
        scrolled_left.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_left.add(treeview)
        vbox_left.pack_start(scrolled_left, True, True, 0)

        # Preview the selected image, or open the item's page online
        hbox_view = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_preview = Gtk.Button(label=_("Preview"))
        self.btn_preview.set_tooltip_text(
            _(
                "Open the selected image in your image viewer. It is downloaded "
                "to a temporary folder; nothing is added to the Family Tree."
            )
        )
        self.btn_preview.connect("clicked", self.cb_preview)
        self.btn_preview.set_sensitive(bool(self.review.images))
        hbox_view.pack_start(self.btn_preview, False, False, 0)
        self.btn_online = Gtk.Button(label=_("View Online"))
        self.btn_online.set_tooltip_text(
            _("Open the item's page at the holding institution in your web browser.")
        )
        self.btn_online.connect("clicked", self.cb_view_online)
        self.btn_online.set_sensitive(bool(self.parsed.get("web_url")))
        hbox_view.pack_start(self.btn_online, False, False, 0)
        vbox_left.pack_start(hbox_view, False, False, 0)
        if self.review.images:
            treeview.get_selection().select_path(Gtk.TreePath.new_first())

        paned.pack1(vbox_left, True, False)

        # Right: Description
        vbox_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_desc = Gtk.Label(
            label=f"<b>{_('Item Description / Abstract:')}</b>", xalign=0
        )
        lbl_desc.set_use_markup(True)
        vbox_right.pack_start(lbl_desc, False, False, 0)

        self.txt_desc = Gtk.TextView()
        self.txt_desc.set_editable(False)
        self.txt_desc.set_wrap_mode(Gtk.WrapMode.WORD)
        buf = self.txt_desc.get_buffer()
        buf.set_text(desc_text or _("(No description available)"))

        scrolled_right = Gtk.ScrolledWindow()
        scrolled_right.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_right.add(self.txt_desc)
        vbox_right.pack_start(scrolled_right, True, True, 0)
        paned.pack2(vbox_right, True, False)

        # Status & progress
        self.lbl_progress = Gtk.Label(label="", xalign=0)
        content_area.pack_start(self.lbl_progress, False, False, 0)

        # Dialog Buttons
        self.btn_cancel = self.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        self.btn_attach = self.add_button(_("Attach to Person"), Gtk.ResponseType.OK)
        self.btn_attach.connect("clicked", self.cb_attach_clicked)

        self.show_all()

    def cb_image_toggled(self, widget: Any, path: str) -> None:
        """Handle toggling asset inclusion."""
        it = self.store_images.get_iter(path)
        current = self.store_images.get_value(it, COL_SELECTED)
        idx = self.store_images.get_value(it, COL_INDEX)
        new_val = not current
        self.store_images.set_value(it, COL_SELECTED, new_val)
        if new_val:
            self.selected_indices.add(idx)
        else:
            self.selected_indices.discard(idx)

    def selected_image(self) -> Any:
        """Return the image of the selected row (the first if none is)."""
        if not self.review.images:
            return None
        model, tree_iter = self.tree_images.get_selection().get_selected()
        if tree_iter is not None:
            index = model.get_value(tree_iter, COL_INDEX)
            for img in self.review.images:
                if img.index == index:
                    return img
        return self.review.images[0]

    def cb_row_activated(self, _tree: Any, _path: Any, _column: Any) -> None:
        """Preview an image on double-click."""
        self.cb_preview(None)

    def cb_preview(self, widget: Any) -> None:
        """Open the selected image in the default viewer, downloading it first."""
        image = self.selected_image()
        if image is None:
            return
        self.btn_preview.set_sensitive(False)
        self.lbl_progress.set_text(_("Opening preview..."))

        def cb_preview_worker() -> None:
            """
            Download the image in the background, then show it.
            """
            path = self.attacher.preview_path(self.parsed, image)

            def cb_preview_finish() -> bool:
                """
                Open the downloaded image, or say it could not be fetched.
                """
                self.btn_preview.set_sensitive(True)
                if path:
                    self.lbl_progress.set_text("")
                    open_file_with_default_application(path, self.uistate)
                else:
                    self.lbl_progress.set_text(
                        _("The image could not be downloaded for a preview.")
                    )
                return False

            GLib.idle_add(cb_preview_finish)

        threading.Thread(target=cb_preview_worker, daemon=True).start()

    def cb_view_online(self, widget: Any) -> None:
        """Open the item's page in the web browser."""
        url = str(self.parsed.get("web_url") or "")
        if url:
            webbrowser.open(url)

    def cb_attach_clicked(self, widget: Any) -> None:
        """Start background attachment thread."""
        self.btn_attach.set_sensitive(False)
        self.btn_cancel.set_sensitive(False)
        self.lbl_progress.set_text(_("Attaching record..."))

        evt_id = self.cb_event_type.get_active_id()
        evt_type: EventType | None = None
        if evt_id == "BIRTH":
            evt_type = EventType(EventType.BIRTH)
        elif evt_id == "DEATH":
            evt_type = EventType(EventType.DEATH)
        elif evt_id == "CENSUS":
            evt_type = EventType(EventType.CENSUS)
        elif evt_id == "MILITARY":
            evt_type = EventType(EventType.MILITARY_SERV)
        elif evt_id == "RESIDENCE":
            evt_type = EventType(EventType.RESIDENCE)
        elif evt_id == "RECORD":
            evt_type = EventType((EventType.CUSTOM, _("Historical Record")))

        chosen_images = [
            img for img in self.review.images if img.index in self.selected_indices
        ]

        def cb_attach_worker() -> None:
            """
            Attach the record in the background, reporting progress.
            """

            def cb_attach_progress(msg: str) -> bool:
                """
                Show a progress message.
                """
                self.lbl_progress.set_text(msg)
                return False

            result = self.attacher.attach_record(
                person_handle=self.person_handle,
                parsed=self.parsed,
                event_type=evt_type,
                images_to_attach=chosen_images,
                progress_callback=lambda m: GLib.idle_add(cb_attach_progress, m),
            )
            self.result = result

            def cb_attach_finish() -> bool:
                """
                Close the dialog once the record is attached.
                """
                self.response(Gtk.ResponseType.OK)
                return False

            GLib.idle_add(cb_attach_finish)

        t = threading.Thread(target=cb_attach_worker, daemon=True)
        t.start()
