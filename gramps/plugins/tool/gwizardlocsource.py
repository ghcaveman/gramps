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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""
Library of Congress Chronicling America newspapers as a record source for
the GWizard Multi-Archive Record Scan.

Registered as a GENERAL plugin in category 'GWizardRecordSource'.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import sys
from typing import TYPE_CHECKING, Any

_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (
    os.path.join(os.path.dirname(_ADDON_DIR), "GWizardFileMerge"),
    _ADDON_DIR,
):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

if TYPE_CHECKING:
    from gramps.plugins.tool.gwizardlocquerybuilder import (
        build_loc_queries,
        build_primary_loc_query,
        is_valid_loc_hit,
    )
else:
    try:
        from gwizardlocquerybuilder import (
            build_loc_queries,
            build_primary_loc_query,
            is_valid_loc_hit,
        )
    except ImportError:
        from gramps.plugins.tool.gwizardlocquerybuilder import (
            build_loc_queries,
            build_primary_loc_query,
            is_valid_loc_hit,
        )

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery, score_record
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

LOC_URL = "https://www.loc.gov/collections/chronicling-america/"
RECORD_YEARS_AFTER_DEATH = 10
TIER_SCORE = getattr(gwizard_base, "TIER_SCORE", "match")


def _record_query_to_ind(query: RecordQuery) -> dict[str, Any]:
    """Adapt RecordQuery into dictionary format for the query builder."""
    full_given = " ".join(p for p in (query.given, query.middle) if p).strip()
    birth_surname = query.surnames[0] if query.surnames else ""
    married_surnames = set(query.surnames[1:]) if len(query.surnames) > 1 else set()
    sex = {"male": "M", "female": "F"}.get(query.gender.casefold(), "")
    return {
        "names": (
            [f"{full_given} /{birth_surname}/"] if (full_given or birth_surname) else []
        ),
        "married_surnames": married_surnames,
        "sex": sex,
        "birth_year": query.birth_year,
        "death_year": query.death_year,
        "places": list(getattr(query, "places", []) or []),
        "tags": set(getattr(query, "tags", set()) or set()),
    }


# ------------------------------------------------------------
#
# LocSource
#
# ------------------------------------------------------------
class LocSource(RecordSource):
    """Search Chronicling America for newspaper records naming people in the tree."""

    source_id = "loc"
    title = "Library of Congress"
    min_interval = 1.0
    has_links = False
    search_limit = 20
    min_score = 50.0
    tiers = (TIER_SCORE,)
    max_queries_per_person = 1
    skip_cited = False
    max_searches_per_scan = 50
    reserve_requests = 200
    first_record_year = 1770
    lifespan_years = 90

    def __init__(self, client: Any = None) -> None:
        """Initialize LocSource with optional client."""
        self._client = client

    def client(self) -> Any:
        """Return the LocCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface

            self._client = LocCatalogInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Chronicling America API is publicly open."""
        return True, ""

    def queries_for(self, ind: dict[str, Any]) -> list[dict[str, Any]]:
        """Return search queries for an individual."""
        if self.max_queries_per_person == 1:
            primary = build_primary_loc_query(ind)
            return [primary] if primary else []
        queries = build_loc_queries(ind)
        if self.max_queries_per_person > 1:
            queries = queries[: self.max_queries_per_person]
        return queries

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return LCCNs of Chronicling America records already cited by the person."""
        from gramps.gen.gwizard.gwizardlocmerge import LCCN_ATTRIBUTE

        citation_handles: list[str] = list(person.get_citation_list())
        for e_ref in person.get_event_ref_list():
            event = db.get_event_from_handle(e_ref.ref)
            if event:
                citation_handles.extend(event.get_citation_list())

        lccns: list[str] = []
        for handle in dict.fromkeys(citation_handles):
            cit = db.get_citation_from_handle(handle)
            if cit is None:
                continue
            for attr in cit.get_attribute_list():
                if str(attr.get_type()) == LCCN_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in lccns:
                        lccns.append(val)
        return lccns

    def wants_search(self, query: RecordQuery) -> bool:
        """Check if person has sufficient vital data for a newspaper search."""
        if not (query.birth_year or query.death_year):
            return False
        last_year = query.death_year or (query.birth_year or 0) + self.lifespan_years
        if last_year < self.first_record_year:
            return False
        return bool(self.queries_for(_record_query_to_ind(query)))

    def _usage(self) -> Any:
        """Return the LocUsage counter instance."""
        from gramps.gen.gwizard.gwizardlocusage import LocUsage, shared_usage

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, LocUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """Return remaining polite requests for this month."""
        usage = self._usage()
        if usage.blocked():
            return 0
        return max(0, usage.remaining() - self.reserve_requests)

    def usage_text(self) -> str:
        """Return usage summary string."""
        return self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Chronicling America and return scored SourceMatch objects."""
        from gramps.gen.gwizard.gwizardlocmatch import best_match, record_candidate
        from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface

        ind = _record_query_to_ind(query)
        queries = self.queries_for(ind)
        if not queries:
            return []

        client = self.client()
        seen_ids: set[str] = set()
        matches: list[SourceMatch] = []
        successful_search = False

        for q_params in queries:
            resp = client.search_pages(
                query=q_params["qs"],
                start_year=q_params.get("start_year", ""),
                end_year=q_params.get("end_year", ""),
                state=q_params.get("state", ""),
                rows=self.search_limit,
                ops=q_params.get("ops", "PHRASE"),
            )
            if resp is None:
                continue
            successful_search = True
            for hit in client.extract_hits(resp):
                parsed = LocCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("id") or "")
                if not rec_id or rec_id in seen_ids:
                    continue
                seen_ids.add(rec_id)

                title = str(parsed.get("title") or "")
                snippet = " ".join(parsed.get("ocr_text") or [])
                if not is_valid_loc_hit(
                    title, ind, snippet, max_years_after_death=RECORD_YEARS_AFTER_DEATH
                ):
                    continue

                best = best_match(query, parsed)
                if best.candidate is None:
                    continue
                candidate = record_candidate(best.candidate)
                if score_record(query, candidate).score < self.min_score:
                    continue

                display_title = parsed.get("title") or rec_id
                if len(display_title) > 90:
                    display_title = display_title[:87] + "..."
                matches.append(
                    SourceMatch(
                        key=rec_id,
                        label=display_title,
                        candidate=candidate,
                        url=parsed.get("web_url") or LOC_URL,
                        data={"hit": hit},
                    )
                )
            if matches:
                break

        if not successful_search:
            raise RuntimeError(_("Chronicling America search failed."))

        return matches

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: str,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the Chronicling America window ready to attach this record."""
        hit = match.data.get("hit")
        if not isinstance(hit, dict):
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Library of Congress Merge"),
                _("Saved result has no record details; please scan again."),
                parent=parent,
            )
            return False
        from gramps.gui.gwizard.gwizardloclauncher import open_loc_record

        return open_loc_record(
            uistate, dbstate, person_handle, hit, parent=parent, client=self.client()
        )

    def open_search(
        self, dbstate: Any, uistate: Any, person_handle: str, parent: Any = None
    ) -> bool:
        """Open Chronicling America search dialog targeted at this person."""
        from gramps.gui.gwizard.gwizardloclauncher import LocSearchDialog

        dialog = LocSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
            client=self._client,
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[RecordSource]:
    """Register Library of Congress record source for Multi-Archive Record Scan."""
    return [LocSource()]
