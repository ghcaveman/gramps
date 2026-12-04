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
Identify the probable archival record category of a Digital Public Library of
America (DPLA) item from its metadata and description.

DPLA aggregates diverse historical collections: manuscripts, personal letters,
photographs, portraits, government and court documents, local church records,
vital registers, cemetery lists, and digitized books.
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

SHORT_TEXT = 80

# (label, patterns) in evaluation order: first match wins.
RECORD_RULES: list[tuple[str, list[str]]] = [
    (
        _("Photograph, portrait or visual record"),
        [
            r"\bphotograph\b",
            r"\bportrait\b",
            r"\bpicture\b",
            r"\bcarte\s+de\s+visite\b",
            r"\bdaguerreotype\b",
            r"\btintype\b",
            r"\bprint\b",
            r"\bimage\b",
        ],
    ),
    (
        _("Manuscript, letter or personal papers"),
        [
            r"\bcorrespondence\b",
            r"\bletters?\b",
            r"\bmanuscript\b",
            r"\bdiary\b",
            r"\bjournal\b",
            r"\bpapers\b",
            r"\bautograph\b",
            r"\bmemorandum\b",
        ],
    ),
    (
        _("Government, census or legal document"),
        [
            r"\bcensus\b",
            r"\bdeed\b",
            r"\bwill\b",
            r"\bprobate\b",
            r"\bcourt\s+record\b",
            r"\bnaturalization\b",
            r"\bpension\b",
            r"\bmilitary\s+service\b",
            r"\benlistment\b",
            r"\broster\b",
        ],
    ),
    (
        _("Local, church or cemetery record"),
        [
            r"\bchurch\s+record",
            r"\bparish\s+register\b",
            r"\bbaptism\b",
            r"\bcemeter(?:y|ies)\b",
            r"\bgravestones?\b",
            r"\btombstones?\b",
            r"\binterment\b",
            r"\bvital\s+record",
        ],
    ),
    (
        _("Historical book or publication"),
        [
            r"\bgenealog(?:y|ies)\b",
            r"\bfamily\s+history\b",
            r"\bhistory\s+of\b",
            r"\bdirector(?:y|ies)\b",
            r"\bgazetteer\b",
            r"\brecord\s+of\s+the\b",
        ],
    ),
]

_COMPILED = [
    (label, [re.compile(pattern, re.IGNORECASE) for pattern in patterns])
    for label, patterns in RECORD_RULES
]

COVER = _("Item summary")
LITTLE_TEXT = _("Brief item record")
CONTINUATION = _("Related item")
UNKNOWN = _("Historical item or document")
NO_TEXT = _("No description")


# ------------------------------------------------------------
#
# PageInfo
#
# ------------------------------------------------------------
@dataclass
class PageInfo:
    """Classification and summary for one DPLA item or asset."""

    page: int
    label: str
    snippet: str
    text: str = ""
    mentions: list[str] = field(default_factory=list)


def page_number(identifier_or_filename: str, index: int) -> int:
    """Return sequence number from string or index + 1."""
    raw = (identifier_or_filename or "").strip()
    digits = re.findall(r"\d+", raw)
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
    """Return the probable record classification."""
    flat = _flatten(text)
    if not flat:
        return NO_TEXT
    for label, patterns in _COMPILED:
        if any(pattern.search(flat) for pattern in patterns):
            return label
    if len(flat) < SHORT_TEXT:
        return LITTLE_TEXT
    return UNKNOWN


def name_mentions(text: str, names: list[str]) -> list[str]:
    """Return which search names appear in the text as whole words."""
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
    """Classify multiple items."""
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
