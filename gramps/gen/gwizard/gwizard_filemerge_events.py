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
Pairing of an incoming person's events with the tree person's events.

The same event is often written differently on the two sides: FamilySearch
names a place "Philadelphia" and encloses it in Pennsylvania and the United
States, while a GEDCOM import holds the whole path in one name. Events are
therefore compared by what they say, not by how their text looks, so that an
event the tree already has (with as much detail, or more) is recognized.

The merge dialog and the apply step both pair events here, so an event is
merged into the one it was shown beside.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Date, EventType
from gramps.gen.types import EventHandle
from .gwizard_base import (
    read_record,
    compare_date_specificity,
    compare_place_specificity,
    date_specificity_score,
    is_empty_event,
    place_covers,
    place_holds,
    places_agree,
    safe_get_event,
    safe_get_place,
)
from .gwizard_filemerge_media import same_media
from .gwizard_filemerge_sources import new_citations, share_a_record

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------
# Custom event types other programs write for a second birth or death, such
# as "Alt. Birth". They are data from the file, so they are not translated.
_ALTERNATE_RE = re.compile(r"^alt(?:\.|ernate|ernative)?\s+(birth|death)$")

# The same for any type, such as "Alt. Burial"; used only to order the list.
_ANY_ALTERNATE_RE = re.compile(r"^alt(?:\.|ernate|ernative)?\s+(.+)$")

# Types listed first, in this order; the others follow by name.
_FIRST_TYPES = ("birth", "death")

# Names other programs give an event type Gramps has, by its name with the
# spaces and case dropped. Ancestry and RootsMagic write "Military" for what
# Gramps calls "Military Service". A christening and a baptism are one event
# under two names: two GEDCOM files often give the same church record as CHR
# and as BAPM. Not translated, like the ones above.
_SAME_TYPES = {
    "christening": "baptism",
    "military": "militaryservice",
    "_milt": "militaryservice",
}

# Event types that mark something for the program and are never shown.
_MARKER_TYPES = ("_PPEXCLUDE", "_FSLINK", "_AMTID")

# Family events a couple has once, so that "May 1969" and "24 May 1969" are
# the same one. Others, such as a census, can come again at another date.
_ONCE_PER_COUPLE = (
    EventType.MARRIAGE,
    EventType.MARR_SETTL,
    EventType.MARR_LIC,
    EventType.MARR_CONTR,
    EventType.MARR_BANNS,
    EventType.ENGAGEMENT,
    EventType.DIVORCE,
    EventType.DIV_FILING,
    EventType.ANNULMENT,
)

# The same for a person, besides birth and death.
_ONCE_PER_PERSON = (EventType.BURIAL, EventType.CREMATION)

# Where a person lived. A census gives this as "1950" in one file and as the
# day the census taker called, "12 Apr 1950", in another.
_HOME_TYPES = (EventType.RESIDENCE, EventType.CENSUS)

EventPair = tuple[EventHandle | None, EventHandle | None]


def _folded(text: Any) -> str:
    """Return text with its spaces collapsed and case folded."""
    return " ".join(str(text or "").split()).casefold()


def _type_name(event: Any) -> str:
    """Return the untranslated name of an event's type."""
    event_type = event.get_type()
    return event_type.xml_str() if hasattr(event_type, "xml_str") else str(event_type)


def event_type_key(event: Any) -> str:
    """
    Return the name of an event's type in the form names of one type share:
    "Military", "MilitaryService" and "Military Service" are the same.
    """
    # The untranslated name, so that both sides read alike in any language.
    name = "".join(_type_name(event).split()).casefold()
    return _SAME_TYPES.get(name, name)


def event_kind(event: Any) -> str:
    """
    Return what an event is about: "birth" or "death", alternate ones
    included, else the key of its type.
    """
    event_type = event.get_type()
    if event_type == EventType.BIRTH:
        return "birth"
    if event_type == EventType.DEATH:
        return "death"
    alternate = _ALTERNATE_RE.match(_folded(event_type))
    return alternate.group(1) if alternate else event_type_key(event)


def event_order_key(event: Any) -> tuple[int, str, bool]:
    """
    Return the key that lists events by type: birth, alternate birth,
    death, alternate death, then the other types by name, each followed
    by its alternate.
    """
    alternate = _ANY_ALTERNATE_RE.match(_folded(_type_name(event)))
    if alternate:
        name = "".join(alternate.group(1).split())
        name = _SAME_TYPES.get(name, name)
    else:
        name = event_type_key(event)
    rank = _FIRST_TYPES.index(name) if name in _FIRST_TYPES else len(_FIRST_TYPES)
    return rank, name, alternate is not None


def person_event_handles(db: Any, person: Any) -> list[EventHandle]:
    """Return a person's events, without markers and empty events."""
    handles = []
    for ref in person.get_event_ref_list():
        event = safe_get_event(db, ref.ref)
        if event is None or str(event.get_type()) in _MARKER_TYPES:
            continue
        if not is_empty_event(event, db):
            handles.append(ref.ref)
    return handles


def event_match_key(db: Any, handle: EventHandle) -> tuple[Any, ...]:
    """Return the key two events share when they read the same."""
    event = safe_get_event(db, handle)
    if event is None:
        return (0, 0, 0, 0, "", "")
    date = event.get_date_object()
    place = safe_get_place(db, event.get_place_handle())
    # Include actual date components in the identity key. Using only
    # sort_value can pair a blank date with a year-only date, which is
    # unsafe for repeated Residence events at the same place.
    return (
        date.get_year(),
        date.get_month(),
        date.get_day(),
        date.get_modifier(),
        _folded(place.get_name().get_value()) if place is not None else "",
        _folded(event.get_description()),
    )


def _date_parts(date: Any) -> tuple[Any, ...]:
    """Return what makes two dates the same day, month, year or span."""
    parts: tuple[Any, ...] = (
        date.get_modifier(),
        date.get_calendar(),
        date.get_year(),
        date.get_month(),
        date.get_day(),
    )
    if date.is_compound():
        parts += tuple(date.get_stop_date())
    return parts


def same_known_date(first: Any, second: Any) -> bool:
    """Return True when two dates are equal and give at least a year."""
    return bool(first.get_year()) and _date_parts(first) == _date_parts(second)


def date_covers(tree_date: Any, incoming_date: Any) -> bool:
    """
    Return True when the tree's date says all the incoming one says: the
    same date, or a fuller one ("29 Oct 1888" covers "Oct 1888").
    """
    if incoming_date is None or incoming_date.is_empty():
        return True
    if tree_date is None or tree_date.is_empty():
        return False
    # An estimated or calculated date does not cover a plain one.
    if tree_date.get_quality() not in (
        Date.QUAL_NONE,
        incoming_date.get_quality(),
    ):
        return False
    if same_known_date(tree_date, incoming_date):
        return True
    if (
        tree_date.get_modifier() != Date.MOD_NONE
        or incoming_date.get_modifier() != Date.MOD_NONE
        or tree_date.get_calendar() != incoming_date.get_calendar()
        or not incoming_date.get_year()
    ):
        return False
    return (
        tree_date.get_year() == incoming_date.get_year()
        and incoming_date.get_month() in (0, tree_date.get_month())
        and incoming_date.get_day() in (0, tree_date.get_day())
    )


def event_covers(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> bool:
    """
    Return True when the tree's event has the incoming event's date, place
    and description, or more detailed ones.

    A person is born and dies once, so the place of a birth or death may be
    written more loosely: "Clark County, Ohio" has all of "Clark, Ohio",
    which for other events could be a town of that name.
    """
    covers = place_holds if event_kind(s_event) in ("birth", "death") else place_covers
    description = _folded(s_event.get_description())
    return (
        event_kind(tree_event) == event_kind(s_event)
        and description in ("", _folded(tree_event.get_description()))
        and date_covers(tree_event.get_date_object(), s_event.get_date_object())
        and covers(
            safe_get_place(tree_db, tree_event.get_place_handle()),
            safe_get_place(s_db, s_event.get_place_handle()),
            tree_db,
            s_db,
        )
    )


def _note_texts(db: Any, obj: Any) -> set[str]:
    """Return the text of each note of an object."""
    return {
        _folded(read_record(db, handle, "get_note_from_handle").get())
        for handle in obj.get_note_list()
    }


def event_has_new_records(
    tree_db: Any, tree_event: Any, s_db: Any, s_event: Any
) -> bool:
    """
    Return True when the incoming event carries a citation, note or picture
    the tree's event does not have. In doubt, the answer is True.
    """
    try:
        if new_citations(tree_db, tree_event, s_db, s_event):
            return True
        if _note_texts(s_db, s_event) - _note_texts(tree_db, tree_event):
            return True
        tree_media = [
            read_record(tree_db, ref.ref, "get_media_from_handle")
            for ref in tree_event.get_media_list()
        ]
        return any(
            not any(
                same_media(
                    read_record(s_db, ref.ref, "get_media_from_handle"),
                    s_db,
                    media,
                    tree_db,
                )
                for media in tree_media
            )
            for ref in s_event.get_media_list()
        )
    except Exception:
        LOG.debug("Could not compare the records of two events", exc_info=True)
        return True


def _pictures(db: Any, obj: Any, cited_only: bool, own_only: bool) -> list[Any]:
    """Return the media of an object and of its citations."""
    owners = [] if cited_only else [obj]
    if not own_only:
        owners += [
            read_record(db, h, "get_citation_from_handle")
            for h in obj.get_citation_list()
        ]
    return [
        read_record(db, ref.ref, "get_media_from_handle")
        for owner in owners
        for ref in owner.get_media_list()
    ]


# A page, sheet, image or certificate with its own number. "Certificate Number
# Range" and "Reel" cover the records of many people, so they are left out.
_ONE_PAGE = re.compile(
    r"\b(?:page|pg|sheet|folio|image|frame|line|entry|"
    r"certificate (?:no|number)|memorial id)\b[\s:.#]*[a-z]{0,2}\d",
    re.IGNORECASE,
)


def names_one_page(page: str) -> bool:
    """
    Return True when a citation's page points at one page or record, not
    just at a film or a range of certificates.
    """
    return bool(_ONE_PAGE.search(page or ""))


def has_new_pictures(
    tree_db: Any,
    tree_obj: Any,
    s_db: Any,
    s_obj: Any,
    cited_only: bool = False,
    own_only: bool = False,
) -> bool:
    """
    Return True when the incoming object or one of its citations has a
    picture that the tree's object and its citations lack.

    :param cited_only: Leave out the objects' own pictures (names have none,
                       and a person's are compared on their own).
    :param own_only: Leave out their citations' (a citation has none).
    """
    if tree_obj is None or s_obj is None:
        return False
    try:
        pictures = _pictures(s_db, s_obj, cited_only, own_only)
        if not pictures:
            return False
        tree_pictures = _pictures(tree_db, tree_obj, cited_only, own_only)
        return any(
            not any(same_media(new, s_db, old, tree_db) for old in tree_pictures)
            for new in pictures
        )
    except Exception:
        LOG.debug("Could not compare the pictures of two objects", exc_info=True)
        return False


def adds_nothing(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> bool:
    """Return True when merging the incoming event would change nothing."""
    return event_covers(tree_db, tree_event, s_db, s_event) and not (
        event_has_new_records(tree_db, tree_event, s_db, s_event)
        or has_new_pictures(tree_db, tree_event, s_db, s_event)
    )


def _pair_rank(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> int:
    """
    Return how well two events that read differently go together:

    - 4 when the tree's has it all;
    - 3 when the incoming one adds detail, at the same place;
    - 2 when it adds detail, the place included;
    - 1 when each has a detail the other lacks, such as the ward on one
      side and the marital status on the other;
    - 0 when they are not known to be the same event.

    The dates must be equal, since a person can have several residences in
    one year; only a birth or death may be covered by a fuller date, and a
    burial may lack one on either side. Two other events without a date must
    cite the same record instead.
    """
    if event_kind(tree_event) != event_kind(s_event):
        return 0
    tree_date = tree_event.get_date_object()
    s_date = s_event.get_date_object()
    same_date = same_known_date(tree_date, s_date) or (
        tree_date.is_empty()
        and s_date.is_empty()
        and share_a_record(tree_db, tree_event, s_db, s_event)
    )
    if s_event.get_type() in _ONCE_PER_PERSON:
        same_date = _dates_fit(tree_date, s_date)
    if same_date or (
        event_kind(s_event) in ("birth", "death") and not s_date.is_empty()
    ):
        if event_covers(tree_db, tree_event, s_db, s_event):
            return 4
    if not same_date:
        return 0
    tree_place = safe_get_place(tree_db, tree_event.get_place_handle())
    s_place = safe_get_place(s_db, s_event.get_place_handle())
    if event_covers(s_db, s_event, tree_db, tree_event):
        return 3 if place_covers(tree_place, s_place, tree_db, s_db) else 2
    tree_text = _folded(tree_event.get_description())
    s_text = _folded(s_event.get_description())
    if (not tree_text or not s_text or tree_text == s_text) and places_agree(
        tree_place, s_place, tree_db, s_db
    ):
        return 1
    return 0


def _same_home(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> bool:
    """
    Return True when two residences can be one whose date is less exact on
    one side: "1950" and "12 Apr 1950", in the same town.

    A person can have several homes in a year, so this only holds for two
    that have no other candidate; see pair_events.
    """
    tree_date = tree_event.get_date_object()
    s_date = s_event.get_date_object()
    texts = {_folded(event.get_description()) for event in (tree_event, s_event)}
    return (
        s_event.get_type() in _HOME_TYPES
        and event_kind(tree_event) == event_kind(s_event)
        and not tree_date.is_empty()
        and not s_date.is_empty()
        and (date_covers(tree_date, s_date) or date_covers(s_date, tree_date))
        and len(texts - {""}) < 2
        and places_agree(
            safe_get_place(tree_db, tree_event.get_place_handle()),
            safe_get_place(s_db, s_event.get_place_handle()),
            tree_db,
            s_db,
        )
    )


def pair_events(
    s_db: Any,
    s_handles: list[EventHandle],
    tree_db: Any,
    tree_handles: list[EventHandle],
) -> list[EventPair]:
    """
    Pair incoming events with the tree's, each event used once.

    Events that read the same pair first, then those where one side has
    the other's details and more, then those where each side has some of
    the details (see _pair_rank). Last come residences dated less exactly on
    one side, if only those two can be the same (see _same_home).

    Returns (incoming, tree) handles, None for a missing side, by event type
    (see event_order_key) and then by date, place and description; a pair
    stands where its incoming event sorts.
    """

    def grouped(
        db: Any, handles: list[EventHandle]
    ) -> dict[tuple[Any, ...], list[EventHandle]]:
        """
        Return the events by type and match key, those of one spelling of
        the type name together.
        """
        groups: dict[tuple[Any, ...], list[EventHandle]] = {}
        for handle in handles:
            event = safe_get_event(db, handle)
            if event is not None:
                key = (event_type_key(event), event_match_key(db, handle))
                groups.setdefault(key, []).append(handle)
        for items in groups.values():
            items.sort(
                key=lambda item: str(
                    read_record(db, item, "get_event_from_handle").get_type()
                )
            )
        return groups

    s_groups = grouped(s_db, s_handles)
    tree_groups = grouped(tree_db, tree_handles)
    rows: list[EventPair] = []
    for key in sorted(set(s_groups) | set(tree_groups)):
        s_items = s_groups.get(key, [])
        tree_items = tree_groups.get(key, [])
        for index in range(max(len(s_items), len(tree_items))):
            rows.append(
                (
                    s_items[index] if index < len(s_items) else None,
                    tree_items[index] if index < len(tree_items) else None,
                )
            )

    unpaired = [tree for s_handle, tree in rows if s_handle is None and tree]
    found: dict[EventHandle, EventHandle] = {}
    for wanted in (4, 3, 2, 1):
        for s_handle, tree_handle in rows:
            if s_handle is None or tree_handle is not None or s_handle in found:
                continue
            s_event = safe_get_event(s_db, s_handle)
            for candidate in unpaired:
                tree_event = safe_get_event(tree_db, candidate)
                if _pair_rank(tree_db, tree_event, s_db, s_event) == wanted:
                    found[s_handle] = candidate
                    unpaired.remove(candidate)
                    break

    homes = [
        (s_handle, candidate)
        for s_handle, tree_handle in rows
        if s_handle is not None and tree_handle is None and s_handle not in found
        for candidate in unpaired
        if _same_home(
            tree_db,
            safe_get_event(tree_db, candidate),
            s_db,
            safe_get_event(s_db, s_handle),
        )
    ]
    for s_handle, candidate in homes:
        if sum(s_handle == s or candidate == tree for s, tree in homes) == 1:
            found[s_handle] = candidate

    taken = set(found.values())
    pairs: list[EventPair] = [
        (s_handle, found.get(s_handle, tree) if s_handle else tree)
        for s_handle, tree in rows
        if s_handle is not None or tree not in taken
    ]

    def order(pair: EventPair) -> tuple[int, str, bool]:
        """Return the order key of the event a pair is listed under."""
        s_handle, tree_handle = pair
        if s_handle is not None:
            return event_order_key(safe_get_event(s_db, s_handle))
        return event_order_key(safe_get_event(tree_db, tree_handle))

    # Only the finished list is put in this order, so that it has no say in
    # which events pair. The sort keeps the order within a type.
    return sorted(pairs, key=order)


def event_signature(db: Any, handle: EventHandle) -> tuple[str, int, str] | None:
    """Return what makes two events the same event: type, date and text."""
    event = safe_get_event(db, handle)
    if event is None:
        return None
    return (
        str(event.get_type()),
        event.get_date_object().get_sort_value(),
        (event.get_description() or "").strip(),
    )


def _dates_fit(first: Any, second: Any) -> bool:
    """
    Return True when two dates can be the same day, one of them perhaps
    less exact: "May 1969" and "24 May 1969", or "about 1969" and "1969".
    """
    if first.is_empty() or second.is_empty() or same_known_date(first, second):
        return True
    for date in (first, second):
        if (
            date.get_modifier() not in (Date.MOD_NONE, Date.MOD_ABOUT)
            or not date.get_year()
        ):
            return False
    return (
        first.get_calendar() == second.get_calendar()
        and first.get_year() == second.get_year()
        and (
            not (first.get_month() and second.get_month())
            or first.get_month() == second.get_month()
        )
        and (
            not (first.get_day() and second.get_day())
            or first.get_day() == second.get_day()
        )
    )


# An estimated year can be this far from the real one and still agree with it.
_ESTIMATE_LEEWAY = 1


def _year_span(date: Any) -> tuple[float, float]:
    """Return the first and last year a date allows for."""
    year = date.get_year()
    modifier = date.get_modifier()
    if modifier in (Date.MOD_BEFORE, Date.MOD_TO):
        return float("-inf"), year
    if modifier in (Date.MOD_AFTER, Date.MOD_FROM):
        return year, float("inf")
    last = date.get_stop_year() if date.is_compound() else year
    if modifier == Date.MOD_ABOUT or date.get_quality() != Date.QUAL_NONE:
        return year - _ESTIMATE_LEEWAY, last + _ESTIMATE_LEEWAY
    return year, last


def dates_conflict(tree_date: Any, s_date: Any) -> bool:
    """
    Return True when merging two dates into one would lose what the tree's
    says: they contradict each other, or they differ and neither is the more
    exact ("about 1850" and "before 1851").

    An incoming date without a year, such as a text, is no conflict: the
    tree's then stays.
    """
    if tree_date.is_empty() or s_date.is_empty() or not s_date.get_year():
        return False
    if not tree_date.get_year():
        return True  # a text the incoming date would replace
    if tree_date.get_calendar() != s_date.get_calendar():
        tree_date, s_date = tree_date.to_calendar("gregorian"), s_date.to_calendar(
            "gregorian"
        )
    if _date_parts(tree_date) == _date_parts(s_date):
        return False
    if all(
        date.get_modifier() == Date.MOD_NONE and date.get_quality() == Date.QUAL_NONE
        for date in (tree_date, s_date)
    ):
        return not _dates_fit(tree_date, s_date)
    tree_first, tree_last = _year_span(tree_date)
    s_first, s_last = _year_span(s_date)
    if tree_first > s_last or s_first > tree_last:
        return True
    return compare_date_specificity(s_date, tree_date) == 0


def events_conflict(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> bool:
    """
    Return True when a birth or death of the incoming person and the tree's
    disagree on the date or the place, so that they have to be kept apart.
    """
    return dates_conflict(
        tree_event.get_date_object(), s_event.get_date_object()
    ) or not _places_fit(tree_db, tree_event, s_db, s_event)


def _places_fit(tree_db: Any, tree_event: Any, s_db: Any, s_event: Any) -> bool:
    """Return True when two events' places can be the same place."""
    tree_place = safe_get_place(tree_db, tree_event.get_place_handle())
    s_place = safe_get_place(s_db, s_event.get_place_handle())
    return (
        tree_place is None
        or s_place is None
        or place_holds(tree_place, s_place, tree_db, s_db)
        or place_holds(s_place, tree_place, s_db, tree_db)
        or places_agree(tree_place, s_place, tree_db, s_db)
    )


def pair_family_events(
    s_db: Any,
    s_handles: list[EventHandle],
    tree_db: Any,
    tree_handles: list[EventHandle],
) -> tuple[dict[EventHandle, EventHandle], dict[EventHandle, EventHandle]]:
    """
    Find the incoming family events that are one the family already has.

    Returns two dictionaries by incoming event: the tree's event it is, and
    for the others the first incoming event it is, which may be itself. So
    a file that has one marriage twice brings it once.

    Events of the same type, date and description are the same. What a
    couple does once, such as marrying, is also the same as an event whose
    date, place and description do not contradict it, nor those of any
    other event already taken for that one. Its date may contradict the
    tree's when both cite the same page: one record is one marriage.
    """

    def undated(db: Any, handle: EventHandle) -> bool:
        """Return True when the event has no date."""
        return bool(
            read_record(db, handle, "get_event_from_handle")
            .get_date_object()
            .is_empty()
        )

    def detail(handle: EventHandle) -> float:
        """Return how exact an incoming event's date is."""
        date = read_record(s_db, handle, "get_event_from_handle").get_date_object()
        return date_specificity_score(date)

    def fits(s_handle: EventHandle, db: Any, handle: EventHandle) -> bool:
        """Return True when an incoming event can be this other one."""
        s_event = read_record(s_db, s_handle, "get_event_from_handle")
        other = read_record(db, handle, "get_event_from_handle")
        texts = {_folded(event.get_description()) for event in (s_event, other)}
        return (
            s_event.get_type() in _ONCE_PER_COUPLE
            and event_kind(s_event) == event_kind(other)
            and len(texts - {""}) < 2
            and (
                _dates_fit(s_event.get_date_object(), other.get_date_object())
                # One of the two dates is then a mistake: the tree's stays.
                or (db is tree_db and share_a_record(db, other, s_db, s_event))
            )
            and _places_fit(db, other, s_db, s_event)
        )

    # Each group is one event: where it was first found, then the same again.
    # Dated events of the tree come first, so that they are preferred.
    groups: list[list[tuple[Any, EventHandle]]] = [
        [(tree_db, handle)]
        for handle in sorted(
            (h for h in tree_handles if safe_get_event(tree_db, h) is not None),
            key=lambda handle: undated(tree_db, handle),
        )
    ]

    def same_as(s_handle: EventHandle) -> list[tuple[Any, EventHandle]] | None:
        """Return the group with an event that reads like this one."""
        signature = event_signature(s_db, s_handle)
        for group in groups:
            if any(event_signature(db, other) == signature for db, other in group):
                return group
        return None

    incoming = [h for h in s_handles if safe_get_event(s_db, h) is not None]
    waiting: list[EventHandle] = []
    for s_handle in incoming:
        group = same_as(s_handle)
        if group is None:
            waiting.append(s_handle)
        else:
            group.append((s_db, s_handle))
    # The most exact dates choose first; one without a date takes what is left.
    for s_handle in sorted(waiting, key=detail, reverse=True):
        group = same_as(s_handle) or next(
            (
                group
                for group in groups
                if all(fits(s_handle, db, other) for db, other in group)
            ),
            None,
        )
        if group is None:
            groups.append([(s_db, s_handle)])
        else:
            group.append((s_db, s_handle))

    pairs: dict[EventHandle, EventHandle] = {}
    first: dict[EventHandle, EventHandle] = {}
    for group in groups:
        (db, leader), members = group[0], group
        for member_db, handle in members:
            if db is tree_db and member_db is s_db:
                pairs[handle] = leader
            elif db is s_db:
                first[handle] = leader
    return pairs, first


def event_additions(
    tree_db: Any, tree_event: Any, s_db: Any, s_event: Any
) -> tuple[bool, bool]:
    """
    Return what merging the incoming event into the tree's would add:
    whether a fuller date, place or description, and whether new sources,
    notes or pictures. Dates or places that contradict each other add
    neither, as the tree's event is then left alone.
    """
    tree_date = tree_event.get_date_object()
    s_date = s_event.get_date_object()
    if not _dates_fit(tree_date, s_date) or not _places_fit(
        tree_db, tree_event, s_db, s_event
    ):
        return False, False
    tree_place = safe_get_place(tree_db, tree_event.get_place_handle())
    s_place = safe_get_place(s_db, s_event.get_place_handle())
    details = (
        (not s_date.is_empty() and compare_date_specificity(s_date, tree_date) > 0)
        or (
            s_place is not None
            and (
                tree_place is None
                or (
                    not place_covers(tree_place, s_place, tree_db, s_db)
                    and place_covers(s_place, tree_place, s_db, tree_db)
                    and compare_place_specificity(s_place, tree_place, s_db, tree_db)
                    >= 0
                )
            )
        )
        or bool(
            _folded(s_event.get_description())
            and not _folded(tree_event.get_description())
        )
    )
    return details, (
        event_has_new_records(tree_db, tree_event, s_db, s_event)
        or has_new_pictures(tree_db, tree_event, s_db, s_event)
    )
