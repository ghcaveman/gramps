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

"""Normalization helpers for Canadiana and Héritage searches."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import re
import unicodedata

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery

_PLACEHOLDER_SURNAMES = {"unknown", "unk", "?", "none", "n/a", "nn", "inconnu"}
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
    "enfant",
    "anonyme",
)

# Common French-Canadian dit-name and particle patterns
_DIT_NAME_RE = re.compile(r"\s+(?:dit|dite)\s+([A-Za-zÀ-ÿ]+)", re.IGNORECASE)
_PARTICLE_RE = re.compile(
    r"^(de\s+la|de\s+l'|du|des|de|d'|le|la|les|saint|st-?|ste-?)\s+",
    re.IGNORECASE,
)


# ------------------------------------------------------------
#
# CanadianaSearchPlan
#
# ------------------------------------------------------------
@dataclass
class CanadianaSearchPlan:
    """Thread-safe normalized search plan for Canadiana queries."""

    given: str = ""
    middle: str = ""
    nicknames: list[str] = field(default_factory=list)
    surnames: list[str] = field(default_factory=list)
    birth_year: int | None = None
    death_year: int | None = None
    places: list[str] = field(default_factory=list)
    date_spread: int = 5
    skip: bool = False


def strip_accents(text: str) -> str:
    """Remove diacritics/accents from text for flexible matching."""
    norm = unicodedata.normalize("NFD", text)
    return "".join(c for c in norm if unicodedata.category(c) != "Mn")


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


def expand_canadian_surname_variants(raw_surnames: list[str]) -> list[str]:
    """Expand dit-names, particles, and unaccented variants for French-Canadian surnames."""
    variants: list[str] = []

    def add_variant(value: str) -> None:
        """Add a surname variant unless empty, placeholder, or already present."""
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

        # Unaccented version
        unaccented = strip_accents(clean)
        if unaccented != clean:
            add_variant(unaccented)

        # Dit name extraction (e.g. "Tremblay dit Keronack" -> "Tremblay", "Keronack")
        dit_match = _DIT_NAME_RE.search(clean)
        if dit_match:
            dit_surname = dit_match.group(1).strip()
            add_variant(dit_surname)
            core_part = clean[: dit_match.start()].strip()
            if core_part:
                add_variant(core_part)

        # Particle handling (e.g. "de la Durantaye" -> "Durantaye")
        part_match = _PARTICLE_RE.match(clean)
        if part_match:
            core = clean[part_match.end() :].strip()
            add_variant(core)

    return variants


def build_search_plan(
    query: RecordQuery,
    date_spread: int = 5,
) -> CanadianaSearchPlan:
    """Build a normalized CanadianaSearchPlan from a RecordQuery."""
    plan = CanadianaSearchPlan(date_spread=date_spread)

    first_given, middle, nicknames = clean_given_and_nicknames(
        query.given, getattr(query, "middle", "")
    )
    if first_given.lower() in _PLACEHOLDER_GIVENS:
        first_given = ""

    plan.given = first_given
    plan.middle = middle or getattr(query, "middle", "")
    plan.nicknames = nicknames

    all_surnames = list(query.surnames)
    plan.surnames = expand_canadian_surname_variants(all_surnames)

    if not plan.surnames and not plan.given:
        plan.skip = True
        return plan

    plan.birth_year = query.birth_year
    plan.death_year = query.death_year

    if hasattr(query, "places"):
        plan.places = list(getattr(query, "places") or [])

    return plan
