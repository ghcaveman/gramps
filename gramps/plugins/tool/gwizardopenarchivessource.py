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
Open Archives as a record source for the GWizard Multi-Archive Record Scan.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import importlib.util
import logging
import os
import sys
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
# OpenArchivesSource
#
# ------------------------------------------------------------
class OpenArchivesSource(RecordSource):
    """Search Open Archives repositories for the people in the Family Tree."""

    source_id = "openarchives"
    title = "Open Archives"
    min_interval = 0.5
    has_links = True
    searches_other_names = True
    search_limit = 20
    date_spread = 2
    tiers = SCAN_TIERS
    # 1: keys name the archive, and an event's date counts as a birth or
    # death only when it is the person's own.
    results_version = 1

    def __init__(self, client: Any = None) -> None:
        """Initialize with client or None."""
        self._client = client

    def client(self) -> Any:
        """Return the Open Archives API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardopenarchives import OpenArchivesInterface

            self._client = OpenArchivesInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """Check availability of required dependencies."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the Open Archives ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardopenarchives import get_openarchives_id

        return get_openarchives_id(person) or ""

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Search Open Archives for matches against the RecordQuery."""
        from gramps.gen.gwizard.gwizardopenarchivesnorm import build_search_plan
        from gramps.gen.gwizard.gwizardopenarchivesmatch import (
            score_openarchives_record,
        )

        plan = build_search_plan(query)
        if plan.skip or not plan.surnames:
            return []

        primary_surname = plan.surnames[0]
        results = self.client().search_person(
            given_name=plan.given,
            surname=primary_surname,
            birth_year=plan.birth_year,
            death_year=plan.death_year,
            partner_surname=plan.partner_surname,
            limit=self.search_limit,
        )

        # A record can name several people: keep the one most like the person.
        best: dict[str, tuple[float, SourceMatch]] = {}
        for rec in results:
            match = self.to_match(rec)
            score = score_openarchives_record(rec, query).score
            if match.key not in best or score > best[match.key][0]:
                best[match.key] = (score, match)
        return [match for _score, match in best.values()]

    @staticmethod
    def to_match(rec: dict[str, Any]) -> SourceMatch:
        """Convert an Open Archives record to a SourceMatch."""
        from gramps.gen.gwizard.gwizardopenarchivesmatch import (
            candidate_from_record,
            record_key,
        )

        name = str(rec.get("personname") or rec.get("name") or "")
        if not name:
            name = f"{rec.get('first_name', '')} {rec.get('surname', '')}".strip()
        ev_date = rec.get("eventdate") or rec.get("birth_date") or ""
        year_val = ev_date.get("year") if isinstance(ev_date, dict) else ev_date
        url = str(rec.get("url") or "")
        return SourceMatch(
            key=record_key(rec) or url,
            label=f"{name} ({year_val})" if year_val else name,
            candidate=candidate_from_record(rec),
            url=url,
            data=rec,
        )

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Load the record and open the Open Archives merge window."""
        from gramps.gui.gwizard.gwizardopenarchiveslauncher import (
            merge_openarchives_record,
        )

        merged, message = False, ""
        try:
            # A search result has all the merge needs; a cited record is known
            # only by its key.
            rec = match.data or self._cited_person(dbstate, person_handle, match.key)
        except RuntimeError as err:
            message = str(err)
        else:
            merged, message = merge_openarchives_record(
                dbstate,
                rec,
                person_handle,
                parent=parent,
            )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard Open Archives Merge"), message, parent=parent)
        return merged

    def _cited_person(
        self, dbstate: Any, person_handle: PersonHandle, key: str
    ) -> dict[str, Any]:
        """Fetch a record and return the person on it most like this one."""
        from gramps.gen.gwizard.gwizardopenarchivesmatch import (
            score_openarchives_record,
        )

        records = self.client().get_record(key)
        if not records:
            raise RuntimeError(_("Open Archives has no record %s.") % key)
        name = dbstate.db.get_person_from_handle(person_handle).get_primary_name()
        query = RecordQuery(
            given=str(name.get_first_name() or ""),
            surnames=[str(gwizard_base.surname_text(name) or "")],
        )
        return max(records, key=lambda rec: score_openarchives_record(rec, query).score)

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the Open Archives search window for this person."""
        from gramps.gui.gwizard.gwizardopenarchiveslauncher import (
            OpenArchivesSearchDialog,
        )

        dialog = OpenArchivesSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(
    _dbstate: Any = None, _uistate: Any = None, _mgr: Any = None
) -> list[OpenArchivesSource]:
    """Provide the Open Archives record source to the Record Scan on plugin registration."""
    return [OpenArchivesSource()]
