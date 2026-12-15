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
Digital Public Library of America (DPLA) citation source for the GWizard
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

DPLA_ID_ATTRIBUTE = "DPLA_ID"
DPLA_URL_ATTRIBUTE = "DPLA_URL"
_YEAR_RE = re.compile(r"\b(1[4-9]\d\d|20[0-4]\d)\b")
# Years either side of a citation's year searched (item dates are often
# approximate).
YEAR_WINDOW = 2
_DPLA_ID_RE = re.compile(r"(?:^|dp\.la/item/)([0-9a-fA-F]{32})\b")


# ------------------------------------------------------------
#
# DplaCitationSource
#
# ------------------------------------------------------------
class DplaCitationSource(CitationSource):
    """DPLA citation source."""

    source_id = "dpla"

    def __init__(self, client: Any = None) -> None:
        """Initialize with optional DplaCatalogInterface."""
        self._client = client

    def client(self) -> Any:
        """Return the DplaCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface

            self._client = DplaCatalogInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return DPLA_ID and DPLA_URL identifiers found in citation attributes."""
        keys: list[str] = []
        for attr in citation.get_attribute_list():
            attr_type = str(attr.get_type())
            if attr_type in (DPLA_ID_ATTRIBUTE, DPLA_URL_ATTRIBUTE):
                val = str(attr.get_value() or "").strip()
                if val and val not in keys:
                    keys.append(val)
        return keys

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """Flag DPLA citations that lack attached media."""
        if keys and not citation.get_media_list():
            return [
                make_issue(
                    RECORD_NO_MEDIA,
                    PART_RECORD,
                    _(
                        "No image is attached; DPLA item %s may "
                        "have digital images or documents available to download."
                    )
                    % ", ".join(keys),
                )
            ]
        return []

    def relevance(self, item: CitationItem, match: SourceMatch) -> float:
        """Evaluate how closely a DPLA record matches the citation."""
        hit = match.data.get("hit") if isinstance(match.data, dict) else None
        if not isinstance(hit, dict):
            return text_relevance(item, match.label)

        from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface

        try:
            parsed = DplaCatalogInterface.parse_record(hit)
        except Exception:
            return text_relevance(item, match.label)

        text_parts = [
            str(parsed.get("title") or ""),
            str(parsed.get("creator_str") or ""),
            str(parsed.get("data_provider") or ""),
            " ".join(parsed.get("city") or []),
            " ".join(parsed.get("state") or []),
            " ".join(parsed.get("description") or []),
        ]
        text = " ".join(p for p in text_parts if p)
        years = [int(y) for y in _YEAR_RE.findall(str(parsed.get("date_str") or ""))]
        return text_relevance(item, text, years)

    def search_citation(
        self, source: RecordSource, query: Any
    ) -> list[SourceMatch] | None:
        """
        Search for the citation's first person, only items dated within a
        couple of years of the citation: one request. None (no request)
        when the citation has no year: the person scan covers it.
        """
        search_between = getattr(source, "search_between", None)
        if search_between is None or not query.people or not query.year:
            return None
        start = str(query.year - YEAR_WINDOW)
        end = str(query.year + YEAR_WINDOW)
        return list(search_between(query.people[0], start, end))

    def fetch_record(self, source: RecordSource, key: str) -> SourceMatch | None:
        """
        Fetch an item the citation cites by its DPLA ID or address (one
        request). Raises when DPLA cannot be reached or has no such item,
        so it is not saved as "nothing found".
        """
        from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface, image_data

        match = _DPLA_ID_RE.search(key or "")
        if not match:
            return None
        item_id = match.group(1).lower()
        client_of = getattr(source, "client", None)
        client = client_of() if callable(client_of) else self.client()
        item_data = client.fetch_item(item_id)
        if item_data is None:
            raise RuntimeError(_("DPLA item %s could not be fetched.") % item_id)
        docs = client.extract_hits(item_data)
        doc = docs[0] if docs else item_data
        parsed = DplaCatalogInterface.parse_record(doc)
        return SourceMatch(
            key=key,
            label=str(parsed.get("title") or item_id),
            candidate=RecordCandidate(),
            url=str(parsed.get("web_url") or ""),
            data={"hit": doc, **image_data(parsed)},
        )

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Fetch and open a cited record by DPLA ID."""
        from gramps.gui.dialog import ErrorDialog

        if not person_handle:
            ErrorDialog(
                _("GWizard DPLA Merge"),
                _("This citation is not linked to a person."),
                parent=parent,
            )
            return False

        item_data = self.client().fetch_item(key)
        if item_data is None:
            ErrorDialog(
                _("GWizard DPLA Merge"),
                _("DPLA item %s could not be fetched.") % key,
                parent=parent,
            )
            return False

        docs = self.client().extract_hits(item_data)
        doc = docs[0] if docs else item_data

        from gramps.gui.gwizard.gwizarddplalauncher import open_dpla_record

        return open_dpla_record(
            uistate, dbstate, person_handle, doc, parent=parent, client=self.client()
        )


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[CitationSource]:
    """Register citation source for Multi-Archive Citation Scan."""
    return [DplaCitationSource()]
