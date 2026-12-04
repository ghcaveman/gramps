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
Identify the probable content category of a Chronicling America (Library of
Congress) historic newspaper page from its machine-read OCR text.

Printed newspaper pages often carry recurring section banners, headlines, or
notices that reveal the page content: obituaries, death notices, marriage and
wedding announcements, birth records, legal and estate notices, classifieds,
military dispatches, or general news.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from dataclasses import dataclass, field

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.sgettext

# Page number suffix in file name or URL, e.g. "seq-1.jpg", "page-04.jpg",
# "0003.jpg" or "sp=6".
_PAGE_NUMBER = re.compile(r"(?:[_-]|seq-|page-|sp=)(\d{1,5})(?:\.\w+)?$", re.IGNORECASE)

# Text shorter than this is considered blank, a marginal mark, or illegible.
SHORT_TEXT = 80

# (label, patterns) in evaluation order: first match wins.
PAGE_RULES: list[tuple[str, list[str]]] = [
    (
        _("Obituary or death notice"),
        [
            r"\bobituar",
            r"\bdeath\s+notice",
            r"\bfuneral\s+services?\b",
            r"\bin\s+memoriam\b",
            r"\bpassed\s+away\b",
            r"\bdied\b.{0,50}\bage\b",
            r"\binterment\b",
            r"\bburied\s+at\b",
        ],
    ),
    (
        _("Marriage or wedding notice"),
        [
            r"\bmarriage\s+license",
            r"\bwedding\s+bells?\b",
            r"\bnuptials?\b",
            r"\bunited\s+in\s+marriage\b",
            r"\bmarried\b.{0,40}\byesterday\b",
            r"\bbride\b.{0,40}\bgroom\b",
            r"\bsociety\b.{0,40}\bwedding\b",
        ],
    ),
    (
        _("Birth notice"),
        [
            r"\bbirth\s+notice",
            r"\bborn\b.{0,30}\bto\s+mr\b",
            r"\bborn\b.{0,30}\b(?:son|daughter)\b",
            r"\bbaby\b.{0,25}\bborn\b",
        ],
    ),
    (
        _("Legal notice or estate probate"),
        [
            r"\blegal\s+notice",
            r"\bnotice\s+to\s+creditors\b",
            r"\bestate\s+of\b.{0,50}\bdeceased\b",
            r"\bletters\s+testamentary\b",
            r"\bprobate\s+court\b",
            r"\bsheriff'?s\s+sale\b",
            r"\border\s+of\s+publication\b",
        ],
    ),
    (
        _("Military news or service"),
        [
            r"\bcasualt(?:y|ies)\b",
            r"\bhonor\s+roll\b",
            r"\benlisted\b",
            r"\bmilitary\s+service\b",
            r"\bdraft\s+board\b",
            r"\bregiment\b",
            r"\bveterans?\b",
        ],
    ),
    (
        _("Classifieds or advertisements"),
        [
            r"\bclassified\s+ad",
            r"\bwant\s+ads?\b",
            r"\bfor\s+sale\b",
            r"\bfor\s+rent\b",
            r"\bhelp\s+wanted\b",
        ],
    ),
    (
        _("Front page or headline news"),
        [
            r"\bvol(?:ume)?\.?\s+[ivxlcdm\d]+",
            r"\bno\.\s+\d+",
            r"\bfront\s+page\b",
            r"\bweather\s+forecast\b",
        ],
    ),
]

_COMPILED = [
    (label, [re.compile(pattern, re.IGNORECASE) for pattern in patterns])
    for label, patterns in PAGE_RULES
]

COVER = _("Title cover or masthead")
LITTLE_TEXT = _("Little text (blank page or illegible scan)")
CONTINUATION = _("Continued page")
UNKNOWN = _("General news or article")
NO_TEXT = _("No text")

_CONTINUES = (
    _("Obituary or death notice"),
    _("Marriage or wedding notice"),
    _("Legal notice or estate probate"),
    CONTINUATION,
)


# ------------------------------------------------------------
#
# PageInfo
#
# ------------------------------------------------------------
@dataclass
class PageInfo:
    """Classification and summary for one digitized newspaper page."""

    page: int
    label: str
    snippet: str
    text: str = ""
    mentions: list[str] = field(default_factory=list)


def page_number(identifier_or_filename: str, index: int) -> int:
    """
    Return the page number from a filename, page ID, or sequence string,
    or index + 1 when none can be recognized.
    """
    raw = (identifier_or_filename or "").strip()
    match = _PAGE_NUMBER.search(raw)
    if match:
        return int(match.group(1))
    digits = re.findall(r"\b\d{1,4}\b", raw)
    if digits:
        return int(digits[-1])
    return index + 1


def _flatten(text: str) -> str:
    """Collapse whitespace into single spaces."""
    return re.sub(r"\s+", " ", text or "").strip()


def snippet(text: str, lines: int = 3, width: int = 120) -> str:
    """Return the first few non-empty lines of extracted OCR text."""
    found = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return " / ".join(found[:lines])[:width]


def classify_page(text: str, page_num: int = 1, previous: str = "") -> str:
    """
    Return the probable category of a newspaper page based on its OCR text.

    :param text: The extracted OCR text of the page.
    :param page_num: Sequence number of the page (page 1 defaults to Front page if matched).
    :param previous: Classification of the previous page in the issue.
    """
    flat = _flatten(text)
    if not flat:
        return NO_TEXT
    if page_num == 1 and (
        re.search(r"\bvol(?:ume)?\.?\s+[ivxlcdm\d]+", flat, re.IGNORECASE)
        or re.search(r"\bno\.\s+\d+", flat, re.IGNORECASE)
    ):
        return _("Front page or headline news")
    if (
        re.match(r"(?:continued|cont'?d)\b", flat, re.IGNORECASE)
        and previous in _CONTINUES
    ):
        return CONTINUATION
    for label, patterns in _COMPILED:
        if any(pattern.search(flat) for pattern in patterns):
            return label
    if len(flat) < SHORT_TEXT:
        return LITTLE_TEXT
    if page_num == 1:
        return _("Front page or headline news")
    return UNKNOWN


def name_mentions(text: str, names: list[str]) -> list[str]:
    """
    Return which of the search names appear in the page text as whole words,
    ignoring case. Names shorter than two characters are skipped.
    """
    flat = _flatten(text).casefold()
    found: list[str] = []
    for name in names:
        candidate = (name or "").strip()
        if len(candidate) < 2:
            continue
        if re.search(rf"\b{re.escape(candidate.casefold())}\b", flat):
            found.append(candidate)
    return found


def classify_pages(
    filenames: list[str], texts: list[str], names: list[str] | None = None
) -> list[PageInfo]:
    """
    Classify each page in a newspaper issue.

    :param filenames: Filenames or page identifiers in sequence.
    :param texts: Extracted OCR text for each page.
    :param names: Names to highlight in mentions.
    :returns: List of PageInfo objects.
    """
    pages: list[PageInfo] = []
    previous = ""
    for index, (filename, text) in enumerate(zip(filenames, texts)):
        p_num = page_number(filename, index)
        label = classify_page(text, page_num=p_num, previous=previous)
        pages.append(
            PageInfo(
                page=p_num,
                label=label,
                snippet=snippet(text),
                text=text or "",
                mentions=name_mentions(text, names or []),
            )
        )
        previous = label
    return pages
