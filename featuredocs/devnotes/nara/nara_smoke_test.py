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

import os
import sys
import requests

from gwizardnaraquerybuilder import (
    parse_gedcom_individuals,
    build_nara_queries,
    is_valid_nara_hit,
)

API_KEY = os.environ.get("NARA_API_KEY", "").strip()
if not API_KEY:
    print("ERROR: NARA_API_KEY is not set.")
    sys.exit(1)

# A GEDCOM file and the IDs of the people to search for, from the command line:
#   python nara_smoke_test.py family.ged I0001 I0002
GED_PATH = sys.argv[1] if len(sys.argv) > 1 else "gwizard_data_base.ged"
URL = "https://" + "catalog.archives.gov" + "/api/v2/records/search"
HEADERS = {
    "x-api-key": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
}

print("Endpoint:", URL)
inds = parse_gedcom_individuals(GED_PATH)
test_ids = sys.argv[2:]

for pid in test_ids:
    ind = inds[pid]
    queries = build_nara_queries(ind)
    print(f"\n=== {pid} {ind['names']} (queries: {[q['q'] for q in queries]}) ===")
    seen_naids = set()
    for params in queries:
        resp = requests.get(URL, params=params, headers=HEADERS, timeout=20)
        if resp.status_code != 200 or not resp.text.strip().startswith("{"):
            print(f"  [HTTP {resp.status_code}] URL={resp.url}")
            continue
        hits = resp.json().get("body", {}).get("hits", {}).get("hits", [])
        print(f"  Query {params['q']!r} -> {len(hits)} raw hits")
        for h in hits:
            rec = h.get("_source", {}).get("record", {})
            naid = str(rec.get("naId") or "")
            title = str(rec.get("title") or "")
            note = str(rec.get("scopeAndContentNote") or "")
            if naid in seen_naids:
                continue
            seen_naids.add(naid)
            kept = is_valid_nara_hit(title, ind, note)
            print(f"    [{'KEEP' if kept else 'DROP'}] NAID {naid}: {title}")
