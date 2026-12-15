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
Library of Congress Chronicling America citation source for the GWizard
Multi-Archive Citation Scan.

Registered as a GENERAL plugin in category 'GWizardCitationSource'.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import re
import sys
from typing import Any

_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _name in ("GWizardFileMerge", ""):
    _path = os.path.join(os.path.dirname(_ADDON_DIR), _name) if _name else _ADDON_DIR
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_recordscan import RecordSource, SourceMatch
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    PART_RECORD,
    RECORD_NO_MEDIA,
    CitationItem,
    CitationSource,
    Issue,
    make_issue,
    text_relevance,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

LCCN_ATTRIBUTE = "LCCN"
LOC_URL_ATTRIBUTE = "LOC_URL"
_YEAR_RE = re.compile(r"\b(1[6-9]\d\d|20[0-4]\d)\b")
# Years either side of a citation's year searched when it has no full date.
YEAR_WINDOW = 1
# People on a citation searched for, in turn, until one is found.
CITATION_PEOPLE = 2


# ------------------------------------------------------------
#
# LocCitationSource
#
# ------------------------------------------------------------
class LocCitationSource(CitationSource):
    """Library of Congress Chronicling America citation source."""

    source_id = "loc"

    def __init__(self, client: Any = None) -> None:
        """Initialize with optional LocCatalogInterface."""
        self._client = client

    def client(self) -> Any:
        """Return the LocCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface

            self._client = LocCatalogInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return LCCN and LOC_URL identifiers found in citation attributes."""
        keys: list[str] = []
        for attr in citation.get_attribute_list():
            attr_type = str(attr.get_type())
            if attr_type in (LCCN_ATTRIBUTE, LOC_URL_ATTRIBUTE):
                val = str(attr.get_value() or "").strip()
                if val and val not in keys:
                    keys.append(val)
        return keys

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """Flag Chronicling America citations that lack attached images."""
        if keys and not citation.get_media_list():
            return [
                make_issue(
                    RECORD_NO_MEDIA,
                    PART_RECORD,
                    _(
                        "No image is attached; Library of Congress record %s may "
                        "have digitized page images available to download."
                    )
                    % ", ".join(keys),
                )
            ]
        return []

    def relevance(self, item: CitationItem, match: SourceMatch) -> float:
        """Evaluate how closely a Chronicling America record matches the citation."""
        hit = match.data.get("hit") if isinstance(match.data, dict) else None
        if not isinstance(hit, dict):
            return text_relevance(item, match.label)

        from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface

        try:
            parsed = LocCatalogInterface.parse_record(hit)
        except Exception:
            return text_relevance(item, match.label)

        text_parts = [
            str(parsed.get("title") or ""),
            str(parsed.get("newspaper_title") or ""),
            " ".join(parsed.get("city") or []),
            " ".join(parsed.get("state") or []),
            " ".join(parsed.get("ocr_text") or []),
        ]
        text = " ".join(p for p in text_parts if p)
        years = [int(y) for y in _YEAR_RE.findall(str(parsed.get("date_str") or ""))]
        return text_relevance(item, text, years)

    def search_citation(
        self, source: RecordSource, query: Any
    ) -> list[SourceMatch] | None:
        """
        Search the pages printed on the citation's date (or within a year
        of its year) for the people on it, in turn, until one is found: one
        request per person. None (no request) when the citation has no date
        or the source cannot narrow by date: the person scan covers it.
        """
        search_between = getattr(source, "search_between", None)
        if search_between is None or not query.people:
            return None
        if len(query.date) == 10:
            start = end = query.date
        elif query.year:
            start = str(query.year - YEAR_WINDOW)
            end = str(query.year + YEAR_WINDOW)
        else:
            return None
        found: list[SourceMatch] = []
        for person in query.people[:CITATION_PEOPLE]:
            found = list(search_between(person, start, end))
            if found:
                break
        return found

    def fetch_record(self, source: RecordSource, key: str) -> SourceMatch | None:
        """
        Fetch the newspaper page a citation names (a loc.gov resource or a
        Chronicling America page address), one request, so its image can
        be offered without a search. None (no request) for a key naming a
        newspaper but not a page (an LCCN). Raises when loc.gov cannot be
        reached, so the failure is not saved as "nothing found".
        """
        from gramps.gen.gwizard.gwizardlocmerge import (
            LocCatalogInterface,
            image_data,
            loc_resource_url,
            resource_hit,
        )

        url = loc_resource_url(key)
        if not url:
            return None
        client_of = getattr(source, "client", None)
        client = client_of() if callable(client_of) else self.client()
        page_data = client.fetch_page(url)
        if page_data is None:
            raise RuntimeError(
                _("Library of Congress page %s could not be fetched.") % url
            )
        hit = resource_hit(page_data, url)
        parsed = LocCatalogInterface.parse_record(hit)
        label = ", ".join(
            p
            for p in (
                str(parsed.get("newspaper_title") or parsed.get("title") or ""),
                str(parsed.get("date_str") or ""),
                _("page %s") % parsed.get("page") if parsed.get("page") else "",
            )
            if p
        )
        return SourceMatch(
            key=key,
            label=label or url,
            candidate=RecordCandidate(),
            url=str(parsed.get("web_url") or url),
            data={"hit": hit, **image_data(parsed)},
        )

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Fetch and open a cited record by LCCN or URL."""
        from gramps.gui.dialog import ErrorDialog

        if not person_handle:
            ErrorDialog(
                _("GWizard Library of Congress Merge"),
                _("This citation is not linked to a person."),
                parent=parent,
            )
            return False

        from gramps.gen.gwizard.gwizardlocmerge import loc_resource_url, resource_hit

        url = loc_resource_url(key) or key
        page_data = self.client().fetch_page(url)
        if page_data is not None and loc_resource_url(key):
            page_data = resource_hit(page_data, url)
        if page_data is None:
            ErrorDialog(
                _("GWizard Library of Congress Merge"),
                _("Library of Congress record %s could not be fetched.") % key,
                parent=parent,
            )
            return False

        from gramps.gui.gwizard.gwizardloclauncher import open_loc_record

        return open_loc_record(
            uistate,
            dbstate,
            person_handle,
            page_data,
            parent=parent,
            client=self.client(),
        )


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[CitationSource]:
    """Register citation source for Multi-Archive Citation Scan."""
    return [LocCitationSource()]
