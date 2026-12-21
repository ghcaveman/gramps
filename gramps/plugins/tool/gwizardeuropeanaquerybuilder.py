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
Query builder and validation utilities for Europeana cultural heritage searches.

Europeana holds European archives' records, which write a person's name in
the local language and often surname first. So the first query asks, in
one request, for the formal name in both orders and in its other-language
forms ("Luigi Rossi" OR "Rossi Luigi" OR "Louis Rossi" ...); the next asks
for the surname together with the person's European home town.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizardeuropeanamatch import (
    european_towns,
    given_name_forms,
    has_european_place,
    place_forms,
)

# Most given-name forms put in one query (each is searched in both orders).
MAX_NAME_FORMS = 4
# Most other first names (nicknames, alternate names) put in one query.
MAX_OTHER_GIVENS = 2
# Most towns put in the surname-and-town query.
MAX_TOWNS = 3
# Years searched after the death year, and lifespan assumed without one.
YEARS_AFTER_DEATH = 20
LIFESPAN_YEARS = 90


def _extract_name_parts(
    raw_names: list[str], married_surnames: set[str]
) -> tuple[list[str], list[str]]:
    """
    Return cleaned given names and surnames. The formal given names come
    first, then nicknames ("Gianni" in 'Giovanni "Gianni"'), then the
    first name with a middle initial.
    """
    formal: list[str] = []
    nicknames: list[str] = []
    initials: list[str] = []
    surnames: list[str] = []

    def add(target: list[str], val: str) -> None:
        """
        Add a name to the list unless it is a placeholder or already listed.
        """
        cleaned = re.sub(r"\s+", " ", val).strip(" .,")
        if (
            cleaned
            and not cleaned.lower().startswith(("unknown", "child", "baby"))
            and cleaned not in formal + nicknames + initials
        ):
            target.append(cleaned)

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
        for n1, n2 in re.findall(r'["\']([^"\']+)["\']|\(([^)]+)\)', given_part):
            nick = (n1 or n2).strip()
            if len(nick) > 1:
                add(nicknames, nick)

        clean_given = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part).strip()
        clean_given = re.sub(r"\s+", " ", clean_given)
        if clean_given:
            tokens = [t.strip(".") for t in clean_given.split() if t.strip(".")]
            if tokens:
                add(formal, tokens[0])
            if len(tokens) >= 2:
                add(formal, " ".join(tokens))
                add(initials, f"{tokens[0]} {tokens[1][0]}")

    for ms in sorted(married_surnames):
        add_surname(ms)

    return formal + nicknames + initials, surnames


def _formal_given(ind: dict[str, Any]) -> tuple[str, str]:
    """Return the first given name and the rest, without nicknames."""
    for raw in ind.get("names") or []:
        given_part = str(raw).split("/")[0]
        given_part = re.sub(r'["\'].*?["\']|\(.*?\)', " ", given_part)
        tokens = [t.strip(".") for t in given_part.split() if t.strip(".")]
        if tokens:
            return tokens[0], " ".join(tokens[1:])
    return "", ""


def search_given_forms(first: str, middle: str) -> list[str]:
    """
    Return the given-name forms to search, best first: the tree's form, the
    first name alone (records often drop the second name), the first and
    middle names, then other-language forms.
    """
    if not first:
        return []
    forms = given_name_forms(first, middle)
    ordered: list[str] = []
    for form in [forms[0], first, f"{first} {middle}".strip()] + forms[1:]:
        if form and form not in ordered:
            ordered.append(form)
    return ordered


def with_other_givens(forms: list[str], others: list[str]) -> list[str]:
    """
    Return the given-name forms with the person's other first names put
    where the first query still has room for them: after the tree's own
    form, up to MAX_OTHER_GIVENS of them.
    """
    known = {form.casefold() for form in forms}
    new = [name for name in others if name.casefold() not in known]
    return forms[:1] + new[:MAX_OTHER_GIVENS] + forms[1:]


def _year_window(ind: dict[str, Any]) -> tuple[str, str]:
    """Return the item years to search: from birth to after death."""
    byear = ind.get("birth_year")
    dyear = ind.get("death_year")
    start = byear or (dyear - LIFESPAN_YEARS if dyear else None)
    end = (
        (dyear + YEARS_AFTER_DEATH)
        if dyear
        else (byear + LIFESPAN_YEARS if byear else None)
    )
    return (str(start) if start else "", str(end) if end else "")


def _phrase(text: str) -> str:
    """Return text as a quoted phrase, without quotes inside it."""
    return '"' + text.replace('"', " ").strip() + '"'


def name_query(given_forms: list[str], surname: str) -> str:
    """
    Return one query for a person's name in all the given forms, given name
    first and surname first ("Rossi Luigi" also finds "Rossi, Luigi").
    """
    phrases: list[str] = []
    for form in given_forms[:MAX_NAME_FORMS]:
        for text in (f"{form} {surname}", f"{surname} {form}"):
            phrase = _phrase(text)
            if phrase not in phrases:
                phrases.append(phrase)
    if len(phrases) == 1:
        return phrases[0]
    return "(" + " OR ".join(phrases) + ")"


def town_query(surname: str, towns: list[str]) -> str:
    """Return a query for the surname with any of the towns (any language)."""
    forms: list[str] = []
    for town in towns[:MAX_TOWNS]:
        for form in place_forms(town):
            phrase = _phrase(form)
            if phrase not in forms:
                forms.append(phrase)
    if not forms:
        return ""
    towns_part = forms[0] if len(forms) == 1 else "(" + " OR ".join(forms) + ")"
    return f"{_phrase(surname)} AND {towns_part}"


def build_europeana_queries(ind: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return ordered list of Europeana query dictionaries for an individual:

    1. the birth-surname name query (see name_query);
    2. the surname with the person's European towns, when it has any;
    3. the name query for each married surname;
    4. nicknames, which archives rarely use, last.
    """
    given_variants, surnames = _extract_name_parts(
        ind.get("names") or [], ind.get("married_surnames") or set()
    )
    if not given_variants or not surnames:
        return []

    first, middle = _formal_given(ind)
    forms = search_given_forms(first, middle) or given_variants[:1]
    forms = with_other_givens(forms, list(ind.get("other_givens") or []))
    start_yr, end_yr = _year_window(ind)
    towns = european_towns(list(ind.get("places") or []))

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    def push_query(q_str: str) -> None:
        """
        Add a query with the year filters unless it is already listed.
        """
        if q_str and q_str not in seen:
            seen.add(q_str)
            q_dict: dict[str, Any] = {"query": q_str, "rows": 20}
            if start_yr:
                q_dict["start_year"] = start_yr
            if end_yr:
                q_dict["end_year"] = end_yr
            queries.append(q_dict)

    birth_surname, married = surnames[0], surnames[1:]
    push_query(name_query(forms, birth_surname))
    if towns:
        push_query(town_query(birth_surname, towns))
    for surname in married:
        push_query(name_query(forms, surname))
    nick_forms = [v for v in given_variants if v not in forms and " " not in v]
    for nick in nick_forms:
        if nick != first:
            push_query(_phrase(f"{nick} {birth_surname}"))
    return queries


def build_primary_europeana_query(ind: dict[str, Any]) -> dict[str, Any] | None:
    """Return the primary single query dictionary for an individual."""
    queries = build_europeana_queries(ind)
    return queries[0] if queries else None


def has_european_tie(ind: dict[str, Any]) -> bool:
    """Return True when any of the person's places is in Europe."""
    return has_european_place(list(ind.get("places") or []))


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
