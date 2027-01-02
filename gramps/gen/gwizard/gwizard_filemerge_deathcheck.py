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
Spotting an incoming death that is really that of a relative.

A death certificate names the parents and the husband or wife. When such a
record is attached to one of them, Ancestry gives them a death as well, with
a place but no date. The date is what gives it away: a record of someone's
own death has one.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
from typing import Any, Iterator, NamedTuple

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Person
from gramps.gen.types import CitationHandle
from .gwizard_base import (
    read_record,
    safe_get_event,
    safe_get_family,
    safe_get_person,
    vital_event_ref,
)
from .gwizard_filemerge_sources import page_key


# ------------------------------------------------------------
#
# DoubtfulDeath
#
# ------------------------------------------------------------
class DoubtfulDeath(NamedTuple):
    """An undated death that rests on a record which may be of someone else."""

    citations: frozenset[CitationHandle]
    # The child, husband or wife whose dated death cites the same record.
    relative: Person | None
    date: Any  # of that relative's death


def _death(db: Any, person: Any) -> Any:
    """Return the person's death event, or None."""
    ref = vital_event_ref(db, person, "death")
    return safe_get_event(db, ref.ref) if ref else None


def _relatives(db: Any, person: Any) -> Iterator[Person]:
    """Yield the children, husbands and wives of a person."""
    for family_handle in person.get_family_handle_list():
        family = safe_get_family(db, family_handle)
        if family is None:
            continue
        handles = [ref.ref for ref in family.get_child_ref_list()]
        handles += [family.get_father_handle(), family.get_mother_handle()]
        for handle in handles:
            if handle and handle != person.handle:
                relative = safe_get_person(db, handle)
                if relative is not None:
                    yield relative


def _same_citation(db: Any, first: CitationHandle, second: CitationHandle) -> bool:
    """
    Return True when two citations of one file are of the same record: the
    same page of the same source, with a picture in common if both have any.
    A page alone can cover a whole box of certificates.
    """
    if first == second:
        return True
    one, two = [
        read_record(db, handle, "get_citation_from_handle")
        for handle in (first, second)
    ]
    if one.get_reference_handle() != two.get_reference_handle():
        return False
    if page_key(one.get_page()) != page_key(two.get_page()):
        return False
    pictures = [
        {
            read_record(db, ref.ref, "get_media_from_handle").get_path()
            for ref in citation.get_media_list()
        }
        for citation in (one, two)
    ]
    return not all(pictures) or bool(pictures[0] & pictures[1])


def doubtful_death(db: Any, person: Any) -> DoubtfulDeath | None:
    """
    Return why a person's death may be someone else's, or None when it has a
    date, or no record that could be of someone else.
    """
    death = _death(db, person)
    if death is None or not death.get_date_object().is_empty():
        return None
    citations = death.get_citation_list()
    if not citations:
        return None
    for relative in _relatives(db, person):
        other = _death(db, relative)
        if other is None or other.get_date_object().is_empty():
            continue
        if any(
            _same_citation(db, mine, theirs)
            for mine in citations
            for theirs in other.get_citation_list()
        ):
            return DoubtfulDeath(
                frozenset(citations), relative, other.get_date_object()
            )
    return DoubtfulDeath(frozenset(citations), None, None)


def cites_doubtful_record(db: Any, doubt: DoubtfulDeath | None, obj: Any) -> bool:
    """Return True when an object cites the record of a doubtful death."""
    return doubt is not None and any(
        _same_citation(db, mine, theirs)
        for mine in obj.get_citation_list()
        for theirs in doubt.citations
    )
