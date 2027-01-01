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
Split a source that mixes kinds of record back into two.

Merging "Ohio, Marriage Records" and "Ohio, Death Records" leaves death
records under a source for marriages. The citations of the other kind can be
moved to a source of their own again. Only the user can say that a source was
merged by mistake, so this is never part of Accept all hints.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any, Iterable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbReadBase, DbTxn, DbWriteBase
from gramps.gen.lib import RepoRef, Source
from gramps.gen.types import CitationHandle, SourceHandle
from gramps.plugins.tool.gwizardcitationmediaengine import (
    citation_people,
    detect_categories,
    find_mixed_sources,
)

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext

_VITAL_WORD = re.compile(r"\b(?:birth|marriage|death)(s?)\b", re.IGNORECASE)
_VITAL_KINDS = ("birth", "marriage", "death")


# ------------------------------------------------------------
#
# Building the rows
#
# ------------------------------------------------------------
def suggest_split_title(title: str, kind: str) -> str:
    """
    Return a title for the records of another kind: "Ohio, Marriage Records"
    gives "Ohio, Death Records". The user can change it.
    """
    if kind in _VITAL_KINDS:
        new, count = _VITAL_WORD.subn(
            lambda match: kind.capitalize() + match.group(1), title, count=1
        )
        if count:
            return new
    return f"{title} ({kind})"


def _source_titled(db: DbReadBase, title: str) -> Source | None:
    """Return the first source with exactly this title, if there is one."""
    for source in db.iter_sources():
        if source.get_title().strip() == title:
            return source
    return None


def build_split_rows(db: DbReadBase) -> list[dict[str, Any]]:
    """Return each source that mixes kinds of record, with the odd citations."""
    rows = []
    for mixed in find_mixed_sources(db):
        citations = []
        for handle in mixed["citations"]:
            citation = db.get_citation_from_handle(handle)
            images = [
                db.get_media_from_handle(ref.ref) for ref in citation.get_media_list()
            ]
            citations.append(
                {
                    "handle": handle,
                    "gramps_id": citation.get_gramps_id(),
                    "page": citation.get_page(),
                    "people": "; ".join(citation_people(db, handle)),
                    "images": "; ".join(
                        media.get_description() or media.get_path() for media in images
                    ),
                }
            )
        citations.sort(key=lambda row: (row["people"], row["gramps_id"]))
        rows.append(
            {
                "source": mixed["source_handle"],
                "gramps_id": mixed["source_id"],
                "title": mixed["title"],
                "kind": mixed["kind"],
                "new_title": suggest_split_title(mixed["title"], mixed["kind"]),
                "citations": citations,
            }
        )
    return rows


# ------------------------------------------------------------
#
# Splitting
#
# ------------------------------------------------------------
def split_source(
    db: DbWriteBase,
    trans: DbTxn,
    source_handle: SourceHandle,
    citation_handles: Iterable[CitationHandle],
    title: str,
) -> int:
    """
    Move citations of a source to the source with this title, which is made
    like the old one if there is none. Return how many citations moved.
    """
    title = title.strip()
    old = db.get_source_from_handle(source_handle)
    moving = [
        citation
        for handle in citation_handles
        if (citation := db.get_citation_from_handle(handle)).get_reference_handle()
        == source_handle
    ]
    if not title or title == old.get_title().strip() or not moving:
        return 0

    new = _source_titled(db, title)
    if new is None:
        new = Source()
        new.set_title(title)
        new.set_author(old.get_author())
        new.set_publication_info(old.get_publication_info())
        new.set_privacy(old.get_privacy())
        new.set_reporef_list([RepoRef(ref) for ref in old.get_reporef_list()])
        db.add_source(new, trans)

    # A merge puts the notes of both sources together. A note that names only
    # the other kind of record goes back with its citations.
    new_kinds = set(detect_categories(title))
    old_kinds = set(detect_categories(old.get_title()))
    for handle in list(old.get_note_list()):
        named = set(detect_categories(db.get_note_from_handle(handle).get()))
        if named & new_kinds and not named & old_kinds:
            new.add_note(handle)
            old.remove_note(handle)
    db.commit_source(new, trans)
    db.commit_source(old, trans)

    for citation in moving:
        citation.set_reference_handle(new.get_handle())
        db.commit_citation(citation, trans)
    return len(moving)


def split_sources(
    db: DbWriteBase,
    choices: Iterable[tuple[SourceHandle, list[CitationHandle], str]],
) -> int:
    """Split each source in one transaction. Return how many citations moved."""
    with DbTxn(_("Split mixed sources"), db) as trans:
        return sum(split_source(db, trans, *choice) for choice in choices)


def split_source_summary(count: int) -> str:
    """Return the result line for splitting sources."""
    return ngettext(
        "Moved {number_of} citation to a source of its own.",
        "Moved {number_of} citations to a source of their own.",
        count,
    ).format(number_of=count)
