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

import json
import os
import requests

API_KEY = os.environ.get("NARA_API_KEY", "").strip()
URL = "https://" + "catalog.archives.gov" + "/api/v2/records/search"
HEADERS = {
    "x-api-key": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
}

fixtures = {}
# naid_raw_fixtures.json has invented NAIDs, names and titles, so these
# NAIDs return nothing; list real NAIDs here to fetch fresh records.
for naid in ["900000101", "900000102", "900000103"]:
    resp = requests.get(URL, params={"naId": naid}, headers=HEADERS, timeout=20)
    hits = resp.json().get("body", {}).get("hits", {}).get("hits", [])
    if hits:
        fixtures[naid] = hits[0].get("_source", {}).get("record", {})

with open("naid_raw_fixtures.json", "w", encoding="utf-8") as f:
    json.dump(fixtures, f, indent=2)

print("Saved naid_raw_fixtures.json with NAIDs:", list(fixtures.keys()))
