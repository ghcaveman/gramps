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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

import os
import sys
import requests

API_KEY = os.environ.get("NARA_API_KEY", "").strip()
if not API_KEY:
    print("ERROR: NARA_API_KEY is not set.")
    sys.exit(1)

BASE_URL = "https://catalog.archives.gov/api/v2/records/search"
HEADERS = {
    "x-api-key": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# Well-known people with records in the National Archives Catalog, each
# under the name forms a family tree might hold for them.
test_queries = {
    "Alvin York": "Alvin York",
    "Alvin C. York": "Alvin Cullum York",
    "Ira Hayes": "Ira Hayes",
    "Ira H. Hayes": "Ira Hamilton Hayes",
    "Fiorello La Guardia": "Fiorello La Guardia",
    "Fiorello LaGuardia": "Fiorello LaGuardia",
    "John Basilone": "John Basilone",
}

for label, q in test_queries.items():
    resp = requests.get(
        BASE_URL,
        params={"q": q, "limit": 10},
        headers=HEADERS,
        timeout=20,
    )
    print(f"\n=== {label} [HTTP {resp.status_code}] ===")
    if not resp.text.strip().startswith("{"):
        print(f"  Unexpected HTML response for q={q!r}")
        continue
    data = resp.json()
    hits = data.get("body", {}).get("hits", {}).get("hits", [])
    print(f"  Hits returned: {len(hits)}")
    for h in hits:
        rec = h.get("_source", {}).get("record", {})
        naid = rec.get("naId")
        level = rec.get("levelOfDescription")
        title = rec.get("title")
        print(f"  - NAID {naid} [{level}]: {title}")
