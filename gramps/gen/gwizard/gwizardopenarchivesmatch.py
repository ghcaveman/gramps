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
Score how closely an Open Archives record or profile matches the target person.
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
    "event_kind",
    "is_principal",
    "record_key",
    "score_openarchives_record",
    "sounds_alike",
]

_YEAR = re.compile(r"(\d{4})")

# The kinds of event Open Archives names, in English and Dutch.
_EVENT_WORDS = (
    ("birth", ("birth", "geboorte")),
    ("death", ("death", "overlijden")),
    ("marriage", ("marriage", "huwelijk")),
    ("baptism", ("baptism", "doop")),
    ("burial", ("burial", "begrafenis", "begraven")),
)
# Whom each kind of event is about. Anyone else on the record (a father, a
# mother, a witness) is only named on it: the event is not theirs.
_PRINCIPALS = {
    "birth": {"child", "kind"},
    "baptism": {"child", "kind", "baptized", "dopeling"},
    "death": {"deceased", "overledene"},
    "burial": {"deceased", "overledene", "buried", "begravene"},
    "marriage": {"bride", "groom", "bruid", "bruidegom"},
}
# Words that start a Dutch surname ("Jan van der Berg").
_SURNAME_PARTICLES = {
    "van",
    "de",
    "den",
    "der",
    "het",
    "'t",
    "ter",
    "te",
    "ten",
    "in",
    "op",
}


def event_kind(record: dict[str, Any]) -> str:
    """Return the record's kind of event: a key of _PRINCIPALS, or ''."""
    text = str(record.get("eventtype") or "").casefold()
    for kind, words in _EVENT_WORDS:
        if any(word in text for word in words):
            return kind
    return ""


def is_principal(record: dict[str, Any]) -> bool:
    """
    Return whether the record's event is this person's own, rather than, say,
    their child's birth. A record that gives no role counts as their own.
    """
    role = str(record.get("relationtype") or "").strip().casefold()
    return not role or role in _PRINCIPALS.get(event_kind(record), set())


def record_key(record: dict[str, Any]) -> str:
    """
    Return the "archive:identifier" key Open Archives needs to show a record
    again. Search results give the two parts separately.
    """
    ident = str(record.get("identifier") or "").strip()
    archive = str(record.get("archive_code") or "").strip()
    if ident and archive and ":" not in ident:
        return f"{archive}:{ident}"
    return ident or str(record.get("pid") or "").strip()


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
    start = len(parts) - 1
    while start > 0 and parts[start - 1].casefold() in _SURNAME_PARTICLES:
        start -= 1
    return " ".join(parts[:start]), " ".join(parts[start:])


def candidate_from_record(record: dict[str, Any]) -> RecordCandidate:
    """Construct a RecordCandidate from an Open Archives record dictionary."""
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

    # Dates. The event's date is the person's birth or death only when the
    # event is one, and is their own.
    kind = event_kind(record) if is_principal(record) else ""
    event_date = record.get("eventdate")
    birth_years = extract_years(
        record.get("birth_date")
        or record.get("birth_year")
        or record.get("birth")
        or (event_date if kind in ("birth", "baptism") else None)
    )
    death_years = extract_years(
        record.get("death_date")
        or record.get("death_year")
        or record.get("death")
        or (event_date if kind in ("death", "burial") else None)
    )

    return RecordCandidate(
        given=given_name,
        surnames=surnames,
        birth_years=birth_years,
        death_years=death_years,
    )


def score_openarchives_record(
    record: dict[str, Any], query: RecordQuery
) -> RecordScore:
    """Score an Open Archives record against a target person RecordQuery."""
    candidate = candidate_from_record(record)
    return score_record(query, candidate)


def match_text(score: RecordScore) -> str:
    """Return a short summary text describing a match score."""
    return record_match_text(score)
