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
Dialog of Fix Sources that splits a source which mixes kinds of record.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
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
from gramps.gui.dialog import OkDialog
from gramps.plugins.tool.gwizard_mediafix_common import (
    HeaderLabel,
    SelectableLabel,
    TableLabel,
    reports_apply_errors,
)
from gramps.plugins.tool.gwizardcitationsplitsource import (
    build_split_rows,
    split_source_summary,
    split_sources,
)

_ = glocale.translation.sgettext


# ------------------------------------------------------------
#
# SplitSourceDialog
#
# ------------------------------------------------------------
class SplitSourceDialog(Gtk.Dialog):
    """Choose the citations to move, and the source to move them to."""

    def __init__(self, dbstate: Any, transient_for: Gtk.Window | None = None) -> None:
        """Build the dialog for the database in ``dbstate``."""
        super().__init__(
            title=str(_("Split mixed sources")),
            transient_for=transient_for,
            modal=True,
            destroy_with_parent=True,
        )
        self.dbstate = dbstate
        self.moved = 0
        self.row_targets: list[dict[str, Any]] = []
        rows = build_split_rows(dbstate.db)
        self.set_default_size(1200, 600)

        total = sum(len(row["citations"]) for row in rows)
        self.accept_button = Gtk.Button(
            label=str(_("Accept hints ({number_of})").format(number_of=total))
        )
        self.accept_button.set_sensitive(total > 0)
        self.accept_button.connect("clicked", self.cb_accept_hints)
        self.add_action_widget(self.accept_button, Gtk.ResponseType.NONE)

        self.apply_button = Gtk.Button(label=str(_("Apply")))
        self.apply_button.set_sensitive(total > 0)
        self.apply_button.connect("clicked", self.cb_apply)
        self.add_action_widget(self.apply_button, Gtk.ResponseType.NONE)

        self.add_button(str(_("_Close")), Gtk.ResponseType.CLOSE)

        content = self.get_content_area()
        content.set_border_width(12)
        content.set_spacing(6)
        if not rows:
            content.add(
                SelectableLabel(
                    label=str(_("No source mixes kinds of record.")), wrap=False
                )
            )
            return
        content.pack_start(self.build_rows(rows), True, True, 0)
        footer = SelectableLabel(
            label=str(
                _(
                    "Two sources were probably merged by mistake. Press 'Accept "
                    "hints' to tick every citation listed, clear any that belong "
                    "where they are, check the new title, then press 'Apply'. The "
                    "new source gets the author, publication information and "
                    "repository of the old one."
                )
            )
        )
        footer.set_size_request(-1, 45)
        content.pack_start(footer, False, False, 0)

    def build_rows(self, rows: list[dict[str, Any]]) -> Gtk.ScrolledWindow:
        """Build the grid: each source, its new title, and its odd citations."""
        grid = Gtk.Grid()
        grid.set_column_spacing(12)
        grid.set_row_spacing(6)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        line = 0
        for row in rows:
            source = HeaderLabel(f"{row['title']} ({row['gramps_id']})")
            source.set_halign(Gtk.Align.START)
            grid.attach(source, 0, line, 5, 1)
            label = TableLabel(label=str(_("Move to source:")), wrap=False)
            grid.attach(label, 0, line + 1, 2, 1)
            entry = Gtk.Entry()
            entry.set_text(row["new_title"])
            entry.set_hexpand(True)
            grid.attach(entry, 2, line + 1, 3, 1)
            for column, text in enumerate(
                (
                    _("Move"),
                    _("Citation"),
                    _("Volume/Page"),
                    _("Person"),
                    _("Image"),
                )
            ):
                head = HeaderLabel(str(text))
                head.set_halign(Gtk.Align.START)
                grid.attach(head, column, line + 2, 1, 1)
            line += 3
            for citation in row["citations"]:
                check = Gtk.CheckButton()
                check.set_active(False)
                grid.attach(check, 0, line, 1, 1)
                for column, (text, chars) in enumerate(
                    (
                        (citation["gramps_id"], 10),
                        (citation["page"] or str(_("(blank)")), 50),
                        (citation["people"], 30),
                        (citation["images"], 36),
                    ),
                    start=1,
                ):
                    cell = TableLabel(label=str(text))
                    cell.set_max_width_chars(chars)
                    grid.attach(cell, column, line, 1, 1)
                self.row_targets.append(
                    {
                        "source": row["source"],
                        "citation": citation["handle"],
                        "entry": entry,
                        "old_title": row["title"],
                        "check": check,
                    }
                )
                line += 1

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(300)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.add(grid)
        return scrolled

    def cb_accept_hints(self, _button: Gtk.Button) -> None:
        """Tick every citation that has not been moved yet."""
        for target in self.row_targets:
            if target["citation"]:
                target["check"].set_active(True)

    @reports_apply_errors
    def cb_apply(self, _button: Gtk.Button) -> None:
        """Move the ticked citations to the source named above them."""
        ticked = [target for target in self.row_targets if target["check"].get_active()]
        if not ticked:
            OkDialog(
                str(_("Nothing to apply")),
                str(_("Press 'Accept hints' or tick a row first.")),
                parent=self,
            )
            return
        choices: dict[Any, tuple[list[Any], str]] = {}
        for target in ticked:
            title = target["entry"].get_text().strip()
            if not title or title == target["old_title"].strip():
                OkDialog(
                    str(_("Another title is needed")),
                    str(
                        _("Give the source to move to a title of its own: {title}")
                    ).format(title=target["old_title"]),
                    parent=self,
                )
                return
            choices.setdefault(target["source"], ([], title))[0].append(
                target["citation"]
            )
        count = split_sources(
            self.dbstate.db,
            [(source, *choice) for source, choice in choices.items()],
        )
        self.moved += count
        for target in ticked:
            target["citation"] = ""
            target["check"].set_active(False)
            target["check"].set_sensitive(False)
        OkDialog(str(_("Sources split")), split_source_summary(count), parent=self)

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
