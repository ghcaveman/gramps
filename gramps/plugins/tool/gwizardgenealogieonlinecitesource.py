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
Genealogie Online citation source adapter for the GWizard Multi-Archive Citation Scan.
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
    CitationItem,
    CitationSource,
    citation_source_title,
    citation_text,
)
from gramps.gen.gwizard.gwizard_filemerge_citeids import (
    ROUTE_NO,
    ROUTE_YES,
    TYPE_TREE,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardgenealogieonline import (
    GENEALOGIEONLINE_SOURCE_TITLE,
    extract_genealogieonline_id,
)
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def cited_records(db: Any, citation: Citation) -> list[str]:
    """
    Return the "<tree>/<person>" IDs a citation cites: its page when it cites
    a Genealogie Online publication, and any address of a person's page in its
    page, notes or attributes.
    """
    words = [
        word
        for word in re.split(r"[\s<>\"']+", citation_text(db, citation))
        if "genealogieonline.nl/" in word.casefold()
    ]
    title = citation_source_title(db, citation)
    if title.startswith(GENEALOGIEONLINE_SOURCE_TITLE):
        words.insert(0, str(citation.get_page() or ""))
    found: list[str] = []
    for word in words:
        key = extract_genealogieonline_id(word)
        if key and key not in found:
            found.append(key)
    return found


# ------------------------------------------------------------
#
# GenealogieOnlineCitationSource
#
# ------------------------------------------------------------
class GenealogieOnlineCitationSource(CitationSource):
    """Citation adapter identifying Genealogie Online tree citations."""

    source_id = "genealogieonline"

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the Genealogie Online IDs the citation cites."""
        return cited_records(db, citation)

    def route(self, item: CitationItem) -> str | None:
        """Family trees only: the site is searched for nothing else."""
        if item.record_keys.get(self.source_id) or item.record_type == TYPE_TREE:
            return ROUTE_YES
        return ROUTE_NO

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the Genealogie Online merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Genealogie Online Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.plugins.tool.gwizardgenealogieonlinesource import (
            GenealogieOnlineSource,
        )

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return GenealogieOnlineSource().open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[GenealogieOnlineCitationSource]:
    """Provide the Genealogie Online citation adapter on plugin registration."""
    return [GenealogieOnlineCitationSource()]
