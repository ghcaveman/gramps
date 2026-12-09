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
Small widgets shared by every GWizard tool.

SelectableLabel and show_copyable_error let users select and copy text
(status lines, error details) so they can paste it into a bug report.
They live in gwizard_filemerge, the lowest GWizard branch, so the merge
window and every branch above can use them.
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
from gi.repository import GLib
from gi.repository import Pango

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale, USER_HOME
from gramps.gui.dialog import ICON

_ = glocale.translation.sgettext


# ------------------------------------------------------------
#
# SelectableLabel
#
# ------------------------------------------------------------
class SelectableLabel(Gtk.Label):
    """Gtk.Label subclass that is selectable, left-aligned, and wrappable by default."""

    def __init__(
        self,
        label: str = "",
        selectable: bool = True,
        wrap: bool = True,
        xalign: float = 0.0,
        markup: bool = False,
        can_focus: bool = False,
        max_width_chars: int | None = None,
        size_request: tuple[int, int] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the selectable label with standard formatting defaults."""
        super().__init__(**kwargs)
        if markup:
            self.set_markup(label)
        else:
            self.set_text(label)

        self.set_selectable(selectable)
        self.set_halign(Gtk.Align.START)
        self.set_xalign(xalign)
        self.set_can_focus(can_focus)

        if wrap:
            self.set_line_wrap(True)
            self.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)

        if max_width_chars is not None:
            self.set_max_width_chars(max_width_chars)

        if size_request is not None:
            self.set_size_request(*size_request)


# ------------------------------------------------------------
#
# show_copyable_error
#
# ------------------------------------------------------------
def show_copyable_error(title: str, message: str, parent: Any = None) -> None:
    """
    Show an error dialog whose message can be selected and copied (for a
    bug report), unlike Gramps' ErrorDialog.

    :param title: Bold first line of the dialog.
    :param message: Details; selectable.
    :param parent: Window the dialog belongs to.
    """
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.NONE,
        text=title,
    )
    dialog.add_button(_("_Close"), Gtk.ResponseType.CLOSE)
    dialog.set_markup(
        '<span weight="bold" size="larger">%s</span>' % GLib.markup_escape_text(title)
    )
    dialog.set_icon(ICON)
    dialog.set_title("%s - Gramps" % title)
    details = SelectableLabel(label=message, can_focus=True)
    dialog.get_message_area().pack_start(details, False, False, 0)
    parent_modal = parent.get_modal() if parent else False
    if parent_modal:
        parent.set_modal(False)
    try:
        dialog.show_all()
        dialog.run()
    finally:
        dialog.destroy()
        if parent_modal:
            parent.set_modal(True)


# ------------------------------------------------------------
#
# ask_copyable_question
#
# ------------------------------------------------------------
def ask_copyable_question(title: str, message: str, parent: Any = None) -> bool:
    """
    Ask a Yes/No warning question whose message can be selected and copied,
    unlike a plain Gtk.MessageDialog's secondary text.

    No has the focus when the dialog opens, so pressing Enter does not
    accept, and the message text is not selected from the start.

    :param title: Bold first line of the dialog.
    :param message: Details; selectable.
    :param parent: Window the dialog belongs to.
    :returns: True if the user chose Yes.
    """
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.YES_NO,
        text=title,
    )
    dialog.set_icon(ICON)
    dialog.set_title("%s - Gramps" % title)
    details = SelectableLabel(label=message, can_focus=True, max_width_chars=70)
    dialog.get_message_area().pack_start(details, False, False, 0)
    parent_modal = parent.get_modal() if parent else False
    if parent_modal:
        parent.set_modal(False)
    try:
        dialog.show_all()
        no_button = dialog.get_widget_for_response(Gtk.ResponseType.NO)
        if no_button is not None:
            no_button.grab_focus()
        response = dialog.run()
    finally:
        dialog.destroy()
        if parent_modal:
            parent.set_modal(True)
    return bool(response == Gtk.ResponseType.YES)


# ------------------------------------------------------------
#
# choose_report_save_path
#
# ------------------------------------------------------------
def choose_report_save_path(
    title: str, default_name: str, parent: Any = None
) -> str | None:
    """
    Ask where to save a report-style file (CSV export and the like).

    The chooser starts in the Gramps report directory
    (paths.report-directory, the folder Gramps reports save to) and
    remembers the folder picked, so every GWizard export and the Gramps
    reports keep using the same place. Returns the chosen path, or None
    if the user cancels.
    """
    folder = config.get("paths.report-directory")
    if not folder or not os.path.isdir(folder):
        folder = USER_HOME
    chooser = Gtk.FileChooserDialog(
        title=title,
        transient_for=parent,
        action=Gtk.FileChooserAction.SAVE,
    )
    chooser.add_buttons(
        _("_Cancel"), Gtk.ResponseType.CANCEL, _("_Save"), Gtk.ResponseType.OK
    )
    chooser.set_do_overwrite_confirmation(True)
    chooser.set_current_folder(folder)
    chooser.set_current_name(default_name)
    try:
        if chooser.run() != Gtk.ResponseType.OK:
            return None
        path = chooser.get_filename()
    finally:
        chooser.destroy()
    if path:
        chosen = os.path.dirname(path)
        if os.path.isdir(chosen):
            config.set("paths.report-directory", chosen)
    return path
