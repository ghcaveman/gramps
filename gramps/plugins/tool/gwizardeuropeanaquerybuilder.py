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
Query builder and validation utilities for Europeana cultural heritage searches.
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
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in given_names
        ):
            given_names.append(cleaned)

    def add_surname(val: str) -> None:
        cleaned = re.sub(r"\(.*?\)|\?", "", val).strip(" .,")
        if cleaned and cleaned.lower() != "unknown" and cleaned not in surnames:
            surnames.append(cleaned)

    for raw in raw_names:
        s_match = re.search(r"/([^/]+)/", raw)
        if s_match:
            add_surname(s_match.group(1))

        given_part = raw.split("/")[0].strip()
        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', given_part):
            nick = (n1 or n2).strip()
            if len(nick) > 1:
                add_given(nick)

        clean_given = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part).strip()
        clean_given = re.sub(r"\s+", " ", clean_given)
        if clean_given:
            tokens = [t.strip(".") for t in clean_given.split() if t.strip(".")]
            if len(tokens) >= 2:
                add_given(f"{tokens[0]} {tokens[1][0]}")
                add_given(" ".join(tokens))
            if tokens:
                add_given(tokens[0])

    for ms in sorted(married_surnames):
        add_surname(ms)

    return given_names, surnames


def build_europeana_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered list of Europeana query dictionaries for an individual."""
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return []

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    start_yr = str(byear) if byear else ""
    end_yr = str(dyear + 20) if dyear else (str(byear + 90) if byear else "")

    def push_query(q_str: str, creator: str = "") -> None:
        key = f"{q_str}::{creator}"
        if q_str and key not in seen:
            seen.add(key)
            q_dict: dict[str, Any] = {
                "query": q_str,
                "rows": 20,
            }
            if creator:
                q_dict["creator"] = creator
            if start_yr:
                q_dict["start_year"] = start_yr
            if end_yr:
                q_dict["end_year"] = end_yr
            queries.append(q_dict)

    for s in surnames:
        push_query(f'"{given_variants[0]} {s}"')
        push_query(f'"{s}"', creator=given_variants[0])

    return queries


def build_primary_europeana_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for an individual."""
    queries = build_europeana_queries(ind)
    return queries[0] if queries else None


def is_valid_europeana_hit(
    title: str,
    ind: dict[str, Any],
    snippet: str = "",
) -> bool:
    """Validate that a Europeana hit matches person's name tokens."""
    haystack = f"{title} {snippet}".casefold()
    if not haystack.strip():
        return False

    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not surnames:
        return False

    surname_tokens = {s.casefold() for s in surnames if len(s) >= 2}
    return any(re.search(rf"\b{re.escape(s)}\b", haystack) for s in surname_tokens)
