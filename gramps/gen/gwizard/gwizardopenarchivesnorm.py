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

"""Normalization helpers for Open Archives genealogy and record searches."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import re

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery

_PLACEHOLDER_SURNAMES = {"unknown", "unk", "?", "none", "n/a", "nn", "n.n."}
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
    "onbekend",
    "levenloos",
)

_DUTCH_PARTICLES = (
    "van",
    "de",
    "den",
    "der",
    "het",
    "'t",
    "ter",
    "te",
    "ten",
    "van de",
    "van den",
    "van der",
    "in 't",
    "op 't",
)

_PARTICLE_RE = re.compile(
    r"^(van\s+de|van\s+den|van\s+der|in\s+'t|op\s+'t|van|de|den|der|het|ter|te|ten|mc|mac|o'|di|de|da|del|della|von|le|la)\s+",
    re.IGNORECASE,
)


# ------------------------------------------------------------
#
# OpenArchivesSearchPlan
#
# ------------------------------------------------------------
@dataclass
class OpenArchivesSearchPlan:
    """Thread-safe normalized search plan built from a RecordQuery."""

    given: str = ""
    middle: str = ""
    nicknames: list[str] = field(default_factory=list)
    surnames: list[str] = field(default_factory=list)
    birth_year: int | None = None
    death_year: int | None = None
    date_spread: int = 2
    partner_given: str = ""
    partner_surname: str = ""
    skip: bool = False


def clean_given_and_nicknames(
    raw_given: str, raw_nick: str = ""
) -> tuple[str, str, list[str]]:
    """Split given names and extract nicknames written in quotes or parentheses."""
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
    """Remove placeholder markers and expand surname prefix variants."""
    variants: list[str] = []

    def add_variant(value: str) -> None:
        """Add a surname variant unless empty, placeholder, or repeat."""
        variant = value.strip()
        if (
            variant
            and variant.lower() not in _PLACEHOLDER_SURNAMES
            and variant not in variants
        ):
            variants.append(variant)

    for raw in raw_surnames:
        clean = (raw or "").strip()
        if not clean:
            continue
        add_variant(clean)

        # Handle particles e.g. "van der Berg" -> "Berg", "van der Berg"
        match = _PARTICLE_RE.match(clean)
        if match:
            core = clean[match.end() :].strip()
            add_variant(core)

    return variants


def build_search_plan(
    query: RecordQuery,
    date_spread: int = 2,
) -> OpenArchivesSearchPlan:
    """Build a normalized OpenArchivesSearchPlan from a RecordQuery."""
    plan = OpenArchivesSearchPlan(date_spread=date_spread)

    first_given, middle, nicknames = clean_given_and_nicknames(
        query.given, getattr(query, "middle", "")
    )
    if first_given.lower() in _PLACEHOLDER_GIVENS:
        first_given = ""

    plan.given = first_given
    plan.middle = middle or getattr(query, "middle", "")
    plan.nicknames = nicknames

    all_surnames = list(query.surnames)
    plan.surnames = expand_surname_variants(all_surnames)

    if not plan.surnames and not plan.given:
        plan.skip = True
        return plan

    plan.birth_year = query.birth_year
    plan.death_year = query.death_year

    if hasattr(query, "partner_given"):
        plan.partner_given = getattr(query, "partner_given") or ""
    if hasattr(query, "partner_surname"):
        plan.partner_surname = getattr(query, "partner_surname") or ""

    return plan
