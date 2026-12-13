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
Identify the probable profile type and relationship category of a Geni
world family tree profile from its JSON data or text description.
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
PROFILE_RULES: list[tuple[str, list[str]]] = [
    (
        _("Direct ancestor or primary profile"),
        [
            r"\bprimary\s+profile\b",
            r"\bfocus\s+person\b",
            r"\bdirect\s+ancestor\b",
            r"\bhead\s+of\s+household\b",
        ],
    ),
    (
        _("Spouse or partner"),
        [
            r"\bspouse\b",
            r"\bhusband\s+of\b",
            r"\bwife\s+of\b",
            r"\bpartner\s+of\b",
            r"\bmarried\s+to\b",
        ],
    ),
    (
        _("Child or descendant"),
        [
            r"\bchild\s+of\b",
            r"\bson\s+of\b",
            r"\bdaughter\s+of\b",
            r"\bdescendant\s+of\b",
        ],
    ),
    (
        _("Parent or sibling"),
        [
            r"\bfather\s+of\b",
            r"\bmother\s+of\b",
            r"\bbrother\s+of\b",
            r"\bsister\s+of\b",
            r"\bsibling\s+of\b",
        ],
    ),
    (
        _("Historical profile with vital events"),
        [
            r"\bborn\b.{0,40}\bdied\b",
            r"\bbirth\s+and\s+death\b",
            r"\bvital\s+events\b",
            r"\bpublic\s+profile\b",
        ],
    ),
]

_COMPILED = [
    (label, [re.compile(pattern, re.IGNORECASE) for pattern in patterns])
    for label, patterns in PROFILE_RULES
]

COVER = _("Profile summary")
LITTLE_TEXT = _("Brief stub profile")
CONTINUATION = _("Related relative")
UNKNOWN = _("Geni family tree profile")
NO_TEXT = _("No details")


# ------------------------------------------------------------
#
# PageInfo
#
# ------------------------------------------------------------
@dataclass
class PageInfo:
    """Classification and summary for one profile node."""

    page: int
    label: str
    snippet: str
    text: str = ""
    mentions: list[str] = field(default_factory=list)


def page_number(identifier_or_filename: str, index: int) -> int:
    """Return index or sequence number."""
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
    """Return the probable profile classification."""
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
    """Classify multiple profile nodes."""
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
