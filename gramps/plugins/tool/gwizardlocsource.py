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
        build_loc_other_name_queries,
        build_loc_queries,
        build_primary_loc_query,
        is_valid_loc_hit,
    )
else:
    try:
        from gwizardlocquerybuilder import (
            build_loc_other_name_queries,
            build_loc_queries,
            build_primary_loc_query,
            is_valid_loc_hit,
        )
    except ImportError:
        from gramps.plugins.tool.gwizardlocquerybuilder import (
            build_loc_other_name_queries,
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
from gramps.gen.errors import HandleError
from gramps.gen.types import AnyHandle, CitationHandle, PersonHandle
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def _lookup(getter: Any, handle: AnyHandle) -> Any:
    """
    Return the object for handle, or None when the handle is dangling (the
    object is no longer in the tree; Check and Repair fixes those).
    """
    try:
        return getter(handle)
    except HandleError:
        LOG.debug("skipping missing handle %s", handle)
        return None


LOC_URL = "https://www.loc.gov/collections/chronicling-america/"
RECORD_YEARS_AFTER_DEATH = 10
# Longest text shown after the newspaper and date in the scan's list.
LABEL_SNIPPET = 100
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
        "estimated_birth_year": getattr(query, "estimated_birth_year", None),
        "spouses": list(getattr(query, "spouses", []) or []),
        "places": list(getattr(query, "places", []) or []),
        "tags": set(getattr(query, "tags", set()) or set()),
        "other_givens": list(getattr(query, "other_givens", []) or []),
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
    # loc.gov allows 20 requests a minute (the client also paces every
    # request, as one person can take several).
    min_interval = 3.1
    has_links = False
    search_limit = 20
    min_score = 50.0
    tiers = (TIER_SCORE,)
    # Later queries (no state, married surname, full given names, initials)
    # only run when the earlier ones find nothing.
    max_queries_per_person = 3
    skip_cited = False
    searches_other_names = True
    max_searches_per_scan = 50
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
        # Kept apart from the limit, so the other names always get a turn.
        return queries + build_loc_other_name_queries(ind) if queries else []

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return LCCNs of Chronicling America records already cited by the person."""
        from gramps.gen.gwizard.gwizardlocmerge import LCCN_ATTRIBUTE

        citation_handles: list[CitationHandle] = list(person.get_citation_list())
        for e_ref in person.get_event_ref_list():
            event = _lookup(db.get_event_from_handle, e_ref.ref)
            if event:
                citation_handles.extend(event.get_citation_list())

        lccns: list[str] = []
        for handle in dict.fromkeys(citation_handles):
            cit = _lookup(db.get_citation_from_handle, handle)
            if cit is None:
                continue
            for attr in cit.get_attribute_list():
                if str(attr.get_type()) == LCCN_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in lccns:
                        lccns.append(val)
        return lccns

    def wants_search(self, query: RecordQuery) -> bool:
        """
        Check that the person has a name and lived while Chronicling America
        papers were printed (their years, or a birth year estimated from
        relatives).
        """
        return bool(self.queries_for(_record_query_to_ind(query)))

    def _usage(self) -> Any:
        """Return the LocUsage counter instance."""
        from gramps.gen.gwizard.gwizardlocusage import LocUsage, shared_usage

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, LocUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """
        Return 0 while loc.gov's hour-long rate-limit block is on, else
        None: loc.gov sets no monthly allowance.
        """
        return 0 if self._usage().blocked() else None

    def usage_text(self) -> str:
        """Return usage summary string."""
        return self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """
        Search Chronicling America for the person and return the pages
        that name them, best first.
        """
        return self.search_between(query)

    def search_between(
        self, query: RecordQuery, start: str = "", end: str = ""
    ) -> list[SourceMatch]:
        """
        Search Chronicling America for the person, only in pages printed
        from ``start`` to ``end`` (YYYY or YYYY-MM-DD) when given (the
        Multi-Archive Citation Scan narrows to a citation's date), and
        return the pages that name them, best first.
        """
        from gramps.gen.gwizard.gwizardlocmatch import best_match, record_candidate
        from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface, image_data

        ind = _record_query_to_ind(query)
        queries = self.queries_for(ind)
        if not queries:
            return []

        client = self.client()
        seen_ids: set[str] = set()
        scored: list[tuple[float, SourceMatch]] = []
        successful_search = False

        for q_params in queries:
            resp = client.search_pages(
                query=q_params["qs"],
                start_year=start or q_params.get("start_year", ""),
                end_year=end or q_params.get("end_year", ""),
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
                if not is_valid_loc_hit(
                    "",
                    ind,
                    max_years_after_death=RECORD_YEARS_AFTER_DEATH,
                    page_year=parsed.get("year"),
                ):
                    continue
                best = best_match(query, parsed)
                if best.candidate is None or best.score < self.min_score:
                    continue
                scored.append(
                    (
                        best.score,
                        SourceMatch(
                            key=rec_id,
                            label=self._label(parsed, best.candidate),
                            candidate=record_candidate(best.candidate),
                            url=parsed.get("web_url") or LOC_URL,
                            data={
                                "hit": hit,
                                "snippet": best.candidate.snippet,
                                **image_data(parsed),
                            },
                        ),
                    )
                )
            if scored:
                break

        if not successful_search:
            raise RuntimeError(_("Chronicling America search failed."))

        scored.sort(key=lambda pair: -pair[0])
        return [match for _score, match in scored]

    @staticmethod
    def _label(parsed: dict[str, Any], candidate: Any) -> str:
        """Return the scan's label: newspaper, date, place, then the text."""
        paper = str(parsed.get("newspaper_title") or parsed.get("title") or "")
        if len(paper) > 45:
            paper = paper[:42] + "..."
        place = ", ".join(str(p).title() for p in parsed.get("state") or [])
        head = ", ".join(
            p for p in (paper, str(parsed.get("date_str") or ""), place) if p
        )
        snippet = str(getattr(candidate, "snippet", "") or "")
        if not snippet:
            return head
        if len(snippet) > LABEL_SNIPPET:
            snippet = snippet[: LABEL_SNIPPET - 3] + "..."
        return f"{head} \u2014 {snippet}"

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the side-by-side merge window for this record."""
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
            uistate,
            dbstate,
            person_handle,
            hit,
            parent=parent,
            client=self.client(),
            candidate=match.candidate,
            snippet=str(match.data.get("snippet") or ""),
        )

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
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
