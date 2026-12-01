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
Identify the probable content category of an Internet Archive genealogy book,
record, or text excerpt from its title and description.

Internet Archive's genealogy collection includes diverse historical publications:
family genealogies, vital records registers, cemetery inscriptions, census
abstracts, city directories, county histories, military rosters, and church
records.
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

# Page number suffix in file name or URL, e.g. "page_001.jpg", "seq-12.jpg",
# "n14.jpg", or "page=5".
_PAGE_NUMBER = re.compile(
    r"(?:[_-]|seq-|page-|n|p=)(\d{1,5})(?:\.\w+)?$", re.IGNORECASE
)

SHORT_TEXT = 80

# (label, patterns) in evaluation order: first match wins.
PAGE_RULES: list[tuple[str, list[str]]] = [
    (
        _("Vital records (births, marriages, deaths)"),
        [
            r"\bvital\s+records?\b",
            r"\brecord\s+of\s+births?\b",
            r"\brecord\s+of\s+marriages?\b",
            r"\brecord\s+of\s+deaths?\b",
            r"\bbirths?,\s*marriages?\s*(?:and|&)\s*deaths?\b",
            r"\bparish\s+register\b",
        ],
    ),
    (
        _("Family genealogy or surname history"),
        [
            r"\bgenealog(?:y|ies)\b",
            r"\bfamily\s+history\b",
            r"\bdescendants?\s+of\b",
            r"\bancest(?:ry|ors?)\s+of\b",
            r"\blineage\b",
            r"\bpedigree\b",
            r"\bfamily\s+record\b",
        ],
    ),
    (
        _("Cemetery or burial records"),
        [
            r"\bcemeter(?:y|ies)\b",
            r"\bepitaphs?\b",
            r"\bgravestones?\b",
            r"\btombstones?\b",
            r"\binterments?\b",
            r"\bburials?\b",
            r"\binscriptions?\b.{0,30}\bcemeter",
        ],
    ),
    (
        _("Census, directory or register"),
        [
            r"\bcensus\b",
            r"\bdirector(?:y|ies)\b",
            r"\bgazetteer\b",
            r"\bregister\s+of\s+inhabitants\b",
            r"\btax\s+list\b",
            r"\bpoll\s+list\b",
            r"\bvoters?\s+list\b",
        ],
    ),
    (
        _("Military roster or war records"),
        [
            r"\bmilitary\s+record",
            r"\broster\b",
            r"\bregiment\b",
            r"\bcivil\s+war\b",
            r"\brevolutionary\s+war\b",
            r"\bsoldiers?\s+and\s+sailors?\b",
            r"\bhonor\s+roll\b",
            r"\bpensioners?\b",
        ],
    ),
    (
        _("County or local history"),
        [
            r"\bhistory\s+of\b.{0,40}\bcounty\b",
            r"\bhistory\s+of\b.{0,40}\btown\b",
            r"\bannals\s+of\b",
            r"\bhistorical\s+sketches\b",
            r"\bcentennial\s+history\b",
        ],
    ),
    (
        _("Church or parish record"),
        [
            r"\bchurch\s+records?\b",
            r"\bbaptisms?\b",
            r"\bchristenings?\b",
            r"\bmarriages?\s+in\s+the\s+church\b",
            r"\bvestry\s+book\b",
        ],
    ),
]

_COMPILED = [
    (label, [re.compile(pattern, re.IGNORECASE) for pattern in patterns])
    for label, patterns in PAGE_RULES
]

COVER = _("Title cover or front matter")
LITTLE_TEXT = _("Little text (blank or marginal notes)")
CONTINUATION = _("Continued page")
UNKNOWN = _("Genealogy document or article")
NO_TEXT = _("No text")

_CONTINUES = (
    _("Vital records (births, marriages, deaths)"),
    _("Family genealogy or surname history"),
    _("Cemetery or burial records"),
    CONTINUATION,
)


# ------------------------------------------------------------
#
# PageInfo
#
# ------------------------------------------------------------
@dataclass
class PageInfo:
    """Classification and summary for one item or page."""

    page: int
    label: str
    snippet: str
    text: str = ""
    mentions: list[str] = field(default_factory=list)


def page_number(identifier_or_filename: str, index: int) -> int:
    """Return page number from an identifier string, or index + 1."""
    raw = (identifier_or_filename or "").strip()
    match = _PAGE_NUMBER.search(raw)
    if match:
        return int(match.group(1))
    digits = re.findall(r"\b\d{1,5}\b", raw)
    if digits:
        return int(digits[-1])
    return index + 1


def _flatten(text: str) -> str:
    """Collapse whitespace into single spaces."""
    return re.sub(r"\s+", " ", text or "").strip()


def snippet(text: str, lines: int = 3, width: int = 120) -> str:
    """Return the first few non-empty lines of text."""
    found = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return " / ".join(found[:lines])[:width]


def classify_page(text: str, page_num: int = 1, previous: str = "") -> str:
    """
    Return the probable classification of an Internet Archive text excerpt.

    :param text: Text content, title, or description snippet.
    :param page_num: Page sequence number.
    :param previous: Classification of the previous page.
    """
    flat = _flatten(text)
    if not flat:
        return NO_TEXT
    if page_num == 1 and (
        re.search(r"\btitle\s+page\b", flat, re.IGNORECASE)
        or re.search(r"\bpublished\s+by\b", flat, re.IGNORECASE)
    ):
        return COVER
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
    return UNKNOWN


def name_mentions(text: str, names: list[str]) -> list[str]:
    """Return which of the search names appear in the text as whole words."""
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
    """Classify multiple items or pages in sequence."""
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
