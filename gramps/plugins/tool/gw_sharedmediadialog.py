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
Dialog to review images that are shared by citations without details, and to
detach them from the people they are not of.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
from typing import Any

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.utils.file import media_path_full
from gramps.gui.dialog import OkDialog
from gramps.plugins.tool.gw_mediapreview import PreviewRowsMixin
from gramps.plugins.tool.gwizard_mediafix_common import (
    HeaderLabel,
    SelectableLabel,
    TableLabel,
    reports_apply_errors,
)
from gramps.plugins.tool.gwizardcitationsharedmedia import (
    build_shared_image_rows,
    detach_images,
    shared_image_summary,
)

_ = glocale.translation.sgettext


# ------------------------------------------------------------
#
# SharedMediaDialog
#
# ------------------------------------------------------------
class SharedMediaDialog(PreviewRowsMixin, Gtk.Dialog):
    """Review shared images: what each shows, who has it, and where they were."""

    def __init__(
        self,
        title: str | None = None,
        dbstate: Any = None,
        description: str = "",
        transient_for: Gtk.Window | None = None,
    ) -> None:
        """Build the dialog for the database in ``dbstate``."""
        super().__init__(
            title=title or str(_("Check Shared Images")),
            transient_for=transient_for,
            modal=True,
            destroy_with_parent=True,
        )
        self.dbstate = dbstate
        self.rows = build_shared_image_rows(dbstate.db)
        self.row_targets: list[dict[str, Any]] = []
        self.set_default_size(1360, 720)
        self.init_preview()

        suggested = sum(1 for row in self.rows if row["suggested"])
        self.accept_button = Gtk.Button(
            label=str(_("Accept hints ({number_of})").format(number_of=suggested))
        )
        self.accept_button.set_sensitive(suggested > 0)
        self.accept_button.connect("clicked", self.cb_accept_hints)
        self.add_action_widget(self.accept_button, Gtk.ResponseType.NONE)

        self.apply_button = Gtk.Button(label=str(_("Apply")))
        self.apply_button.set_sensitive(bool(self.rows))
        self.apply_button.connect("clicked", self.cb_apply)
        self.add_action_widget(self.apply_button, Gtk.ResponseType.NONE)

        self.add_button(str(_("_Close")), Gtk.ResponseType.CLOSE)

        content = self.get_content_area()
        content.set_border_width(12)
        content.set_spacing(6)

        if not self.rows:
            done = SelectableLabel(
                label=str(
                    _(
                        "No image is shared by people in different places or "
                        "by deaths of different years."
                    )
                ),
                wrap=False,
            )
            content.add(done)
            return

        content.add(
            SelectableLabel(
                label=str(
                    _(
                        "Of another place: {suggested} | To look at yourself: {unsure}"
                    ).format(suggested=suggested, unsure=len(self.rows) - suggested)
                ),
                wrap=False,
            )
        )
        header_grid = Gtk.Grid()
        header_grid.set_column_spacing(6)
        header_grid.set_hexpand(True)
        header_grid.set_vexpand(False)
        self.column_sizegroups = []
        for column, text in enumerate(
            (
                _("Image"),
                _("What it shows"),
                _("Person"),
                _("Where the person was, or death"),
                _("Detach"),
                _("Hint"),
            )
        ):
            head = HeaderLabel(str(text))
            head.set_halign(Gtk.Align.START)
            head.set_hexpand(column == 5)
            header_grid.attach(head, column, 0, 1, 1)
            group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
            group.add_widget(head)
            self.column_sizegroups.append(group)
        content.add(header_grid)
        content.pack_start(
            self.preview_layout(self.build_rows(self.rows)), True, True, 0
        )
        self.show_row_preview(self.row_targets[0])

        hint_footer = SelectableLabel(
            label=f"{description} ".lstrip()
            + str(
                _(
                    "Press 'Accept hints' to tick the suggested rows, tick or "
                    "clear any others, then press 'Apply'. The citation stays, "
                    "without the image; the image and its file are kept."
                )
            )
        )
        hint_footer.set_size_request(-1, 45)
        content.pack_start(hint_footer, False, False, 0)

    def build_rows(self, entries: list[dict[str, Any]]) -> Gtk.ScrolledWindow:
        """Build the grid: image, what it shows, person, place, tick, hint."""
        grid = Gtk.Grid()
        grid.set_column_spacing(6)
        grid.set_row_spacing(6)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        for index, entry in enumerate(entries):
            labels = []
            for text, width, chars in (
                (f"{entry['media_title']} ({entry['media_id']})", 240, 34),
                (entry["shows"], 200, 28),
                (f"{entry['name']} ({entry['gramps_id']})", 200, 28),
                (entry["where"], 220, 30),
                (entry["hint_text"], 240, 32),
            ):
                label = TableLabel(label=str(text))
                label.set_size_request(width, -1)
                label.set_max_width_chars(chars)
                labels.append(label)
            check = Gtk.CheckButton()
            check.set_active(False)
            widgets = [*labels[:4], check, labels[4]]
            for column, widget in enumerate(widgets):
                grid.attach(widget, column, index, 1, 1)
                self.column_sizegroups[column].add_widget(widget)
            target = {"entry": entry, "check": check, "hint_label": labels[4]}
            self.watch_row(grid, widgets, target)
            self.row_targets.append(target)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(300)
        scrolled.set_min_content_width(1200)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.add(grid)
        return scrolled

    def update_preview(self, target: dict[str, Any]) -> None:
        """Show the row's image; a double-click on it opens the file."""
        entry = target["entry"]
        media = self.dbstate.db.get_media_from_handle(entry["media"])
        path = media_path_full(self.dbstate.db, media.get_path())
        if not os.path.isfile(path):
            self.preview.show_nothing(
                str(_("The file is missing: {path}")).format(path=path)
            )
            return
        self.preview.show_file(
            path,
            str(_("Is this {name}'s record?")).format(name=entry["name"])
            + "\n"
            + entry["where"],
        )

    def cb_accept_hints(self, _button: Gtk.Button) -> None:
        """Tick the suggested rows."""
        for target in self.row_targets:
            if target["entry"]["suggested"] and target["entry"]["citations"]:
                target["check"].set_active(True)

    @reports_apply_errors
    def cb_apply(self, _button: Gtk.Button) -> None:
        """Detach the image of each ticked row from its person."""
        ticked = [target for target in self.row_targets if target["check"].get_active()]
        if not ticked:
            OkDialog(
                str(_("Nothing to apply")),
                str(_("Press 'Accept hints' or tick a row first.")),
                parent=self,
            )
            return
        count = detach_images(self.dbstate.db, [target["entry"] for target in ticked])
        for target in ticked:
            target["entry"]["citations"] = []
            target["check"].set_active(False)
            target["check"].set_sensitive(False)
            target["hint_label"].set_text(str(_("Detached")))
        OkDialog(
            str(_("Shared images detached")), shared_image_summary(count), parent=self
        )

    def show_dialog(self) -> None:
        """Show the dialog until the user closes it."""
        self.show_all()
        while self.run() not in (
            Gtk.ResponseType.CLOSE,
            Gtk.ResponseType.CANCEL,
            Gtk.ResponseType.DELETE_EVENT,
        ):
            pass
        self.destroy()
