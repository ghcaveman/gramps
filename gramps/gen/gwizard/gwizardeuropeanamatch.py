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
Identify persons named in Europeana cultural heritage items and records,
scoring how closely each matches a target Gramps person.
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

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {
    "mr",
    "mrs",
    "miss",
    "ms",
    "dr",
    "rev",
    "hon",
    "col",
    "gen",
    "capt",
    "judge",
    "sir",
    "lord",
    "lady",
}
_YEARS = re.compile(r"\b(1[4-9]\d\d|20\d\d)\b")
_YEAR_RANGE = re.compile(r"\b(1[4-9]\d\d|20\d\d)\s*[-–]\s*(1[4-9]\d\d|20\d\d)\b")


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person named in a Europeana item."""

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
    Extract candidate persons named in the Europeana item.

    Parses titles, creators, and descriptions.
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

    item_year = parsed.get("year")
    title = str(parsed.get("title") or "")
    descriptions = [str(d) for d in (parsed.get("description") or []) if str(d).strip()]
    combined_text = f"{title} {' '.join(descriptions)}"

    yr_m = _YEAR_RANGE.search(combined_text)
    birth_yr = int(yr_m.group(1)) if yr_m else None
    death_yr = int(yr_m.group(2)) if yr_m else None

    countries = parsed.get("country") or []
    place_str = ", ".join(str(c) for c in countries if str(c).strip())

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
                    birth_year=birth_yr or query.birth_year,
                    death_year=death_yr or query.death_year,
                    role="subject",
                    source="match",
                    place=place_str,
                )
                add_candidate(cand)

    # Patterns like "Portrait of Johann Sebastian Bach", "Letter of Napoleon Bonaparte"
    for m in re.finditer(
        r"(?i:\b(?:portrait|photograph|picture|painting|papers|letters?|correspondence|memoir|biography)\s+(?:of|de|von|van|d')\s+)([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        combined_text,
    ):
        name_str = m.group(1)
        words = _clean_words(name_str)
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="title"
        )
        if headline_cand:
            headline_cand.place = place_str
            if birth_yr:
                headline_cand.birth_year = birth_yr
            if death_yr:
                headline_cand.death_year = death_yr
            add_candidate(headline_cand)

    # Creators
    org_words = {
        "museum",
        "archive",
        "archives",
        "library",
        "bibliothèque",
        "nationale",
        "national",
        "rijksmuseum",
        "gallery",
        "association",
        "society",
        "church",
        "department",
    }
    for creator in parsed.get("creators") or []:
        c_words = _clean_words(creator)
        if len(c_words) >= 2 and not any(w.casefold() in org_words for w in c_words):
            c_cand = _parse_candidate_from_words(
                c_words, role="creator", source="creator"
            )
            if c_cand:
                c_cand.place = place_str
                add_candidate(c_cand)

    # If the target query's surname appears in the title or description
    if query is not None and any(query.surnames):
        for s in query.surnames:
            if s and re.search(rf"\b{re.escape(s)}\b", combined_text, re.IGNORECASE):
                query_cand = Candidate(
                    given=query.given,
                    middle=query.middle,
                    surname=s,
                    birth_year=birth_yr,
                    death_year=death_yr,
                    role="query",
                    source="item",
                    place=place_str,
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
    rec_cand = record_candidate(candidate)
    res: RecordScore = score_record(query, rec_cand)
    return res.score, res.compared_years


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the record."""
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
