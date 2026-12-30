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
Score how closely a Canadiana or Héritage record matches the target person.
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
    "extract_years_from_text",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "score_canadiana_record",
    "sounds_alike",
]

_YEAR_RANGE_RE = re.compile(r"\b(\d{4})\s*[-–—to]+\s*(\d{4})\b", re.IGNORECASE)
_YEAR_SINGLE_RE = re.compile(r"\b(1[6-9]\d{2}|20[0-2]\d)\b")


def extract_years_from_text(text: str) -> tuple[int, int] | None:
    """Extract year range or single year from title or description text."""
    if not text:
        return None
    range_match = _YEAR_RANGE_RE.search(text)
    if range_match:
        try:
            y1, y2 = int(range_match.group(1)), int(range_match.group(2))
            if y1 > 0 and y2 >= y1:
                return y1, y2
        except (ValueError, TypeError):
            pass

    single_match = _YEAR_SINGLE_RE.search(text)
    if single_match:
        try:
            y = int(single_match.group(1))
            if y > 0:
                return y, y
        except (ValueError, TypeError):
            pass

    return None


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from a Canadiana record dictionary."""
    given_name = str(record.get("given_name") or record.get("first_name") or "").strip()
    surnames: list[str] = []

    surn = str(record.get("surname") or record.get("last_name") or "").strip()
    if surn:
        surnames.append(surn)

    # Extract names from title if not explicitly broken out
    title = str(record.get("title") or "")
    if not surn:
        # Check for typical record titles like "Paroisse de Saint-Denis - Registre..."
        # or person names
        words = [w.strip() for w in title.split() if w.strip()]
        if words:
            surnames.append(words[0])

    years = extract_years_from_text(
        f"{title} {record.get('description', '')} {record.get('date', '')}"
    )

    return RecordCandidate(
        given=given_name,
        surnames=surnames,
        birth_years=years,
    )


def score_canadiana_record(record: dict[str, Any], query: RecordQuery) -> RecordScore:
    """Score a Canadiana record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
