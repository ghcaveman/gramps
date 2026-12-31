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
Genealogie Online as a record source for the GWizard Multi-Archive Record Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import importlib.util
import logging
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


# ------------------------------------------------------------
#
# GenealogieOnlineSource
#
# ------------------------------------------------------------
class GenealogieOnlineSource(RecordSource):
    """Search Genealogie Online user publications for people in the Family Tree."""

    source_id = "genealogieonline"
    title = "Genealogie Online"
    min_interval = 0.5
    has_links = True
    searches_other_names = True
    search_limit = 20
    date_spread = 2
    tiers = SCAN_TIERS

    def __init__(self, client: Any = None) -> None:
        """Initialize with client or None."""
        self._client = client

    def client(self) -> Any:
        """Return the Genealogie Online API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardgenealogieonline import (
                GenealogieOnlineInterface,
            )

            self._client = GenealogieOnlineInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability of required dependencies."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the Genealogie Online ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardgenealogieonline import (
            get_genealogieonline_id,
        )

        return get_genealogieonline_id(person) or ""

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Genealogie Online user publications for matches against RecordQuery."""
        from gramps.gen.gwizard.gwizardgenealogieonlinenorm import build_search_plan
        from gramps.gen.gwizard.gwizardgenealogieonlinematch import (
            candidate_from_record,
        )

        plan = build_search_plan(query)
        if plan.skip or not plan.surnames:
            return []

        # Find across user publications
        pubs = self.client().get_publications()
        if not pubs:
            return []

        matches: list[SourceMatch] = []
        seen_keys: set[str] = set()

        for pub in pubs[:3]:
            pub_id = str(pub.get("id") or "")
            if not pub_id:
                continue

            inds = self.client().get_individuals(pub_id, limit=50)
            for rec in inds:
                rec_id = str(rec.get("id") or "")
                key = f"{pub_id}/{rec_id}" if pub_id and rec_id else rec_id
                if key and key in seen_keys:
                    continue
                if key:
                    seen_keys.add(key)

                given = rec.get("first_name") or rec.get("voornaam") or ""
                surn = rec.get("surname") or rec.get("achternaam") or ""
                name = f"{given} {surn}".strip()

                candidate = candidate_from_record(rec)
                url = str(rec.get("url") or "")

                match = SourceMatch(
                    key=key,
                    label=name or key,
                    candidate=candidate,
                    url=url,
                    data=rec,
                )
                matches.append(match)

        return matches

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Load the individual record and open the merge window."""
        from gramps.gui.gwizard.gwizardgenealogieonlinelauncher import (
            merge_genealogieonline_record,
        )

        rec = match.data or {"id": match.key}
        merged, message = merge_genealogieonline_record(
            dbstate,
            rec,
            person_handle,
            parent=parent,
        )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard Genealogie Online Merge"), message, parent=parent)
        return merged


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[GenealogieOnlineSource]:
    """Provide the Genealogie Online record source on plugin registration."""
    return [GenealogieOnlineSource()]
