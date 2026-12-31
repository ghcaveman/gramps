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
Portale Antenati citation source adapter for the GWizard Multi-Archive Citation Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    CitationSource,
    citation_text,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardantenati import extract_antenati_ark
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def cited_records(db: Any, citation: Citation) -> list[str]:
    """
    Return the Antenati ARKs in a citation's page, notes and attributes.
    """
    found: list[str] = []
    for word in re.split(r"[\s<>\"']+", citation_text(db, citation)):
        ark = extract_antenati_ark(word)
        if ark and ark not in found:
            found.append(ark)
    return found


# ------------------------------------------------------------
#
# AntenatiCitationSource
#
# ------------------------------------------------------------
class AntenatiCitationSource(CitationSource):
    """Citation adapter identifying Portale Antenati ARK references."""

    source_id = "antenati"

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the Antenati ARKs the citation cites."""
        return cited_records(db, citation)

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the Antenati merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Portale Antenati Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.plugins.tool.gwizardantenatisource import AntenatiSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return AntenatiSource().open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[AntenatiCitationSource]:
    """Provide the Antenati citation adapter on plugin registration."""
    return [AntenatiCitationSource()]
