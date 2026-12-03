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
Identify persons named in Internet Archive genealogy books, vital records,
and manuscripts, scoring how closely each matches a target Gramps person.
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
    "lifespan_from_text",
    "match_text",
    "name_similarity",
    "record_candidate",
    "score_candidate",
    "score_surname_only",
    "sounds_alike",
]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {"mr", "mrs", "miss", "ms", "dr", "rev", "hon", "col", "gen", "capt", "judge"}
_YEARS = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_YEAR_RANGE = re.compile(r"\b(1[5-9]\d\d|20\d\d)\s*[-–]\s*(1[5-9]\d\d|20\d\d)\b")
# A year range wider than this is a family span ("1637-1920"), not a life.
MAX_LIFESPAN = 110
# An item that only shares the person's surname (a family history with no
# given name in its title or description) is a lead, not a person match:
# its best possible score is cut to this share.
SURNAME_ONLY_FACTOR = 0.6


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person named in an Internet Archive item."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""
    surname_only: bool = False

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


def _clean_words(text: str) -> list[str]:
    """Split text into words, removing honorifics and stray punctuation."""
    raw = [w.strip(".,'\"();:[]") for w in text.split()]
    cleaned: list[str] = []
    for w in raw:
        if not w or not any(c.isalpha() for c in w):
            continue
        low = w.casefold().strip(".")
        if low in _TITLES or low in _SUFFIXES:
            continue
        cleaned.append(w)
    return cleaned


def extract_year_from_text(text: str) -> int | None:
    """Return the first calendar year found in text."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def lifespan_from_text(text: str) -> tuple[int | None, int | None]:
    """
    Return the first year range in text that can be one lifetime, else
    (None, None); wider ranges are family spans and are skipped.
    """
    for match in _YEAR_RANGE.finditer(text):
        first, last = int(match.group(1)), int(match.group(2))
        if 0 < last - first <= MAX_LIFESPAN:
            return first, last
    return None, None


def _parse_candidate_from_words(
    words: list[str], role: str = "subject", source: str = "title"
) -> Candidate | None:
    """Build a Candidate from clean name tokens."""
    if not words or len(words) > 5:
        return None
    if len(words) == 1:
        return Candidate(surname=words[0], role=role, source=source)
    if len(words) == 2:
        return Candidate(given=words[0], surname=words[1], role=role, source=source)
    return Candidate(
        given=words[0],
        middle=" ".join(words[1:-1]),
        surname=words[-1],
        role=role,
        source=source,
    )


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """
    Extract candidate persons named in the Internet Archive item.

    Parses book titles, descriptions, and creators.
    """
    found: list[Candidate] = []
    seen: set[tuple[str, str, str]] = set()

    def add_candidate(cand: Candidate | None) -> None:
        if cand is None:
            return
        key = (cand.given.casefold(), cand.middle.casefold(), cand.surname.casefold())
        if not any(key):
            return
        if key not in seen:
            seen.add(key)
            found.append(cand)

    title = str(parsed.get("title") or "")
    descriptions = [str(d) for d in (parsed.get("description") or []) if str(d).strip()]
    combined_text = f"{title} {' '.join(descriptions)}"

    # A lifetime in the title like (1809-1865); the years come only from the
    # item, never from the person searched for, so they are real evidence.
    birth_yr, death_yr = lifespan_from_text(combined_text)

    # Check query names in title or description
    if query is not None:
        given = (query.given or "").strip()
        middle = (query.middle or "").strip()
        for surname in query.surnames:
            surname = (surname or "").strip()
            if not surname:
                continue
            name_pat = rf"\b{re.escape(given)}(?:\s+{re.escape(middle)})?\s+{re.escape(surname)}\b"
            if given and re.search(name_pat, combined_text, re.IGNORECASE):
                cand = Candidate(
                    given=given,
                    middle=middle,
                    surname=surname,
                    birth_year=birth_yr,
                    death_year=death_yr,
                    role="subject",
                    source="match",
                )
                add_candidate(cand)

    # Patterns like "descendants of Samuel Lincoln", "ancestors of John Smith", "genealogy of John Davis"
    for m in re.finditer(
        r"(?i:\b(?:descendants|ancestors|genealogy|lineage|family|account|biography)\s+(?:of\s+)?)([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        combined_text,
    ):
        name_str = m.group(1)
        words = _clean_words(name_str)
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="title"
        )
        if headline_cand:
            if birth_yr:
                headline_cand.birth_year = birth_yr
            if death_yr:
                headline_cand.death_year = death_yr
            add_candidate(headline_cand)

    # Creators / Authors
    org_words = {
        "society",
        "association",
        "committee",
        "church",
        "library",
        "mass",
        "conn",
        "pa",
        "ny",
        "va",
        "ohio",
        "md",
        "dept",
        "department",
        "town",
        "city",
        "state",
        "from",
        "old",
        "catalog",
    }
    for creator in parsed.get("creators") or []:
        c_words = _clean_words(creator)
        if len(c_words) >= 2 and not any(w.casefold() in org_words for w in c_words):
            c_cand = _parse_candidate_from_words(
                c_words, role="author", source="creator"
            )
            add_candidate(c_cand)

    # Only the surname is in the item (a family history): keep it as a lead,
    # marked so it scores below items that name the person.
    if query is not None and any(query.surnames):
        for s in query.surnames:
            if s and re.search(rf"\b{re.escape(s)}\b", combined_text, re.IGNORECASE):
                query_cand = Candidate(
                    surname=s,
                    role="query",
                    source="item",
                    surname_only=True,
                )
                add_candidate(query_cand)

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
    if candidate.surname_only:
        return score_surname_only(query, candidate), False
    rec_cand = record_candidate(candidate)
    res: RecordScore = score_record(query, rec_cand)
    return res.score, res.compared_years


def score_surname_only(query: RecordQuery, candidate: Candidate) -> float:
    """Score an item that names only the surname, capped by SURNAME_ONLY_FACTOR."""
    rec_cand = record_candidate(candidate)
    return round(score_record(query, rec_cand).score * SURNAME_ONLY_FACTOR, 1)


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the record."""
    candidates = candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    # An item that names someone is judged on that name, even when the years
    # disagree; the surname-only lead is used only when no one is named.
    named = [cand for cand in candidates if not cand.surname_only]
    if named:
        candidates = named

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
    if result.candidate.surname_only:
        return f"{pct} ({_('surname only')})"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
