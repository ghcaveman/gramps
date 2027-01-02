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

"""Base class and interfaces for the GWizard import framework.

This module was previously named ``gwizard.py``.  It has been renamed to
``gwizard_base.py`` to better reflect that it provides the core abstract
implementation used by concrete GWizard importers (e.g. the GEDCOM
implementation in ``gwizardgedcom.py``).
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import abc
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import difflib
import functools
import logging
import re
import unicodedata
from typing import Any, NamedTuple

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.base import DbWriteBase
from gramps.gen.errors import HandleError
from gramps.gen.types import (
    AnyHandle,
    EventHandle,
    FamilyHandle,
    PersonHandle,
    PlaceHandle,
    RepositoryHandle,
    SourceHandle,
)
from gramps.gen.lib import Date, Person, Event, Name, SrcAttribute
from gramps.gen.soundex import soundex
from gramps.gen.utils.db import get_birth_or_fallback
from gramps.gen.const import GRAMPS_LOCALE as glocale

from .gwizard_filemerge_names import given_name_holds, same_given_name

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

_ = glocale.translation.gettext


# ------------------------------------------------------------
#
# GWizardCompareRow
#
# ------------------------------------------------------------
class GWizardCompareRow(NamedTuple):
    """Represent a single side‑by‑side comparative difference.

    ``status`` is one of ``"match"``, ``"differ"``, ``"source_only"`` or
    ``"target_only"``.  ``field`` holds the human‑readable name of the compared
    attribute.  ``source_val`` and ``target_val`` contain the values from the
    incoming source and the existing Gramps database respectively.
    ``source_date``/``target_date`` and ``field_type`` are optional metadata.
    ``extra_data`` can carry any additional payload required by the UI.
    """

    status: str
    field: str
    source_val: str
    target_val: str
    source_date: str = ""
    target_date: str = ""
    field_type: str = ""
    extra_data: Any = None


# ------------------------------------------------------------
#
# GWizardBase
#
# ------------------------------------------------------------
class GWizardBase(abc.ABC):
    """Abstract base class representing the step‑by‑step wizard workflow.

    The workflow sequence is: ``connect → load → match → compare → apply``.
    Concrete subclasses implement the private ``_connect`` … ``_apply`` hooks.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Set up the wizard for the target database."""
        self.db = db
        self.context: dict[str, Any] = {}
        self.current_step: str = ""

    def get_steps(self) -> list[str]:
        """Return the wizard's step names in order."""
        return ["connect", "load", "match", "compare", "apply"]

    def get_step_title(self, step: str) -> str:
        """Return the translated title of a step."""
        titles = {
            "connect": _("Configure Connection"),
            "load": _("Load Data"),
            "match": _("Find Matching Persons"),
            "compare": _("Compare Differences"),
            "apply": _("Apply Changes"),
        }
        return titles.get(step, step)

    def get_step_description(self, step: str) -> str:
        """Return the translated description of a step."""
        descriptions = {
            "connect": _("Configure file path or authenticate with online service."),
            "load": _("Load/parse the external genealogy data into memory."),
            "match": _("Search for potential matches in your database."),
            "compare": _("Compare fields side‑by‑side between the source and target."),
            "apply": _("Merge selected changes or add new records to the database."),
        }
        return descriptions.get(step, step)

    def run_step(self, step: str, **kwargs: Any) -> Any:
        """Run one step by name and return its result."""
        self.current_step = step
        LOG.debug("Running GWizard step: %s with args: %s", step, kwargs)
        if step == "connect":
            return self._connect(**kwargs)
        if step == "load":
            return self._load(**kwargs)
        if step == "match":
            return self._match(**kwargs)
        if step == "compare":
            return self._compare(**kwargs)
        if step == "apply":
            return self._apply(**kwargs)
        raise ValueError(_("Unknown step: %s") % step)

    @abc.abstractmethod
    def _connect(self, **kwargs: Any) -> bool:
        """Configure the data source; return True on success."""

    @abc.abstractmethod
    def _load(self, **kwargs: Any) -> Any:
        """Load the external data into memory."""

    @abc.abstractmethod
    def _match(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Return candidate matches in the target database."""

    @abc.abstractmethod
    def _compare(self, **kwargs: Any) -> list[GWizardCompareRow]:
        """Return the rows comparing a source record with its target."""

    @abc.abstractmethod
    def _apply(self, **kwargs: Any) -> bool:
        """Apply the chosen changes; return True on success."""


# ------------------------------------------------------------
#
# RecordCache
#
# ------------------------------------------------------------
class RecordCache:
    """
    Records already read, so that comparing many people does not read and
    unpack their shared relatives, events and places again each time.

    For work that only reads: inside ``reading()`` every lookup of a handle
    returns the same object, so nothing read there may be changed.
    """

    MAX_RECORDS = 20000

    def __init__(self) -> None:
        """Start empty."""
        self.records: dict[tuple[int, str, AnyHandle], Any] = {}

    @contextmanager
    def reading(self) -> Iterator[None]:
        """Make the safe_get functions of this thread use the cache."""
        token = _RECORD_CACHE.set(self)
        try:
            yield
        finally:
            _RECORD_CACHE.reset(token)

    def get(self, db: Any, handle: AnyHandle, getter_name: str) -> Any:
        """Return a record, read from the database the first time only."""
        key = (id(db), getter_name, handle)
        if key not in self.records:
            if len(self.records) >= self.MAX_RECORDS:
                self.records.clear()
            self.records[key] = getattr(db, getter_name)(handle)
        return self.records[key]

    def forget(self, db: Any) -> None:
        """Drop the records of one database, because it may have changed."""
        for key in [key for key in self.records if key[0] == id(db)]:
            del self.records[key]


_RECORD_CACHE: ContextVar[RecordCache | None] = ContextVar(
    "gwizard_record_cache", default=None
)


# ------------------------------------------------------------
#
# Safe handle lookups
#
# ------------------------------------------------------------
def read_record(db: Any, handle: AnyHandle, getter_name: str) -> Any:
    """
    Call a database getter, through the RecordCache in use if there is one.
    Like the getter itself it raises HandleError for a missing handle.
    """
    cache = _RECORD_CACHE.get()
    if cache is not None:
        return cache.get(db, handle, getter_name)
    return getattr(db, getter_name)(handle)


def safe_get(
    db: Any, handle: AnyHandle | None, getter_name: str, what: str
) -> Any | None:
    """Call a database getter, returning None for a missing or stale handle."""
    if not handle:
        return None
    try:
        return read_record(db, handle, getter_name)
    except HandleError:
        LOG.debug("Stale %s handle ignored: %s", what, handle)
        return None


def safe_get_person(db: Any, handle: PersonHandle | None) -> Person | None:
    """Return the person for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_person_from_handle", "person")


def safe_get_family(db: Any, handle: FamilyHandle | None) -> Any | None:
    """Return the family for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_family_from_handle", "family")


def safe_get_event(db: Any, handle: EventHandle | None) -> Event | None:
    """Return the event for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_event_from_handle", "event")


def safe_get_place(db: Any, handle: PlaceHandle | None) -> Any | None:
    """Return the place for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_place_from_handle", "place")


def safe_get_source(db: Any, handle: SourceHandle | None) -> Any | None:
    """Return the source for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_source_from_handle", "source")


def safe_get_repository(db: Any, handle: RepositoryHandle | None) -> Any | None:
    """Return the repository for a handle, or None when it is missing."""
    return safe_get(db, handle, "get_repository_from_handle", "repository")


def is_empty_event(event: Any, db: Any = None) -> bool:
    """
    Return True when an event has nothing to show: no date, no place and
    no description.

    The compare window and merge dialog leave such events out of their
    Events & Other Records lists. Empty events (a bare "Birth" with no
    details, say) carry no information to compare, and when both sides
    have one they could not be ordered or paired meaningfully.

    :param event: The event to test, or None.
    :param db: The event's database. When given, a place whose name and
        title are both blank counts as no place.
    :returns: True if the event is missing or has no displayable data.
    """
    if event is None:
        return True
    try:
        date = event.get_date_object()
        if date is not None and date.is_empty() is not True:
            return False
        place_handle = event.get_place_handle()
        if place_handle:
            place = safe_get_place(db, place_handle) if db is not None else None
            if place is None:
                return False
            name = place.get_name().get_value()
            title = place.get_title()
            if not isinstance(name, str) or name.strip():
                return False
            if not isinstance(title, str) or title.strip():
                return False
        description = event.get_description()
        if not isinstance(description, str) or description.strip():
            return False
    except Exception:
        # When in doubt, show the event.
        return False
    return True


def date_specificity_score(date_obj: Any) -> float:
    """
    Return a numeric score representing the precision and specificity of a Date.

    Scores range from 0.0 (empty) to 4.0 (exact day, month, year):
    - 0.0: Empty, none, or invalid
    - 0.5: Text-only date without numeric components
    - 1.0: Broad modifier (before/after/about/range) with year only
    - 2.0: Exact year only (e.g. '1877')
    - 2.5: Broad modifier with month and year
    - 3.0: Exact month and year (e.g. 'JAN 1877')
    - 3.5: Broad modifier with full day, month, year
    - 4.0: Exact day, month, year (e.g. '25 JAN 1877')
    """
    if date_obj is None:
        return 0.0
    if hasattr(date_obj, "is_empty") and date_obj.is_empty():
        return 0.0

    try:
        year = int(date_obj.get_year()) if hasattr(date_obj, "get_year") else 0
        month = int(date_obj.get_month()) if hasattr(date_obj, "get_month") else 0
        day = int(date_obj.get_day()) if hasattr(date_obj, "get_day") else 0
        modifier = (
            int(date_obj.get_modifier()) if hasattr(date_obj, "get_modifier") else 0
        )
        quality = int(date_obj.get_quality()) if hasattr(date_obj, "get_quality") else 0
    except Exception:
        return 0.0

    if year <= 0:
        text = str(getattr(date_obj, "get_text", lambda: "")() or "").strip()
        return 0.5 if text else 0.0

    if day > 0 and month > 0:
        base = 4.0
    elif month > 0:
        base = 3.0
    else:
        base = 2.0

    if modifier != 0:
        base -= 0.5
    if quality != 0:
        base -= 0.2

    return max(0.0, base)


def compare_date_specificity(date_a: Any, date_b: Any) -> int:
    """
    Compare the specificity of two date objects.

    :returns: 1 if date_a is more specific than date_b,
             -1 if date_b is more specific than date_a,
              0 if both have equivalent specificity.
    """
    score_a = date_specificity_score(date_a)
    score_b = date_specificity_score(date_b)
    if score_a > score_b:
        return 1
    if score_a < score_b:
        return -1
    return 0


def place_specificity_score(place: Any, db: Any = None) -> float:
    """
    Return a numeric score representing the level of detail of a place.

    Evaluates the number of enclosing geographic levels (e.g. comma-separated
    tokens), coordinates, and hierarchy depth.
    """
    if place is None:
        return 0.0

    title = ""
    has_coords = False
    hierarchy_depth = 0

    if isinstance(place, str):
        title = place.strip()
    else:
        try:
            name_obj = place.get_name() if hasattr(place, "get_name") else None
            title = (
                str(name_obj.get_value() or "")
                if name_obj
                else str(place.get_title() or "")
            ).strip()
            lat = str(getattr(place, "get_latitude", lambda: "")() or "").strip()
            lon = str(getattr(place, "get_longitude", lambda: "")() or "").strip()
            has_coords = bool(lat and lon)
            placerefs: list[Any] = getattr(place, "get_placeref_list", lambda: [])()
            hierarchy_depth = len(placerefs)
        except Exception:
            title = str(place).strip()

    if not title and not has_coords and hierarchy_depth == 0:
        return 0.0

    tokens = [t.strip() for t in title.split(",") if t.strip()]
    score = float(len(tokens))
    if has_coords:
        score += 1.0
    score += float(hierarchy_depth) * 0.5
    return score


# Names of one country that places are written with.
_COUNTRY_NAMES = {
    "usa": "united states",
    "u.s.a.": "united states",
    "united states of america": "united states",
}

# Countries that are often left out of a place.
_COUNTRIES = frozenset(_COUNTRY_NAMES.values())


# Postal abbreviations of the US states, as in "Reno, NV" and "Reno NV".
_STATE_NAMES = dict(
    entry.split(":")
    for entry in (
        "AL:alabama AK:alaska AZ:arizona AR:arkansas CA:california CO:colorado "
        "CT:connecticut DE:delaware DC:district_of_columbia FL:florida GA:georgia "
        "HI:hawaii ID:idaho IL:illinois IN:indiana IA:iowa KS:kansas KY:kentucky "
        "LA:louisiana ME:maine MD:maryland MA:massachusetts MI:michigan "
        "MN:minnesota MS:mississippi MO:missouri MT:montana NE:nebraska NV:nevada "
        "NH:new_hampshire NJ:new_jersey NM:new_mexico NY:new_york "
        "NC:north_carolina ND:north_dakota OH:ohio OK:oklahoma OR:oregon "
        "PA:pennsylvania RI:rhode_island SC:south_carolina SD:south_dakota "
        "TN:tennessee TX:texas UT:utah VT:vermont VA:virginia WA:washington "
        "WV:west_virginia WI:wisconsin WY:wyoming"
    ).split()
)


_US_STATES = frozenset(name.replace("_", " ") for name in _STATE_NAMES.values())


def _levels_of(text: str) -> list[str]:
    """
    Return the levels written in one place name, abbreviations in full:
    "Washoe Co. NV, USA" gives washoe county, nevada, united states.
    """
    levels: list[str] = []
    named = [" ".join(part.split()) for part in text.split(",") if part.strip()]
    countries = _COUNTRIES | _COUNTRY_NAMES.keys()
    for index, part in enumerate(named):
        words = part.split()
        state = ""
        # In capitals only, at the end, and not the one word a place begins
        # with: "CO" is no state in "Washoe CO, NV".
        if (index or len(words) > 1) and all(
            later.casefold() in countries for later in named[index + 1 :]
        ):
            state = _STATE_NAMES.get(words[-1].replace(".", ""), "")
            if state:
                words.pop()
        if len(words) > 1 and words[-1].casefold().rstrip(".") == "co":
            words[-1] = "county"
        level = " ".join(words).casefold()
        if level:
            levels.append(_COUNTRY_NAMES.get(level, level))
        if state:
            levels.append(state.replace("_", " "))
    return levels


def place_parts(db: Any, place: Any) -> list[str]:
    """
    Return the levels of a place, smallest first, ready to compare.

    A place may hold its whole path in its name ("Reno, Nevada"), or only
    its own name and be enclosed by other places; both give the same list.
    """
    parts: list[str] = []
    seen: set[str] = set()
    while place is not None and place.handle not in seen:
        seen.add(place.handle)
        text = (place.get_name().get_value() or "").strip() or place.get_title()
        parts += _levels_of(text or "")
        enclosing = place.get_placeref_list()
        place = safe_get_place(db, enclosing[0].ref) if enclosing else None
    return parts


# Census wards and districts written into the name of a town: "Reno Ward 2",
# "Reno 2nd Ward", "Reno (Districts 0001-0250)".
_DIVISION_RE = re.compile(
    r"\b(?:(?P<kind>ward|(?:enumeration )?district|dist|precinct)s?\.?\s*"
    r"(?P<first>\d+)(?:\s*-\s*(?P<last>\d+))?"
    r"|(?P<nth>\d+)(?:st|nd|rd|th) (?P<nth_kind>ward|district|precinct))\b"
)


# ------------------------------------------------------------
#
# _Level
#
# ------------------------------------------------------------
class _Level(NamedTuple):
    """The name of one level of a place, taken apart."""

    town: str
    # The numbers of each kind of division, as (first, last).
    divisions: dict[str, tuple[int, int]]
    # Any other text in parentheses.
    remarks: frozenset[str]


def _split_level(level: str) -> _Level:
    """Return a level of place_parts as its town, divisions and remarks."""
    divisions: dict[str, tuple[int, int]] = {}
    for match in _DIVISION_RE.finditer(level):
        kind = match["kind"] or match["nth_kind"]
        if kind.endswith(("dist", "district")):
            kind = "district"
        first = int(match["first"] or match["nth"])
        divisions[kind] = (first, int(match["last"] or first))
    rest = _DIVISION_RE.sub(" ", level)
    remarks = (" ".join(text.split()) for text in re.findall(r"\(([^)]*)\)", rest))
    town = " ".join(re.sub(r"\([^)]*\)", " ", rest).split())
    return _Level(town, divisions, frozenset(text for text in remarks if text))


def _same_town(first: _Level, second: _Level) -> bool:
    """
    Return True when two levels name one town. FamilySearch writes "Reno
    city Ward 2" for "Reno Ward 2", so "city" is optional before a ward.
    """
    return (
        first.town == second.town
        or (bool(first.divisions) and first.town == second.town + " city")
        or (bool(second.divisions) and second.town == first.town + " city")
    )


def _level_covers(level: str, name: str) -> bool:
    """
    Return True when a level says all that ``name`` does: "Reno Ward 2" and
    "Reno (North)" both cover "Reno", and district 5 covers districts 1-9.
    """
    if level == name:
        return True
    have, wanted = _split_level(level), _split_level(name)
    return (
        _same_town(have, wanted)
        and wanted.remarks <= have.remarks
        and all(
            kind in have.divisions
            and first <= have.divisions[kind][0]
            and have.divisions[kind][1] <= last
            for kind, (first, last) in wanted.divisions.items()
        )
    )


def _levels_agree(first: str, second: str) -> bool:
    """
    Return True when two levels name one town and no differing ward or
    district. A ward and a district are not known to differ.
    """
    one, two = _split_level(first), _split_level(second)
    return (
        bool(one.town)
        and _same_town(one, two)
        and (not one.remarks or not two.remarks or one.remarks == two.remarks)
        and all(
            one.divisions[kind][0] <= two.divisions[kind][1]
            and two.divisions[kind][0] <= one.divisions[kind][1]
            for kind in one.divisions.keys() & two.divisions.keys()
        )
    )


def places_agree(first: Any, second: Any, first_db: Any, second_db: Any) -> bool:
    """
    Return True when two places can be the same one though each may have a
    detail the other lacks: "Reno Ward 2, Nevada" and "Reno (Districts
    1-250), Washoe, Nevada". Both must name the town and what it is in.
    """
    one = place_parts(first_db, first)
    two = place_parts(second_db, second)
    return (
        len(one) > 1
        and len(two) > 1
        and _levels_agree(one[0], two[0])
        and (_parts_cover(one[1:], two[1:]) or _parts_cover(two[1:], one[1:]))
    )


def place_covers(fuller: Any, other: Any, fuller_db: Any, other_db: Any) -> bool:
    """
    Return True when ``fuller`` names every level ``other`` names, in the
    same order: "Reno, Washoe, Nevada" covers "Reno, Nevada" and "Nevada".

    :param fuller: The place expected to say as much or more, or None.
    :param other: The place it is compared with, or None.
    """
    return _parts_cover(place_parts(fuller_db, fuller), place_parts(other_db, other))


def _without_county(level: str) -> str:
    """Return "broward" for "broward county"; other levels as they are."""
    return level.removesuffix(" county") or level


def _parts_cover(have: list[str], wanted: list[str]) -> bool:
    """
    Return whether levels of place_parts cover others; see place_covers.

    "Reno, Washoe, Nevada" covers "Washoe County, Nevada, United States"
    too: below a town the word "county" is optional, and a country the more
    exact place leaves out is no detail it lacks.
    """
    if not wanted:
        return True
    if not have:
        return False
    if (
        wanted[-1] in _COUNTRIES
        and not _COUNTRIES.intersection(have)
        and len(have) >= len(wanted) > 1
        and _parts_cover(have, wanted[:-1])
    ):
        return True

    def contains(names: list[str]) -> bool:
        """Return True when the levels hold these names in this order."""
        levels = iter(enumerate(have))
        return all(
            any(
                _level_covers(level, name)
                or (
                    index > 0
                    and _level_covers(_without_county(level), _without_county(name))
                )
                for index, level in levels
            )
            for name in names
        )

    if len(wanted) == 1:
        # A lone name in the middle of a path is ambiguous: "New York" is
        # not known to be the state in "Albany, New York, United States".
        # So is one without the "city" that _same_town makes optional.
        town = _split_level(wanted[0]).town
        return any(
            _split_level(level).town == town and _level_covers(level, wanted[0])
            for level in (have[0], have[-1])
        )
    if contains(wanted):
        return True
    # A city and its county of the same name are often written once.
    once = [name for i, name in enumerate(wanted) if i == 0 or name != wanted[i - 1]]
    return (
        len(once) < len(wanted) and _level_covers(have[0], once[0]) and contains(once)
    )


def place_holds(fuller: Any, other: Any, fuller_db: Any, other_db: Any) -> bool:
    """
    Return True when one place is the other with the same detail or more,
    however loosely the two are written: country, "county" and a name given
    twice do not count, nor does a missing comma. Less strict than
    place_covers, so that two spellings do not pass for two places.
    """
    if place_covers(fuller, other, fuller_db, other_db):
        return True

    def levels(db: Any, place: Any) -> list[str]:
        """Return the levels that tell places apart."""
        found: list[str] = []
        for part in place_parts(db, place):
            level = _without_county(part)
            if level not in _COUNTRIES and level not in found[-1:]:
                found.append(level)
        return found

    have, wanted = levels(fuller_db, fuller), levels(other_db, other)
    if not wanted:
        return True
    if not have:
        return False
    if _parts_cover(have, wanted):
        return True
    have_words, words = " ".join(have).split(), " ".join(wanted).split()
    return set(words) <= set(have_words) and (
        len(have) == 1 or have_words[-1] == words[-1]
    )


def place_identity(db: Any, place: Any) -> tuple[str, ...]:
    """
    Return the levels of a place in the form that all ways to write the same
    place share, smallest first: capitals, spaces, abbreviations, the word
    "county" and the country after a US state make no difference. A place with
    a level more, or less, is another one.
    """
    levels = place_parts(db, place)
    if len(levels) == 1 and not place.get_placeref_list():
        # The name alone; the title can say where it is.
        written = _levels_of(place.get_title() or "")
        if len(written) > 1:
            levels = written
    levels = levels[:1] + [_without_county(level) for level in levels[1:]]
    if len(levels) > 2 and levels[-1] == "united states" and levels[-2] in _US_STATES:
        levels.pop()
    return tuple(levels)


def compare_place_specificity(
    place_a: Any, place_b: Any, db_a: Any = None, db_b: Any = None
) -> int:
    """
    Compare the specificity of two places.

    :returns: 1 if place_a is more specific than place_b,
             -1 if place_b is more specific than place_a,
              0 if both have equivalent specificity.
    """
    if db_a is not None and db_b is not None and place_a and place_b:
        # When one names all the levels of the other the answer is certain,
        # whichever way each of them is stored.
        covers_a = place_covers(place_a, place_b, db_a, db_b)
        covers_b = place_covers(place_b, place_a, db_b, db_a)
        if covers_a != covers_b:
            return 1 if covers_a else -1
    score_a = place_specificity_score(place_a, db_a)
    score_b = place_specificity_score(place_b, db_b)
    if score_a > score_b:
        return 1
    if score_a < score_b:
        return -1
    return 0


def vital_event_ref(db: Any, person: Person | None, kind: str) -> Any | None:
    """
    Return the reference to the person's birth or death event.

    The person's own birth/death reference is used when it has data;
    otherwise the first Birth/Death event in the person's list that has
    data. Only when every candidate is empty (no date, place or
    description) is the empty one returned, the person's own reference
    first. ``kind`` is 'birth' or 'death'.
    """
    if person is None or db is None:
        return None
    try:
        ref = person.get_birth_ref() if kind == "birth" else person.get_death_ref()
    except Exception:
        ref = None
    if ref is not None and not is_empty_event(
        safe_get_event(db, getattr(ref, "ref", None)), db
    ):
        return ref
    first_empty = ref
    try:
        refs = person.get_event_ref_list() or []
    except Exception:
        return first_empty
    want_birth = kind == "birth"
    for cand in refs:
        try:
            event = safe_get_event(db, getattr(cand, "ref", None))
        except Exception:
            continue
        if event is None:
            continue
        try:
            etype = event.get_type()
        except Exception:
            continue
        try:
            is_match = etype.is_birth() if want_birth else etype.is_death()
        except Exception:
            continue
        if not is_match:
            continue
        if not is_empty_event(event, db):
            return cand
        if first_empty is None:
            first_empty = cand
    return first_empty


# ------------------------------------------------------------
#
# Source matching helpers
#
# ------------------------------------------------------------
SOURCE_MATCHED = "matched"
SOURCE_AMBIGUOUS = "ambiguous"
SOURCE_NEW = "new"

_MARKUP_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")

# The attribute that keeps the footnote a source had as its title.
FULL_REFERENCE = "Full Reference"


def normalize_source_text(text: str | None) -> str:
    """Return source text without markup, with spaces collapsed and case folded."""
    text = unicodedata.normalize("NFKC", _MARKUP_TAG_RE.sub("", text or ""))
    return " ".join(text.split()).casefold()


def source_signature(source: Any) -> tuple[str, str, str] | None:
    """
    Return the (title, author, publication) key of a source, or None without a title.
    """
    title = normalize_source_text(source.get_title())
    if not title:
        return None
    return (
        title,
        normalize_source_text(source.get_author()),
        normalize_source_text(source.get_publication_info()),
    )


def tidy_source_title(source: Any) -> bool:
    """
    Give a source its short name as title when its title is a full reference.

    RootsMagic writes a whole footnote as the title ("Ancestry.com, <i>1910
    Census</i> (N.p.: ..., n.d.).") and the name of the source, which other
    programs use as the title, as the abbreviation. The reference is kept as
    an attribute of the source, and the author it starts with becomes the
    source's. Returns True when the title was changed.
    """
    title = source.get_title() or ""
    name = (source.get_abbreviation() or "").strip()
    if not name or "<i>%s</i>" % name.casefold() not in title.casefold():
        return False
    if normalize_source_text(title) == normalize_source_text(name):
        return False
    author = title[: title.casefold().index("<i>")].strip(" ,")
    if author and not source.get_author():
        source.set_author(author)
    attribute = SrcAttribute()
    attribute.set_type(_(FULL_REFERENCE))
    attribute.set_value(title)
    source.add_attribute(attribute)
    source.set_title(name)
    return True


# ------------------------------------------------------------
#
# SourceMatcher
#
# ------------------------------------------------------------
class SourceMatcher:
    """Find the sources in a database that match an incoming source."""

    def __init__(self, db: Any) -> None:
        """Set up the matcher for a database; the index is built on first use."""
        self.db = db
        self._index: dict[tuple[str, str, str], list[SourceHandle]] | None = None
        # The tree's (author, handle) pairs under each title.
        self._titles: dict[str, list[tuple[str, SourceHandle]]] = {}

    def _ensure_index(self) -> dict[tuple[str, str, str], list[SourceHandle]]:
        """
        Build the signature index of the database's sources if needed and return it.
        """
        if self._index is None:
            index: dict[tuple[str, str, str], list[SourceHandle]] = {}
            for source in self.db.iter_sources():
                signature = source_signature(source)
                if signature is not None:
                    index.setdefault(signature, []).append(source.handle)
                    self._titles.setdefault(signature[0], []).append(
                        (signature[1], source.handle)
                    )
            self._index = index
        return self._index

    def _find_by_title(
        self, source: Any, title: str, author: str
    ) -> tuple[SourceHandle | None, str]:
        """
        Match a source whose title was a full reference by title and author.

        It has no publication info to compare, as that is within the
        reference, in RootsMagic's own form. A tree source of the same author
        comes first; then one that does not name its author.
        """
        kinds = {str(attribute.get_type()) for attribute in source.get_attribute_list()}
        if source.get_publication_info() or _(FULL_REFERENCE) not in kinds:
            return None, SOURCE_NEW
        known = self._titles.get(title, [])
        handles = [handle for t_author, handle in known if t_author == author]
        if not handles:
            handles = [
                handle for t_author, handle in known if not (t_author and author)
            ]
        if len(handles) == 1:
            return handles[0], SOURCE_MATCHED
        return None, SOURCE_AMBIGUOUS if handles else SOURCE_NEW

    def find(self, source: Any) -> tuple[SourceHandle | None, str]:
        """Return the matching source handle (or None) and the match status."""
        signature = source_signature(source)
        if signature is None:
            return None, SOURCE_NEW
        handles = self._ensure_index().get(signature, [])
        if len(handles) == 1:
            return handles[0], SOURCE_MATCHED
        if len(handles) > 1:
            return None, SOURCE_AMBIGUOUS
        return self._find_by_title(source, signature[0], signature[1])

    def add(self, source: Any) -> None:
        """Add a newly created source to the index."""
        signature = source_signature(source)
        if signature is None:
            return
        handles = self._ensure_index().setdefault(signature, [])
        if source.handle not in handles:
            handles.append(source.handle)
            self._titles.setdefault(signature[0], []).append(
                (signature[1], source.handle)
            )


def source_match_report(source_db: Any, target_db: Any) -> list[dict[str, str]]:
    """
    Return one row per source in ``source_db`` saying how it matches ``target_db``.
    """
    matcher = SourceMatcher(target_db)
    rows = []
    for source in source_db.iter_sources():
        handle, status = matcher.find(source)
        rows.append(
            {
                "title": source.get_title() or "",
                "author": source.get_author() or "",
                "status": status,
                "target_handle": handle or "",
            }
        )
    rows.sort(key=lambda r: (r["status"], r["title"].casefold()))
    return rows


# ------------------------------------------------------------
#
# Given-name matching helpers
#
# ------------------------------------------------------------
_QUOTED_NICK_RE = re.compile(r'"[^"]*"|\([^)]*\)|\'[^\']*\'')


def _strip_embedded_nickname(given: str) -> str:
    """Remove a quoted nickname from a given name."""
    return _QUOTED_NICK_RE.sub(" ", given)


def _given_tokens(given: str) -> list[str]:
    """Return the lower-case words of a given name, without a quoted nickname."""
    cleaned = _strip_embedded_nickname(given)
    cleaned = cleaned.replace("-", " ")
    return [tok.lower() for tok in cleaned.split() if tok]


def _other_language_score(s_tokens: list[str], t_tokens: list[str]) -> float:
    """
    Return the score of two given names that are, word for word or in one
    word, the same name in another language or a short form of it.
    """
    if len(s_tokens) == len(t_tokens) and all(
        same_given_name(one, other) for one, other in zip(s_tokens, t_tokens)
    ):
        return 0.9
    if any(same_given_name(one, other) for one in s_tokens for other in t_tokens):
        return 0.5
    return 0.0


def score_given_names(source_given: str, target_given: str) -> float:
    """Return how well two given names match, from 0.0 to 1.0."""
    s_raw = (source_given or "").strip()
    t_raw = (target_given or "").strip()
    if not s_raw or not t_raw:
        return 0.0
    if s_raw.lower() == t_raw.lower():
        return 1.0
    s_tokens = _given_tokens(s_raw)
    t_tokens = _given_tokens(t_raw)
    if not s_tokens or not t_tokens:
        return 0.0
    if s_tokens == t_tokens:
        return 1.0
    if sorted(s_tokens) == sorted(t_tokens):
        return 0.9
    translated = _other_language_score(s_tokens, t_tokens)
    if translated > 0.5:
        return translated
    if set(s_tokens) & set(t_tokens):
        return 0.5
    ratio = difflib.SequenceMatcher(
        None, " ".join(s_tokens), " ".join(t_tokens)
    ).ratio()
    if ratio >= 0.8:
        return 0.6
    if translated:
        return translated
    if s_tokens[0][0] == t_tokens[0][0]:
        return 0.25
    return 0.0


# Given names repeat constantly across a tree, so scoring the same pair of
# names again and again is wasted work. The score depends only on the two texts.
_cached_given_score = functools.lru_cache(maxsize=1 << 16)(score_given_names)


# ------------------------------------------------------------
#
# Name part helpers
#
# ------------------------------------------------------------
# First letters that German, Italian and English spell one sound with: Koch and
# Cook, Jacono and Iacono, Wagner and Vagner.
_SAME_SOUND = {"K": "C", "Q": "C", "V": "W", "J": "I", "Y": "I"}


@functools.lru_cache(maxsize=1 << 14)
def sound_key(surname: str) -> str:
    """
    Return the Soundex code of a surname, the same for first letters that
    sound alike; '' when there is none.
    """
    try:
        code = soundex(surname) if surname.strip() else ""
    except Exception:
        return ""
    if not code or code == "Z000":
        return ""
    return _SAME_SOUND.get(code[0], code[0]) + code[1:]


def surname_text(name: Name) -> str:
    """Return all the surnames of a name as one string."""
    return " ".join(
        [surn.get_surname() for surn in name.get_surname_list() if surn.get_surname()]
    )


def surname_prefix_text(name: Name) -> str:
    """Return all the surname prefixes of a name as one string."""
    return " ".join(
        [surn.get_prefix() for surn in name.get_surname_list() if surn.get_prefix()]
    )


# ------------------------------------------------------------
#
# PersonProfile
#
# ------------------------------------------------------------
class PersonProfile(NamedTuple):
    """
    What matching needs to know about a person, read from the database once.

    Scoring many candidates against each other from profiles avoids reading
    both people and their birth events again for every pair.
    """

    gender: int
    given: str  # first name, stripped
    surnames: str  # all surnames as one lower-case text
    soundex: str | None  # sound_key of ``surnames``; None when it has none
    first_surname: str  # first surname, lower case
    first_name: str  # first name, stripped, lower case
    birth: tuple[int, int, int] | None  # (year, month, day) of the birth
    ancestry: frozenset[str] = frozenset()  # see ancestry_ids
    earliest_birth: int = 0  # years, 0 when not known; see life_limits
    latest_death: int = 0
    names: tuple[str, ...] = ()  # see first_names
    other_surnames: tuple[str, ...] = ()  # of alternate names, lower case

    @property
    def every_surname(self) -> tuple[str, ...]:
        """The surnames of the primary and the alternate names."""
        return (self.surnames, *self.other_surnames)


# An estimated birth or death can be this many years off.
_ESTIMATE_YEARS = 20


def life_limits(db: Any, person: Any) -> tuple[int, int]:
    """
    Return the earliest year a person can have been born and the latest they
    can have died, 0 for one that is not known. "Before 1840" gives no
    earliest birth, "after 1950" no latest death, and "about 1926" allows for
    a wrong estimate.
    """
    limits = []
    for kind, open_end in (("birth", Date.MOD_BEFORE), ("death", Date.MOD_AFTER)):
        ref = vital_event_ref(db, person, kind)
        event = safe_get_event(db, ref.ref) if ref else None
        date = event.get_date_object() if event is not None else None
        year = date.get_year() if date is not None else 0
        if date is not None and year > 0:
            if date.get_modifier() in (open_end, Date.MOD_TO, Date.MOD_FROM):
                year = 0
            elif date.is_compound():
                year = date.get_stop_year() if kind == "death" else year
            elif (
                date.get_modifier() != Date.MOD_NONE
                or date.get_quality() != Date.QUAL_NONE
            ):
                year += _ESTIMATE_YEARS if kind == "death" else -_ESTIMATE_YEARS
        limits.append(max(0, year))
    return limits[0], limits[1]


def _born_after_death(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """
    Return True when one of two people, given by their life_limits, was born
    after the other had died.
    """
    return any(
        birth and death and birth > death + 1
        for birth, death in ((first[0], second[1]), (second[0], first[1]))
    )


# The score of two people with the same Ancestry ID, above any that names and
# dates can give, so that this match is always the first choice.
SAME_ID_SCORE = 4.0

_ANCESTRY_PAGE_RE = re.compile(
    r"^https?://(?:www\.)?ancestry\.[a-z.]+/family-tree/person/"
    r"tree/(\d+)/person/(\d+)(?:[/?#]|$)",
    re.ASCII | re.IGNORECASE,
)


def ancestry_ids(person: Person) -> frozenset[str]:
    """
    Return the person's IDs in Ancestry trees, as "tree/person", read from
    their web links. Someone has another ID in every tree they are in.
    """
    found = set()
    for url in person.get_url_list():
        match = _ANCESTRY_PAGE_RE.match((url.get_path() or "").strip())
        if match:
            found.add("%s/%s" % match.groups())
    return frozenset(found)


# ------------------------------------------------------------
#
# CandidateMatcher
#
# ------------------------------------------------------------
class CandidateMatcher:
    """Score people in the target database against an incoming person."""

    def __init__(self, db: DbWriteBase) -> None:
        """Set up the matcher for the target database."""
        self.db = db

    def get_surnames(self, name: Name) -> str:
        """Return all the surnames of a name as one string."""
        return surname_text(name)

    def get_prefixes(self, name: Name) -> str:
        """Return all the surname prefixes of a name as one string."""
        return surname_prefix_text(name)

    def profile(self, person: Person, db: Any | None = None) -> PersonProfile:
        """Return the PersonProfile of ``person`` (read from ``db``)."""
        lookup_db = db if db is not None else self.db
        name = person.get_primary_name()
        surnames = self.get_surnames(name).strip().lower()
        first_surname = ""
        if name.surname_list:
            first_surname = (name.surname_list[0].surname or "").lower()
        birth = None
        try:
            birth_ref = vital_event_ref(lookup_db, person, "birth")
            if birth_ref:
                event = safe_get_event(lookup_db, birth_ref.ref)
                if event is not None:
                    date = event.get_date_object()
                    birth = (date.get_year(), date.get_month(), date.get_day())
        except Exception:
            birth = None
        try:
            limits = life_limits(lookup_db, person)
        except Exception:
            limits = (0, 0)
        return PersonProfile(
            gender=person.get_gender(),
            given=name.first_name.strip(),
            surnames=surnames,
            soundex=sound_key(surnames) or None,
            first_surname=first_surname,
            first_name=(name.first_name or "").strip().lower(),
            birth=birth,
            ancestry=ancestry_ids(person),
            earliest_birth=limits[0],
            latest_death=limits[1],
            names=first_names(person),
            other_surnames=tuple(
                sorted(
                    {
                        surname_text(other).strip().lower()
                        for other in person.get_alternate_names()
                    }
                    - {"", surnames}
                )
            ),
        )

    @staticmethod
    def _other_names_score(
        source: PersonProfile, target: PersonProfile
    ) -> tuple[float, float]:
        """
        Return how well the given names and surnames match when alternate
        names and nicknames count too. That says a little less than when the
        names people are mostly known by match.
        """
        given = 0.0
        if len(source.names) > 1 or len(target.names) > 1:
            given = 0.9 * max(
                _cached_given_score(one, other)
                for one in source.names or ("",)
                for other in target.names or ("",)
            )
        surname = 0.0
        if source.other_surnames or target.other_surnames:
            first = {name for name in source.every_surname if name}
            second = {name for name in target.every_surname if name}
            if first & second:
                surname = 0.9
            elif {sound_key(n) for n in first} & {sound_key(n) for n in second} - {""}:
                surname = 0.6
        return given, surname

    @staticmethod
    def score_profiles(source: PersonProfile, target: PersonProfile) -> float:
        """
        Score how likely two people are the same person (see score_match).
        The same Ancestry ID settles it, whatever their names and dates. The
        score is negative when they cannot be: one is male and the other
        female, or one was born after the other had died.
        """
        if source.ancestry & target.ancestry:
            return SAME_ID_SCORE
        # Gender must match, or be unknown/other in either
        if source.gender in (Person.MALE, Person.FEMALE) and target.gender in (
            Person.MALE,
            Person.FEMALE,
        ):
            if source.gender != target.gender:
                return -1.0
        if _born_after_death(
            (source.earliest_birth, source.latest_death),
            (target.earliest_birth, target.latest_death),
        ):
            return -1.0
        score = 0.0
        given_score = 0.0
        other_given, other_surname = CandidateMatcher._other_names_score(source, target)
        if source.given and target.given:
            given_score = max(
                _cached_given_score(source.given, target.given), other_given
            )
            score += given_score
        if source.surnames and target.surnames:
            surname_score = 0.0
            if source.surnames == target.surnames:
                # An unnamed person shares the surname with the whole family,
                # so it takes a birth date as well to tell who this is.
                surname_score = 1.0 if source.given and target.given else 0.5
            elif source.soundex is not None and source.soundex == target.soundex:
                # A surname that only sounds alike says little by itself:
                # "Dayer" with no given name is not "Henry Dwyer".
                surname_score = 0.75 if source.given and target.given else 0.25
            if source.given and target.given:
                surname_score = max(surname_score, other_surname)
            if given_score == 0.0 and source.given and target.given:
                surname_score = min(surname_score, 0.25)
            score += surname_score
        if source.birth and target.birth:
            s_year, s_mon, s_day = source.birth
            t_year, t_mon, t_day = target.birth
            if s_year > 0 and t_year > 0:
                diff = abs(s_year - t_year)
                if diff != 0:
                    if diff <= 2:
                        score += 0.5
                    elif diff <= 5:
                        score += 0.25
                elif s_mon <= 0 or t_mon <= 0:
                    score += 0.75
                elif s_mon != t_mon:
                    score += 0.5
                elif s_day <= 0 or t_day <= 0:
                    score += 0.85
                elif s_day != t_day:
                    score += 0.75
                else:
                    score += 1.0
        return score

    def score_match(
        self, source: Person, target: Person, source_db: Any | None = None
    ) -> float:
        """Return the match score between a source person and a target person."""
        source_lookup_db = source_db if source_db is not None else self.db
        return self.score_profiles(
            self.profile(source, source_lookup_db), self.profile(target, self.db)
        )

    def find_matches(
        self, source: Person, threshold: float = 1.0, source_db: Any | None = None
    ) -> list[tuple[PersonHandle, float]]:
        """Return target people scoring at least ``threshold``, best first."""
        results: list[tuple[PersonHandle, float]] = []
        for handle in self.db.iter_person_handles():
            try:
                target = safe_get_person(self.db, handle)
                if target is None:
                    continue
                score = self.score_match(source, target, source_db=source_db)
                if score >= threshold:
                    results.append((PersonHandle(handle), score))
            except Exception:
                continue
        results.sort(key=lambda item: item[1], reverse=True)
        return results


# ------------------------------------------------------------
#
# Relative plausibility
#
# ------------------------------------------------------------
# A relative (father, mother, spouse, child) that the compare window did
# not pair is linked to the best name match in the tree. A first name on its
# own can pass the score threshold, so a name match is accepted as the same
# relative only when the surnames agree and the birth years (when both are
# known) are close: within RELATIVE_BIRTH_YEAR_SPREAD years, or within
# RELATIVE_ESTIMATED_YEAR_SPREAD when either date is an estimate ("about",
# "before", "after", a range or span, or estimated/calculated quality).
RELATIVE_BIRTH_YEAR_SPREAD = 10
RELATIVE_ESTIMATED_YEAR_SPREAD = 20
# A parent is born at least this many, and at most this many, years before
# the child; a link outside that range is refused as a conflict.
MIN_PARENT_AGE = 12
MAX_PARENT_AGE = 80


def person_birth_date(db: Any, person: Any) -> Any:
    """Return the date of a person's birth (or birth fallback), or None."""
    if db is None or person is None:
        return None
    try:
        event = get_birth_or_fallback(db, person)
        if event is not None:
            return event.get_date_object()
    except Exception:
        pass
    return None


def person_birth_year(db: Any, person: Any) -> int:
    """Return the year of a person's birth (or birth fallback), or 0."""
    date = person_birth_date(db, person)
    if date is None:
        return 0
    year = date.get_year()
    return year if year and year > 0 else 0


def is_estimated_date(date: Any) -> bool:
    """
    Return True for a date that is only an estimate: about, before, after,
    a range or span, or of estimated or calculated quality.
    """
    if date is None:
        return False
    return date.get_modifier() != date.MOD_NONE or date.get_quality() != date.QUAL_NONE


def all_surnames(person: Any) -> set[str]:
    """Return every surname of a person (primary and alternate names)."""
    found: set[str] = set()
    names = [person.get_primary_name()] + list(person.get_alternate_names())
    for name in names:
        for surname in name.get_surname_list():
            text = (surname.get_surname() or "").strip().lower()
            if text:
                found.add(text)
    return found


def surnames_agree(source: Any, target: Any) -> bool:
    """
    Return True when two people share a surname, exactly or by Soundex, in
    any of their names. A side with no surname at all does not rule a match
    out (it cannot be checked).
    """
    s_names = all_surnames(source)
    t_names = all_surnames(target)
    if not s_names or not t_names:
        return True
    if s_names & t_names:
        return True
    for s_name in s_names:
        for t_name in t_names:
            s_code = sound_key(s_name)
            if s_code and s_code == sound_key(t_name):
                return True
    return False


def first_names(person: Any) -> tuple[str, ...]:
    """Return a person's given names, other names and nicknames included."""
    found: dict[str, None] = {}
    for name in [person.get_primary_name()] + list(person.get_alternate_names()):
        for text in (
            name.get_first_name(),
            name.get_call_name(),
            name.get_nick_name(),
        ):
            words = " ".join(_given_tokens(text or ""))
            if words:
                found[words] = None
    return tuple(found)


def given_names_agree(source: Any, target: Any) -> bool:
    """
    Return True when two people can have the same given name: one name holds
    the other ("John" and "John Henry", "J." and "John"), the first names are
    the same, spelled nearly alike ("Catherine" and "Katherine") or one name in
    two languages ("Giuseppe" and "Joseph", see same_given_name), or the
    names are the same in another order. Any of their names counts, a
    nickname too. A shared initial or middle name alone does not: "James A."
    is not "John A.". A side without a given name does not rule a match out.
    """
    return given_texts_agree(first_names(source), first_names(target))


@functools.lru_cache(maxsize=1 << 16)
def given_texts_agree(s_names: tuple[str, ...], t_names: tuple[str, ...]) -> bool:
    """Compare the first_names of two people (see given_names_agree)."""
    if not s_names or not t_names:
        return True
    for s_name in s_names:
        for t_name in t_names:
            if name_covers(s_name, t_name) or name_covers(t_name, s_name):
                return True
            if given_name_holds(s_name, t_name) or given_name_holds(t_name, s_name):
                return True
            s_words, t_words = s_name.split(), t_name.split()
            if same_given_name(s_words[0], t_words[0]) or sorted(s_words) == sorted(
                t_words
            ):
                return True
            alike = difflib.SequenceMatcher(None, s_words[0], t_words[0]).ratio()
            if alike >= 0.8:
                return True
    return False


def relative_match_problem(
    source: Any, source_db: Any, target: Any, target_db: Any
) -> str:
    """
    Return why a tree person found by name scoring cannot stand for an
    incoming relative: "missing", "surname" (no surname agrees) or
    "birth_year" (the birth years are further apart than
    RELATIVE_BIRTH_YEAR_SPREAD, or RELATIVE_ESTIMATED_YEAR_SPREAD when either
    date is an estimate). '' when the match fits.
    """
    if source is None or target is None:
        return "missing"
    if not surnames_agree(source, target):
        return "surname"
    if not _birth_years_fit(source, source_db, target, target_db):
        return "birth_year"
    return ""


def _birth_years_fit(source: Any, source_db: Any, target: Any, target_db: Any) -> bool:
    """Return False when two birth years are known and too far apart."""
    s_date = person_birth_date(source_db, source)
    t_date = person_birth_date(target_db, target)
    s_year = person_birth_year(source_db, source)
    t_year = person_birth_year(target_db, target)
    if s_year and t_year:
        spread = (
            RELATIVE_ESTIMATED_YEAR_SPREAD
            if is_estimated_date(s_date) or is_estimated_date(t_date)
            else RELATIVE_BIRTH_YEAR_SPREAD
        )
        return abs(s_year - t_year) <= spread
    return True


def relative_match_plausible(
    source: Any, source_db: Any, target: Any, target_db: Any
) -> bool:
    """
    Return True when a tree person found by name scoring can stand for an
    incoming relative (see relative_match_problem).
    """
    return not relative_match_problem(source, source_db, target, target_db)


def _name_word_matches(source_word: str, target_word: str) -> bool:
    """A word matches the same word, or an initial ("H", "H.") its word."""
    s_word = source_word.casefold().rstrip(".")
    t_word = target_word.casefold().rstrip(".")
    if not s_word:
        return True
    if s_word == t_word:
        return True
    return len(s_word) == 1 and t_word.startswith(s_word)


def split_name_remark(given: str) -> tuple[str, str]:
    """
    Return a given name without its remark in parentheses, and the remark:
    "Anna (Twin)" gives ("Anna", "Twin"). A name that is nothing but a remark
    stays as it is.
    """
    text = " ".join(str(given or "").split())
    plain = " ".join(re.sub(r"\([^()]*\)", " ", text).split())
    if not plain or plain == text:
        return text, ""
    remarks = (remark.strip() for remark in re.findall(r"\(([^()]*)\)", text))
    return plain, ", ".join(remark for remark in remarks if remark)


def name_covers(fuller: str, other: str) -> bool:
    """
    Return True when the name text *fuller* already holds everything in
    *other*: each of other's words appears in fuller, in order, an initial
    matching a whole word ("Cuthbert H." is covered by "Cuthbert Hayhurst",
    and "Cuthbert" by either). An empty *other* is always covered. Taking
    *other* in place of *fuller* would then lose detail.
    """
    o_words = (other or "").split()
    f_words = (fuller or "").split()
    index = 0
    for word in f_words:
        if index < len(o_words) and _name_word_matches(o_words[index], word):
            index += 1
    return index == len(o_words)


def is_same_parent(source: Any, source_db: Any, target: Any, target_db: Any) -> bool:
    """
    Return True when an incoming parent can only sensibly be the parent the
    tree person already has in that role, though name matching alone did not
    say so (it cannot when the parent is undated or has no surname).

    The two people compared are the father, or the mother, of one and the
    same person, so less is asked than of a match anywhere in the tree: one
    given name must cover the other ("Maria M." and "Maria Mathis"), and the
    surnames, birth years and death years must not disagree. When a surname
    is missing on either side the first given names must be the same word.
    """
    if relative_match_problem(source, source_db, target, target_db):
        return False
    if _born_after_death(
        life_limits(source_db, source), life_limits(target_db, target)
    ):
        return False
    s_given = (source.get_primary_name().get_first_name() or "").split()
    t_given = (target.get_primary_name().get_first_name() or "").split()
    if not s_given or not t_given:
        return False
    s_text, t_text = " ".join(s_given), " ".join(t_given)
    if not (given_name_holds(t_text, s_text) or given_name_holds(s_text, t_text)):
        return False
    if not all_surnames(source) or not all_surnames(target):
        first = s_given[0].rstrip(".")
        if len(first) < 2 or not same_given_name(first, t_given[0]):
            return False
    s_year = _death_year(source_db, source)
    t_year = _death_year(target_db, target)
    return not (s_year and t_year and abs(s_year - t_year) > DEATH_YEARS_APART)


def is_same_spouse(
    source: Any,
    source_db: Any,
    target: Any,
    target_db: Any,
    partner_surnames: set[str],
) -> bool:
    """
    Return True when an incoming spouse is most likely the spouse the tree
    has for the same partner, though name matching did not say so.

    It cannot when one record has no surname ("Mary" and "Mary Cole") or has
    the married one ("Mary Baker" and "Mary Cole", the wife of a Baker).
    ``partner_surnames`` are the surnames of the partner they share, in lower
    case. The first given names must be the same word, and the genders, birth
    years and death years must not disagree. The other given names must not
    either, unless both were born in the same year ("Ann-Mari" and
    "Ann-Marie").
    """
    if source is None or target is None:
        return False
    if {source.get_gender(), target.get_gender()} == {Person.MALE, Person.FEMALE}:
        return False
    s_given = (source.get_primary_name().get_first_name() or "").split()
    t_given = (target.get_primary_name().get_first_name() or "").split()
    if not (s_given and t_given and same_given_name(s_given[0], t_given[0])):
        return False
    if len(s_given[0].rstrip(".")) < 2:
        return False
    s_year = person_birth_year(source_db, source)
    t_year = person_birth_year(target_db, target)
    s_text, t_text = " ".join(s_given), " ".join(t_given)
    if not (given_name_holds(t_text, s_text) or given_name_holds(s_text, t_text)):
        if not s_year or s_year != t_year:
            return False
    if not surnames_agree(source, target) and not any(
        all_surnames(person) <= partner_surnames for person in (source, target)
    ):
        return False
    if not _birth_years_fit(source, source_db, target, target_db):
        return False
    if _born_after_death(
        life_limits(source_db, source), life_limits(target_db, target)
    ):
        return False
    s_year = _death_year(source_db, source)
    t_year = _death_year(target_db, target)
    return not (s_year and t_year and abs(s_year - t_year) > DEATH_YEARS_APART)


def differ_only_in_gender(
    source: Any, source_db: Any, target: Any, target_db: Any
) -> bool:
    """
    Return True when one person is recorded as male and the other as female,
    though their names and birth years agree. Only for two people who are
    already known to be relatives of the same person: one of the two records
    then most likely has the wrong gender.
    """
    if source is None or target is None:
        return False
    if {source.get_gender(), target.get_gender()} != {Person.MALE, Person.FEMALE}:
        return False
    s_given = (source.get_primary_name().get_first_name() or "").split()
    t_given = (target.get_primary_name().get_first_name() or "").split()
    if not (s_given and t_given and same_given_name(s_given[0], t_given[0])):
        return False
    s_text, t_text = " ".join(s_given), " ".join(t_given)
    if not (given_name_holds(t_text, s_text) or given_name_holds(s_text, t_text)):
        return False
    return not relative_match_problem(source, source_db, target, target_db)


def _vital_event(db: Any, person: Any, kind: str) -> Any:
    """Return the person's birth or death event (``kind``), or None."""
    ref = vital_event_ref(db, person, kind)
    return safe_get_event(db, ref.ref) if ref else None


def _death_year(db: Any, person: Any) -> int:
    """Return the year of a person's death, or 0."""
    event = _vital_event(db, person, "death")
    return max(0, event.get_date_object().get_year() or 0) if event else 0


def compare_person_detail(
    source: Any, source_db: Any, target: Any, target_db: Any
) -> tuple[bool, bool]:
    """
    Compare how much two records of one person say about their name, birth
    and death. Returns (incoming says more, tree says more); both are True
    when each side has something the other lacks.
    """
    results: list[int] = []
    s_name, t_name = source.get_primary_name(), target.get_primary_name()
    for s_text, t_text in (
        (s_name.get_first_name() or "", t_name.get_first_name() or ""),
        (surname_text(s_name), surname_text(t_name)),
    ):
        # Different names are a difference, not more or less detail.
        results.append(
            int(name_covers(s_text, t_text)) - int(name_covers(t_text, s_text))
        )
    for kind in ("birth", "death"):
        s_event = _vital_event(source_db, source, kind)
        t_event = _vital_event(target_db, target, kind)
        results.append(
            compare_date_specificity(
                s_event.get_date_object() if s_event else None,
                t_event.get_date_object() if t_event else None,
            )
        )
        s_place = s_event.get_place_handle() if s_event else None
        t_place = t_event.get_place_handle() if t_event else None
        results.append(
            compare_place_specificity(
                safe_get_place(source_db, s_place) if s_place else None,
                safe_get_place(target_db, t_place) if t_place else None,
                source_db,
                target_db,
            )
        )
    return any(r > 0 for r in results), any(r < 0 for r in results)


def parent_age_problem(parent_year: int, child_year: int) -> str:
    """
    Return why a parent born in parent_year cannot be the parent of a child
    born in child_year ("" when the years fit, or either is unknown).
    """
    if not parent_year or not child_year:
        return ""
    gap = child_year - parent_year
    if gap < MIN_PARENT_AGE:
        return "too_young"
    if gap > MAX_PARENT_AGE:
        return "too_old"
    return ""


# ------------------------------------------------------------
#
# Record matching
#
# ------------------------------------------------------------
# Scoring of a person found on an outside record source (a WikiTree
# profile, a person named by a NARA record, ...) against a person in the
# Family Tree. WikiTree and NARA turn their own data into a RecordCandidate
# and score it here, so both rank results the same way, and so does the
# GWizard Multi-Archive Record Scan.
#
# The score follows a weighted scheme: surname 35, given and middle names 30,
# birth year 25 (fading to nothing at 5 years apart) and death year 10
# (fading at 3 years), counting only the parts both sides have. Names are
# compared with Jaro-Winkler similarity plus a sound-alike bonus from Gramps'
# Soundex, all in plain Python so the addons need no extra packages. A known
# gender that differs halves the score.

# Match levels for the Multi-Archive Record Scan: which parts must be on both sides and
# count towards the score. Death years are left out of every level.
TIER_GMSB = "g/m/s/b"  # given, middle, surname and birth year
TIER_GSB = "g/s/b"  # given, surname and birth year
TIER_GS = "g/s"  # given and surname
RECORD_TIERS = (TIER_GMSB, TIER_GSB, TIER_GS)
# A single overall score: every part both sides have counts, as in
# score_record. For sources whose records rarely carry middle names or
# birth years (NARA), where the levels above add columns but no insight.
TIER_SCORE = "match"
# g/m/s/b plus the parents' given names: both parents must be on both
# sides, or (f|m) at least one, the better of the two counting. For sources
# whose records name the parents (WikiTree).
TIER_GMSB_BOTH_PARENTS = "g/m/s/b+f+m"
TIER_GMSB_ONE_PARENT = "g/m/s/b+f|m"
PARENT_TIERS = (TIER_GMSB_BOTH_PARENTS, TIER_GMSB_ONE_PARENT)
ALL_TIERS = PARENT_TIERS + RECORD_TIERS + (TIER_SCORE,)
# Points each parent's given name adds to the g/m/s/b points (35 + 30 + 25).
_PARENT_WEIGHT = 15.0


def jaro_winkler(first: str, second: str, prefix_scale: float = 0.1) -> float:
    """
    Return the Jaro-Winkler similarity of two strings, from 0.0 (nothing in
    common) to 1.0 (equal). Comparison is case-insensitive.
    """
    first, second = first.casefold(), second.casefold()
    if first == second:
        return 1.0 if first else 0.0
    if not first or not second:
        return 0.0
    window = max(len(first), len(second)) // 2 - 1
    window = max(window, 0)
    first_matched = [False] * len(first)
    second_matched = [False] * len(second)
    matches = 0
    for i, char in enumerate(first):
        low, high = max(0, i - window), min(len(second), i + window + 1)
        for j in range(low, high):
            if not second_matched[j] and second[j] == char:
                first_matched[i] = second_matched[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    first_chars = [c for c, m in zip(first, first_matched) if m]
    second_chars = [c for c, m in zip(second, second_matched) if m]
    transpositions = sum(a != b for a, b in zip(first_chars, second_chars)) / 2
    jaro = (
        matches / len(first)
        + matches / len(second)
        + (matches - transpositions) / matches
    ) / 3
    prefix = 0
    for a, b in zip(first[:4], second[:4]):
        if a != b:
            break
        prefix += 1
    return jaro + prefix * prefix_scale * (1 - jaro)


def sounds_alike(first: str, second: str) -> bool:
    """Return True when two names have the same (non-empty) Soundex code."""
    try:
        code = soundex(first)
        return bool(code) and code != "Z000" and code == soundex(second)
    except Exception:
        return False


def name_similarity(first: str, second: str) -> float:
    """Jaro-Winkler similarity with a 0.15 bonus for sound-alike names."""
    if not first or not second:
        return 0.0
    bonus = 0.15 if sounds_alike(first, second) else 0.0
    return min(1.0, jaro_winkler(first, second) + bonus)


# ------------------------------------------------------------
#
# RecordQuery
#
# ------------------------------------------------------------
@dataclass
class RecordQuery:
    """The Family Tree person's details used for matching."""

    given: str = ""
    middle: str = ""
    surnames: list[str] = field(default_factory=list)
    birth_year: int | None = None
    death_year: int | None = None
    gender: str = ""  # "male", "female" or "" (any case)
    father_first_name: str = ""
    mother_first_name: str = ""
    places: list[str] = field(default_factory=list)
    tags: set[str] = field(default_factory=set)
    # Fields added later go last, so callers that pass the fields above by
    # position keep working.
    # A birth year estimated from relatives, set only when the person has no
    # dated birth or death. Sources may use it to decide whether and where
    # to search; it is never scored.
    estimated_birth_year: int | None = None
    # (first given name, surname) of each spouse, in family order. Sources
    # may search on them, e.g. newspapers naming a wife "Mrs. John Smith";
    # they are not scored.
    spouses: list[tuple[str, str]] = field(default_factory=list)
    # True when the person's own (primary) name has no surname, or only a
    # placeholder such as "Unknown", so that any real one in ``surnames`` is
    # a married one, such as a husband's.
    surname_missing: bool = False
    # Other first names the person went by (a nickname, a call name, the first
    # name of an alternate name): "Peggy" for a Margaret. Sources search
    # them after ``given``, and a record under one scores as the same name.
    other_givens: list[str] = field(default_factory=list)

    def has_name(self) -> bool:
        """Return True when there is a name to match against."""
        return bool(self.given or self.surnames)


# ------------------------------------------------------------
#
# RecordCandidate
#
# ------------------------------------------------------------
@dataclass
class RecordCandidate:
    """
    A person found on an outside record source, in the form scoring uses.

    Years are (first, last) ranges, so a date known only to the decade
    ("1840s") is (1840, 1849) and a full date is (year, year). With
    ``maiden_from_middle`` set, the last middle name is also tried as a
    surname (at 0.95), for records that write a married woman as
    "Mary Kreizer Smith".
    """

    given: str = ""
    middle: str = ""
    surnames: list[str] = field(default_factory=list)
    birth_years: tuple[int, int] | None = None
    death_years: tuple[int, int] | None = None
    gender: str = ""
    maiden_from_middle: bool = False
    father_given: str = ""  # the father's given name(s), when the record has them
    mother_given: str = ""  # the mother's given name(s)


# ------------------------------------------------------------
#
# RecordScore
#
# ------------------------------------------------------------
@dataclass
class RecordScore:
    """How well a candidate fits the Family Tree person."""

    score: float
    compared_years: bool


def year_range(year: int | None) -> tuple[int, int] | None:
    """Return the (first, last) range of a single known year, else None."""
    return (year, year) if year else None


def years_apart(year: int, years: tuple[int, int]) -> int:
    """Return how far a year is outside a (first, last) range; 0 inside it."""
    first, last = years
    if year < first:
        return first - year
    if year > last:
        return year - last
    return 0


def _first_word(text: str) -> str:
    """Return the first word of a name, case-folded."""
    return text.split()[0].casefold() if text.split() else ""


def record_given_similarity(
    query: RecordQuery, candidate: RecordCandidate, use_middle: bool = True
) -> float:
    """
    Given/middle name similarity, allowing initials and swapped names.

    With ``use_middle`` off, differing middle names neither help nor hurt.
    A record under one of the person's other first names scores as well as
    one under the given name.
    """
    other = _other_given_similarity(query, candidate)
    q_given, c_given = query.given.casefold(), candidate.given.casefold()
    if len(q_given) == 1 or len(c_given) == 1:
        direct = 0.85 if q_given[:1] == c_given[:1] else 0.0
    else:
        direct = name_similarity(q_given, c_given)
    c_mid = _first_word(candidate.middle)
    swapped = name_similarity(q_given, c_mid) * 0.85 if c_mid else 0.0
    best = max(direct, swapped)
    q_mid = _first_word(query.middle) if use_middle else ""
    factor = 1.0
    if q_mid and c_mid:
        if q_mid[0] == c_mid[0]:
            if len(q_mid) == 1 or len(c_mid) == 1:
                factor = 1.05
            else:
                factor = 0.9 + 0.15 * jaro_winkler(q_mid, c_mid)
        else:
            factor = 0.85
    return max(other, min(1.0, best * factor))


def _other_given_similarity(query: RecordQuery, candidate: RecordCandidate) -> float:
    """
    Return how well the candidate's given name fits one of the person's other
    first names, or 0.0 unless it is (nearly) the same name: other names
    widen the match, so a loose likeness or an initial does not count.
    """
    found = candidate.given.casefold()
    if len(found.strip(".")) < 2:
        return 0.0
    best = max(
        (name_similarity(name.casefold(), found) for name in query.other_givens),
        default=0.0,
    )
    return best if best >= NAME_FULL_CREDIT else 0.0


def record_surname_similarity(query: RecordQuery, candidate: RecordCandidate) -> float:
    """
    Best similarity of any of the person's surnames (birth or married) to
    any of the candidate's, or to its maiden name (see RecordCandidate).
    """
    best = 0.0
    words = candidate.middle.split()
    maiden = words[-1] if candidate.maiden_from_middle and words else ""
    for wanted in query.surnames:
        for surname in candidate.surnames:
            best = max(best, name_similarity(wanted, surname))
        if maiden and len(maiden) > 1:
            best = max(best, name_similarity(wanted, maiden) * 0.95)
    return best


def parent_similarity(wanted: str, found: str) -> float:
    """
    Similarity of two parents' given names, on the first given name only
    (an initial against a name counts 0.85).
    """
    first, second = _first_word(wanted), _first_word(found)
    if not (first and second):
        return 0.0
    if len(first) == 1 or len(second) == 1:
        return 0.85 if first[0] == second[0] else 0.0
    return name_similarity(first, second)


def _parent_pairs(
    query: RecordQuery, candidate: RecordCandidate
) -> list[tuple[str, str]]:
    """Return the (tree, record) parent names both sides have: father, mother."""
    pairs = []
    if query.father_first_name.strip() and candidate.father_given.strip():
        pairs.append((query.father_first_name, candidate.father_given))
    if query.mother_first_name.strip() and candidate.mother_given.strip():
        pairs.append((query.mother_first_name, candidate.mother_given))
    return pairs


def _score_with_parents(
    query: RecordQuery, candidate: RecordCandidate, tier: str
) -> RecordScore | None:
    """
    Score at a parent tier: g/m/s/b, plus both parents' given names
    (TIER_GMSB_BOTH_PARENTS) or the better of the father's and the
    mother's (TIER_GMSB_ONE_PARENT).
    """
    base = _score_record(query, candidate, TIER_GMSB, with_parts=True)
    if base is None:
        return None
    points, possible, compared_years, gender_factor = base
    pairs = _parent_pairs(query, candidate)
    if tier == TIER_GMSB_BOTH_PARENTS:
        if len(pairs) < 2:
            return None
        points += sum(_PARENT_WEIGHT * parent_similarity(*pair) for pair in pairs)
        possible += _PARENT_WEIGHT * len(pairs)
    else:
        if not pairs:
            return None
        points += max(_PARENT_WEIGHT * parent_similarity(*pair) for pair in pairs)
        possible += _PARENT_WEIGHT
    result = points / possible * 100.0 * gender_factor
    return RecordScore(round(result, 1), compared_years)


def _tier_parts(tier: str | None) -> tuple[bool, bool, bool, bool]:
    """Return (middle, birth required, use birth, use death) for a tier."""
    if tier is None:
        return False, False, True, True
    if tier == TIER_GS:
        return False, False, False, False
    if tier == TIER_GSB:
        return False, True, True, False
    if tier == TIER_GMSB:
        return True, True, True, False
    raise ValueError(_("Unknown match tier: %s") % tier)


def score_record(query: RecordQuery, candidate: RecordCandidate) -> RecordScore:
    """
    Return how well a candidate matches the person, from 0 to 100. Every
    part both sides have counts (names, birth and death years).
    """
    result = _score_record(query, candidate, None)
    return result if result is not None else RecordScore(0.0, False)


def score_record_tier(
    query: RecordQuery, candidate: RecordCandidate, tier: str
) -> RecordScore | None:
    """
    Return how well a candidate matches the person at one match level
    (TIER_GS, TIER_GSB, TIER_GMSB or a parent tier), from 0 to 100.

    Only the tier's parts count, and each must be on both sides: None is
    returned when one is missing, as the tier cannot be judged.

    TIER_SCORE is the overall score (score_record) and is always judged.
    """
    if tier == TIER_SCORE:
        return score_record(query, candidate)
    if tier in PARENT_TIERS:
        return _score_with_parents(query, candidate, tier)
    return _score_record(query, candidate, tier)


# Name similarity at or above this counts as it is; below it the credit falls
# steeply, reaching nothing at NAME_NO_MATCH ("Mary" and "Edward" are 0.61
# alike by jaro_winkler, yet clearly different names).
NAME_FULL_CREDIT = 0.9
NAME_NO_MATCH = 0.6
# Years further apart than these mark a different person: the score is
# halved, as for a gender mismatch.
BIRTH_YEARS_APART = 10
DEATH_YEARS_APART = 5
# The factor for a given name with no credit ("Joseph" for "Annie").
GIVEN_NO_MATCH_FACTOR = 0.5


def sharpened(similarity: float) -> float:
    """
    Return the credit a name similarity earns: the similarity itself from
    NAME_FULL_CREDIT up, falling in a straight line to nothing at
    NAME_NO_MATCH, so near misses ("Mary"/"Marie" 0.998) keep their credit
    and different names ("Mary"/"Edward" 0.611) lose it.
    """
    if similarity >= NAME_FULL_CREDIT:
        return similarity
    if similarity <= NAME_NO_MATCH:
        return 0.0
    span = NAME_FULL_CREDIT - NAME_NO_MATCH
    return (similarity - NAME_NO_MATCH) / span * NAME_FULL_CREDIT


def _score_record(
    query: RecordQuery,
    candidate: RecordCandidate,
    tier: str | None,
    with_parts: bool = False,
) -> Any:
    """
    Score a candidate in full (``tier`` None) or at one tier. With
    ``with_parts`` the (points, possible points, compared years, gender
    factor) are returned instead, for _score_with_parents to add to.
    """
    need_middle, need_birth, use_birth, use_death = _tier_parts(tier)
    if tier is not None:
        if not (query.given and candidate.given):
            return None
        if not (query.surnames and candidate.surnames):
            return None
        if need_birth and not (query.birth_year and candidate.birth_years):
            return None
        if need_middle and not (query.middle and candidate.middle):
            return None
    score = 0.0
    possible = 0.0
    if query.surnames and candidate.surnames:
        possible += 35.0
        score += 35.0 * sharpened(record_surname_similarity(query, candidate))
    # Halves the score for a given name that cannot belong to the same
    # person.
    name_factor = 1.0
    if query.given and candidate.given:
        possible += 30.0
        use_middle = tier is None or need_middle
        given_credit = sharpened(record_given_similarity(query, candidate, use_middle))
        score += 30.0 * given_credit
        if given_credit == 0.0:
            # "Joseph" for "Annie": a shared surname and a close year
            # should not lift a different person above a weaker match.
            name_factor = GIVEN_NO_MATCH_FACTOR
    compared_years = False
    # Halves the score for years that cannot belong to the same person.
    years_factor = 1.0
    if use_birth and query.birth_year and candidate.birth_years:
        compared_years = True
        possible += 25.0
        diff = years_apart(query.birth_year, candidate.birth_years)
        if diff <= 5:
            score += 25.0 * (1.0 - diff * 0.18)
        elif diff > BIRTH_YEARS_APART:
            years_factor = 0.5
    if use_death and query.death_year and candidate.death_years:
        compared_years = True
        possible += 10.0
        diff = years_apart(query.death_year, candidate.death_years)
        if diff <= 3:
            score += 10.0 * (1.0 - diff * 0.25)
        elif diff > DEATH_YEARS_APART:
            years_factor = 0.5
    gender_factor = name_factor * years_factor
    wanted = query.gender.casefold()
    found = candidate.gender.casefold()
    if wanted in ("male", "female") and found in ("male", "female"):
        if wanted != found:
            gender_factor *= 0.5
    if with_parts:
        return score, possible, compared_years, gender_factor
    if not possible:
        return RecordScore(0.0, False)
    result = score / possible * 100.0 * gender_factor
    return RecordScore(round(result, 1), compared_years)


def record_match_text(result: RecordScore) -> str:
    """Return Match column text, such as "92%" or "92% (name only)"."""
    text = f"{result.score:.0f}%"
    return text if result.compared_years else _("%s (name only)") % text
