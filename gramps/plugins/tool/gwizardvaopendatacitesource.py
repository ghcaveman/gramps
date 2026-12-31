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
VA Nationwide Gravesite Locator citation source adapter for Multi-Archive Citation Scan.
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
    citation_text,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardvaopendata import (
    VA_SOURCE_TITLE,
    cited_va_decedent_ids,
    extract_va_decedent_id,
)
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


# ------------------------------------------------------------
#
# VAOpenDataCitationSource
#
# ------------------------------------------------------------
class VAOpenDataCitationSource(CitationSource):
    """Citation adapter identifying VA Nationwide Gravesite Locator references."""

    source_id = "vaopendata"

    def __init__(self, client: Any = None) -> None:
        """Initialize the VA citation source."""
        self._client = client

    def client(self) -> Any:
        """Return the VA API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardvaopendata import VAOpenDataInterface

            self._client = VAOpenDataInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """
        Return the decedent IDs the citation cites: those its page, notes or
        attributes name, and a bare number as the page of the VA's source.
        """
        found = cited_va_decedent_ids(citation_text(db, citation))
        if citation_source_title(db, citation).startswith(VA_SOURCE_TITLE):
            key = extract_va_decedent_id(str(citation.get_page() or ""))
            if key and key not in found:
                found.insert(0, key)
        return found

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the VA merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard VA Nationwide Gravesite Locator Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.plugins.tool.gwizardvaopendatasource import VAOpenDataSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return VAOpenDataSource(client=self.client()).open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[VAOpenDataCitationSource]:
    """Provide the VA citation adapter on plugin registration."""
    return [VAOpenDataCitationSource()]
