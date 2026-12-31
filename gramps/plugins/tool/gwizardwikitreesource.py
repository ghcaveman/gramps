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
WikiTree as a record source for the GWizard Multi-Archive Record Scan.

Registered as a GENERAL plugin in category "GWizardRecordSource"; Gramps
calls ``load_on_reg`` at start-up and the Multi-Archive Record Scan (in GWizard File
Merge) lists WikiTree as a column group. Gramps imports this module at
start-up, so the WikiTree modules are only imported when they are used.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib.util
import logging
import os
import sys
from typing import Any

# As a standalone addon the sibling modules live in the addon directory, and
# the shared GWizard modules in the GWizard File Merge addon next to it;
# Gramps removes the addon directory from sys.path after import.
_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (
    os.path.join(os.path.dirname(_ADDON_DIR), "GWizardFileMerge"),
    _ADDON_DIR,
):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.gwizard import gwizard_base
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citeids import ID_WIKITREE
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    MERGED_FROM,
    RecordSource,
    RecordSourceNoAccess,
    SourceMatch,
)
from gramps.gen.types import PersonHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

WIKITREE_URL = "https://www.wikitree.com/wiki/%s"
# Profile fields asked for in searches: everything matching and the result
# labels use. Without a field list WikiTree leaves some out (MiddleName).
SEARCH_FIELDS = (
    "Id,Name,FirstName,MiddleName,MiddleInitial,RealName,ColloquialName,"
    "Nicknames,LastNameAtBirth,LastNameBirth,LastNameCurrent,LastNameOther,"
    "LongName,ShortName,Gender,BirthDate,DeathDate,BirthDateDecade,"
    "DeathDateDecade,BirthLocation,DeathLocation,Father,Mother,Parents,"
    "Photo,PhotoData"
)
# Fields read for parents whose names a search result does not include.
PARENT_FIELDS = "Id,FirstName,RealName,ColloquialName,Gender"
# Most profiles one getPeople request may ask for.
PEOPLE_PER_REQUEST = 100
# Most other first names searched for a person, one request each.
MAX_SEARCHED_NICKNAMES = 2

# Score columns in the Multi-Archive Record Scan: g/m/s/b with both parents,
# with either parent, then the usual levels. GWizard File Merge versions
# without parent levels show their usual columns.
SCAN_TIERS = tuple(getattr(gwizard_base, "PARENT_TIERS", ())) + tuple(
    gwizard_base.RECORD_TIERS
)


def _is_other_id(asked: str, found: str) -> bool:
    """Return whether WikiTree answered with another profile than asked for."""
    from gramps.gen.gwizard.gwizardwikitree import is_wikitree_id

    ids = [text.strip().replace(" ", "_").casefold() for text in (asked, found)]
    return all(is_wikitree_id(text) for text in ids) and ids[0] != ids[1]


# ------------------------------------------------------------
#
# WikiTreeSource
#
# ------------------------------------------------------------
class WikiTreeSource(RecordSource):
    """Search WikiTree profiles for the people in the Family Tree."""

    source_id = "wikitree"
    title = "WikiTree"
    min_interval = 1.0
    has_links = True
    searches_other_names = True
    # Profiles asked for per person, and the birth-year spread allowed.
    search_limit = 20
    date_spread = 2
    # Birth-year difference allowed in the dateless fallback search.
    fallback_year_spread = 10
    tiers = SCAN_TIERS
    # lookup() gives the surviving profile of a merged one.
    checks_ids = (ID_WIKITREE,)

    def __init__(self, client: Any = None) -> None:
        """Use ``client`` (a WikiTreeInterface) or create one when needed."""
        self._client = client

    def client(self) -> Any:
        """Return the WikiTree API client."""
        if self._client is None:
            from gramps.gen.gwizard.gwizardwikitree import WikiTreeInterface

            self._client = WikiTreeInterface()
        return self._client

    def available(self) -> tuple[bool, str]:
        """WikiTree needs the requests package."""
        if importlib.util.find_spec("requests") is None:
            return False, _("The Python package 'requests' is not installed.")
        return True, ""

    def linked_key(self, db: Any, person: Any) -> str:
        """Return the WikiTree ID stored on the person, if any."""
        from gramps.gen.gwizard.gwizardwikitree import get_wikitree_id

        return get_wikitree_id(person)

    def update_link(self, db: Any, person_handle: PersonHandle, key: str) -> bool:
        """
        Point the person's WikiTree ID and link at another profile (the one
        their linked profile was merged into). Return True when changed.
        """
        from gramps.gen.gwizard.gwizardwikitree import (
            extract_wikitree_id,
            get_wikitree_id,
            replace_wikitree_id,
        )

        new_id = extract_wikitree_id(key)
        person = db.get_person_from_handle(person_handle) if new_id else None
        if person is None:
            return False
        old_id = get_wikitree_id(person)
        if old_id == new_id:
            return False
        replace_wikitree_id(person, old_id, new_id)
        # An open transaction with nothing in it yet is false: compare to None.
        if db.transaction is not None:
            # Part of the caller's change, so one undo reverses both.
            db.commit_person(person, db.transaction)
        else:
            with DbTxn(_("Update WikiTree link"), db) as trans:
                db.commit_person(person, trans)
        LOG.info("WikiTree link of %s: %s -> %s", person_handle, old_id, new_id)
        return True

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """
        Progressive search cascade for RecordQuery (worker-thread safe):
        1. Given (+ middle) + birth surname + birth year (±2) + gender
        2. Given alone + birth surname + birth year (±2) (if middle name missed)
        3. Alternate surnames (married name, collapsed particles like Dimarco)
           or other first names (a nickname, an alternate name) with birth year
        4. Death year (±2), when the person has one and Tiers 1-3 found
           nobody: finds profiles with no or a wrong birth date.
        5. Dateless fallback (first + birth surname) only when Tiers 1-4
           found nobody. With a birth year, profiles born more than
           fallback_year_spread years away are dropped (profiles with no
           birth date are kept), so a common name does not bring in
           namesakes from other centuries.
        """
        from gramps.gen.gwizard.gwizardwikitreenorm import build_search_plan

        plan = build_search_plan(query)
        if plan.skip:
            return []

        profiles: list[dict[str, Any]] = []
        primary_surname = plan.surnames[0]
        full_given = (
            f"{plan.given} {plan.middle}".strip() if plan.middle else plan.given
        )

        def _run(
            fn: str,
            ln: str,
            birth_yr: int | None = None,
            spread: int = 0,
            last_name_match: str = "all",
            death_yr: int | None = None,
        ) -> list[dict[str, Any]]:
            """Return the profiles one WikiTree search finds."""
            kwargs: dict[str, Any] = {
                "first_name": fn,
                "last_name": ln,
                "birth_date": str(birth_yr) if birth_yr else "",
                "date_spread": spread if (birth_yr or death_yr) else 0,
                "limit": self.search_limit,
                "raise_errors": True,
                "fields": SEARCH_FIELDS,
                "lastNameMatch": last_name_match,
            }
            if death_yr:
                kwargs["death_date"] = str(death_yr)
            if plan.gender:
                kwargs["Gender"] = plan.gender
            return self.client().search_person(**kwargs)

        # Tier 1 & 2: Birth year search (full given first, then first name alone)
        if plan.birth_year:
            for fn in dict.fromkeys([full_given, plan.given]):
                found = _run(
                    fn,
                    primary_surname,
                    birth_yr=plan.birth_year,
                    spread=plan.date_spread,
                )
                if found:
                    profiles.extend(found)
                    break

        # Tier 3: Alternate surnames (married names / particle variants) & nicknames
        if not profiles:
            for alt_ln in plan.surnames[1:]:
                profiles.extend(
                    _run(
                        plan.given,
                        alt_ln,
                        birth_yr=plan.birth_year,
                        spread=plan.date_spread,
                    )
                )
            for nick in plan.nicknames[:MAX_SEARCHED_NICKNAMES]:
                if nick.casefold() != plan.given.casefold():
                    profiles.extend(
                        _run(
                            nick,
                            primary_surname,
                            birth_yr=plan.birth_year,
                            spread=plan.date_spread,
                        )
                    )

        # Tier 4: Death year, when nothing was found by birth year
        if not profiles and plan.death_year:
            profiles.extend(
                _run(
                    plan.given,
                    primary_surname,
                    spread=plan.date_spread,
                    death_yr=plan.death_year,
                )
            )

        # Tier 5: Dateless fallback ONLY when Tiers 1-4 found 0; namesakes
        # born far from the person's birth year are dropped.
        if not profiles:
            profiles.extend(
                self.near_birth_year(_run(plan.given, primary_surname), plan.birth_year)
            )

        self.fill_parents(profiles)
        matches: dict[str, SourceMatch] = {}
        for profile in profiles:
            if isinstance(profile, dict) and profile.get("Name"):
                match = self.to_match(profile)
                matches.setdefault(match.key, match)
        return list(matches.values())

    def near_birth_year(self, profiles: list[Any], birth_year: int | None) -> list[Any]:
        """
        Return the profiles born within fallback_year_spread years of
        ``birth_year``, and those with no birth date (all of them when
        ``birth_year`` is None).
        """
        if not birth_year:
            return list(profiles)
        kept: list[Any] = []
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            year = str(profile.get("BirthDate") or "")[:4]
            if not year.isdigit() or int(year) <= 0:
                kept.append(profile)
            elif abs(int(year) - birth_year) <= self.fallback_year_spread:
                kept.append(profile)
        return kept

    def lookup(self, key: str) -> SourceMatch | None:
        """
        Return the profile the person is linked to. A profile merged into
        another gives the surviving one, labelled "merged from" the ID asked
        for (see MERGED_FROM).
        """
        profile = self.client().get_person(key, raise_errors=True)
        if not profile:
            return None
        if not profile.get("Name"):
            # Only a user number: there is a profile, but nothing to show or
            # link to.
            raise RecordSourceNoAccess(_("WikiTree does not show profile %s.") % key)
        self.fill_parents([profile])
        match = self.to_match(profile)
        if _is_other_id(key, match.key):
            match.data[MERGED_FROM] = key
            match.label += " " + _("(merged from %s)") % key
        return match

    def fill_parents(self, profiles: list[Any]) -> None:
        """
        Add the parents' names to profiles whose search result has the
        Father/Mother Ids but not the parents themselves: one getPeople
        request (per 100 parents) for all of them. When the request fails
        the profiles are left as they are, and the parent score columns
        show "n/a" for them.
        """
        from gramps.gen.gwizard.gwizardwikitreematch import (
            missing_parent_ids,
            parent_profiles,
        )

        wanted: list[str] = []
        for profile in profiles:
            if isinstance(profile, dict):
                for pid in missing_parent_ids(profile):
                    if pid not in wanted:
                        wanted.append(pid)
        if not wanted:
            return
        found: dict[str, dict[str, Any]] = {}
        for start in range(0, len(wanted), PEOPLE_PER_REQUEST):
            keys = wanted[start : start + PEOPLE_PER_REQUEST]
            try:
                people = self.client().get_people(keys, fields=PARENT_FIELDS)
            except Exception:
                LOG.warning(
                    "WikiTree parents could not be read for %s",
                    ", ".join(keys),
                    exc_info=True,
                )
                return
            if not isinstance(people, dict):
                return
            for person in people.values():
                if isinstance(person, dict) and person.get("Id") is not None:
                    found[str(person["Id"])] = person
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            parents = {
                str(parent.get("Id")): parent for parent in parent_profiles(profile)
            }
            for pid in missing_parent_ids(profile):
                if pid in found:
                    parents[pid] = found[pid]
            if parents:
                profile["Parents"] = parents

    @staticmethod
    def to_match(profile: dict[str, Any]) -> SourceMatch:
        """Return a WikiTree profile as a SourceMatch."""
        from gramps.gen.gwizard.gwizardwikitree import profile_image_data
        from gramps.gen.gwizard.gwizardwikitreematch import candidate_from_profile

        key = str(profile.get("Name") or profile.get("Id") or "")
        name = str(
            profile.get("LongName")
            or profile.get("ShortName")
            or " ".join(
                str(profile.get(k) or "")
                for k in ("FirstName", "MiddleName", "LastNameAtBirth")
                if profile.get(k)
            )
        ).strip()
        years = []
        for date_key, decade_key in (
            ("BirthDate", "BirthDateDecade"),
            ("DeathDate", "DeathDateDecade"),
        ):
            date = str(profile.get(date_key) or "")[:4]
            if date.isdigit() and int(date) > 0:
                years.append(date)
            else:
                years.append(str(profile.get(decade_key) or ""))
        span = "–".join(years) if any(years) else ""
        label = f"{name} ({span})" if span else name
        return SourceMatch(
            key=key,
            label=f"{label} [{key}]" if key else label,
            candidate=candidate_from_profile(profile),
            url=WIKITREE_URL % key if key else "",
            data=profile_image_data(profile),
        )

    def open_merge(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        match: SourceMatch,
        parent: Any = None,
    ) -> bool:
        """Load the profile and open the WikiTree merge window."""
        from gramps.gui.gwizard.gwizardwikitreelauncher import merge_wikitree_profile

        merged, message = merge_wikitree_profile(
            dbstate,
            match.key,
            person_handle,
            parent=parent,
            client=self.client(),
        )
        if not merged and message:
            from gramps.gui.dialog import ErrorDialog

            ErrorDialog(_("GWizard WikiTree Merge"), message, parent=parent)
        return merged

    def open_search(
        self,
        dbstate: Any,
        uistate: Any,
        person_handle: PersonHandle,
        parent: Any = None,
    ) -> bool:
        """Open the WikiTree search window with this person as the target."""
        from gramps.gui.gwizard.gwizardwikitreelauncher import WikiTreeSearchDialog

        dialog = WikiTreeSearchDialog(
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


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[RecordSource]:
    """Offer WikiTree to the GWizard Multi-Archive Record Scan."""
    return [WikiTreeSource()]
