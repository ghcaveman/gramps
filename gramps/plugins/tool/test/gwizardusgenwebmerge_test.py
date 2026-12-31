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

"""Unit tests for GWizard USGenWeb Merge tool registration."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import importlib
import os
import sys
import unittest
from unittest.mock import Mock, patch

try:
    from gramps.plugins.tool.gwizardusgenweb import (
        GWizardUSGenWeb,
        GWizardUSGenWebOptions,
    )

    _HAS_GTK = True
except (ImportError, ModuleNotFoundError):
    _HAS_GTK = False


class TestUSGenWebMergeTool(unittest.TestCase):
    """Test tool initialization and registration."""

    def test_registration_in_tools_gpr(self) -> None:
        """Verify gwizardusgenweb registration in tools.gpr.py."""
        gpr_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "tools.gpr.py"
        )
        with open(gpr_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn('id="gwizardusgenweb"', content)
        self.assertIn('fname="gwizardusgenwebmerge.py"', content)
        self.assertIn('id="gwizardusgenwebsource"', content)
        self.assertIn('fname="gwizardusgenwebsource.py"', content)
        self.assertIn('id="gwizardusgenwebcitesource"', content)
        self.assertIn('fname="gwizardusgenwebcitesource.py"', content)

    @unittest.skipUnless(_HAS_GTK, "GTK not available")
    def test_loads_as_top_level_module(self) -> None:
        """Gramps imports plugin files by bare name, not as a package."""
        tool_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with patch.object(sys, "path", [tool_dir] + sys.path):
            module = importlib.import_module("gwizardusgenwebmerge")
        self.assertTrue(hasattr(module, "GWizardUSGenWebMerge"))
        self.assertTrue(hasattr(module, "GWizardUSGenWebMergeOptions"))

    @unittest.skipUnless(_HAS_GTK, "GTK not available")
    def test_options_init(self) -> None:
        """Verify tool options initialization."""
        opts = GWizardUSGenWebOptions("TestOptions")
        self.assertIsNotNone(opts)
        self.assertEqual(opts.options_dict, {})

    @unittest.skipUnless(_HAS_GTK, "GTK not available")
    @patch("gramps.plugins.tool.gwizardusgenweb.run_flow")
    def test_tool_init(self, mock_run_flow: Mock) -> None:
        """Verify tool initialization triggers run_flow."""
        dbstate = Mock()
        user = Mock()
        user.uistate = Mock()
        tool_inst = GWizardUSGenWeb(dbstate, user, GWizardUSGenWebOptions, "USGenWeb")
        self.assertIsNotNone(tool_inst)
        mock_run_flow.assert_called_once()
