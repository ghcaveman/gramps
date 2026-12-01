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
Identify the probable cultural heritage record category of a Europeana
item from its metadata and description.

Europeana aggregates millions of cultural heritage records from European
archives, libraries, and museums: portraits, photographs, manuscripts,
parish records, letters, government documents, and historical books.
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
        _("Portrait, photograph or visual artwork"),
        [
            r"\bportrait\b",
            r"\bphotograph\b",
            r"\bpainting\b",
            r"\bdrawing\b",
            r"\bengraving\b",
            r"\betching\b",
            r"\bprint\b",
            r"\bbust\b",
            r"\bminiature\b",
        ],
    ),
    (
        _("Manuscript, letter or archival paper"),
        [
            r"\bmanuscript\b",
            r"\bletters?\b",
            r"\bcorrespondence\b",
            r"\bautograph\b",
            r"\bdiary\b",
            r"\bjournal\b",
            r"\bdocument\b",
            r"\bpapers\b",
        ],
    ),
    (
        _("Church, parish or cemetery record"),
        [
            r"\bparish\b",
            r"\bchurch\b",
            r"\bbaptism\b",
            r"\bmarriage\s+register\b",
            r"\bburial\b",
            r"\bcemeter(?:y|ies)\b",
            r"\bregister\b",
            r"\bvital\b",
        ],
    ),
    (
        _("Government, legal or civil document"),
        [
            r"\bdeed\b",
            r"\bwill\b",
            r"\bprobate\b",
            r"\bcourt\b",
            r"\bcensus\b",
            r"\bpassport\b",
            r"\bcitizenship\b",
            r"\btax\b",
            r"\bmilitary\b",
            r"\bofficial\b",
        ],
    ),
    (
        _("Historical book, text or publication"),
        [
            r"\bgenealog(?:y|ies)\b",
            r"\bchronicle\b",
            r"\bhistory\b",
            r"\bmemoir\b",
            r"\bbiograph(?:y|ies)\b",
            r"\bvolume\b",
            r"\bbook\b",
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
UNKNOWN = _("Cultural heritage record")
NO_TEXT = _("No description")


# ------------------------------------------------------------
#
# PageInfo
#
# ------------------------------------------------------------
@dataclass
class PageInfo:
    """Classification and summary for one Europeana record asset."""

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
    """Return first few non-empty lines of text."""
    found = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return " / ".join(found[:lines])[:width]


def classify_page(text: str, page_num: int = 1, previous: str = "") -> str:
    """Return probable record classification."""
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
