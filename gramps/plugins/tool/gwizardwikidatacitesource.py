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
What the Wikidata record source knows about citations, for the GWizard
Multi-Archive Citation Scan.

Registered as a GENERAL plugin in category 'GWizardCitationSource'.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import os
import re
import sys
from typing import Any

_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (
    os.path.join(os.path.dirname(_ADDON_DIR), "GWizardFileMerge"),
    _ADDON_DIR,
):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    NO_MEDIA,
    PAGE_FRAGMENT,
    PAGE_SOURCE_TEXT,
    PART_SOURCE,
    SOURCE_TREE,
    CitationSource,
    Issue,
    citation_source_title,
    citation_text,
    make_issue,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardwikidatanorm import extract_wikidata_qid
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardwikidataprovenance import SOURCE_TITLE

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

_URL_RE = re.compile(r"wikidata\.org/(?:wiki|entity)/(Q\d+)", re.IGNORECASE)
WAIVED = frozenset({NO_MEDIA, PAGE_FRAGMENT, PAGE_SOURCE_TEXT})


def entity_qids(db: Any, citation: Citation) -> list[str]:
    """
    Return the Wikidata QIDs a citation cites: its page when it cites
    the 'Wikidata' source, or any wikidata.org URL in text.

    :param db: Gramps database.
    :param citation: Gramps Citation.
    :returns: List of unique bare QIDs.
    """
    found: list[str] = []

    def add(value: str) -> None:
        """Add a bare QID once."""
        qid = extract_wikidata_qid(value)
        if qid and qid not in found:
            found.append(qid)

    if citation_source_title(db, citation).strip() == SOURCE_TITLE:
        add(str(citation.get_page() or ""))

    for match in _URL_RE.finditer(citation_text(db, citation)):
        add(match.group(1))

    return found


# ------------------------------------------------------------
#
# WikidataCitationSource
#
# ------------------------------------------------------------
class WikidataCitationSource(CitationSource):
    """Wikidata's side of the Multi-Archive Citation Scan."""

    source_id = "wikidata"

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the Wikidata QIDs the citation cites."""
        return entity_qids(db, citation)

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """A Wikidata citation is an online knowledge base reference."""
        if not keys:
            return []
        return [
            make_issue(
                SOURCE_TREE,
                PART_SOURCE,
                _(
                    "Cites Wikidata entity %s, an external knowledge base; "
                    "verify primary records."
                )
                % ", ".join(keys),
            )
        ]

    def waived_issues(self, db: Any, citation: Citation, keys: list[str]) -> set[str]:
        """An entity citation needs no local image, and page is a QID."""
        return set(WAIVED) if keys else set()

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited entity in the Wikidata merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Wikidata Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False
        from gramps.plugins.tool.gwizardwikidatasource import WikidataSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return WikidataSource().open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[CitationSource]:
    """Register Wikidata citation checks for Multi-Archive Citation Scan."""
    return [WikidataCitationSource()]
