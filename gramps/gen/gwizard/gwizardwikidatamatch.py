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
Score how closely a Wikidata entity matches the target person, for the
Match column of the Wikidata search window and the GWizard Record Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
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

LOG = logging.getLogger(__name__)

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "candidate_from_entity",
    "extract_years_from_description",
    "extract_years_from_time_claim",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "score_entity",
    "sounds_alike",
]

_YEAR_RANGE_RE = re.compile(
    r"\b(?:[bB]orn\s+)?(\d{3,4})\s*(?:–|-|to)\s*(?:[dD]ied\s+)?(\d{3,4})\b"
)
_BORN_YEAR_RE = re.compile(r"\b(?:born|b\.)\s*(\d{3,4})\b", re.IGNORECASE)
_DIED_YEAR_RE = re.compile(r"\b(?:died|d\.)\s*(\d{3,4})\b", re.IGNORECASE)


# ------------------------------------------------------------
#
# Time claim and text date parsing
#
# ------------------------------------------------------------
def extract_years_from_time_claim(
    claims: list[dict[str, Any]] | None,
) -> tuple[int, int] | None:
    """
    Extract (start_year, end_year) from a Wikidata time property claim list.

    :param claims: List of claim dicts (e.g. from entity['claims']['P569']).
    :returns: Tuple of (min_year, max_year) or None.
    """
    if not claims or not isinstance(claims, list):
        return None
    for claim in claims:
        mainsnak = claim.get("mainsnak") or {}
        datavalue = mainsnak.get("datavalue") or {}
        if datavalue.get("type") == "time":
            val = datavalue.get("value") or {}
            time_str = str(val.get("time") or "")
            precision = val.get("precision", 11)
            # time_str is typically '+1732-02-22T00:00:00Z'
            m = re.match(r"^[+-]?(\d+)", time_str)
            if not m:
                continue
            year = int(m.group(1))
            if precision == 8:
                # Decade precision (e.g. 1730s)
                start = (year // 10) * 10
                return start, start + 9
            if precision == 7:
                # Century precision
                start = ((year - 1) // 100) * 100 + 1
                return start, start + 99
            return year, year
    return None


def extract_years_from_description(
    desc: str,
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """
    Parse birth and death years from an entity description string (e.g. '(1732–1799)').

    :param desc: Text description.
    :returns: Tuple of (birth_years, death_years).
    """
    text = (desc or "").strip()
    if not text:
        return None, None

    m_range = _YEAR_RANGE_RE.search(text)
    if m_range:
        b_yr = int(m_range.group(1))
        d_yr = int(m_range.group(2))
        return (b_yr, b_yr), (d_yr, d_yr)

    b_years = None
    d_years = None

    m_b = _BORN_YEAR_RE.search(text)
    if m_b:
        b_yr = int(m_b.group(1))
        b_years = (b_yr, b_yr)

    m_d = _DIED_YEAR_RE.search(text)
    if m_d:
        d_yr = int(m_d.group(1))
        d_years = (d_yr, d_yr)

    return b_years, d_years


# ------------------------------------------------------------
#
# Candidate builder
#
# ------------------------------------------------------------
def candidate_from_entity(entity: dict[str, Any]) -> RecordCandidate:
    """
    Build a RecordCandidate from a Wikidata search result or full entity dict.

    :param entity: Wikidata entity dictionary.
    :returns: RecordCandidate suitable for score_record.
    """
    label = ""
    label_obj = entity.get("labels")
    if isinstance(label_obj, dict):
        label = str(
            label_obj.get("en", {}).get("value")
            or next(
                (v.get("value") for v in label_obj.values() if isinstance(v, dict)), ""
            )
            or ""
        )
    if not label:
        label = str(entity.get("label") or entity.get("name") or "")

    aliases: list[str] = []
    alias_obj = entity.get("aliases")
    if isinstance(alias_obj, dict):
        en_aliases = alias_obj.get("en") or []
        for item in en_aliases:
            if isinstance(item, dict) and item.get("value"):
                aliases.append(str(item["value"]))
    elif isinstance(alias_obj, list):
        for item in alias_obj:
            if isinstance(item, str):
                aliases.append(item)
            elif isinstance(item, dict) and item.get("value"):
                aliases.append(str(item["value"]))

    desc = ""
    desc_obj = entity.get("descriptions")
    if isinstance(desc_obj, dict):
        desc = str(desc_obj.get("en", {}).get("value") or "")
    if not desc:
        desc = str(entity.get("description") or "")

    claims = entity.get("claims") or {}

    b_years = extract_years_from_time_claim(claims.get("P569"))
    d_years = extract_years_from_time_claim(claims.get("P570"))

    if not b_years or not d_years:
        desc_b, desc_d = extract_years_from_description(desc)
        if not b_years:
            b_years = desc_b
        if not d_years:
            d_years = desc_d

    gender = ""
    gender_claims = claims.get("P21") or []
    for g_claim in gender_claims:
        snak = g_claim.get("mainsnak") or {}
        val = (snak.get("datavalue") or {}).get("value") or {}
        gid = val.get("id")
        if gid == "Q6581097":
            gender = "male"
            break
        if gid == "Q6581072":
            gender = "female"
            break

    # Parse given and surnames
    given = ""
    middle = ""
    surnames: list[str] = []

    # Check for pre-resolved label attributes on entity if available
    fn_val = entity.get("given_name")
    if fn_val:
        given = str(fn_val).strip()
    sn_val = entity.get("family_name")
    if sn_val:
        surnames.append(str(sn_val).strip())

    if not given or not surnames:
        # Fall back to splitting label: "Given [Middle...] Surname"
        tokens = [t.strip() for t in label.split() if t.strip()]
        if len(tokens) == 1:
            if not given:
                given = tokens[0]
        elif len(tokens) == 2:
            if not given:
                given = tokens[0]
            if not surnames:
                surnames.append(tokens[1])
        elif len(tokens) >= 3:
            if not given:
                given = tokens[0]
            if not middle:
                middle = " ".join(tokens[1:-1])
            if not surnames:
                surnames.append(tokens[-1])

    for alias in aliases:
        a_tokens = [t.strip() for t in alias.split() if t.strip()]
        if len(a_tokens) > 1 and a_tokens[-1] not in surnames:
            surnames.append(a_tokens[-1])

    candidate = RecordCandidate(
        given=given,
        middle=middle,
        surnames=surnames,
        birth_years=b_years,
        death_years=d_years,
        gender=gender,
    )

    if hasattr(candidate, "father_given"):
        candidate.father_given = str(entity.get("father_given") or "")
        candidate.mother_given = str(entity.get("mother_given") or "")

    return candidate


# ------------------------------------------------------------
#
# Scoring
#
# ------------------------------------------------------------
def score_entity(query: RecordQuery, entity: dict[str, Any]) -> RecordScore:
    """
    Score how well a Wikidata entity matches the target query, from 0 to 100.

    :param query: RecordQuery describing the target person.
    :param entity: Wikidata entity dictionary.
    :returns: RecordScore representing match confidence.
    """
    return score_record(query, candidate_from_entity(entity))


def match_text(result: RecordScore) -> str:
    """
    Format match score text for the dialog and scan views (e.g. '95%').

    :param result: RecordScore.
    :returns: String representation.
    """
    return record_match_text(result)
