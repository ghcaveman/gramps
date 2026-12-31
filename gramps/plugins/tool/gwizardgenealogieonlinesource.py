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
import time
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

# How long what the site answered is used again.
CACHE_SECONDS = 15 * 60.0

SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


# ------------------------------------------------------------
#
# GenealogieOnlineSource
#
# ------------------------------------------------------------
class GenealogieOnlineSource(RecordSource):
    """
    Search the family trees the user has published on Genealogie Online. The
    site's API does not search other people's trees.
    """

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
        # What the site answered, by publication and surname, so that people
        # with the same surname cost one request; kept for CACHE_SECONDS.
        self._publications: list[dict[str, Any]] | None = None
        self._people: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._listed_at = 0.0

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
        from gramps.gen.gwizard.gwizardgenealogieonline import TOKEN_VARIABLE

        if not self.client().access_token:
            return False, (
                _("Set %s to a Genealogie Online access token and restart Gramps.")
                % TOKEN_VARIABLE
            )
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the Genealogie Online ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardgenealogieonline import (
            get_genealogieonline_id,
        )

        return get_genealogieonline_id(person) or ""

    def _find(self, surname: str) -> list[dict[str, Any]]:
        """Return the people with this surname in all the user's trees."""
        if time.monotonic() - self._listed_at > CACHE_SECONDS:
            self._publications = None
            self._people.clear()
        if self._publications is None:
            self._publications = self.client().get_publications()
            self._listed_at = time.monotonic()
        found: list[dict[str, Any]] = []
        for publication in self._publications:
            key = (str(publication.get("id") or ""), surname.casefold())
            if key not in self._people:
                self._people[key] = self.client().get_individuals(
                    publication, name=surname
                )
            found.extend(self._people[key])
        return found

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Return the people in the user's trees most like this person."""
        from gramps.gen.gwizard.gwizardgenealogieonlinenorm import build_search_plan
        from gramps.gen.gwizard.gwizardgenealogieonlinematch import (
            candidate_from_record,
            score_genealogieonline_record,
        )

        plan = build_search_plan(query)
        if plan.skip or not plan.surnames:
            return []

        best = sorted(
            self._find(plan.surnames[0]),
            key=lambda rec: score_genealogieonline_record(rec, query).score,
            reverse=True,
        )
        matches: dict[str, SourceMatch] = {}
        for rec in best:
            if len(matches) >= self.search_limit:
                break
            name = f"{rec['given_name']} {rec['surname']}".strip()
            matches.setdefault(
                rec["id"],
                SourceMatch(
                    key=rec["id"],
                    label=name or rec["id"],
                    candidate=candidate_from_record(rec),
                    url=rec["url"],
                    data=rec,
                ),
            )
        return list(matches.values())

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

        from gramps.gen.gwizard.gwizardgenealogieonline import (
            GENEALOGIEONLINE_SITE_URL,
        )

        rec = match.data or {
            "id": match.key,
            "url": f"{GENEALOGIEONLINE_SITE_URL}/{match.key}.php",
        }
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

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the Genealogie Online search window for this person."""
        from gramps.gui.gwizard.gwizardgenealogieonlinelauncher import (
            GenealogieOnlineSearchDialog,
        )

        dialog = GenealogieOnlineSearchDialog(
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
) -> list[GenealogieOnlineSource]:
    """Provide the Genealogie Online record source on plugin registration."""
    return [GenealogieOnlineSource()]
