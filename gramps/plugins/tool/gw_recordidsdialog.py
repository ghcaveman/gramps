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
Dialog to review people and citations whose online record has an ID but no
link, or a link but no ID, and to add what is missing.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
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
from gramps.gen.db import DbTxn
from gramps.gen.gwizard.gwizard_filemerge_recordscan import RateLimiter
from gramps.gui.dialog import ErrorDialog, OkDialog
from gramps.gui.utils import ProgressMeter
from gramps.plugins.tool.gwizard_mediafix_common import (
    HeaderLabel,
    SelectableLabel,
    TableLabel,
    reports_apply_errors,
)
from gramps.plugins.tool.gwizardcitationrecordids import (
    LinkNotes,
    apply_record_id,
    build_record_id_rows,
    check_person_row,
    id_checkers,
    record_id_counts,
    record_id_summary,
    rows_to_check,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)


# ------------------------------------------------------------
#
# RecordIdsDialog
#
# ------------------------------------------------------------
class RecordIdsDialog(Gtk.Dialog):
    """Review record IDs and links: what was found, boxes for both, and a hint."""

    def __init__(
        self,
        title: str | None = None,
        dbstate: Any = None,
        description: str = "",
        transient_for: Gtk.Window | None = None,
    ) -> None:
        """Build the dialog for the database in ``dbstate``."""
        super().__init__(
            title=title or str(_("Record IDs and Links")),
            transient_for=transient_for,
            modal=True,
            destroy_with_parent=True,
        )
        self.dbstate = dbstate
        self.rows = build_record_id_rows(dbstate.db)
        self.row_targets: list[dict[str, Any]] = []
        self.checkers = id_checkers()
        self.set_default_size(1400, 520)

        self.accept_button = Gtk.Button()
        self.accept_button.connect("clicked", self.cb_accept_hints)
        self.add_action_widget(self.accept_button, Gtk.ResponseType.NONE)

        self.apply_button = Gtk.Button(label=str(_("Apply")))
        self.apply_button.connect("clicked", self.cb_apply)
        self.add_action_widget(self.apply_button, Gtk.ResponseType.NONE)

        self.check_button = Gtk.Button()
        self.check_button.connect("clicked", self.cb_check_ids)
        self.add_action_widget(self.check_button, Gtk.ResponseType.NONE)
        self.update_buttons()

        self.add_button(str(_("_Close")), Gtk.ResponseType.CLOSE)

        content = self.get_content_area()
        content.set_border_width(12)
        content.set_spacing(6)

        if not self.rows:
            done = SelectableLabel(
                label=str(_("Every record ID found has its link and attribute.")),
                wrap=False,
            )
            content.add(done)
            return

        counts = record_id_counts(self.rows)
        content.add(
            SelectableLabel(
                label=str(
                    _(
                        "Missing a link: {no_link} | Missing an ID attribute: "
                        "{no_id} | To correct by hand: {conflict}"
                    ).format(**counts)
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
            (_("Person or citation"), _("Found"), _("ID"), _("Link"), _("Hint"))
        ):
            head = HeaderLabel(str(text))
            head.set_halign(Gtk.Align.START)
            head.set_hexpand(column == 4)
            header_grid.attach(head, column, 0, 1, 1)
            group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
            group.add_widget(head)
            self.column_sizegroups.append(group)
        content.add(header_grid)

        content.pack_start(self.build_rows(self.rows), True, True, 0)

        hint_footer = SelectableLabel(
            label=f"{description} ".lstrip()
            + str(
                _(
                    "Press 'Accept hints' to fill in the suggested IDs and links, "
                    "edit any as needed, then press 'Apply'. A citation's link is "
                    "added as a note. An imported _FSLINK or _AMTID event is "
                    "removed once the person has its ID and link. A person "
                    "with two different IDs of one site can be checked with that site."
                )
            )
        )
        hint_footer.set_size_request(-1, 45)
        content.pack_start(hint_footer, False, False, 0)

    def build_rows(self, entries: list[dict[str, Any]]) -> Gtk.ScrolledWindow:
        """Build the grid: the record, what was found, two text boxes, the hint."""
        grid = Gtk.Grid()
        grid.set_column_spacing(6)
        grid.set_row_spacing(6)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        for index, entry in enumerate(entries):
            title = entry["title"]
            if len(title) > 160:
                title = title[:160] + "..."
            record_label = TableLabel(label=f"{title} ({entry['gramps_id']})")
            record_label.set_size_request(260, -1)
            record_label.set_max_width_chars(36)

            found_label = TableLabel(label=entry["found"])
            found_label.set_size_request(200, -1)
            found_label.set_max_width_chars(28)

            id_entry = Gtk.Entry()
            id_entry.set_width_chars(24)
            link_entry = Gtk.Entry()
            link_entry.set_width_chars(44)
            for box in (id_entry, link_entry):
                box.set_text("")
                box.set_sensitive(not entry["conflict"])

            hint_label = TableLabel(label=entry["hint_text"])
            hint_label.set_size_request(240, -1)
            hint_label.set_max_width_chars(32)

            widgets = (record_label, found_label, id_entry, link_entry, hint_label)
            for column, widget in enumerate(widgets):
                grid.attach(widget, column, index, 1, 1)
                if index == 0:
                    self.column_sizegroups[column].add_widget(widget)
            self.row_targets.append(
                {
                    "entry": entry,
                    "id_entry": id_entry,
                    "link_entry": link_entry,
                    "hint_label": hint_label,
                    "remove_events": False,
                }
            )

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(300)
        scrolled.set_min_content_width(1200)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.add(grid)
        return scrolled

    def update_buttons(self) -> None:
        """Set the button labels and which can be pressed, from the rows."""
        hints = sum(1 for row in self.rows if not row["conflict"])
        self.accept_button.set_label(
            str(_("Accept hints ({number_of})").format(number_of=hints))
        )
        self.accept_button.set_sensitive(hints > 0)
        self.apply_button.set_sensitive(
            hints > 0 or any(row["choices"] for row in self.rows)
        )
        unchecked = rows_to_check(self.rows, self.checkers)
        sites = {self.checkers[row["kind"]].title for row in unchecked}
        label = _("Check with {site} ({number_of})")
        if len(sites) != 1:
            label = _("Check online ({number_of})")
        self.check_button.set_label(
            str(label).format(site="".join(sites), number_of=len(unchecked))
        )
        self.check_button.set_sensitive(bool(unchecked))
        self.check_button.set_tooltip_text(
            str(
                _(
                    "Ask the site about people with two different IDs: one may have "
                    "been merged into the other. Needs the GWizard merge tool of "
                    "that site, if it has one that can check."
                )
            )
        )

    def cb_check_ids(self, _button: Gtk.Button) -> None:
        """Look up the IDs that differ, and show which were merged."""
        by_site: dict[str, list[dict[str, Any]]] = {}
        for target in self.row_targets:
            if rows_to_check([target["entry"]], self.checkers):
                source = self.checkers[target["entry"]["kind"]]
                by_site.setdefault(source.source_id, []).append(target)
        problems = []
        for targets in by_site.values():
            source = self.checkers[targets[0]["entry"]["kind"]]
            ready, problem = source.available()
            if ready:
                problem = self._check_targets(targets, source)
            if problem:
                problems.append(f"{source.title}: {problem}")
        self.update_buttons()
        if problems:
            ErrorDialog(
                str(_("Could not check every ID")),
                "\n\n".join(problems),
                parent=self,
            )

    def _check_targets(self, targets: list[dict[str, Any]], source: Any) -> str:
        """Check each row and show the answer; return what went wrong, if anything."""
        limiter = RateLimiter(source.min_interval)
        title = str(_("Checking with {site}")).format(site=source.title)
        meter = ProgressMeter(title, can_cancel=True, parent=self)
        try:
            meter.set_pass(title, len(targets))
            for target in targets:
                if meter.get_cancelled():
                    break
                entry = target["entry"]
                check_person_row(entry, source, limiter.wait)
                target["hint_label"].set_text(entry["hint_text"])
                # The link follows the ID, so only the ID can be edited.
                target["id_entry"].set_sensitive(bool(entry["choices"]))
                meter.step()
        except Exception as err:  # pylint: disable=broad-exception-caught
            # A site reports a lost sign-in or a refusal in its error text.
            LOG.warning("%s ID check stopped", source.title, exc_info=True)
            return str(err) or type(err).__name__
        finally:
            meter.close()
        return ""

    def cb_accept_hints(self, _button: Gtk.Button) -> None:
        """Fill in the suggested IDs and links; typed text is kept."""
        filled = 0
        for target in self.row_targets:
            entry = target["entry"]
            changed = target["remove_events"] = bool(
                entry["events"] and not entry["conflict"]
            )
            for box, key in (
                ("id_entry", "suggested_id"),
                ("link_entry", "suggested_link"),
            ):
                if entry[key] and not target[box].get_text():
                    target[box].set_text(entry[key])
                    changed = True
            filled += changed
        OkDialog(
            str(_("Hints accepted")),
            ngettext(
                "Filled in what is missing for {number_of} record. Review or edit "
                "it, then press Apply.",
                "Filled in what is missing for {number_of} records. Review or edit "
                "them, then press Apply.",
                filled,
            ).format(number_of=filled),
            parent=self,
        )

    @reports_apply_errors
    def cb_apply(self, _button: Gtk.Button) -> None:
        """Add the IDs and links in the boxes to the people and citations."""
        applied = []
        wrong = []
        notes = LinkNotes(self.dbstate.db)
        with DbTxn(_("Record IDs and Links"), self.dbstate.db) as trans:
            for target in self.row_targets:
                if apply_record_id(
                    self.dbstate.db,
                    trans,
                    target["entry"],
                    record_id=target["id_entry"].get_text(),
                    link=target["link_entry"].get_text(),
                    notes=notes,
                    remove_events=target["remove_events"],
                ):
                    applied.append(target)
                elif target["entry"]["choices"] and target["id_entry"].get_text():
                    wrong.append(target)
        for target in wrong:
            target["hint_label"].set_text(
                str(_("Type one of these IDs: {ids}")).format(
                    ids=", ".join(target["entry"]["choices"])
                )
            )
        if not applied:
            OkDialog(
                str(_("Nothing to apply")),
                str(
                    _(
                        "No IDs or links entered. Press 'Accept hints' or type "
                        "them into the boxes first."
                    )
                ),
                parent=self,
            )
            return
        for target in applied:
            target["id_entry"].set_text("")
            target["link_entry"].set_text("")
            target["entry"].update(
                suggested_id="", suggested_link="", events=[], choices=[], ids=[]
            )
            target["remove_events"] = False
            target["hint_label"].set_text(str(_("Done")))
        OkDialog(
            str(_("Record IDs and links added")),
            record_id_summary(len(applied)),
            parent=self,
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
