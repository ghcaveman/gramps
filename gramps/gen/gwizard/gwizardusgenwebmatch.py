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
Score how closely a USGenWeb cemetery transcription matches the target person.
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
    "score_usgenweb_record",
    "sounds_alike",
]

_YEAR = re.compile(r"\b(\d{4})\b")


def extract_years(value: Any) -> tuple[int, int] | None:
    """Extract birth or death years from an int, string, or date string."""
    if value is None:
        return None
    if isinstance(value, int) and value > 0:
        return value, value
    val_str = str(value).strip()
    match = _YEAR.search(val_str)
    if match:
        year = int(match.group(1))
        if year > 0:
            return year, year
    return None


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from a USGenWeb cemetery record."""
    given_name = str(record.get("given_name") or "").strip()
    surname = str(record.get("surname") or "").strip()

    if not surname and not given_name:
        name_val = str(record.get("name") or "").strip()
        if "," in name_val:
            parts = [p.strip() for p in name_val.split(",", 1)]
            surname, given_name = parts[0], parts[1]
        elif name_val:
            parts = name_val.split()
            given_name = parts[0]
            surname = parts[-1] if len(parts) > 1 else ""

    surnames: list[str] = [surname] if surname else []

    b_years = extract_years(record.get("birth_date") or record.get("birth_year"))
    d_years = extract_years(record.get("death_date") or record.get("death_year"))

    return RecordCandidate(
        given=given_name,
        surnames=surnames,
        birth_years=b_years,
        death_years=d_years,
    )


def score_usgenweb_record(record: dict[str, Any], query: RecordQuery) -> RecordScore:
    """Score a USGenWeb cemetery record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
