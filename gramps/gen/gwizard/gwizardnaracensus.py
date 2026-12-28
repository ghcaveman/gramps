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
Find the page of the 1940 or 1950 US census a citation names.

The National Archives publishes the images of both censuses as open data
on Amazon S3, free and with no key (https://www.archives.gov/developer/),
outside its catalog and the catalog's monthly allowance of queries. They
are filed by enumeration district (ED), not by name, so the page is found
from what the citation says: "Year: 1940; Census Place: Springfield, Kent,
Ohio; Roll: m-t0627-03706; Page: 12A; Enumeration District: 51-615".

The images of a district are in page order but carry no page number, so the
page is worked out from its place in the district. It is a good guess, not
a certainty: the user looks at it, and can page to its neighbours.
"""

# ------------------------------------------------------------
#
# Standard Python modules
#
# ------------------------------------------------------------
from __future__ import annotations
import json
import logging
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple
from urllib.parse import quote, urlencode

# ------------------------------------------------------------
#
# Gramps modules
#
# ------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.const import USER_DATA, VERSION

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

BUCKET_URL = "https://nara-%s-census.s3.us-east-2.amazonaws.com/"
CENSUS_YEARS = ("1940", "1950")
TIMEOUT = 120
# Pages numbered from here on list people missed on the first visit; they
# are filmed after the last ordinary page.
FIRST_LATE_PAGE = {"1940": 61, "1950": 71}
INDEX_VERSION = 1

STATES = {
    "alabama": "al",
    "alaska": "ak",
    "american samoa": "as",
    "arizona": "az",
    "arkansas": "ar",
    "california": "ca",
    "colorado": "co",
    "connecticut": "ct",
    "delaware": "de",
    "district of columbia": "dc",
    "florida": "fl",
    "georgia": "ga",
    "guam": "gu",
    "hawaii": "hi",
    "idaho": "id",
    "illinois": "il",
    "indiana": "in",
    "iowa": "ia",
    "kansas": "ks",
    "kentucky": "ky",
    "louisiana": "la",
    "maine": "me",
    "maryland": "md",
    "massachusetts": "ma",
    "michigan": "mi",
    "minnesota": "mn",
    "mississippi": "ms",
    "missouri": "mo",
    "montana": "mt",
    "nebraska": "ne",
    "nevada": "nv",
    "new hampshire": "nh",
    "new jersey": "nj",
    "new mexico": "nm",
    "new york": "ny",
    "north carolina": "nc",
    "north dakota": "nd",
    "ohio": "oh",
    "oklahoma": "ok",
    "oregon": "or",
    "pennsylvania": "pa",
    "puerto rico": "pr",
    "rhode island": "ri",
    "south carolina": "sc",
    "south dakota": "sd",
    "tennessee": "tn",
    "texas": "tx",
    "utah": "ut",
    "vermont": "vt",
    "virgin islands": "vi",
    "virginia": "va",
    "washington": "wa",
    "west virginia": "wv",
    "wisconsin": "wi",
    "wyoming": "wy",
}

_YEAR_RE = re.compile(r"\b(19[45]0)\b")
_CENSUS_RE = re.compile(r"\bcensus\b", re.I)
_PLACE_RE = re.compile(r"\bCensus Place:\s*([^;]+)", re.I)
_ED_RE = re.compile(
    r"\b(?:enumeration district(?:\s*\(ED\))?|ED)\s*[:#]?\s*(\d{1,3}-\d{1,4}[A-Z]?)\b",
    re.I,
)
_PAGE_RE = re.compile(
    r"\b(?:page|sheet)(?:\s+number)?\s*[:#]?\s*(\d{1,3})\s*([AB])?\b", re.I
)
# What a county folder of the 1940 census ends in.
_COUNTY_ENDS = re.compile(r"-(?:county|parish|city|borough|municipality)$")


# ------------------------------------------------------------
#
# CensusPage
#
# ------------------------------------------------------------
class CensusPage(NamedTuple):
    """A page of the 1940 or 1950 census, as a citation names it."""

    year: str
    state: str
    county: str
    district: str
    page: str

    @property
    def key(self) -> str:
        """Return the page's record key, such as 1940/oh/kent/51-615/12A."""
        return "/".join(self)

    @classmethod
    def from_key(cls, key: str) -> CensusPage | None:
        """Return the page with this key, or None when it is not one."""
        parts = str(key or "").split("/")
        if len(parts) != 5 or parts[0] not in CENSUS_YEARS or not parts[3]:
            return None
        return cls(*parts)

    def title(self) -> str:
        """Return a readable name for the page."""
        place = ", ".join(
            part for part in (self.county.title(), self.state.upper()) if part
        )
        return _("%(year)s US census, %(place)s, ED %(district)s, page %(page)s") % {
            "year": self.year,
            "place": place,
            "district": self.district,
            "page": self.page,
        }


def _state_and_county(text: str) -> tuple[str, str]:
    """
    Return the state's abbreviation and the county in a citation's text.

    Ancestry gives "Census Place: town, county, state". Without that, the
    state is looked for by name, and the county is unknown.
    """
    found = _PLACE_RE.search(text)
    if found:
        parts = [part.strip() for part in found.group(1).split(",") if part.strip()]
        state = STATES.get(parts[-1].casefold(), "") if parts else ""
        return state, parts[-2].casefold() if state and len(parts) > 2 else ""
    # The archives' own address is no census place.
    text = re.sub(r"\bWashington,?\s+D\.?\s*C\b\.?", " ", text, flags=re.I).casefold()
    for name in sorted(STATES, key=len, reverse=True):
        if re.search(r"\b%s\b" % re.escape(name), text):
            county = re.search(r"([a-z. ]+?) county\b", text)
            return STATES[name], county.group(1).strip() if county else ""
    return "", ""


def read_census_page(title: str, page: str) -> CensusPage | None:
    """
    Return the 1940 or 1950 census page a citation names, from its source's
    title and its own page, or None when it is of something else or leaves
    out the state, the district or the page.
    """
    text = "%s; %s" % (title or "", page or "")
    if not _CENSUS_RE.search(text):
        return None
    year = _YEAR_RE.search(title or "") or _YEAR_RE.search(page or "")
    district = _ED_RE.search(page or "")
    number = _PAGE_RE.search(page or "")
    state, county = _state_and_county(text)
    if not (year and district and number and state):
        return None
    sheet = str(int(number.group(1)))
    if year.group(1) == "1940":
        # Each sheet has two sides, A and B; 1950 pages are just numbered.
        sheet += (number.group(2) or "A").upper()
    return CensusPage(
        year.group(1), state, county.replace("/", " "), district.group(1).upper(), sheet
    )


def page_index(year: str, page: str, count: int) -> int:
    """
    Return where a page should be among the ``count`` images of its
    district, counted from 0.

    1940 sheets are filmed 1A, 1B, 2A, ... from the first image; in 1950 a
    cover comes first, so page 3 is the fourth image.
    """
    found = re.match(r"(\d+)([AB]?)", page)
    if not found or count < 1:
        return 0
    number = int(found.group(1))
    if year == "1940":
        index = 2 * (number - 1) + (1 if found.group(2) == "B" else 0)
    else:
        index = number
    if index >= count and number < FIRST_LATE_PAGE[year]:
        LOG.debug("Page %s is past the %d images of its district", page, count)
    return max(0, min(index, count - 1))


# ------------------------------------------------------------
#
# CensusImages
#
# ------------------------------------------------------------
@dataclass
class CensusImages:
    """The images of a page's district, in order, and which one it should be."""

    page: CensusPage
    urls: list[str] = field(default_factory=list)
    sizes: list[int] = field(default_factory=list)
    index: int = 0


# ------------------------------------------------------------
#
# CensusClient
#
# ------------------------------------------------------------
class CensusClient:
    """Reads the National Archives' census buckets. For worker threads."""

    def __init__(
        self,
        opener: Callable[..., Any] | None = None,
        folder: str | None = None,
    ) -> None:
        """
        :param opener: Opens a request (urllib.request.urlopen by default).
        :param folder: Where the index of each state's 1950 districts is
            kept; the user's Gramps data folder by default.
        """
        self._open = opener or urllib.request.urlopen
        self.folder = folder or os.path.join(USER_DATA, "gwizard", "census")
        self._districts: dict[str, dict[str, list[str]]] = {}
        self._counties: dict[str, list[str]] = {}

    def _read(self, url: str) -> bytes:
        """Return what an address holds."""
        request = urllib.request.Request(
            url, headers={"User-Agent": "Gramps/%s (GWizard Citation Scan)" % VERSION}
        )
        with self._open(request, timeout=TIMEOUT) as response:
            return bytes(response.read())

    def _list(
        self, year: str, prefix: str, folders: bool = False
    ) -> list[tuple[str, int]]:
        """
        Return the (name, size) of everything in a bucket that starts with
        ``prefix``, or only the folders directly under it.
        """
        found: list[tuple[str, int]] = []
        token = ""
        while True:
            query = {"list-type": "2", "prefix": prefix}
            if folders:
                query["delimiter"] = "/"
            if token:
                query["continuation-token"] = token
            root = ET.fromstring(self._read(BUCKET_URL % year + "?" + urlencode(query)))
            token = ""
            for node in root:
                # Tags carry the S3 namespace: {http://...}Contents
                tag = node.tag.rpartition("}")[2]
                values = {
                    child.tag.rpartition("}")[2]: child.text or "" for child in node
                }
                if tag == "Contents" and not folders:
                    found.append((values["Key"], int(values.get("Size") or 0)))
                elif tag == "CommonPrefixes" and folders:
                    found.append((values["Prefix"], 0))
                elif tag == "NextContinuationToken":
                    token = node.text or ""
            if not token:
                return found

    def _images(self, year: str, folder: str) -> list[tuple[str, int]]:
        """Return the images in a folder, in order."""
        return sorted(
            (name, size)
            for name, size in self._list(year, folder.rstrip("/") + "/")
            if name.lower().endswith(".jpg")
        )

    # -----------------------------------------------------------------
    # 1940
    # -----------------------------------------------------------------
    def _county_folders(self, page: CensusPage) -> list[str]:
        """Return the 1940 folders that may be the page's county, best first."""
        base = "population-schedules/%s/" % page.state
        if page.state not in self._counties:
            self._counties[page.state] = [
                name for name, _size in self._list("1940", base, folders=True)
            ]

        def plain(name: str) -> str:
            """Return a county's name in letters only (Saint as St)."""
            name = re.sub(r"^saint\b", "st", name.casefold())
            return re.sub(r"[^a-z]", "", name)

        names = {
            folder: folder[len(base) :].strip("/")
            for folder in self._counties[page.state]
        }
        wanted = plain(re.sub(r"\s+(?:county|parish|city)$", "", page.county))
        if not wanted:
            # Only a state with one folder leaves no doubt.
            return list(names) if len(names) == 1 else []
        same = [
            folder
            for folder, name in names.items()
            if plain(_COUNTY_ENDS.sub("", name)) == wanted
        ]
        # Baltimore is a county and a city: the county is tried first.
        return sorted(same, key=lambda folder: not folder.endswith("-county/"))

    def _find_1940(self, page: CensusPage) -> list[tuple[str, int]]:
        """Return the images of a 1940 district."""
        for folder in self._county_folders(page):
            images = self._images("1940", folder + "ed/" + page.district)
            if images:
                return images
        return []

    # -----------------------------------------------------------------
    # 1950
    # -----------------------------------------------------------------
    def _districts_1950(self, state: str) -> dict[str, list[str]]:
        """
        Return the image folders of each 1950 district of a state.

        The archives' index of a state is tens of megabytes, so what is
        needed of it is kept in a small file after the first time.
        """
        if state in self._districts:
            return self._districts[state]
        path = os.path.join(self.folder, "1950-%s.json" % state)
        try:
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
            if saved["version"] == INDEX_VERSION and saved["districts"]:
                self._districts[state] = saved["districts"]
                return self._districts[state]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as err:
            LOG.warning("Ignoring unreadable census index %s: %s", path, err)
        raw = json.loads(
            self._read(BUCKET_URL % "1950" + "metadata/json/%s.json" % state)
        )
        districts: dict[str, list[str]] = {}
        waiting = [raw]
        while waiting:
            value = waiting.pop()
            if isinstance(value, list):
                waiting.extend(reversed(value))
            elif isinstance(value, dict):
                images = value.get("schedule_image")
                if "ed" not in value or not images:
                    waiting.extend(reversed(list(value.values())))
                    continue
                for one in images if isinstance(images, list) else [images]:
                    folder = str(one.get("folder") or "").strip("/")
                    folders = districts.setdefault(str(value["ed"]).upper(), [])
                    if folder and folder not in folders:
                        folders.append(folder)
        self._districts[state] = districts
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as handle:
                json.dump({"version": INDEX_VERSION, "districts": districts}, handle)
            os.replace(path + ".tmp", path)
        except OSError as err:
            LOG.warning("Could not save the census index %s: %s", path, err)
        return districts

    def _find_1950(self, page: CensusPage) -> list[tuple[str, int]]:
        """Return the images of a 1950 district."""
        images: list[tuple[str, int]] = []
        for folder in self._districts_1950(page.state).get(page.district, []):
            images.extend(self._images("1950", folder))
        return images

    def find(self, page: CensusPage) -> CensusImages | None:
        """
        Return the images of the page's district, or None when the archives
        have no such district. Raises when they cannot be reached.
        """
        images = self._find_1940(page) if page.year == "1940" else self._find_1950(page)
        if not images:
            return None
        return CensusImages(
            page,
            [BUCKET_URL % page.year + quote(name) for name, _size in images],
            [size for _name, size in images],
            page_index(page.year, page.page, len(images)),
        )
