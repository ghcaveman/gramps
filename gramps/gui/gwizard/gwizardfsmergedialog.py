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
Merge dialog for the GWizard FamilySearch Merge flow.

Subclasses GWizardMergeDialog to head the incoming column with the FamilySearch
person identifier or details, and to ask which FamilySearch ID to keep when the
tree person is already linked to another profile.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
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
from gramps.gen.gwizard.gwizardfamilysearch import get_familysearch_id
from gramps.gui.gwizard.gwizardmergedialog import GWizardMergeDialog

_ = glocale.translation.sgettext

RESPONSE_KEEP_ID = 1
RESPONSE_CHANGE_ID = 2


def ask_change_fs_id(parent: Gtk.Window, tree_id: str, incoming_id: str) -> bool | None:
    """
    Ask which FamilySearch ID a person linked to another profile should have.

    :returns: True to change it to the incoming profile's, False to keep it,
        or None to go back without merging.
    """
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.NONE,
        text=_("This person is linked to a different FamilySearch profile"),
    )
    dialog.format_secondary_text(
        _(
            "In your family tree this person has FamilySearch ID %(tree)s, but "
            "the incoming profile is %(incoming)s. They may be two different "
            "people, or duplicates of one person.\n\n"
            "Either way, the details you chose are merged and cited to "
            "%(incoming)s. Which FamilySearch ID should the person have?"
        )
        % {"tree": tree_id, "incoming": incoming_id}
    )
    dialog.add_button(_("_Cancel"), Gtk.ResponseType.CANCEL)
    dialog.add_button(_("Change to %s") % incoming_id, RESPONSE_CHANGE_ID)
    dialog.add_button(_("Keep %s") % tree_id, RESPONSE_KEEP_ID)
    dialog.set_default_response(RESPONSE_KEEP_ID)
    response = dialog.run()
    dialog.destroy()
    return {RESPONSE_KEEP_ID: False, RESPONSE_CHANGE_ID: True}.get(response)


# ------------------------------------------------------------
#
# FamilySearchMergeDialog
#
# ------------------------------------------------------------
class FamilySearchMergeDialog(GWizardMergeDialog):
    """
    GWizardMergeDialog specialized for FamilySearch merge comparisons.
    """

    def _populate_fields(self) -> None:
        """
        Build the shared rows, then update the incoming header title.
        """
        GWizardMergeDialog._populate_fields(self)
        self._set_incoming_title()

    def cb_apply(self, button: Gtk.Button) -> None:
        """
        Settle which FamilySearch ID to keep, if they differ, then apply.
        """
        self.gwizard.context["replace_fs_id"] = False
        if self.target_handle:
            tree_id = get_familysearch_id(
                self.target_db.get_person_from_handle(self.target_handle)
            )
            incoming_id = get_familysearch_id(
                self.source_db.get_person_from_handle(self.source_handle)
            )
            if tree_id and incoming_id and tree_id != incoming_id:
                change = ask_change_fs_id(self, tree_id, incoming_id)
                if change is None:
                    return
                self.gwizard.context["replace_fs_id"] = change
        GWizardMergeDialog.cb_apply(self, button)

    def _set_incoming_title(self) -> None:
        """
        Head the incoming column with the FamilySearch identifier.
        """
        title = self.gwizard.context.get("source_title")
        if not title:
            return
        label = self._grid.get_child_at(0, 0)
        if label is not None:
            label.set_markup(
                "<b>%s</b>"
                % GLib.markup_escape_text(_("Incoming FamilySearch: %s") % title)
            )
            label.set_selectable(True)
