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
Score how closely a Portale Antenati record matches the target person.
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
    "extract_year_from_record",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "record_kind",
    "score_antenati_record",
    "sounds_alike",
]

_YEAR_RE = re.compile(r"\b(1[7-9]\d{2}|20[0-2]\d)\b")


def record_kind(record: dict[str, Any]) -> str:
    """Return "birth", "marriage" or "death" for a record's type, or ''."""
    text = str(record.get("tipologia") or "").casefold()
    for kind, words in (
        ("birth", ("nascita", "nati", "birth")),
        ("marriage", ("matrimoni", "marriage")),
        ("death", ("morte", "morti", "death")),
    ):
        if any(word in text for word in words):
            return kind
    return ""


def extract_year_from_record(record: dict[str, Any]) -> tuple[int, int] | None:
    """Extract year or year range from an Antenati record dict."""
    year_val = record.get("anno") or record.get("year") or record.get("date")
    if year_val is not None:
        try:
            y = int(year_val)
            if y > 0:
                return y, y
        except (ValueError, TypeError):
            m = _YEAR_RE.search(str(year_val))
            if m:
                y = int(m.group(1))
                return y, y

    title = str(record.get("title") or "")
    m = _YEAR_RE.search(title)
    if m:
        y = int(m.group(1))
        return y, y

    return None


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from a Portale Antenati record dictionary."""
    given_name = str(
        record.get("nome") or record.get("given_name") or record.get("first_name") or ""
    ).strip()
    surnames: list[str] = []

    surn = str(
        record.get("cognome") or record.get("surname") or record.get("last_name") or ""
    ).strip()
    if surn:
        surnames.append(surn)

    # A record's year is a birth or death year only when it is a record of one.
    years = extract_year_from_record(record)
    kind = record_kind(record)

    return RecordCandidate(
        given=given_name,
        surnames=surnames,
        birth_years=years if kind == "birth" else None,
        death_years=years if kind == "death" else None,
    )


def score_antenati_record(record: dict[str, Any], query: RecordQuery) -> RecordScore:
    """Score an Antenati record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
