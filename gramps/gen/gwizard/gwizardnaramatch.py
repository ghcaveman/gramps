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
Find the people a NARA record names, and score how closely each matches the
target person.

NARA rarely lists a person as a record's creator; the person a record is
about is usually in its title ("Approved Pension Application File for Mary
Kreizer Smith, Widow of John A Smith, ...", "MacDonald, Lyman Angus - 1942")
or its description ("Birth Year: 1915", "Full Name: MacDonald, Angus").

The scoring itself (weights, name similarity, year fading) is shared with
the other GWizard record sources and lives in gwizard_base.py; this module
finds the people a record names and turns each into a RecordCandidate.
"""

# ------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# ------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import (
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    record_match_text,
    score_record,
    sounds_alike,
    year_range,
)

# The query type this module has always offered, now shared in gwizard_base.
MatchQuery = RecordQuery

__all__ = [
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "best_match",
    "birth_year_from_age",
    "case_name",
    "census_place",
    "census_place_match",
    "prefix_index",
    "title_birth_year",
    "without_birth_years",
    "in_name_range",
    "name_range",
    "candidates_from_record",
    "jaro_winkler",
    "match_text",
    "name_similarity",
    "only_in_page_text",
    "record_candidate",
    "score_candidate",
    "sounds_alike",
]


# ------------------------------------------------------------
#
# People named by a record
#
# ------------------------------------------------------------
# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person a NARA record names."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""

    def display(self) -> str:
        """Return the name as "Surname, Given Middle"."""
        given = " ".join(part for part in (self.given, self.middle) if part)
        if self.surname and given:
            return f"{self.surname}, {given}"
        return self.surname or given


# Words that end a name inside a title.
_NAME_STOP = re.compile(
    r",|;|\(| - | – |\bcompany\b|\bregiment\b|\bco\.|\bstate:|\byear:",
    re.IGNORECASE,
)
_YEARS = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
# Surname prefixes written as a separate word ("Mac donald", "van Buren").
_PARTICLES = {"mac", "mc", "van", "von", "de", "del", "della", "di", "la", "le", "o"}
# Words that show a title part is not a person's given name, as in
# "Ohio, 8th Congressional District, Class No. 1" (a draft register).
# Also court indexes, as in "Anniston, AL Civil Dockets, Index A-Z".
_NOT_GIVEN_WORDS = {
    "cases",
    "civil",
    "class",
    "congressional",
    "county",
    "criminal",
    "department",
    "district",
    "division",
    "docket",
    "dockets",
    "files",
    "index",
    "no",
    "records",
    "regiment",
    "vol",
    "volume",
}


def _clean_words(text: str) -> list[str]:
    """Split a name into words, dropping suffixes and stray punctuation."""
    words = [w.strip(".,'\"") for w in text.split()]
    return [
        w
        for w in words
        if any(c.isalpha() for c in w) and w.casefold().strip(".") not in _SUFFIXES
    ]


def _natural_name(text: str, role: str, source: str) -> Candidate | None:
    """
    Parse "Given [Middle...] Surname" (as in "Mary Kreizer Smith"). Text
    with a word in lower case (other than a surname particle or the word
    after one, as in "Mac donald"), or with more than six words, is not a
    name ("Enrollment with the California Indians").
    """
    words = _clean_words(text)
    words = [w for w in words if not w.startswith("[")]
    if not words or len(words) > 6:
        return None
    for index, word in enumerate(words):
        after_particle = index > 0 and words[index - 1].casefold() in _PARTICLES
        if (
            word[:1].islower()
            and word.casefold() not in _PARTICLES
            and not after_particle
        ):
            return None
    if len(words) > 2 and words[-2].casefold() in _PARTICLES:
        words[-2:] = [f"{words[-2]} {words[-1]}"]
    if len(words) == 1:
        return Candidate(surname=words[0], role=role, source=source)
    return Candidate(
        given=words[0],
        middle=" ".join(words[1:-1]),
        surname=words[-1],
        role=role,
        source=source,
    )


def _inverted_name(text: str, role: str, source: str) -> Candidate | None:
    """Parse "Surname, Given [Middle...]" (as in "MacDonald, Lyman Angus")."""
    if "," not in text:
        return None
    surname, rest = text.split(",", 1)
    surname = surname.strip()
    # Only the part before the next comma can be the given names, and not
    # a nickname or note after it ("Smith, Annie (Muggins); YOB 1901").
    given_part = re.split(r"[;(]", rest.split(",", 1)[0], maxsplit=1)[0]
    if any(c.isdigit() for c in _YEARS.sub(" ", given_part)) or any(
        w.casefold() in _NOT_GIVEN_WORDS for w in _clean_words(given_part)
    ):
        return None
    # The given names end at the next comma ("Brown, Mary Ellen, Year:
    # 1942" gives Mary Ellen, not Mary Ellen Year).
    given_part = _YEARS.sub(" ", given_part)
    given_words = [w for w in _clean_words(given_part) if not w.startswith("[")]
    if not surname or not re.match(r"^[A-Za-z][A-Za-z'\- ]*$", surname):
        return None
    if len(surname.split()) > 3:
        return None
    return Candidate(
        given=given_words[0] if given_words else "",
        middle=" ".join(given_words[1:3]),
        surname=surname,
        role=role,
        source=source,
    )


def _upper_index_name(text: str, source: str) -> Candidate | None:
    """
    Parse index-card titles that start with the surname in capitals and no
    comma, such as "MacDONALD Angus Daniel".
    """
    words = text.split()
    if len(words) < 2 or "," in words[0]:
        return None
    capitals = sum(1 for c in words[0] if c.isupper())
    if capitals < 3 or not words[0].isalpha():
        return None
    rest = [w for w in words[1:] if w[:1].isupper() and w.strip(".").isalpha()]
    if not rest:
        return None
    return Candidate(
        given=rest[0], middle=" ".join(rest[1:3]), surname=words[0], source=source
    )


def _service_file_name(text: str, source: str) -> Candidate | None:
    """
    Parse military service-file titles that give the name surname first,
    without a comma, before " -- " and a service number, such as "Smith
    John William -- [Service Number] 0011712".
    """
    if " -- " not in text:
        return None
    head, tail = text.split(" -- ", 1)
    # Only service files: other titles with " -- " ("Muster Rolls -- [Box
    # 12]") start with capitalised words that are not a name.
    if "service number" not in tail.casefold():
        return None
    words = head.split()
    if not 2 <= len(words) <= 4:
        return None
    if not all(w.strip(".").isalpha() and w[:1].isupper() for w in words):
        return None
    return Candidate(
        given=words[1].strip("."),
        middle=" ".join(w.strip(".") for w in words[2:]),
        surname=words[0],
        source=source,
    )


# A box or folder of index cards titled with the first and last names it
# holds: "Smith, Edward - Smithers, Leroy S. (2 of 3)", or with a bare
# surname at one end: "Grant - Grant, G. (1 of 3)".
_RANGE = re.compile(r"^(.+?) - (.+?)(?:\s*\(\d+ of \d+\))?\s*$")
_BARE_SURNAME = re.compile(r"^[A-Z][A-Za-z'\-]+$")


def _sort_key(surname: str, given: str) -> str:
    """Return a name's alphabetical filing key, "grant, mary"."""
    return f"{surname.strip()}, {given.strip()}".casefold()


def _range_end(text: str) -> Candidate | None:
    """Return one end of a range title: "Smith, Mary" or a bare "Smith"."""
    text = text.strip()
    if _BARE_SURNAME.match(text):
        return Candidate(surname=text, role="range", source="title")
    candidate = _inverted_name(text, "range", "title")
    if candidate and candidate.given:
        return candidate
    return None


def _end_key(end: Candidate) -> str:
    """
    Return a range end's filing key. A bare surname, which only starts a
    range, files before every given name ("Smith" before "Smith, Annie").
    """
    return _sort_key(end.surname, end.given)


def _end_text(end: Candidate) -> str:
    """Return a range end as written: "Smith, Mary" or "Smith"."""
    given = " ".join(part for part in (end.given, end.middle) if part)
    return f"{end.surname}, {given}" if given else end.surname


def name_range(title: str) -> tuple[Candidate, Candidate] | None:
    """
    Return the first and last person of an index-card range title such as
    "Smith, Edward - Smithers, Leroy S. (2 of 3)", or None when the
    title is not a range (both ends must be names, in alphabetical order).
    """
    match = _RANGE.match(title.strip())
    if not match:
        return None
    first = _range_end(match.group(1))
    last = _range_end(match.group(2))
    # Both ends must be names. Only the first may be a bare surname, and
    # then both start with the same letter: "Grant - Grant, G." is a range,
    # "Smith, John - Tennessee" and "Ohio - Smith, John" are not.
    if not first or not last or not last.given:
        return None
    if not first.given and first.surname[:1].casefold() != last.surname[:1].casefold():
        return None
    if _end_key(first) > _end_key(last):
        return None
    return first, last


def in_name_range(query: RecordQuery, title: str) -> bool:
    """Return whether the person files between a range title's two names."""
    ends = name_range(title)
    if ends is None or not query.given:
        return False
    first, last = ends
    low = _end_key(first)
    high = _end_key(last)
    return any(
        low <= _sort_key(surname, query.given) <= high
        for surname in query.surnames
        if surname
    )


# A surname index volume: "Surnames starting with Whi".
_PREFIX_INDEX = re.compile(
    r"^surnames? (?:starting|beginning) with\s+([A-Za-z'\-]+)\.?$", re.IGNORECASE
)


def prefix_index(title: str) -> str:
    """
    Return the surname prefix of an index volume titled "Surnames starting
    with Whi" ("Whi"), or '' for other titles.
    """
    match = _PREFIX_INDEX.match(title.strip())
    return match.group(1) if match else ""


# A court case against a person: "U.S. v. Smith, Annie", "United States
# vs. John Smith".
_CASE = re.compile(
    r"^(?:u\.?\s?s\.?(?:\s?a\.?)?|united states(?: of america)?)\s+vs?\.?\s+(.+)$",
    re.IGNORECASE,
)


def case_name(title: str) -> Candidate | None:
    """Return the person a "U.S. v. Smith, Annie" case title names, or None."""
    match = _CASE.match(title.strip())
    if not match:
        return None
    name = re.split(r" - | – ", match.group(1), maxsplit=1)[0]
    name = re.sub(r"\bet al\b\.?", " ", name, flags=re.IGNORECASE).strip(" ,")
    candidate = _inverted_name(name, "defendant", "title")
    if candidate and candidate.given:
        return candidate
    return _natural_name(_NAME_STOP.split(name)[0], "defendant", "title")


# A birth year given in a title: "Born: 1904", "YOB 1901", "Birth Year:
# 1915". It says when the person was born, not when the record was made.
_BIRTH_IN_TITLE = re.compile(
    r"\b(?:born|yob|birth year):?\s*(1[5-9]\d\d|20\d\d)\b", re.IGNORECASE
)


def title_birth_year(title: str) -> int | None:
    """
    Return the birth year a title gives ("Smith, Anna - Born: 1904,
    Naturalized: 1953" gives 1904), or None.
    """
    match = _BIRTH_IN_TITLE.search(title)
    return int(match.group(1)) if match else None


def without_birth_years(text: str) -> str:
    """
    Return text with its birth years ("Born: 1904", "YOB 1901") taken out,
    so that the years left are those of the record itself.
    """
    return _BIRTH_IN_TITLE.sub(" ", text)


def candidates_from_record(parsed: dict[str, Any]) -> list[Candidate]:
    """
    Return the people a parsed NARA record names: its person creators, the
    names in its title, and names in its description.
    """
    found: list[Candidate] = []
    title = str(parsed.get("title") or "").strip()
    # Drop a leading bracketed note, as in "[Connecticut] Hine, Lewis - ...",
    # and a leading year, as in "1862 - Neill, Thomas H - File No. N503".
    title = re.sub(r"^\[[^\]]*\]\s*", "", title)
    title = re.sub(r"^(1[5-9]\d\d|20\d\d)\s*[-–]\s*", "", title)
    note = str(parsed.get("scope_note") or "")

    for heading in parsed.get("person_creators") or []:
        candidate = _inverted_name(heading, "creator", "creator")
        if candidate:
            years = [int(y) for y in _YEARS.findall(heading)]
            if years:
                candidate.birth_year = years[0]
                candidate.death_year = years[1] if len(years) > 1 else None
            found.append(candidate)

    # "... File for Mary Kreizer Smith, Widow of John A Smith, ...",
    # "Headstone Application for John Smith", "Death Certificate of John Smith",
    # "Alien Case File (A-File) for John Smith"
    match = re.search(
        r"\b(?:file|application|record|certificate|card|report)s?(?: \([^)]*\))?"
        r" (?:for|of|provided for) (.+)",
        title,
        re.I,
    )
    if match:
        name = _NAME_STOP.split(match.group(1))[0]
        candidate = _natural_name(name, "subject", "title")
        if candidate:
            found.append(candidate)
    for match in re.finditer(
        r"\b(widow|son|daughter|mother|father|child|children|wife|husband"
        r"|dependents?) of (.+)",
        title,
        re.I,
    ):
        name = _NAME_STOP.split(match.group(2))[0]
        candidate = _natural_name(name, match.group(1).lower(), "title")
        if candidate:
            found.append(candidate)

    # "Records related to Jacob Vanderhoff", "Photograph of Arthur E. Vanderhoff",
    # "Petition for Naturalization of Daniel John Mac donald"
    match = re.match(
        r"^(?:records related to|photograph of|petition for naturalization of"
        r"|declaration of intention of)\s+(.+)$",
        title,
        re.I,
    )
    if match:
        candidate = _natural_name(_NAME_STOP.split(match.group(1))[0], "", "title")
        if candidate:
            found.append(candidate)

    # "Smith, Edward - Smithers, Leroy S. (2 of 3)" is a range of index
    # cards, not one person; best_match checks whether the person files
    # within it.
    if not found and name_range(title):
        return []

    # "U.S. v. Smith, Annie" (a court case)
    if not found:
        candidate = case_name(title)
        if candidate:
            found.append(candidate)

    # "MacDonald, Lyman Angus - 1942", "Vanderhoff, John - State: Tennessee ...",
    # "Headstone Records - Smith, John"
    if not found and "," in title:
        parts = re.split(r" - | – ", title)
        for part in parts:
            if "," in part:
                candidate = _inverted_name(part.strip(), "", "title")
                if candidate and candidate.given:
                    found.append(candidate)
                    break

    # "Smith John William -- [Service Number] 0011712" (Navy service files)
    if not found:
        candidate = _service_file_name(title, "title")
        if candidate:
            found.append(candidate)

    # "MacDONALD Angus Daniel"
    if not found:
        candidate = _upper_index_name(title, "title")
        if candidate:
            found.append(candidate)

    # Descriptions: "Full Name: MacDonald, Angus; ...", "Birth Year: 1915", "Death Year: 1942"
    for match in re.finditer(r"full name:\s*([^;]+)", note, re.I):
        candidate = _inverted_name(match.group(1).strip(), "", "description")
        if candidate:
            found.append(candidate)
    birth = re.search(r"birth year:\s*(\d{4})", note, re.I)
    if birth and found:
        for candidate in found:
            if candidate.birth_year is None and candidate.source != "creator":
                candidate.birth_year = int(birth.group(1))
    # "Brown, Walter - Age 32, Year: 1865 - First Cavalry": born about 1833;
    # "Smith, Anna - Born: 1904, Naturalized: 1953"; "Smith, Annie; YOB 1901".
    born = birth_year_from_age(title) or title_birth_year(title)
    if born and found:
        for candidate in found:
            if candidate.birth_year is None and candidate.source != "creator":
                candidate.birth_year = born
    death = re.search(
        r"(?:death year|date of death|death|died):\s*.*?(\d{4})", note, re.I
    )
    if death and found:
        for candidate in found:
            if candidate.death_year is None and candidate.source != "creator":
                candidate.death_year = int(death.group(1))
    death_title = re.search(r"\b(?:death|died|d\.)\s*(\d{4})\b", title, re.I)
    if death_title and found:
        for candidate in found:
            if candidate.death_year is None:
                candidate.death_year = int(death_title.group(1))
    return found


def birth_year_from_age(title: str) -> int | None:
    """
    Return the birth year an "Age N, Year: YYYY" title implies (YYYY - N,
    give or take a year), or None. Civil War service index titles give the
    soldier's age and the year in this form; "[Blank]" in either gives None.
    """
    age = re.search(r"\bage:?\s*(\d{1,3})\b", title, re.I)
    year = re.search(r"\byear:?\s*(1[5-9]\d\d|20\d\d)\b", title, re.I)
    if not age or not year:
        return None
    years_old = int(age.group(1))
    if not 0 < years_old < 120:
        return None
    return int(year.group(1)) - years_old


# ------------------------------------------------------------
#
# Census pages
#
# ------------------------------------------------------------
# 1900-1940 census pages: "Pennsylvania: PHILADELPHIA County, Enumeration
# District 431, Sheet 5".
_CENSUS_PAGE = re.compile(
    r"^([A-Za-z .]+):\s*([A-Za-z .'\-]+?)\s+(?:County|Parish|Borough)\b"
    r".*\benumeration district",
    re.IGNORECASE,
)
# 1950 census pages: "1950 Census Population Schedules - Texas - Fort Worth".
_CENSUS_1950 = re.compile(
    r"census population schedules\s*-\s*([A-Za-z .]+?)\s*-\s*([A-Za-z .'\-]+)",
    re.IGNORECASE,
)
_US_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar",
    "california": "ca", "colorado": "co", "connecticut": "ct",
    "delaware": "de", "district of columbia": "dc", "florida": "fl",
    "georgia": "ga", "hawaii": "hi", "idaho": "id", "illinois": "il",
    "indiana": "in", "iowa": "ia", "kansas": "ks", "kentucky": "ky",
    "louisiana": "la", "maine": "me", "maryland": "md",
    "massachusetts": "ma", "michigan": "mi", "minnesota": "mn",
    "mississippi": "ms", "missouri": "mo", "montana": "mt", "nebraska": "ne",
    "nevada": "nv", "new hampshire": "nh", "new jersey": "nj",
    "new mexico": "nm", "new york": "ny", "north carolina": "nc",
    "north dakota": "nd", "ohio": "oh", "oklahoma": "ok", "oregon": "or",
    "pennsylvania": "pa", "rhode island": "ri", "south carolina": "sc",
    "south dakota": "sd", "tennessee": "tn", "texas": "tx", "utah": "ut",
    "vermont": "vt", "virginia": "va", "washington": "wa",
    "west virginia": "wv", "wisconsin": "wi", "wyoming": "wy",
}  # fmt: skip
_STATE_NAMES = {abbr: name for name, abbr in _US_STATES.items()}

# What a census page in the person's county or state shows in the Match
# column, and its score for ranking: below a good name match, above the
# census pages elsewhere (which score nothing).
CENSUS_SAME_COUNTY = "same county"
CENSUS_SAME_STATE = "same state"
CENSUS_COUNTY_SCORE = 40.0
CENSUS_STATE_SCORE = 20.0


def census_place(title: str) -> tuple[str, str] | None:
    """
    Return the (state, county or city) of a census page title, such as
    ("Pennsylvania", "PHILADELPHIA") for "Pennsylvania: PHILADELPHIA
    County, Enumeration District 431", or None for other titles.
    """
    match = _CENSUS_PAGE.match(title.strip()) or _CENSUS_1950.search(title)
    if not match:
        return None
    return match.group(1).strip(), match.group(2).strip()


def _place_parts(places: list[str]) -> set[str]:
    """
    Return the casefolded parts of place names ("Philadelphia, Philadelphia
    County, PA, USA" gives philadelphia, pennsylvania, usa), with "County"
    dropped and state abbreviations spelt out.
    """
    parts: set[str] = set()
    for place in places:
        for part in place.split(","):
            part = re.sub(r"\s+(county|co\.?|parish)$", "", part.strip(), flags=re.I)
            part = part.casefold().strip(" .")
            if part:
                parts.add(_STATE_NAMES.get(part, part))
    return parts


def census_place_match(title: str, places: list[str]) -> str:
    """
    Return CENSUS_SAME_COUNTY when a census page is for one of the places'
    counties (or cities) in the same state, CENSUS_SAME_STATE when only the
    state matches, or '' (also for titles that are not census pages).

    A county matches without its state when the places name no state at
    all ("Philadelphia, Philadelphia").
    """
    found = census_place(title)
    if found is None:
        return ""
    state, county = (part.casefold() for part in found)
    parts = _place_parts(places)
    states = {part for part in parts if part in _US_STATES}
    county_ok = county in parts
    if county_ok and (state in states or not states):
        return CENSUS_SAME_COUNTY
    if state in states:
        return CENSUS_SAME_STATE
    return ""


# ------------------------------------------------------------
#
# Scoring
#
# ------------------------------------------------------------
# ------------------------------------------------------------
#
# MatchResult
#
# ------------------------------------------------------------
@dataclass
class MatchResult:
    """How well the best-matching person in a record fits the target."""

    score: float
    candidate: Candidate | None
    compared_years: bool
    # The Match column text when no one is matched, such as "not in range".
    note: str = ""


def record_candidate(candidate: Candidate) -> RecordCandidate:
    """
    Return a person a record names in the shared scoring form. The last
    middle name is also tried as a surname, where a married woman's maiden
    name usually sits ("Mary Kreizer Smith").
    """
    return RecordCandidate(
        given=candidate.given,
        middle=candidate.middle,
        surnames=[candidate.surname] if candidate.surname else [],
        birth_years=year_range(candidate.birth_year),
        death_years=year_range(candidate.death_year),
        maiden_from_middle=True,
    )


def score_candidate(query: RecordQuery, candidate: Candidate) -> tuple[float, bool]:
    """
    Return (score from 0 to 100, whether any year was compared) for one
    candidate. Only the parts both sides have count towards the score.
    """
    result = score_record(query, record_candidate(candidate))
    return result.score, result.compared_years


# The Match column text for an index volume or box of cards the person
# does not file within ("Surnames starting with McKi" for Grant).
NOT_IN_RANGE = "not in range"

# The score given to a range of index cards the person files within: below
# any named match worth a look, above records that name nobody.
RANGE_SCORE = 50.0


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """
    Return the best-matching person a record names, or no match. For an
    index-card range title ("Smith, Edward - Smithers, Leroy S.") or a
    surname index volume ("Surnames starting with Whi") the result is the
    range itself, scored RANGE_SCORE, when the person files within it, and
    no one, noted "not in range", when they do not.
    """
    title = re.sub(r"^\[[^\]]*\]\s*", "", str(parsed.get("title") or "").strip())
    prefix = prefix_index(title)
    if prefix:
        surnames = [s for s in query.surnames if s]
        if any(s.casefold().startswith(prefix.casefold()) for s in surnames):
            label = Candidate(surname=f"{prefix}...", role="range", source="title")
            return MatchResult(RANGE_SCORE, label, False)
        return MatchResult(0.0, None, False, NOT_IN_RANGE if surnames else "")
    if name_range(title) and not in_name_range(query, title):
        known = query.given and any(query.surnames)
        return MatchResult(0.0, None, False, NOT_IN_RANGE if known else "")
    if in_name_range(query, title):
        ends = name_range(title)
        assert ends is not None
        first, last = ends
        label = Candidate(
            surname=f"{_end_text(first)} ... {_end_text(last)}",
            role="range",
            source="title",
        )
        return MatchResult(RANGE_SCORE, label, False)
    best = MatchResult(0.0, None, False)
    for candidate in candidates_from_record(parsed):
        score, compared = score_candidate(query, candidate)
        if best.candidate is None or score > best.score:
            best = MatchResult(score, candidate, compared)
    return best


# The Match column text for a record that names no one and does not hold the
# searched name anywhere in its catalog details: NARA found the name in the
# machine-read text of the record's images.
PAGE_TEXT_ONLY = "page text only"

# Text a record carries from its images, not its catalog details.
_PAGE_TEXT_KEYS = {"extractedText"}


def _words(text: str) -> set[str]:
    """Return a text's words, casefolded and without accents."""
    plain = "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    )
    return set(re.findall(r"\w+", plain.casefold()))


def _detail_words(value: Any) -> set[str]:
    """Return the words of every text in a record's catalog details."""
    if isinstance(value, str):
        return _words(value)
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in _PAGE_TEXT_KEYS:
                found |= _detail_words(item)
    elif isinstance(value, list):
        for item in value:
            found |= _detail_words(item)
    return found


def only_in_page_text(names: list[str], hit: dict[str, Any]) -> bool:
    """
    Return whether a search hit's catalog details (title, description,
    series, creators and so on) lack any of the searched names, so NARA must
    have found it by the machine-read text of its images.

    :param names: The names sent in the search. Without any, or with a
        wildcard in one ("Sm*th"), nothing can be told and False is returned.
    :param hit: The search hit, as NARA returned it.
    """
    text = " ".join(names)
    wanted = _words(text)
    if not wanted or "*" in text or "?" in text:
        return False
    source = hit.get("_source")
    source = source if isinstance(source, dict) else hit
    record = source.get("record")
    record = record if isinstance(record, dict) else source
    return not wanted <= _detail_words(record)


def match_text(result: MatchResult) -> str:
    """Return the Match column text, such as "92%" or "92% (name only)"."""
    if result.candidate is None:
        return result.note or "-"
    if result.candidate.role == "range":
        return "in range"
    if result.score <= 0:
        # A name that does not match at all ("Margaret Richmond" for Annie).
        return "-"
    return record_match_text(RecordScore(result.score, result.compared_years))
