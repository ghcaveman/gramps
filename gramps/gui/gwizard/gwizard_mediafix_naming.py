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
The media file naming settings in Preferences.

GWizard Media Fix and the media forms name files from one template, saved for
all family trees. This is its place in Preferences (Family Tree tab, below the
base media path the files are kept in), and the function the "Naming
settings..." buttons use to open it there.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
from html import escape
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import GLib, Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_filemerge_medianaming import (
    FILENAME_TEMPLATE_KEY,
    filename_template,
    format_standard_filename,
)
from gramps.gen.gwizard.gwizard_mediafix_entry import STORE_KEY, template_problem

_ = glocale.translation.sgettext

# What each name part stands for, with the value used in the example name.
NAME_PARTS: list[tuple[str, str, str]] = [
    (
        "ref_id",
        "I00012",
        _("Gramps ID of the person (or family, event, source...) it belongs to"),
    ),
    ("surname", "Smith", _("the person's surname; for a family, the father's")),
    ("given", "John", _("the person's given names")),
    (
        "doc_type",
        "Portrait",
        _("the title without the person's name and the year"),
    ),
    (
        "year",
        "1905",
        _("year in the title, else of the event or media date, else of birth"),
    ),
    ("id", "O00034", _("Gramps ID of the media object itself")),
    ("orig", "IMG_0492", _("the file's original name")),
    ("desc", "Smith, John - Portrait 1905", _("the whole title")),
    ("hash", "3f9a1c", _("a code made from the file's content")),
    ("ext", "jpg", _("the file's extension")),
]


def example_name(template: str) -> str:
    """Return the name a template gives the example picture."""
    return format_standard_filename(
        template, {token: example for token, example, _meaning in NAME_PARTS}
    )


def filename_presets() -> list[tuple[str, str]]:
    """Return Media Fix's templates with their descriptions."""
    # Media Fix imports much of gramps.gui, which imports Preferences.
    from gramps.plugins.tool.gwizardmediafix import FILENAME_PRESETS

    return FILENAME_PRESETS


# ------------------------------------------------------------
#
# MediaNamingSection
#
# ------------------------------------------------------------
class MediaNamingSection:
    """The "Media file names" section of a Preferences tab."""

    def __init__(self, dialog: Any, grid: Gtk.Grid, row: int) -> None:
        """
        Add the section to a tab.

        :param dialog: The Preferences dialog.
        :param grid: The tab's grid.
        :param row: The first free row.
        """
        self.heading = dialog.add_text(
            grid, "\n" + _("Media file names"), row, bold=True, start=0, stop=7
        )
        self.heading.set_margin_top(10)
        dialog.add_checkbox(
            grid,
            _("Keep media files in the media folder, with a standard file name"),
            row + 1,
            STORE_KEY,
            stop=3,
            tooltip=_(
                "When a media object is added, a file from elsewhere is copied "
                "into the base media path, and a file already there is renamed."
            ),
        )

        name_label = Gtk.Label(label=_("Naming template:"))
        name_label.set_halign(Gtk.Align.START)
        grid.attach(name_label, 1, row + 2, 1, 1)
        self.presets = filename_presets()
        self.combo = Gtk.ComboBoxText.new_with_entry()
        self.combo.set_hexpand(True)
        for _template, description in self.presets:
            self.combo.append_text(description)
        self.entry = self.combo.get_child()
        self.entry.set_text(filename_template())
        self.combo.connect("changed", self.cb_changed)
        grid.attach(self.combo, 2, row + 2, 1, 1)

        self.example = Gtk.Label()
        self.example.set_halign(Gtk.Align.START)
        self.example.set_line_wrap(True)
        grid.attach(self.example, 2, row + 3, 1, 1)
        self.show_example(filename_template())

        parts = Gtk.Label()
        parts.set_markup(
            "\n".join(
                "<tt>%s</tt> %s  <i>%s</i>"
                % (("{%s}" % token).ljust(11), escape(meaning), escape(example))
                for token, example, meaning in NAME_PARTS
            )
        )
        parts.set_halign(Gtk.Align.START)
        parts.set_line_wrap(True)
        parts.set_selectable(True)
        self.expander = Gtk.Expander(label=_("What the name parts mean"))
        self.expander.add(parts)
        grid.attach(self.expander, 1, row + 4, 2, 1)

        note = dialog.add_text(
            grid,
            _(
                "These settings are used for all family trees, and by GWizard "
                "Media Fix. After a change, Media Fix reports files named the "
                "old way as non-standard, and can rename them."
            ),
            row + 5,
            start=1,
            stop=3,
        )
        note.set_margin_top(10)

    def show(self) -> None:
        """Scroll to the section and open the list of name parts."""
        self.entry.grab_focus()
        self.expander.set_expanded(True)
        # Once the tab has been laid out again with the list in it.
        GLib.idle_add(self._scroll, priority=GLib.PRIORITY_LOW)

    def _scroll(self) -> bool:
        """Bring the heading to the top of the tab."""
        scrolled = self.heading.get_ancestor(Gtk.ScrolledWindow)
        if scrolled:
            scrolled.get_vadjustment().set_value(self.heading.get_allocation().y)
        return False

    def show_example(self, template: str) -> None:
        """Show the example name, or what is wrong with the template."""
        problem = template_problem(template)
        if problem is None:
            text = _("Example: %s") % example_name(template)
        elif problem:
            text = _("Not saved: there is no name part %s") % problem
        else:
            text = _("Not saved: use name parts in braces, such as {surname}")
        self.example.set_text(text)

    def cb_changed(self, combo: Gtk.ComboBoxText) -> None:
        """Save a chosen or typed template, if it is usable."""
        active = combo.get_active()
        if active >= 0:
            # Replaces the description, which calls this again.
            self.entry.set_text(self.presets[active][0])
            return
        template = self.entry.get_text().strip()
        self.show_example(template)
        if template_problem(template) is None:
            config.set(FILENAME_TEMPLATE_KEY, template)


def open_naming_settings(
    uistate: Any,
    dbstate: Any,
    parent: Gtk.Window,
    on_close: Callable[[], None] | None = None,
) -> None:
    """
    Open Preferences at the media file naming settings, on top of a dialog.

    :param parent: The dialog, which waits until Preferences is closed.
    :param on_close: Called after that.
    """
    # Preferences imports this module.
    from gramps.gui.configure import GrampsPreferences

    # A modal dialog blocks a Preferences window that was opened before it.
    already_open = uistate.gwm.get_item_from_id(id(GrampsPreferences))
    if already_open:
        already_open.done(None, Gtk.ResponseType.CLOSE)
    preferences = GrampsPreferences(uistate, dbstate, initial_panel="family_tree")
    preferences.window.set_transient_for(parent)
    preferences.window.set_modal(True)
    preferences.media_naming.show()

    def closed() -> bool:
        """Return to the dialog."""
        parent.present()
        if on_close:
            on_close()
        return False

    # Closing a window brings the main window forward, after its "destroy".
    preferences.window.connect("destroy", lambda _window: GLib.idle_add(closed))
