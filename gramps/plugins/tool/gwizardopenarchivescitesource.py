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
Open Archives citation source adapter for the GWizard Multi-Archive Citation Scan.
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
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    CitationSource,
    citation_source_title,
    citation_text,
)
from gramps.gen.gwizard.gwizardopenarchives import OPENARCHIVES_SOURCE_TITLE
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

_OPENARCH_URL_RE = re.compile(
    r"(?:openarchieven|openarch)\.nl/([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+)", re.IGNORECASE
)


def cited_records(db: Any, citation: Citation) -> list[str]:
    """
    Return the Open Archives records ("archive:identifier") a citation cites:
    its page when it cites the shared Open Archives source, and any Open
    Archives address in its page, notes or attributes.
    """
    found: list[str] = []
    values = [
        m.group(1) for m in _OPENARCH_URL_RE.finditer(citation_text(db, citation))
    ]
    page = str(citation.get_page() or "").strip()
    if citation_source_title(db, citation).strip() == OPENARCHIVES_SOURCE_TITLE:
        if "://" not in page:
            values.insert(0, page)
    for key in values:
        if key and key not in found:
            found.append(key)
    return found


# ------------------------------------------------------------
#
# OpenArchivesCitationSource
#
# ------------------------------------------------------------
class OpenArchivesCitationSource(CitationSource):
    """Citation adapter identifying Open Archives references."""

    source_id = "openarchives"

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the Open Archives records the citation cites."""
        return cited_records(db, citation)

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the Open Archives merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Open Archives Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.gen.gwizard.gwizard_base import RecordCandidate
        from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
        from gramps.plugins.tool.gwizardopenarchivessource import OpenArchivesSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return OpenArchivesSource().open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[OpenArchivesCitationSource]:
    """Provide the Open Archives citation adapter on plugin registration."""
    return [OpenArchivesCitationSource()]
