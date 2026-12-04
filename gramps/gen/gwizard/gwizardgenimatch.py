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
Identify persons named in Geni world family tree profiles and score how closely
each matches a target Gramps person.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    record_match_text,
    score_record,
    sounds_alike,
    year_range,
)

_ = glocale.translation.sgettext

MatchQuery = RecordQuery

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "best_match",
    "candidates_from_record",
    "extract_year_from_text",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "record_candidate",
    "score_candidate",
    "sounds_alike",
]

_YEARS = re.compile(r"\b(1[4-9]\d\d|20\d\d)\b")


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person profile from Geni."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""

    def display(self) -> str:
        """Return name formatted as 'Surname, Given Middle'."""
        given = " ".join(part for part in (self.given, self.middle) if part)
        if self.surname and given:
            return f"{self.surname}, {given}"
        return self.surname or given


# ------------------------------------------------------------
#
# MatchResult
#
# ------------------------------------------------------------
@dataclass
class MatchResult:
    """Confidence and details of a candidate match."""

    score: float = 0.0
    candidate: Candidate | None = None
    compared_years: bool = False
    note: str = ""


def extract_year_from_text(text: str) -> int | None:
    """Return the first calendar year found in text."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """Extract candidate person(s) from a parsed Geni profile."""
    found: list[Candidate] = []
    fn = parsed.get("first_name") or ""
    mn = parsed.get("middle_name") or ""
    ln = parsed.get("last_name") or ""
    maiden = parsed.get("maiden_name") or ""

    b_yr = parsed.get("birth_year")
    d_yr = parsed.get("death_year")
    b_pl = parsed.get("birth_place") or parsed.get("death_place") or ""

    if fn or ln:
        c_primary = Candidate(
            given=fn,
            middle=mn,
            surname=ln or maiden,
            birth_year=b_yr,
            death_year=d_yr,
            role="primary",
            source="geni",
            place=b_pl,
        )
        found.append(c_primary)

    if maiden and maiden != ln:
        c_maiden = Candidate(
            given=fn,
            middle=mn,
            surname=maiden,
            birth_year=b_yr,
            death_year=d_yr,
            role="maiden",
            source="geni",
            place=b_pl,
        )
        found.append(c_maiden)

    return found


def record_candidate(candidate: Candidate) -> RecordCandidate:
    """Convert Candidate into the shared GWizard RecordCandidate model."""
    return RecordCandidate(
        given=candidate.given,
        middle=candidate.middle,
        surnames=[candidate.surname] if candidate.surname else [],
        birth_years=year_range(candidate.birth_year),
        death_years=year_range(candidate.death_year),
        maiden_from_middle=True,
    )


def score_candidate(query: RecordQuery, candidate: Candidate) -> tuple[float, bool]:
    """Score candidate against the query (0.0 to 100.0)."""
    rec_cand = record_candidate(candidate)
    res: RecordScore = score_record(query, rec_cand)
    return res.score, res.compared_years


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the Geni profile."""
    candidates = candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    best = MatchResult(0.0, None, False)
    for cand in candidates:
        score, compared = score_candidate(query, cand)
        if best.candidate is None or score > best.score:
            best = MatchResult(score, cand, compared)

    return best


def match_text(result: MatchResult) -> str:
    """Format match score for display."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
