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
Internet Archive citation source for the GWizard Multi-Archive Citation Scan.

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

IA_ID_ATTRIBUTE = "IA_ID"
IA_URL_ATTRIBUTE = "IA_URL"
_YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20[0-4]\d)\b")
_IA_ID_RE = re.compile(
    r"(?:archive\.org/(?:details|download|stream|embed)/|^)([A-Za-z0-9][A-Za-z0-9._-]{2,99})(?=$|[/?#\s])"
)


# ------------------------------------------------------------
#
# IaCitationSource
#
# ------------------------------------------------------------
class IaCitationSource(CitationSource):
    """Internet Archive citation source."""

    source_id = "ia"

    def __init__(self, client: Any = None) -> None:
        """Initialize with optional IaCatalogInterface."""
        self._client = client

    def client(self) -> Any:
        """Return the IaCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface

            self._client = IaCatalogInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return IA_ID and IA_URL identifiers found in citation attributes."""
        keys: list[str] = []
        for attr in citation.get_attribute_list():
            attr_type = str(attr.get_type())
            if attr_type in (IA_ID_ATTRIBUTE, IA_URL_ATTRIBUTE):
                val = str(attr.get_value() or "").strip()
                if val and val not in keys:
                    keys.append(val)
        return keys

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """Flag Internet Archive citations that lack attached media."""
        if keys and not citation.get_media_list():
            return [
                make_issue(
                    RECORD_NO_MEDIA,
                    PART_RECORD,
                    _(
                        "No image is attached; Internet Archive record %s may "
                        "have digitized documents available to download."
                    )
                    % ", ".join(keys),
                )
            ]
        return []

    def relevance(self, item: CitationItem, match: SourceMatch) -> float:
        """Evaluate how closely an Internet Archive record matches the citation."""
        hit = match.data.get("hit") if isinstance(match.data, dict) else None
        if not isinstance(hit, dict):
            return text_relevance(item, match.label)

        from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface

        try:
            parsed = IaCatalogInterface.parse_record(hit)
        except Exception:
            return text_relevance(item, match.label)

        text_parts = [
            str(parsed.get("title") or ""),
            str(parsed.get("creator_str") or ""),
            " ".join(parsed.get("description") or []),
        ]
        text = " ".join(p for p in text_parts if p)
        years = [int(y) for y in _YEAR_RE.findall(str(parsed.get("date_str") or ""))]
        return text_relevance(item, text, years)

    def fetch_record(self, source: RecordSource, key: str) -> SourceMatch | None:
        """
        Fetch an item the citation cites by its identifier or address (one
        request). Raises when Internet Archive cannot be reached or has no
        such item, so it is not saved as "nothing found".
        """
        from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface, image_data

        match = _IA_ID_RE.search((key or "").strip())
        if not match:
            return None
        ident = match.group(1).rstrip(".")
        client_of = getattr(source, "client", None)
        client = client_of() if callable(client_of) else self.client()
        meta = client.fetch_metadata(ident)
        if meta is None:
            raise RuntimeError(
                _("Internet Archive item %s could not be fetched.") % ident
            )
        doc = dict(meta.get("metadata") or {})
        doc["identifier"] = ident
        parsed = IaCatalogInterface.parse_record(doc)
        return SourceMatch(
            key=key,
            label=str(parsed.get("title") or ident),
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
        """Fetch and open a cited record by identifier."""
        from gramps.gui.dialog import ErrorDialog

        if not person_handle:
            ErrorDialog(
                _("GWizard Internet Archive Merge"),
                _("This citation is not linked to a person."),
                parent=parent,
            )
            return False

        meta_data = self.client().fetch_metadata(key)
        if meta_data is None:
            ErrorDialog(
                _("GWizard Internet Archive Merge"),
                _("Internet Archive item %s could not be fetched.") % key,
                parent=parent,
            )
            return False

        item_doc = meta_data.get("metadata", {})
        item_doc["identifier"] = key
        from gramps.gui.gwizard.gwizardialauncher import open_ia_record

        return open_ia_record(
            uistate,
            dbstate,
            person_handle,
            item_doc,
            parent=parent,
            client=self.client(),
        )


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[CitationSource]:
    """Register citation source for Multi-Archive Citation Scan."""
    return [IaCitationSource()]
