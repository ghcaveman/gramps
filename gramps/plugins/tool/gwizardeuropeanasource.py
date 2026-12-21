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
Europeana as a record source for the GWizard Multi-Archive Record Scan.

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
    from gramps.plugins.tool.gwizardeuropeanaquerybuilder import (
        build_europeana_queries,
        build_primary_europeana_query,
        has_european_tie,
        is_valid_europeana_hit,
    )
else:
    try:
        from gwizardeuropeanaquerybuilder import (
            build_europeana_queries,
            build_primary_europeana_query,
            has_european_tie,
            is_valid_europeana_hit,
        )
    except ImportError:
        from gramps.plugins.tool.gwizardeuropeanaquerybuilder import (
            build_europeana_queries,
            build_primary_europeana_query,
            has_european_tie,
            is_valid_europeana_hit,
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


EUROPEANA_URL = "https://www.europeana.eu/item%s"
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
        "other_givens": list(getattr(query, "other_givens", []) or []),
    }


# ------------------------------------------------------------
#
# EuropeanaSource
#
# ------------------------------------------------------------
class EuropeanaSource(RecordSource):
    """
    Search Europeana for cultural heritage records matching people in the tree.

    Europeana holds European archives, so with ``europe_only`` (the default)
    only people with a place in Europe are searched; the scan's searches
    then go to the people Europeana can have records of. Each person gets
    up to ``max_queries_per_person`` requests (name in all its forms, the
    surname with the person's European towns, a married name), stopping at
    the first that finds a match.
    """

    source_id = "europeana"
    title = "Europeana"
    min_interval = 1.0
    has_links = False
    search_limit = 20
    min_score = 50.0
    tiers = (TIER_SCORE,)
    max_queries_per_person = 3
    skip_cited = False
    searches_other_names = True
    max_searches_per_scan = 150
    europe_only = True
    first_record_year = 1000
    lifespan_years = 90

    def __init__(self, client: Any = None) -> None:
        """Initialize EuropeanaSource with optional client."""
        self._client = client

    def client(self) -> Any:
        """Return the EuropeanaCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardeuropeanamerge import (
                EuropeanaCatalogInterface,
            )

            self._client = EuropeanaCatalogInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability."""
        return True, ""

    def queries_for(self, ind: dict[str, Any]) -> list[dict[str, Any]]:
        """Return search queries for an individual."""
        if self.max_queries_per_person == 1:
            primary = build_primary_europeana_query(ind)
            return [primary] if primary else []
        queries = build_europeana_queries(ind)
        if self.max_queries_per_person > 1:
            queries = queries[: self.max_queries_per_person]
        return queries

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return Europeana IDs already cited by the person."""
        from gramps.gen.gwizard.gwizardeuropeanamerge import EUROPEANA_ID_ATTRIBUTE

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
                if str(attr.get_type()) == EUROPEANA_ID_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in idents:
                        idents.append(val)
        return idents

    def wants_search(self, query: RecordQuery) -> bool:
        """
        Check if person has sufficient data for a search: a given name, a
        surname and (with ``europe_only``) a place in Europe.
        """
        if not (query.given and query.surnames):
            return False
        ind = _record_query_to_ind(query)
        if self.europe_only and not has_european_tie(ind):
            return False
        return bool(self.queries_for(ind))

    def _usage(self) -> Any:
        """Return the EuropeanaUsage counter instance."""
        from gramps.gen.gwizard.gwizardeuropeanausage import (
            EuropeanaUsage,
            shared_usage,
        )

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, EuropeanaUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """
        Return 0 while Europeana has asked GWizard to slow down,
        else None: Europeana sets no monthly allowance.
        """
        return 0 if self._usage().blocked() else None

    def usage_text(self) -> str:
        """Return usage summary string."""
        return self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Europeana and return scored SourceMatch objects."""
        return self.search_between(query)

    def search_between(
        self, query: RecordQuery, start: str = "", end: str = ""
    ) -> list[SourceMatch]:
        """
        Search Europeana for the person, only records dated from ``start``
        to ``end`` (years) when given (the Multi-Archive Citation Scan
        narrows to a citation's year).
        """
        from gramps.gen.gwizard.gwizardeuropeanamatch import (
            best_match,
            record_candidate,
        )
        from gramps.gen.gwizard.gwizardeuropeanamerge import (
            EuropeanaCatalogInterface,
            image_data,
        )

        ind = _record_query_to_ind(query)
        queries = self.queries_for(ind)
        if not queries:
            return []

        client = self.client()
        seen_ids: set[str] = set()
        matches: list[SourceMatch] = []
        successful_search = False

        for q_params in queries:
            resp = client.search_records(
                query=q_params.get("query", ""),
                creator=q_params.get("creator", ""),
                start_year=start or q_params.get("start_year", ""),
                end_year=end or q_params.get("end_year", ""),
                rows=self.search_limit,
            )
            if resp is None:
                continue
            successful_search = True
            for hit in client.extract_hits(resp):
                parsed = EuropeanaCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("id") or "")
                if not rec_id or rec_id in seen_ids:
                    continue
                seen_ids.add(rec_id)

                title = str(parsed.get("title") or "")
                snippet = " ".join(
                    list(parsed.get("description") or [])
                    + list(parsed.get("creators") or [])
                )
                if not is_valid_europeana_hit(title, ind, snippet):
                    continue

                best = best_match(query, parsed)
                if best.candidate is None or best.score < self.min_score:
                    continue
                candidate = record_candidate(best.candidate, query)

                display_title = parsed.get("title") or rec_id
                if best.place:
                    display_title = f"{display_title} ({best.place})"
                matches.append(
                    SourceMatch(
                        key=rec_id,
                        label=display_title,
                        candidate=candidate,
                        url=parsed.get("web_url") or (EUROPEANA_URL % rec_id),
                        data={"hit": hit, **image_data(hit)},
                    )
                )
            if matches:
                break

        if not successful_search:
            raise RuntimeError(_("Europeana search failed."))

        return matches

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the Europeana window ready to attach this record."""
        hit = match.data.get("hit")
        if not isinstance(hit, dict):
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Europeana Merge"),
                _("Saved result has no record details; please scan again."),
                parent=parent,
            )
            return False
        from gramps.gui.gwizard.gwizardeuropeanalauncher import open_europeana_record

        return open_europeana_record(
            uistate, dbstate, person_handle, hit, parent=parent, client=self.client()
        )

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open Europeana search dialog targeted at this person."""
        from gramps.gui.gwizard.gwizardeuropeanalauncher import EuropeanaSearchDialog

        dialog = EuropeanaSearchDialog(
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
    """Register Europeana record source for Multi-Archive Record Scan."""
    return [EuropeanaSource()]
