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
Find images shared by citations that say nothing of which record they are for,
and detach them from the people they cannot be for.

Ancestry leaves the details of some citations blank. Two people's citations of
one collection then look the same though their images differ, and a program
that merges duplicates keeps one image for both. The people's places tell them
apart: an image of a census page of one town is not of a person who lived in
another. Where a citation of the image does have details, it says what the
image shows, and the people elsewhere are suggested. Where none has, the user
has to look at the image.

The image of a death record attached to deaths of different years is listed
too: a certificate is of one of them, and may only name the others.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, NamedTuple

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbReadBase, DbTxn, DbWriteBase
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.lib import (
    Citation,
    Event,
    EventType,
    MediaRef,
    Person,
    SrcAttribute,
)
from gramps.gen.types import CitationHandle, EventHandle, MediaHandle, PersonHandle
from gramps.plugins.tool.gwizardcitationmediaengine import find_shared_death_images

_ = glocale.translation.sgettext
ngettext = glocale.translation.ngettext

# Events that say where a person was when a census or directory was taken.
# Not births: a census is cited for the birth it states, wherever that was.
WHERE_EVENTS = (EventType.RESIDENCE, EventType.CENSUS)

# "Year: 1930; Census Place: Deerfield, Lake, Illinois; Page: 5A" (Ancestry)
_PAGE_YEAR = re.compile(r"\bYear:\s*(\d{4})")
_PAGE_PLACE = re.compile(r"\bCensus Place:\s*([^;]+)")
_WARD = re.compile(r"\bward\s+(\d+)")
_WORD = re.compile(r"[^\W\d_]{4,}")
# Words that name no place of their own.
_GENERIC = frozenset(
    "borough city county district districts east enum north place precinct south "
    "town township village ward west".split()
)


# ------------------------------------------------------------
#
# Where
#
# ------------------------------------------------------------
class Where(NamedTuple):
    """A place at a time; the year is 0 when it is not known."""

    place: str
    year: int

    def text(self) -> str:
        """Return the place and year to show."""
        return f"{self.place} ({self.year})" if self.year else self.place


def _parts(place: str) -> list[str]:
    """Return the parts of a place name, smallest first, without brackets."""
    text = re.sub(r"\([^)]*\)", " ", place).casefold()
    return [part.strip() for part in text.split(",") if part.strip()]


def _words(parts: Iterable[str]) -> set[str]:
    """Return the words that name a place."""
    return {word for part in parts for word in _WORD.findall(part)} - _GENERIC


def could_be_same(one: Where, two: Where) -> bool:
    """
    Return whether both can be the same record's place and time. Anything
    unclear counts as the same, so that only plain differences are found.
    """
    if one.year and two.year and abs(one.year - two.year) > 1:
        return False
    parts = _parts(one.place), _parts(two.place)
    heads = _words(parts[0][:1]), _words(parts[1][:1])
    if not heads[0] or not heads[1]:
        return True
    # Without the state and country, which nearly every place shares.
    local = [_words(item[: max(1, len(item) - 2)]) for item in parts]
    if not (heads[0] & local[1] or heads[1] & local[0]):
        return False
    wards = [set(_WARD.findall(" ".join(item))) for item in parts]
    return not wards[0] or not wards[1] or bool(wards[0] & wards[1])


# ------------------------------------------------------------
#
# Reading who uses each image
#
# ------------------------------------------------------------
@dataclass
class ImageUse:
    """How one person's citations use an image."""

    person: PersonHandle
    # Citations with the image and no details, and any with details.
    blank: set[CitationHandle] = field(default_factory=set)
    detailed: set[CitationHandle] = field(default_factory=set)
    where: list[Where] = field(default_factory=list)


def _citation_handles(obj: Any) -> set[CitationHandle]:
    """Return the citations of a record and of everything within it."""
    return {
        CitationHandle(handle)
        for name, handle in obj.get_referenced_handles_recursively()
        if name == "Citation"
    }


def _where(db: DbReadBase, event: Event) -> Where | None:
    """Return where and when an event puts a person, if it does."""
    if event.get_type().value not in WHERE_EVENTS:
        return None
    place = place_displayer.display_event(db, event)
    if not place:
        return None
    return Where(place, event.get_date_object().get_year())


def _page_where(citation: Citation) -> Where | None:
    """Return the census place and year a citation's details state."""
    page = citation.get_page() or ""
    place = _PAGE_PLACE.search(page)
    if place is None:
        return None
    year = _PAGE_YEAR.search(page)
    return Where(place[1].strip(), int(year[1]) if year else 0)


def _image_uses(
    db: DbReadBase,
) -> dict[MediaHandle, dict[PersonHandle, ImageUse]]:
    """Return who cites each image, and where their citing events put them."""
    images: dict[CitationHandle, tuple[list[MediaHandle], bool]] = {}
    for citation in db.iter_citations():
        media = [MediaHandle(ref.ref) for ref in citation.get_media_list()]
        if media:
            detailed = bool((citation.get_page() or "").strip())
            images[CitationHandle(citation.get_handle())] = (media, detailed)

    uses: dict[MediaHandle, dict[PersonHandle, ImageUse]] = {}

    def add(person: Person, obj: Any, where: Where | None) -> None:
        """Note the images that a person's record cites."""
        for handle in _citation_handles(obj):
            media, detailed = images.get(handle, ([], False))
            for image in media:
                key = PersonHandle(person.get_handle())
                use = uses.setdefault(image, {}).setdefault(key, ImageUse(key))
                (use.detailed if detailed else use.blank).add(handle)
                if where and where not in use.where:
                    use.where.append(where)

    if not images:
        return uses
    for person in db.iter_people():
        add(person, person, None)
        for ref in person.get_event_ref_list():
            event = db.get_event_from_handle(ref.ref)
            if event is not None:
                add(person, event, _where(db, event))
    return uses


# ------------------------------------------------------------
#
# Building the rows
#
# ------------------------------------------------------------
def _shown_places(db: DbReadBase, uses: Iterable[ImageUse]) -> list[Where]:
    """Return what the citations with details say the image shows."""
    shown: list[Where] = []
    for use in uses:
        if not use.detailed:
            continue
        stated = [
            where
            for handle in use.detailed
            if (where := _page_where(db.get_citation_from_handle(handle)))
        ]
        # The details name the place itself, or else the person's events do.
        shown.extend(where for where in stated or use.where if where not in shown)
    return shown


def _agree(one: Iterable[Where], two: Iterable[Where]) -> bool:
    """Return whether any place of one can be a place of the other."""
    others = list(two)
    return any(could_be_same(a, b) for a in one for b in others)


def _death_rows(
    db: DbReadBase, image_uses: dict[MediaHandle, dict[PersonHandle, ImageUse]]
) -> list[dict[str, Any]]:
    """Return a row for each death that shares a death record's image."""
    rows = []
    for shared in find_shared_death_images(db):
        media = db.get_media_from_handle(shared["media_handle"])
        for handle, year in shared["years"].items():
            use = image_uses.get(shared["media_handle"], {}).get(handle)
            if use is None:
                continue
            person = db.get_person_from_handle(handle)
            rows.append(
                {
                    "media": shared["media_handle"],
                    "media_id": media.get_gramps_id(),
                    "media_title": media.get_description() or media.get_path(),
                    "shows": _("A death record"),
                    "person": handle,
                    "gramps_id": person.get_gramps_id(),
                    "name": name_displayer.display(person),
                    "where": _("Died {year}").format(year=year),
                    "citations": sorted(use.blank | use.detailed),
                    "suggested": False,
                    "deaths": True,
                    "hint_text": _(
                        "These people died in different years: read the record, "
                        "and detach it from those it does not name"
                    ),
                }
            )
    return rows


def build_shared_image_rows(db: DbReadBase) -> list[dict[str, Any]]:
    """
    Return a row for each person an image is probably not of. A row is
    ``suggested`` when another citation tells what the image shows, and it is
    not where the person was. Without one, everybody sharing the image is
    listed as soon as two of them were in different places. Rows of a death
    record that several deaths have are never suggested: only reading it tells
    whose it is.
    """
    image_uses = _image_uses(db)
    rows = _death_rows(db, image_uses)
    listed = {(row["media"], row["person"]) for row in rows}
    for media_handle, by_person in image_uses.items():
        # A person with details of their own is what the image is about.
        unsure = [use for use in by_person.values() if not use.detailed and use.where]
        shown = _shown_places(db, by_person.values())
        if shown:
            found = [use for use in unsure if not _agree(use.where, shown)]
        elif any(not _agree(use.where, unsure[0].where) for use in unsure[1:]):
            found = unsure
        else:
            found = []
        if not found:
            continue
        media = db.get_media_from_handle(media_handle)
        if shown:
            hint = _("The image is of another place (suggest detaching it)")
        else:
            hint = _(
                "These people were in different places: look at the image, and "
                "detach it from those it does not show"
            )
        for use in found:
            if (media_handle, use.person) in listed:
                continue
            person = db.get_person_from_handle(use.person)
            rows.append(
                {
                    "media": media_handle,
                    "media_id": media.get_gramps_id(),
                    "media_title": media.get_description() or media.get_path(),
                    "shows": "; ".join(where.text() for where in shown)
                    or _("Not known"),
                    "person": use.person,
                    "gramps_id": person.get_gramps_id(),
                    "name": name_displayer.display(person),
                    "where": "; ".join(where.text() for where in use.where),
                    "citations": sorted(use.blank),
                    "suggested": bool(shown),
                    "deaths": False,
                    "hint_text": hint,
                }
            )
    rows.sort(
        key=lambda row: (
            not row["suggested"],
            row["media_title"],
            row["media_id"],
            row["name"],
            row["gramps_id"],
        )
    )
    return rows


# ------------------------------------------------------------
#
# Detaching
#
# ------------------------------------------------------------
def _without_image(old: Citation, image: MediaHandle) -> Citation:
    """Return a new citation like an existing one, but without an image."""
    new = Citation()
    new.set_reference_handle(old.get_reference_handle())
    new.set_page(old.get_page())
    new.set_date_object(old.get_date_object())
    new.set_confidence_level(old.get_confidence_level())
    new.set_privacy(old.get_privacy())
    new.set_note_list(list(old.get_note_list()))
    new.set_tag_list(list(old.get_tag_list()))
    new.set_attribute_list([SrcAttribute(attr) for attr in old.get_attribute_list()])
    new.set_media_list([MediaRef(r) for r in old.get_media_list() if r.ref != image])
    return new


def _own_records(db: DbReadBase, person: Person) -> list[tuple[str, Any]]:
    """Return a person and their events that nobody else has."""
    records: list[tuple[str, Any]] = [("Person", person)]
    for ref in person.get_event_ref_list():
        owners = {handle for _name, handle in db.find_backlink_handles(ref.ref)}
        if owners == {person.get_handle()}:
            event = db.get_event_from_handle(EventHandle(ref.ref))
            records.append(("Event", event))
    return records


def detach_image(
    db: DbWriteBase,
    trans: DbTxn,
    row: dict[str, Any],
    copies: dict[tuple[CitationHandle, MediaHandle], CitationHandle],
) -> bool:
    """
    Take a row's image off the person's citations. Return whether any changed.

    A citation that other people use too keeps the image for them; the person
    gets a copy without it. The image itself, its file and any gallery it is
    in are left alone.

    :param copies: Copies made so far in this transaction, to use them again.
    """
    changed = False
    image = row["media"]
    records = _own_records(db, db.get_person_from_handle(row["person"]))
    own = {(name, obj.get_handle()) for name, obj in records}
    for handle in row["citations"]:
        citers = [
            (name, obj) for name, obj in records if obj.has_citation_reference(handle)
        ]
        if not citers:
            continue
        citation = db.get_citation_from_handle(handle)
        if set(db.find_backlink_handles(handle)) <= own:
            kept = [ref for ref in citation.get_media_list() if ref.ref != image]
            citation.set_media_list(kept)
            db.commit_citation(citation, trans)
        else:
            if (handle, image) not in copies:
                copy = _without_image(citation, image)
                copies[handle, image] = CitationHandle(db.add_citation(copy, trans))
            for name, obj in citers:
                obj.replace_citation_references(handle, copies[handle, image])
                if name == "Person":
                    db.commit_person(obj, trans)
                else:
                    db.commit_event(obj, trans)
        changed = True
    return changed


def detach_images(db: DbWriteBase, rows: Iterable[dict[str, Any]]) -> int:
    """
    Detach the image of each row in one transaction. Return how many people
    it was taken off. Shared by the dialog and Accept all hints.
    """
    copies: dict[tuple[CitationHandle, MediaHandle], CitationHandle] = {}
    with DbTxn(_("Check Shared Images"), db) as trans:
        return sum(detach_image(db, trans, row, copies) for row in rows)


def auto_shared_images(db: DbWriteBase) -> int:
    """Detach the images of every suggested row. Return how many."""
    rows = [row for row in build_shared_image_rows(db) if row["suggested"]]
    return detach_images(db, rows) if rows else 0


def shared_image_summary(count: int) -> str:
    """Return the result line for detaching images."""
    return ngettext(
        "Detached a shared image from {number_of} person it is not of.",
        "Detached shared images from {number_of} people they are not of.",
        count,
    ).format(number_of=count)
