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
USGenWeb cemetery records as a record source for the GWizard Multi-Archive Record Scan.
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
    RecordSourceNoAnswer,
    RecordSourceThrottled,
    SourceMatch,
)
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

# The counties of one person's places that are searched, at most.
MAX_COUNTIES = 3

SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


# ------------------------------------------------------------
#
# USGenWebSource
#
# ------------------------------------------------------------
class USGenWebSource(RecordSource):
    """Search USGenWeb cemetery records for people in the Family Tree."""

    source_id = "usgenweb"
    title = "USGenWeb"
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
        """Return the USGenWeb API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardusgenweb import USGenWebInterface

            self._client = USGenWebInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability of required dependencies."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the USGenWeb ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardusgenweb import get_usgenweb_id

        return get_usgenweb_id(person) or ""

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search USGenWeb for matches against the RecordQuery."""
        from gramps.gen.gwizard.gwizardusgenweb import COUNTY_HOME_PATTERNS
        from gramps.gen.gwizard.gwizardusgenwebnorm import build_search_plan
        from gramps.gen.gwizard.gwizardusgenwebmatch import (
            candidate_from_record,
        )

        plan = build_search_plan(query)
        if plan.skip or not plan.surname:
            return []

        # Only the states whose county sites' addresses are known are searched.
        results: list[dict[str, Any]] = []
        failure: RuntimeError | None = None
        searched = False
        counties = [c for c in plan.counties if c[0] in COUNTY_HOME_PATTERNS]
        for state, county in counties[:MAX_COUNTIES]:
            try:
                results += self.client().search_county_records(
                    surname=plan.surname,
                    given_name=plan.given_name,
                    state=state,
                    county=county,
                    limit=self.search_limit,
                )
                searched = True
            except (RecordSourceThrottled, RecordSourceNoAnswer):
                raise
            except RuntimeError as err:
                LOG.warning("%s", err)
                failure = err
        if failure is not None and not searched:
            raise failure

        matches: list[SourceMatch] = []
        seen_keys: set[str] = set()

        for rec in results:
            key = str(rec.get("identifier") or rec.get("url") or "")
            if not key:
                key = f"{rec.get('surname')}_{rec.get('given_name')}_{rec.get('cemetery_name')}"
            if key in seen_keys:
                continue
            seen_keys.add(key)

            first = str(rec.get("given_name") or "").strip()
            last = str(rec.get("surname") or "").strip()
            cem = str(rec.get("cemetery_name") or "").strip()
            label = f"{last}, {first} ({cem})" if cem else f"{last}, {first}"

            candidate = candidate_from_record(rec)
            url = str(rec.get("url") or "")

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
        """Load the record and open the USGenWeb merge window."""
        from gramps.gen.gwizard.gwizardusgenweb import page_address
        from gramps.gui.gwizard.gwizardusgenweblauncher import (
            merge_usgenweb_record,
        )

        if not match.data:
            # Only an ID is known (a cited or linked record). Neither a page
            # nor an ID says which burial it was, so show the page to pick it.
            return self.open_search(
                dbstate,
                uistate,
                person_handle,
                parent=parent,
                page_url=match.url or page_address(match.key),
            )
        rec = match.data
        merged, message = merge_usgenweb_record(
            dbstate,
            rec,
            person_handle,
            parent=parent,
        )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard USGenWeb Cemetery Merge"), message, parent=parent)
        return merged

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
        page_url: str = "",
    ) -> bool:
        """Open the USGenWeb search window for this person."""
        from gramps.gui.gwizard.gwizardusgenweblauncher import (
            USGenWebSearchDialog,
        )

        dialog = USGenWebSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
            page_url=page_url,
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[USGenWebSource]:
    """Provide the USGenWeb record source on plugin registration."""
    return [USGenWebSource()]
