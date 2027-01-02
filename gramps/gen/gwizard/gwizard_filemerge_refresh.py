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
Work out whom a change to the tree concerns, so that the compare window looks
again at those people only and not at everyone.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
from typing import Any, Iterable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.types import AnyHandle, PersonHandle
from .gwizard_base import safe_get_family, safe_get_person

# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# The kinds of records a person's comparison reads, by signal name, with the
# class name the backlinks use.
_KINDS = {
    "person": "Person",
    "family": "Family",
    "event": "Event",
    "place": "Place",
    "source": "Source",
    "citation": "Citation",
    "media": "Media",
    "repository": "Repository",
    "note": "Note",
}


# ------------------------------------------------------------
#
# TreeChanges
#
# ------------------------------------------------------------
class TreeChanges:
    """
    Collect the records of a database that change, by listening to its signals.
    """

    def __init__(self, db: Any) -> None:
        """Start listening to ``db``."""
        self.db = db
        self._changed: set[tuple[str, AnyHandle]] = set()
        # True when the database only said that something changed, not what.
        self._unknown = False
        self._keys = []
        for name in _KINDS:
            for action in ("add", "update", "delete"):
                self._keys.append(
                    db.connect("%s-%s" % (name, action), self._listener(name))
                )
            self._keys.append(db.connect(name + "-rebuild", self.cb_rebuild))

    def _listener(self, name: str) -> Any:
        """Return the function that notes the changed records of one kind."""

        def cb_changed(handles: Iterable[AnyHandle]) -> None:
            """Remember the changed records."""
            self._changed.update((name, handle) for handle in handles)

        return cb_changed

    def cb_rebuild(self, *_args: Any) -> None:
        """Note that anything may have changed."""
        self._unknown = True

    def close(self) -> None:
        """Stop listening."""
        keys, self._keys = self._keys, []
        for key in keys:
            try:
                self.db.disconnect(key)
            except Exception:
                LOG.debug("Could not disconnect from the database", exc_info=True)

    def clear(self) -> None:
        """Forget what changed."""
        self._changed = set()
        self._unknown = False

    def take_people(self) -> set[PersonHandle] | None:
        """
        Return the tree people whose own record, or a record they lead to (a
        family, an event, a citation of it, ...), changed since the last call.
        None when that is not known.
        """
        changed, unknown = self._changed, self._unknown
        self.clear()
        if unknown:
            return None
        people: set[PersonHandle] = set()
        seen = set(changed)
        waiting = list(changed)
        while waiting:
            name, handle = waiting.pop()
            if name == "person":
                people.add(PersonHandle(handle))
                continue
            for class_name, owner in self.db.find_backlink_handles(handle):
                item = (class_name.lower(), owner)
                if item[0] in _KINDS and item not in seen:
                    seen.add(item)
                    waiting.append(item)
        return people


def family_members(db: Any, handle: PersonHandle) -> set[PersonHandle]:
    """Return the people in any family of a person, themselves left out."""
    person = safe_get_person(db, handle)
    found: set[PersonHandle] = set()
    if person is None:
        return found
    for family_handle in (
        *person.get_parent_family_handle_list(),
        *person.get_family_handle_list(),
    ):
        family = safe_get_family(db, family_handle)
        if family is None:
            continue
        found.update(
            member
            for member in (family.get_father_handle(), family.get_mother_handle())
            if member
        )
        found.update(ref.ref for ref in family.get_child_ref_list())
    found.discard(handle)
    return found


def with_family(db: Any, handles: Iterable[PersonHandle], steps: int = 1) -> set[Any]:
    """Return people with their families, and with theirs for more steps."""
    found = set(handles)
    edge = set(found)
    for _step in range(steps):
        edge = {other for handle in edge for other in family_members(db, handle)}
        edge -= found
        found |= edge
    return found


def concerned_people(
    source_db: Any,
    tree_db: Any,
    changed: set[PersonHandle],
    old_pairs: dict[PersonHandle, PersonHandle | None],
    new_pairs: dict[PersonHandle, PersonHandle | None],
    decided: Iterable[PersonHandle] = (),
    steps: int = 2,
) -> set[PersonHandle]:
    """
    Return the incoming people whose comparison may give another answer.

    A person's merge window shows their relatives, and looks for each of them
    among the relatives of *their* relatives in the tree. So it can change with
    the match, or the match's family, of anyone up to two families away.

    :param changed: The tree people whose records changed.
    :param old_pairs: The matches before the change, by incoming person.
    :param new_pairs: The matches now.
    :param decided: The incoming people whose match, though the same, is now
        the user's choice, or no longer is.
    :param steps: How many families away to look. One will do when the matches
        are the same, and so is all that people are matched by.
    """
    touched: set[PersonHandle] = set(decided)
    tree_people = set(changed)
    for source_handle, target in new_pairs.items():
        before = old_pairs.get(source_handle)
        if target != before:
            touched.add(source_handle)
            # Who is taken, and who is free, counts as well.
            tree_people.update(handle for handle in (before, target) if handle)
    near = with_family(tree_db, tree_people)
    touched.update(
        source_handle for source_handle, target in new_pairs.items() if target in near
    )
    return with_family(source_db, touched, steps)
