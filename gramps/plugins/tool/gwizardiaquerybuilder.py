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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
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
import re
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


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str]
) -> tuple[list[str], list[str]]:
    """Return cleaned given names and surnames."""
    given_names: list[str] = []
    surnames: list[str] = []

    def add_given(val: str) -> None:
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in given_names
        ):
            given_names.append(cleaned)

    def add_surname(val: str) -> None:
        cleaned = re.sub(r"\(.*?\)|\?", "", val).strip(" .,")
        if cleaned and cleaned.lower() != "unknown" and cleaned not in surnames:
            surnames.append(cleaned)

    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match:
            add_surname(s_match.group(1))

        given_part = raw.split("/")[0].strip()
        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', given_part):
            nick = (n1 or n2).strip()
            if len(nick) > 1:
                add_given(nick)

        clean_given = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part).strip()
        clean_given = re.sub(r"\s+", " ", clean_given)
        if clean_given:
            tokens = [t.strip(".") for t in clean_given.split() if t.strip(".")]
            if len(tokens) >= 2:
                add_given(f"{tokens[0]} {tokens[1][0]}")
                add_given(" ".join(tokens))
            if tokens:
                add_given(tokens[0])

    for ms in sorted(married_surnames):
        add_surname(ms)

    return given_names, surnames


def _extract_us_states(places: list[str]) -> list[str]:
    """Map place strings to standardized state names."""
    found_states = set()
    for place in places:
        tokens = [t.strip(" .") for t in re.split(r"[,/]", place)]
        for tok in tokens:
            low = tok.lower()
            if low in STATE_LOOKUP:
                found_states.add(STATE_LOOKUP[low])
    return sorted(found_states)


def build_ia_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered list of query parameter dictionaries for an individual."""
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    states = _extract_us_states(ind.get("places") or [])

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return []

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    start_yr = str(byear) if byear else ""
    end_yr = str(dyear + 20) if dyear else (str(byear + 90) if byear else "")
    primary_state = states[0] if len(states) == 1 else ""

    def push_query(q_str: str) -> None:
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
            if end_yr:
                q_dict["end_year"] = end_yr
            queries.append(q_dict)

    for s in surnames:
        if primary_state:
            push_query(f'"{given_variants[0]} {s}" AND "{primary_state}"')
        push_query(f'"{given_variants[0]} {s}"')
        push_query(f'title:("{s}") AND ("{given_variants[0]}")')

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
    """Validate that an Internet Archive hit matches person's name tokens."""
    haystack = f"{title} {snippet}".casefold()
    if not haystack.strip():
        return False

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return False

    surname_tokens = {s.casefold() for s in surnames if len(s) >= 2}
    given_tokens = {
        tok.casefold() for g in given_variants for tok in g.split() if len(tok) >= 3
    }

    has_surname = any(
        re.search(rf"\b{re.escape(s)}\b", haystack) for s in surname_tokens
    )
    return has_surname
