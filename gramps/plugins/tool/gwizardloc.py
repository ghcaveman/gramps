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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""Tools/Family Tree Processing/GWizard Library of Congress Merge."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import sys
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gui.plug import tool

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def _ask_for_base_media_path(uistate: Any, dbstate: Any, tool_name: str) -> None:
    """Offer to configure base media path if none is set."""
    media_fix_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "MediaFix"
    )
    if os.path.isdir(media_fix_dir) and media_fix_dir not in sys.path:
        sys.path.insert(0, media_fix_dir)
    try:
        from gramps.plugins.tool.gwizard_mediafix_basepath import (
            ensure_base_media_path_for,
        )
    except ImportError:
        try:
            from gwizard_mediafix_basepath import (  # type: ignore[import-not-found, no-redef]
                ensure_base_media_path_for,
            )
        except ImportError:
            LOG.info("GWizard Media Fix not found; base media path check skipped")
            return
    ensure_base_media_path_for(uistate, dbstate, tool_name)


# ------------------------------------------------------------
#
# GWizardLibraryOfCongressMergeOptions
#
# ------------------------------------------------------------
class GWizardLibraryOfCongressMergeOptions(tool.ToolOptions):
    """Defines tool options interface."""

    def __init__(self, name: str, person_id: str | None = None) -> None:
        """Initialize tool options."""
        tool.ToolOptions.__init__(self, name, person_id)
        self.options_dict: dict[str, Any] = {}
        self.options_help: dict[str, Any] = {}


# ------------------------------------------------------------
#
# GWizardLibraryOfCongressMerge
#
# ------------------------------------------------------------
class GWizardLibraryOfCongressMerge(tool.Tool):
    """
    Launch the GWizard Library of Congress Chronicling America merge flow.

    Searches historic American newspapers in Chronicling America, loads records
    into an in-memory database, and opens side-by-side comparison or review
    dialog to merge archival data into the open Family Tree.
    """

    def __init__(
        self,
        dbstate: Any,
        user: Any,
        options_class: Any,
        name: str,
        callback: Any = None,
    ) -> None:
        """Initialize the tool and launch the merge flow."""
        uistate = user.uistate
        tool.Tool.__init__(self, dbstate, options_class, name)

        addon_dir = os.path.dirname(os.path.abspath(__file__))
        if addon_dir not in sys.path:
            sys.path.insert(0, addon_dir)
        try:
            from gwizardloclauncher import (  # type: ignore[import-not-found]
                run_gwizard_loc_flow,
            )
        except ImportError:
            from gramps.gui.gwizard.gwizardloclauncher import (
                run_gwizard_loc_flow,
            )

        _ask_for_base_media_path(
            uistate, dbstate, _("GWizard Library of Congress Merge")
        )
        run_gwizard_loc_flow(uistate, dbstate, parent=uistate.window)
