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
Media checks made while a media object is entered.

GWizard Media Fix repairs media records after the fact. The helpers here let
the media forms (and files dropped on a gallery or the Media view) apply the
same rules at the moment a record is made: a clean path recorded relative to
the base media path, no second record for a file the tree already has, a file
stored in the media folder under its standard name, and a description that
spells the linked person's name as the tree does.

Nothing here asks the user anything; see
``gramps/gui/editors/gwizard_mediafix_entrycheck.py`` for the dialogs. The
person and name rules follow ``gramps/plugins/tool/gwizardmediafix.py``, which
code in ``gramps.gen`` may not import; ``gwizard_mediafix_entry_test.py``
checks that both give a file the same name.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import difflib
import os
import re
import shutil
from string import Formatter
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.types import AnyHandle, MediaHandle
from gramps.gen.utils.file import create_checksum, media_path, media_path_full
from .gwizard_filemerge_media import base_path_configured
from .gwizard_filemerge_medianaming import (
    extract_year_and_clean_doctype,
    file_content_hash,
    filename_template,
    format_standard_filename,
    numbered_name,
    person_other_names,
    person_year,
)

# Whether a file chosen outside the media folder is copied into it, and one
# already there renamed, to have its standard name (the check box in the
# "Select a media object" dialog).
STORE_KEY = "behavior.addmedia-store-standard"
config.register(STORE_KEY, True)

# The name parts a filename template may use.
NAME_TOKENS = (
    "ref_id",
    "surname",
    "given",
    "doc_type",
    "year",
    "id",
    "orig",
    "desc",
    "hash",
    "ext",
)

# Why a file keeps its own name (see standard_name_why).
KEEP_NO_OWNER = "no owner"
KEEP_UNCLEAR = "unclear"
KEEP_NO_ID = "no id"

# How alike two surnames must be to count as a misspelling, as in Media Fix.
SPELLING_RATIO = 0.75

_NAME_RE = re.compile(
    r"^\s*((?:[^\W\d_]|[\s'\-])+?)\s*,\s*((?:[^\W\d_]|[\s'\-])+?)\s*[-_:]+\s*(.+)$"
)
_GRAMPS_ID_RE = re.compile(r"^(\D*)(\d+)(.*)$")


# -------------------------------------------------------------------------
#
# Paths
#
# -------------------------------------------------------------------------
def is_remote(path: str) -> bool:
    """Return True when a media path is a web address."""
    return path.startswith(("http://", "https://"))


def clean_media_path(text: str | None) -> str:
    """
    Return a typed or pasted path without stray spaces and quotes.

    Windows' "Copy as path" puts the path in double quotes.
    """
    path = (text or "").strip()
    while len(path) >= 2 and path[0] == path[-1] and path[0] in "\"'":
        path = path[1:-1].strip()
    return path.strip('"').strip()


def _key(path: str) -> str:
    """Return a key under which two spellings of one path are equal."""
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def in_media_folder(db: Any, full_path: str) -> bool:
    """Return True when a file is below the folder relative paths start from."""
    base = _key(media_path(db))
    try:
        return os.path.commonpath([_key(full_path), base]) == base
    except ValueError:  # another drive
        return False


def recorded_path(db: Any, full_path: str, relative: bool = True) -> str:
    """
    Return the path to store on the record for a file.

    A file in the media folder gets a path relative to it. Any other file
    keeps its full path: a path that climbs out of the media folder
    ("../../x.jpg") breaks as soon as either folder moves.

    :param relative: False keeps the full path for every file.
    """
    full_path = os.path.normpath(os.path.abspath(full_path))
    if not relative or not in_media_folder(db, full_path):
        return full_path
    return os.path.relpath(full_path, media_path(db))


# -------------------------------------------------------------------------
#
# A file the tree already has
#
# -------------------------------------------------------------------------
def find_existing_media(
    db: Any,
    path: str,
    checksum: str = "",
    skip: MediaHandle | None = None,
) -> MediaHandle | None:
    """
    Return the media record that already holds a file, if there is one.

    A record pointing at the same file (or web address) comes first, then one
    whose own file has the same content. A record whose file is missing is
    not matched by content: using it would attach a broken record.

    :param path: The file's full path, or a web address.
    :param checksum: The file's checksum; "" to compare paths only.
    :param skip: The record being edited.
    """
    remote = is_remote(path)
    wanted = path if remote else _key(path)
    try:
        size = -1 if remote or not checksum else os.path.getsize(path)
    except OSError:
        size = -1
    by_content: MediaHandle | None = None
    for media in db.iter_media():
        handle = media.get_handle()
        raw = clean_media_path(media.get_path())
        if handle == skip or not raw:
            continue
        if remote or is_remote(raw):
            if raw == wanted:
                return handle
            continue
        full = media_path_full(db, raw)
        if _key(full) == wanted:
            return handle
        if size < 0 or by_content:
            continue
        stored = media.get_checksum()
        if stored and stored != checksum:
            continue
        try:
            same_size = os.path.getsize(full) == size
        except OSError:  # missing or unreadable
            continue
        # GEDCOM imports store no checksum, so those files are read, but
        # only when their size fits.
        if same_size and (stored or create_checksum(full) == checksum):
            by_content = handle
    return by_content


# -------------------------------------------------------------------------
#
# Who the file is of
#
# -------------------------------------------------------------------------
def _norm(text: Any) -> str:
    """Return a name reduced to its letters and digits, case-folded."""
    return re.sub(r"\W+", "", str(text or "")).casefold()


def _id_key(obj: Any) -> tuple[str, int, str]:
    """Return a key sorting objects by the number in their Gramps ID."""
    text = str(obj.get_gramps_id() or "")
    found = _GRAMPS_ID_RE.match(text)
    if not found:
        return (text, -1, "")
    return (found.group(1), int(found.group(2)), found.group(3))


def _name_score(person: Any, surname: str, given: str) -> float:
    """
    Score a person against a written name: 2.0 for one of their names, the
    surnames' likeness for a probable misspelling, else 0.0.
    """
    best = 0.0
    wanted = _norm(given)
    for name in [person.get_primary_name()] + list(person.get_alternate_names()):
        own = _norm(name.get_first_name())
        if wanted and not own.startswith(wanted) and not wanted.startswith(own):
            continue
        if _norm(name.get_surname()) == _norm(surname):
            return 2.0
        ratio = difflib.SequenceMatcher(
            None, _norm(surname), _norm(name.get_surname())
        ).ratio()
        if ratio >= SPELLING_RATIO:
            best = max(best, ratio)
    return best


def _pick_person(people: list[Any], text: str) -> Any:
    """
    Return the person a file is of: the one its description names, else the
    one with the lowest Gramps ID, as Media Fix chooses.
    """
    if not people:
        return None
    people = sorted(people, key=_id_key)
    found = _NAME_RE.match(text or "")
    if found:
        best = max(people, key=lambda p: _name_score(p, found.group(1), found.group(2)))
        if _name_score(best, found.group(1), found.group(2)) > 0:
            return best
    return people[0]


def _linked(db: Any, handle: AnyHandle | None, cname: str) -> list[Any]:
    """Return the saved objects of one class that refer to a handle."""
    if not handle:
        return []
    getter = getattr(db, "get_%s_from_handle" % cname.lower())
    return [
        getter(link)
        for _cname, link in db.find_backlink_handles(handle, include_classes=[cname])
    ]


def _with(found: list[Any], extra: Any) -> list[Any]:
    """Add an object being edited to saved ones, replacing its saved copy."""
    if extra is None:
        return found
    handle = extra.get_handle()
    return [obj for obj in found if obj.get_handle() != handle] + [extra]


def _class_of(obj: Any) -> str:
    """Return an object's class name ("Person", "Event", ...)."""
    return type(obj).__name__


def _first(owners: list[Any], cname: str) -> Any:
    """Return the innermost owner of a class, or None."""
    return next((obj for obj in owners if _class_of(obj) == cname), None)


def linked_people(db: Any, owners: list[Any]) -> list[Any]:
    """
    Return the people a new media object would belong to.

    :param owners: The objects being edited that lead to the media object,
        innermost first: the citation of a person's event gives
        ``[citation, event, person]``.
    """
    if not owners:
        return []
    inner = owners[0]
    cname = _class_of(inner)
    if cname == "Person":
        return [inner]
    if cname == "Family":
        handles = (inner.get_father_handle(), inner.get_mother_handle())
        return [db.get_person_from_handle(handle) for handle in handles if handle]
    if cname not in ("Event", "Citation"):
        return []
    person = owners[1] if len(owners) > 1 else None
    if person is not None and _class_of(person) != "Person":
        if cname == "Citation" and _class_of(person) == "Event":
            return linked_people(db, owners[1:])
        person = None
    people = _with(_linked(db, inner.get_handle(), "Person"), person)
    if not people and cname == "Citation":
        events = _linked(db, inner.get_handle(), "Event")
        for event in sorted(events, key=_id_key)[:1]:
            people = _linked(db, event.get_handle(), "Person")
    return people


def spelling_fix(db: Any, owners: list[Any], description: str) -> str:
    """
    Return a description with the linked person's name spelled as in the
    tree, or "" when there is nothing to correct.

    Only a description starting "Surname, Given - " is looked at, and only a
    probable misspelling is corrected. A name the person also goes by (an
    alternate name) is not a misspelling.
    """
    found = _NAME_RE.match(description or "")
    if not found:
        return ""
    surname, given = found.group(1), found.group(2)
    scores = [(_name_score(p, surname, given), p) for p in linked_people(db, owners)]
    if not scores:
        return ""
    score, person = max(scores, key=lambda item: item[0])
    if not 0 < score < 2:
        return ""
    name = person.get_primary_name()
    return (
        description[: found.start(1)]
        + name.get_surname()
        + description[found.end(1) : found.start(2)]
        + name.get_first_name()
        + description[found.end(2) :]
    )


# -------------------------------------------------------------------------
#
# The standard file name
#
# -------------------------------------------------------------------------
def _year_of(obj: Any) -> str:
    """Return the year of an object's date, or "" when it has none."""
    date = obj.get_date_object() if obj is not None else None
    return str(date.get_year()) if date and date.get_year() > 0 else ""


def template_problem(template: str) -> str | None:
    """
    Return what is wrong with a filename template, or None when it is usable.

    The result is the unknown name parts (``"{surnam}, {date}"``), or "" when
    the template is empty or its braces do not match.
    """
    try:
        fields = [part[1] for part in Formatter().parse(template)]
    except ValueError:
        return ""
    unknown = [name for name in fields if name is not None and name not in NAME_TOKENS]
    if unknown:
        return ", ".join("{%s}" % name for name in unknown)
    return None if template.strip() else ""


def standard_name(db: Any, media: Any, owners: list[Any], full_path: str) -> str:
    """Return the name part of :func:`standard_name_why`."""
    return standard_name_why(db, media, owners, full_path)[0]


def standard_name_why(
    db: Any, media: Any, owners: list[Any], full_path: str
) -> tuple[str, str]:
    """
    Return the file name Media Fix would give a media object's file once it
    is linked to its owners, and why that is the file's own name, if it is.

    The file keeps its own name when nothing says whose it is: no owner, an
    owner that has no Gramps ID yet, or one (a place, say) whose people cannot
    be told from the form alone.

    :param owners: See :func:`linked_people`.
    :returns: The name, and "" or one of the ``KEEP_`` values.
    """
    own_name = os.path.basename(full_path)
    orig, ext = os.path.splitext(own_name)
    if not owners:
        return own_name, KEEP_NO_OWNER
    inner = owners[0]
    cname = _class_of(inner)
    event = _first(owners, "Event") if cname in ("Event", "Citation") else None
    if event is None and cname == "Citation":
        events = _linked(db, inner.get_handle(), "Event")
        event = min(events, key=_id_key) if events and len(owners) == 1 else None
    desc = media.get_description()
    year = _year_of(event) or _year_of(media)
    surname = given = ""
    person = family = None
    if cname in ("Person", "Event", "Citation"):
        person = _pick_person(linked_people(db, owners), desc or orig)
    if person is not None:
        surname = person.get_primary_name().get_surname()
        given = person.get_primary_name().get_first_name()
        if not year and event is None:
            year = person_year(db, person)
    elif cname == "Family" or event is not None:
        family = _first(owners, "Family")
        if family is None and event is not None:
            families = _linked(db, event.get_handle(), "Family")
            family = min(families, key=_id_key) if families else None
        father = family.get_father_handle() if family is not None else None
        if father:
            name = db.get_person_from_handle(father).get_primary_name()
            surname = name.get_surname()
    ref = person or family or event
    if ref is None and cname in ("Citation", "Source"):
        ref = inner
    if event is not None:
        default = str(event.get_type())
    elif cname == "Citation":
        default = inner.get_page() or "Citation"
    elif cname == "Source":
        default = inner.get_title() or "Source"
    else:
        default = "Family" if family is not None else "Photo"
    if ref is None:
        return own_name, KEEP_UNCLEAR
    if not ref.get_gramps_id():
        return own_name, KEEP_NO_ID
    template = filename_template()
    if "{id}" in template and not media.get_gramps_id():
        media.set_gramps_id(db.find_next_media_gramps_id())
    doc_type, found_year = extract_year_and_clean_doctype(
        desc or default, surname, given, person_other_names(db, person)
    )
    name = format_standard_filename(
        template,
        {
            "id": media.get_gramps_id() or "",
            "desc": desc,
            "orig": orig,
            "ext": ext.lstrip(".").lower(),
            "ref_id": ref.get_gramps_id(),
            "surname": surname,
            "given": given,
            "doc_type": doc_type or ("Photo" if surname else "Media"),
            "year": found_year or year,
            "assoc": "",
            "hash": file_content_hash(full_path) if "{hash}" in template else "",
        },
    )
    return name, ""


# -------------------------------------------------------------------------
#
# Storing the file
#
# -------------------------------------------------------------------------
def can_store(db: Any) -> bool:
    """Return True when the tree has a base media path that exists."""
    return base_path_configured(db) and os.path.isdir(media_path(db))


def rename_target(full_path: str, name: str) -> str:
    """
    Return where a file goes when it is renamed in its own folder.

    A name taken by a different file is numbered ("_2", "_3", ...). The
    result is ``full_path`` itself when the file already has the name, or the
    numbered form of it that it would get.
    """
    wanted = os.path.join(os.path.dirname(full_path), name)
    target, number = wanted, 1
    while os.path.exists(target):
        if os.path.samefile(target, full_path):
            return full_path
        number += 1
        target = numbered_name(wanted, number)
    return target


def store_target(db: Any, full_path: str, name: str) -> str:
    """
    Return where a file goes in the media folder: ``name``, numbered when a
    different file has it. An identical file there is the target itself.
    """
    wanted = os.path.join(media_path(db), name)
    target, number, checksum = wanted, 1, ""
    while os.path.exists(target):
        checksum = checksum or create_checksum(full_path)
        if checksum and create_checksum(target) == checksum:
            break
        number += 1
        target = numbered_name(wanted, number)
    return target


def store_file(db: Any, full_path: str, name: str) -> str:
    """
    Copy a file into the media folder and return the copy's full path.

    The original stays where it is and no file is ever replaced: see
    :func:`store_target`. An identical file already there is used as it is.

    :raises OSError: The file could not be copied.
    """
    target = store_target(db, full_path, name)
    if os.path.exists(target):
        return target
    part = target + ".part"
    try:
        shutil.copy2(full_path, part)
        os.rename(part, target)
    except OSError:
        if os.path.exists(part):
            os.remove(part)
        raise
    return target
