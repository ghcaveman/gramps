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
    Issue,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardvaopendata import extract_va_decedent_id
from gramps.gen.lib import Citation, Source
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
    title = "VA Gravesite Locator"

    def __init__(self, client: Any = None) -> None:
        """Initialize the VA citation source."""
        self._client = client

    def client(self) -> Any:
        """Return the VA API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardvaopendata import VAOpenDataInterface

            self._client = VAOpenDataInterface()
        return self._client

    def find_key(self, citation: Citation, source: Source | None) -> str | None:
        """Extract a VA decedent identifier from a citation or source."""
        page = str(citation.get_page() or "").strip()
        key = extract_va_decedent_id(page)
        if key:
            return key

        if source:
            stitle = str(source.get_title() or "").lower()
            if (
                "gravesite locator" in stitle
                or "national cemetery" in stitle
                or "va burials" in stitle
            ):
                if page:
                    return page

        for attr in citation.get_attribute_list():
            val = str(attr.get_value() or "").strip()
            key = extract_va_decedent_id(val)
            if key:
                return key

        return None

    def scan_citation(
        self,
        citation: Citation,
        source: Source | None,
        db: Any,
    ) -> list[Issue]:
        """Scan citation for issues."""
        key = self.find_key(citation, source)
        if not key:
            return []
        return []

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
