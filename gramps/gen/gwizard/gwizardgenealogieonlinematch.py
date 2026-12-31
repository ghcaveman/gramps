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
Score how closely a Genealogie Online tree individual matches the target person.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    record_match_text,
    score_record,
    sounds_alike,
)

Candidate = RecordCandidate
MatchQuery = RecordQuery
MatchResult = RecordScore

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "candidate_from_record",
    "extract_years",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "score_genealogieonline_record",
    "sounds_alike",
]

_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")


def extract_years(value: Any) -> tuple[int, int] | None:
    """
    Extract birth or death years from an int, string, or dict. A date with two
    years ("BET 1800 AND 1805") gives the years from the first to the last.
    """
    if value is None:
        return None
    if isinstance(value, int) and value > 0:
        return value, value
    if isinstance(value, dict):
        yr = value.get("year") or value.get("Year") or value.get("anno")
        if yr:
            return extract_years(yr)
    val_str = str(value).strip()
    years = [int(year) for year in _YEAR.findall(val_str) if int(year) > 0]
    return (min(years), max(years)) if years else None


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from a Genealogie Online individual dict."""
    given_name = str(
        record.get("given_name")
        or record.get("first_name")
        or record.get("voornaam")
        or ""
    ).strip()
    surnames: list[str] = []

    surn = str(
        record.get("surname")
        or record.get("last_name")
        or record.get("achternaam")
        or ""
    ).strip()
    if surn:
        surnames.append(surn)

    # Alternate surnames
    for extra in record.get("alternate_surnames") or []:
        if extra and extra not in surnames:
            surnames.append(extra)

    birth_years = extract_years(
        record.get("birth_date")
        or record.get("birth_year")
        or record.get("geboortedatum")
        or record.get("geboortejaar")
    )
    death_years = extract_years(
        record.get("death_date")
        or record.get("death_year")
        or record.get("overlijdensdatum")
        or record.get("overlijdensjaar")
    )

    given_first, _space, middle = given_name.partition(" ")
    return RecordCandidate(
        given=given_first,
        middle=middle.strip(),
        surnames=surnames,
        birth_years=birth_years,
        death_years=death_years,
    )


def score_genealogieonline_record(
    record: dict[str, Any], query: RecordQuery
) -> RecordScore:
    """Score a Genealogie Online record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
