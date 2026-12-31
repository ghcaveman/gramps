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

"""Unit tests for GWizard USGenWeb Cemetery merge dialog."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import unittest
from unittest.mock import Mock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizardusgenweb import USGenWebGWizard
from gramps.gen.lib import Person

LOG = logging.getLogger(__name__)

try:
    # -----------------------------------------------------------------
    # GTK/Gnome modules
    # -----------------------------------------------------------------
    from gi.repository import Gtk

    # -----------------------------------------------------------------
    # Gramps modules
    # -----------------------------------------------------------------
    from gramps.gui.gwizard.gwizardusgenwebmergedialog import USGenWebMergeDialog

    _HAS_GTK = True
except (ImportError, ModuleNotFoundError):
    _HAS_GTK = False


# ------------------------------------------------------------
#
# TestUSGenWebMergeDialog
#
# ------------------------------------------------------------
class TestUSGenWebMergeDialog(unittest.TestCase):
    """Test USGenWebMergeDialog initialization and structure."""

    def test_class_exists(self) -> None:
        """Verify USGenWebMergeDialog class."""
        if not _HAS_GTK:
            self.skipTest("GTK not available in test environment")
        self.assertTrue(issubclass(USGenWebMergeDialog, Gtk.Dialog))

    def test_window_opens(self) -> None:
        """The window opens for a record, with a row for its ID."""
        if not _HAS_GTK or not Gtk.init_check()[0]:
            self.skipTest("No display for GTK")
        # Loading the plugins can ask about libraries that are not installed.
        with patch("gramps.gui.dialog.MessageHideDialog"):
            db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        with DbTxn("Add person", db) as trans:
            handle = db.add_person(Person(), trans)
        gwizard = USGenWebGWizard(db)
        record = {
            "identifier": "usgw:0a1b2c3d4e5f",
            "given_name": "John",
            "surname": "Smith",
        }
        gwizard.run_step("connect", records_data=[record])
        (person,) = gwizard.run_step("load")
        dialog = USGenWebMergeDialog(
            Mock(db=db), gwizard, person.get_handle(), handle, parent=None
        )
        self.addCleanup(dialog.destroy)
        self.assertIn("usgenweb_id", dialog._key_buttons)
