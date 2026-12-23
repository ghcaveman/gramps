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
Internet Archive Genealogy collection as a record source for the GWizard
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
import time
from typing import TYPE_CHECKING, Any

_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (
    os.path.join(os.path.dirname(_ADDON_DIR), "GWizardFileMerge"),
    _ADDON_DIR,
):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

if TYPE_CHECKING:
    from gramps.plugins.tool.gwizardiaquerybuilder import (
        build_ia_fulltext_queries,
        build_ia_queries,
        build_primary_ia_query,
        is_valid_ia_hit,
    )
else:
    try:
        from gwizardiaquerybuilder import (
            build_ia_fulltext_queries,
            build_ia_queries,
            build_primary_ia_query,
            is_valid_ia_hit,
        )
    except ImportError:
        from gramps.plugins.tool.gwizardiaquerybuilder import (
            build_ia_fulltext_queries,
            build_ia_queries,
            build_primary_ia_query,
            is_valid_ia_hit,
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
    RecordSourceUnavailable,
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


IA_URL = "https://archive.org/details/%s"
# Collections the catalog (fallback) search looks in; the full-text search
# uses gwizardiaquerybuilder.FULLTEXT_COLLECTIONS.
CATALOG_COLLECTIONS = ("allen_county", "genealogy", "americana")
# Longest passage shown after the title in the scan's list.
LABEL_SNIPPET = 110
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
# IaSource
#
# ------------------------------------------------------------
class IaSource(RecordSource):
    """Search Internet Archive for genealogy records naming people in the tree."""

    source_id = "ia"
    title = "Internet Archive"
    min_interval = 1.0
    has_links = False
    search_limit = 20
    min_score = 50.0
    tiers = (TIER_SCORE,)
    # Later queries (married surname, middle name, nickname, surname in the
    # title) only run when the earlier ones find nothing.
    max_queries_per_person = 3
    # Items naming only the surname (family histories) are leads for the
    # search window, not matches for the scan; set True to count them too.
    include_surname_only = False
    skip_cited = False
    searches_other_names = True
    max_searches_per_scan = 50
    first_record_year = 1600
    lifespan_years = 90
    # 1: a search that timed out is no longer saved as "no matches".
    results_version = 1
    # Seconds to wait before asking again after getting no answer.
    retry_pause = 5.0
    # Stop searching Internet Archive for the rest of the scan after getting
    # no answer for this many people in a row.
    max_unanswered = 3

    def __init__(self, client: Any = None) -> None:
        """Initialize IaSource with optional client."""
        self._client = client
        self._unanswered = 0

    def client(self) -> Any:
        """Return the IaCatalogInterface instance."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface

            self._client = IaCatalogInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Internet Archive API is public and free."""
        return True, ""

    def queries_for(self, ind: dict[str, Any]) -> list[dict[str, Any]]:
        """Return search queries for an individual."""
        if self.max_queries_per_person == 1:
            primary = build_primary_ia_query(ind)
            return [primary] if primary else []
        queries = build_ia_queries(ind)
        if self.max_queries_per_person > 1:
            queries = queries[: self.max_queries_per_person]
        return queries

    def cited_keys(self, db: Any, person: Any) -> list[str]:
        """Return identifiers of IA records already cited by the person."""
        from gramps.gen.gwizard.gwizardiamerge import IA_ID_ATTRIBUTE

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
                if str(attr.get_type()) == IA_ID_ATTRIBUTE:
                    val = str(attr.get_value() or "").strip()
                    if val and val not in idents:
                        idents.append(val)
        return idents

    def wants_search(self, query: RecordQuery) -> bool:
        """
        Check if person has sufficient data for an Internet Archive search:
        a name and a birth or death year, or a birth year estimated from
        relatives.
        """
        estimate = getattr(query, "estimated_birth_year", None)
        if not (query.birth_year or query.death_year or estimate):
            return False
        return bool(self.queries_for(_record_query_to_ind(query)))

    def _usage(self) -> Any:
        """Return the IaUsage counter instance."""
        from gramps.gen.gwizard.gwizardiausage import IaUsage, shared_usage

        usage = getattr(self._client, "usage", None) if self._client else None
        if not isinstance(usage, IaUsage):
            usage = shared_usage()
        return usage

    def requests_left(self) -> int | None:
        """
        Return 0 while Internet Archive has asked GWizard to slow down,
        else None: Internet Archive sets no monthly allowance.
        """
        return 0 if self._usage().blocked() else None

    def usage_text(self) -> str:
        """Return usage summary string."""
        return self._usage().summary_text()

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """
        Search inside Internet Archive books for the person and return the
        scored mentions, best first. The catalog search (titles and
        descriptions) is used only when the full-text service fails for good
        (not when it is slow or busy: the error raised then makes the next
        scan search the person again).
        """
        ind = _record_query_to_ind(query)
        client = self.client()
        fulltext = build_ia_fulltext_queries(ind)[: self.max_queries_per_person]
        matches, searched = self._search_fulltext(client, query, fulltext)
        if not searched:
            matches, searched = self._search_catalog(client, query, ind)
        if not searched:
            raise RuntimeError(_("Internet Archive search failed."))
        matches.sort(key=lambda pair: -pair[0])
        return [match for _score, match in matches]

    def _keep(self, query: RecordQuery, parsed: dict[str, Any]) -> Any:
        """Return the best match in an item if it is good enough, else None."""
        from gramps.gen.gwizard.gwizardiamatch import best_match

        best = best_match(query, parsed)
        if best.candidate is None:
            return None
        if best.candidate.surname_only and not self.include_surname_only:
            return None
        if best.score < self.min_score:
            return None
        return best

    @staticmethod
    def _label(parsed: dict[str, Any], best: Any) -> str:
        """Return the scan's label: the title, then the passage that matched."""
        title = str(parsed.get("title") or parsed.get("identifier") or "")
        if len(title) > 70:
            title = title[:67] + "..."
        snippet = getattr(best.candidate, "snippet", "")
        if not snippet:
            return title
        if len(snippet) > LABEL_SNIPPET:
            snippet = snippet[: LABEL_SNIPPET - 3] + "..."
        return f"{title} — {snippet}"

    def _match(
        self, parsed: dict[str, Any], best: Any, hit: dict[str, Any]
    ) -> tuple[float, SourceMatch]:
        """Return (score, SourceMatch) for a kept item."""
        from gramps.gen.gwizard.gwizardiamatch import record_candidate
        from gramps.gen.gwizard.gwizardiamerge import image_data

        rec_id = str(parsed.get("identifier") or "")
        return best.score, SourceMatch(
            key=rec_id,
            label=self._label(parsed, best),
            candidate=record_candidate(best.candidate),
            url=parsed.get("web_url") or (IA_URL % rec_id),
            data={"hit": hit, **image_data(parsed)},
        )

    def _ask_fulltext(self, search: Any, text: str) -> Any:
        """
        Run one full-text query, asking a second time when Internet Archive
        does not answer.

        :raises IaTemporaryError: When there is still no answer.
        :raises RecordSourceUnavailable: When it has not answered for
            max_unanswered people in a row.
        """
        from gramps.gen.gwizard.gwizardiamerge import IaTemporaryError

        for attempt in (1, 2):
            try:
                hits = search(text, rows=self.search_limit, raise_temporary=True)
            except IaTemporaryError as err:
                if err.paused:
                    raise
                if attempt == 1:
                    time.sleep(self.retry_pause)
                    continue
                self._unanswered += 1
                if self._unanswered >= self.max_unanswered:
                    self._unanswered = 0
                    raise RecordSourceUnavailable(str(err)) from err
                raise
            self._unanswered = 0
            return hits
        return None

    def _search_fulltext(
        self, client: Any, query: RecordQuery, queries: list[str]
    ) -> tuple[list[tuple[float, SourceMatch]], bool]:
        """
        Run full-text queries until one finds a match. Return the matches
        and whether any query got an answer from Internet Archive. A query
        that gets no answer raises (see _ask_fulltext): going on without it
        could report no matches for a person who has some.
        """
        from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface

        search = getattr(client, "search_fulltext", None)
        if search is None:
            return [], False
        matches: list[tuple[float, SourceMatch]] = []
        seen: set[str] = set()
        searched = False
        for text in queries:
            hits = self._ask_fulltext(search, text)
            if not isinstance(hits, list):
                continue
            searched = True
            for hit in hits:
                parsed = IaCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("identifier") or "")
                if not rec_id or rec_id in seen:
                    continue
                seen.add(rec_id)
                best = self._keep(query, parsed)
                if best is not None:
                    matches.append(self._match(parsed, best, hit))
            if matches:
                break
        return matches, searched

    def _search_catalog(
        self, client: Any, query: RecordQuery, ind: dict[str, Any]
    ) -> tuple[list[tuple[float, SourceMatch]], bool]:
        """Search item titles and descriptions (the fallback search)."""
        from gramps.gen.gwizard.gwizardiamerge import IaCatalogInterface

        matches: list[tuple[float, SourceMatch]] = []
        seen: set[str] = set()
        searched = False
        for q_params in self.queries_for(ind):
            resp = client.search_records(
                query=q_params["query"],
                collection=" OR ".join(CATALOG_COLLECTIONS),
                mediatype=q_params.get("mediatype", "texts"),
                start_year=q_params.get("start_year", ""),
                end_year=q_params.get("end_year", ""),
                rows=self.search_limit,
            )
            if resp is None:
                continue
            searched = True
            for hit in client.extract_hits(resp):
                parsed = IaCatalogInterface.parse_record(hit)
                rec_id = str(parsed.get("identifier") or "")
                if not rec_id or rec_id in seen:
                    continue
                seen.add(rec_id)
                title = str(parsed.get("title") or "")
                desc = " ".join(parsed.get("description") or [])
                if not is_valid_ia_hit(title, ind, desc):
                    continue
                best = self._keep(query, parsed)
                if best is not None:
                    matches.append(self._match(parsed, best, hit))
            if matches:
                break
        return matches, searched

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
                _("GWizard Internet Archive Merge"),
                _("Saved result has no record details; please scan again."),
                parent=parent,
            )
            return False
        from gramps.gui.gwizard.gwizardialauncher import open_ia_record

        return open_ia_record(
            uistate,
            dbstate,
            person_handle,
            hit,
            parent=parent,
            client=self.client(),
            candidate=match.candidate,
        )

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open Internet Archive search dialog targeted at this person."""
        from gramps.gui.gwizard.gwizardialauncher import IaSearchDialog

        dialog = IaSearchDialog(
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
    """Register Internet Archive record source for Multi-Archive Record Scan."""
    return [IaSource()]
