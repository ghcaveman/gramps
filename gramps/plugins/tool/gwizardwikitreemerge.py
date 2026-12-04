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

"""Tools/Family Tree Processing/GWizard WikiTree Merge."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import sys
import logging
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gui.plug import tool

# When installed as a standalone addon, sibling modules live in the addon
# directory, which Gramps removes from sys.path after import.  Re-add it
# (once) so the shared helper and the launcher can be imported.

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

# As an addon, the shared GWizard start-up module is bundled beside this file,
# and Gramps removes the addon folder from sys.path after loading it.
_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
if _ADDON_DIR not in sys.path:
    sys.path.insert(0, _ADDON_DIR)
try:
    from gwizard_filemerge_toolutil import run_flow  # type: ignore[import-not-found]
except ImportError:
    from gramps.plugins.tool.gwizard_filemerge_toolutil import run_flow


# ------------------------------------------------------------
#
# GWizardWikiTreeMergeOptions
#
# ------------------------------------------------------------
class GWizardWikiTreeMergeOptions(tool.ToolOptions):
    """Defines options and provides handling interface."""

    def __init__(self, name: str, person_id: str | None = None) -> None:
        """Initialize the options."""
        tool.ToolOptions.__init__(self, name, person_id)
        self.options_dict: dict[str, Any] = {}
        self.options_help: dict[str, Any] = {}


# ------------------------------------------------------------
#
# GWizardWikiTreeMerge
#
# ------------------------------------------------------------
class GWizardWikiTreeMerge(tool.Tool):
    """
    Launch the GWizard WikiTree Merge flow.

    Queries the WikiTree REST API, loads profiles into an in-memory
    database, and opens the side-by-side comparison window.  Provenance
    (shared source, dated citation, ID, link) is added through
    gwizardwikitreeprovenance.ensure_provenance.
    """

    def __init__(
        self,
        dbstate: Any,
        user: Any,
        options_class: Any,
        name: str,
        callback: Any = None,
    ) -> None:
        """Initialize the tool and run the shared flow."""
        tool.Tool.__init__(self, dbstate, options_class, name)
        run_flow(
            getattr(user, "uistate", None),
            dbstate,
            addon_module="gwizardwikitreelauncher",
            core_module="gramps.gui.gwizard.gwizardwikitreelauncher",
            func_name="run_gwizard_wikitree_flow",
            title=_("GWizard WikiTree Merge"),
            check_media_path=True,
        )
