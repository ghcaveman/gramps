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

"""Unit tests for GWizard Open Archives Merge tool registration."""

from __future__ import annotations
import os
import unittest

try:
    from gramps.plugins.tool.gwizardopenarchivesmerge import (
        GWizardOpenArchivesMerge,
        GWizardOpenArchivesMergeOptions,
    )

    _HAS_GTK = True
except (ImportError, ModuleNotFoundError):
    _HAS_GTK = False


class TestOpenArchivesMergeTool(unittest.TestCase):
    """Test registration and structure of Open Archives merge tool."""

    def test_registration_in_tools_gpr(self) -> None:
        """Verify gwizardopenarchives registration in tools.gpr.py."""
        gpr_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "tools.gpr.py"
        )
        with open(gpr_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn('id="gwizardopenarchives"', content)
        self.assertIn('fname="gwizardopenarchivesmerge.py"', content)
        self.assertIn('id="gwizardopenarchivessource"', content)
        self.assertIn('fname="gwizardopenarchivessource.py"', content)
        self.assertIn('id="gwizardopenarchivescitesource"', content)
        self.assertIn('fname="gwizardopenarchivescitesource.py"', content)

    @unittest.skipUnless(_HAS_GTK, "GTK not available")
    def test_import_tool(self) -> None:
        """Verify importing the tool module and options classes."""
        self.assertIsNotNone(GWizardOpenArchivesMerge)
        self.assertIsNotNone(GWizardOpenArchivesMergeOptions)
