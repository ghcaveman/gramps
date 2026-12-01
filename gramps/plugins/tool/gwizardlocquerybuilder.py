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
Query builder and validation utilities for Library of Congress (Chronicling
America) newspaper searches.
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


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str]
) -> tuple[list[str], list[str]]:
    """
    Return (cleaned_given_variants, cleaned_surnames) without embedded quotes
    or parenthetical notes.
    """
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
    """Map place strings to standardized U.S. State names."""
    found_states = set()
    for place in places:
        tokens = [t.strip(" .") for t in re.split(r"[,/]", place)]
        for tok in tokens:
            low = tok.lower()
            if low in STATE_LOOKUP:
                found_states.add(STATE_LOOKUP[low])
    return sorted(found_states)


def build_loc_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return an ordered list of query parameter dictionaries for an individual.
    """
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    states = _extract_us_states(ind.get("places") or [])

    # Chronicling America coverage is ~1770 to 1963.
    if byear and byear > 1963:
        return []
    if dyear and dyear < 1770:
        return []

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return []

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    start_yr = str(byear) if byear else ""
    end_yr = str(dyear + 10) if dyear else (str(byear + 90) if byear else "")
    primary_state = states[0].lower() if len(states) == 1 else ""

    def push_query(q_str: str, st: str = "") -> None:
        q_clean = re.sub(r"\s+", " ", q_str).strip()
        key = f"{q_clean}::{st}"
        if q_clean and key not in seen:
            seen.add(key)
            q_dict: dict[str, Any] = {
                "qs": q_clean,
                "ops": "PHRASE",
                "rows": 20,
            }
            if start_yr:
                q_dict["start_year"] = start_yr
            if end_yr:
                q_dict["end_year"] = end_yr
            if st:
                q_dict["state"] = st
            queries.append(q_dict)

    for s in surnames:
        if primary_state:
            push_query(f"{given_variants[0]} {s}", st=primary_state)
        for g in given_variants[:2]:
            push_query(f"{g} {s}")

    return queries


def build_primary_loc_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for a person, or None."""
    queries = build_loc_queries(ind)
    return queries[0] if queries else None


def is_valid_loc_hit(
    loc_title: str,
    ind: dict[str, Any],
    snippet: str = "",
    max_years_after_death: int = 10,
) -> bool:
    """
    Validate that a Chronicling America hit matches the person's name tokens
    and falls within reasonable lifespan years.
    """
    haystack = f"{loc_title} {snippet}".casefold()
    if not haystack.strip():
        return False

    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    doc_years = [int(y) for y in re.findall(r"\b(1[7-9]\d{2}|19[0-6]\d)\b", haystack)]
    if doc_years:
        if byear and max(doc_years) < byear:
            return False
        if dyear and min(doc_years) > (dyear + max_years_after_death):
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
    has_given = any(re.search(rf"\b{re.escape(g)}\b", haystack) for g in given_tokens)

    return has_surname and (has_given or not given_tokens)
