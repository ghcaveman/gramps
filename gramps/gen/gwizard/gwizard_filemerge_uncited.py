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
Facts with no citation at all, for the GWizard Multi-Archive Citation Scan.

The scan lists citations; an event nobody has cited has none to list. Here
each such fact becomes an UncitedItem, a CitationItem without a citation, so
the scan's filters, routing, searches, saved results and judging work on it
unchanged. Listed are:

* events with no citation (on the event, or on a person's or family's
  reference to it);
* other names, attributes, addresses and associations with none;
* families and people with none who have no event either (otherwise their
  events are what needs one).

Markers that programs write as events or attributes (_FSLINK, _UID, ...)
are not facts and are left out, as in the GWizard Citation Fix report
(gwizardcitationreport.py in gwizard_citationfix); keep the two in step.
Places and media are not listed: archives are searched by person.

An uncited fact is settled by adding a citation to it (``add_citation``).
``suggestions`` offers the citations the fact's people already have
elsewhere (a death certificate cited on the death, say, for an uncited
birth), judged by what their source and page say. Nothing is ever added
without being asked for.

No GTK; everything here reads the database, so main thread only.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, cast

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    PART_CITATION,
    CitationItem,
    Issue,
    is_tree_source_title,
    person_places,
)
from gramps.gen.gwizard.gwizard_filemerge_citeids import (
    TYPE_CEMETERY,
    TYPE_CENSUS,
    TYPE_CHURCH,
    TYPE_DIRECTORY,
    TYPE_IMMIGRATION,
    TYPE_LAND,
    TYPE_MILITARY,
    TYPE_TREE,
    TYPE_VITAL,
    citation_record_type,
    record_type,
    text_date,
)
from gramps.gen.types import (
    AnyHandle,
    CitationGrampsID,
    CitationHandle,
    EventHandle,
    FamilyHandle,
    PersonHandle,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

NO_CITATION = "no_citation"

# What an uncited item is about. The last four belong to a person.
KIND_EVENT = "event"
KIND_FAMILY = "family"
KIND_PERSON = "person"
KIND_NAME = "name"
KIND_ATTRIBUTE = "attribute"
KIND_ADDRESS = "address"
KIND_ASSOCIATION = "association"
PERSON_PARTS = (KIND_NAME, KIND_ATTRIBUTE, KIND_ADDRESS, KIND_ASSOCIATION)

_PREFIX = "uncited"

# Events that are markers written by a program, not facts about a life.
INTERNAL_EVENT_TYPES = {
    "_PPEXCLUDE",
    "_PREF",
    "_FSLINK",
    "_STAT",
    "_UID",
    "_FSFTID",
    "_AMTID",
}

# Work points: high enough to be searched by default (DEFAULT_MIN_WORK),
# except for facts about someone who may be living, or about nobody.
_VITAL_WORK = 45
_EVENT_WORK = {
    "Birth": _VITAL_WORK,
    "Death": _VITAL_WORK,
    "Marriage": _VITAL_WORK,
    "Burial": 35,
    "Baptism": 35,
    "Christening": 35,
    "Divorce": 35,
    "Adopted": 35,
}
_OTHER_EVENT_WORK = 30
_OTHER_WORK = 25
_LOW_WORK = 10

# Event type (in English) -> the kind of record that shows it. Other types
# go by their name (a custom "Military Draft Registration").
_EVENT_RECORDS = {
    "Birth": TYPE_VITAL,
    "Death": TYPE_VITAL,
    "Stillbirth": TYPE_VITAL,
    "Cause Of Death": TYPE_VITAL,
    "Marriage": TYPE_VITAL,
    "Alternate Marriage": TYPE_VITAL,
    "Marriage License": TYPE_VITAL,
    "Marriage Contract": TYPE_VITAL,
    "Marriage Banns": TYPE_VITAL,
    "Marriage Settlement": TYPE_VITAL,
    "Engagement": TYPE_VITAL,
    "Divorce": TYPE_VITAL,
    "Divorce Filing": TYPE_VITAL,
    "Annulment": TYPE_VITAL,
    "Adopted": TYPE_VITAL,
    "Baptism": TYPE_CHURCH,
    "Christening": TYPE_CHURCH,
    "Adult Christening": TYPE_CHURCH,
    "Confirmation": TYPE_CHURCH,
    "First Communion": TYPE_CHURCH,
    "Blessing": TYPE_CHURCH,
    "Bar Mitzvah": TYPE_CHURCH,
    "Bas Mitzvah": TYPE_CHURCH,
    "Ordination": TYPE_CHURCH,
    "Religion": TYPE_CHURCH,
    "Burial": TYPE_CEMETERY,
    "Cremation": TYPE_CEMETERY,
    "Census": TYPE_CENSUS,
    "Residence": TYPE_CENSUS,
    "Occupation": TYPE_CENSUS,
    "Immigration": TYPE_IMMIGRATION,
    "Emigration": TYPE_IMMIGRATION,
    "Naturalization": TYPE_IMMIGRATION,
    "Military Service": TYPE_MILITARY,
    "Probate": TYPE_LAND,
    "Will": TYPE_LAND,
    "Property": TYPE_LAND,
    "Education": TYPE_DIRECTORY,
    "Graduation": TYPE_DIRECTORY,
    "Degree": TYPE_DIRECTORY,
    "Elected": TYPE_DIRECTORY,
}

# Record sources worth a look for an event besides those its record type is
# routed to: newspapers carried deaths, funerals and weddings.
_EXTRA_SOURCES = {
    "Death": frozenset({"loc"}),
    "Burial": frozenset({"loc"}),
    "Marriage": frozenset({"loc"}),
}

# Words, in a citation's source title or page, of a record made for an event
# (English, Italian and German).
_OWN_WORDS = {
    "Birth": r"births?|born|nascit[ae]|nati|geburt\w*",
    "Baptism": r"baptism\w*|baptized|christening\w*|battesim[io]|tauf\w*",
    "Christening": r"baptism\w*|baptized|christening\w*|battesim[io]|tauf\w*",
    "Death": r"deaths?|died|obituar(?:y|ies)|mort[ei]|sterbe\w*|\btod\w*",
    "Burial": r"burials?|buried|cemeter(?:y|ies)|graves?|find ?a ?grave|"
    r"billiongraves|funerals?|interments?|sepoltur[ae]",
    "Cremation": r"cremat\w+|funerals?",
    "Marriage": r"marriages?|married|weddings?|matrimoni[oa]?|heirat\w*|trauung\w*",
    "Divorce": r"divorces?|divorced",
    "Census": r"census(?:es)?",
    "Residence": r"census(?:es)?|director(?:y|ies)|residences?|draft|voters?",
    "Naturalization": r"naturali[sz]\w*|citizenship|declaration of intention",
    "Immigration": r"passengers?|immigra\w*|arrivals?|manifests?|ellis island",
    "Emigration": r"passengers?|emigra\w*|departures?",
    "Military Service": r"military|army|navy|draft|enlistment|veterans?|muster",
    "Probate": r"probate|wills?|estates?",
    "Will": r"probate|wills?|estates?",
    "Adopted": r"adopt\w*",
}
# Words of records made for something else that usually state the event too.
_ALSO_WORDS = {
    "Birth": r"baptism\w*|christening\w*|deaths?|obituar(?:y|ies)|draft|"
    r"social security|naturali[sz]\w*|passports?|graves?|cemeter(?:y|ies)|"
    r"find ?a ?grave|census(?:es)?|marriages?",
    "Baptism": r"births?|church|parish",
    "Christening": r"births?|church|parish",
    "Death": r"burials?|graves?|cemeter(?:y|ies)|find ?a ?grave|funerals?|"
    r"probate|social security|pensions?",
    "Burial": r"deaths?|obituar(?:y|ies)",
    "Marriage": r"church|parish|licen[cs]es?|obituar(?:y|ies)",
    "Residence": r"deaths?|obituar(?:y|ies)|naturali[sz]\w*",
}

# How well a citation already in the tree fits an uncited fact.
SCORE_OWN = 90.0
SCORE_ALSO = 60.0
SCORE_SAME_KIND = 50.0
SCORE_UNKNOWN = 30.0
SCORE_TREE = 20.0
# A record from before the event cannot show it.
_TOO_EARLY_FACTOR = 0.2
# Years a yearly record (a census, a directory) may be from its event.
_YEARLY_SLACK = 1
_YEARLY = ("Census", "Residence")
_OTHER_YEAR_FACTOR = 0.5
# Suggestions at least this good count as likely.
LIKELY_SUGGESTION = 60.0
MAX_SUGGESTIONS = 10


# ------------------------------------------------------------
#
# Suggestion
#
# ------------------------------------------------------------
@dataclass
class Suggestion:
    """A citation already in the tree that may support an uncited fact."""

    handle: CitationHandle
    gramps_id: CitationGrampsID
    title: str
    page: str
    score: float
    reason: str = ""

    def label(self) -> str:
        """Return a menu label: the citation, and why it may fit."""
        text = f"{self.gramps_id}: {self.title}"
        if self.page:
            text += f", {self.page}"
        if len(text) > 110:
            text = text[:107] + "..."
        return f"{text}  ({self.score:.0f}% – {self.reason})"


# ------------------------------------------------------------
#
# UncitedItem
#
# ------------------------------------------------------------
@dataclass
class UncitedItem(CitationItem):
    """
    A fact with no citation, shaped as the scan's CitationItem. ``handle``
    is a key made by item_key, not a citation's handle.
    """

    kind: str = KIND_EVENT
    # The object that holds the fact: an event, a family or a person.
    target: str = ""
    # Which of a person's names, attributes, ... it is, and its text, to
    # tell whether it is still the same one.
    index: int = 0
    text: str = ""
    # What to show: "Birth", "Other name", ...
    what: str = ""
    # The event's type in English, for the tables above ('' for others).
    event_type: str = ""
    living: bool = False
    suggestions: list[Suggestion] = field(default_factory=list)

    @property
    def uncited(self) -> bool:
        """There is no citation."""
        return True

    @property
    def event_handles(self) -> list[EventHandle]:
        """The event a search takes its date and place from."""
        return [EventHandle(self.target)] if self.kind == KIND_EVENT else []

    @property
    def extra_sources(self) -> frozenset[str]:
        """Record sources worth a look whatever the record type says."""
        return _EXTRA_SOURCES.get(self.event_type, frozenset())

    def fact_text(self) -> str:
        """Return the fact in words: "Birth: 1850, Boston"."""
        return f"{self.what}: {self.text}" if self.text else self.what

    def best_suggestion(self) -> Suggestion | None:
        """Return the best citation already in the tree, if any is likely."""
        if self.suggestions and self.suggestions[0].score >= LIKELY_SUGGESTION:
            return self.suggestions[0]
        return None


def item_key(kind: str, target: str, index: int = 0) -> CitationHandle:
    """Return the key an uncited fact is listed (and its results saved) by."""
    return CitationHandle(f"{_PREFIX}:{kind}:{target}:{index}")


def is_uncited_key(handle: str) -> bool:
    """Whether a row's handle is the key of an uncited fact."""
    return str(handle).startswith(_PREFIX + ":")


def _split_key(key: str) -> tuple[str, str, int]:
    """Return (kind, target, index) of an item key."""
    _prefix, kind, target, index = str(key).split(":", 3)
    return kind, target, int(index)


# ------------------------------------------------------------
#
# Reading the Family Tree
#
# ------------------------------------------------------------
def _get(db: Any, kind: str, handle: AnyHandle) -> Any:
    """Return an event, family or person, or None when it is gone."""
    has = {
        KIND_EVENT: (db.has_event_handle, db.get_event_from_handle),
        KIND_FAMILY: (db.has_family_handle, db.get_family_from_handle),
    }.get(kind, (db.has_person_handle, db.get_person_from_handle))
    return has[1](handle) if handle and has[0](handle) else None


def _parts(person: Any, kind: str) -> list[Any]:
    """Return a person's other names, attributes, addresses or associations."""
    parts: dict[str, Any] = {
        KIND_NAME: person.get_alternate_names,
        KIND_ATTRIBUTE: person.get_attribute_list,
        KIND_ADDRESS: person.get_address_list,
        KIND_ASSOCIATION: person.get_person_ref_list,
    }
    return list(parts[kind]())


def _part_text(db: Any, kind: str, part: Any) -> str:
    """Return a name, attribute, address or association as text."""
    if kind == KIND_NAME:
        return str(name_displayer.display_name(part) or "").strip()
    if kind == KIND_ATTRIBUTE:
        return f"{part.get_type()}: {part.get_value()}"
    if kind == KIND_ADDRESS:
        return ", ".join(str(line) for line in part.get_text_data_list() if line)
    other = _get(db, KIND_PERSON, part.ref)
    name = name_displayer.display(other) if other is not None else ""
    return f"{part.get_relation()}: {name}"


def _is_fact(kind: str, part: Any) -> bool:
    """Whether a part of a person is a fact, not a program's marker."""
    return kind != KIND_ATTRIBUTE or not str(part.get_type()).startswith("_")


def _event_type(event: Any) -> str:
    """Return an event's type in English, whatever the language."""
    return str(event.get_type().xml_str() or "")


def _is_event_fact(event: Any) -> bool:
    """Whether an event is a fact, not a program's marker."""
    kind = _event_type(event)
    return bool(kind) and kind not in INTERNAL_EVENT_TYPES


def _event_owners(
    db: Any, handle: EventHandle
) -> tuple[list[PersonHandle], list[FamilyHandle], bool]:
    """
    Return the people and families an event belongs to (not its witnesses
    and other guests, unless it has nobody else), and whether a reference to
    it has a citation.
    """
    people: list[PersonHandle] = []
    guests: list[PersonHandle] = []
    families: list[FamilyHandle] = []
    cited = False
    for owner_class, owner_handle in db.find_backlink_handles(
        handle, include_classes=["Person", "Family"]
    ):
        family = owner_class == "Family"
        owner = _get(db, KIND_FAMILY if family else KIND_PERSON, owner_handle)
        if owner is None:
            continue
        for ref in owner.get_event_ref_list():
            if ref.ref != handle:
                continue
            cited = cited or bool(ref.get_citation_list())
            if family:
                families.append(owner_handle)
            elif ref.get_role().is_primary():
                people.append(owner_handle)
            else:
                guests.append(owner_handle)
    return people or ([] if families else guests), families, cited


def _parents(db: Any, families: Iterable[FamilyHandle]) -> list[PersonHandle]:
    """Return the parents of families."""
    found: list[PersonHandle] = []
    for handle in families:
        family = _get(db, KIND_FAMILY, handle)
        if family is not None:
            found.extend(
                h for h in (family.get_father_handle(), family.get_mother_handle()) if h
            )
    return found


# ------------------------------------------------------------
#
# UncitedReader
#
# ------------------------------------------------------------
class UncitedReader:
    """
    Reads uncited facts, remembering each person's citations and whether
    they may be living while it does. Use one for a pass over the tree, and
    a new one after anything changed.
    """

    def __init__(self, db: Any) -> None:
        """Read from this Family Tree."""
        self.db = db
        self._living: dict[str, bool] = {}
        self._cited: dict[str, list[CitationHandle]] = {}
        self._places: dict[PersonHandle, list[str]] = {}
        self._citations: dict[str, tuple[str, str, str, int | None, str] | None] = {}

    # -- finding -------------------------------------------------------
    def keys(self) -> Iterator[CitationHandle]:
        """Yield the key of every fact that might be uncited."""
        for handle in self.db.iter_event_handles():
            yield item_key(KIND_EVENT, handle)
        for handle in self.db.iter_family_handles():
            yield item_key(KIND_FAMILY, handle)
        for handle in self.db.iter_person_handles():
            yield from self.person_keys(handle)

    def person_keys(self, handle: PersonHandle) -> Iterator[CitationHandle]:
        """Yield the keys of a person and their names, attributes, ..."""
        person = _get(self.db, KIND_PERSON, handle)
        if person is None:
            return
        yield item_key(KIND_PERSON, handle)
        for kind in PERSON_PARTS:
            for index in range(len(_parts(person, kind))):
                yield item_key(kind, handle, index)

    def build(self) -> list[UncitedItem]:
        """Return every uncited fact, most work first."""
        items = [item for item in map(self.read, self.keys()) if item is not None]
        items.sort(key=CitationItem.sort_key)
        return items

    def read(self, key: CitationHandle) -> UncitedItem | None:
        """Return an uncited fact, or None when it is cited, gone or no fact."""
        kind, target, index = _split_key(key)
        obj = _get(self.db, kind, cast(AnyHandle, target))
        if obj is None:
            return None
        if kind == KIND_EVENT:
            return self._read_event(key, obj)
        if obj.get_citation_list() and kind in (KIND_FAMILY, KIND_PERSON):
            return None
        if kind == KIND_FAMILY:
            return self._read_family(key, obj)
        if kind == KIND_PERSON:
            return self._read_person(key, obj)
        return self._read_part(key, obj, kind, index)

    def _read_event(self, key: CitationHandle, event: Any) -> UncitedItem | None:
        """Return an event as an uncited fact, if it is one."""
        if event.get_citation_list() or not _is_event_fact(event):
            return None
        own, families, cited = _event_owners(self.db, event.get_handle())
        if cited:
            return None
        kind = _event_type(event)
        text = str(event.get_type())
        date = event.get_date_object()
        year = date.get_year() if not date.is_empty() else 0
        place = _place_text(self.db, event)
        detail = ", ".join(
            t for t in (str(event.get_description() or "").strip(), place) if t
        )
        item = UncitedItem(
            handle=key,
            gramps_id=CitationGrampsID(str(event.get_gramps_id() or "")),
            kind=KIND_EVENT,
            target=str(event.get_handle()),
            text=detail,
            what=text,
            event_type=kind,
            date_text=_date_text(date),
            year=year if year > 0 else None,
            record_type=_EVENT_RECORDS.get(kind) or record_type(kind),
        )
        work = _EVENT_WORK.get(kind, _OTHER_EVENT_WORK)
        return self._finish(item, own + _parents(self.db, families), work)

    def _read_family(self, key: CitationHandle, family: Any) -> UncitedItem | None:
        """Return a family with no citation and no event of its own."""
        if self._has_event_facts(family):
            return None
        item = UncitedItem(
            handle=key,
            gramps_id=CitationGrampsID(str(family.get_gramps_id() or "")),
            kind=KIND_FAMILY,
            target=str(family.get_handle()),
            what=_("Family"),
            text=str(family.get_relationship()),
            record_type=TYPE_VITAL,
        )
        return self._finish(item, _parents(self.db, [family.get_handle()]), _OTHER_WORK)

    def _read_person(self, key: CitationHandle, person: Any) -> UncitedItem | None:
        """Return a person with no citation at all and no event."""
        if self._has_event_facts(person) or self.person_citations(person.get_handle()):
            return None
        item = UncitedItem(
            handle=key,
            gramps_id=CitationGrampsID(str(person.get_gramps_id() or "")),
            kind=KIND_PERSON,
            target=str(person.get_handle()),
            what=_("Person"),
            record_type=TYPE_VITAL,
        )
        return self._finish(item, [person.get_handle()], _OTHER_WORK)

    def _read_part(
        self, key: CitationHandle, person: Any, kind: str, index: int
    ) -> UncitedItem | None:
        """Return a person's name, attribute, ... as an uncited fact."""
        parts = _parts(person, kind)
        if index >= len(parts):
            return None
        part = parts[index]
        if part.get_citation_list() or not _is_fact(kind, part):
            return None
        text = _part_text(self.db, kind, part)
        item = UncitedItem(
            handle=key,
            gramps_id=CitationGrampsID(str(person.get_gramps_id() or "")),
            kind=kind,
            target=str(person.get_handle()),
            index=index,
            text=text,
            what={
                KIND_NAME: _("Other name"),
                KIND_ATTRIBUTE: _("Attribute"),
                KIND_ADDRESS: _("Address"),
                KIND_ASSOCIATION: _("Association"),
            }[kind],
            record_type=record_type(text) if kind == KIND_ATTRIBUTE else TYPE_VITAL,
        )
        return self._finish(item, [person.get_handle()], _OTHER_WORK)

    def _has_event_facts(self, obj: Any) -> bool:
        """Whether a person or family has an event that is a fact."""
        for ref in obj.get_event_ref_list():
            event = _get(self.db, KIND_EVENT, ref.ref)
            if event is not None and _is_event_fact(event):
                return True
        return False

    def _finish(
        self, item: UncitedItem, people: Iterable[PersonHandle], work: int
    ) -> UncitedItem:
        """Fill in an item's people, work and suggestions."""
        for handle in dict.fromkeys(people):
            person = _get(self.db, KIND_PERSON, handle)
            if person is not None:
                name = name_displayer.display(person) or person.get_gramps_id()
                item.people.append((PersonHandle(str(handle)), str(name)))
        item.places = person_places(self.db, item.person_handle, self._places)
        note = _("No citation supports this.")
        item.living = any(self.may_be_living(h) for h, _name in item.people)
        if not item.people:
            work = _LOW_WORK
            note = _("No citation supports this, and nobody is linked to it.")
        elif item.living:
            work = _LOW_WORK
            note = _(
                "No citation supports this. The person may be living, so it "
                "is not searched for unless Work at least is lowered."
            )
        item.issues = [Issue(NO_CITATION, note, PART_CITATION, work)]
        item.suggestions = self.suggest(item)
        return item

    def may_be_living(self, handle: PersonHandle) -> bool:
        """Whether a person may be living, by Gramps' probably-alive rules."""
        if handle not in self._living:
            from gramps.gen.utils.alive import probably_alive

            try:
                person = self.db.get_person_from_handle(handle)
                self._living[handle] = bool(probably_alive(person, self.db))
            except Exception:
                LOG.warning("Could not tell if %s is living", handle, exc_info=True)
                self._living[handle] = True
        return self._living[handle]

    # -- citations already in the tree ----------------------------------
    def person_citations(self, handle: PersonHandle) -> list[CitationHandle]:
        """
        Return the citations a person has: on themselves, their names,
        attributes, ... and events, and on the families they are a parent
        in and those families' events.
        """
        if handle in self._cited:
            return self._cited[handle]
        found: list[CitationHandle] = []
        person = _get(self.db, KIND_PERSON, handle)
        if person is not None:
            owners = [person]
            found.extend(person.get_primary_name().get_citation_list())
            for kind in PERSON_PARTS:
                for part in _parts(person, kind):
                    found.extend(part.get_citation_list())
            for family_handle in person.get_family_handle_list():
                family = _get(self.db, KIND_FAMILY, family_handle)
                if family is not None:
                    owners.append(family)
            for owner in owners:
                found.extend(owner.get_citation_list())
                for ref in owner.get_event_ref_list():
                    found.extend(ref.get_citation_list())
                    event = _get(self.db, KIND_EVENT, ref.ref)
                    if event is not None:
                        found.extend(event.get_citation_list())
        self._cited[handle] = list(dict.fromkeys(found))
        return self._cited[handle]

    def _citation(
        self, handle: CitationHandle
    ) -> tuple[str, str, str, int | None, str] | None:
        """Return a citation's (ID, title, page, year, record type)."""
        if handle not in self._citations:
            self._citations[handle] = None
            if self.db.has_citation_handle(handle):
                citation = self.db.get_citation_from_handle(handle)
                source_handle = citation.get_reference_handle()
                title = ""
                if source_handle and self.db.has_source_handle(source_handle):
                    source = self.db.get_source_from_handle(source_handle)
                    title = str(source.get_title() or "")
                page = str(citation.get_page() or "")
                # The text's date first: a citation's own date is often the
                # day the record was looked at.
                year = int((text_date(page, title) or "0")[:4])
                if not year:
                    year = citation.get_date_object().get_year()
                self._citations[handle] = (
                    str(citation.get_gramps_id() or ""),
                    title,
                    page,
                    year if year > 0 else None,
                    citation_record_type(title, page),
                )
        return self._citations[handle]

    def suggest(
        self, item: UncitedItem, only: Iterable[CitationHandle] | None = None
    ) -> list[Suggestion]:
        """
        Return the citations an uncited fact's people have (or just those in
        ``only``) that may support it, best first.
        """
        handles = (
            [h for person, _n in item.people for h in self.person_citations(person)]
            if only is None
            else list(only)
        )
        found: list[Suggestion] = []
        for handle in dict.fromkeys(handles):
            read = self._citation(handle)
            if read is None:
                continue
            gramps_id, title, page, year, kind = read
            score, reason = suggestion_score(item, title, page, year, kind)
            found.append(
                Suggestion(
                    handle, CitationGrampsID(gramps_id), title, page, score, reason
                )
            )
        found.sort(key=lambda s: (-s.score, s.gramps_id))
        return found[:MAX_SUGGESTIONS]


def _date_text(date: Any) -> str:
    """Return a date as text ('' when empty)."""
    if date.is_empty():
        return ""
    from gramps.gen.datehandler import displayer as date_displayer

    return str(date_displayer.display(date))


def _place_text(db: Any, event: Any) -> str:
    """Return an event's place as text ('' when none)."""
    from gramps.gen.display.place import displayer as place_displayer

    try:
        return str(place_displayer.display_event(db, event) or "")
    except Exception:
        LOG.warning("Could not read a place", exc_info=True)
        return ""


def _says(words: str | None, text: str) -> bool:
    """Whether a text has one of the words."""
    return bool(words) and bool(re.search(rf"\b(?:{words})\b", text, re.I))


def suggestion_score(
    item: UncitedItem, title: str, page: str, year: int | None, kind: str
) -> tuple[float, str]:
    """
    Return how likely a citation (its source title, page, year and record
    type) is to support an uncited fact, 0 to 100, and why. Only its words
    are judged; whether the record does say so is for the user to check.
    """
    text = f"{title}\n{page}"
    if kind == TYPE_TREE or is_tree_source_title(title):
        return SCORE_TREE, _("someone's family tree, not a record")
    if _says(_OWN_WORDS.get(item.event_type), text):
        score = SCORE_OWN
        reason = _("a record of this kind of event")
    elif _says(_ALSO_WORDS.get(item.event_type), text):
        score, reason = SCORE_ALSO, _("this kind of record often says so")
    elif item.event_type and kind == item.record_type:
        score, reason = SCORE_SAME_KIND, _("the same kind of record")
    else:
        score, reason = SCORE_UNKNOWN, _("already cited for this person")
    if year and item.year:
        if item.event_type in _YEARLY:
            if abs(year - item.year) > _YEARLY_SLACK:
                score *= _OTHER_YEAR_FACTOR
                reason = _("dated %(record)d, the event %(event)d") % {
                    "record": year,
                    "event": item.year,
                }
        elif year < item.year - 1:
            score *= _TOO_EARLY_FACTOR
            reason = _("dated %(record)d, before the event") % {"record": year}
    return score, reason


# ------------------------------------------------------------
#
# Settling an uncited fact
#
# ------------------------------------------------------------
def add_citation(
    db: Any, item: UncitedItem, citation_handle: CitationHandle, trans: Any
) -> bool:
    """
    Add a citation to an uncited fact, in the transaction. Return False,
    changing nothing, when the fact is gone, is another one by now, or has a
    citation already.
    """
    obj = _get(db, item.kind, cast(AnyHandle, item.target))
    if obj is None or not db.has_citation_handle(citation_handle):
        return False
    holder = obj
    if item.kind in PERSON_PARTS:
        parts = _parts(obj, item.kind)
        if item.index >= len(parts):
            return False
        holder = parts[item.index]
        if _part_text(db, item.kind, holder) != item.text:
            return False
    if holder.get_citation_list():
        return False
    holder.add_citation(citation_handle)
    if item.kind == KIND_EVENT:
        db.commit_event(obj, trans)
    elif item.kind == KIND_FAMILY:
        db.commit_family(obj, trans)
    else:
        db.commit_person(obj, trans)
    return True
