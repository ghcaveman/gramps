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

"""Normalization helpers for Portail Antenati and Italian vital record searches."""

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

_PLACEHOLDER_SURNAMES = {
    "unknown",
    "unk",
    "?",
    "none",
    "n/a",
    "nn",
    "sconosciuto",
    "ignoto",
}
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
    "bambino",
    "infante",
    "nato morto",
)

_ITALIAN_PARTICLES = (
    "di",
    "de",
    "del",
    "della",
    "dei",
    "degli",
    "delle",
    "d'",
    "da",
    "li",
    "lo",
    "la",
)

_PARTICLE_RE = re.compile(
    r"^(dei|degli|delle|della|del|de|di|d'|da|li|lo|la)\s+",
    re.IGNORECASE,
)

_ITALIAN_GIVEN_VARIANTS: dict[str, list[str]] = {
    "giuseppe": ["Peppe", "Beppe", "Pino", "Joseph"],
    "giovanni": ["Gianni", "Nanni", "John", "Johannes"],
    "francesco": ["Franco", "Ciccio", "Francis"],
    "antonio": ["Tonino", "Nino", "Anthony"],
    "domenico": ["Mimmo", "Dominic"],
    "vincenzo": ["Enzo", "Vincent"],
    "salvatore": ["Totò", "Turi", "Sal"],
    "luigi": ["Gigio", "Gino", "Louis"],
    "maria": ["Marietta", "Mary"],
}


# ------------------------------------------------------------
#
# AntenatiSearchPlan
#
# ------------------------------------------------------------
@dataclass
class AntenatiSearchPlan:
    """Thread-safe normalized search plan for Portail Antenati queries."""

    cognome: str = ""
    nome: str = ""
    middle: str = ""
    nicknames: list[str] = field(default_factory=list)
    surnames: list[str] = field(default_factory=list)
    anno: int | None = None
    tipologia: str = ""  # nascita, matrimonio, morte
    archivio: str = ""
    comune: str = ""
    date_spread: int = 5
    skip: bool = False


def strip_accents(text: str) -> str:
    """Remove diacritics/accents from text for flexible Italian matching."""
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


def expand_italian_surname_variants(raw_surnames: list[str]) -> list[str]:
    """Expand particles and accents for Italian surnames."""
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

        # Particle handling (e.g. "Di Caprio" -> "Caprio", "Di Caprio")
        match = _PARTICLE_RE.match(clean)
        if match:
            core = clean[match.end() :].strip()
            add_variant(core)

        # Stripped accents
        unacc = strip_accents(clean)
        if unacc != clean:
            add_variant(unacc)

    return variants


def build_search_plan(
    query: RecordQuery,
    event_type: str = "",
    date_spread: int = 5,
) -> AntenatiSearchPlan:
    """Build a normalized AntenatiSearchPlan from a RecordQuery."""
    plan = AntenatiSearchPlan(date_spread=date_spread, tipologia=event_type)

    first_given, middle, nicknames = clean_given_and_nicknames(
        query.given, getattr(query, "middle", "")
    )
    if first_given.lower() in _PLACEHOLDER_GIVENS:
        first_given = ""

    plan.nome = first_given
    plan.middle = middle or getattr(query, "middle", "")
    plan.nicknames = nicknames

    all_surnames = list(query.surnames)
    plan.surnames = expand_italian_surname_variants(all_surnames)
    if plan.surnames:
        plan.cognome = plan.surnames[0]

    if not plan.cognome and not plan.nome:
        plan.skip = True
        return plan

    plan.anno = query.birth_year or query.death_year

    if hasattr(query, "places") and query.places:
        # Place parsing: take first place token as comune/province
        place_text = query.places[0]
        tokens = [t.strip() for t in place_text.split(",") if t.strip()]
        if tokens:
            plan.comune = tokens[0]
        if (
            len(tokens) > 1
            and tokens[1].lower() != "italy"
            and tokens[1].lower() != "italia"
        ):
            plan.archivio = tokens[1]

    return plan
