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
Candidate matching for the GWizard File Merge compare window.

The compare window lists, for the selected incoming person, every person
in the tree that is a similar match, closest first, instead of the whole
tree. This module holds the matching settings and the ranking, kept free of
GTK so it can be tested on its own.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import itertools
from dataclasses import dataclass
from typing import Any, Callable, Iterable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Person
from gramps.gen.gwizard.gwizard_base import (
    SAME_ID_SCORE,
    CandidateMatcher,
    PersonProfile,
    first_names,
    safe_get_person,
    sound_key,
)
from gramps.gen.gwizard.gwizard_filemerge_family import (
    FamilyNames,
    Relative,
    family_score,
    read_family,
    read_relative,
)

# The highest score CandidateMatcher.score_profiles can give: given name
# (1.0) + surname (1.0) + exact birth date (1.0). Scores are shown and
# compared as a percentage of this; the same Ancestry ID scores more
# (SAME_ID_SCORE) and shows as 100%.
MAX_SCORE = 3.0

# Where candidates are looked for (MatchSettings.scope).
SCOPE_SURNAME = "surname"
SCOPE_SURNAME_INITIAL = "surname_initial"
SCOPE_ALL = "all"
SCOPES = (SCOPE_SURNAME, SCOPE_SURNAME_INITIAL, SCOPE_ALL)


# ------------------------------------------------------------
#
# MatchSettings
#
# ------------------------------------------------------------
@dataclass
class MatchSettings:
    """
    The tolerances the compare window matches people with.

    :ivar min_percent: Lowest match, as a percentage of MAX_SCORE, for a
        tree person to be listed as a candidate.
    :ivar use_birth_window: Leave out candidates whose birth year is further
        than ``birth_window`` years from the incoming person's. People
        without a known birth year are never left out by this.
    :ivar birth_window: Allowed birth-year difference, in years.
    :ivar scope: Which tree people are considered at all: SCOPE_SURNAME
        (similar-sounding surname), SCOPE_SURNAME_INITIAL (similar-sounding
        surname and the same first initial, as the standard compare window
        does) or SCOPE_ALL (everyone; slow on large trees).
    :ivar max_shown: Most candidates listed per incoming person.
    :ivar one_to_one: Pair each tree person with at most one incoming
        person when choosing the automatic matches.
    """

    min_percent: int = 25
    use_birth_window: bool = True
    birth_window: int = 10
    scope: str = SCOPE_SURNAME
    max_shown: int = 25
    one_to_one: bool = True

    @property
    def min_score(self) -> float:
        """The lowest listed score, on CandidateMatcher's scale."""
        return max(0, min(100, int(self.min_percent))) / 100.0 * MAX_SCORE


def score_percent(score: float) -> int:
    """Return a score as a whole percentage of MAX_SCORE (0 to 100)."""
    return max(0, min(100, int(round(score / MAX_SCORE * 100))))


# The sound of a surname and a first initial.
MatchKey = tuple[str, str]


def match_key(person: Person) -> MatchKey:
    """
    Return the (sound_key of first surname, first initial) key of a person's
    primary name.
    """
    name = person.get_primary_name()
    surname = ""
    if name.surname_list:
        surname = name.surname_list[0].surname or ""
    initial = (name.first_name or " ").strip()[:1].lower()
    return (sound_key(surname), initial)


def match_keys(person: Person, married: Iterable[str] = ()) -> frozenset[MatchKey]:
    """
    Return every key a person may be looked for under: of each surname they
    have in any of their names, and the ``married`` ones, with each initial.
    """
    primary = match_key(person)
    surnames = {primary[0]}
    for name in [person.get_primary_name()] + list(person.get_alternate_names()):
        surnames.update(sound_key(one.surname or "") for one in name.surname_list)
    surnames.update(sound_key(surname) for surname in married)
    if primary[0]:
        surnames.discard("")
    initials = {primary[1]} | {name[0] for name in first_names(person)}
    return frozenset((surname, initial) for surname in surnames for initial in initials)


def _birth_year(profile: PersonProfile) -> int:
    """Return the profile's birth year, or 0 when it is not known."""
    if not profile.birth:
        return 0
    try:
        return int(profile.birth[0] or 0)
    except (TypeError, ValueError):
        return 0


def rank_candidates(
    source: PersonProfile,
    pool: Iterable[Any],
    profiles: dict[Any, PersonProfile],
    settings: MatchSettings,
    rejected: Iterable[Any] = (),
    score_fn: Callable[[PersonProfile, PersonProfile], float] | None = None,
    family_fn: Callable[[Any], float] | None = None,
) -> list[tuple[float, Any]]:
    """
    Rank the tree people in ``pool`` as matches for one incoming person.

    :param source: Profile of the incoming person.
    :param pool: Handles of the tree people to consider.
    :param profiles: Profile of each tree person, by handle.
    :param settings: The tolerances to apply.
    :param rejected: Handles the user said are not this person.
    :param score_fn: Scoring function (CandidateMatcher.score_profiles).
    :param family_fn: Returns what the family of a tree person, by handle, adds
        to the score or takes away.
    :returns: ``(score, handle)`` pairs, best first, at most
        ``settings.max_shown`` of them.
    """
    if score_fn is None:
        score_fn = CandidateMatcher.score_profiles
    rejected = set(rejected)
    min_score = settings.min_score
    source_year = _birth_year(source)
    seen: set[Any] = set()
    ranked: list[tuple[float, Any]] = []
    for handle in pool:
        if handle in seen or handle in rejected:
            continue
        seen.add(handle)
        target = profiles.get(handle)
        if target is None:
            continue
        same_id = bool(source.ancestry & target.ancestry)
        if settings.use_birth_window and source_year and not same_id:
            target_year = _birth_year(target)
            if target_year and abs(source_year - target_year) > max(
                0, int(settings.birth_window)
            ):
                continue
        score = SAME_ID_SCORE if same_id else score_fn(source, target)
        # A negative score means they cannot be one person: the genders
        # disagree, or one was born after the other had died.
        if score < 0:
            continue
        if family_fn is not None and not same_id:
            score = max(0.0, score + family_fn(handle))
        if score < min_score:
            continue
        # With a 0% minimum a zero score still lists; otherwise it must
        # show at least some agreement.
        if score == 0 and min_score > 0:
            continue
        ranked.append((score, handle))
    ranked.sort(key=lambda item: (-item[0], str(item[1])))
    return ranked[: max(1, int(settings.max_shown))]


def pair_greedy(
    ranked: dict[Any, list[tuple[float, Any]]],
    order: Iterable[Any],
    one_to_one: bool = True,
    fixed: dict[Any, Any] | None = None,
) -> tuple[dict[Any, Any], dict[Any, Any]]:
    """
    Choose the automatic match of every incoming person.

    All candidate pairs are taken best score first. With ``one_to_one`` a
    tree person already claimed by a better-scoring incoming person is
    skipped, so the incoming person falls back to its next candidate
    rather than being left unmatched.

    :param ranked: Ranked candidates of each incoming person (see
        rank_candidates).
    :param order: Every incoming person's handle, in display order; ties
        go to the one earlier in this order.
    :param one_to_one: Pair each tree person at most once.
    :param fixed: Matches already decided (incoming handle -> tree handle, or
        None for nobody), kept whatever the scores say.
    :returns: ``(pair_map, pair_map_rev)``: incoming handle -> tree handle
        (None when unmatched), and tree handle -> incoming handle.
    """
    order = list(order)
    position = {handle: index for index, handle in enumerate(order)}
    pairs = [
        (score, source, target)
        for source, candidates in ranked.items()
        for score, target in candidates
    ]
    pairs.sort(key=lambda item: (-item[0], position.get(item[1], len(order))))
    pair_map: dict[Any, Any] = {}
    pair_map_rev: dict[Any, Any] = {}
    for source, target in (fixed or {}).items():
        if target is not None:
            if one_to_one and target in pair_map_rev:
                continue
            pair_map_rev.setdefault(target, source)
        pair_map[source] = target
    for _score, source, target in pairs:
        if source in pair_map:
            continue
        if one_to_one and target in pair_map_rev:
            continue
        pair_map[source] = target
        pair_map_rev.setdefault(target, source)
    for handle in order:
        pair_map.setdefault(handle, None)
    return pair_map, pair_map_rev


# ------------------------------------------------------------
#
# FileMergeCandidateFinder
#
# ------------------------------------------------------------
class FileMergeCandidateFinder:
    """
    Index the tree's people once and rank candidates for incoming people.
    """

    def __init__(self, matcher: CandidateMatcher, settings: MatchSettings) -> None:
        """Set up the finder; the lookup tables are filled by indexing."""
        self.matcher = matcher
        self.settings = settings
        self.profiles: dict[Any, PersonProfile] = {}
        self.by_key: dict[tuple[str, str], list[Any]] = {}
        self.by_surname: dict[str, list[Any]] = {}
        self.by_ancestry: dict[str, list[Any]] = {}
        # The keys each tree person is indexed under (see match_keys).
        self.keys: dict[Any, frozenset[MatchKey]] = {}
        # Close relatives, read when they are first asked for.
        self._families: dict[Any, FamilyNames] = {}
        self._relatives: dict[Any, Relative | None] = {}
        self._source_keys: dict[Any, frozenset[MatchKey]] = {}
        self._source_families: dict[Any, FamilyNames] = {}
        self._source_relatives: dict[Any, Relative | None] = {}

    @staticmethod
    def _read_family(
        db: Any, person: Person, known: dict[Any, Relative | None]
    ) -> FamilyNames:
        """Read a person's relatives, each of them once."""

        def relative(handle: Any) -> Relative | None:
            """Return a relative, from ``known`` when read before."""
            if handle not in known:
                known[handle] = read_relative(db, handle)
            return known[handle]

        return read_family(db, person, relative)

    def family(self, handle: Any) -> FamilyNames:
        """Return the close relatives of a tree person."""
        if handle not in self._families:
            person = safe_get_person(self.matcher.db, handle)
            self._families[handle] = (
                self._read_family(self.matcher.db, person, self._relatives)
                if person is not None
                else FamilyNames()
            )
        return self._families[handle]

    def add_target(self, handle: Any, person: Person, db: Any) -> None:
        """Index one tree person."""
        family = self._read_family(db, person, self._relatives)
        self._families[handle] = family
        keys = match_keys(person, family.married_surnames(person.get_gender()))
        self.keys[handle] = keys
        for key in keys:
            self.by_key.setdefault(key, []).append(handle)
        for surname in {key[0] for key in keys}:
            self.by_surname.setdefault(surname, []).append(handle)
        profile = self.matcher.profile(person, db)
        self.profiles[handle] = profile
        for ancestry_id in profile.ancestry:
            self.by_ancestry.setdefault(ancestry_id, []).append(handle)

    def update_targets(
        self, changed: Iterable[Any], db: Any
    ) -> tuple[set[Any], set[MatchKey]]:
        """
        Index tree people again after they, or someone in their families,
        changed; those who are gone are dropped.

        :returns: The people for whom something that matching looks at has
            changed, and the keys they were and are found under.
        """
        changed = set(changed)
        # Before anyone's family is read again.
        for handle in changed:
            self._relatives.pop(handle, None)
        moved: set[Any] = set()
        found: set[MatchKey] = set()
        for handle in changed:
            before = (
                self.keys.get(handle),
                self.profiles.get(handle),
                self._families.get(handle),
            )
            self._drop_target(handle)
            person = safe_get_person(db, handle)
            if person is not None:
                self.add_target(handle, person, db)
            after = (
                self.keys.get(handle),
                self.profiles.get(handle),
                self._families.get(handle),
            )
            if before != after:
                moved.add(handle)
                found |= (before[0] or frozenset()) | (after[0] or frozenset())
        return moved, found

    def _drop_target(self, handle: Any) -> None:
        """Take a tree person out of the index."""
        keys = self.keys.pop(handle, None)
        profile = self.profiles.pop(handle, None)
        self._families.pop(handle, None)
        if keys is None or profile is None:
            return
        for key in keys:
            self.by_key[key].remove(handle)
            if not self.by_key[key]:
                del self.by_key[key]
        for surname in {key[0] for key in keys}:
            self.by_surname[surname].remove(handle)
        for ancestry_id in profile.ancestry:
            self.by_ancestry[ancestry_id].remove(handle)

    def pool(self, keys: Iterable[MatchKey]) -> Iterable[Any]:
        """Return the tree people the current scope considers for ``keys``."""
        scope = self.settings.scope
        if scope == SCOPE_ALL:
            return self.profiles.keys()
        keys = set(keys)
        if scope == SCOPE_SURNAME_INITIAL:
            found = [handle for key in keys for handle in self.by_key.get(key, [])]
            return found or [
                handle
                for initial in {key[1] for key in keys}
                for handle in self.by_key.get(("", initial), [])
            ]
        return [
            handle
            for surname in {key[0] for key in keys}
            for handle in self.by_surname.get(surname, [])
        ]

    def _source_info(
        self, person: Person, db: Any
    ) -> tuple[frozenset[MatchKey], FamilyNames]:
        """Return an incoming person's keys and relatives, read only once."""
        handle = person.handle
        if handle not in self._source_keys:
            family = self._read_family(db, person, self._source_relatives)
            self._source_families[handle] = family
            self._source_keys[handle] = match_keys(
                person, family.married_surnames(person.get_gender())
            )
        return self._source_keys[handle], self._source_families[handle]

    def rank(
        self,
        source: PersonProfile,
        person: Person,
        db: Any,
        rejected: Iterable[Any] = (),
        among: set[Any] | None = None,
    ) -> list[tuple[float, Any]]:
        """
        Rank the candidates of one incoming person (see rank_candidates).
        People with the same Ancestry ID are candidates in every scope.

        :param source: The incoming person's profile.
        :param db: The incoming person's database.
        :param among: Look at these tree people only.
        """
        keys, family = self._source_info(person, db)
        pool = itertools.chain(
            (
                handle
                for ancestry_id in source.ancestry
                for handle in self.by_ancestry.get(ancestry_id, [])
            ),
            self.pool(keys) if among is None else self._in_scope(keys, among),
        )
        return rank_candidates(
            source,
            pool if among is None else (one for one in pool if one in among),
            self.profiles,
            self.settings,
            rejected,
            self.matcher.score_profiles,
            lambda handle: family_score(
                source, family, self.profiles[handle], self.family(handle)
            ),
        )

    def _in_scope(self, keys: frozenset[MatchKey], handles: set[Any]) -> Iterable[Any]:
        """Return those of some tree people that pool would hold for ``keys``."""
        if self.settings.scope == SCOPE_ALL:
            return [handle for handle in handles if handle in self.profiles]
        surnames = {key[0] for key in keys}
        return [
            handle
            for handle in handles
            if handle in self.keys
            and not surnames.isdisjoint(key[0] for key in self.keys[handle])
        ]

    def score(
        self, source: PersonProfile, person: Person, db: Any, handle: Any
    ) -> float:
        """Return the match score of an incoming and a tree person."""
        target = self.profiles.get(handle)
        if target is None:
            return 0.0
        score = self.matcher.score_profiles(source, target)
        if score < 0 or source.ancestry & target.ancestry:
            return score
        _keys, family = self._source_info(person, db)
        return max(
            0.0, score + family_score(source, family, target, self.family(handle))
        )

    def rank_may_change(
        self,
        source: PersonProfile,
        person: Person,
        db: Any,
        ranked: list[tuple[float, Any]],
        moved: set[Any],
        changed_keys: set[MatchKey],
        rejected: Iterable[Any] = (),
    ) -> bool:
        """
        Return True when an incoming person's candidates have to be ranked
        again because tree people changed (see update_targets).

        :param ranked: The candidates as they were ranked before.
        """
        if self.settings.scope == SCOPE_SURNAME_INITIAL:
            keys, _family = self._source_info(person, db)
            # Who is looked at may depend on there being anyone.
            return (
                any(key in changed_keys or ("", key[1]) in changed_keys for key in keys)
                or any(handle in moved for _score, handle in ranked)
                or bool(source.ancestry)
            )
        now = self.rank(source, person, db, rejected, among=moved)
        return now != [item for item in ranked if item[1] in moved]
