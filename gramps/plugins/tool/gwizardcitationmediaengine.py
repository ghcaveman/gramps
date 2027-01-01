#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026       Kevin White <gocaveman@gmail.com>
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

"""Engine for analyzing, auditing, and linking media to citations in Gramps.

Provides identity extraction for Media and Citations, discordance and compatibility
scoring heuristics to prevent attaching images to wrong sources/citations, and
scanner routines to promote, unpack, and link media.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import re
import logging
from dataclasses import dataclass, field
from typing import Any, Iterable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbReadBase, DbWriteBase
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import (
    Citation,
    EventRoleType,
    EventType,
    MediaRef,
    SrcAttribute,
)
from gramps.gen.types import (
    CitationGrampsID,
    CitationHandle,
    EventHandle,
    MediaGrampsID,
    MediaHandle,
    PersonHandle,
    SourceHandle,
)
from gramps.plugins.tool.gwizardcitationshared import replace_citation

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext
LOG = logging.getLogger(__name__)

# -------------------------------------------------------------------------
#
# Classification dictionaries & conflict categories
#
# -------------------------------------------------------------------------
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "census": [
        "census",
        "population schedule",
        "enumeration",
        "census schedule",
        "federal census",
        "state census",
    ],
    "birth": [
        "birth",
        "born",
        "baptism",
        "christening",
        "natal",
        "birth certificate",
        "parish register",
    ],
    "death": [
        "death",
        "died",
        "decease",
        "obituary",
        "funeral",
        "burial",
        "interment",
        "cemetery",
        "grave",
        "tombstone",
        "headstone",
        "memorial",
        "death certificate",
    ],
    "marriage": [
        "marriage",
        "married",
        "wedding",
        "matrimony",
        "spousal",
        "divorce",
        "marriage license",
        "marriage certificate",
        "banns",
    ],
    "military": [
        "military",
        "draft",
        "enlistment",
        "service",
        "veteran",
        "regiment",
        "army",
        "navy",
        "pension",
        "wwi",
        "wwii",
        "civil war",
    ],
    "probate": [
        "probate",
        "will",
        "testament",
        "estate",
        "executor",
        "administration",
        "intestate",
    ],
    "land": [
        "deed",
        "land grant",
        "land patent",
        "homestead",
        "property conveyance",
        "indenture",
    ],
    "directory": [
        "directory",
        "city directory",
        "gazetteer",
        "telephone directory",
    ],
    "immigration": [
        "passenger",
        "manifest",
        "immigration",
        "naturalization",
        "border crossing",
        "ship arrival",
    ],
    "portrait": [
        "portrait",
        "photo",
        "photograph",
        "headshot",
        "picture",
        "snapshot",
    ],
}

# Incompatible category pairings for documentary evidence
INCOMPATIBLE_CATEGORIES: dict[str, set[str]] = {
    "census": {"marriage", "death", "military", "probate", "land", "immigration"},
    "marriage": {"census", "birth", "death", "probate", "land", "military"},
    "birth": {"marriage", "death", "census", "probate", "land", "military"},
    "death": {"marriage", "birth", "census", "land"},
    "probate": {"census", "marriage", "birth"},
    "military": {"census", "marriage", "birth"},
    "land": {"census", "marriage", "birth", "death"},
}


# -------------------------------------------------------------------------
#
# Data models
#
# -------------------------------------------------------------------------


# ------------------------------------------------------------
#
# MediaIdentity
#
# ------------------------------------------------------------
@dataclass
class MediaIdentity:
    """Structured identity tokens extracted from a Media object."""

    handle: MediaHandle = MediaHandle("")
    gramps_id: MediaGrampsID = MediaGrampsID("")
    path: str = ""
    desc: str = ""
    filename: str = ""
    year: str = ""
    #: Years in the image's title ("City Directories, 1822-1995"), used when
    #: it gives no year of its own.
    year_range: tuple[int, int] | None = None
    category: str = ""
    doc_type: str = ""
    surname: str = ""
    given: str = ""
    sheet_page: str = ""
    is_portrait: bool = False
    raw_tokens: list[str] = field(default_factory=list)


# ------------------------------------------------------------
#
# CitationIdentity
#
# ------------------------------------------------------------
@dataclass
class CitationIdentity:
    """Structured identity tokens extracted from a Citation and its Source."""

    handle: CitationHandle = CitationHandle("")
    gramps_id: CitationGrampsID = CitationGrampsID("")
    source_handle: SourceHandle = SourceHandle("")
    source_title: str = ""
    source_author: str = ""
    source_pub: str = ""
    page: str = ""
    year: str = ""
    #: Years the source collection covers ("Scotland, Marriages, 1561-1910"),
    #: used when the citation itself gives no year. A range is never a year.
    year_range: tuple[int, int] | None = None
    #: The years of the events that cite it, when it states no year of its own.
    #: One of them may be the record's; the others never rule an image out.
    event_years: set[int] = field(default_factory=set)
    category: str = ""
    #: Every category named in the title and the page.
    categories: set[str] = field(default_factory=set)
    doc_type: str = ""
    surnames: list[str] = field(default_factory=list)
    givens: list[str] = field(default_factory=list)
    event_types: list[str] = field(default_factory=list)
    sheet_page: str = ""
    has_media: bool = False
    media_handles: list[MediaHandle] = field(default_factory=list)
    raw_tokens: list[str] = field(default_factory=list)


# ------------------------------------------------------------
#
# CompatibilityResult
#
# ------------------------------------------------------------
@dataclass
class CompatibilityResult:
    """Evaluation result comparing a Media object and a Citation."""

    score: int = 0
    status: str = "ambiguous"  # safe | ambiguous | conflict
    is_match: bool = False
    reasons: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


# -------------------------------------------------------------------------
#
# Helper utilities
#
# -------------------------------------------------------------------------
_YEAR_RANGE_RE = re.compile(
    r"(?<!\d)(1\d{3}|20\d{2})\s*[-\u2013\u2014]\s*(?:ca?\.\s*)?(1\d{3}|20\d{2}|current|present)"
    r"(?![\w])",
    re.IGNORECASE,
)


# Not the number of a film or a series ("M1951", "T2097"): a letter or two and
# digits. "Census1940" is a year.
_SINGLE_YEAR_RE = re.compile(
    r"(?:^|[^\dA-Za-z]|[A-Za-z]{3})(1[5-9]\d{2}|20\d{2})(?!\d)"
)


def extract_year(text: str) -> str:
    """
    Extract a 4-digit calendar year (1500-2099) from text, if present. The
    ends of a range ("1822-1995") are bounds, not the year of anything.
    """
    match = _SINGLE_YEAR_RE.search(_YEAR_RANGE_RE.sub(" ", text or ""))
    return match.group(1) if match else ""


def extract_year_range(text: str) -> tuple[int, int] | None:
    """Return the years that a text covers, such as ``1561-1910``.

    Two ranges ("1917-1919, 1934-1948") are taken as one, from the first year
    to the last. "current" and "present" as the end of a range are open-ended.
    """
    years: list[int] = []
    for match in _YEAR_RANGE_RE.finditer(text or ""):
        start = int(match.group(1))
        end_text = match.group(2).lower()
        end = 9999 if end_text in ("current", "present") else int(end_text)
        if start <= end:
            years += [start, end]
    return (min(years), max(years)) if years else None


_SHEET_PAGE_RE = re.compile(
    r"(?i)(?:^|[\W_])(?:sheet|page|p\.|cert|certificate|line)[\s_]*"
    r"([0-9]+[a-z]?)(?=$|[\W_])"
)
_YEAR_RE = re.compile(r"1[5-9][0-9]{2}|20[0-9]{2}")


def extract_sheet_page(text: str) -> str:
    """Extract sheet, page, or certificate numbers from text."""
    if not text:
        return ""
    # Sheet 12A, Sheet_12A, Sheet 12, p. 45, page 123, cert 402, ed 16-100.
    # A bare year after the word ("Death_Certificate_1860") is a date, not a
    # number on the document, so it is skipped.
    for m in _SHEET_PAGE_RE.finditer(text):
        value = m.group(1)
        if not _YEAR_RE.fullmatch(value):
            return value.upper()
    m_num = re.search(r"(?i)(?:^|[\W_])ed[\s_]*([0-9]+[\-_][0-9]+)(?:$|[\W_])", text)
    if m_num:
        return m_num.group(1)
    return ""


def detect_categories(text: str) -> list[str]:
    """Detect every genealogical document category that keywords name."""
    lower = re.sub(r"[\W_]+", " ", text or "").lower()
    # Plurals count too: "Scotland, Marriages" is a marriage source.
    return [
        cat
        for cat, kws in CATEGORY_KEYWORDS.items()
        if any(re.search(rf"\b{re.escape(kw)}(?:s|es)?\b", lower) for kw in kws)
    ]


def detect_category(text: str) -> str:
    """Detect primary genealogical document category from keywords."""
    return next(iter(detect_categories(text)), "")


_ONLINE_TREE_RE = re.compile(
    r"\b(?:wikitree|geni|(?:family|member) trees?)\b", re.IGNORECASE
)


def clean_name_token(text: str) -> str:
    """Clean a surname or given name string for matching."""
    return re.sub(r"[^\w\-]", "", text or "").strip().lower()


# -------------------------------------------------------------------------
#
# Extractors
#
# -------------------------------------------------------------------------
def extract_media_identity(media: Any, db: DbReadBase | None = None) -> MediaIdentity:
    """Extract identity tokens from a Media primary object."""
    if media is None:
        return MediaIdentity()

    handle = MediaHandle(str(media.get_handle() or ""))
    gid = MediaGrampsID(str(media.get_gramps_id() or ""))
    raw_path = str(media.get_path() or "")
    desc = str(media.get_description() or "")

    basename = os.path.basename(raw_path)
    stem, _ext = os.path.splitext(basename)

    combined_text = f"{stem} {desc}"
    year = extract_year(combined_text)
    if not year and hasattr(media, "get_date_object"):
        date_obj = media.get_date_object()
        if date_obj and hasattr(date_obj, "get_year"):
            y = date_obj.get_year()
            if y:
                year = str(y)

    year_range = None if year else extract_year_range(combined_text)

    cat = detect_category(combined_text)
    sheet_page = extract_sheet_page(combined_text)

    # Detect portrait vs documentary evidence
    is_portrait = cat == "portrait" or bool(
        re.search(
            r"\b(?:portrait|headshot|profile photo|gravestone photo)\b",
            combined_text,
            re.IGNORECASE,
        )
    )

    # Extract name parts from filename or description (e.g., Smith_John_1940)
    surname = ""
    given = ""
    # A single letter starts a film number: Ancestry's "M-T0627-01890-00171".
    name_match = re.search(r"^([a-zA-Z][a-zA-Z\-']+)[_,\-\s]+([a-zA-Z\-']+)", stem)
    if name_match:
        part1 = name_match.group(1)
        part2 = name_match.group(2)
        if (
            detect_category(part1) == ""
            and detect_category(part2) == ""
            and not extract_year(part1)
        ):
            surname = clean_name_token(part1)
            given = clean_name_token(part2)

    tokens = [t.lower() for t in re.split(r"[\W_]+", f"{stem} {desc}") if len(t) >= 3]

    return MediaIdentity(
        handle=handle,
        gramps_id=gid,
        path=raw_path,
        desc=desc,
        filename=stem,
        year=year,
        year_range=year_range,
        category=cat,
        doc_type=cat or "document",
        surname=surname,
        given=given,
        sheet_page=sheet_page,
        is_portrait=is_portrait,
        raw_tokens=tokens,
    )


def _dates_the_record(event_type: str, category: str) -> bool:
    """
    Return whether an event of this type happened when the record was made. A
    birth, death or marriage did for a record of just that; other records only
    mention it, years later.
    """
    vital = detect_category(event_type)
    return vital not in ("birth", "death", "marriage") or vital == category


def extract_citation_identity(db: DbReadBase, citation: Any) -> CitationIdentity:
    """Extract identity tokens from a Citation object and its Source."""
    if citation is None:
        return CitationIdentity()

    handle = CitationHandle(str(citation.get_handle() or ""))
    gid = CitationGrampsID(str(citation.get_gramps_id() or ""))
    page = str(citation.get_page() or "").strip()

    src_handle = SourceHandle(str(citation.get_reference_handle() or ""))
    src_title = ""
    src_author = ""
    src_pub = ""
    if db and src_handle and hasattr(db, "get_source_from_handle"):
        src = db.get_source_from_handle(src_handle)
        if src:
            src_title = str(src.get_title() or "").strip()
            src_author = str(src.get_author() or "").strip()
            src_pub = str(src.get_publication_info() or "").strip()

    # The citation's own year comes first: its page ("Inverness, 1912,
    # entry 33"), then its date, then (below) its event's date. A source
    # title usually names a whole collection ("Scotland, Marriages,
    # 1561-1910"); its range is kept as bounds, never taken as the year.
    # Only a single year in the title ("1900 United States Federal Census")
    # stands for the citation's year.
    title_text = f"{src_title} {src_pub}"
    year_range = extract_year_range(title_text)
    year = extract_year(page)
    # The date of an online tree's citation is the day someone looked at it.
    if (
        not year
        and not _ONLINE_TREE_RE.search(title_text)
        and hasattr(citation, "get_date_object")
    ):
        date_obj = citation.get_date_object()
        if date_obj and hasattr(date_obj, "get_year"):
            y = date_obj.get_year()
            if y:
                year = str(y)
    if not year and year_range is None:
        year = extract_year(title_text)

    # The title says what the collection is. A page can name others: "Records
    # of the Bureau of the Census" is where veterans' schedules are kept.
    cat = detect_category(src_title) or detect_category(f"{page} {src_pub}")
    categories = set(detect_categories(f"{src_title} {page} {src_pub}"))
    sheet_page = extract_sheet_page(page)

    surnames: list[str] = []
    givens: list[str] = []
    event_types: list[str] = []
    event_years: set[int] = set()
    states_year = bool(year)

    # Inspect backlinks from citation to Person, Family, or Event
    if db and hasattr(db, "find_backlink_handles") and handle:
        try:
            for cname, b_handle in db.find_backlink_handles(handle):
                if cname == "Person":
                    person = (
                        db.get_person_from_handle(b_handle)
                        if hasattr(db, "get_person_from_handle")
                        else None
                    )
                    if person and person.get_primary_name():
                        pname = person.get_primary_name()
                        s = clean_name_token(pname.get_surname())
                        g = clean_name_token(pname.get_first_name())
                        if s and s not in surnames:
                            surnames.append(s)
                        if g and g not in givens:
                            givens.append(g)
                elif cname == "Family":
                    family = (
                        db.get_family_from_handle(b_handle)
                        if hasattr(db, "get_family_from_handle")
                        else None
                    )
                    if family and hasattr(family, "get_father_handle"):
                        f_h = family.get_father_handle()
                        father = (
                            db.get_person_from_handle(f_h)
                            if (f_h and hasattr(db, "get_person_from_handle"))
                            else None
                        )
                        if father and father.get_primary_name():
                            s = clean_name_token(
                                father.get_primary_name().get_surname()
                            )
                            if s and s not in surnames:
                                surnames.append(s)
                elif cname == "Event":
                    event = (
                        db.get_event_from_handle(b_handle)
                        if hasattr(db, "get_event_from_handle")
                        else None
                    )
                    if event:
                        e_type = str(event.get_type() or "")
                        if e_type and e_type not in event_types:
                            event_types.append(e_type)
                        if hasattr(event, "get_date_object"):
                            ed = event.get_date_object()
                            if ed and hasattr(ed, "get_year") and ed.get_year():
                                if not states_year:
                                    event_years.add(ed.get_year())
                                if not year and _dates_the_record(e_type, cat):
                                    year = str(ed.get_year())
        except Exception:
            pass

    if not cat and event_types:
        # A citation on a Marriage event is a marriage record.
        cat = detect_category(" ".join(event_types))

    # Existing media links on this citation
    media_handles: list[MediaHandle] = []
    if hasattr(citation, "get_media_list"):
        for mref in citation.get_media_list() or []:
            ref = MediaHandle(str(getattr(mref, "ref", "") or ""))
            if ref and ref not in media_handles:
                media_handles.append(ref)

    tokens = [
        t.lower()
        for t in re.split(r"[\W_]+", f"{src_title} {page} {src_pub}")
        if len(t) >= 3
    ]

    return CitationIdentity(
        handle=handle,
        gramps_id=gid,
        source_handle=src_handle,
        source_title=src_title,
        source_author=src_author,
        source_pub=src_pub,
        page=page,
        year=year,
        year_range=year_range,
        event_years=event_years,
        category=cat,
        categories=categories,
        doc_type=cat or "document",
        surnames=surnames,
        givens=givens,
        event_types=event_types,
        sheet_page=sheet_page,
        has_media=len(media_handles) > 0,
        media_handles=media_handles,
        raw_tokens=tokens,
    )


# -------------------------------------------------------------------------
#
# Compatibility heuristic & scoring
#
# -------------------------------------------------------------------------
_SOCIAL_SECURITY_RE = re.compile(r"social[\W_]+security", re.IGNORECASE)


def _words_of(text: str) -> set[str]:
    """Return the words of a text, in lower case."""
    return set(re.split(r"[\W_]+", text.lower()))


def compute_citation_media_compatibility(
    media: MediaIdentity, citation: CitationIdentity
) -> CompatibilityResult:
    """Compute compatibility score and list matches/conflicts between Media and Citation."""
    score = 0
    reasons: list[str] = []
    conflicts: list[str] = []

    # 1. Document Category Compatibility
    if media.category and citation.category:
        if media.category == citation.category:
            score += 35
            reasons.append(
                _("Category match: {category} (+35)").format(
                    category=media.category.title()
                )
            )
        elif (
            citation.category in INCOMPATIBLE_CATEGORIES.get(media.category, set())
            and media.category not in citation.categories
        ):
            score -= 50
            conflicts.append(
                _(
                    "Severe category conflict: image is '{media_category}' but "
                    "citation is '{citation_category}'"
                ).format(
                    media_category=media.category.title(),
                    citation_category=citation.category.title(),
                )
            )
    elif media.is_portrait:
        # Portraits attached to documentary citations (like census or wills) are suspect
        if citation.category in {"census", "probate", "land"}:
            score -= 20
            conflicts.append(
                _(
                    "Type conflict: personal portrait matched with archival document "
                    "citation"
                )
            )

    if (
        _SOCIAL_SECURITY_RE.search(citation.source_title)
        and media.category == "death"
        and not _SOCIAL_SECURITY_RE.search(f"{media.filename} {media.desc}")
    ):
        score -= 50
        conflicts.append(
            _("A Social Security index is not the source of a death certificate")
        )

    # 2. Chronological Year Matching
    citation_year = citation.year
    if media.year and citation.event_years:
        # The nearest event the citation is for, if that is the image's year.
        nearest = min(citation.event_years, key=lambda y: abs(y - int(media.year)))
        if abs(nearest - int(media.year)) <= 1:
            citation_year = str(nearest)
    if media.year and citation_year:
        try:
            m_yr = int(media.year)
            c_yr = int(citation_year)
            diff = abs(m_yr - c_yr)
            if diff == 0:
                score += 30
                reasons.append(
                    _("Exact year match: {year} (+30)").format(year=media.year)
                )
            elif diff == 1:
                score += 20
                reasons.append(
                    _(
                        "Contemporary year match: {media_year} vs {citation_year} (+20)"
                    ).format(media_year=media.year, citation_year=citation_year)
                )
            elif diff > 1:
                # Severity scales with distance
                penalty = min(60, 20 + diff * 5)
                score -= penalty
                conflicts.append(
                    _(
                        "Year mismatch: image is {media_year} vs citation is "
                        "{citation_year} (diff {difference})"
                    ).format(
                        media_year=media.year,
                        citation_year=citation_year,
                        difference=diff,
                    )
                )
        except ValueError:
            pass
    elif media.year and citation.year_range:
        # No year for the citation itself: the collection's years still
        # rule out an image from outside them.
        try:
            m_yr = int(media.year)
            low, high = citation.year_range
            if low <= m_yr <= high:
                score += 10
                reasons.append(
                    _("Year {year} is within the collection's years (+10)").format(
                        year=media.year
                    )
                )
            else:
                score -= 30
                conflicts.append(
                    _(
                        "Year mismatch: image is {media_year}, outside the "
                        "collection's years {low}-{high}"
                    ).format(
                        media_year=media.year,
                        low=low,
                        high=high if high != 9999 else _("present"),
                    )
                )
        except ValueError:
            pass

    elif media.year_range and citation.year:
        # An image named after its collection: only a year outside it conflicts.
        low, high = media.year_range
        if not low <= int(citation.year) <= high:
            score -= 30
            conflicts.append(
                _(
                    "Year mismatch: citation is {citation_year}, outside the "
                    "image's years {low}-{high}"
                ).format(
                    citation_year=citation.year,
                    low=low,
                    high=high if high != 9999 else _("present"),
                )
            )

    # 3. Surname & Family Matching
    if media.surname and citation.surnames:
        if media.surname in citation.surnames:
            score += 25
            reasons.append(
                _("Surname match: {surname} (+25)").format(
                    surname=media.surname.title()
                )
            )
        elif media.surname not in _words_of(citation.source_title):
            # Surnames exist in both but none match. A word of the source's
            # title ("Lancaster, Pennsylvania, ... Records") is no surname.
            score -= 25
            conflicts.append(
                _(
                    "Surname mismatch: image specifies '{media_surname}' but citation "
                    "references [{citation_surnames}]"
                ).format(
                    media_surname=media.surname.title(),
                    citation_surnames=", ".join(s.title() for s in citation.surnames),
                )
            )

    # 4. Given Name Matching
    if media.given and citation.givens:
        if media.given in citation.givens:
            score += 10
            reasons.append(
                _("Given name match: {given} (+10)").format(given=media.given.title())
            )

    # 5. Page / Sheet / Line Number Matching
    if media.sheet_page and citation.sheet_page:
        if media.sheet_page == citation.sheet_page:
            score += 25
            reasons.append(
                _("Sheet/Page match: {page} (+25)").format(page=media.sheet_page)
            )
        else:
            score -= 30
            conflicts.append(
                _(
                    "Sheet/Page mismatch: image mentions {media_page} vs citation "
                    "specifies {citation_page}"
                ).format(media_page=media.sheet_page, citation_page=citation.sheet_page)
            )

    # 6. Keyword overlap bonus
    if media.raw_tokens and citation.raw_tokens:
        overlap = set(media.raw_tokens).intersection(set(citation.raw_tokens))
        # Filter out trivial common words
        meaningful = {
            w
            for w in overlap
            if w
            not in {
                "the",
                "and",
                "for",
                "with",
                "from",
                "page",
                "image",
                "media",
                "record",
            }
        }
        if meaningful:
            pts = min(15, len(meaningful) * 5)
            score += pts
            reasons.append(
                _("Keyword overlap [{keywords}] (+{points})").format(
                    keywords=", ".join(meaningful), points=pts
                )
            )

    # Normalization & Status Assignment
    score = max(0, min(score, 100))

    if conflicts:
        status = "conflict"
        is_match = False
    elif score >= 70:
        status = "safe"
        is_match = True
    elif score >= 40:
        status = "ambiguous"
        is_match = True
    else:
        status = "ambiguous"
        is_match = False

    return CompatibilityResult(
        score=score,
        status=status,
        is_match=is_match,
        reasons=reasons,
        conflicts=conflicts,
    )


# -------------------------------------------------------------------------
#
# Scanner routines
#
# -------------------------------------------------------------------------
def find_promotable_gallery_media(db: DbReadBase) -> list[dict[str, Any]]:
    """Find document media in Person or Event galleries that match an attached Citation."""
    if not db:
        return []

    results: list[dict[str, Any]] = []

    # 1. Person galleries
    if hasattr(db, "iter_people"):
        for person in db.iter_people():
            p_media_refs = list(person.get_media_list() or [])
            p_cit_refs = list(person.get_citation_list() or [])
            if not p_media_refs or not p_cit_refs:
                continue

            person_name = ""
            if person.get_primary_name():
                person_name = (
                    f"{person.get_primary_name().get_surname()}, "
                    f"{person.get_primary_name().get_first_name()}"
                )

            for mref in p_media_refs:
                m_handle = str(getattr(mref, "ref", "") or "")
                media_obj = (
                    db.get_media_from_handle(m_handle)
                    if hasattr(db, "get_media_from_handle")
                    else None
                )
                if not media_obj:
                    continue

                m_id = extract_media_identity(media_obj, db)
                if m_id.is_portrait:
                    continue  # Keep genuine portraits in person gallery

                for cit_h in p_cit_refs:
                    cit_obj = (
                        db.get_citation_from_handle(cit_h)
                        if hasattr(db, "get_citation_from_handle")
                        else None
                    )
                    if not cit_obj:
                        continue
                    if m_handle in [str(r.ref) for r in cit_obj.get_media_list() or []]:
                        continue  # Already attached to citation

                    c_id = extract_citation_identity(db, cit_obj)
                    compat = compute_citation_media_compatibility(m_id, c_id)

                    if compat.is_match and compat.score >= 50:
                        results.append(
                            {
                                "action": "promote_from_person",
                                "media_handle": m_handle,
                                "citation_handle": cit_h,
                                "owner_handle": person.get_handle(),
                                "owner_type": "Person",
                                "owner_display": (
                                    f"Person: {person_name} [{person.get_gramps_id()}]"
                                ),
                                "media_identity": m_id,
                                "citation_identity": c_id,
                                "compatibility": compat,
                            }
                        )

    # 2. Event galleries
    if hasattr(db, "iter_events"):
        for event in db.iter_events():
            e_media_refs = list(event.get_media_list() or [])
            e_cit_refs = list(event.get_citation_list() or [])
            if not e_media_refs or not e_cit_refs:
                continue

            e_type = str(event.get_type() or "Event")

            for mref in e_media_refs:
                m_handle = str(getattr(mref, "ref", "") or "")
                media_obj = (
                    db.get_media_from_handle(m_handle)
                    if hasattr(db, "get_media_from_handle")
                    else None
                )
                if not media_obj:
                    continue

                m_id = extract_media_identity(media_obj, db)

                for cit_h in e_cit_refs:
                    cit_obj = (
                        db.get_citation_from_handle(cit_h)
                        if hasattr(db, "get_citation_from_handle")
                        else None
                    )
                    if not cit_obj:
                        continue
                    if m_handle in [str(r.ref) for r in cit_obj.get_media_list() or []]:
                        continue

                    c_id = extract_citation_identity(db, cit_obj)
                    compat = compute_citation_media_compatibility(m_id, c_id)

                    if compat.is_match and compat.score >= 50:
                        results.append(
                            {
                                "action": "promote_from_event",
                                "media_handle": m_handle,
                                "citation_handle": cit_h,
                                "owner_handle": event.get_handle(),
                                "owner_type": "Event",
                                "owner_display": (
                                    f"Event: {e_type} [{event.get_gramps_id()}]"
                                ),
                                "media_identity": m_id,
                                "citation_identity": c_id,
                                "compatibility": compat,
                            }
                        )

    for item in results:
        limit_to_owner(db, item)
    return results


def find_unpackable_source_media(db: DbReadBase) -> list[dict[str, Any]]:
    """Find media attached at the Source level that should be unpacked to Citations."""
    if not db or not hasattr(db, "iter_sources"):
        return []

    # Map citations by source handle
    citations_by_source: dict[str, list[Any]] = {}
    if hasattr(db, "iter_citations"):
        for cit in db.iter_citations():
            s_h = str(cit.get_reference_handle() or "")
            if s_h:
                citations_by_source.setdefault(s_h, []).append(cit)

    results: list[dict[str, Any]] = []

    for src in db.iter_sources():
        src_h = str(src.get_handle() or "")
        src_media = list(src.get_media_list() or [])
        # Only unpack if source has media AND child citations
        if not src_media or src_h not in citations_by_source:
            continue

        cits = citations_by_source[src_h]
        for mref in src_media:
            m_handle = str(getattr(mref, "ref", "") or "")
            media_obj = (
                db.get_media_from_handle(m_handle)
                if hasattr(db, "get_media_from_handle")
                else None
            )
            if not media_obj:
                continue

            m_id = extract_media_identity(media_obj, db)

            best_match: tuple[Any, CompatibilityResult] | None = None
            for cit in cits:
                c_id = extract_citation_identity(db, cit)
                compat = compute_citation_media_compatibility(m_id, c_id)
                if compat.is_match and (
                    best_match is None or compat.score > best_match[1].score
                ):
                    best_match = (cit, compat)

            if best_match and best_match[1].score >= 60:
                best_cit, best_compat = best_match
                results.append(
                    {
                        "action": "unpack_from_source",
                        "media_handle": m_handle,
                        "citation_handle": best_cit.get_handle(),
                        "owner_handle": src_h,
                        "owner_type": "Source",
                        "owner_display": (
                            f"Source: {src.get_title()} [{src.get_gramps_id()}]"
                        ),
                        "media_identity": m_id,
                        "citation_identity": extract_citation_identity(db, best_cit),
                        "compatibility": best_compat,
                    }
                )

    for item in results:
        limit_to_owner(db, item)
    return results


def find_orphan_media_matches(db: DbReadBase) -> list[dict[str, Any]]:
    """Match orphan or unlinked media files to media-less citations."""
    if not db or not hasattr(db, "iter_media") or not hasattr(db, "iter_citations"):
        return []

    # Find citations lacking media
    citations_without_media = []
    for cit in db.iter_citations():
        if not cit.get_media_list():
            citations_without_media.append(cit)

    if not citations_without_media:
        return []

    # Cache citation identities
    cit_ids = [
        (cit, extract_citation_identity(db, cit)) for cit in citations_without_media
    ]

    results: list[dict[str, Any]] = []

    for media in db.iter_media():
        m_handle = str(media.get_handle() or "")
        # Check if media is unreferenced or orphan (no backlinks to any object)
        backlinks = (
            list(db.find_backlink_handles(m_handle))
            if hasattr(db, "find_backlink_handles")
            else []
        )
        if backlinks:
            continue

        m_id = extract_media_identity(media, db)
        if m_id.is_portrait:
            continue

        for cit, c_id in cit_ids:
            compat = compute_citation_media_compatibility(m_id, c_id)
            if compat.is_match and compat.score >= 70 and not compat.conflicts:
                results.append(
                    {
                        "action": "link_orphan",
                        "media_handle": m_handle,
                        "citation_handle": cit.get_handle(),
                        "owner_handle": "",
                        "owner_type": "None",
                        "owner_display": _("Orphan / Unlinked Media"),
                        "media_identity": m_id,
                        "citation_identity": c_id,
                        "compatibility": compat,
                    }
                )

    for item in results:
        limit_to_owner(db, item)
    return results


def audit_existing_citation_media_links(db: DbReadBase) -> list[dict[str, Any]]:
    """Audit citations currently referencing media to identify suspect attachments."""
    if not db or not hasattr(db, "iter_citations"):
        return []

    issues: list[dict[str, Any]] = []

    for cit in db.iter_citations():
        m_list = list(cit.get_media_list() or [])
        if not m_list:
            continue

        c_id = extract_citation_identity(db, cit)

        for mref in m_list:
            m_handle = str(getattr(mref, "ref", "") or "")
            media_obj = (
                db.get_media_from_handle(m_handle)
                if hasattr(db, "get_media_from_handle")
                else None
            )
            if not media_obj:
                continue

            m_id = extract_media_identity(media_obj, db)
            compat = compute_citation_media_compatibility(m_id, c_id)

            if compat.status == "conflict" or (compat.conflicts and compat.score < 40):
                issues.append(
                    {
                        "citation_handle": cit.get_handle(),
                        "media_handle": m_handle,
                        "citation_identity": c_id,
                        "media_identity": m_id,
                        "compatibility": compat,
                    }
                )

    return issues


def _people_using(db: DbReadBase, handle: str) -> list[PersonHandle]:
    """Return the people whose records use an object, such as a citation."""
    people: dict[str, None] = {}

    def add_users(handle: str) -> None:
        """Add the people of the records that use this object."""
        for class_name, user in db.find_backlink_handles(
            handle, ["Person", "Family", "Event"]
        ):
            if class_name == "Event":
                add_users(user)
            elif class_name == "Person":
                people[user] = None
            else:
                family = db.get_family_from_handle(user)
                for parent in (family.get_father_handle(), family.get_mother_handle()):
                    if parent:
                        people[parent] = None

    add_users(handle)
    return [PersonHandle(person) for person in people]


def citation_people(db: DbReadBase, citation_handle: str) -> list[str]:
    """Return the names and IDs of the people that a citation is for."""
    names = []
    for handle in _people_using(db, citation_handle):
        person = db.get_person_from_handle(handle)
        names.append(f"{name_displayer.display(person)} ({person.get_gramps_id()})")
    return sorted(names)


def _serves_several(db: DbReadBase, citation: Citation) -> bool:
    """
    Return whether a citation stands for the records of several people.

    One without details says only which collection a record is in, so merging
    such citations leaves one for everybody. A couple can share one record.
    """
    if (citation.get_page() or "").strip():
        return False
    people = set(_people_using(db, citation.get_handle()))
    if len(people) < 2:
        return False
    person = db.get_person_from_handle(next(iter(people)))
    for handle in person.get_family_handle_list():
        family = db.get_family_from_handle(handle)
        if people <= {family.get_father_handle(), family.get_mother_handle()}:
            return False
    return True


# "I00283_White_Howard": Media Fix starts a file name with the person's ID.
_NAMED_FOR_RE = re.compile(r"(I\d+)[_\-\s]")


def limit_to_owner(db: DbReadBase, item: dict[str, Any]) -> None:
    """
    Keep an image off the other people of a citation that serves several.

    The item's "people" are then the ones who get a copy of the citation with
    the image. If nothing says whose image it is, the match is only offered
    for review.
    """
    item["people"] = []
    citation = db.get_citation_from_handle(item["citation_handle"])
    if not _serves_several(db, citation):
        return
    if item["owner_type"] == "Person":
        owners = [item["owner_handle"]]
    elif item["owner_type"] == "Event":
        owners = list(_people_using(db, item["owner_handle"]))
    else:
        named = _NAMED_FOR_RE.match(item["media_identity"].filename)
        person = db.get_person_from_gramps_id(named.group(1)) if named else None
        owners = [person.get_handle()] if person else []
    users = set(_people_using(db, item["citation_handle"]))
    item["people"] = [PersonHandle(owner) for owner in owners if owner in users]
    compat = item["compatibility"]
    if item["people"]:
        compat.reasons.append(
            _(
                "Others use this citation too: only the image's owner gets a "
                "copy with the image"
            )
        )
    else:
        compat.status = "ambiguous"
        compat.score = min(compat.score, 69)
        compat.reasons.append(
            _("Several people use this citation: check whose record the image is")
        )


def find_mixed_sources(db: DbReadBase) -> list[dict[str, Any]]:
    """
    Find sources that hold citations of another kind of record, such as death
    records under "Marriage Records". It happens when two sources of one
    publisher are merged. A single odd citation is left to the image check.
    """
    found: dict[SourceHandle, dict[str, list[CitationHandle]]] = {}
    for citation in db.iter_citations():
        handle = citation.get_reference_handle()
        if not handle:
            continue
        kinds = set(detect_categories(db.get_source_from_handle(handle).get_title()))
        # Every kind that goes with the title rules the citation out.
        other = set.intersection(
            *(INCOMPATIBLE_CATEGORIES.get(kind, set()) for kind in kinds or {""})
        )
        if not other:
            continue
        # The name of the office is not the kind of its records.
        page = re.sub(r"(?i)bureau of the census", " ", citation.get_page())
        texts = [page]
        for ref in citation.get_media_list():
            media = db.get_media_from_handle(ref.ref)
            name = os.path.basename(media.get_path().replace("\\", "/"))
            texts.append(f"{os.path.splitext(name)[0]} {media.get_description()}")
        for text in texts:
            named = detect_categories(text)
            if named and not kinds.intersection(named) and named[0] in other:
                found.setdefault(handle, {}).setdefault(named[0], []).append(
                    CitationHandle(citation.get_handle())
                )
                break
            if kinds.intersection(named):
                break

    rows = []
    for handle, by_kind in found.items():
        kind, citations = max(by_kind.items(), key=lambda item: len(item[1]))
        if len(citations) < 2:
            continue
        source = db.get_source_from_handle(handle)
        rows.append(
            {
                "source_handle": handle,
                "source_id": source.get_gramps_id(),
                "title": source.get_title(),
                "kind": kind,
                "number": len(citations),
                "citations": citations,
            }
        )
    return sorted(rows, key=lambda row: (-row["number"], row["source_id"]))


# Not a gravestone, an obituary or an index page, which can name several people.
_SHARED_BY_NATURE_RE = re.compile(
    r"(?i)index|obituar|grave|headstone|tombstone|cemetery|memorial|funeral|burial"
)


def find_shared_death_images(db: DbReadBase) -> list[dict[str, Any]]:
    """Find death record images attached to deaths of different years."""
    deaths: dict[MediaHandle, dict[PersonHandle, int]] = {}
    for person in db.iter_people():
        for event_ref in person.get_event_ref_list():
            if event_ref.get_role() != EventRoleType.PRIMARY:
                continue
            event = db.get_event_from_handle(event_ref.ref)
            year = event.get_date_object().get_year()
            if event.get_type() != EventType.DEATH or not year:
                continue
            refs = list(event.get_media_list())
            for handle in event.get_citation_list():
                refs += db.get_citation_from_handle(handle).get_media_list()
            for ref in refs:
                deaths.setdefault(ref.ref, {})[person.get_handle()] = year

    rows = []
    for media_handle, years in deaths.items():
        # Dates a year apart can be two estimates of one death.
        if len(years) < 2 or max(years.values()) - min(years.values()) < 2:
            continue
        media = db.get_media_from_handle(media_handle)
        name = os.path.basename(media.get_path().replace("\\", "/"))
        text = f"{name} {media.get_description()}"
        if "death" not in detect_categories(text) or _SHARED_BY_NATURE_RE.search(text):
            continue
        people = []
        for handle, year in sorted(years.items(), key=lambda item: item[1]):
            person = db.get_person_from_handle(handle)
            people.append(
                f"{name_displayer.display(person)} ({person.get_gramps_id()}), {year}"
            )
        rows.append(
            {
                "media_handle": media_handle,
                "media_id": media.get_gramps_id(),
                "media_name": name,
                "people": people,
                "years": years,
            }
        )
    return sorted(rows, key=lambda row: str(row["media_id"]))


# -------------------------------------------------------------------------
#
# Safe mutation routines
#
# -------------------------------------------------------------------------
def copy_citation(old: Citation) -> Citation:
    """Return a new citation with the contents of an existing one."""
    new = Citation()
    new.set_reference_handle(old.get_reference_handle())
    new.set_page(old.get_page())
    new.set_date_object(old.get_date_object())
    new.set_confidence_level(old.get_confidence_level())
    new.set_privacy(old.get_privacy())
    new.set_note_list(list(old.get_note_list()))
    new.set_tag_list(list(old.get_tag_list()))
    new.set_attribute_list([SrcAttribute(attr) for attr in old.get_attribute_list()])
    new.set_media_list([MediaRef(ref) for ref in old.get_media_list()])
    return new


def _records_of(
    db: DbReadBase, people: Iterable[PersonHandle]
) -> dict[tuple[str, str], Any]:
    """Return these people, their families and the events only they have."""
    records: dict[tuple[str, str], Any] = {}
    for handle in people:
        person = db.get_person_from_handle(handle)
        records["Person", handle] = person
        for family_handle in person.get_family_handle_list():
            records["Family", family_handle] = db.get_family_from_handle(family_handle)
    for owner in list(records.values()):
        for ref in owner.get_event_ref_list():
            if all(user in records for user in db.find_backlink_handles(ref.ref)):
                records["Event", ref.ref] = db.get_event_from_handle(ref.ref)
    return records


def _link_media_for_people(
    db: DbWriteBase,
    trans: Any,
    citation: Citation,
    media_handle: MediaHandle,
    people: Iterable[PersonHandle],
) -> bool:
    """Give these people their own copy of a citation, with the image."""
    old_handle = citation.get_handle()
    citers = [
        (kind, record)
        for (kind, _handle), record in _records_of(db, people).items()
        if record.has_citation_reference(old_handle)
    ]
    if not citers:
        return False
    copy = copy_citation(citation)
    mref = MediaRef()
    mref.set_reference_handle(media_handle)
    copy.add_media_reference(mref)
    new_handle = db.add_citation(copy, trans)
    for kind, record in citers:
        replace_citation(record, old_handle, new_handle)
        db.method("commit_%s", kind)(record, trans)
    return True


def apply_link_media_to_citation(
    db: DbWriteBase,
    trans: Any,
    citation_handle: CitationHandle,
    media_handle: MediaHandle,
    people: Iterable[PersonHandle] = (),
) -> bool:
    """
    Attach a Media object to a Citation via a MediaRef.

    :param people: The image's owners, if others use the citation too. They
        get a copy of it with the image, and the others keep it as it is.
    """
    if not db or not citation_handle or not media_handle:
        return False

    cit = (
        db.get_citation_from_handle(citation_handle)
        if hasattr(db, "get_citation_from_handle")
        else None
    )
    if not cit:
        return False

    # Check if already present
    existing = [str(r.ref) for r in cit.get_media_list() or []]
    if media_handle in existing:
        return False
    if people:
        return _link_media_for_people(db, trans, cit, media_handle, people)

    mref = MediaRef()
    mref.set_reference_handle(media_handle)
    cit.add_media_reference(mref)

    if hasattr(db, "commit_citation"):
        db.commit_citation(cit, trans)
    return True


def apply_promote_media_to_citation(
    db: DbWriteBase,
    trans: Any,
    citation_handle: CitationHandle,
    media_handle: MediaHandle,
    detach_from_owner: bool = False,
    owner_type: str = "",
    owner_handle: PersonHandle | EventHandle | None = None,
    people: Iterable[PersonHandle] = (),
) -> bool:
    """Link media to citation and optionally detach from Person or Event gallery.

    Only media that follows the Media Fix rules reaches this step.
    """
    linked = apply_link_media_to_citation(
        db, trans, citation_handle, media_handle, people
    )
    if not linked:
        return False

    if detach_from_owner and owner_type and owner_handle:
        if owner_type == "Person" and hasattr(db, "get_person_from_handle"):
            person = db.get_person_from_handle(owner_handle)
            if person:
                m_list = list(person.get_media_list() or [])
                new_list = [
                    r for r in m_list if str(getattr(r, "ref", "")) != media_handle
                ]
                person.set_media_list(new_list)
                if hasattr(db, "commit_person"):
                    db.commit_person(person, trans)
        elif owner_type == "Event" and hasattr(db, "get_event_from_handle"):
            event = db.get_event_from_handle(owner_handle)
            if event:
                m_list = list(event.get_media_list() or [])
                new_list = [
                    r for r in m_list if str(getattr(r, "ref", "")) != media_handle
                ]
                event.set_media_list(new_list)
                if hasattr(db, "commit_event"):
                    db.commit_event(event, trans)

    return True


def apply_unpack_source_media(
    db: DbWriteBase,
    trans: Any,
    source_handle: SourceHandle,
    citation_handle: CitationHandle,
    media_handle: MediaHandle,
    detach_from_source: bool = False,
    people: Iterable[PersonHandle] = (),
) -> bool:
    """Unpack media from a Source down to a Citation."""
    linked = apply_link_media_to_citation(
        db, trans, citation_handle, media_handle, people
    )
    if not linked:
        return False

    if detach_from_source and source_handle and hasattr(db, "get_source_from_handle"):
        source = db.get_source_from_handle(source_handle)
        if source:
            m_list = list(source.get_media_list() or [])
            new_list = [r for r in m_list if str(getattr(r, "ref", "")) != media_handle]
            source.set_media_list(new_list)
            if hasattr(db, "commit_source"):
                db.commit_source(source, trans)

    return True
