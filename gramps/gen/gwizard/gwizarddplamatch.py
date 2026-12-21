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
Identify persons named in Digital Public Library of America (DPLA) records,
scoring how closely each matches a target Gramps person.

DPLA items are photographs, letters, yearbooks, books and the like, described
by free text. A surname turning up somewhere in that text says little, above
all for surnames that are also words or are common ("Green", "Wood"), so a
person is only recognized where the record names them: the given name (or a
nickname the Family Tree knows) next to the surname, in "Given Surname",
"Given M. Surname" or "Surname, Given" form, or in a catalog subject heading.
Life dates are only taken when they are written beside that name.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import datetime
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import (
    BIRTH_YEARS_APART,
    DEATH_YEARS_APART,
    RecordCandidate,
    RecordQuery,
    RecordScore,
    jaro_winkler,
    name_similarity,
    score_record,
    sounds_alike,
    year_range,
)

_ = glocale.translation.sgettext

MatchQuery = RecordQuery

__all__ = [
    "COMMON_US_SURNAMES",
    "Candidate",
    "MatchQuery",
    "MatchResult",
    "US_STATES",
    "best_match",
    "candidates_from_record",
    "dpla_confidence",
    "dominant_us_state",
    "dpla_name_query",
    "extract_us_states",
    "extract_year_from_text",
    "find_name_mentions",
    "is_common_surname",
    "is_foreign_only",
    "item_years",
    "jaro_winkler",
    "match_text",
    "normalize_state",
    "name_similarity",
    "query_names",
    "search_window",
    "record_candidate",
    "score_candidate",
    "sounds_alike",
]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "esq", "md"}
_TITLES = {"mr", "mrs", "miss", "ms", "dr", "rev", "hon", "col", "gen", "capt", "judge"}
_YEARS = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_LIFE_DATES = re.compile(
    r"^\s*[,(]?\s*(?:b\.\s*)?(1[5-9]\d\d|20\d\d)?\s*[-\u2013]\s*"
    r"(?:d\.\s*)?(1[5-9]\d\d|20\d\d)?"
)
MIN_LIFE_YEARS = 15
_QUOTED = re.compile(r'"([^"]+)"|\u201c([^\u201d]+)\u201d|\(([^)]+)\)')

# ------------------------------------------------------------
#
# U.S. places
#
# ------------------------------------------------------------
US_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
    "DC": "District of Columbia",
}
STATE_LOOKUP = {k.lower(): v for k, v in US_STATES.items()}
STATE_LOOKUP.update({v.lower(): v for v in US_STATES.values()})
STATE_LOOKUP.update({"pa.": "Pennsylvania", "penna": "Pennsylvania"})

_US_COUNTRY = {
    "united states",
    "united states of america",
    "usa",
    "u.s.a.",
    "us",
    "america",
    "british colonial america",
}
_FOREIGN_COUNTRY = {
    "italy",
    "italia",
    "france",
    "germany",
    "deutschland",
    "england",
    "ireland",
    "scotland",
    "wales",
    "united kingdom",
    "canada",
    "mexico",
    "netherlands",
    "switzerland",
    "austria",
    "poland",
    "russia",
    "ukraine",
    "spain",
    "portugal",
    "sweden",
    "norway",
    "denmark",
    "hungary",
    "greece",
    "genova",
    "genoa",
    "liguria",
    "calabria",
    "piemonte",
    "piedmont",
}
# Italian province codes as places write them: "Voltaggio (AL)".
_ITALIAN_PROVINCE = re.compile(r"\([A-Z]{2}\)\s*$")


def _state_of(place: str) -> str:
    """
    Return the U.S. state a place is in, or "". The state is the rightmost
    part that names one, so "Maine, Cook, Illinois" is Illinois; a state at
    the end of a part also counts ("Bangor Maine", "Philadelphia PA").
    """
    parts = [p.strip(" .") for p in re.split(r"[,/]", place) if p.strip(" .")]
    for part in reversed(parts):
        low = part.casefold()
        if low in _US_COUNTRY:
            continue
        if low in STATE_LOOKUP:
            return STATE_LOOKUP[low]
        words = part.split()
        for size in (3, 2, 1):
            if len(words) > size:
                tail = " ".join(words[-size:])
                # A trailing abbreviation must be in capitals ("Erie PA"),
                # so words such as "in" or "me" are not read as states.
                if len(tail) == 2 and not tail.isupper():
                    continue
                if tail.casefold() in STATE_LOOKUP:
                    return STATE_LOOKUP[tail.casefold()]
        # A part that is clearly a country ends the search.
        if low in _FOREIGN_COUNTRY:
            return ""
    return ""


def normalize_state(text: str) -> str:
    """
    Return a U.S. state as DPLA writes it, in full ("PA", "Pa." and
    "pennsylvania" become "Pennsylvania"); other text is returned as is.
    """
    cleaned = text.strip()
    return STATE_LOOKUP.get(cleaned.casefold().strip(" ."), cleaned)


def _is_us_place(place: str) -> bool:
    """Return True when a place is in the U.S. (a state or the country)."""
    if _state_of(place):
        return True
    parts = [p.strip(" .").casefold() for p in place.split(",")]
    return any(p in _US_COUNTRY for p in parts)


def _is_foreign_place(place: str) -> bool:
    """Return True when a place is clearly outside the U.S."""
    if _is_us_place(place):
        return False
    if _ITALIAN_PROVINCE.search(place.strip()):
        return True
    parts = [p.strip(" .").casefold() for p in place.split(",")]
    return any(p in _FOREIGN_COUNTRY for p in parts)


def extract_us_states(places: list[str]) -> list[str]:
    """
    Return the U.S. states the places are in, the most often named first
    (ties alphabetically).
    """
    counts: Counter[str] = Counter()
    for place in places:
        state = _state_of(str(place))
        if state:
            counts[state] += 1
    return [s for s, _n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def dominant_us_state(places: list[str]) -> str:
    """
    Return the state more than half of the person's U.S. places are in, or
    "" (no U.S. places, or no state with most of them).
    """
    counts: Counter[str] = Counter()
    for place in places:
        state = _state_of(str(place))
        if state:
            counts[state] += 1
    if not counts:
        return ""
    state, count = counts.most_common(1)[0]
    return state if count * 2 > sum(counts.values()) else ""


def is_foreign_only(places: list[str]) -> bool:
    """
    Return True when the person has places and every one that can be
    placed is outside the U.S. (DPLA holds U.S. collections).
    """
    known = [p for p in places if _is_us_place(p) or _is_foreign_place(p)]
    return bool(known) and not any(_is_us_place(p) for p in known)


# ------------------------------------------------------------
#
# Surnames
#
# ------------------------------------------------------------
# The commonest U.S. surnames and surnames that are everyday words. A
# record naming one of these is only trusted with more than the name to go
# on (a year or a place), and searches for them are kept to the person's
# state.
COMMON_US_SURNAMES = frozenset("""
    smith johnson williams brown jones garcia miller davis rodriguez martinez
    hernandez lopez gonzalez wilson anderson thomas taylor moore jackson martin
    lee perez thompson white harris sanchez clark ramirez lewis robinson walker
    young allen king wright scott torres nguyen hill flores green adams nelson
    baker hall rivera campbell mitchell carter roberts gomez phillips evans
    turner diaz parker cruz edwards collins reyes stewart morris morales murphy
    cook rogers gutierrez ortiz morgan cooper peterson bailey reed kelly howard
    ramos kim cox ward richardson watson brooks chavez wood james bennett gray
    mendoza ruiz hughes price alvarez castillo sanders patel myers long ross
    foster jimenez powell jenkins perry russell sullivan bell coleman butler
    henderson barnes gonzales fisher vasquez simmons romero jordan patterson
    alexander hamilton graham reynolds griffin wallace moreno west cole hayes
    bryant herrera gibson ellis tran medina aguilar stevens murray ford castro
    marshall owens harrison fernandez mcdonald woods washington kennedy wells
    vargas henry chen freeman webb tucker guzman burns crawford olson simpson
    porter hunter gordon mendez silva shaw snyder mason dixon munoz hunt hicks
    holmes palmer wagner black robertson boyd rose stone salazar fox warren
    mills meyer rice schmidt garza daniels ferguson nichols stephens soto weaver
    ryan gardner payne grant dunn kelley spencer hawkins arnold pierce hansen
    peters santos hart bradley knight elliott cunningham duncan armstrong
    hudson carroll lane riley andrews alvarado ray delgado berry perkins
    hoffman johnston matthews pena richards willis carpenter lawrence sandoval
    miles rich field fields banks wise
    little strong love bird swan lamb sharp hope day night winter summer
    """.split())


def is_common_surname(surname: str) -> bool:
    """Return True for a common U.S. surname or one that is also a word."""
    return surname.casefold().replace(" ", "") in COMMON_US_SURNAMES


# ------------------------------------------------------------
#
# Candidate
#
# ------------------------------------------------------------
@dataclass
class Candidate:
    """A person named in a DPLA item."""

    given: str = ""
    middle: str = ""
    surname: str = ""
    birth_year: int | None = None
    death_year: int | None = None
    role: str = ""
    source: str = ""
    place: str = ""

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


# ------------------------------------------------------------
#
# The person's names
#
# ------------------------------------------------------------
@dataclass
class QueryNames:
    """The names a person may be written under, cleaned of nicknames."""

    given: str
    middle: list[str]
    nicknames: list[str]
    surnames: list[str]


def query_names(query: RecordQuery) -> QueryNames:
    """
    Return the person's first given name, middle names and nicknames (the
    quoted or bracketed ones, as in 'John "Jack"', and the other first names
    the Family Tree has for them), and surnames.
    """
    raw = f"{query.given} {query.middle}"
    nicknames = [
        next(g for g in m.groups() if g).strip() for m in _QUOTED.finditer(raw)
    ]
    nicknames += list(getattr(query, "other_givens", []) or [])
    plain = _QUOTED.sub(" ", raw)
    words = [w.strip(".,") for w in plain.split() if w.strip(".,")]
    given = words[0] if words else ""
    nicks = [n for n in dict.fromkeys(nicknames) if len(n) > 1 and n != given]
    surnames = [s.strip() for s in query.surnames if s and s.strip()]
    surnames = [re.sub(r"\(.*?\)|\?", "", s).strip(" .,") for s in surnames]
    surnames = [s for s in dict.fromkeys(surnames) if s and s.casefold() != "unknown"]
    if given.casefold().startswith(("unknown", "child", "baby")):
        given = ""
    return QueryNames(given, words[1:], nicks, surnames)


# DPLA refuses a search (q) longer than this.
MAX_QUERY_CHARS = 200
# Most nicknames searched, so the married surnames keep their place.
MAX_SEARCHED_NICKNAMES = 2


def dpla_name_query(names: QueryNames, max_phrases: int = 8) -> str:
    """
    Return a DPLA search for the person: quoted name phrases joined by OR,
    such as '"John Smith" OR "Smith, John" OR "John Q Smith"'. DPLA ignores
    punctuation in phrases, so "John Q Smith" also finds "John Q. Smith".
    """
    if not names.given or not names.surnames:
        return ""
    phrases: list[str] = []
    middle = names.middle[0] if names.middle else ""
    for surname in names.surnames:
        phrases.append(f"{names.given} {surname}")
        phrases.append(f"{surname}, {names.given}")
        if middle:
            phrases.append(f"{names.given} {middle[0]} {surname}")
            if len(middle) > 1:
                phrases.append(f"{names.given} {middle} {surname}")
        for nick in names.nicknames[:MAX_SEARCHED_NICKNAMES]:
            phrases.append(f"{nick} {surname}")
    # The most telling forms come first, so the ones left out to keep under
    # DPLA's length limit are the least needed.
    text = ""
    for phrase in list(dict.fromkeys(phrases))[:max_phrases]:
        longer = f'{text} OR "{phrase}"' if text else f'"{phrase}"'
        if len(longer) > MAX_QUERY_CHARS:
            break
        text = longer
    return text


def _word_pattern(word: str) -> str:
    """
    Return a regex for a name as it would be written: as given, in
    capitals, or (for a name with a space) run together, never in lower
    case, so the surname "Green" does not match "green".
    """
    forms = {word, word.upper(), word[:1].upper() + word[1:]}
    if " " in word:
        joined = word.replace(" ", "")
        forms.update({joined, joined.upper()})
    alts = sorted((re.escape(f).replace(r"\ ", r"\s+") for f in forms), key=len)
    return "(?:" + "|".join(reversed(alts)) + ")"


def _life_dates(text: str) -> tuple[int | None, int | None]:
    """Return (birth, death) years written right after a name."""
    # Skip a fuller form of the name, as in "Smith, John Q. (John Quincy)".
    text = re.sub(r"^\s*(\([^)]*[A-Za-z][^)]*\)|\"[^\"]*\")", "", text)
    match = _LIFE_DATES.match(text)
    if not match or not (match.group(1) or match.group(2)):
        return None, None
    born = int(match.group(1)) if match.group(1) else None
    died = int(match.group(2)) if match.group(2) else None
    # A short span is more likely the dates of the item than a life.
    if born and died and not MIN_LIFE_YEARS <= died - born < 110:
        return None, None
    return born, died


# Capitalized words that may stand right before or after a name without
# being part of it ("Portrait of", "Miss", "Mary Smith Papers").
_NAME_NEIGHBOURS = {
    "a",
    "an",
    "and",
    "the",
    "of",
    "to",
    "from",
    "by",
    "with",
    "for",
    "in",
    "at",
    "on",
    "dear",
    "to:",
    "re",
    "mr",
    "mrs",
    "miss",
    "ms",
    "dr",
    "rev",
    "hon",
    "col",
    "gen",
    "capt",
    "lt",
    "sgt",
    "pvt",
    "judge",
    "elder",
    "eldress",
    "sister",
    "brother",
    "father",
    "mother",
    "aunt",
    "uncle",
    "jr",
    "sr",
    "ii",
    "iii",
    "iv",
    "esq",
    "md",
    "portrait",
    "photograph",
    "photo",
    "picture",
    "papers",
    "letter",
    "letters",
    "diary",
    "family",
    "house",
    "home",
    "farm",
    "store",
    "residence",
    "grave",
    "estate",
    "collection",
    "obituary",
    "will",
    "deed",
    "certificate",
    "record",
    "records",
    "interview",
    "memorial",
    "biography",
    "funeral",
    "wedding",
    "birthday",
    "school",
    "class",
    "with",
    "son",
    "daughter",
    "wife",
    "husband",
    "widow",
}
_PREV_WORD = re.compile(r"([A-Z][\w'\-]*\.?)\s*,?\s*$")
_NEXT_WORD = re.compile(r"^\s+([A-Z][a-z][\w'\-]*)")


def _part_of_longer_name(text: str, start: int, end: int, names: QueryNames) -> bool:
    """
    Return True when a found name is part of someone else's longer name: a
    capitalized word right before it ("Stewart Edward White", "Thomas,
    Dorothy Cook") or right after it ("Mary White Ovington", "Gilbert White
    Pottery"), other than titles, the person's own names and words such as
    "Portrait" or "Papers".
    """
    own = {n.casefold() for n in names.middle + names.nicknames + names.surnames}
    before = _PREV_WORD.search(text[:start])
    if before:
        word = before.group(1).strip(".").casefold()
        if word not in _NAME_NEIGHBOURS and word not in own:
            return True
    after = _NEXT_WORD.match(text[end:])
    if after:
        word = after.group(1).strip(".").casefold()
        if word not in _NAME_NEIGHBOURS and word not in own:
            return True
    return False


def find_name_mentions(
    text: str,
    names: QueryNames,
    role: str = "subject",
    source: str = "text",
    place: str = "",
) -> list[Candidate]:
    """
    Return the person's name as the text writes it: "Given Surname",
    "Given M. Surname", "Given Middle Surname", "Surname, Given" or
    "Surname, Given M.", with a nickname the Family Tree knows taking the
    place of the given name. Life dates written right after the name are
    kept. The candidate's middle name is what the text has, so a different
    middle initial counts against the match.
    """
    if not text or not names.given or not names.surnames:
        return []
    found: list[Candidate] = []
    firsts = [(names.given, names.given)] + [(n, names.given) for n in names.nicknames]
    mid = r"(?:\s+(?P<mid>[A-Z][a-z]*\.?|\([^)]*\)|\"[^\"]*\"))?"
    for surname in names.surnames:
        sur = _word_pattern(surname)
        for written, given in firsts:
            first = _word_pattern(written)
            patterns = (
                rf"(?<![\w'-]){first}{mid}{mid.replace('mid', 'mid2')}\s+{sur}(?![\w'-])",
                rf"(?<![\w'-]){sur},\s+{first}{mid}(?![\w'-])",
            )
            for pattern in patterns:
                for match in re.finditer(pattern, text):
                    if _part_of_longer_name(text, match.start(), match.end(), names):
                        continue
                    middle_words = [
                        w.strip('."()')
                        for w in (
                            match.groupdict().get("mid"),
                            match.groupdict().get("mid2"),
                        )
                        if w and w.strip('."()')
                    ]
                    # A nickname in quotes or brackets is not a middle name.
                    middle_words = [w for w in middle_words if w not in names.nicknames]
                    born, died = _life_dates(text[match.end() :])
                    found.append(
                        Candidate(
                            given=given,
                            middle=" ".join(middle_words),
                            surname=surname,
                            birth_year=born,
                            death_year=died,
                            role=role,
                            source=source,
                            place=place,
                        )
                    )
    return found


def item_years(parsed: dict[str, Any]) -> tuple[int, int] | None:
    """
    Return the (first, last) years an item covers, from its date span
    ("year", "year_end") or the years in its date text.
    """
    first = parsed.get("year")
    last = parsed.get("year_end")
    years = [int(y) for y in _YEARS.findall(str(parsed.get("date_str") or ""))]
    if isinstance(first, int) and first > 0:
        years.append(first)
    if isinstance(last, int) and last > 0:
        years.append(last)
    if not years:
        return None
    return min(years), max(years)


def candidates_from_record(
    parsed: dict[str, Any], query: RecordQuery | None = None
) -> list[Candidate]:
    """
    Extract candidate persons named in the DPLA item: the target person's
    name where the title, description, subjects or creators write it, and
    other people named in "Portrait of ..." style titles.
    """
    found: list[Candidate] = []
    seen: set[tuple[str, str, str, int | None, int | None]] = set()

    def add_candidate(cand: Candidate | None) -> None:
        """
        Add a candidate unless it has no name or is already found.
        """
        if cand is None:
            return
        key = (
            cand.given.casefold(),
            cand.middle.casefold(),
            cand.surname.casefold(),
            cand.birth_year,
            cand.death_year,
        )
        if not any(key[:3]) or key in seen:
            return
        seen.add(key)
        found.append(cand)

    title = str(parsed.get("title") or "")
    descriptions = [str(d) for d in (parsed.get("description") or []) if str(d).strip()]
    subjects = [str(s) for s in (parsed.get("subjects") or []) if str(s).strip()]
    creators = [str(c) for c in (parsed.get("creators") or []) if str(c).strip()]
    places = (parsed.get("city") or []) + (parsed.get("state") or [])
    place_str = ", ".join(str(p) for p in places if str(p).strip())

    if query is not None:
        names = query_names(query)
        texts = (
            [(title, "subject", "title")]
            + [(d, "subject", "description") for d in descriptions]
            + [(s, "subject", "subject") for s in subjects]
            + [(c, "creator", "creator") for c in creators]
        )
        for text, role, source in texts:
            for cand in find_name_mentions(text, names, role, source, place_str):
                add_candidate(cand)

    if query is not None:
        # Only the person's own name counts when there is a person to match;
        # other people named in the record are not candidates for them.
        return found

    # Patterns like "Portrait of Abraham Lincoln (1809-1865)".
    combined_text = " ".join([title] + descriptions)
    for m in re.finditer(
        r"(?i:\b(?:portrait|photograph|picture|papers|letters?|correspondence"
        r"|account|biography)\s+(?:of\s+)?)"
        r"([A-Z][a-z'\-]+(?:\s+[A-Z][a-z'\-]+){1,2})",
        combined_text,
    ):
        words = _clean_words(m.group(1))
        headline_cand = _parse_candidate_from_words(
            words, role="subject", source="title"
        )
        if headline_cand:
            headline_cand.place = place_str
            born, died = _life_dates(combined_text[m.end() :])
            headline_cand.birth_year = born
            headline_cand.death_year = died
            add_candidate(headline_cand)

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
    )


def score_candidate(query: RecordQuery, candidate: Candidate) -> tuple[float, bool]:
    """Score candidate against the query (0.0 to 100.0)."""
    rec_cand = record_candidate(candidate)
    res: RecordScore = score_record(query, rec_cand)
    return res.score, res.compared_years


def best_match(query: RecordQuery, parsed: dict[str, Any]) -> MatchResult:
    """Return the highest scoring match between target query and the record."""
    candidates = candidates_from_record(parsed, query=query)
    if not candidates:
        return MatchResult(0.0, None, False, _("No name recognized"))

    best = MatchResult(0.0, None, False)
    for cand in candidates:
        score, compared = score_candidate(query, cand)
        if best.candidate is None or (score, compared) > (
            best.score,
            best.compared_years,
        ):
            best = MatchResult(score, cand, compared)

    return best


# ------------------------------------------------------------
#
# Search window
#
# ------------------------------------------------------------
# Records can name someone a while after they died (estate papers,
# memorials, histories).
YEARS_AFTER_DEATH = 30
# The span searched after a birth year when there is no death date.
SEARCH_LIFESPAN_YEARS = 95
# Wider margins for a birth year estimated from relatives.
ESTIMATE_MARGIN = 10
# No search starts earlier than this (DPLA takes four-digit years).
EARLIEST_SEARCH_YEAR = 1000


def search_window(query: RecordQuery) -> tuple[int, int] | None:
    """
    Return the (first, last) years to search for the person: birth to
    YEARS_AFTER_DEATH after death, or SEARCH_LIFESPAN_YEARS after birth when the
    death year is unknown. None when the person has no dates.
    """
    this_year = datetime.date.today().year
    born = query.birth_year
    died = query.death_year
    if born:
        start = born
    elif query.estimated_birth_year:
        start = query.estimated_birth_year - ESTIMATE_MARGIN
    elif died:
        start = died - 90
    else:
        return None
    if died:
        end = died + YEARS_AFTER_DEATH
    else:
        end = start + SEARCH_LIFESPAN_YEARS + (0 if born else ESTIMATE_MARGIN)
    # An estimate from relatives can be far off; DPLA takes four-digit years.
    if start > this_year:
        return None
    start = max(start, EARLIEST_SEARCH_YEAR)
    return start, max(start, min(end, this_year))


# ------------------------------------------------------------
#
# DPLA confidence
#
# ------------------------------------------------------------
# A name with no years to compare is worth this much of its score.
NAME_ONLY_FACTOR = 0.85
# The item's state is (or is not) one of the person's states.
PLACE_MATCH_FACTOR = 1.1
PLACE_MISMATCH_FACTOR = 0.75
# A common surname with only the name to go on (below the scan's 70%).
COMMON_NAME_FACTOR = 0.8
# The person is only an author, photographer or other creator of the item.
CREATOR_FACTOR = 0.8
# Items from before the person was this old are not about them.
MIN_AGE_YEARS = 10
# The record writes a different middle initial ("John Q. Smith" for
# John Adam Smith).
MIDDLE_CONFLICT_FACTOR = 0.7
# Items dated this many years after a death can still name the person (a
# memorial, a history), but less often.
POSTHUMOUS_YEARS = 40
POSTHUMOUS_FACTOR = 0.6
# The longest life assumed when there is no death year.
LIFESPAN_YEARS = 100


def _middle_conflicts(names: QueryNames, candidate: Candidate) -> bool:
    """
    Return True when the record's middle name cannot be the person's: a
    different initial that is not one of the person's surnames (a married
    woman written "Mary Kreizer Smith") or nicknames.
    """
    found = candidate.middle.split()
    if not found or not names.middle:
        return False
    first = found[0].casefold()
    others = {s.casefold() for s in names.surnames + names.nicknames}
    if first in others:
        return False
    return first[0] != names.middle[0][0].casefold()


def _record_dates_conflict(query: RecordQuery, parsed: dict[str, Any]) -> bool:
    """
    Return True when the record writes the person's name with life dates
    that cannot be theirs anywhere (a creator "White, Gilbert, 1720-1793"),
    so a bare mention elsewhere in it is of that other person too.
    """
    for cand in candidates_from_record(parsed, query=query):
        if (
            cand.source == "title"
            and cand.role == "subject"
            and not (cand.birth_year or cand.death_year)
        ):
            continue
        if query.birth_year and cand.birth_year:
            if abs(query.birth_year - cand.birth_year) > BIRTH_YEARS_APART:
                return True
        if query.death_year and cand.death_year:
            if abs(query.death_year - cand.death_year) > DEATH_YEARS_APART:
                return True
    return False


def dpla_confidence(
    query: RecordQuery, parsed: dict[str, Any], result: MatchResult
) -> float:
    """
    Return how likely a DPLA item is about the person, from 0 to 100: the
    name score, lowered when only the name could be compared, when the
    item's state is not one of the person's, for a common surname or a
    different middle initial, and for items dated long after the person
    died; 0 for items that end before the person was born or that start
    after any possible lifetime.
    """
    cand = result.candidate
    if cand is None or result.score <= 0:
        return 0.0
    names = query_names(query)
    score = result.score

    born = query.birth_year or query.estimated_birth_year
    slack = 0 if query.birth_year else 10
    if not born and query.death_year:
        born, slack = query.death_year - 80, 20
    if _record_dates_conflict(query, parsed):
        return 0.0
    span = item_years(parsed)
    if span and born:
        first, last = span
        if last < born - slack:
            return 0.0
        if query.birth_year and last < query.birth_year + MIN_AGE_YEARS:
            return 0.0
        if query.death_year:
            if first > query.death_year + POSTHUMOUS_YEARS:
                score *= POSTHUMOUS_FACTOR
        elif first > born + LIFESPAN_YEARS + slack:
            return 0.0

    if not result.compared_years:
        score *= NAME_ONLY_FACTOR

    person_states = set(extract_us_states(list(query.places or [])))
    item_states = set(extract_us_states([str(s) for s in parsed.get("state") or []]))
    place_agrees = bool(person_states & item_states)
    if person_states and item_states:
        score *= PLACE_MATCH_FACTOR if place_agrees else PLACE_MISMATCH_FACTOR

    if (
        is_common_surname(cand.surname)
        and not result.compared_years
        and not place_agrees
    ):
        score *= COMMON_NAME_FACTOR

    if _middle_conflicts(names, cand):
        score *= MIDDLE_CONFLICT_FACTOR

    if cand.role == "creator":
        score *= CREATOR_FACTOR

    return round(min(100.0, score), 1)


def match_text(result: MatchResult) -> str:
    """Format match score for display."""
    if result.candidate is None:
        return result.note or "-"
    if result.score <= 0:
        return _("No match")
    pct = f"{int(round(result.score))}%"
    if not result.compared_years:
        return f"{pct} ({_('name only')})"
    return pct
