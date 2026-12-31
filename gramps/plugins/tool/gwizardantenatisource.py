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
Portale Antenati as a record source for the GWizard Multi-Archive Record Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


# ------------------------------------------------------------
#
# AntenatiSource
#
# ------------------------------------------------------------
class AntenatiSource(RecordSource):
    """
    Portale Antenati in the Multi-Archive scans. Antenati can only be searched
    in a web browser, so the scans do not search it; its search window can be
    opened from them, and cited records can be opened and merged.
    """

    source_id = "antenati"
    title = "Portale Antenati"
    has_links = True
    tiers = SCAN_TIERS

    def available(self) -> tuple[bool, str]:
        """Return that the site cannot be searched from here, and why."""
        from gramps.gen.gwizard.gwizardantenati import NO_SEARCH_TEXT

        return False, NO_SEARCH_TEXT

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the Antenati ARK stored on the person, if any."""
        from gramps.gen.gwizard.gwizardantenati import get_antenati_ark

        return get_antenati_ark(person) or ""

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Raise: no search was made, which is not "nothing found"."""
        from gramps.gen.gwizard.gwizardantenati import NO_SEARCH_TEXT

        raise RuntimeError(NO_SEARCH_TEXT)

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Load the record and open the Antenati merge window."""
        from gramps.gen.gwizard.gwizardantenati import record_from_link
        from gramps.gui.gwizard.gwizardantenatilauncher import (
            merge_antenati_record,
        )

        try:
            rec = match.data or record_from_link(match.key)
        except ValueError as err:
            merged, message = False, str(err)
        else:
            merged, message = merge_antenati_record(
                dbstate,
                rec,
                person_handle,
                parent=parent,
            )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard Portale Antenati Merge"), message, parent=parent)
        return merged

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the Antenati search window for this person."""
        from gramps.gui.gwizard.gwizardantenatilauncher import (
            AntenatiSearchDialog,
        )

        dialog = AntenatiSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[AntenatiSource]:
    """Provide the Antenati record source on plugin registration."""
    return [AntenatiSource()]
