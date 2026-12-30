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
Turning the Ancestry IDs in an incoming file into web links.

RootsMagic writes ``_AMTID`` for each person it downloaded from an Ancestry
tree: "<person>:1030:<tree>", 1030 being Ancestry's number for its member
trees. Gramps does not know the tag and imports it as an event. It is no event
in a life, but it does say where the person's page on Ancestry is.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.lib import Url, UrlType
from .gwizard_base import safe_get_event

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------
ANCESTRY_ID_TYPE = "_AMTID"

_ANCESTRY_ID_RE = re.compile(r"^\s*(\d+):1030:(\d+)\s*$", re.ASCII)

_PERSON_PAGE = "https://www.ancestry.com/family-tree/person/tree/%s/person/%s/facts"

# A site's name, so it is not translated: links must read alike in any language
# to be recognised as the same.
_LINK_DESCRIPTION = "Ancestry.com"


def ancestry_page(ancestry_id: str) -> str:
    """Return the address of a person's page, or "" if the ID is not one."""
    match = _ANCESTRY_ID_RE.match(ancestry_id or "")
    return _PERSON_PAGE % (match.group(2), match.group(1)) if match else ""


def link_ancestry_people(db: Any) -> int:
    """
    Replace the ``_AMTID`` events of the people in ``db``, the incoming file's
    database, with web links. Return how many people got a link.

    An ID that cannot be read keeps its event, which the merge does not show.
    """
    changed = []
    done = set()
    for person in db.iter_people():
        handles = []
        for ref in person.get_event_ref_list():
            event = safe_get_event(db, ref.ref)
            if event is None or str(event.get_type()) != ANCESTRY_ID_TYPE:
                continue
            page = ancestry_page(event.get_description())
            if not page:
                continue
            handles.append(ref.ref)
            if any(url.get_path() == page for url in person.get_url_list()):
                continue
            link = Url()
            link.set_type(UrlType.WEB_HOME)
            link.set_path(page)
            link.set_description(_LINK_DESCRIPTION)
            person.add_url(link)
        if handles:
            # This also keeps the birth and death references in step.
            person.remove_handle_references("Event", handles)
            changed.append(person)
            done.update(handles)
    if changed:
        with DbTxn("", db) as trans:
            for person in changed:
                db.commit_person(person, trans)
            for handle in done:
                db.remove_event(handle, trans)
    return len(changed)
