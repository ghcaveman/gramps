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
Fetch NARA records by NAID and print a summary of each; with --out, also save
the raw records as JSON.

Run from the root of the gwizard_nara_merge repo, with NARA_API_KEY set:

    python featuredocs/devnotes/nara/create_naid_raw_fixtures.py NAID [NAID ...]
        [--out FILE]

The saved file has the layout of naid_raw_fixtures.json, the test data of
gwizard_nara_query_and_match_test.py. That file holds invented records:
replace the names, titles and NAIDs in a saved one before using it as test
data. Each NAID costs one request, counted with GWizard's own NARA requests.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import argparse
import json
import os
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
from gramps.gen.gwizard.gwizardnaramerge import NaraCatalogInterface

# Record fields printed as they are.
SUMMARY_FIELDS = (
    "naId",
    "title",
    "levelOfDescription",
    "inclusiveStartDate",
    "inclusiveEndDate",
    "scopeAndContentNote",
    "generalRecordsTypes",
)


def summary(record: dict[str, Any]) -> dict[str, Any]:
    """Return the main details of a raw record."""
    ancestors = record.get("ancestors") or []
    details = {field: record.get(field) for field in SUMMARY_FIELDS}
    details["recordGroupNumber"] = next(
        (a["recordGroupNumber"] for a in ancestors if a.get("recordGroupNumber")), None
    )
    details["seriesTitle"] = next(
        (a.get("title") for a in ancestors if a.get("levelOfDescription") == "series"),
        None,
    )
    details["digitalObjectCount"] = len(record.get("digitalObjects") or [])
    return details


def main(argv: list[str] | None = None) -> int:
    """Fetch, print and save the records asked for; return the exit code."""
    parser = argparse.ArgumentParser(description="Fetch NARA records by NAID.")
    parser.add_argument("naids", nargs="+", metavar="NAID")
    parser.add_argument("--out", help="JSON file to save the raw records in")
    args = parser.parse_args(argv)

    client = NaraCatalogInterface()
    if not client.api_key:
        print("NARA_API_KEY is not set.")
        return 1
    records: dict[str, Any] = {}
    for naid in args.naids:
        print(f"\n=== NAID {naid} ===")
        hit = client.fetch_record(naid)
        if hit is None:
            print("  Not found, or NARA gave no usable answer.")
            continue
        records[naid] = hit.get("_source", {}).get("record", {})
        print(json.dumps(summary(records[naid]), indent=2))
    if not records:
        return 1
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(records, handle, indent=2)
        print(f"\nSaved {len(records)} records in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
