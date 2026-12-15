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
Identify persons named in Internet Archive genealogy books, vital records,
and manuscripts, scoring how closely each matches a target Gramps person.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    parent_similarity,
    record_match_text,
    score_record,
    sounds_alike,
    year_range,
)

_ = glocale.translation.sgettext

MatchQuery = RecordQuery

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "best_match",
    "candidates_from_record",
    "extract_year_from_text",
    "jaro_winkler",
    "lifespan_from_text",
    "match_text",
    "name_similarity",
    "record_candidate",
    "score_candidate",
    "score_surname_only",
    "sounds_alike",
]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {"mr", "mrs", "miss", "ms", "dr", "rev", "hon", "col", "gen", "capt", "judge"}
_YEARS = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_YEAR_RANGE = re.compile(r"\b(1[5-9]\d\d|20\d\d)\s*[-–]\s*(1[5-9]\d\d|20\d\d)\b")
# A year range wider than this is a family span ("1637-1920"), not a life.
MAX_LIFESPAN = 110
# An item that only shares the person's surname (a family history with no
# given name in its title or description) is a lead, not a person match:
# its best possible score is cut to this share.
SURNAME_ONLY_FACTOR = 0.6
# A passage whose dates all fall this long before the person's birth is
# about someone else of the same name (an ancestor or namesake).
ERA_MARGIN = 15
# The score is cut to this share when a passage's dates belong to another era.
ERA_CONFLICT_FACTOR = 0.4
# Share of the score that parents named in a passage decide, when the
# Family Tree has the parents' names too.
PARENT_SHARE = 0.25
# Characters after a name searched for birth/death dates and parents.
_EVIDENCE_SPAN = 90

_HIGHLIGHT = re.compile(r"\{\{\{(.+?)\}\}\}", re.DOTALL)
_BORN = re.compile(
    r"\b(?:b\.|born|bapt(?:\.|ized)?|bp\.|chr\.|christened)[\w .,']{0,25}?"
    r"(1[5-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)
_DIED = re.compile(
    r"\b(?:d\.(?!\s*of\b)|died|dec'd|deceased|bur\.|buried|ob\.|obit)[\w .,']{0,25}?"
    r"(1[5-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)
# A spouse printed after a person: "m. John Brown", "married Mary Jones",
# "wife of Dr. John Brown", "widow of the late John Brown".
_SPOUSE = re.compile(
    r"\b(?:m\.|mar\.|married|wife\s+of|w\.\s+of|husband\s+of|"
    r"(?:widow|wid\.|relict)\s+of)\s+(?:the\s+late\s+)?"
    r"(?:(?:mr|mrs|miss|dr|rev|capt|col|deacon)\.?\s+)?"
    r"([A-Z][a-z]+)(?:\s+[A-Z][a-z]*\.?)*?\s+([A-Z][a-z'\-]+)"
)
# Words that name a woman by her husband, inside or just before a match.
_WIFE_PREFIX = re.compile(
    r"^(?:Mrs\.?|(?:wife|widow|relict)\s+of)\s+(?:the\s+late\s+)?"
    r"(?:(?:mr|dr|rev|capt|col)\.?\s+)?",
    re.IGNORECASE,
)
_WIFE_BEFORE = re.compile(
    r"(?:\bMrs\.?|\b(?:wife|widow|relict)\s+of(?:\s+the\s+late)?"
    r"(?:\s+(?:mr|dr|rev|capt|col)\.?)?)\s*$",
    re.IGNORECASE,
)
# A woman named only by her husband ("Mrs. John Brown") scores this share:
# her own given name is not in the passage.
SPOUSE_FACTOR = 0.9
_PARENTS = re.compile(
    r"\b(?:son|dau(?:\.|ghter)?|child|s\.|d\.)\s+of\s+"
    r"([A-Z][a-z]+)(?:\s+[A-Z][a-z]*\.?)*?(?:\s+[A-Z][a-z'\-]+)?"
    r"(?:\s+(?:and|&)\s+([A-Z][a-z]+))?"
)
# Capitalized words that may stand next to a name without being part of it.
_NAME_NEIGHBOURS = {
    "and",
    "born",
    "capt",
    "captain",
    "col",
    "deacon",
    "dea",
    "died",
    "doctor",
    "dr",
    "elder",
    "esq",
    "esquire",
    "gen",
    "hon",
    "jnr",
    "jr",
    "judge",
    "junr",
    "lieut",
    "lt",
    "major",
    "married",
    "miss",
    "mr",
    "mrs",
    "rev",
    "sen",
    "senr",
    "sergt",
    "sgt",
    "sr",
    "the",
    "was",
    "widow",
    "wife",
    # months, so "John Smith June 3, 1850" is not read as a longer name
    "jan",
    "january",
    "feb",
    "february",
    "mar",
    "march",
    "apr",
    "april",
    "may",
    "jun",
    "june",
    "jul",
    "july",
    "aug",
    "august",
    "sep",
    "sept",
    "september",
    "oct",
    "october",
    "nov",
    "november",
    "dec",
    "december",
}


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person named in an Internet Archive item."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""
    surname_only: bool = False
    snippet: str = ""
    father_given: str = ""
    mother_given: str = ""
    era_conflict: bool = False
    # A spouse printed next to the person ("m. John Brown").
    spouse_given: str = ""
    spouse_surname: str = ""
    # The husband's name when the passage names her by it ("Mrs. John Brown").
    spouse_name: str = ""

    def display(self) -> str:
        """Return name formatted as 'Surname, Given Middle'."""
        given = " ".join(part for part in (self.given, self.middle) if part)
        if self.surname and given:
            return f"{self.surname}, {given}"
        return self.surname or given


# ------------------------------------------------------------
#
# MatchResult
#
# ------------------------------------------------------------
@dataclass
class MatchResult:
    """Confidence and details of a candidate match."""

    score: float = 0.0
    candidate: Candidate | None = None
    compared_years: bool = False
    note: str = ""


def _clean_words(text: str) -> list[str]:
    """Split text into words, removing honorifics and stray punctuation."""
    raw = [w.strip(".,'\"();:[]") for w in text.split()]
    cleaned: list[str] = []
    for w in raw:
        if not w or not any(c.isalpha() for c in w):
            continue
        low = w.casefold().strip(".")
        if low in _TITLES or low in _SUFFIXES:
            continue
        cleaned.append(w)
    return cleaned


def extract_year_from_text(text: str) -> int | None:
    """Return the first calendar year found in text."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def lifespan_from_text(text: str) -> tuple[int | None, int | None]:
    """
    Return the first year range in text that can be one lifetime, else
    (None, None); wider ranges are family spans and are skipped.
    """
    for match in _YEAR_RANGE.finditer(text):
        first, last = int(match.group(1)), int(match.group(2))
        if 0 < last - first <= MAX_LIFESPAN:
            return first, last
    return None, None


def _parse_candidate_from_words(
    words: list[str], role: str = "subject", source: str = "title"
) -> Candidate | None:
    """Build a Candidate from clean name tokens."""
    if not words or len(words) > 5:
        return None
    if len(words) == 1:
        return Candidate(surname=words[0], role=role, source=source)
    if len(words) == 2:
        return Candidate(given=words[0], surname=words[1], role=role, source=source)
    return Candidate(
        given=words[0],
        middle=" ".join(words[1:-1]),
        surname=words[-1],
        role=role,
        source=source,
    )


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """
    Extract candidate persons named in the Internet Archive item.

    Parses book titles, descriptions, and creators.
    """
    found: list[Candidate] = []
    seen: set[tuple[str, str, str]] = set()

    def add_candidate(cand: Candidate | None) -> None:
        """
        Add a candidate unless it has no name or is already found.
        """
        if cand is None:
            return
        key = (cand.given.casefold(), cand.middle.casefold(), cand.surname.casefold())
        if not any(key):
            return
        if key not in seen:
            seen.add(key)
            found.append(cand)

    title = str(parsed.get("title") or "")
    descriptions = [str(d) for d in (parsed.get("description") or []) if str(d).strip()]
    combined_text = f"{title} {' '.join(descriptions)}"

    # A lifetime in the title like (1809-1865); the years come only from the
    # item, never from the person searched for, so they are real evidence.
    birth_yr, death_yr = lifespan_from_text(combined_text)

    # Check query names in title or description
    if query is not None:
        given = (query.given or "").strip()
        middle = (query.middle or "").strip()
        for surname in query.surnames:
            surname = (surname or "").strip()
            if not surname:
                continue
            name_pat = rf"\b{re.escape(given)}(?:\s+{re.escape(middle)})?\s+{re.escape(surname)}\b"
            if given and re.search(name_pat, combined_text, re.IGNORECASE):
                cand = Candidate(
                    given=given,
                    middle=middle,
                    surname=surname,
                    birth_year=birth_yr,
                    death_year=death_yr,
                    role="subject",
                    source="match",
                )
                add_candidate(cand)

    # Patterns like "descendants of Samuel Lincoln", "ancestors of John Smith", "genealogy of John Davis"
    for m in re.finditer(
        r"(?i:\b(?:descendants|ancestors|genealogy|lineage|family|account|biography)\s+(?:of\s+)?)([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        combined_text,
    ):
        name_str = m.group(1)
        words = _clean_words(name_str)
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="title"
        )
        if headline_cand:
            if birth_yr:
                headline_cand.birth_year = birth_yr
            if death_yr:
                headline_cand.death_year = death_yr
            add_candidate(headline_cand)

    # Creators / Authors
    org_words = {
        "society",
        "association",
        "committee",
        "church",
        "library",
        "mass",
        "conn",
        "pa",
        "ny",
        "va",
        "ohio",
        "md",
        "dept",
        "department",
        "town",
        "city",
        "state",
        "from",
        "old",
        "catalog",
    }
    for creator in parsed.get("creators") or []:
        c_words = _clean_words(creator)
        if len(c_words) >= 2 and not any(w.casefold() in org_words for w in c_words):
            c_cand = _parse_candidate_from_words(
                c_words, role="author", source="creator"
            )
            add_candidate(c_cand)

    # Only the surname is in the item (a family history): keep it as a lead,
    # marked so it scores below items that name the person.
    if query is not None and any(query.surnames):
        for s in query.surnames:
            if s and re.search(rf"\b{re.escape(s)}\b", combined_text, re.IGNORECASE):
                query_cand = Candidate(
                    surname=s,
                    role="query",
                    source="item",
                    surname_only=True,
                )
                add_candidate(query_cand)

    return found


def _is_name_word(word: str) -> bool:
    """Return True for a capitalized word that could be part of a name."""
    bare = word.strip("\"'()[]")
    if not bare or not bare[0].isupper() or not bare[0].isalpha():
        return False
    return bare.rstrip(".").casefold() not in _NAME_NEIGHBOURS


def _name_stands_alone(before: str, after: str) -> bool:
    """
    Return False when the highlighted words are only part of a longer name:
    "Henry {{{Walter Brown}}}" or "{{{Walter Brown}}} Jennings".
    """
    if before and before[-1].isalpha():
        return False
    prev_words = before.split()
    if prev_words and before[-1:].isspace():
        prev = prev_words[-1]
        if prev[-1] not in ".,;:)" and _is_name_word(prev):
            return False
    if after and after[0].isalpha():
        return False
    next_words = after.split()
    if next_words and after[:1].isspace() and _is_name_word(next_words[0]):
        return False
    return True


def _snippet_name(inner: str, query: RecordQuery) -> tuple[str, str] | None:
    """
    Return the (given, surname) a highlighted name stands for, or None when
    it is not a name of the person searched for (a place word, say). A comma
    or an all-capitals first word marks a surname-first index entry.
    """
    words = [w.strip(".,;:\"'()") for w in inner.replace(",", " , ").split()]
    words = [w for w in words if w]
    reversed_order = "," in words or (
        len(words) >= 2 and words[0].isupper() and not words[1].isupper()
    )
    words = [w for w in words if w != ","]
    if len(words) < 2:
        return None
    surnames = {s.casefold() for s in query.surnames if s}
    if reversed_order:
        surname, given = words[0], " ".join(words[1:])
    elif words[-1].casefold() in surnames or words[0].casefold() not in surnames:
        given, surname = " ".join(words[:-1]), words[-1]
    else:
        surname, given = words[0], " ".join(words[1:])
    if surname.casefold() not in surnames:
        return None
    return given.title() if given.isupper() else given, surname


def _evidence_text(after: str, surname: str) -> str:
    """
    Return the text after a name that its dates and parents are read from:
    up to _EVIDENCE_SPAN characters, stopping at the next highlighted
    mention of the surname (another person of the family).
    """
    for nxt in _HIGHLIGHT.finditer(after):
        if surname.casefold() in nxt.group(1).casefold():
            after = after[: nxt.start()]
            break
    return _HIGHLIGHT.sub(r"\1", after)[:_EVIDENCE_SPAN]


def _snippet_years(text: str) -> list[int]:
    """Return every plausible calendar year in a passage."""
    return [int(y) for y in _YEARS.findall(text)]


def candidates_from_snippets(
    parsed: dict[str, Any], query: RecordQuery
) -> list[Candidate]:
    """
    Read the passages a full-text search matched into candidates: the name
    as printed, birth and death years written right after it ("b. 1837",
    "died 1902", "(1837-1902)"), the parents ("son of John and Mary"), and
    whether the passage's dates belong to another era than the person.
    """
    found: list[Candidate] = []
    for snippet in parsed.get("snippets") or []:
        plain = _HIGHLIGHT.sub(r"\1", snippet)
        era = _other_era(_snippet_years(plain), query)
        for match in _HIGHLIGHT.finditer(snippet):
            before = _HIGHLIGHT.sub(r"\1", snippet[: match.start()])
            after = _HIGHLIGHT.sub(r"\1", snippet[match.end() :])
            husband = _wife_mention(match.group(1), before, query)
            if husband is not None:
                nxt = after.split()[0] if after.split() else ""
                if nxt and after[:1].isspace() and _is_name_word(nxt):
                    continue
                b_year, d_year = _evidence_years(
                    _evidence_text(snippet[match.end() :], husband[1])
                )
                found.append(
                    Candidate(
                        given=query.given,
                        middle=query.middle,
                        surname=husband[1],
                        birth_year=b_year,
                        death_year=d_year,
                        role="wife",
                        source="text",
                        snippet=re.sub(r"\s+", " ", plain).strip(),
                        era_conflict=era,
                        spouse_name=f"{husband[0]} {husband[1]}",
                    )
                )
                continue
            name = _snippet_name(match.group(1), query)
            if name is None:
                continue
            if not _name_stands_alone(before, after):
                continue
            given_words = name[0].split()
            near = _evidence_text(snippet[match.end() :], name[1])
            b_year, d_year = _evidence_years(near)
            parents = _PARENTS.search(near)
            spouse = _SPOUSE.search(near)
            found.append(
                Candidate(
                    given=given_words[0] if given_words else "",
                    middle=" ".join(given_words[1:]),
                    surname=name[1],
                    birth_year=b_year,
                    death_year=d_year,
                    role="mention",
                    source="text",
                    snippet=re.sub(r"\s+", " ", plain).strip(),
                    father_given=parents.group(1) if parents else "",
                    mother_given=(parents.group(2) or "") if parents else "",
                    era_conflict=era,
                    spouse_given=spouse.group(1) if spouse else "",
                    spouse_surname=spouse.group(2) if spouse else "",
                )
            )
    return found


def _wife_mention(
    inner: str, before: str, query: RecordQuery
) -> tuple[str, str] | None:
    """
    Return the husband (given, surname) when a highlighted name names the
    woman searched for by him: "Mrs. John Brown", "wife of John Brown",
    "widow of the late John R. Brown". None otherwise.
    """
    if (query.gender or "").casefold() != "female":
        return None
    spouses = [(g, s) for g, s in getattr(query, "spouses", []) or [] if g and s]
    if not spouses:
        return None
    prefix = _WIFE_PREFIX.match(inner.strip())
    if prefix:
        rest = inner.strip()[prefix.end() :]
    elif _WIFE_BEFORE.search(before):
        rest = inner
    else:
        return None
    words = [w.strip(".,;:\"'()") for w in rest.split()]
    words = [w for w in words if w]
    if len(words) < 2:
        return None
    for given, surname in spouses:
        if (
            words[0].casefold() == given.casefold()
            and words[-1].casefold() == surname.casefold()
        ):
            return given, surname
    return None


def _evidence_years(near: str) -> tuple[int | None, int | None]:
    """Return birth and death years written right after a name."""
    birth = _BORN.search(near)
    death = _DIED.search(near)
    b_year = int(birth.group(1)) if birth else None
    d_year = int(death.group(1)) if death else None
    if b_year is None and d_year is None:
        span = _YEAR_RANGE.match(near.lstrip(" ,;:("))
        if span and 0 < int(span.group(2)) - int(span.group(1)) <= MAX_LIFESPAN:
            b_year, d_year = int(span.group(1)), int(span.group(2))
    return b_year, d_year


def _other_era(years: list[int], query: RecordQuery) -> bool:
    """
    Return True when every date in a passage falls well before the person
    was born, so the passage is about an earlier namesake.
    """
    born = query.birth_year or getattr(query, "estimated_birth_year", None)
    if not born or not years:
        return False
    return max(years) < born - ERA_MARGIN


def record_candidate(candidate: Candidate) -> RecordCandidate:
    """Convert Candidate into the shared GWizard RecordCandidate model."""
    return RecordCandidate(
        given=candidate.given,
        middle=candidate.middle,
        surnames=[candidate.surname] if candidate.surname else [],
        birth_years=year_range(candidate.birth_year),
        death_years=year_range(candidate.death_year),
        maiden_from_middle=True,
        father_given=candidate.father_given,
        mother_given=candidate.mother_given,
    )


def score_candidate(query: RecordQuery, candidate: Candidate) -> tuple[float, bool]:
    """Score candidate against the query (0.0 to 100.0)."""
    if candidate.surname_only:
        return score_surname_only(query, candidate), False
    rec_cand = record_candidate(candidate)
    res: RecordScore = score_record(query, rec_cand)
    score = res.score
    pairs = [
        (wanted, found)
        for wanted, found in (
            (query.father_first_name, candidate.father_given),
            (query.mother_first_name, candidate.mother_given),
        )
        if wanted.strip() and found.strip()
    ]
    evidence = [parent_similarity(w, f) for w, f in pairs]
    spouse = _spouse_similarity(query, candidate)
    if spouse is not None:
        evidence.append(spouse)
    if evidence:
        relatives = sum(evidence) / len(evidence)
        score = score * (1 - PARENT_SHARE) + 100.0 * PARENT_SHARE * relatives
    if candidate.spouse_name:
        score *= SPOUSE_FACTOR
    if candidate.era_conflict:
        score *= ERA_CONFLICT_FACTOR
    return round(score, 1), res.compared_years or bool(evidence)


def _spouse_similarity(query: RecordQuery, candidate: Candidate) -> float | None:
    """
    Return how well a spouse printed next to the person matches one of the
    person's spouses (0.0 to 1.0), or None when either side has none.
    """
    spouses = [(g, s) for g, s in getattr(query, "spouses", []) or [] if g or s]
    if not spouses or not (candidate.spouse_given or candidate.spouse_surname):
        return None
    best = 0.0
    for given, surname in spouses:
        if surname and candidate.spouse_surname:
            same = surname.casefold() == candidate.spouse_surname.casefold()
            if not same and not sounds_alike(surname, candidate.spouse_surname):
                continue
        best = max(best, parent_similarity(given, candidate.spouse_given))
    return best


def score_surname_only(query: RecordQuery, candidate: Candidate) -> float:
    """Score an item that names only the surname, capped by SURNAME_ONLY_FACTOR."""
    rec_cand = record_candidate(candidate)
    return round(score_record(query, rec_cand).score * SURNAME_ONLY_FACTOR, 1)


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the record."""
    candidates = candidates_from_snippets(parsed, query)
    candidates += candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    # An item that names someone is judged on that name, even when the years
    # disagree; the surname-only lead is used only when no one is named.
    named = [cand for cand in candidates if not cand.surname_only]
    if named:
        candidates = named

    best = MatchResult(0.0, None, False)
    for cand in candidates:
        score, compared = score_candidate(query, cand)
        if best.candidate is None or score > best.score:
            best = MatchResult(score, cand, compared)

    return best


def match_text(result: MatchResult) -> str:
    """Format match score for display."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    if result.candidate.surname_only:
        return f"{pct} ({_('surname only')})"
    if result.candidate.spouse_name:
        return f"{pct} ({_('as Mrs. %s') % result.candidate.spouse_name})"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
