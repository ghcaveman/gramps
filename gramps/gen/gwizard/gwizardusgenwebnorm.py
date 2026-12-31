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
from dataclasses import dataclass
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
        if k in val:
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


def build_search_plan(query: RecordQuery) -> USGenWebSearchPlan:
    """Build a search plan from a RecordQuery for the Multi-Archive Record Scan."""
    surnames = getattr(query, "surnames", []) or []
    surname = surnames[0].strip() if surnames else ""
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

    return USGenWebSearchPlan(
        surname=surname,
        given_name=given,
        state=state_code,
        county=county_name,
        birth_year=by,
        death_year=dy,
        skip=False,
    )
