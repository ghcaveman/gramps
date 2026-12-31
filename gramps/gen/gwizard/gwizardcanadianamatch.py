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
from gramps.gen.gwizard.gwizardcanadiananorm import strip_accents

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

# What a surname and a given name found in a title are worth, out of 100: the
# weights the shared scoring gives them, with nothing for the years a reel
# covers, as those are not a person's birth or death.
TITLE_SURNAME_SCORE = 35.0
TITLE_GIVEN_SCORE = 30.0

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


def _record_names(record: dict[str, Any]) -> tuple[str, str]:
    """Return the (given name, surname) fields of a record, '' when missing."""
    given = str(record.get("given_name") or record.get("first_name") or "").strip()
    surname = str(record.get("surname") or record.get("last_name") or "").strip()
    return given, surname


def _title_has(title: str, name: str) -> bool:
    """Return whether a title has a name as whole words, whatever the accents."""
    wanted = strip_accents(name or "").casefold().strip()
    if not wanted:
        return False
    text = strip_accents(title).casefold()
    return re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", text) is not None


def title_names(record: dict[str, Any], query: RecordQuery) -> tuple[str, str]:
    """
    Return the person's (given name, surname) where the record's title has
    them, '' for each it does not. A given name counts only beside the
    surname.
    """
    title = str(record.get("title") or "")
    surname = next((name for name in query.surnames if _title_has(title, name)), "")
    if not surname:
        return "", ""
    givens = [query.given, *query.other_givens]
    return next((name for name in givens if _title_has(title, name)), ""), surname


def candidate_from_record(
    record: dict[str, Any], query: RecordQuery | None = None
) -> RecordCandidate:
    """
    Construct a RecordCandidate from a Canadiana record dictionary.

    Most records are whole reels, described only by a title. Such a record
    names a person only when its title has both the given name and the surname
    of ``query``; otherwise the candidate is empty and matches nobody.
    """
    given, surname = _record_names(record)
    if given or surname:
        return RecordCandidate(
            given=given,
            surnames=[surname] if surname else [],
            birth_years=extract_years_from_text(
                f"{record.get('title') or ''} {record.get('description', '')} "
                f"{record.get('date', '')}"
            ),
        )
    if query is not None:
        given, surname = title_names(record, query)
        if given and surname:
            return RecordCandidate(given=given, surnames=[surname])
    return RecordCandidate()


def score_canadiana_record(record: dict[str, Any], query: RecordQuery) -> RecordScore:
    """
    Score a Canadiana record against a target person RecordQuery. A record
    known only by its title earns points for the names found in it, so it
    never reaches the score of a record of the person.
    """
    if any(_record_names(record)):
        return score_record(query, candidate_from_record(record))
    given, surname = title_names(record, query)
    points = TITLE_SURNAME_SCORE if surname else 0.0
    points += TITLE_GIVEN_SCORE if given else 0.0
    return RecordScore(points, False)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
