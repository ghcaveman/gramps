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
Geni citation source for the GWizard Multi-Archive Citation Scan.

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

GENI_ID_ATTRIBUTE = "GENI_ID"
GENI_URL_ATTRIBUTE = "GENI_URL"
_YEAR_RE = re.compile(r"\b(1[4-9]\d\d|20[0-4]\d)\b")
_GENI_ID_RE = re.compile(r"(?:^|/|profile-g?)(\d{6,})\b")


# ------------------------------------------------------------
#
# GeniCitationSource
#
# ------------------------------------------------------------
class GeniCitationSource(CitationSource):
    """Geni citation source."""

    source_id = "geni"

    def __init__(self, client: Any = None) -> None:
        """Initialize with optional GeniCatalogInterface."""
        self._client = client

    def client(self) -> Any:
        """Return the GeniCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface

            self._client = GeniCatalogInterface()
        return self._client

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return GENI_ID and GENI_URL identifiers found in citation attributes."""
        keys: list[str] = []
        for attr in citation.get_attribute_list():
            attr_type = str(attr.get_type())
            if attr_type in (GENI_ID_ATTRIBUTE, GENI_URL_ATTRIBUTE):
                val = str(attr.get_value() or "").strip()
                if val and val not in keys:
                    keys.append(val)
        return keys

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """Flag Geni citations that lack attached media."""
        if keys and not citation.get_media_list():
            return [
                make_issue(
                    RECORD_NO_MEDIA,
                    PART_RECORD,
                    _(
                        "No image is attached; Geni profile %s may "
                        "have portrait media available to download."
                    )
                    % ", ".join(keys),
                )
            ]
        return []

    def relevance(self, item: CitationItem, match: SourceMatch) -> float:
        """Evaluate how closely a Geni profile matches the citation."""
        hit = match.data.get("hit") if isinstance(match.data, dict) else None
        if not isinstance(hit, dict):
            return text_relevance(item, match.label)

        from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface

        try:
            parsed = GeniCatalogInterface.parse_record(hit)
        except Exception:
            return text_relevance(item, match.label)

        text_parts = [
            str(parsed.get("display_name") or ""),
            str(parsed.get("birth_place") or ""),
            str(parsed.get("death_place") or ""),
        ]
        text = " ".join(p for p in text_parts if p)
        years = []
        if parsed.get("birth_year"):
            years.append(parsed["birth_year"])
        if parsed.get("death_year"):
            years.append(parsed["death_year"])
        return text_relevance(item, text, years)

    def fetch_record(self, source: RecordSource, key: str) -> SourceMatch | None:
        """
        Fetch a profile the citation cites by its ID or address (one
        request), so its photo can be offered. Raises when Geni cannot be
        reached or has no such profile, so it is not saved as "nothing
        found".
        """
        from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface, image_data

        match = _GENI_ID_RE.search(key or "")
        if not match:
            return None
        profile_id = match.group(1)
        client_of = getattr(source, "client", None)
        client = client_of() if callable(client_of) else self.client()
        profile = client.fetch_profile(profile_id)
        if profile is None:
            raise RuntimeError(_("Geni profile %s could not be fetched.") % profile_id)
        parsed = GeniCatalogInterface.parse_record(profile)
        return SourceMatch(
            key=key,
            label=str(parsed.get("display_name") or profile_id),
            candidate=RecordCandidate(),
            url=str(parsed.get("web_url") or ""),
            data={"hit": profile, **image_data(parsed)},
        )

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Fetch and open a cited profile by ID."""
        from gramps.gui.dialog import ErrorDialog

        if not person_handle:
            ErrorDialog(
                _("GWizard Geni Merge"),
                _("This citation is not linked to a person."),
                parent=parent,
            )
            return False

        profile_data = self.client().fetch_profile(key)
        if profile_data is None:
            from gramps.gen.gwizard.gwizardgenimerge import client_failure_text

            ErrorDialog(
                _("GWizard Geni Merge"),
                _("Geni profile %(key)s could not be fetched.\n\n%(reason)s")
                % {"key": key, "reason": client_failure_text(self.client())},
                parent=parent,
            )
            return False

        from gramps.gui.gwizard.gwizardgenilauncher import open_geni_record

        return open_geni_record(
            uistate,
            dbstate,
            person_handle,
            profile_data,
            parent=parent,
            client=self.client(),
        )


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[CitationSource]:
    """Register citation source for Multi-Archive Citation Scan."""
    return [GeniCitationSource()]
