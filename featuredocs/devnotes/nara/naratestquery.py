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
Search NARA for well-known people, to check that the API key and the catalog
work and to see how the form of a name changes what is found.

Run from the root of the gwizard_nara_merge repo, with NARA_API_KEY set:

    python featuredocs/devnotes/nara/naratestquery.py

Each name in NAMES costs one request, counted with GWizard's own NARA requests.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import sys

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
from gramps.gen.gwizard.gwizardnaramerge import NaraCatalogInterface

# Well-known people with records in the National Archives Catalog, under the
# name forms a family tree might hold for them.
NAMES = (
    "Alvin York",
    "Alvin Cullum York",
    "Ira Hayes",
    "Ira Hamilton Hayes",
    "Fiorello La Guardia",
    "Fiorello LaGuardia",
    "John Basilone",
)


def main() -> int:
    """Print the first records found for each name; return the exit code."""
    client = NaraCatalogInterface()
    if not client.api_key:
        print("NARA_API_KEY is not set.")
        return 1
    for name in NAMES:
        print(f"\n=== {name} ===")
        response = client.search_records(name, rows=10)
        if response is None:
            print("  No usable answer; the message above says why.")
            return 1
        hits = client.extract_hits(response)
        print(f"  Records returned: {len(hits)}")
        for hit in hits:
            record = hit.get("_source", {}).get("record", {})
            print(
                f"  - NAID {record.get('naId')} "
                f"[{record.get('levelOfDescription')}]: {record.get('title')}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
