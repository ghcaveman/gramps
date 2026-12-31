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

"""Tools/Family Tree Processing/GWizard USGenWeb Cemetery Inscriptions Merge."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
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

_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
if _ADDON_DIR not in sys.path:
    sys.path.insert(0, _ADDON_DIR)
try:
    from gwizard_filemerge_toolutil import run_flow  # type: ignore[import-not-found]
except ImportError:
    from gramps.plugins.tool.gwizard_filemerge_toolutil import run_flow


# ------------------------------------------------------------
#
# GWizardUSGenWebOptions
#
# ------------------------------------------------------------
class GWizardUSGenWebOptions(tool.ToolOptions):
    """Defines options and provides handling interface."""

    def __init__(self, name: str, person_id: str | None = None) -> None:
        """Initialize the options."""
        tool.ToolOptions.__init__(self, name, person_id)
        self.options_dict: dict[str, Any] = {}
        self.options_help: dict[str, Any] = {}


# ------------------------------------------------------------
#
# GWizardUSGenWeb
#
# ------------------------------------------------------------
class GWizardUSGenWeb(tool.Tool):
    """
    Launch the GWizard USGenWeb Cemetery Inscriptions Merge flow.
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
            addon_module="gwizardusgenweblauncher",
            core_module="gramps.gui.gwizard.gwizardusgenweblauncher",
            func_name="run_gwizard_usgenweb_flow",
            title=_("GWizard USGenWeb Cemetery Inscriptions Merge"),
            check_media_path=True,
        )


# Backward compatibility aliases
GWizardUSGenWebMerge = GWizardUSGenWeb
GWizardUSGenWebMergeOptions = GWizardUSGenWebOptions
