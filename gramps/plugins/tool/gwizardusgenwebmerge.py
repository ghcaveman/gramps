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

"""Tools/Family Tree Processing/GWizard USGenWeb Merge (alias)."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import sys

# Gramps loads plugin files as top-level modules, so a relative import fails.
_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
if _ADDON_DIR not in sys.path:
    sys.path.insert(0, _ADDON_DIR)

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
try:
    from gwizardusgenweb import (  # type: ignore[import-not-found]
        GWizardUSGenWeb,
        GWizardUSGenWebOptions,
        GWizardUSGenWebMerge,
        GWizardUSGenWebMergeOptions,
    )
except ImportError:
    from gramps.plugins.tool.gwizardusgenweb import (
        GWizardUSGenWeb,
        GWizardUSGenWebOptions,
        GWizardUSGenWebMerge,
        GWizardUSGenWebMergeOptions,
    )

__all__ = [
    "GWizardUSGenWeb",
    "GWizardUSGenWebOptions",
    "GWizardUSGenWebMerge",
    "GWizardUSGenWebMergeOptions",
]
