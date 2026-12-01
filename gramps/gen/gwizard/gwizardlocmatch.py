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
Identify persons named in Chronicling America (Library of Congress) newspaper
records and score how closely each matches a target Gramps person.

Historic newspaper articles mention individuals across varied contexts:
obituaries, death notices, marriage announcements, legal notices, and news
reports. This module parses names, estimated vital years, and geographic
locations from newspaper titles, metadata, and OCR excerpts, scoring them
against the open Family Tree.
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
_TITLES = {"mr", "mrs", "miss", "ms", "dr", "rev", "hon", "col", "gen", "capt", "judge"}
_YEARS = re.compile(r"\b(1[6-9]\d\d|20\d\d)\b")
_AGE_PATTERN = re.compile(
    r"\b(?:aged?|age of)\s+(\d{1,3})(?:\s*years?)?\b", re.IGNORECASE
)
_BORN_PATTERN = re.compile(
    r"\bborn\b(?:\s+in)?\s+(?:about\s+|around\s+|ca\.?\s*)?(1[6-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)
_DIED_PATTERN = re.compile(
    r"\bdied\b(?:\s+in)?\s+(?:about\s+|around\s+|ca\.?\s*)?(1[6-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person mentioned in a newspaper page or article."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""

    def display(self) -> str:
        """Return the name formatted as 'Surname, Given Middle'."""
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
    """Split text into words, removing honorifics, punctuation, and suffixes."""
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
    """Return the first 4-digit calendar year found in text, or None."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def _parse_candidate_from_words(
    words: list[str], role: str = "subject", source: str = "article"
) -> Candidate | None:
    """Build a Candidate from a list of clean name tokens (Given [Middle...] Surname)."""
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
    Extract candidate persons named in the Chronicling America record.

    Looks into OCR text snippets, headlines, and parsed title fields. If a
    target query is supplied, names matching query components are prioritized.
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

    article_year = parsed.get("year")
    if not article_year:
        date_str = str(parsed.get("date_str") or parsed.get("date") or "")
        article_year = extract_year_from_text(date_str)

    places = [
        str(p).strip()
        for p in (parsed.get("city") or []) + (parsed.get("state") or [])
        if str(p).strip()
    ]
    place_str = ", ".join(places)

    text_blobs: list[str] = []
    for snippet_item in parsed.get("ocr_text") or []:
        if isinstance(snippet_item, str):
            text_blobs.append(snippet_item)
    for desc_item in parsed.get("description") or []:
        if isinstance(desc_item, str):
            text_blobs.append(desc_item)

    combined_text = " ".join(text_blobs)

    # If a query is provided, check for direct occurrences of the query name in text
    if query is not None:
        given = (query.given or "").strip()
        middle = (query.middle or "").strip()
        for surname in query.surnames:
            surname = (surname or "").strip()
            if not surname:
                continue
            name_pattern = rf"\b{re.escape(given)}(?:\s+{re.escape(middle)})?\s+{re.escape(surname)}\b"
            if given and re.search(name_pattern, combined_text, re.IGNORECASE):
                cand = Candidate(
                    given=given,
                    middle=middle,
                    surname=surname,
                    role="subject",
                    source="ocr",
                    place=place_str,
                )
                if article_year:
                    age_m = _AGE_PATTERN.search(combined_text)
                    if age_m:
                        cand.birth_year = article_year - int(age_m.group(1))
                        cand.death_year = article_year
                    born_m = _BORN_PATTERN.search(combined_text)
                    if born_m:
                        cand.birth_year = int(born_m.group(1))
                    died_m = _DIED_PATTERN.search(combined_text)
                    if died_m:
                        cand.death_year = int(died_m.group(1))
                    elif re.search(
                        r"\b(?:death|died|funeral|assassinated|passed away)\b",
                        combined_text,
                        re.IGNORECASE,
                    ):
                        cand.death_year = article_year
                add_candidate(cand)

    # Search for common obituary and marriage headline phrases:
    # "Death of John Smith", "Obituary of Mary White", "Marriage of William Jones"
    for m in re.finditer(
        r"(?i:\b(?:death|obituary|funeral|marriage|wedding)\s+(?:of\s+)?)([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        combined_text,
    ):
        name_str = m.group(1)
        words = _clean_words(name_str)
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="headline"
        )
        if headline_cand:
            headline_cand.place = place_str
            if article_year and "death" in m.group(0).lower():
                headline_cand.death_year = article_year
            add_candidate(headline_cand)

    # If no candidate was found from text, but query name is present in article title/text
    if not found and query is not None:
        query_cand = Candidate(
            given=query.given,
            middle=query.middle,
            surname=query.surnames[0] if query.surnames else "",
            role="query",
            source="newspaper",
            place=place_str,
        )
        if article_year:
            query_cand.death_year = article_year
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
    """Score one candidate against the query (0.0 to 100.0)."""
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
    """Format the match score for display in tables and reports."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
