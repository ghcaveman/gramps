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
Query builder and validation utilities for Digital Public Library of America
(DPLA) searches.

One search covers every way the person's name is likely written: quoted
phrases joined by OR ("John Smith" OR "Smith, John" OR "John Q Smith" ...),
limited to the years the person could appear in a record. People DPLA is
unlikely to hold records for are not searched: those with no dates, those
born after LATEST_BIRTH_YEAR who have no death date, and those whose places
are all outside the U.S.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizarddplamatch import (
    STATE_LOOKUP,
    US_STATES,
    QueryNames,
    dominant_us_state,
    dpla_name_query,
    extract_us_states,
    find_name_mentions,
    is_common_surname,
    is_foreign_only,
    query_names,
    search_window,
)

__all__ = [
    "LATEST_BIRTH_YEAR",
    "STATE_AUTO",
    "STATE_NEVER",
    "STATE_ONLY",
    "STATE_LOOKUP",
    "US_STATES",
    "build_dpla_queries",
    "build_primary_dpla_query",
    "ind_to_record_query",
    "is_valid_dpla_hit",
    "queries_for_record_query",
    "search_window",
]

# DPLA holds little from after the mid 20th century, and people born since
# are often living: those born later are only searched with a death date.
LATEST_BIRTH_YEAR = 1950
# People who died younger than this are not searched: DPLA holds almost
# nothing naming young children.
CHILD_DEATH_AGE = 10


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str]
) -> tuple[list[str], list[str]]:
    """
    Return cleaned given names and surnames from GEDCOM style names
    ('John Q. "Jack" /Smith/'): the first given name comes first, then
    the given names in full, the first name with a middle initial, and
    nicknames last.
    """
    given_names: list[str] = []
    surnames: list[str] = []

    def add_given(val: str) -> None:
        """
        Add a given name unless it is a placeholder or already listed.
        """
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in given_names
        ):
            given_names.append(cleaned)

    def add_surname(val: str) -> None:
        """
        Add a surname unless it is unknown or already listed.
        """
        cleaned = re.sub(r"\(.*?\)|\?", "", val).strip(" .,")
        if cleaned and cleaned.lower() != "unknown" and cleaned not in surnames:
            surnames.append(cleaned)

    nicknames: list[str] = []
    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match:
            add_surname(s_match.group(1))

        given_part = raw.split("/")[0].strip()
        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', given_part):
            nick = (n1 or n2).strip()
            if len(nick) > 1:
                nicknames.append(nick)

        clean_given = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part).strip()
        clean_given = re.sub(r"\s+", " ", clean_given)
        tokens = [t.strip(".") for t in clean_given.split() if t.strip(".")]
        if tokens:
            add_given(tokens[0])
        if len(tokens) >= 2:
            add_given(" ".join(tokens))
            add_given(f"{tokens[0]} {tokens[1][0]}")

    for nick in nicknames:
        add_given(nick)
    for ms in sorted(married_surnames):
        add_surname(ms)

    return given_names, surnames


def _extract_us_states(places: list[str]) -> list[str]:
    """Map place strings to state names, the most often named first."""
    return extract_us_states(places)


def ind_to_record_query(ind: dict[str, Any]) -> RecordQuery:
    """Return the RecordQuery for a query builder person dictionary."""
    raw_names = list(ind.get("names") or [])
    given = middle = ""
    surnames: list[str] = []
    if raw_names:
        given_part = raw_names[0].split("/")[0].strip()
        words = given_part.split()
        given = words[0] if words else ""
        middle = " ".join(words[1:])
    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match and s_match.group(1).strip() not in surnames:
            surnames.append(s_match.group(1).strip())
    for married in sorted(ind.get("married_surnames") or set()):
        if married not in surnames:
            surnames.append(married)
    gender = {"M": "male", "F": "female"}.get(str(ind.get("sex") or ""), "")
    return RecordQuery(
        given=given,
        middle=middle,
        surnames=surnames,
        birth_year=ind.get("birth_year"),
        death_year=ind.get("death_year"),
        gender=gender,
        places=list(ind.get("places") or []),
        tags=set(ind.get("tags") or set()),
        estimated_birth_year=ind.get("estimated_birth_year"),
    )


def skip_reason(query: RecordQuery) -> str:
    """
    Return why DPLA is not worth searching for the person, or "" to search:
    "name" (no given name and surname), "dates" (no dates to limit the
    search), "recent" (born after LATEST_BIRTH_YEAR, no death date) or
    "foreign" (every known place is outside the U.S.).
    """
    names = query_names(query)
    if not names.given or not names.surnames:
        return "name"
    if search_window(query) is None:
        return "dates"
    born = query.birth_year or query.estimated_birth_year
    if born and born > LATEST_BIRTH_YEAR and not query.death_year:
        return "recent"
    if (
        query.birth_year
        and query.death_year
        and query.death_year - query.birth_year < CHILD_DEATH_AGE
    ):
        return "child"
    if is_foreign_only(list(query.places or [])):
        return "foreign"
    return ""


# How a search uses the person's state (see queries_for_record_query).
STATE_AUTO = "auto"
STATE_NEVER = "never"
STATE_ONLY = "only"


def queries_for_record_query(
    query: RecordQuery, state_mode: str = STATE_AUTO
) -> list[dict[str, Any]]:
    """
    Return the DPLA searches for a person, best first: one search for all
    the ways the name is written. ``state_mode`` says how the person's
    state is used:

    * STATE_AUTO: kept to the state when the surname is common and one
      state holds most of their places, then the same search without it
    * STATE_NEVER: never kept to a state
    * STATE_ONLY: only kept to the state their places name most often; no
      search when they have no U.S. state
    """
    if skip_reason(query):
        return []
    places = list(query.places or [])
    states = extract_us_states(places)
    if state_mode == STATE_ONLY and not states:
        return []
    names = query_names(query)
    text = dpla_name_query(names)
    window = search_window(query)
    if not text or window is None:
        return []
    start, end = window
    base: dict[str, Any] = {
        "query": text,
        "rows": 20,
        "start_year": str(start),
        "end_year": str(end),
    }
    if state_mode == STATE_ONLY:
        return [dict(base, state=states[0])]
    if state_mode == STATE_NEVER:
        return [base]
    queries: list[dict[str, Any]] = []
    state = dominant_us_state(places)
    if state and any(is_common_surname(s) for s in names.surnames):
        queries.append(dict(base, state=state))
    queries.append(base)
    return queries


def build_dpla_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered list of DPLA query parameter dictionaries for an individual."""
    return queries_for_record_query(ind_to_record_query(ind))


def build_primary_dpla_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for an individual."""
    queries = build_dpla_queries(ind)
    return queries[0] if queries else None


def _names_for(ind: dict[str, Any]) -> QueryNames:
    """Return the cleaned names of a query builder person dictionary."""
    return query_names(ind_to_record_query(ind))


def is_valid_dpla_hit(
    title: str,
    ind: dict[str, Any],
    snippet: str = "",
) -> bool:
    """
    Return True when the title or snippet names the person: the given name
    (or a nickname) beside the surname, not the surname alone.
    """
    names = _names_for(ind)
    return any(find_name_mentions(text, names) for text in (title, snippet) if text)
