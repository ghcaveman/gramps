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
VA Nationwide Gravesite Locator as a record source for the GWizard Multi-Archive Record Scan.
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
from urllib.parse import quote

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
# VAOpenDataSource
#
# ------------------------------------------------------------
class VAOpenDataSource(RecordSource):
    """Search VA Nationwide Gravesite Locator for people in the Family Tree."""

    source_id = "vaopendata"
    title = "VA Gravesite Locator"
    min_interval = 0.5
    has_links = True
    searches_other_names = True
    search_limit = 20
    date_spread = 5
    tiers = SCAN_TIERS

    def __init__(self, client: Any = None) -> None:
        """Initialize with client or None."""
        self._client = client

    def client(self) -> Any:
        """Return the VA Open Data API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardvaopendata import VAOpenDataInterface

            self._client = VAOpenDataInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability of required dependencies."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the VA Decedent ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardvaopendata import get_va_decedent_id

        return get_va_decedent_id(person) or ""

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search VA Gravesite Locator for matches against the RecordQuery."""
        from gramps.gen.gwizard.gwizardvaopendatanorm import build_search_plan
        from gramps.gen.gwizard.gwizardvaopendatamatch import (
            candidate_from_record,
        )

        plan = build_search_plan(query)
        if plan.skip or not plan.last_name:
            return []

        results = self.client().search_records(
            last_name=plan.last_name,
            first_name=plan.first_name,
            state=plan.state,
            birth_year=plan.birth_year,
            death_year=plan.death_year,
            limit=self.search_limit,
        )

        matches: list[SourceMatch] = []
        seen_keys: set[str] = set()

        for rec in results:
            key = str(rec.get("decedent_id") or "").strip()
            if not key:
                key = f"{rec.get('d_last_name')}_{rec.get('d_first_name')}_{rec.get('cem_name')}"
            if key in seen_keys:
                continue
            seen_keys.add(key)

            first = str(rec.get("d_first_name") or "").strip()
            last = str(rec.get("d_last_name") or "").strip()
            cem = str(rec.get("cem_name") or "").strip()
            label = f"{last}, {first} ({cem})" if cem else f"{last}, {first}"

            candidate = candidate_from_record(rec)
            dec_id = str(rec.get("decedent_id") or "").strip()
            url = (
                f"https://gravelocator.cem.va.gov/index.html?cemetery=&id={quote(dec_id)}"
                if dec_id
                else "https://gravelocator.cem.va.gov"
            )

            match = SourceMatch(
                key=key,
                label=label,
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
        """Load the record and open the VA merge window."""
        from gramps.gui.gwizard.gwizardvaopendatalauncher import (
            merge_va_record,
        )

        rec = match.data or {"decedent_id": match.key}
        merged, message = merge_va_record(
            dbstate,
            rec,
            person_handle,
            parent=parent,
        )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(
                _("GWizard VA Nationwide Gravesite Locator Merge"),
                message,
                parent=parent,
            )
        return merged


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[VAOpenDataSource]:
    """Provide the VA record source on plugin registration."""
    return [VAOpenDataSource()]
