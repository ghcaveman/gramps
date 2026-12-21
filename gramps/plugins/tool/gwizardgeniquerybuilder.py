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
Query builder and validation utilities for Geni profile searches.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str]
) -> tuple[list[str], list[str]]:
    """Return cleaned given names and surnames."""
    given_names: list[str] = []
    surnames: list[str] = []

    def add_given(val: str) -> None:
        """
        Add a given name unless it is a placeholder or already listed.
        """
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in given_names
        ):
            given_names.append(cleaned)

    def add_surname(val: str) -> None:
        """
        Add a surname unless it is unknown or already listed.
        """
        cleaned = re.sub(r"\(.*?\)|\?", "", val).strip(" .,")
        if cleaned and cleaned.lower() != "unknown" and cleaned not in surnames:
            surnames.append(cleaned)

    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match:
            add_surname(s_match.group(1))

        given_part = raw.split("/")[0].strip()
        clean_given = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part).strip()
        clean_given = re.sub(r"\s+", " ", clean_given)
        if clean_given:
            tokens = [t.strip(".") for t in clean_given.split() if t.strip(".")]
            if len(tokens) >= 2:
                add_given(f"{tokens[0]} {tokens[1][0]}")
                add_given(" ".join(tokens))
            if tokens:
                add_given(tokens[0])

        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', given_part):
            nick = (n1 or n2).strip()
            if len(nick) > 1:
                add_given(nick)

    for ms in sorted(married_surnames):
        add_surname(ms)

    return given_names, surnames


def build_geni_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered list of Geni query parameter dictionaries for an individual."""
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return []

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    def push_query(fn: str, ln: str) -> None:
        """
        Add a first/last name query unless it is already listed.
        """
        key = f"{fn}::{ln}"
        if key not in seen:
            seen.add(key)
            q_dict: dict[str, Any] = {
                "first_name": fn,
                "last_name": ln,
                "rows": 20,
            }
            if byear:
                q_dict["birth_year"] = str(byear)
            if dyear:
                q_dict["death_year"] = str(dyear)
            queries.append(q_dict)

    for s in surnames:
        for g in given_variants[:2]:
            push_query(g, s)

    return queries


def build_other_name_geni_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """
    Return the query for the likeliest of the person's other first names (a
    nickname or alternate name) with the birth surname, or None.
    """
    others = list(ind.get("other_givens") or [])
    primary = build_primary_geni_query(ind) if others else None
    return dict(primary, first_name=others[0]) if primary else None


def build_primary_geni_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for an individual."""
    queries = build_geni_queries(ind)
    return queries[0] if queries else None


def is_valid_geni_hit(hit_name: str, ind: dict[str, Any]) -> bool:
    """Validate that a Geni hit matches the person's surname."""
    haystack = hit_name.casefold()
    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not surnames:
        return False

    surname_tokens = {s.casefold() for s in surnames if len(s) >= 2}
    return any(re.search(rf"\b{re.escape(s)}\b", haystack) for s in surname_tokens)
