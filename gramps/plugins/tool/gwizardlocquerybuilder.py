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
Query builder and validation utilities for Library of Congress (Chronicling
America) newspaper searches.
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


def primary_state(places: list[str]) -> str:
    """Return the state the person's places name most often, or ""."""
    return _primary_state(places)


def normalize_state(text: str) -> str:
    """
    Return a U.S. state in full ("PA", "pa" and "Pensylvania" become
    "Pennsylvania"), as the search sends it; other text is returned as is.
    """
    return _match_state(text) or text.strip()


def parse_gedcom_individuals(ged_path: str) -> dict[str, dict[str, Any]]:
    """Lightweight GEDCOM parser extracting names, events, places, and family links."""
    individuals: dict[str, dict[str, Any]] = {}
    families: dict[str, dict[str, Any]] = {}

    curr_id: str | None = None
    curr_type: str | None = None
    curr_tag: str | None = None

    with open(ged_path, "r", encoding="utf-8-sig", errors="replace") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split(" ", 2)
            level = int(parts[0])
            tag = parts[1]
            val = parts[2] if len(parts) > 2 else ""

            if level == 0:
                curr_tag = None
                if val == "INDI":
                    curr_id = tag.strip("@")
                    curr_type = "INDI"
                    individuals[curr_id] = {
                        "id": curr_id,
                        "names": [],
                        "sex": None,
                        "birth_year": None,
                        "death_year": None,
                        "places": [],
                        "tags": set(),
                        "fams": [],
                    }
                elif val == "FAM":
                    curr_id = tag.strip("@")
                    curr_type = "FAM"
                    families[curr_id] = {"husb": None, "wife": None}
                else:
                    curr_id = None
                    curr_type = None

            elif level == 1 and curr_id:
                curr_tag = tag
                if curr_type == "INDI":
                    ind = individuals[curr_id]
                    ind["tags"].add(tag)
                    if tag == "NAME":
                        ind["names"].append(val)
                    elif tag == "SEX":
                        ind["sex"] = val.strip()
                    elif tag == "FAMS":
                        ind["fams"].append(val.strip("@"))
                elif curr_type == "FAM":
                    if tag == "HUSB":
                        families[curr_id]["husb"] = val.strip("@")
                    elif tag == "WIFE":
                        families[curr_id]["wife"] = val.strip("@")

            elif level == 2 and curr_id and curr_type == "INDI":
                ind = individuals[curr_id]
                if tag == "DATE" and curr_tag in ("BIRT", "DEAT"):
                    m = re.search(r"\b(1[6-9]\d{2}|20[0-2]\d)\b", val)
                    if m:
                        yr = int(m.group(1))
                        if curr_tag == "BIRT" and not ind["birth_year"]:
                            ind["birth_year"] = yr
                        elif curr_tag == "DEAT" and not ind["death_year"]:
                            ind["death_year"] = yr
                elif tag == "PLAC":
                    ind["places"].append(val)
                elif tag == "TYPE" and curr_tag == "EVEN":
                    ind["tags"].add(val.strip().upper())

    # Attach spouse surnames for married women
    for ind_id, ind in individuals.items():
        ind["married_surnames"] = set()
        if ind["sex"] == "F":
            for fam_id in ind["fams"]:
                husb_id = families.get(fam_id, {}).get("husb")
                if husb_id and husb_id in individuals:
                    for h_name in individuals[husb_id]["names"]:
                        m = re.search(r"/([^/]+)/", h_name)
                        if m and m.group(1).strip():
                            ind["married_surnames"].add(m.group(1).strip())

    return individuals


# Chronicling America covers newspapers printed from 1770 to 1963.
FIRST_PAPER_YEAR = 1770
LAST_PAPER_YEAR = 1963
# Years after a death that a newspaper may still print about the person
# (obituary, estate notice, anniversary).
YEARS_AFTER_DEATH = 10
# Years searched past a birth when no death year is known.
LIFESPAN_YEARS = 90

# Most queries made for a person's other first names.
MAX_OTHER_NAME_QUERIES = 2


def loc_year_window(ind: dict[str, Any]) -> tuple[int, int] | None:
    """
    Return the (first, last) years a newspaper could mention the person,
    clamped to Chronicling America's coverage, or None when the person's
    life falls outside it or no year is known.
    """
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    estimate = ind.get("estimated_birth_year")
    if byear:
        first = int(byear)
    elif dyear:
        first = int(dyear) - LIFESPAN_YEARS
    elif estimate:
        first = int(estimate) - ESTIMATE_MARGIN
    else:
        return None
    if dyear:
        last = int(dyear) + YEARS_AFTER_DEATH
    else:
        last = (
            int(byear or 0) or int(estimate or 0) + ESTIMATE_MARGIN
        ) + LIFESPAN_YEARS
    first = max(first, FIRST_PAPER_YEAR)
    last = min(last, LAST_PAPER_YEAR)
    if first > last:
        return None
    return first, last


def _wife_names(ind: dict[str, Any]) -> list[str]:
    """
    Return the names a newspaper gives a married woman by her husband:
    "Mrs John Brown" for each husband with a given name and surname.
    """
    if str(ind.get("sex") or "").upper() != "F":
        return []
    found: list[str] = []
    for given, surname in ind.get("spouses") or []:
        given, surname = str(given or "").strip(), str(surname or "").strip()
        if given and surname and f"Mrs {given} {surname}" not in found:
            found.append(f"Mrs {given} {surname}")
    return found


def _query_dict(name: str, window: tuple[int, int], state: str = "") -> dict[str, Any]:
    """Return the search parameters for a name phrase in a span of years."""
    query: dict[str, Any] = {
        "qs": name,
        "ops": "PHRASE",
        "rows": 20,
        "start_year": str(window[0]),
        "end_year": str(window[1]),
    }
    if state:
        query["state"] = state
    return query


def build_loc_other_name_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return up to MAX_OTHER_NAME_QUERIES queries for the person's other first
    names (nicknames, alternate names), to search when the birth name finds
    nothing: the likeliest one with the birth surname, then with a married
    surname, in the person's main state.
    """
    window = loc_year_window(ind)
    others = list(ind.get("other_givens") or [])
    if window is None or not others:
        return []
    _givens, surnames = _extract_name_parts(
        ind.get("names") or [], sorted(ind.get("married_surnames") or set())
    )
    state = _primary_state(list(ind.get("places") or [])).lower()
    names = [f"{other} {surname}" for other in others for surname in surnames]
    return [_query_dict(n, window, state) for n in names[:MAX_OTHER_NAME_QUERIES]]


def build_loc_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return an ordered list of query parameter dictionaries for an individual,
    best first. Every name form is tried in the person's main state before
    anywhere: the first given name with the birth surname, then for a
    married woman "Mrs" with each husband's name (as newspapers named
    wives) and her given name with each married surname; then all given
    names, nicknames and initials ("J R Smith").
    """
    window = loc_year_window(ind)
    if window is None:
        return []
    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], sorted(ind.get("married_surnames") or set())
    )
    if not given_variants or not surnames:
        return []
    state = _primary_state(list(ind.get("places") or [])).lower()

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    def push_query(q_str: str, st: str = "") -> None:
        """
        Add a cleaned-up query, with an optional state, unless already listed.
        """
        q_clean = re.sub(r"\s+", " ", q_str).strip()
        key = f"{q_clean}::{st}"
        if q_clean and key not in seen:
            seen.add(key)
            queries.append(_query_dict(q_clean, window, st))

    first = given_variants[0]
    names = [f"{first} {surnames[0]}"] + _wife_names(ind)
    names += [f"{first} {surname}" for surname in surnames[1:]]
    for st in [state, ""] if state else [""]:
        for name in names:
            push_query(name, st=st)
    for variant in given_variants[1:]:
        push_query(f"{variant} {surnames[0]}", st=state)
    formal = max(given_variants, key=lambda v: len(v.split()))
    initials = [w[0] for w in formal.split() if w[:1].isalpha()]
    if len(initials) >= 2:
        push_query(f"{' '.join(initials)} {surnames[0]}", st=state)
    return queries


def build_primary_loc_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for a person, or None."""
    queries = build_loc_queries(ind)
    return queries[0] if queries else None


def is_valid_loc_hit(
    loc_title: str,
    ind: dict[str, Any],
    snippet: str = "",
    max_years_after_death: int = YEARS_AFTER_DEATH,
    page_year: int | None = None,
) -> bool:
    """
    Return False for a newspaper page that cannot be about the person: one
    printed before they were born or long after they died. The name itself
    is not required in the title or excerpt: the phrase search already
    found it on the page, and the excerpt loc.gov returns is usually the
    top of the page, not the words around the name.
    """
    del snippet
    if page_year is None:
        years = re.findall(r"\b(1[7-9]\d{2}|20\d{2})\b", loc_title)
        if not years:
            return True
        page_year = int(years[-1])
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    if byear and page_year < int(byear):
        return False
    if dyear and page_year > int(dyear) + max_years_after_death:
        return False
    return True
