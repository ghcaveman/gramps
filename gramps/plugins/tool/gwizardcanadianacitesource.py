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
Canadiana citation source adapter for the GWizard Multi-Archive Citation Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    CitationSource,
    citation_source_title,
    citation_text,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.gwizard.gwizardcanadiana import CANADIANA_SOURCE_TITLE
from gramps.gen.lib import Citation
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

_URL_RE = re.compile(r"canadiana\.ca/view/([a-zA-Z0-9_.-]+)", re.IGNORECASE)
_REEL_RE = re.compile(r"^(?:oocihm\.)?lac_reel_([a-z]+)(\d+)$", re.IGNORECASE)


def reel_key(value: str) -> str:
    """
    Return a reel ID the way search results give it ("C-4217" for
    "oocihm.lac_reel_c4217"), so that a cited reel is recognised among them.
    Any other ID is returned as it is.
    """
    text = (value or "").strip()
    match = _REEL_RE.match(text)
    return f"{match.group(1).upper()}-{match.group(2)}" if match else text


def cited_records(db: Any, citation: Citation) -> list[str]:
    """
    Return the reel IDs a citation cites: its page when it cites the shared
    Canadiana source, and any canadiana.ca address in its page, notes or
    attributes. A bare page such as "C-12" of another source is not one.
    """
    found: list[str] = []
    values = [m.group(1) for m in _URL_RE.finditer(citation_text(db, citation))]
    page = str(citation.get_page() or "").strip()
    if citation_source_title(db, citation).strip() == CANADIANA_SOURCE_TITLE:
        if "://" not in page:
            values.insert(0, page)
    for value in values:
        key = reel_key(value)
        if key and key not in found:
            found.append(key)
    return found


# ------------------------------------------------------------
#
# CanadianaCitationSource
#
# ------------------------------------------------------------
class CanadianaCitationSource(CitationSource):
    """Citation adapter identifying Canadiana and Héritage references."""

    source_id = "canadiana"

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the Canadiana reel IDs the citation cites."""
        return cited_records(db, citation)

    def open_record(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        key: str,
        parent: Any = None,
    ) -> bool:
        """Open the cited record in the Canadiana merge window."""
        if not person_handle:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard Canadiana Merge"),
                _("This citation is not attached to a person."),
                parent=parent,
            )
            return False

        from gramps.plugins.tool.gwizardcanadianasource import CanadianaSource

        match = SourceMatch(key=key, label=key, candidate=RecordCandidate())
        return CanadianaSource().open_merge(
            dbstate, uistate, person_handle, match, parent=parent
        )


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[CanadianaCitationSource]:
    """Provide the Canadiana citation adapter on plugin registration."""
    return [CanadianaCitationSource()]
