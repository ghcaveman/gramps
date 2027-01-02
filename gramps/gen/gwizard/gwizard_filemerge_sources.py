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
Telling which incoming citations a tree object already has.

The same record is often cited under slightly different source names: the
tree's "1870 United States Federal Census" names Ancestry.com as its author
while RootsMagic's names none, and Ancestry renamed "Pennsylvania, Civil War
Muster Rolls" to "Pennsylvania, U.S., Civil War Muster Rolls". Comparing
sources field by field takes these for new ones. Here two citations of the
same person, name or event are of the same record when they give the same page
of a source of the same name, or the same long reference as their page and
source names that are much alike.

This holds only between citations of one object. Two people's citations can
well share a page, so nothing here looks beyond the object given.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.types import CitationHandle
from .gwizard_base import (
    normalize_source_text,
    read_record,
    safe_get_source,
    source_signature,
)
from .gwizard_filemerge_media import same_media

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------
# Words a site adds to, or drops from, the name of the same collection.
_FILLER_RE = re.compile(r"\bu\.\s?s\.(?:\s?a\.)?|\busa\b|\bancestry\.com\b|[™®©]")
_WORD_RE = re.compile(r"\w+")

# A page at least this long, with a number in it, is a full reference to one
# record ("Year: 1870; Census Place: ...; Page: 232A"), whatever its source
# is called. "Page 4" is not.
_FULL_REFERENCE = 40

# Some programs cut a page off at a set length, in the middle of a word. Two
# pages this long that start alike are then the same one.
_CUT_REFERENCE = 200


def _words(text: str) -> str:
    """Return the words of a text, without punctuation."""
    return " ".join(_WORD_RE.findall(text))


def title_key(title: str | None) -> str:
    """Return a source title in the form names of one collection share."""
    # Before normalizing, which would turn a trade mark sign into letters.
    text = _FILLER_RE.sub(" ", (title or "").casefold())
    return _words(normalize_source_text(text))


def page_key(page: str | None) -> str:
    """Return a citation's page in the form two copies of it share."""
    return _words(normalize_source_text(page))


def _alike(first: str, second: str) -> bool:
    """Return True when two title keys share half the words of the shorter."""
    one, two = set(first.split()), set(second.split())
    return 2 * len(one & two) >= min(len(one), len(two)) > 0


def _full_reference(page: str) -> bool:
    """Return whether a page key says by itself which record it is."""
    return len(page) >= _FULL_REFERENCE and any(map(str.isdigit, page))


def _same_reference(tree_page: str, page: str) -> bool:
    """
    Return True when the tree's page key is the incoming one, or that and
    more, and is a full reference.
    """
    if not _full_reference(page):
        return False
    if (tree_page + " ").startswith(page + " "):
        return True
    return min(len(tree_page), len(page)) >= _CUT_REFERENCE and (
        tree_page.startswith(page) or page.startswith(tree_page)
    )


def _note_texts(db: Any, obj: Any) -> set[str]:
    """Return the text of each note of an object."""
    notes = [
        read_record(db, handle, "get_note_from_handle")
        for handle in obj.get_note_list()
    ]
    return {normalize_source_text(note.get()) for note in notes if note is not None}


def _has_new_media(tree_db: Any, tree_obj: Any, s_db: Any, s_obj: Any) -> bool:
    """Return True when the incoming object has a picture the tree's lacks."""
    old = [
        read_record(tree_db, r.ref, "get_media_from_handle")
        for r in tree_obj.get_media_list()
    ]
    return any(
        not any(
            same_media(
                read_record(s_db, ref.ref, "get_media_from_handle"),
                s_db,
                media,
                tree_db,
            )
            for media in old
        )
        for ref in s_obj.get_media_list()
    )


def _same_page(tree_db: Any, tree_citation: Any, s_db: Any, s_citation: Any) -> bool:
    """
    Return True when two citations name the same page of the same source, or
    the same source and both no page.
    """
    page = page_key(s_citation.get_page())
    tree_page = page_key(tree_citation.get_page())
    tree_title, title = [
        title_key(source.get_title()) if source is not None else ""
        for source in (
            safe_get_source(tree_db, tree_citation.get_reference_handle()),
            safe_get_source(s_db, s_citation.get_reference_handle()),
        )
    ]
    if _same_reference(tree_page, page):
        return _alike(tree_title, title)
    return page == tree_page and bool(title) and title == tree_title


def same_record(tree_db: Any, tree_citation: Any, s_db: Any, s_citation: Any) -> bool:
    """
    Return True when two citations of one object are of the same record and
    the incoming one has no note the tree's lacks.

    Without a page only the name of the source says so, which is too little
    to hand the tree's citation a picture: then it must have it already.
    """
    if not _same_page(tree_db, tree_citation, s_db, s_citation):
        return False
    page = page_key(s_citation.get_page())
    if not page and _has_new_media(tree_db, tree_citation, s_db, s_citation):
        return False
    return _note_texts(s_db, s_citation) <= _note_texts(tree_db, tree_citation)


def share_a_record(tree_db: Any, tree_obj: Any, s_db: Any, s_obj: Any) -> bool:
    """
    Return True when two objects cite the same page of the same source,
    whatever notes and pictures their citations have. Citations without a
    page do not count: a source can name a person's every event.
    """
    try:
        tree_citations = [
            read_record(tree_db, handle, "get_citation_from_handle")
            for handle in tree_obj.get_citation_list()
        ]
        for handle in s_obj.get_citation_list():
            citation = read_record(s_db, handle, "get_citation_from_handle")
            if page_key(citation.get_page()) and any(
                _same_page(tree_db, tree_citation, s_db, citation)
                for tree_citation in tree_citations
            ):
                return True
    except Exception:
        LOG.debug("Could not compare the records of two objects", exc_info=True)
    return False


def find_same_record(
    tree_db: Any, tree_handles: list[CitationHandle], s_db: Any, s_citation: Any
) -> CitationHandle | None:
    """Return which of an object's tree citations is of the incoming record."""
    for handle in tree_handles:
        try:
            if same_record(
                tree_db,
                read_record(tree_db, handle, "get_citation_from_handle"),
                s_db,
                s_citation,
            ):
                return handle
        except Exception:
            LOG.debug("Could not compare two citations", exc_info=True)
    return None


def _signature(db: Any, citation: Any) -> tuple[Any, ...]:
    """Return the source and page of a citation."""
    source_handle = citation.get_reference_handle()
    source = safe_get_source(db, source_handle)
    signature = source_signature(source) if source is not None else None
    return (signature or source_handle, normalize_source_text(citation.get_page()))


def new_citations(
    tree_db: Any, tree_obj: Any, s_db: Any, s_obj: Any
) -> list[CitationHandle]:
    """
    Return the incoming object's citations that the tree's object lacks,
    each record once.
    """
    tree_handles = list(tree_obj.get_citation_list())
    known = {
        _signature(tree_db, read_record(tree_db, handle, "get_citation_from_handle"))
        for handle in tree_handles
    }
    new: list[CitationHandle] = []
    for handle in s_obj.get_citation_list():
        citation = read_record(s_db, handle, "get_citation_from_handle")
        signature = _signature(s_db, citation)
        if signature in known:
            continue
        known.add(signature)
        if find_same_record(tree_db, tree_handles, s_db, citation) is None:
            if find_same_record(s_db, new, s_db, citation) is None:
                new.append(handle)
    return new
