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

"""Tools/Family Tree Processing/GWizard VA Open Data Merge (alias)."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.gwizardvaopendata import (
    GWizardVAOpenData,
    GWizardVAOpenDataOptions,
    GWizardVAOpenDataMerge,
    GWizardVAOpenDataMergeOptions,
)

__all__ = [
    "GWizardVAOpenData",
    "GWizardVAOpenDataOptions",
    "GWizardVAOpenDataMerge",
    "GWizardVAOpenDataMergeOptions",
]
