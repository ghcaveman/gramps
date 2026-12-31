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
Score how closely a FamilySearch profile matches the target person, for the
Match column of the FamilySearch search window and the GWizard Record Scan.

The scoring itself (weights, name similarity, year fading) is shared with
the other GWizard record sources and lives in gwizard_base.py; this module
turns a FamilySearch search result into a RecordCandidate. The profile you
looked up by FamilySearch ID is a 100% match whatever its details say.
"""

# ------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any

# ------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    parent_similarity,
    record_match_text,
    score_record,
    sharpened,
    year_range,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    PLACEHOLDER_GIVENS,
    is_surname,
    split_given_names,
)

_ = glocale.translation.sgettext

__all__ = [
    "ID_MATCH_SORT_SCORE",
    "candidate_from_result",
    "id_match_text",
    "known_given",
    "known_surname",
    "match_text",
    "relatives_text",
    "score_result",
    "score_with_relatives",
]

# The sort value of the profile looked up by its FamilySearch ID: above any
# scored result (at most 100), so it stays first when sorted by Match.
ID_MATCH_SORT_SCORE = 101.0

_YEAR = re.compile(r"\b(\d{4})\b")

# Words after a surname that are not part of it.
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "esq", "md", "phd"})
# Words that belong to the surname after them, and are not one alone.
_PARTICLES = frozenset(
    "da das de del della den der di do dos du e el i la las le les los "
    "mac mc san santa st ten ter van von y zu".split()
)


# ------------------------------------------------------------
#
# Results
#
# ------------------------------------------------------------
def _year(text: str) -> int | None:
    """Return the first four-digit year in a date or lifespan, else None."""
    match = _YEAR.search(text or "")
    return int(match.group(1)) if match else None


def _life_years(life: str) -> tuple[int | None, int | None]:
    """
    Return the (birth, death) years of a lifespan such as "1809-1865",
    "1809-" or "1900".
    """
    if not life:
        return None, None
    parts = life.split("-", 1)
    birth = _year(parts[0])
    death = _year(parts[1]) if len(parts) > 1 else None
    return birth, death


def _without_suffix(words: list[str]) -> list[str]:
    """Return a name's words without a "Jr.", "III" or the like at the end."""
    words = list(words)
    while len(words) > 1 and words[-1].strip(".,").casefold() in _SUFFIXES:
        words.pop()
    return words


def _surname_choices(surname: str) -> list[str]:
    """
    Return the surnames a result can match by: the whole surname, then each
    surname in a double one, since a tree often has only one of the two
    ("García" for "García López"). Particles do not stand alone.
    """
    words = [word.strip(",") for word in _without_suffix(surname.split())]
    choices = [" ".join(words)] if words else []
    choices += [word for word in words if word.strip(".").casefold() not in _PARTICLES]
    return list(dict.fromkeys(choice for choice in choices if choice))


def _split_name(res: dict[str, Any]) -> tuple[list[str], str]:
    """
    Return the given names and the surname of a search result, as
    FamilySearch divides them. When it does not, the last word that is not a
    suffix is the surname, and a name of one word is a given name.
    """
    if res.get("given") or res.get("surname"):
        return str(res.get("given") or "").split(), str(res.get("surname") or "")
    words = _without_suffix(str(res.get("name") or "").split())
    if len(words) < 2:
        return words, ""
    return words[:-1], words[-1]


def known_given(given: str) -> str:
    """Return given names without nicknames, or "" for one like "Unknown"."""
    words, _nicknames = split_given_names(given)
    if not words or words[0].strip(".,").casefold() in PLACEHOLDER_GIVENS:
        return ""
    return " ".join(words) if is_surname(words[0]) else ""


def known_surname(surname: str) -> str:
    """Return a surname, or "" for a placeholder such as "Unknown"."""
    clean = " ".join(str(surname or "").split())
    return clean if is_surname(clean) else ""


def _parents(res: dict[str, Any], other_gender: str) -> list[str]:
    """Return the given names of a result's parents not of this gender."""
    return [
        parent.get("given") or ""
        for parent in res.get("parents") or []
        if parent.get("gender") != other_gender
    ]


def relatives_text(res: dict[str, Any], kind: str) -> str:
    """Return the names of a result's "parents" or "spouses" for a column."""
    return "; ".join(relative["name"] for relative in res.get(kind) or [])


def candidate_from_result(res: dict[str, Any]) -> RecordCandidate:
    """
    Return the matching parts of a FamilySearch search result: the name (the
    first given name, the rest as middle names, and the surname), birth and
    death years and gender. The years come from the birth and death dates,
    or else the lifespan.
    """
    givens, surname = _split_name(res)
    given = givens[0] if givens else ""
    middle = " ".join(givens[1:])
    surnames = _surname_choices(surname)

    life_birth, life_death = _life_years(str(res.get("life") or ""))
    birth = _year(str(res.get("birth_date") or "")) or life_birth
    death = _year(str(res.get("death_date") or "")) or life_death

    return RecordCandidate(
        given=given,
        middle=middle,
        surnames=surnames,
        birth_years=year_range(birth),
        death_years=year_range(death),
        gender=str(res.get("gender") or "").strip().casefold(),
        father_given=next(iter(_parents(res, "female")), ""),
        mother_given=next(iter(_parents(res, "male")), ""),
    )


# ------------------------------------------------------------
#
# Scoring
#
# ------------------------------------------------------------
def score_result(query: RecordQuery, res: dict[str, Any]) -> RecordScore:
    """
    Return how well a FamilySearch result matches the target, from 0 to
    100. Only the parts both sides have count towards the score.
    """
    return score_record(query, candidate_from_result(res))


# What each relative both sides have counts for, beside the 100 of the
# person's own details (as a parent does at the scan's parent match levels).
RELATIVE_WEIGHT = 15.0


def score_with_relatives(query: RecordQuery, res: dict[str, Any]) -> RecordScore:
    """
    Return score_result with the father, mother and a spouse counted too,
    each only when both sides have one. They are compared by first given
    name: a woman may be under her maiden or her married surname.
    """
    result = score_result(query, res)
    spouses = [spouse.get("given") or "" for spouse in res.get("spouses") or []]
    pairs = [
        ([query.father_first_name], _parents(res, "female")),
        ([query.mother_first_name], _parents(res, "male")),
        ([given for given, _surname in query.spouses], spouses),
    ]
    points = 0.0
    compared = 0
    for wanted, found in pairs:
        wanted = [name for name in wanted if name.strip()]
        found = [name for name in found if name.strip()]
        if wanted and found:
            compared += 1
            points += max(
                sharpened(parent_similarity(first, second))
                for first in wanted
                for second in found
            )
    if not compared:
        return result
    total = (result.score + RELATIVE_WEIGHT * points) / (
        100.0 + RELATIVE_WEIGHT * compared
    )
    return RecordScore(round(total * 100.0, 1), result.compared_years)


def match_text(result: RecordScore) -> str:
    """Return the Match column text, such as "92%" or "92% (name only)"."""
    return record_match_text(result)


def id_match_text() -> str:
    """Return the Match column text for the profile looked up by its ID."""
    return _("100% (FamilySearch ID)")
