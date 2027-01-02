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
Keep what the user decided about the people of an incoming file, so that it is
there when the file, or a newer export of it, is opened again.

The decisions of one family tree are in one file in the Gramps user folder. The
tree itself is not changed. Incoming people are recognised by what stays the
same between two exports: RootsMagic gives most people a new number each time,
but their Ancestry ID stays.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import USER_DATA
from gramps.gen.lib import Person
from gramps.gen.types import PersonHandle
from .gwizard_base import (
    ancestry_ids,
    person_birth_date,
    safe_get_family,
    safe_get_person,
    surname_text,
)

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# The folder of the saved decisions, in the Gramps user folder.
_FOLDER = os.path.join("gwizard", "filemerge")

# The form of the file. A file of a later form is left alone.
_VERSION = 1

_ANCESTRY = "ancestry:"


def choices_path(db: Any) -> str:
    """
    Return the file for the decisions about a family tree, or '' for a tree
    that is only in memory.
    """
    folder = db.get_save_path()
    tree_id = db.get_dbid()
    if not isinstance(folder, str) or not isinstance(tree_id, str):
        return ""
    if not tree_id or not os.path.isdir(folder):
        return ""
    name = re.sub(r"[^\w-]", "_", tree_id) + ".json"
    return os.path.join(USER_DATA, _FOLDER, name)


def _name(person: Person | None) -> str:
    """Return a person's primary name in the form names are compared in."""
    if person is None:
        return ""
    name = person.get_primary_name()
    return " ".join(
        ("%s %s" % (name.get_first_name(), surname_text(name))).split()
    ).casefold()


def identity_keys(db: Any, person: Person, file_name: str) -> list[str]:
    """
    Return the keys an incoming person is recognised by, the surest first: an
    Ancestry ID, then the number, name, birth and parents together, then the
    same without the number.

    :param file_name: Counts as well for someone with nothing but a name, as
        another file can have another person of that name and number.
    """
    keys = [_ANCESTRY + one for one in sorted(ancestry_ids(person))]
    birth = str(person_birth_date(db, person) or "")
    parents = ["", ""]
    for handle in person.get_parent_family_handle_list()[:1]:
        family = safe_get_family(db, handle)
        if family is not None:
            parents = [
                _name(safe_get_person(db, parent))
                for parent in (family.get_father_handle(), family.get_mother_handle())
            ]
    known = [_name(person), birth, *parents]
    if not any(known[1:]):
        known.append(file_name.casefold())
    keys.append("|".join(["record:" + (person.gramps_id or ""), *known]))
    if birth and any(parents):
        keys.append("|".join(["person:", *known]))
    return keys


def _other_ancestry_person(first: list[str], second: list[str]) -> bool:
    """
    Return True when two sets of keys have different people of one Ancestry
    tree, whatever else they share.
    """
    trees: list[dict[str, set[str]]] = [{}, {}]
    for found, keys in zip(trees, (first, second)):
        for key in keys:
            if key.startswith(_ANCESTRY):
                tree, _slash, one = key[len(_ANCESTRY) :].partition("/")
                found.setdefault(tree, set()).add(one)
    return any(
        trees[0][tree].isdisjoint(trees[1][tree])
        for tree in trees[0].keys() & trees[1].keys()
    )


# ------------------------------------------------------------
#
# Choice
#
# ------------------------------------------------------------
@dataclass
class Choice:
    """
    What was decided about one incoming person.

    :ivar name: Their name, only for someone who reads the file.
    :ivar chosen: True when the user picked ``match``, which is None for
        nobody in the tree.
    :ivar rejected: The tree people who are "Not a Match".
    :ivar merged: The tree person they were merged into or added as.
    """

    keys: list[str]
    name: str = ""
    chosen: bool = False
    match: str | None = None
    rejected: list[str] = field(default_factory=list)
    merged: str | None = None

    def is_empty(self) -> bool:
        """Return True when nothing was decided."""
        return not (self.chosen or self.rejected or self.merged)


# ------------------------------------------------------------
#
# SavedChoices
#
# ------------------------------------------------------------
class SavedChoices:
    """The decisions about one tree, set against the people of one file."""

    def __init__(self, path: str, source_db: Any, file_name: str) -> None:
        """
        Read the decisions saved before.

        :param path: See choices_path; '' to keep nothing.
        :param source_db: The database of the incoming file.
        :param file_name: The name of the incoming file, without its folder.
        """
        self.path = path
        self.source_db = source_db
        self.file_name = file_name
        # The decisions about people who are not in this file.
        self._others: list[Choice] = []
        self.by_person: dict[PersonHandle, Choice] = {}
        saved = self._read()
        if saved:
            self._recognise(saved)

    def _read(self) -> list[Choice]:
        """Return the saved decisions; none when there is no usable file."""
        if not self.path or not os.path.exists(self.path):
            return []
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
            if data["version"] > _VERSION:
                LOG.warning("%s is from a later version; not used", self.path)
                self.path = ""
                return []
            return [Choice(**entry) for entry in data["people"]]
        except (OSError, ValueError, TypeError, KeyError):
            LOG.warning("Could not read %s; starting anew", self.path, exc_info=True)
            self._set_aside()
            return []

    def _set_aside(self) -> None:
        """Rename a file that cannot be read, so that it is not overwritten."""
        try:
            os.replace(self.path, self.path + ".bad")
        except OSError:
            LOG.warning("Could not rename %s", self.path, exc_info=True)
            self.path = ""

    def _recognise(self, saved: list[Choice]) -> None:
        """Find the incoming people the saved decisions are about."""
        by_key: dict[str, list[int]] = {}
        for index, choice in enumerate(saved):
            for key in choice.keys:
                by_key.setdefault(key, []).append(index)
        people: dict[PersonHandle, list[str]] = {}
        holders: dict[str, int] = {}
        for handle in self.source_db.iter_person_handles():
            person = safe_get_person(self.source_db, handle)
            if person is not None:
                people[handle] = identity_keys(self.source_db, person, self.file_name)
                for key in people[handle]:
                    holders[key] = holders.get(key, 0) + 1
        taken: set[int] = set()
        # An Ancestry ID goes before what anyone else may share.
        for ancestry in (True, False):
            for handle, keys in people.items():
                if handle in self.by_person:
                    continue
                for key in keys:
                    found = by_key.get(key, [])
                    if (
                        key.startswith(_ANCESTRY) != ancestry
                        or len(found) != 1
                        or holders[key] != 1
                        or found[0] in taken
                        or _other_ancestry_person(keys, saved[found[0]].keys)
                    ):
                        continue
                    choice = saved[found[0]]
                    choice.keys = keys + [k for k in choice.keys if k not in keys]
                    self.by_person[handle] = choice
                    taken.add(found[0])
                    break
        self._others = [
            choice for index, choice in enumerate(saved) if index not in taken
        ]

    def choice(self, handle: PersonHandle) -> Choice:
        """Return the decisions about an incoming person, to be changed."""
        if handle not in self.by_person:
            person = safe_get_person(self.source_db, handle)
            keys = (
                identity_keys(self.source_db, person, self.file_name)
                if person is not None
                else []
            )
            self.by_person[handle] = Choice(keys, _name(person))
        return self.by_person[handle]

    def forget(self, handle: PersonHandle | None = None) -> None:
        """
        Forget the decisions about one incoming person, or about everyone in
        this file. Those about people of other files stay.
        """
        if handle is None:
            self.by_person = {}
        else:
            self.by_person.pop(handle, None)

    def count(self) -> int:
        """Return how many people of this file something was decided about."""
        return sum(not choice.is_empty() for choice in self.by_person.values())

    def save(self) -> bool:
        """Write the decisions; return False when that failed."""
        if not self.path:
            return True
        people = [
            vars(choice)
            for choice in [*self._others, *self.by_person.values()]
            if choice.keys and not choice.is_empty()
        ]
        new_path = self.path + ".new"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(new_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"version": _VERSION, "people": people},
                    handle,
                    ensure_ascii=False,
                    indent=1,
                )
            # In one step, so that a crash leaves the old file or the new one.
            os.replace(new_path, self.path)
        except OSError:
            LOG.warning("Could not save %s", self.path, exc_info=True)
            return False
        return True
