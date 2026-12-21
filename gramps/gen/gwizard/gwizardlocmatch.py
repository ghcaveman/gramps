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
Identify persons named in Chronicling America (Library of Congress) newspaper
records and score how closely each matches a target Gramps person.

Historic newspaper articles mention individuals across varied contexts:
obituaries, death notices, marriage announcements, legal notices, and news
reports. This module parses names, estimated vital years, and geographic
locations from newspaper titles, metadata, and OCR excerpts, scoring them
against the open Family Tree.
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
    "match_text",
    "name_similarity",
    "page_text",
    "record_candidate",
    "score_candidate",
    "sounds_alike",
]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {"mr", "mrs", "miss", "ms", "dr", "rev", "hon", "col", "gen", "capt", "judge"}
_YEARS = re.compile(r"\b(1[6-9]\d\d|20\d\d)\b")


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
# How far around a name, in characters, its dates and relatives are read.
_BEFORE_SPAN = 60
_AFTER_SPAN = 140
# A page that found the name by search but whose text loc.gov did not
# return (so the name could not be checked in context) scores at most this
# share.
UNSEEN_FACTOR = 0.8
# A page printed long after the person's death scores this share.
LATE_FACTOR = 0.5
# Share of the score decided by parents named next to the person.
PARENT_SHARE = 0.25
# Years after a death that a page may still be about the person.
YEARS_AFTER_DEATH = 10
# A woman named only by her husband ("Mrs. John Brown", "widow of John
# Brown") scores this share: her own given name is not on the page.
SPOUSE_FACTOR = 0.9

_DEATH_BEFORE = re.compile(
    r"\b(?:death|funeral|obituary|burial|died)\s+(?:of\s+)?(?:the\s+late\s+)?"
    r"(?:(?:mr|mrs|miss|dr|rev|capt|col)\.?\s+)?$",
    re.IGNORECASE,
)
_DEATH_AFTER = re.compile(
    r"^[\s,;:.\-]{0,4}(?:(?:who|has|had)\s+)?(?:died|passed\s+away|is\s+dead|"
    r"was\s+buried|deceased|departed\s+this\s+life)\b",
    re.IGNORECASE,
)
_BORN_NEAR = re.compile(
    r"\b(?:b\.|born|bapt(?:\.|ized)?|bp\.)[\w .,']{0,25}?(1[6-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)
_DIED_NEAR = re.compile(
    r"\b(?:d\.(?!\s*of\b)|died|deceased|bur\.|buried)[\w .,']{0,25}?"
    r"(1[6-9]\d\d|20\d\d)\b",
    re.IGNORECASE,
)
_AGE_NEAR = re.compile(
    r"\b(?:aged?|age\s+of)\s+(\d{1,3})\b|\bin\s+(?:his|her)\s+(\d{1,3})"
    r"(?:st|nd|rd|th)\s+year\b",
    re.IGNORECASE,
)
_PARENTS_NEAR = re.compile(
    r"\b(?:son|dau(?:\.|ghter)?|child)\s+of\s+(?:mr\.?\s+and\s+mrs\.?\s+)?"
    r"([A-Z][a-z]+)(?:\s+(?:and|&)\s+(?:mrs\.?\s+)?([A-Z][a-z]+))?",
)
# Title-case words that may stand next to a name without being part of it.
_NEIGHBOURS = {
    "and",
    "born",
    "capt",
    "captain",
    "col",
    "deacon",
    "died",
    "dr",
    "elder",
    "esq",
    "gen",
    "hon",
    "jr",
    "judge",
    "lieut",
    "major",
    "married",
    "miss",
    "mr",
    "mrs",
    "rev",
    "sr",
    "the",
    "was",
    "widow",
    "wife",
    "his",
    "her",
    "jan",
    "january",
    "feb",
    "february",
    "mar",
    "march",
    "apr",
    "april",
    "may",
    "june",
    "july",
    "aug",
    "august",
    "sept",
    "september",
    "oct",
    "october",
    "nov",
    "november",
    "dec",
    "december",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "funeral",
    "death",
    "obituary",
    "late",
    # titles and kinship words printed before names
    "president",
    "governor",
    "senator",
    "congressman",
    "mayor",
    "sheriff",
    "squire",
    "professor",
    "prof",
    "reverend",
    "bishop",
    "doctor",
    "attorney",
    "colonel",
    "general",
    "lieutenant",
    "sergeant",
    "corporal",
    "private",
    "father",
    "mother",
    "brother",
    "sister",
    "uncle",
    "aunt",
    "grandfather",
    "grandmother",
    "son",
    "daughter",
    "sir",
    "master",
    "madam",
    "of",
    "in",
    "at",
    "on",
    "to",
    "for",
}


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person mentioned in a newspaper page or article."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""
    # The words around the name on the page.
    snippet: str = ""
    father_given: str = ""
    mother_given: str = ""
    # The search found the name on the page, but its text was not returned.
    unseen: bool = False
    # Year the page was printed.
    page_year: int | None = None
    # The husband's name when the page names her by it ("John Brown").
    spouse_name: str = ""

    def display(self) -> str:
        """Return the name formatted as 'Surname, Given Middle'."""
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
    """Split text into words, removing honorifics, punctuation, and suffixes."""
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
    """Return the first 4-digit calendar year found in text, or None."""
    match = _YEARS.search(text)
    return int(match.group(1)) if match else None


def _parse_candidate_from_words(
    words: list[str], role: str = "subject", source: str = "article"
) -> Candidate | None:
    """Build a Candidate from a list of clean name tokens (Given [Middle...] Surname)."""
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


def page_text(parsed: dict[str, Any]) -> str:
    """Return all the page text loc.gov returned: full text, then excerpts."""
    parts: list[str] = []
    for key in ("full_text", "ocr_text", "description"):
        value = parsed.get(key) or []
        if isinstance(value, str):
            value = [value]
        for item in value:
            item = str(item).strip()
            if item and item not in parts:
                parts.append(item)
    return " ".join(parts)


def _page_year(parsed: dict[str, Any]) -> int | None:
    """Return the year the page was printed."""
    year = parsed.get("year")
    if year:
        return int(year)
    return extract_year_from_text(
        str(parsed.get("date_str") or parsed.get("date") or "")
    )


def _is_name_word(word: str) -> bool:
    """Return True for a Title-case word that could be part of a name."""
    bare = word.strip("\"'()[],;:")
    if len(bare) < 2 or not bare[0].isupper() or not bare[1:].rstrip(".").islower():
        return False
    return bare.rstrip(".").casefold() not in _NEIGHBOURS


def _stands_alone(before: str, after: str) -> bool:
    """
    Return False when the name found is only part of a longer name:
    "Henry John Smith" or "John Smith Jennings".
    """
    if before[-1:].isalpha() or after[:1].isalpha():
        return False
    prev = before.split()[-1] if before.split() else ""
    if (
        prev
        and before[-1:].isspace()
        and prev[-1] not in ".,;:)"
        and _is_name_word(prev)
    ):
        return False
    nxt = after.split()[0] if after.split() else ""
    if nxt and after[:1].isspace() and _is_name_word(nxt):
        return False
    return True


def _name_pattern(given: str, middle: str, surname: str) -> re.Pattern[str]:
    """
    Return a pattern for the name as newspapers print it: "John Smith",
    "John R. Smith", "John Robert Smith", or "Smith, John".
    """
    g = re.escape(given)
    s = re.escape(surname)
    mid_parts = [r"[A-Z]\.?"]
    if middle:
        mid_parts.insert(0, re.escape(middle))
    mid = "|".join(mid_parts)
    return re.compile(
        rf"(?P<fwd>\b{g}(?:\s+(?:{mid}))*\s+{s}\b)|(?P<rev>\b{s},\s+{g}\b)",
        re.IGNORECASE,
    )


def _wife_pattern(given: str, surname: str) -> re.Pattern[str]:
    """
    Return a pattern for a married woman named by her husband: "Mrs. John
    Brown", "Mrs. John R. Brown", or "widow of (the late) John Brown".
    """
    g = re.escape(given)
    s = re.escape(surname)
    mid = r"(?:\s+(?:[A-Z]\.?|[A-Z][a-z]+))?"
    return re.compile(
        rf"\b(?:Mrs\.?\s+|(?:widow|wife|relict)\s+of\s+(?:the\s+late\s+)?"
        rf"(?:(?:mr|dr|capt|col|rev|judge)\.?\s+)?){g}{mid}\s+{s}\b",
        re.IGNORECASE,
    )


def _evidence(
    before: str, after: str, page_year: int | None
) -> tuple[int | None, int | None, str, str]:
    """
    Read the person's birth and death years and parents from the words
    right around their name: "death of John Smith", "John Smith, aged 72",
    "John Smith, son of William and Ann", "John Smith, born 1837".
    """
    birth: int | None = None
    death: int | None = None
    near = after[:_AFTER_SPAN]
    born = _BORN_NEAR.search(near)
    if born:
        birth = int(born.group(1))
    died = _DIED_NEAR.search(near)
    if died:
        death = int(died.group(1))
    if page_year and death is None:
        if _DEATH_BEFORE.search(before[-_BEFORE_SPAN:]) or _DEATH_AFTER.search(
            near[:60]
        ):
            death = page_year
    age = _AGE_NEAR.search(near[:100])
    if age and page_year and birth is None:
        years = int(age.group(1) or 0) or int(age.group(2) or 1) - 1
        if 0 < years < 115:
            birth = (death or page_year) - years
    parents = _PARENTS_NEAR.search(near)
    father = parents.group(1) if parents else ""
    mother = (parents.group(2) or "") if parents else ""
    return birth, death, father, mother


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """
    Return the people a Chronicling America page shows.

    With a query, these are the mentions of the person searched for, each
    with the dates and parents printed right around it; when loc.gov
    returned none of the page's text around the name, one ``unseen``
    candidate stands for the mention its search found. Without a query,
    the names in obituary, funeral and marriage headlines are returned.
    """
    text = re.sub(r"\s+", " ", page_text(parsed))
    year = _page_year(parsed)
    place_str = ", ".join(
        str(p).strip()
        for p in (parsed.get("city") or []) + (parsed.get("state") or [])
        if str(p).strip()
    )
    found: list[Candidate] = []

    if query is not None:
        given = (query.given or "").strip()
        middle = (query.middle or "").strip()
        surnames = [s.strip() for s in query.surnames if s and s.strip()]
        name_in_text = False
        # The person's other first names are looked for like the given name.
        others = [n for n in getattr(query, "other_givens", []) or [] if n != given]
        if given:
            patterns = [
                (surname, _name_pattern(first, mid, surname))
                for first, mid in [(given, middle)] + [(n, "") for n in others]
                for surname in surnames
            ]
            for surname, pattern in patterns:
                for match in pattern.finditer(text):
                    before = text[max(0, match.start() - _BEFORE_SPAN) : match.start()]
                    after = text[match.end() : match.end() + _AFTER_SPAN]
                    name_in_text = True
                    if not _stands_alone(before, after):
                        continue
                    words = _clean_words(match.group(0).replace(",", " "))
                    if match.group("rev"):
                        words = words[1:] + words[:1]
                    birth, death, father, mother = _evidence(before, after, year)
                    found.append(
                        Candidate(
                            given=words[0] if words else given,
                            middle=" ".join(words[1:-1]),
                            surname=surname,
                            birth_year=birth,
                            death_year=death,
                            role="mention",
                            source="text",
                            place=place_str,
                            snippet=(
                                before[-50:] + match.group(0) + after[:110]
                            ).strip(),
                            father_given=father,
                            mother_given=mother,
                            page_year=year,
                        )
                    )
            if (query.gender or "").casefold() == "female":
                for sp_given, sp_surname in getattr(query, "spouses", []) or []:
                    if not (sp_given and sp_surname):
                        continue
                    for match in _wife_pattern(sp_given, sp_surname).finditer(text):
                        before = text[
                            max(0, match.start() - _BEFORE_SPAN) : match.start()
                        ]
                        after = text[match.end() : match.end() + _AFTER_SPAN]
                        name_in_text = True
                        nxt = after.split()[0] if after.split() else ""
                        if nxt and after[:1].isspace() and _is_name_word(nxt):
                            continue
                        birth, death, father, mother = _evidence(before, after, year)
                        found.append(
                            Candidate(
                                given=given,
                                middle=middle,
                                surname=sp_surname,
                                birth_year=birth,
                                death_year=death,
                                role="wife",
                                source="text",
                                place=place_str,
                                snippet=(
                                    before[-50:] + match.group(0) + after[:110]
                                ).strip(),
                                father_given=father,
                                mother_given=mother,
                                page_year=year,
                                spouse_name=f"{sp_given} {sp_surname}",
                            )
                        )
            # Only when the text loc.gov returned does not contain the name at
            # all; a name seen only inside longer names is someone else.
            if not found and not name_in_text and surnames:
                found.append(
                    Candidate(
                        given=given,
                        middle=middle,
                        surname=surnames[0],
                        role="search",
                        source="search",
                        place=place_str,
                        unseen=True,
                        page_year=year,
                    )
                )
        return found

    seen: set[tuple[str, str]] = set()
    for m in re.finditer(
        r"(?i:\b(?:death|obituary|funeral|marriage|wedding)\s+(?:of\s+)?)"
        r"([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        text,
    ):
        cand = _parse_candidate_from_words(
            _clean_words(m.group(1)), role="subject", source="headline"
        )
        if cand is None:
            continue
        key = (cand.given.casefold(), cand.surname.casefold())
        if key in seen:
            continue
        seen.add(key)
        cand.place = place_str
        cand.page_year = year
        if year and "death" in m.group(0).lower():
            cand.death_year = year
        found.append(cand)
    return found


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
    """
    Score one candidate against the query (0.0 to 100.0): the shared name and
    year score, moved by parents named next to the person, cut when the page
    text could not be checked, and zero for a page printed before the birth.
    """
    born = query.birth_year or getattr(query, "estimated_birth_year", None)
    if candidate.page_year and born and candidate.page_year < born:
        return 0.0, True
    res: RecordScore = score_record(query, record_candidate(candidate))
    score = res.score
    pairs = [
        (wanted, found)
        for wanted, found in (
            (query.father_first_name, candidate.father_given),
            (query.mother_first_name, candidate.mother_given),
        )
        if wanted.strip() and found.strip()
    ]
    if pairs:
        parents = sum(parent_similarity(w, f) for w, f in pairs) / len(pairs)
        score = score * (1 - PARENT_SHARE) + 100.0 * PARENT_SHARE * parents
    if candidate.unseen:
        score *= UNSEEN_FACTOR
    if candidate.spouse_name:
        score *= SPOUSE_FACTOR
    if (
        candidate.page_year
        and query.death_year
        and candidate.page_year > query.death_year + YEARS_AFTER_DEATH
    ):
        score *= LATE_FACTOR
    return round(score, 1), res.compared_years or bool(pairs)


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the record."""
    candidates = candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    best = MatchResult(0.0, None, False)
    for cand in candidates:
        score, compared = score_candidate(query, cand)
        if best.candidate is None or score > best.score:
            best = MatchResult(score, cand, compared)

    return best


def match_text(result: MatchResult) -> str:
    """Format the match score for display in tables and reports."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    if result.candidate.unseen:
        return f"{pct} ({_('name not shown')})"
    if result.candidate.spouse_name:
        return f"{pct} ({_('as Mrs. %s') % result.candidate.spouse_name})"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
