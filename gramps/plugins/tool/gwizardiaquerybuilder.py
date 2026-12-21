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
Query builder and validation utilities for Internet Archive genealogy searches.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import difflib
import re
from collections import Counter
from typing import Any

# Standard U.S. State names and abbreviations for location extraction
US_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
    "DC": "District of Columbia",
}
STATE_LOOKUP = {k.lower(): v for k, v in US_STATES.items()}
STATE_LOOKUP.update({v.lower(): v for v in US_STATES.values()})

# Place parts that name the country (skipped when looking for the state).
US_COUNTRY_NAMES = {
    "usa",
    "us",
    "u.s.a",
    "u.s",
    "united states",
    "united states of america",
    "america",
    "british colonial america",
}
# A place ending in one of these is outside the U.S.: its parts are never
# read as states (an Italian province "AL" is not Alabama).
FOREIGN_COUNTRY_NAMES = {
    "austria",
    "belgium",
    "canada",
    "denmark",
    "england",
    "france",
    "germany",
    "greece",
    "hungary",
    "ireland",
    "italia",
    "italy",
    "mexico",
    "netherlands",
    "norway",
    "poland",
    "portugal",
    "russia",
    "scotland",
    "south africa",
    "spain",
    "sweden",
    "switzerland",
    "uk",
    "ukraine",
    "united kingdom",
    "wales",
}
# An estimated birth year (from relatives) can be this far out, so the
# search starts this many years earlier.
ESTIMATE_MARGIN = 20
# Full state names are matched with this similarity, so misspellings such as
# "Pennslyvania" still count.
STATE_NAME_CUTOFF = 0.85


def _match_state(text: str, allow_lower_abbrev: bool = True) -> str:
    """Return the state a place part names, or ""."""
    low = text.strip(" .").lower()
    if not low:
        return ""
    if len(low) == 2:
        if not allow_lower_abbrev and not text.strip(" .").isupper():
            return ""
        return STATE_LOOKUP.get(low, "")
    if low in STATE_LOOKUP:
        return STATE_LOOKUP[low]
    if len(low) >= 6:
        close = difflib.get_close_matches(
            low, [v.lower() for v in US_STATES.values()], 1, STATE_NAME_CUTOFF
        )
        if close:
            return STATE_LOOKUP[close[0]]
    return ""


def _place_state(place: str) -> str:
    """
    Return the U.S. state of one place, or "" when it has none.

    Only the most general part (after any country) is looked at, so a town
    named after a state ("Maine, Cook, Illinois") is not taken for it, and a
    foreign place ("Voltaggio (AL), Italy") is not read as a state. A place
    written without commas ("Bangor Maine", "Philadelphia PA") is matched
    on its last words.
    """
    place = re.sub(r"\([^)]*\)", " ", place)
    parts = [p.strip(" .") for p in place.split(",") if p.strip(" .")]
    while parts and parts[-1].lower() in US_COUNTRY_NAMES:
        parts.pop()
    if not parts:
        return ""
    if parts[-1].lower() in FOREIGN_COUNTRY_NAMES:
        return ""
    last = parts[-1]
    state = _match_state(last)
    if state:
        return state
    words = last.split()
    if len(words) >= 2:
        state = _match_state(" ".join(words[-2:]), allow_lower_abbrev=False)
        if not state:
            state = _match_state(words[-1], allow_lower_abbrev=False)
    if state:
        return state
    # Junk after the state ("..., Pennsylvania, USA MEMORIAL ID 123"): look
    # further in, but only for a full state name.
    for part in reversed(parts[:-1]):
        if part.lower() in FOREIGN_COUNTRY_NAMES:
            return ""
        if len(part) > 2:
            state = _match_state(part)
            if state:
                return state
    return state


def _given_variants(raw_given: str) -> list[str]:
    """
    Return the given-name forms to search on, best first: the first given
    name, all given names, the first name with a middle initial, then any
    nickname written in quotes or brackets.
    """
    variants: list[str] = []

    def add(val: str) -> None:
        """
        Add a given name unless it is a placeholder or already listed.
        """
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in variants
        ):
            variants.append(cleaned)

    nicks = [
        (n1 or n2).strip()
        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', raw_given)
    ]
    formal = re.sub(r'["\'].*?["\']|\(.*?\)', " ", raw_given)
    tokens = [t.strip(".") for t in formal.split() if t.strip(".")]
    if tokens:
        add(tokens[0])
    if len(tokens) >= 2:
        add(" ".join(tokens))
        add(f"{tokens[0]} {tokens[1][0]}")
    for nick in nicks:
        if len(nick) > 1:
            add(nick)
    return variants


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str] | list[str]
) -> tuple[list[str], list[str]]:
    """Return given-name variants (best first) and surnames (birth first)."""
    given_names: list[str] = []
    surnames: list[str] = []

    def add_surname(val: str) -> None:
        """
        Add a surname unless it is unknown or already listed.
        """
        cleaned = re.sub(r"\(.*?\)|\?", "", val).strip(" .,")
        if cleaned and cleaned.lower() != "unknown" and cleaned not in surnames:
            surnames.append(cleaned)

    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match:
            add_surname(s_match.group(1))
        for variant in _given_variants(raw.split("/")[0]):
            if variant not in given_names:
                given_names.append(variant)

    for married in married_surnames:
        add_surname(married)

    return given_names, surnames


def _extract_us_states(places: list[str]) -> list[str]:
    """Map place strings to standardized state names."""
    return sorted({state for state in map(_place_state, places) if state})


def _primary_state(places: list[str]) -> str:
    """Return the state the person's places name most often, or ""."""
    counts = Counter(state for state in map(_place_state, places) if state)
    if not counts:
        return ""
    return counts.most_common(1)[0][0]


def build_ia_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return ordered list of query parameter dictionaries for an individual.

    Items are filtered on publication year, so the window starts at the
    birth (or 100 years before the death, or ESTIMATE_MARGIN before a birth
    estimated from relatives) and stays open: family histories naming a
    person are often printed long after their death.
    """
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    estimate = ind.get("estimated_birth_year")
    state = _primary_state(list(ind.get("places") or []))

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], sorted(ind.get("married_surnames") or set())
    )
    if not given_variants or not surnames:
        return []

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    if byear:
        start_yr = str(byear)
    elif dyear:
        start_yr = str(dyear - 100)
    elif estimate:
        start_yr = str(estimate - ESTIMATE_MARGIN)
    else:
        start_yr = ""

    def push_query(q_str: str) -> None:
        """
        Add a cleaned-up query unless it is already listed.
        """
        q_clean = re.sub(r"\s+", " ", q_str).strip()
        if q_clean and q_clean not in seen:
            seen.add(q_clean)
            q_dict: dict[str, Any] = {
                "query": q_clean,
                "collection": "genealogy",
                "mediatype": "texts",
                "rows": 20,
            }
            if start_yr:
                q_dict["start_year"] = start_yr
            queries.append(q_dict)

    first = given_variants[0]
    givens = _given_names(ind, first)
    for surname in surnames:
        phrase = _catalog_phrase(givens, surname)
        if state:
            push_query(f'{phrase} AND "{state}"')
        push_query(phrase)
    for variant in given_variants[1:]:
        push_query(f'"{variant} {surnames[0]}"')
    for surname in surnames:
        push_query(f'title:("{surname}") AND ("{first}")')

    return queries


# Collections searched inside: Allen County Public Library's Genealogy
# Center (family histories, county histories, vital records), the
# community genealogy uploads, and American local histories.
FULLTEXT_COLLECTIONS = ("allen_county", "genealogy", "americana")


# Most other first names (nicknames, alternate names) put in one query.
MAX_OTHER_GIVENS = 2


def _given_names(ind: dict[str, Any], first: str) -> list[str]:
    """Return the first names to search: ``first``, then the person's others."""
    names = [first] + list(ind.get("other_givens") or [])[:MAX_OTHER_GIVENS]
    return list(dict.fromkeys(names))


def _name_phrase(givens: list[str], surname: str) -> str:
    """
    Return a phrase query for a name written either way: "John Smith" or,
    as indexes and registers print it, "Smith, John" (punctuation is
    ignored by the search, so "Smith John" finds both forms), under any of
    the given names.
    """
    forms = [form for g in givens for form in (f'"{g} {surname}"', f'"{surname} {g}"')]
    return f"({' OR '.join(forms)})"


def _catalog_phrase(givens: list[str], surname: str) -> str:
    """Return a catalog query for the surname with any of the given names."""
    forms = [f'"{given} {surname}"' for given in givens]
    return forms[0] if len(forms) == 1 else f"({' OR '.join(forms)})"


def _wife_phrase(ind: dict[str, Any]) -> str:
    """
    Return a query for a married woman named by her husbands ("Mrs. John
    Brown", "wife of John Brown", "widow of John Brown"), or "".
    """
    if str(ind.get("sex") or "").upper() != "F":
        return ""
    forms: list[str] = []
    for given, surname in ind.get("spouses") or []:
        given, surname = str(given or "").strip(), str(surname or "").strip()
        if given and surname:
            for lead in ("Mrs", "wife of", "widow of"):
                forms.append(f'"{lead} {given} {surname}"')
    return f"({' OR '.join(forms)})" if forms else ""


def build_ia_fulltext_queries(ind: dict[str, Any]) -> list[str]:
    """
    Return full-text queries for an individual, best first: the first
    given name with the birth surname; for a married woman, her husbands'
    names as she was printed by them ("Mrs. John Brown"); then her given
    name with each married surname. Every name form is tried in the
    person's main state before anywhere.
    """
    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], sorted(ind.get("married_surnames") or set())
    )
    if not given_variants or not surnames:
        return []
    state = _primary_state(list(ind.get("places") or []))
    collections = " OR ".join(f"collection:{c}" for c in FULLTEXT_COLLECTIONS)
    givens = _given_names(ind, given_variants[0])
    queries: list[str] = []
    names = [_name_phrase(givens, surnames[0])]
    wife = _wife_phrase(ind)
    if wife:
        names.append(wife)
    names += [_name_phrase(givens, surname) for surname in surnames[1:]]
    if state:
        queries += [f'{name} AND "{state}" AND ({collections})' for name in names]
    queries += [f"{name} AND ({collections})" for name in names]
    return queries


def build_primary_ia_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for an individual."""
    queries = build_ia_queries(ind)
    return queries[0] if queries else None


def is_valid_ia_hit(
    title: str,
    ind: dict[str, Any],
    snippet: str = "",
    max_years_after_death: int = 50,
) -> bool:
    """Validate that an Internet Archive hit names one of the person's surnames."""
    haystack = f"{title} {snippet}".casefold()
    if not haystack.strip():
        return False

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], sorted(ind.get("married_surnames") or set())
    )
    if not given_variants or not surnames:
        return False

    return any(
        re.search(rf"\b{re.escape(s.casefold())}\b", haystack)
        for s in surnames
        if len(s) >= 2
    )
