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
Review window for attaching a Geni profile to an existing person in the family tree.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import threading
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
from gramps.gen.lib import EventType
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardgenimerge import (
    IMAGE_IN_TREE,
    IMAGE_LINKED,
    IMAGE_NEW,
    AttachResult,
    GeniRecordAttacher,
    RecordReview,
    format_size,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

COL_SELECTED = 0
COL_NUMBER = 1
COL_FILENAME = 2
COL_SIZE = 3
COL_STATUS = 4
COL_INDEX = 5


def status_text(status: str) -> str:
    """Format status label for an image/portrait."""
    if status == IMAGE_LINKED:
        return _("Already attached")
    if status == IMAGE_IN_TREE:
        return _("In your tree (will be linked)")
    return _("New")


# ------------------------------------------------------------
#
# GeniAttachDialog
#
# ------------------------------------------------------------
class GeniAttachDialog(Gtk.Dialog):
    """
    Dialog for previewing a Geni profile, selecting portrait images to download,
    choosing an associated genealogical event, and attaching source and citation.
    """

    def __init__(
        self,
        uistate: Any,
        dbstate: Any,
        person_handle: PersonHandle,
        parsed: dict[str, Any],
        parent: Any = None,
        attacher: GeniRecordAttacher | None = None,
    ) -> None:
        """Initialize the review and attach dialog."""
        title = _("Attach Geni Profile — %(name)s") % {
            "name": parsed.get("display_name") or _("Profile")
        }
        Gtk.Dialog.__init__(
            self,
            title=title,
            transient_for=parent,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        self.set_default_size(800, 560)
        self.uistate = uistate
        self.dbstate = dbstate
        self.person_handle = person_handle
        self.parsed = parsed
        self.attacher = attacher or GeniRecordAttacher(dbstate.db)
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

        # Header
        vbox_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_name = Gtk.Label(xalign=0)
        lbl_name.set_markup(
            f"<b>{GLib.markup_escape_text(str(self.parsed.get('display_name') or ''))}</b>"
        )
        vbox_top.pack_start(lbl_name, False, False, 0)

        sub_info = [
            self.parsed.get("birth_year")
            and f"{_('Birth:')} {self.parsed['birth_year']}",
            self.parsed.get("death_year")
            and f"{_('Death:')} {self.parsed['death_year']}",
            self.parsed.get("id") and f"{_('Geni ID:')} {self.parsed['id']}",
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
        self.cb_event_type.append("DEATH", _("Death record"))
        self.cb_event_type.append("MARRIAGE", _("Marriage record"))

        if self.parsed.get("birth_year"):
            self.cb_event_type.set_active_id("BIRTH")
        elif self.parsed.get("death_year"):
            self.cb_event_type.set_active_id("DEATH")
        else:
            self.cb_event_type.set_active_id("NONE")

        hbox_evt.pack_start(self.cb_event_type, False, False, 0)
        content_area.pack_start(hbox_evt, False, False, 0)

        # Image list
        vbox_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl_imgs = Gtk.Label(
            label=f"<b>{_('Profile Portraits / Media:')}</b>", xalign=0
        )
        lbl_imgs.set_use_markup(True)
        vbox_left.pack_start(lbl_imgs, False, False, 0)

        self.store_images = Gtk.ListStore(bool, int, str, str, str, int)
        for img in self.review.images:
            selected = img.index in self.selected_indices
            self.store_images.append(
                [
                    selected,
                    img.index + 1,
                    img.filename or f"portrait_{img.index + 1}.jpg",
                    format_size(img.size) or _("Online"),
                    status_text(img.status),
                    img.index,
                ]
            )

        treeview = Gtk.TreeView(model=self.store_images)
        r_toggle = Gtk.CellRendererToggle()
        r_toggle.connect("toggled", self.cb_image_toggled)
        col_sel = Gtk.TreeViewColumn(_("Select"), r_toggle, active=COL_SELECTED)
        treeview.append_column(col_sel)

        r_num = Gtk.CellRendererText()
        col_num = Gtk.TreeViewColumn(_("Item"), r_num, text=COL_NUMBER)
        treeview.append_column(col_num)

        r_txt = Gtk.CellRendererText()
        col_file = Gtk.TreeViewColumn(_("Portrait File"), r_txt, text=COL_FILENAME)
        col_file.set_expand(True)
        treeview.append_column(col_file)

        col_stat = Gtk.TreeViewColumn(_("Status"), r_txt, text=COL_STATUS)
        treeview.append_column(col_stat)

        scrolled_left = Gtk.ScrolledWindow()
        scrolled_left.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled_left.add(treeview)
        vbox_left.pack_start(scrolled_left, True, True, 0)
        content_area.pack_start(vbox_left, True, True, 0)

        # Status & progress
        self.lbl_progress = Gtk.Label(label="", xalign=0)
        content_area.pack_start(self.lbl_progress, False, False, 0)

        # Dialog Buttons
        self.btn_cancel = self.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        self.btn_attach = self.add_button(_("Attach to Person"), Gtk.ResponseType.OK)
        self.btn_attach.connect("clicked", self.cb_attach_clicked)

        self.show_all()

    def cb_image_toggled(self, widget: Any, path: str) -> None:
        """Handle toggling portrait inclusion."""
        it = self.store_images.get_iter(path)
        current = self.store_images.get_value(it, COL_SELECTED)
        idx = self.store_images.get_value(it, COL_INDEX)
        new_val = not current
        self.store_images.set_value(it, COL_SELECTED, new_val)
        if new_val:
            self.selected_indices.add(idx)
        else:
            self.selected_indices.discard(idx)

    def cb_attach_clicked(self, widget: Any) -> None:
        """Start background attachment thread."""
        self.btn_attach.set_sensitive(False)
        self.btn_cancel.set_sensitive(False)
        self.lbl_progress.set_text(_("Attaching profile..."))

        evt_id = self.cb_event_type.get_active_id()
        evt_type: EventType | None = None
        if evt_id == "BIRTH":
            evt_type = EventType(EventType.BIRTH)
        elif evt_id == "DEATH":
            evt_type = EventType(EventType.DEATH)
        elif evt_id == "MARRIAGE":
            evt_type = EventType(EventType.MARRIAGE)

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
