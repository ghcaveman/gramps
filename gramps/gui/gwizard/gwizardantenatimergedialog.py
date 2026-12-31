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
Merge dialog for the GWizard Portail Antenati Merge flow.
"""

from __future__ import annotations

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
from gramps.gen.gwizard.gwizardantenati import get_antenati_ark
from gramps.gui.gwizard.gwizardmergedialog import (
    GWizardMergeDialog,
    create_diff_cell,
)

_ = glocale.translation.sgettext

ARK_KEY = "antenati_ark"


# ------------------------------------------------------------
#
# AntenatiMergeDialog
#
# ------------------------------------------------------------
class AntenatiMergeDialog(GWizardMergeDialog):
    """
    GWizardMergeDialog with a Portail Antenati heading and ARK identifier row.
    """

    def _populate_fields(self) -> None:
        """Build the shared rows, then add the Antenati parts."""
        GWizardMergeDialog._populate_fields(self)
        self._set_incoming_title()
        self._add_antenati_ark_row()

    def _set_incoming_title(self) -> None:
        """Head the incoming column with the Antenati title or query."""
        title = self.gwizard.context.get("source_title")
        if not title:
            return
        label = self._grid.get_child_at(0, 0)
        if label is not None:
            label.set_markup(
                "<b>%s</b>" % GLib.markup_escape_text(_("Incoming: %s") % title)
            )

    def _add_antenati_ark_row(self) -> None:
        """Add an Antenati section with both people's Antenati ARK identifier."""
        left_id_val = (
            get_antenati_ark(self.source_person)
            if self.source_person is not None
            else ""
        )
        right_id_val = (
            get_antenati_ark(self.target_person)
            if self.target_person is not None
            else ""
        )
        left_id = left_id_val or ""
        right_id = right_id_val or ""

        if not (left_id or right_id):
            return

        grid = self._grid
        label = _("Antenati ARK")

        heading = Gtk.Label()
        heading.set_xalign(0.5)
        heading.set_halign(Gtk.Align.FILL)
        heading.set_hexpand(True)
        heading.set_markup("<b>%s</b>" % GLib.markup_escape_text(_("Portail Antenati")))
        grid.attach(heading, 0, self._row_index, 3, 1)
        self._row_index += 1
        grid.attach(
            Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL),
            0,
            self._row_index,
            3,
            1,
        )
        self._row_index += 1

        differs = bool(left_id) != bool(right_id)
        left_cell = create_diff_cell(
            self._format_diff_line(label, left_id, right_id, True, is_left=True),
            differs,
            0.0,
        )
        right_cell = create_diff_cell(
            self._format_diff_line(label, right_id, left_id, True, is_left=False),
            differs,
            0.0,
        )
        self._value_column_size_group.add_widget(left_cell)
        self._value_column_size_group.add_widget(right_cell)
        gap: Gtk.Widget = Gtk.Label(label="")
        if left_id and not right_id:
            gap = self._make_arrow(ARK_KEY, label)
            self._mergeable_count += 1
        grid.attach(left_cell, 0, self._row_index, 1, 1)
        grid.attach(gap, 1, self._row_index, 1, 1)
        grid.attach(right_cell, 2, self._row_index, 1, 1)
        self._row_index += 1
