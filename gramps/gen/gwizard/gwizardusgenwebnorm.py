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
Normalization and query planning helpers for USGenWeb cemetery searches.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import re

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery

STATE_POSTAL_CODES: dict[str, str] = {
    "PENNSYLVANIA": "PA",
    "WEST VIRGINIA": "WV",
    "OHIO": "OH",
    "ILLINOIS": "IL",
    "MISSOURI": "MO",
    "KANSAS": "KS",
    "MINNESOTA": "MN",
    "VIRGINIA": "VA",
    "MARYLAND": "MD",
    "INDIANA": "IN",
    "IOWA": "IA",
    "KENTUCKY": "KY",
    "NEW YORK": "NY",
}


def normalize_state(value: str) -> str:
    """Normalize state text or postal abbreviation."""
    val = (value or "").strip().upper()
    if not val:
        return ""
    if len(val) == 2:
        return val
    if val in STATE_POSTAL_CODES:
        return STATE_POSTAL_CODES[val]
    for k, v in STATE_POSTAL_CODES.items():
        if re.search(rf"\b{k}\b", val):
            return v
    return val


def clean_county_name(name: str) -> str:
    """Remove 'county' suffix and extraneous whitespace."""
    text = (name or "").strip()
    text = re.sub(r"\s+county\b", "", text, flags=re.IGNORECASE)
    return text.strip().title()


# ------------------------------------------------------------
#
# USGenWebSearchPlan
#
# ------------------------------------------------------------
@dataclass
class USGenWebSearchPlan:
    """Normalized search plan for USGenWeb cemetery queries."""

    surname: str = ""
    given_name: str = ""
    state: str = ""
    county: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    url: str = ""
    skip: bool = False
    # Every (state, county) the person's places name, the first one above.
    counties: list[tuple[str, str]] = field(default_factory=list)


def county_of_place(title: str) -> tuple[str, str] | None:
    """
    Return the (state, county) in a place's title, such as "New Martinsville,
    Wetzel, West Virginia, USA" or "Belmont County, Ohio", or None.
    """
    parts = [part.strip() for part in title.split(",") if part.strip()]
    for idx, part in enumerate(parts):
        code = STATE_POSTAL_CODES.get(part.upper())
        if code is None and part in STATE_POSTAL_CODES.values():
            code = part
        # With one name before the state, only "County" says it is not a town.
        if code and (idx > 1 or idx == 1 and re.search(r"\bcounty$", parts[0], re.I)):
            return code, clean_county_name(parts[idx - 1])
    return None


def build_search_plan(query: RecordQuery) -> USGenWebSearchPlan:
    """Build a search plan from a RecordQuery for the Multi-Archive Record Scan."""
    surnames = getattr(query, "surnames", []) or []
    # A wife is buried under her married name, which the query also lists.
    surname = ",".join(name.strip() for name in surnames if name.strip())
    given = getattr(query, "given", "") or ""

    if not surname:
        return USGenWebSearchPlan(skip=True)

    by = query.birth_year if query.birth_year and query.birth_year > 0 else None
    dy = query.death_year if query.death_year and query.death_year > 0 else None

    state_code = ""
    county_name = ""
    places = getattr(query, "places", []) or []

    for pl_str in places:
        text = str(pl_str)
        if not state_code:
            st = normalize_state(text)
            if len(st) == 2:
                state_code = st
        if not county_name and "county" in text.lower():
            m = re.search(r"([A-Za-z\s]+)\s+County", text, re.IGNORECASE)
            if m:
                county_name = clean_county_name(m.group(1))

    counties: list[tuple[str, str]] = []
    for place in places:
        found = county_of_place(str(place))
        if found and found not in counties:
            counties.append(found)
    if counties:
        state_code, county_name = counties[0]
    elif state_code and county_name:
        counties.append((state_code, county_name))

    return USGenWebSearchPlan(
        surname=surname,
        given_name=given,
        state=state_code,
        county=county_name,
        birth_year=by,
        death_year=dy,
        skip=False,
        counties=counties,
    )
