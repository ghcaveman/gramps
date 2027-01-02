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
What a person's family says about a match: of two people called John Keller,
the one whose wife and children have the right names is the better match.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import functools
from typing import Any, Callable, Iterable, NamedTuple

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Person
from gramps.gen.types import PersonHandle
from .gwizard_base import (
    RELATIVE_BIRTH_YEAR_SPREAD,
    PersonProfile,
    all_surnames,
    first_names,
    given_texts_agree,
    person_birth_year,
    safe_get_family,
    safe_get_person,
    sound_key,
)

# What one point of agreement adds to a match score (a name, a surname and a
# birth date give 1.0 each), and the most the family can add or take away.
_POINT = 0.25
_MOST = 0.5

# What finding one surname as the other person's husband's adds.
_MARRIED_NAME = 0.5


# ------------------------------------------------------------
#
# Relative
#
# ------------------------------------------------------------
class Relative(NamedTuple):
    """What is compared of a relative."""

    names: tuple[str, ...]  # given names, other ones and nicknames included
    birth_year: int  # 0 when not known
    surnames: frozenset[str]


# ------------------------------------------------------------
#
# FamilyNames
#
# ------------------------------------------------------------
class FamilyNames(NamedTuple):
    """The close relatives of a person."""

    fathers: tuple[Relative, ...] = ()
    mothers: tuple[Relative, ...] = ()
    spouses: tuple[Relative, ...] = ()
    children: tuple[Relative, ...] = ()

    def married_surnames(self, gender: int) -> frozenset[str]:
        """Return the surnames someone may go by from being married."""
        if gender == Person.MALE:
            return frozenset()
        return frozenset().union(*(spouse.surnames for spouse in self.spouses))


def read_family(
    db: Any, person: Person, relative: Callable[[PersonHandle], Relative | None]
) -> FamilyNames:
    """
    Return the close relatives of a person.

    :param relative: Returns what is compared of the person with a handle.
    """

    def read(handles: Iterable[PersonHandle | None]) -> tuple[Relative, ...]:
        """Return the named relatives among these, in no order of meaning."""
        found = {handle: relative(handle) for handle in handles if handle}
        return tuple(sorted(one for one in found.values() if one and one.names))

    families = [
        safe_get_family(db, handle) for handle in person.get_parent_family_handle_list()
    ]
    parents = [family for family in families if family is not None]
    families = [safe_get_family(db, h) for h in person.get_family_handle_list()]
    own = [family for family in families if family is not None]
    return FamilyNames(
        fathers=read(family.get_father_handle() for family in parents),
        mothers=read(family.get_mother_handle() for family in parents),
        spouses=read(
            handle
            for family in own
            for handle in (family.get_father_handle(), family.get_mother_handle())
            if handle != person.handle
        ),
        children=read(ref.ref for family in own for ref in family.get_child_ref_list()),
    )


def read_relative(db: Any, handle: PersonHandle) -> Relative | None:
    """Return what is compared of a relative, or None when there is no record."""
    person = safe_get_person(db, handle)
    if person is None:
        return None
    return Relative(
        first_names(person),
        person_birth_year(db, person),
        frozenset(all_surnames(person)),
    )


@functools.lru_cache(maxsize=1 << 16)
def _same_relative(first: Relative, second: Relative) -> bool:
    """Return True when two relatives can be one person."""
    if (
        first.birth_year
        and second.birth_year
        and abs(first.birth_year - second.birth_year) > RELATIVE_BIRTH_YEAR_SPREAD
    ):
        return False
    return given_texts_agree(first.names, second.names)


def _shared(first: tuple[Relative, ...], second: tuple[Relative, ...]) -> int:
    """Return how many of the first are among the second, each used once."""
    left = list(second)
    count = 0
    for one in first:
        match = next((other for other in left if _same_relative(one, other)), None)
        if match is not None:
            left.remove(match)
            count += 1
    return count


def family_score(
    source: PersonProfile,
    source_family: FamilyNames,
    target: PersonProfile,
    target_family: FamilyNames,
) -> float:
    """
    Return what the families add to the match score of two people, or take
    away from it.

    Relatives count only when both sides have some. They never speak for two
    people with different given names: a brother has the same parents. A wife
    under her husband's surname is recognised here as well.
    """
    points = 0.0
    for s_parents, t_parents in (
        (source_family.fathers, target_family.fathers),
        (source_family.mothers, target_family.mothers),
    ):
        if s_parents and t_parents:
            points += 1.0 if _shared(s_parents, t_parents) else -1.0
    if source_family.spouses and target_family.spouses:
        # One may have married twice, so no agreement says less.
        points += 1.0 if _shared(source_family.spouses, target_family.spouses) else -0.5
    if source_family.children and target_family.children:
        shared = _shared(source_family.children, target_family.children)
        points += min(1.0, shared * 0.5) if shared else -0.5
    score = max(-_MOST, min(_MOST, points * _POINT))

    named = bool(source.names and target.names)
    same_name = named and given_texts_agree(source.names, target.names)
    if score > 0 and not same_name:
        score = 0.0
    if same_name:
        s_surnames, t_surnames = source.every_surname, target.every_surname
        if not _sound_alike(s_surnames, t_surnames) and (
            _sound_alike(s_surnames, target_family.married_surnames(target.gender))
            or _sound_alike(source_family.married_surnames(source.gender), t_surnames)
        ):
            score += _MARRIED_NAME
    return score


def _sound_alike(first: Iterable[str], second: Iterable[str]) -> bool:
    """Return True when a surname on each side is or sounds the same."""
    return not {sound_key(name) for name in first if name}.isdisjoint(
        sound_key(name) for name in second if name
    )
