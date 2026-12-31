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
FamilySearch as a record source for the GWizard Multi-Archive Record Scan.

Registered as a GENERAL plugin in category 'GWizardRecordSource'; Gramps
calls load_on_reg at start-up and the Multi-Archive Record Scan lists
FamilySearch as an available archive column.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import time
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citeids import ID_FS_PERSON
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSource,
    SourceMatch,
)
from gramps.gen.gwizard.gwizardfamilysearch import (
    FamilySearchAuthenticationError,
    FamilySearchInterface,
    extract_familysearch_id,
    get_familysearch_id,
)
from gramps.gen.gwizard.gwizardfsmatch import (
    candidate_from_result,
    known_given,
    known_surname,
)
from gramps.gen.gwizard.gwizardfsprovenance import profile_url
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

# The SourceMatch.data key that marks a linked profile FamilySearch merged
# into another (gwizard_filemerge_recordscan.MERGED_FROM).
MERGED_FROM = "merged_from"

# The name this module used to offer; the conversion now lives in
# gwizardfsmatch.py, shared with the FamilySearch search window.
candidate_from_fs_result = candidate_from_result


# ------------------------------------------------------------
#
# FamilySearchSource
#
# ------------------------------------------------------------
class FamilySearchSource(RecordSource):
    """Search FamilySearch profiles for people in the Family Tree."""

    source_id = "familysearch"
    title = "FamilySearch"
    # One search a second: at half a second apart, a whole-tree scan got
    # HTTP 429 (too many requests) from FamilySearch partway through.
    min_interval = 1.0
    # 1: linked people are looked up and scored (results saved before that
    # had an empty record, shown as n/a).
    # 2: surnames are FamilySearch's own, not the last word of the name
    # (double surnames and names ending in "Jr." were scored too low).
    # 3: the parents and a spouse are searched on.
    results_version = 3
    has_links = True
    searches_other_names = True
    search_limit = 20
    date_spread = 2
    # lookup() gives the surviving profile of a merged one.
    checks_ids = (ID_FS_PERSON,)

    def __init__(self, client: Any = None) -> None:
        """
        Initialize with an optional FamilySearchInterface client. A client
        given here is always used (tests); otherwise the client follows the
        session the FamilySearch search window uses (see client()).
        """
        self._given = client
        self._client: FamilySearchInterface | None = None

    @staticmethod
    def _current_session() -> Any:
        """Return the session signed in through Family Trees, or None."""
        try:
            from gramps.gui.fs.manager import get_session

            return get_session()
        except Exception:
            LOG.warning("Could not get the FamilySearch session", exc_info=True)
            return None

    def client(self) -> FamilySearchInterface:
        """
        Return the FamilySearch API client, on the session the FamilySearch
        search window uses (the one signed in through the Family Trees
        menu), looked up again on every call.

        This source lives as long as Gramps does; a client kept from an
        earlier scan held on to that scan's session, so after signing in
        again the search window worked but the scan still used the old,
        signed-out session (and stopped at once, "sign in again").
        """
        if self._given is not None:
            return self._given
        session = self._current_session()
        client = self._client
        if client is None or getattr(client, "_session", None) is not session:
            client = FamilySearchInterface(session=session)
            self._client = client
        return client

    def forget_client(self) -> None:
        """Drop the kept client, so the next use takes the current session."""
        self._client = None

    def available(self) -> tuple[bool, str]:
        """
        FamilySearch can be scanned once signed in. Checking first means a
        signed-out scan does not send one failing request per person.
        """
        try:
            if self.client().is_authenticated():
                return True, ""
        except Exception:
            LOG.warning("FamilySearch sign-in check failed", exc_info=True)
        # Ask again next time: the person may sign in with this window open.
        self.forget_client()
        return False, _(
            "Sign in to FamilySearch first: in the Family Trees menu, choose "
            "FamilySearch Sign in..., then scan again."
        )

    def update_link(self, db: Any, person_handle: PersonHandle, key: str) -> bool:
        """
        Point the person's FamilySearch ID at another profile (the one
        their linked profile was merged into). Return True when changed.
        """
        new_id = extract_familysearch_id(key) or key.strip().upper()
        person = db.get_person_from_handle(person_handle) if new_id else None
        if person is None:
            return False
        old_id = get_familysearch_id(person)
        if old_id == new_id:
            return False
        from gramps.gen.fs.utils.index import FS_INDEX_PEOPLE
        from gramps.gen.fs.utils.linking import link_gramps_fs_id

        link_gramps_fs_id(db, person, new_id)
        if FS_INDEX_PEOPLE.get(old_id) == person_handle:
            FS_INDEX_PEOPLE.pop(old_id, None)
        LOG.info("FamilySearch link of %s: %s -> %s", person_handle, old_id, new_id)
        return True

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the FamilySearch ID stored on the person, if any."""
        return get_familysearch_id(person)

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """
        Search FamilySearch for candidates matching the query: the first
        given name and birth surname, with the birth and death years, the
        gender, the parents' given names and the first spouse when known. FamilySearch ranks by how well each part
        fits rather than requiring it, so every known part sharpens the
        ranking without hiding people whose profile lacks it.

        A search always finds somebody, so someone with another first name
        (a nickname or alternate name) is searched under the likeliest one
        as well, not only when the first search comes back empty.
        """
        surname = query.surnames[0] if query.surnames else ""
        birth = str(query.birth_year) if query.birth_year else ""
        death = str(query.death_year) if query.death_year else ""

        spouse = query.spouses[0] if query.spouses else ("", "")
        relatives = {
            "father_given": known_given(query.father_first_name),
            "mother_given": known_given(query.mother_first_name),
            "spouse_given": known_given(spouse[0]),
            "spouse_surname": known_surname(spouse[1]),
        }

        others = list(getattr(query, "other_givens", []) or [])

        results: list[dict[str, Any]] = []
        try:
            for number, given in enumerate([query.given] + others[:1]):
                if number:
                    # The scan spaces out people, not the searches for one.
                    time.sleep(self.min_interval)
                results += self.client().search_person(
                    first_name=given,
                    last_name=surname,
                    birth_date=birth,
                    death_date=death,
                    gender=query.gender or "",
                    limit=self.search_limit,
                    relatives=relatives,
                )
        except FamilySearchAuthenticationError:
            self.forget_client()
            raise

        matches: dict[str, SourceMatch] = {}
        for res in results:
            fid = res.get("fsid")
            if not fid:
                continue
            match = self.to_match(res)
            matches.setdefault(match.key, match)

        return list(matches.values())

    def lookup(self, key: str) -> SourceMatch | None:
        """
        Return the profile the person is linked to, read from FamilySearch
        so it can be scored like any other match. (An empty candidate has
        nothing to compare, which showed every linked person as "n/a".)
        Returns None when FamilySearch has no such profile (deleted); a
        profile merged into another gives the surviving profile, labelled
        "merged from" the linked ID.
        """
        clean_key = extract_familysearch_id(key) or key.strip().upper()
        if not clean_key:
            return None
        try:
            results = self.client().search_person(query=clean_key)
        except FamilySearchAuthenticationError:
            self.forget_client()
            raise
        for res in results:
            # A profile merged on FamilySearch gives the surviving one.
            if clean_key in (
                str(res.get("fsid") or "").strip().upper(),
                str(res.get("merged_from") or "").strip().upper(),
            ):
                return self.to_match(res)
        return None

    @staticmethod
    def to_match(res: dict[str, Any]) -> SourceMatch:
        """Return a FamilySearch result dict as a SourceMatch."""
        fid = str(res.get("fsid") or "").strip().upper()
        name = str(res.get("name") or fid).strip()
        life = str(res.get("life") or "").strip()
        span_str = f" ({life})" if life else ""
        label = f"{name}{span_str} [{fid}]"
        merged_from = str(res.get("merged_from") or "").strip().upper()
        if merged_from:
            label += " " + _("(merged from %s)") % merged_from

        return SourceMatch(
            key=fid,
            label=label,
            candidate=candidate_from_result(res),
            url=profile_url(fid) if fid else "",
            data={MERGED_FROM: merged_from} if merged_from else {},
        )

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Open the FamilySearch merge dialog."""
        from gramps.gui.gwizard.gwizardfslauncher import merge_familysearch_person

        merged, message = merge_familysearch_person(
            dbstate,
            match.key,
            person_handle,
            parent=parent,
            client=self.client(),
        )
        if not merged and message:
            try:
                from gramps.gui.dialog import ErrorDialog

                ErrorDialog(_("GWizard FamilySearch Merge"), message, parent=parent)
            except Exception:
                LOG.error("%s: %s", _("GWizard FamilySearch Merge"), message)
        return merged

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the FamilySearch search dialog for this person."""
        from gramps.gui.gwizard.gwizardfslauncher import FamilySearchSearchDialog

        dialog = FamilySearchSearchDialog(
            uistate=uistate,
            dbstate=dbstate,
            target_handle=person_handle,
            parent=parent,
            client=self.client(),
        )
        try:
            dialog.run()
        finally:
            dialog.destroy()
        return True


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[RecordSource]:
    """Register FamilySearch into the GWizard Multi-Archive Record Scan."""
    return [FamilySearchSource()]
