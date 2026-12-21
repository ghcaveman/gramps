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
Digital Public Library of America (DPLA) as a record source for the GWizard
Multi-Archive Record Scan.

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
    from gramps.plugins.tool.gwizarddplaquerybuilder import (
        build_dpla_queries,
        build_primary_dpla_query,
        STATE_NEVER,
        queries_for_record_query,
    )
else:
    try:
        from gwizarddplaquerybuilder import (
            build_dpla_queries,
            build_primary_dpla_query,
            STATE_NEVER,
            queries_for_record_query,
        )
    except ImportError:
        from gramps.plugins.tool.gwizarddplaquerybuilder import (
            build_dpla_queries,
            build_primary_dpla_query,
            STATE_NEVER,
            queries_for_record_query,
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


DPLA_URL = "https://dp.la/item/%s"
TIER_SCORE = getattr(gwizard_base, "TIER_SCORE", "match")


# ------------------------------------------------------------
#
# DplaSource
#
# ------------------------------------------------------------
class DplaSource(RecordSource):
    """Search DPLA for aggregated historical records matching people in the tree."""

    source_id = "dpla"
    title = "DPLA"
    min_interval = 1.0
    has_links = False
    search_limit = 20
    # Matches below this DPLA confidence (see dpla_confidence) are dropped.
    min_score = 70.0
    tiers = (TIER_SCORE,)
    # A search kept to the person's state is followed by one without it
    # when it finds nothing.
    max_queries_per_person = 2
    skip_cited = False
    searches_other_names = True
    max_searches_per_scan = 50
    first_record_year = 1600
    lifespan_years = 90
    # The search is never kept to the person's state: few DPLA items carry
    # one (see featuredocs/devnotes/dpla/notes.txt); the state only counts
    # in the confidence (dpla_confidence).
    state_mode = STATE_NEVER

    def __init__(self, client: Any = None) -> None:
        """Initialize DplaSource with optional client."""
        self._client = client

    def client(self) -> Any:
        """Return the DplaCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface

            self._client = DplaCatalogInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability."""
        return True, ""

    def queries_for(self, ind: dict[str, Any]) -> list[dict[str, Any]]:
        """Return search queries for an individual."""
        if self.max_queries_per_person == 1:
            primary = build_primary_dpla_query(ind)
            return [primary] if primary else []
        queries = build_dpla_queries(ind)
        if self.max_queries_per_person > 1:
            queries = queries[: self.max_queries_per_person]
        return queries

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return DPLA IDs already cited by the person."""
        from gramps.gen.gwizard.gwizarddplamerge import DPLA_ID_ATTRIBUTE

        citation_handles: list[CitationHandle] = list(person.get_citation_list())
        for e_ref in person.get_event_ref_list():
            event = _lookup(db.get_event_from_handle, e_ref.ref)
            if event:
                citation_handles.extend(event.get_citation_list())

        idents: list[str] = []
        for handle in dict.fromkeys(citation_handles):
            cit = _lookup(db.get_citation_from_handle, handle)
            if cit is None:
                continue
            for attr in cit.get_attribute_list():
                if str(attr.get_type()) == DPLA_ID_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in idents:
                        idents.append(val)
        return idents

    def wants_search(self, query: RecordQuery) -> bool:
        """Check if person has sufficient data for a DPLA search."""
        return bool(queries_for_record_query(query, self.state_mode))

    def _usage(self) -> Any:
        """Return the DplaUsage counter instance."""
        from gramps.gen.gwizard.gwizarddplausage import DplaUsage, shared_usage

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, DplaUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """
        Return 0 while DPLA has asked GWizard to slow down,
        else None: DPLA sets no monthly allowance.
        """
        return 0 if self._usage().blocked() else None

    def usage_text(self) -> str:
        """Return usage summary string."""
        return self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """
        Search DPLA and return the items that name the person, most
        likely first. Each item is judged on the name as the record writes
        it, the years and the places (see dpla_confidence); items below
        min_score are dropped.
        """
        return self.search_between(query)

    def search_between(
        self, query: RecordQuery, start: str = "", end: str = ""
    ) -> list[SourceMatch]:
        """
        Search DPLA for the person, only items dated from ``start`` to
        ``end`` (years) when given (the Multi-Archive Citation Scan narrows
        to a citation's year), most likely first.
        """
        from gramps.gen.gwizard.gwizarddplamatch import (
            best_match,
            dpla_confidence,
            record_candidate,
        )
        from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface, image_data

        queries = queries_for_record_query(query, self.state_mode)[
            : max(1, self.max_queries_per_person)
        ]
        if not queries:
            return []

        client = self.client()
        seen_ids: set[str] = set()
        scored: list[tuple[float, SourceMatch]] = []
        successful_search = False

        for q_params in queries:
            resp = client.search_items(
                query=q_params.get("query", ""),
                start_year=start or q_params.get("start_year", ""),
                end_year=end or q_params.get("end_year", ""),
                state=q_params.get("state", ""),
                rows=self.search_limit,
            )
            if resp is None:
                continue
            successful_search = True
            for hit in client.extract_hits(resp):
                parsed = DplaCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("id") or "")
                if not rec_id or rec_id in seen_ids:
                    continue
                seen_ids.add(rec_id)

                best = best_match(query, parsed)
                if best.candidate is None:
                    continue
                confidence = dpla_confidence(query, parsed, best)
                if confidence < self.min_score:
                    continue

                display_title = parsed.get("title") or rec_id
                scored.append(
                    (
                        confidence,
                        SourceMatch(
                            key=rec_id,
                            label=display_title,
                            candidate=record_candidate(best.candidate),
                            url=parsed.get("web_url") or (DPLA_URL % rec_id),
                            data={
                                "hit": hit,
                                "confidence": confidence,
                                **image_data(parsed),
                            },
                        ),
                    )
                )
            if scored:
                break

        if not successful_search:
            raise RuntimeError(_("DPLA search failed."))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [match for _conf, match in scored]

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the DPLA window ready to attach this record."""
        hit = match.data.get("hit")
        if not isinstance(hit, dict):
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard DPLA Merge"),
                _("Saved result has no record details; please scan again."),
                parent=parent,
            )
            return False
        from gramps.gui.gwizard.gwizarddplalauncher import open_dpla_record

        return open_dpla_record(
            uistate, dbstate, person_handle, hit, parent=parent, client=self.client()
        )

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open DPLA search dialog targeted at this person."""
        from gramps.gui.gwizard.gwizarddplalauncher import DplaSearchDialog

        dialog = DplaSearchDialog(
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
    """Register the DPLA record source for Multi-Archive Record Scan."""
    return [DplaSource()]
