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

"""Normalization helpers for Wikidata entity searches and identifiers."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery

LOG = logging.getLogger(__name__)

_QID_RE = re.compile(r"^Q\d+$", re.IGNORECASE)
_URL_QID_RE = re.compile(r"wikidata\.org/(?:wiki|entity)/(Q\d+)", re.IGNORECASE)

_PLACEHOLDER_SURNAMES = {"unknown", "unk", "?", "none", "n/a", "nn"}
_PLACEHOLDER_GIVENS = (
    "unknown",
    "child",
    "baby",
    "infant",
    "son",
    "daughter",
    "boy",
    "girl",
    "stillborn",
)

_PARTICLE_RE = re.compile(
    r"^(Mc|Mac|O|Di|De|Da|Del|Della|Van|Von|Le|La)\s+([A-Za-z])", re.I
)


# ------------------------------------------------------------
#
# Wikidata Q-Identifier utilities
#
# ------------------------------------------------------------
def is_wikidata_qid(value: str) -> bool:
    """
    Check if a string matches the standard Wikidata QID pattern (e.g. 'Q23').

    :param value: String to test.
    :returns: True if value is a valid QID.
    """
    return bool(_QID_RE.match((value or "").strip()))


def extract_wikidata_qid(value: str) -> str:
    """
    Extract a bare Wikidata QID from a QID string, entity URL, or formatted text.

    :param value: Input string (e.g. 'Q23', 'https://www.wikidata.org/wiki/Q23').
    :returns: Uppercase QID (e.g. 'Q23'), or empty string if not found.
    """
    text = (value or "").strip()
    if not text:
        return ""
    if text.lower().startswith("wikidata:"):
        text = text.split(":", 1)[1].strip()
    m_url = _URL_QID_RE.search(text)
    if m_url:
        return m_url.group(1).upper()
    m_bare = _QID_RE.match(text)
    if m_bare:
        return text.upper()
    return ""


def wikidata_url(qid: str) -> str:
    """
    Return the canonical Wikidata entity URL for a QID.

    :param qid: Wikidata Q-identifier (e.g. 'Q23').
    :returns: Full entity URL.
    """
    clean_qid = extract_wikidata_qid(qid) or qid.strip().upper()
    return f"https://www.wikidata.org/wiki/{clean_qid}"


# ------------------------------------------------------------
#
# WikidataSearchPlan
#
# ------------------------------------------------------------
@dataclass
class WikidataSearchPlan:
    """Thread-safe normalized search plan built from a RecordQuery."""

    qid: str = ""
    given: str = ""
    middle: str = ""
    nicknames: list[str] = field(default_factory=list)
    surnames: list[str] = field(default_factory=list)
    birth_year: int | None = None
    death_year: int | None = None
    date_spread: int = 2
    gender: str = ""
    skip: bool = False


def clean_given_and_nicknames(
    raw_given: str, raw_nick: str = ""
) -> tuple[str, str, list[str]]:
    """
    Split given names and extract nicknames written in quotes or parentheses.

    :param raw_given: Given name string.
    :param raw_nick: Optional nickname string.
    :returns: Tuple of (first_name, middle_names, list_of_nicknames).
    """
    text = (raw_given or "").strip()
    nicknames: list[str] = []

    if raw_nick and raw_nick.strip():
        nicknames.append(raw_nick.strip().strip('"'))

    for match in re.finditer(r'"([^"]+)"', text):
        nickname = match.group(1).strip()
        if nickname and nickname not in nicknames:
            nicknames.append(nickname)
    text = re.sub(r'"[^"]*"', " ", text)

    for match in re.finditer(r"\(([^)]+)\)", text):
        nickname = match.group(1).strip()
        if nickname and nickname not in nicknames:
            nicknames.append(nickname)
    text = re.sub(r"\([^)]*\)", " ", text)

    tokens = [token.rstrip(".,?") for token in text.split() if token.rstrip(".,?")]
    if not tokens:
        return "", "", nicknames

    return tokens[0], " ".join(tokens[1:]), nicknames


def expand_surname_variants(raw_surnames: list[str]) -> list[str]:
    """
    Remove placeholder markers and expand surname particle variants.

    :param raw_surnames: List of raw surnames.
    :returns: List of unique cleaned surnames and variants.
    """
    variants: list[str] = []

    def add_variant(value: str) -> None:
        """Add a surname variant unless empty, placeholder or duplicate."""
        variant = value.strip()
        if (
            variant
            and variant.lower() not in _PLACEHOLDER_SURNAMES
            and variant not in variants
        ):
            variants.append(variant)

    for raw_surname in raw_surnames:
        clean = re.sub(r"[?()\"]", "", raw_surname or "").strip()
        if not clean or clean.lower() in _PLACEHOLDER_SURNAMES:
            continue
        add_variant(clean)

        match = _PARTICLE_RE.match(clean)
        if match:
            prefix, rest_first = match.group(1), match.group(2)
            tail = clean[match.end() :]
            add_variant(f"{prefix}{rest_first}{tail}")
            if prefix.lower() == "o":
                add_variant(f"O'{rest_first}{tail}")

        m_split = re.match(r"^(De|Di|Da|Del|Della|La|Le)([a-z]{3,})$", clean, re.I)
        if m_split:
            add_variant(f"{m_split.group(1)} {m_split.group(2).capitalize()}")

    return variants


def build_search_plan(query: RecordQuery) -> WikidataSearchPlan:
    """
    Build a thread-safe WikidataSearchPlan strictly from a RecordQuery.

    :param query: RecordQuery to analyze.
    :returns: Configured WikidataSearchPlan.
    """
    extracted_qid = ""
    for attr_val in getattr(query, "custom_ids", []) or []:
        qid = extract_wikidata_qid(attr_val)
        if qid:
            extracted_qid = qid
            break

    raw_given = f"{query.given} {query.middle}".strip()
    given, middle, nicknames = clean_given_and_nicknames(raw_given)
    for other in getattr(query, "other_givens", []) or []:
        if other not in nicknames:
            nicknames.append(other)
    surnames = expand_surname_variants(list(query.surnames))

    if not extracted_qid and (
        not surnames or given.lower().startswith(_PLACEHOLDER_GIVENS)
    ):
        return WikidataSearchPlan(skip=True)

    gender_low = (query.gender or "").strip().casefold()
    wikidata_gender = (
        "male" if gender_low == "male" else ("female" if gender_low == "female" else "")
    )

    return WikidataSearchPlan(
        qid=extracted_qid,
        given=given,
        middle=middle,
        nicknames=nicknames,
        surnames=surnames,
        birth_year=query.birth_year,
        death_year=query.death_year,
        date_spread=2,
        gender=wikidata_gender,
    )
