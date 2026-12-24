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
Search NARA for people from a GEDCOM file the way the Multi-Archive Record
Scan does, and show which records it would keep and which it drops.

Run from the root of the gwizard_nara_merge repo, with NARA_API_KEY set:

    python featuredocs/devnotes/nara/nara_smoke_test.py TREE.ged I0001 I0002

The file is read with Gramps' own GEDCOM import, and the searching and
filtering are done by NaraSource, so this checks the code Gramps uses. Each
person costs one request, counted with GWizard's own NARA requests.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import argparse
import os
import re
import sys
from typing import Any

_REPO = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)
if os.path.isdir(os.path.join(_REPO, "build", "share")):
    os.environ.setdefault("GRAMPS_RESOURCES", os.path.join(_REPO, "build", "share"))

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_recordscan import query_for_person
from gramps.gen.gwizard.gwizardnaramerge import NaraCatalogInterface
from gramps.gen.lib import Person
from gramps.gen.user import User
from gramps.plugins.tool.gwizardnarasource import NaraSource


# ------------------------------------------------------------
#
# RecordingClient
#
# ------------------------------------------------------------
class RecordingClient(NaraCatalogInterface):
    """The NARA client, keeping every record it finds for the report."""

    def __init__(self) -> None:
        """Start with no records found."""
        super().__init__()
        self.found: dict[str, str] = {}

    def search_records(self, query: str, *args: Any, **kwargs: Any) -> Any:
        """Print the search, send it, and note the title of each record found."""
        years = f"{kwargs.get('start_year') or '*'} to {kwargs.get('end_year') or '*'}"
        print(f"  Search {query!r}, {years}")
        response = super().search_records(query, *args, **kwargs)
        for hit in self.extract_hits(response):
            record = self.parse_record(hit)
            self.found[str(record.get("naid") or "")] = str(record.get("title") or "")
        return response


def find_person(db: Any, person_id: str) -> Person | None:
    """
    Return the person with this ID, or None.

    The import may change the number of zeros in an ID (I0001 to I00001), so
    leading zeros are ignored.
    """

    def plain(text: str) -> str:
        """Return an ID without the zeros in front of its number."""
        return re.sub(r"(?<!\d)0+(?=\d)", "", text.strip("@").upper())

    wanted = plain(person_id)
    return next(
        (p for p in db.iter_people() if plain(p.get_gramps_id()) == wanted), None
    )


def report_person(db: Any, person_id: str) -> None:
    """
    Search for one person and print the records found.

    :raises RuntimeError: When NARA gives no usable answer.
    """
    person = find_person(db, person_id)
    if person is None:
        print(f"\n=== {person_id}: not in the file ===")
        return
    query = query_for_person(db, person)
    name = " ".join([query.given, query.middle, *query.surnames[:1]])
    print(f"\n=== {person_id} {' '.join(name.split())} ===")
    client = RecordingClient()
    source = NaraSource(client=client)
    if not source.wants_search(query):
        print("  Skipped: the scan would not search NARA for this person.")
        return
    kept = {match.key for match in source.search(query)}
    for naid, title in client.found.items():
        print(f"  [{'KEEP' if naid in kept else 'DROP'}] NAID {naid}: {title}")
    print(f"  {len(client.found)} found, {len(kept)} kept")


def main(argv: list[str] | None = None) -> int:
    """Search for each person named on the command line; return the exit code."""
    parser = argparse.ArgumentParser(
        description="Show which NARA records the record scan keeps for a person."
    )
    parser.add_argument("gedcom", help="GEDCOM file to read the people from")
    parser.add_argument("ids", nargs="+", help="IDs of the people, such as I0001")
    args = parser.parse_args(argv)

    ready, reason = NaraSource().available()
    if not ready:
        print(reason)
        return 1
    if not os.path.isfile(args.gedcom):
        print(f"File not found: {args.gedcom}")
        return 1
    db = import_as_dict(args.gedcom, User())
    if db is None:
        print(f"Could not read {args.gedcom}")
        return 1
    try:
        for person_id in args.ids:
            report_person(db, person_id)
    except RuntimeError as err:
        print(f"  Stopped: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
