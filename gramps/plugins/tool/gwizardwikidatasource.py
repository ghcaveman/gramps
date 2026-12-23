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
Wikidata as a record source for the GWizard Multi-Archive Record Scan.

Registered as a GENERAL plugin in category 'GWizardRecordSource'; Gramps
calls load_on_reg at start-up and the Multi-Archive Record Scan lists
Wikidata as a column group.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import importlib.util
import logging
import os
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
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


# ------------------------------------------------------------
#
# WikidataSource
#
# ------------------------------------------------------------
class WikidataSource(RecordSource):
    """Search Wikidata entities for people in the Family Tree."""

    source_id = "wikidata"
    title = "Wikidata"
    min_interval = 1.0
    has_links = True
    searches_other_names = True
    search_limit = 20
    date_spread = 2
    fallback_year_spread = 10
    tiers = SCAN_TIERS
    # 1: matches are scored on the full record (birth and death years, sex).
    results_version = 1

    def __init__(self, client: Any = None) -> None:
        """Use client or instantiate a WikidataInterface."""
        self._client = client

    def client(self) -> Any:
        """Return the Wikidata API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardwikidata import WikidataInterface

            self._client = WikidataInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Wikidata client needs requests library."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the Wikidata QID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardwikidata import get_wikidata_id

        return get_wikidata_id(person)

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Wikidata for candidate entities matching RecordQuery."""
        from gramps.gen.gwizard.gwizardwikidatanorm import build_search_plan

        plan = build_search_plan(query)
        if plan.skip and not plan.qid:
            return []

        if plan.qid:
            entity = self.client().get_entity(plan.qid)
            if entity:
                return [self.to_match(entity)]

        results: list[dict[str, Any]] = []
        primary_surname = plan.surnames[0] if plan.surnames else ""
        search_term = (
            f"{plan.given} {primary_surname}".strip() if primary_surname else plan.given
        )

        found = self.client().search_full_entities(
            search_term, limit=self.search_limit, raise_errors=True
        )
        if found:
            results.extend(found)

        if not results:
            for alt_ln in plan.surnames[1:]:
                alt_term = f"{plan.given} {alt_ln}".strip()
                alt_found = self.client().search_full_entities(
                    alt_term, limit=self.search_limit, raise_errors=True
                )
                if alt_found:
                    results.extend(alt_found)
                    break

        matches: dict[str, SourceMatch] = {}
        for item in results:
            if isinstance(item, dict) and item.get("id"):
                match = self.to_match(item)
                matches.setdefault(match.key, match)

        return list(matches.values())

    def lookup(self, key: str) -> SourceMatch | None:
        """Retrieve entity by QID and convert to SourceMatch."""
        entity = self.client().get_entity(key, raise_errors=True)
        if not entity:
            return None
        return self.to_match(entity)

    @staticmethod
    def to_match(entity: dict[str, Any]) -> SourceMatch:
        """Convert a Wikidata search result or full entity to SourceMatch."""
        from gramps.gen.gwizard.gwizardwikidata import entity_image_data
        from gramps.gen.gwizard.gwizardwikidatamatch import (
            candidate_from_entity,
        )
        from gramps.gen.gwizard.gwizardwikidatanorm import wikidata_url

        key = str(entity.get("id") or "").upper()
        label = str(
            (entity.get("labels") or {}).get("en", {}).get("value")
            or entity.get("label")
            or key
        ).strip()
        desc = str(
            (entity.get("descriptions") or {}).get("en", {}).get("value")
            or entity.get("description")
            or ""
        ).strip()

        display_label = f"{label} ({desc}) [{key}]" if desc else f"{label} [{key}]"

        return SourceMatch(
            key=key,
            label=display_label,
            candidate=candidate_from_entity(entity),
            url=wikidata_url(key),
            data=entity_image_data(entity),
        )

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the Wikidata merge window."""
        from gramps.gui.gwizard.gwizardwikidatalauncher import (
            merge_wikidata_entity,
        )

        merged, message = merge_wikidata_entity(
            dbstate,
            match.key,
            person_handle,
            parent=parent,
            client=self.client(),
        )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard Wikidata Merge"), message, parent=parent)
        return merged

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the Wikidata search dialog for this person."""
        from gramps.gui.gwizard.gwizardwikidatalauncher import (
            WikidataSearchDialog,
        )

        dialog = WikidataSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[RecordSource]:
    """Register Wikidata source for the Multi-Archive Record Scan."""
    return [WikidataSource()]
