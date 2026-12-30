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
Score how closely an OpenSearch record or profile matches the target person.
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
    "score_opensearch_record",
    "sounds_alike",
]

_YEAR = re.compile(r"(\d{4})")


def extract_years(value: Any) -> tuple[int, int] | None:
    """Extract birth or death years from an int, string, or dict."""
    if value is None:
        return None
    if isinstance(value, int) and value > 0:
        return value, value
    if isinstance(value, dict):
        yr = value.get("year") or value.get("Year") or value.get("a2a_Year")
        if yr:
            return extract_years(yr)
    val_str = str(value).strip()
    match = _YEAR.search(val_str)
    if match:
        year = int(match.group(1))
        if year > 0:
            return year, year
    return None


def parse_name_parts(raw_name: str) -> tuple[str, str]:
    """Split a full name into (given_name, surname)."""
    text = (raw_name or "").strip()
    if not text:
        return "", ""

    # "Surname, Given Name" format
    if "," in text:
        parts = [p.strip() for p in text.split(",", 1)]
        return parts[1], parts[0]

    # "Given Name Surname" format
    parts = text.split()
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from an OpenSearch/OpenArch record dictionary."""
    given_name = ""
    surname = ""
    surnames: list[str] = []

    # Direct given / surname fields if available
    if "first_name" in record or "surname" in record:
        given_name = str(record.get("first_name") or "").strip()
        surname = str(record.get("surname") or "").strip()
    elif "given" in record or "family" in record:
        given_name = str(record.get("given") or "").strip()
        surname = str(record.get("family") or "").strip()
    elif "personname" in record:
        given_name, surname = parse_name_parts(str(record.get("personname") or ""))
    elif "name" in record:
        given_name, surname = parse_name_parts(str(record.get("name") or ""))
    elif "title" in record:
        given_name, surname = parse_name_parts(str(record.get("title") or ""))

    if surname:
        surnames.append(surname)

    # Alternate surnames
    for extra in record.get("alternate_surnames") or []:
        if extra and extra not in surnames:
            surnames.append(extra)

    # Dates
    birth_years = extract_years(
        record.get("birth_date")
        or record.get("birth_year")
        or record.get("eventdate")
        or record.get("birth")
    )
    death_years = extract_years(
        record.get("death_date") or record.get("death_year") or record.get("death")
    )

    return RecordCandidate(
        given=given_name,
        surnames=surnames,
        birth_years=birth_years,
        death_years=death_years,
    )


def score_opensearch_record(record: dict[str, Any], query: RecordQuery) -> RecordScore:
    """Score an OpenSearch record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
