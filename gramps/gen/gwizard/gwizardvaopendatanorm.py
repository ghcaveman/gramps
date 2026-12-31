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
Normalization and query planning helpers for VA Nationwide Gravesite Locator searches.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery

US_STATES: dict[str, str] = {
    "ALABAMA": "AL",
    "ALASKA": "AK",
    "ARIZONA": "AZ",
    "ARKANSAS": "AR",
    "CALIFORNIA": "CA",
    "COLORADO": "CO",
    "CONNECTICUT": "CT",
    "DELAWARE": "DE",
    "FLORIDA": "FL",
    "GEORGIA": "GA",
    "HAWAII": "HI",
    "IDAHO": "ID",
    "ILLINOIS": "IL",
    "INDIANA": "IN",
    "IOWA": "IA",
    "KANSAS": "KS",
    "KENTUCKY": "KY",
    "LOUISIANA": "LA",
    "MAINE": "ME",
    "MARYLAND": "MD",
    "MASSACHUSETTS": "MA",
    "MICHIGAN": "MI",
    "MINNESOTA": "MN",
    "MISSISSIPPI": "MS",
    "MISSOURI": "MO",
    "MONTANA": "MT",
    "NEBRASKA": "NE",
    "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH",
    "NEW JERSEY": "NJ",
    "NEW MEXICO": "NM",
    "NEW YORK": "NY",
    "NORTH CAROLINA": "NC",
    "NORTH DAKOTA": "ND",
    "OHIO": "OH",
    "OKLAHOMA": "OK",
    "OREGON": "OR",
    "PENNSYLVANIA": "PA",
    "RHODE ISLAND": "RI",
    "SOUTH CAROLINA": "SC",
    "SOUTH DAKOTA": "SD",
    "TENNESSEE": "TN",
    "TEXAS": "TX",
    "UTAH": "UT",
    "VERMONT": "VT",
    "VIRGINIA": "VA",
    "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV",
    "WISCONSIN": "WI",
    "WYOMING": "WY",
    "DISTRICT OF COLUMBIA": "DC",
    "PUERTO RICO": "PR",
}

# Their names by postal code, for the places of a record.
US_STATE_NAMES: dict[str, str] = {
    code: name.title().replace(" Of ", " of ") for name, code in US_STATES.items()
}

_MILITARY_TITLE_RE = re.compile(
    r"^(?:PVT|PFC|CPL|SGT|SSGT|TSGT|1SG|SGM|2LT|1LT|CPT|MAJ|LTC|COL|GEN|ENS|LTJG|LT|LCDR|CDR|CAPT|ADM|SEAMAN|AIRMAN|VET|VETERAN)\b\.?\s+",
    re.IGNORECASE,
)


def normalize_state(value: str) -> str:
    """Normalize state text or postal abbreviation."""
    val = (value or "").strip().upper()
    if not val:
        return ""
    if val in US_STATES.values():
        return val
    if val in US_STATES:
        return US_STATES[val]

    # Handle comma-separated list
    if "," in val:
        codes = []
        for item in val.split(","):
            norm = normalize_state(item)
            if norm and norm not in codes:
                codes.append(norm)
        return ",".join(codes)

    return val


def format_cemetery_plot(
    section_id: str = "", row_num: str = "", site_num: str = ""
) -> str:
    """Format plot location string from section, row, and site."""
    parts: list[str] = []
    sec = (section_id or "").strip()
    row = (row_num or "").strip()
    site = (site_num or "").strip()

    if sec:
        parts.append(f"Sec. {sec}")
    if row:
        parts.append(f"Row {row}")
    if site:
        parts.append(f"Site {site}")
    return ", ".join(parts)


def clean_search_term(term: str) -> str:
    """Remove a military rank written before a name."""
    text = " ".join((term or "").split())
    return _MILITARY_TITLE_RE.sub("", text)


# ------------------------------------------------------------
#
# VAOpenDataSearchPlan
#
# ------------------------------------------------------------
@dataclass
class VAOpenDataSearchPlan:
    """Normalized search plan for VA Nationwide Gravesite Locator queries."""

    last_name: str = ""
    first_name: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    decedent_id: str | None = None
    skip: bool = False


def build_search_plan(query: RecordQuery) -> VAOpenDataSearchPlan:
    """Build a search plan from a RecordQuery for the Multi-Archive Record Scan."""
    surnames = getattr(query, "surnames", []) or []
    # A wife is buried under her married name, which the query also lists.
    surname = ",".join(
        name for name in (clean_search_term(text) for text in surnames) if name
    )
    # The first name only: the record may have a middle initial, or none.
    given = clean_search_term(getattr(query, "given", "") or "").split(" ")[0]

    if not surname:
        return VAOpenDataSearchPlan(skip=True)

    by = query.birth_year if query.birth_year and query.birth_year > 0 else None
    dy = query.death_year if query.death_year and query.death_year > 0 else None

    # Not the state: people are often buried in another one than they lived in.
    return VAOpenDataSearchPlan(
        last_name=surname,
        first_name=given,
        birth_year=by,
        death_year=dy,
        skip=False,
    )
