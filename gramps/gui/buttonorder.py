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

# gui/buttonorder.py

"""Apply a consistent button order to Gramps dialogs."""

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk


# ------------------------------------------------------------
#
# apply_button_order
#
# ------------------------------------------------------------
def apply_button_order(dialog: Gtk.Dialog) -> None:
    """Apply a consistent button order to a dialog.

    The affirmative action button (e.g. OK/Continue/Import) is moved ahead
    of Cancel in the dialog's action area and made the default response, so
    pressing Enter triggers the primary action. This matches the GNOME
    human-interface guideline that the primary action should be prominent.
    """
    action_area = dialog.get_action_area()
    buttons = [
        widget
        for widget in action_area.get_children()
        if isinstance(widget, Gtk.Button)
    ]

    def _response_id(button: Gtk.Button) -> int:
        """
        Return the dialog response id of a button, or -1 if it has none.
        """
        return int(dialog.get_response_for_widget(button))

    ok_buttons = [
        button for button in buttons if _response_id(button) == Gtk.ResponseType.OK
    ]
    other_buttons = [
        button for button in buttons if _response_id(button) != Gtk.ResponseType.OK
    ]

    for button in buttons:
        action_area.remove(button)
    for button in ok_buttons + other_buttons:
        action_area.add(button)
        button.show()

    dialog.set_default_response(Gtk.ResponseType.OK)
