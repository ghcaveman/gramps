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
Unit tests for OtherNameButton, the button of the archive search windows that
puts another first name of the person in the First Name box.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import sys
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Name, Person


def _has_gtk_display() -> bool:
    """Return True only if a real Gtk display is available."""
    if sys.platform not in ("win32", "darwin"):
        if not os.environ.get("DISPLAY") or os.environ.get("GDK_BACKEND") == "-":
            return False
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        return bool(Gtk.init_check([])[0])
    except Exception:
        return False


_HAS_GTK_DISPLAY = _has_gtk_display()


# ------------------------------------------------------------
#
# OtherNameButtonTest
#
# ------------------------------------------------------------
@unittest.skipUnless(_HAS_GTK_DISPLAY, "needs a Gtk display")
class OtherNameButtonTest(unittest.TestCase):
    """OtherNameButton on real Gtk widgets."""

    def setUp(self) -> None:
        """A First Name box with its check buttons and the button."""
        from gi.repository import Gtk
        from gramps.gui.gwizard.gwizard_filemerge_widgets import OtherNameButton

        self.entry = Gtk.Entry(text="Margaret")
        self.first = Gtk.CheckButton()
        self.middle = Gtk.CheckButton()
        self.middle.set_active(True)
        self.button = OtherNameButton(self.entry, self.first, self.middle)

    @staticmethod
    def _person(first_name: str, nickname: str = "") -> Person:
        """Return a person with a first name and maybe a nickname."""
        person = Person()
        name = Name()
        name.set_first_name(first_name)
        name.set_nick_name(nickname)
        person.set_primary_name(name)
        return person

    def test_goes_round_the_names(self) -> None:
        """Each click puts the next name in the box, then the first again."""
        self.button.set_person(self._person("Margaret Ann", "Peggy, Meg"), "Margaret")
        self.assertTrue(self.button.widget.get_visible())
        self.assertEqual(self.button.widget.get_label(), 'Use "Peggy"')
        self.button.widget.clicked()
        self.assertEqual(self.entry.get_text(), "Peggy")
        self.assertTrue(self.first.get_active())
        self.assertFalse(self.middle.get_active())
        self.assertEqual(self.button.widget.get_label(), 'Use "Meg"')
        self.button.widget.clicked()
        self.button.widget.clicked()
        self.assertEqual(self.entry.get_text(), "Margaret")

    def test_hidden_with_one_name(self) -> None:
        """No button for a person with one first name, or for nobody."""
        self.button.set_person(self._person("Margaret Ann"), "Margaret")
        self.assertFalse(self.button.widget.get_visible())
        self.button.widget.clicked()
        self.assertEqual(self.entry.get_text(), "Margaret")
        self.button.set_person(self._person("Margaret", "Peggy"), "Margaret")
        self.assertTrue(self.button.widget.get_visible())
        self.button.set_person(None)
        self.assertFalse(self.button.widget.get_visible())

    def test_typed_name_leads_back_to_the_first(self) -> None:
        """After typing some other name, the button offers the first name."""
        self.button.set_person(self._person("Margaret", "Peggy"), "Margaret")
        self.entry.set_text("Greta")
        self.assertEqual(self.button.widget.get_label(), 'Use "Margaret"')


if __name__ == "__main__":
    unittest.main()
