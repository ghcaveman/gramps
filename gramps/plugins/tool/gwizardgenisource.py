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
Geni World Family Tree as a record source for the GWizard Multi-Archive Record Scan.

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
    from gramps.plugins.tool.gwizardgeniquerybuilder import (
        build_geni_queries,
        build_other_name_geni_query,
        build_primary_geni_query,
        is_valid_geni_hit,
    )
else:
    try:
        from gwizardgeniquerybuilder import (
            build_geni_queries,
            build_other_name_geni_query,
            build_primary_geni_query,
            is_valid_geni_hit,
        )
    except ImportError:
        from gramps.plugins.tool.gwizardgeniquerybuilder import (
            build_geni_queries,
            build_other_name_geni_query,
            build_primary_geni_query,
            is_valid_geni_hit,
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
from gramps.gen.gwizard.gwizard_base import RecordQuery, score_record
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
    client_failure,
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


GENI_URL = "https://www.geni.com/people/%s"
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
# GeniSource
#
# ------------------------------------------------------------
class GeniSource(RecordSource):
    """Search Geni for world family tree profiles matching people in the tree."""

    source_id = "geni"
    title = "Geni"
    min_interval = 1.0
    has_links = False
    search_limit = 20
    min_score = 50.0
    tiers = (TIER_SCORE,)
    max_queries_per_person = 1
    skip_cited = False
    searches_other_names = True
    max_searches_per_scan = 50
    # 1: a person with a query that got no answer is no longer saved as
    # "nothing found".
    results_version = 1
    first_record_year = 1000
    lifespan_years = 90

    def __init__(self, client: Any = None) -> None:
        """Initialize GeniSource with optional client."""
        self._client = client

    def client(self) -> Any:
        """Return the GeniCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface

            self._client = GeniCatalogInterface()
        return self._client

    def _blocked(self) -> str:
        """Return why Geni refused this token's searches, or ''."""
        if self._client is None:
            return ""
        from gramps.gen.gwizard.gwizardgenimerge import client_search_blocked

        return client_search_blocked(self._client)

    def available(self) -> tuple[bool, str]:
        """Geni is available unless it has refused this token's searches."""
        reason = self._blocked()
        return (False, reason) if reason else (True, "")

    def queries_for(self, ind: dict[str, Any]) -> list[dict[str, Any]]:
        """Return search queries for an individual."""
        if self.max_queries_per_person == 1:
            primary = build_primary_geni_query(ind)
            queries = [primary] if primary else []
        else:
            queries = build_geni_queries(ind)
            if self.max_queries_per_person > 1:
                queries = queries[: self.max_queries_per_person]
        # Kept apart from the limit, so another first name gets a turn when
        # the birth name finds nobody.
        other = build_other_name_geni_query(ind) if queries else None
        return queries + [other] if other else queries

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return Geni IDs already cited by the person."""
        from gramps.gen.gwizard.gwizardgenimerge import GENI_ID_ATTRIBUTE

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
                if str(attr.get_type()) == GENI_ID_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in idents:
                        idents.append(val)
        return idents

    def wants_search(self, query: RecordQuery) -> bool:
        """Check if person has sufficient data for a Geni search."""
        if not (query.given and query.surnames):
            return False
        return bool(self.queries_for(_record_query_to_ind(query)))

    def _usage(self) -> Any:
        """Return the GeniUsage counter instance."""
        from gramps.gen.gwizard.gwizardgeniusage import GeniUsage, shared_usage

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, GeniUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """
        Return 0 while Geni has asked GWizard to slow down or refused this token,
        else None: Geni sets no monthly allowance.
        """
        return 0 if self._blocked() else None

    def usage_text(self) -> str:
        """Return usage summary string, or why Geni refused the searches."""
        return self._blocked() or self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Geni and return scored SourceMatch objects."""
        from gramps.gen.gwizard.gwizardgenimatch import best_match, record_candidate
        from gramps.gen.gwizard.gwizardgenimerge import (
            GeniCatalogInterface,
            client_failure_text,
            image_data,
        )

        ind = _record_query_to_ind(query)
        queries = self.queries_for(ind)
        if not queries:
            return []

        client = self.client()
        blocked = self._blocked()
        if blocked:
            raise RuntimeError(blocked)
        seen_ids: set[str] = set()
        matches: list[SourceMatch] = []

        for q_params in queries:
            resp = client.search_profiles(
                first_name=q_params.get("first_name", ""),
                last_name=q_params.get("last_name", ""),
                birth_year=q_params.get("birth_year", ""),
                death_year=q_params.get("death_year", ""),
                rows=self.search_limit,
            )
            if resp is None:
                # Going on without this query's answer could report nothing
                # found for a person who has matches.
                raise client_failure(client, client_failure_text(client))
            for hit in client.extract_hits(resp):
                parsed = GeniCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("id") or "")
                if not rec_id or rec_id in seen_ids:
                    continue
                seen_ids.add(rec_id)

                title = str(parsed.get("display_name") or "")
                if not is_valid_geni_hit(title, ind):
                    continue

                best = best_match(query, parsed)
                if best.candidate is None:
                    continue
                candidate = record_candidate(best.candidate)
                if score_record(query, candidate).score < self.min_score:
                    continue

                display_title = parsed.get("display_name") or rec_id
                matches.append(
                    SourceMatch(
                        key=rec_id,
                        label=display_title,
                        candidate=candidate,
                        url=parsed.get("web_url") or (GENI_URL % rec_id),
                        data={"hit": hit, **image_data(parsed)},
                    )
                )
            if matches:
                break

        return matches

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the Geni window ready to attach this record."""
        hit = match.data.get("hit")
        if not isinstance(hit, dict):
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Geni Merge"),
                _("Saved result has no profile details; please scan again."),
                parent=parent,
            )
            return False
        from gramps.gui.gwizard.gwizardgenilauncher import open_geni_record

        return open_geni_record(
            uistate, dbstate, person_handle, hit, parent=parent, client=self.client()
        )

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open Geni search dialog targeted at this person."""
        from gramps.gui.gwizard.gwizardgenilauncher import GeniSearchDialog

        dialog = GeniSearchDialog(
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
    """Register Geni record source for Multi-Archive Record Scan."""
    return [GeniSource()]
