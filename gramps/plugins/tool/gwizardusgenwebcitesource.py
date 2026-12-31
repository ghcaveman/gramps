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
USGenWeb citation source adapter for the GWizard Multi-Archive Citation Scan.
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
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    CitationSource,
    citation_source_title,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


# ------------------------------------------------------------
#
# USGenWebCitationSource
#
# ------------------------------------------------------------
class USGenWebCitationSource(CitationSource):
    """Citation adapter identifying USGenWeb cemetery references."""

    source_id = "usgenweb"

    def __init__(self, client: Any = None) -> None:
        """Initialize the USGenWeb citation source."""
        self._client = client

    def client(self) -> Any:
        """Return the USGenWeb API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardusgenweb import USGenWebInterface

            self._client = USGenWebInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """
        Return the pages the citation cites that the shared reader does not
        know as USGenWeb's: a county's site can be anywhere, so the source's
        title says that it is one.
        """
        page = str(citation.get_page() or "").strip()
        if "usgenweb" not in citation_source_title(db, citation).casefold():
            return []
        if not page.startswith(("http://", "https://")):
            return []
        return [f"usgw:{page.split('://', 1)[1].strip('/')}"]

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the USGenWeb merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard USGenWeb Cemetery Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.plugins.tool.gwizardusgenwebsource import USGenWebSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return USGenWebSource(client=self.client()).open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[USGenWebCitationSource]:
    """Provide the USGenWeb citation adapter on plugin registration."""
    return [USGenWebCitationSource()]
