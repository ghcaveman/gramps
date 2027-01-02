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
Completing citations of the family tree that name a source but no page.

A citation such as "1910 United States Federal Census" with an empty page
does not say which record it means. When the incoming person cites a page
of the same source for the same event, that may be the record. Only the
user can tell, so the merge offers each such pair and never fills one in
on its own.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
from typing import Any, NamedTuple

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.types import CitationHandle, EventHandle
from .gwizard_base import (
    read_record,
    normalize_source_text,
    safe_get_event,
    safe_get_source,
    source_signature,
    vital_event_ref,
)
from .gwizard_filemerge_events import (
    has_new_pictures,
    pair_events,
    person_event_handles,
)

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# A merge resolution "blankcite:<tree citation handle>" fills one in.
BLANK_CITATION_KIND = "blankcite"


# ------------------------------------------------------------
#
# BlankCitation
#
# ------------------------------------------------------------
class BlankCitation(NamedTuple):
    """A tree citation with no page and the incoming one that may complete it."""

    tree_handle: CitationHandle
    tree_event: EventHandle
    incoming_handle: CitationHandle
    incoming_event: EventHandle

    @property
    def key(self) -> str:
        """Return the merge resolution key that fills the citation in."""
        return "%s:%s" % (BLANK_CITATION_KIND, self.tree_handle)


def _same_events(
    tree_db: Any, tree_person: Any, s_db: Any, s_person: Any
) -> list[tuple[EventHandle, EventHandle]]:
    """
    Return the (incoming, tree) events that stand for each other: those the
    merge pairs, and the main birth and death, which it shows side by side
    even when their dates differ.
    """
    pairs = {
        s_handle: t_handle
        for s_handle, t_handle in pair_events(
            s_db,
            person_event_handles(s_db, s_person),
            tree_db,
            person_event_handles(tree_db, tree_person),
        )
        if s_handle and t_handle
    }
    for kind in ("birth", "death"):
        s_ref = vital_event_ref(s_db, s_person, kind)
        t_ref = vital_event_ref(tree_db, tree_person, kind)
        if s_ref and t_ref and s_ref.ref not in pairs:
            if t_ref.ref not in pairs.values():
                pairs[s_ref.ref] = t_ref.ref
    return list(pairs.items())


def _source_key(db: Any, citation: Any) -> tuple[str, str, str] | None:
    """Return the key of a citation's source, or None without a title."""
    source = safe_get_source(db, citation.get_reference_handle())
    return source_signature(source) if source is not None else None


def _best_incoming(db: Any, handles: list[CitationHandle]) -> CitationHandle | None:
    """
    Return the one citation to offer: those with a picture come first, and
    there is none when they are of different pages.
    """
    pictured = [
        handle
        for handle in handles
        if read_record(db, handle, "get_citation_from_handle").get_media_list()
    ]
    wanted = pictured or handles
    pages = {
        normalize_source_text(
            read_record(db, handle, "get_citation_from_handle").get_page()
        )
        for handle in wanted
    }
    return wanted[0] if len(pages) == 1 else None


def blank_citations(
    tree_db: Any, tree_person: Any, s_db: Any, s_person: Any
) -> list[BlankCitation]:
    """
    Return the tree person's citations with no page that an incoming one
    may complete: it cites the same source for the same event.

    A citation or event that anything else in the tree uses is left out,
    since filling it in would change that too. So is a citation with a
    picture of its own that is not the incoming one's.
    """
    found: list[BlankCitation] = []
    if not tree_person.handle:
        return found
    for s_event_handle, t_event_handle in _same_events(
        tree_db, tree_person, s_db, s_person
    ):
        s_event = safe_get_event(s_db, s_event_handle)
        t_event = safe_get_event(tree_db, t_event_handle)
        if s_event is None or t_event is None:
            continue
        users = {
            handle for _cls, handle in tree_db.find_backlink_handles(t_event_handle)
        }
        if users != {tree_person.handle}:
            continue
        incoming: dict[tuple[str, str, str], list[CitationHandle]] = {}
        for handle in s_event.get_citation_list():
            citation = read_record(s_db, handle, "get_citation_from_handle")
            key = _source_key(s_db, citation)
            if key is not None and normalize_source_text(citation.get_page()):
                incoming.setdefault(key, []).append(handle)
        for handle in t_event.get_citation_list() if incoming else []:
            citation = read_record(tree_db, handle, "get_citation_from_handle")
            if normalize_source_text(citation.get_page()):
                continue
            key = _source_key(tree_db, citation)
            # Each incoming citation completes one of the tree's at most.
            best = _best_incoming(s_db, incoming.pop(key, [])) if key else None
            if best is None:
                continue
            users = {user for _cls, user in tree_db.find_backlink_handles(handle)}
            if users != {t_event_handle}:
                continue
            if citation.get_media_list() and has_new_pictures(
                tree_db,
                citation,
                s_db,
                read_record(s_db, best, "get_citation_from_handle"),
                own_only=True,
            ):
                continue
            found.append(BlankCitation(handle, t_event_handle, best, s_event_handle))
    return found
