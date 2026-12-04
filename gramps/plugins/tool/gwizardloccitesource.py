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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.lib import Citation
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

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: str,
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

        page_data = self.client().fetch_page(key)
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
