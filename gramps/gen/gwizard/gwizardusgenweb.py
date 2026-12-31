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
USGenWeb cemetery transcriptions and county records implementation of the
GWizard import and merge framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from collections import deque
from dataclasses import dataclass, field
import hashlib
from html.parser import HTMLParser
import logging
import re
import time
from typing import Any, Callable
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import parser as dateparser
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Citation,
    Date,
    Event,
    EventRef,
    EventType,
    Name,
    Note,
    NoteType,
    Person,
    Place,
    PlaceName,
    PlaceRef,
    PlaceType,
    RepoRef,
    Repository,
    RepositoryType,
    Source,
    Surname,
    Url,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import PersonHandle
from .gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceThrottled,
    search_failure,
)
from .gwizardgedcom import GedGWizard
from .gwizardusgenwebnorm import STATE_POSTAL_CODES, county_of_place, normalize_state

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

USGENWEB_REPOSITORY_NAME = "The USGenWeb Project"
USGENWEB_SOURCE_TITLE = "USGenWeb Cemetery Inscriptions and Records"
USGENWEB_SOURCE_AUTHOR = "The USGenWeb Project Volunteers"
USGENWEB_SITE_URL = "https://www.usgenweb.org"
USGENWEB_ID_ATTRIBUTE = "USGenWeb ID"

_STATE_NAMES_BY_CODE = {code: name.title() for name, code in STATE_POSTAL_CODES.items()}

# The project's sites: the state projects and the USGenWeb Archives.
_USGENWEB_HOST = (
    r"(?:[a-z0-9-]+\.)*(?:usgenweb\.org|pagenweb\.org|wvgenweb\.org|wvgw\.net|"
    r"ohgenweb\.org|ilgenweb\.(?:org|net)|mogenweb\.org|ksgenweb\.org|"
    r"mngenweb\.(?:org|net)|usgwarchives\.(?:net|org))"
)
_USGENWEB_HOST_RE = re.compile(_USGENWEB_HOST, re.IGNORECASE)
_USGENWEB_URL_RE = re.compile(
    r"https?://" + _USGENWEB_HOST + r"(?=[/:\s]|$)[^\s\"'<>]*", re.IGNORECASE
)

# Home page of a county's site, by state: the addresses to try, in order.
# {county} is the county's name without spaces, {County} the same with its
# capitals. These follow the lists on the state projects' own pages.
COUNTY_HOME_PATTERNS: dict[str, tuple[str, ...]] = {
    "PA": ("https://{county}.pagenweb.org/", "https://www.{county}.pagenweb.org/"),
    "WV": ("https://www.wvgw.net/{county}/",),
    "OH": ("http://{county}.ohgenweb.org/",),
    "IL": ("http://{county}.ilgenweb.net/",),
    "MO": ("https://{county}.mogenweb.org/", "https://mogenweb.org/{county}/"),
    "KS": ("https://www.ksgenweb.org/KS{County}/",),
    "MN": ("http://{county}.mngenweb.net/",),
}
# Counties whose site is somewhere else.
COUNTY_HOMES: dict[tuple[str, str], str] = {
    ("PA", "chester"): "http://chester.pa-roots.com/",
    ("PA", "clarion"): "http://clarioncounty.info/",
    ("PA", "fulton"): "http://fulton.pa-roots.com/",
    ("PA", "tioga"): "http://www.joycetice.com/jmtindex.htm",
    ("PA", "venango"): "https://venango.pa.genwebs.org/",
}

# How a county's site is read. The sites are run by volunteers, so pages are
# asked for one at a time with a pause between them.
CRAWL_PAUSE = 0.5
MAX_COUNTY_PAGES = 300
MAX_DEPTH = 4
MAX_FAILURES = 5
# How long a county whose site did not open is not tried again (seconds).
NO_SITE_PAUSE = 600.0

_CEMETERY_LINK_RE = re.compile(
    r"cemet|cemt|\bcems?\b|/cem[^/]*/|graveyard|gravestone|tombstone|headstone|burial|"
    r"churchyard|inscription",
    re.IGNORECASE,
)
# On a county's home page, the links that lead to its cemetery list when that
# is not linked itself ("Archives", "Records").
_HUB_LINK_RE = re.compile(r"\b(?:archives?|records?|transcriptions?)\b", re.I)
MAX_HUBS = 8
_NOT_A_PAGE_RE = re.compile(
    r"\.(?:jpe?g|gif|png|bmp|tiff?|pdf|zip|docx?|xlsx?|mp3|wav|css|js)$", re.IGNORECASE
)


# ------------------------------------------------------------
#
# Identifier helpers
#
# ------------------------------------------------------------
def page_address(ident: str) -> str:
    """
    Return the address of the page an identifier made from an address names
    ("usgw:belmont.ohgenweb.org/a.html"), or '' for a single burial's.
    """
    rest = ident.strip().removeprefix("usgw:")
    if rest.startswith(("http://", "https://")):
        return rest
    return f"http://{rest}" if "." in rest.split("/")[0] else ""


def is_usgenweb_id(value: str) -> bool:
    """Check if value is a USGenWeb record ID or URL."""
    val = (value or "").strip()
    return val.startswith("usgw:") or bool(_USGENWEB_URL_RE.search(val))


def extract_usgenweb_id(text: str) -> str | None:
    """Extract a USGenWeb identifier or canonical URL."""
    val = (text or "").strip()
    if val.startswith("usgw:"):
        return val

    m = _USGENWEB_URL_RE.search(val)
    if m:
        url = m.group(0).rstrip(".,;")
        parsed = urlparse(url)
        path_frag = (parsed.netloc + parsed.path).strip("/")
        return f"usgw:{path_frag}"

    m_id = re.search(
        r"\bUSGenWeb\s*(?:ID|#|Record)?\s*[:#]?\s*(usgw:[^\s\"'<>]+|[\w-]+:[\w-]+)",
        val,
        re.IGNORECASE,
    )
    if m_id:
        return "usgw:" + m_id.group(1).removeprefix("usgw:").strip(".,;")

    return None


def get_usgenweb_id(person: Person) -> str | None:
    """Return the person's USGenWeb ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (USGENWEB_ID_ATTRIBUTE, "USGenWeb ID", "USGW ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def usgenweb_date_to_gramps(value: Any) -> Date:
    """Convert a cemetery date string into a Gramps Date."""
    date = Date()
    if not value:
        return date

    text = str(value).strip().strip(".,;")
    if not text or text.lower() in ("unknown", "unk", "?", "n/a"):
        return date

    # Formats: YYYY-MM-DD, MM/DD/YYYY, DD Mon YYYY, YYYY
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        date.set(calendar=Date.CAL_GREGORIAN, value=(d, m, y, False))
        return date

    m_us = re.match(r"^(\d{1,2})[-/ ](\d{1,2})[-/ ](\d{4})$", text)
    if m_us:
        m, d, y = int(m_us.group(1)), int(m_us.group(2)), int(m_us.group(3))
        if m > 12 >= d:
            m, d = d, m
        if not (1 <= m <= 12 and 1 <= d <= 31):
            m = d = 0
        date.set(calendar=Date.CAL_GREGORIAN, value=(d, m, y, False))
        return date

    m_my = re.match(r"^(\d{1,2})[-/](\d{4})$", text)
    if m_my:
        month, year = int(m_my.group(1)), int(m_my.group(2))
        month = month if month <= 12 else 0
        date.set(calendar=Date.CAL_GREGORIAN, value=(0, month, year, False))
        return date

    m_yr = re.match(r"^\b(\d{4})\b$", text)
    if m_yr:
        date.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, int(m_yr.group(1)), False))
        return date

    parsed = dateparser.parse(text)
    if not parsed.is_empty():
        return parsed

    return date


# ------------------------------------------------------------
#
# HTML Cemetery Table Parser
#
# ------------------------------------------------------------
class _PageReader(HTMLParser):
    """Collects a page's table rows, lines of text, links and title."""

    _BREAKS = frozenset(
        "p br li ul ol dl dt dd div tr td th table pre h1 h2 h3 h4 h5 h6 hr "
        "blockquote center".split()
    )

    def __init__(self) -> None:
        """Start with an empty page."""
        super().__init__()
        self.rows: list[list[str]] = []
        self.links: list[tuple[str, str]] = []
        self.title = ""
        self.base = ""
        self._text: list[str] = []
        # Open rows, innermost last: many of these pages nest their tables.
        self._open: list[list[list[str]]] = []
        self._link: tuple[str, list[str]] | None = None
        self._in_title = False
        self._skip = 0
        self._pre = 0

    @property
    def lines(self) -> list[str]:
        """The page's text, one entry for each line a reader sees."""
        lines = (" ".join(x.split()) for x in "".join(self._text).split("\n"))
        return [line for line in lines if line]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Note where rows, cells, links and lines begin."""
        values = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "base" and values.get("href"):
            self.base = str(values["href"])
        elif tag == "pre":
            self._pre += 1
        elif tag == "tr":
            self._open.append([])
        elif tag in ("td", "th"):
            if not self._open:
                self._open.append([])
            self._open[-1].append([])
        elif tag == "a" and values.get("href"):
            self._close_link()
            self._link = (str(values["href"]), [])
        elif tag in ("frame", "iframe") and values.get("src"):
            self.links.append((str(values["src"]), ""))
        elif tag == "area" and values.get("href"):
            self.links.append((str(values["href"]), str(values.get("alt") or "")))
        if tag in self._BREAKS:
            self._text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        """Keep what the closed element held."""
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "pre":
            self._pre = max(0, self._pre - 1)
        elif tag == "a":
            self._close_link()
        elif tag == "tr" and self._open:
            row = [" ".join("".join(cell).split()) for cell in self._open.pop()]
            if row:
                self.rows.append(row)
        if tag in self._BREAKS:
            self._text.append("\n")

    def handle_data(self, data: str) -> None:
        """Add text to whatever is open."""
        if self._skip:
            return
        if self._in_title:
            self.title += data
            return
        if self._open and self._open[-1]:
            self._open[-1][-1].append(data)
        if self._link is not None:
            self._link[1].append(data)
        self._text.append(data if self._pre else re.sub(r"\s+", " ", data))

    def _close_link(self) -> None:
        """Keep the open link, if there is one."""
        if self._link is not None:
            self.links.append((self._link[0], " ".join("".join(self._link[1]).split())))
            self._link = None


def read_page(text: str) -> _PageReader:
    """Read a page's HTML, or a plain text file, into its parts."""
    reader = _PageReader()
    if not re.search(r"<\s*(?:html|body|table|p|br|a|li|pre|td|frame)\b", text, re.I):
        reader._text.append(text)
        return reader
    try:
        reader.feed(text)
        reader.close()
    except Exception as err:
        LOG.warning("HTML parser error on cemetery page: %s", err)
    return reader


# ------------------------------------------------------------
#
# Burials written as lines of text
#
# ------------------------------------------------------------
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_YEAR = r"(?:1[5-9]|20)\d\d"
_DATE = (
    r"(?:\d{1,2}[-/]\d{1,2}[-/]"
    + _YEAR
    + r"|\d{1,2}[-/]"
    + _YEAR
    + r"|\d{1,2}[ -]"
    + _MONTH
    + r",?[ -]"
    + _YEAR
    + r"|"
    + _MONTH
    + r" \d{1,2},? "
    + _YEAR
    + r"|"
    + _MONTH
    + r",? "
    + _YEAR
    + r"|"
    + _YEAR
    + r")(?!\d)"
)
_BORN_RE = re.compile(r"\b(?:born|birth|b)\b[.:]?\s*(?:on |in )?(" + _DATE + ")", re.I)
_DIED_RE = re.compile(r"\b(?:died|death|d)\b[.:]?\s*(?:on |in )?(" + _DATE + ")", re.I)
_RANGE_RE = re.compile(
    r"(?<![\d/-])(" + _DATE + r")\s*(?:-+|\u2013|\u2014|\bto\b)\s*(" + _DATE + ")", re.I
)
_DEATH_ONLY_RE = re.compile(r"(?:^|\s)(?:-+|\u2013|\u2014)\s*(" + _DATE + ")", re.I)
_ENTRY_RE = re.compile(
    r"^\W*([A-Z][A-Za-z'\u2019.-]*(?: [A-Z][A-Za-z'\u2019.-]*){0,2}),\s*([A-Z].*)$"
)
# Where the given names of an entry end.
_AFTER_NAME_RE = re.compile(
    r"[\d,;:(\[=\u2013\u2014]|--| - |\b(?:born|birth|died|death|age|aged|wife|husband|"
    r"son|dau|daughter|infant|inf|child|children|mother|father|widow|consort|"
    r"h/o|w/o|s/o|d/o|co|and)\b|\b[bdm]\.|\b" + _MONTH + r"(?=\s*\d)",
    re.I,
)
_NOT_A_SURNAME_RE = re.compile(
    r"\b(?:county|cemetery|cemeteries|church|copyright|township|twp|section|page|"
    r"updated|submitted|transcribed|contributed|coordinator|society|road|street|"
    r"volume|book|january|february|march|april|june|july|august|september|"
    r"october|november|december)\b",
    re.I,
)
_STATE_NAMES = frozenset(
    "alabama alaska arizona arkansas california colorado connecticut delaware "
    "florida georgia hawaii idaho illinois indiana iowa kansas kentucky louisiana "
    "maine maryland massachusetts michigan minnesota mississippi missouri montana "
    "nebraska nevada ohio oklahoma oregon pennsylvania tennessee texas utah vermont "
    "virginia washington wisconsin wyoming england ireland scotland germany".split()
)


def parse_burial_line(line: str) -> dict[str, str] | None:
    """
    Read one burial written as "SURNAME, Given names, dates ...", or None.

    Only a line with a year is taken for a burial. A single date that is not
    said to be a birth or a death is left in the inscription.
    """
    match = _ENTRY_RE.match(line)
    if not match or len(line) > 600 or not re.search(r"\b" + _YEAR + r"\b", line):
        return None
    surname, rest = match.group(1), match.group(2)
    end = _AFTER_NAME_RE.search(rest)
    given = (rest[: end.start()] if end else rest).rstrip(" ,-")
    if (
        not given
        or len(given.split()) > 5
        or _NOT_A_SURNAME_RE.search(surname)
        or given.split()[0].lower() in _STATE_NAMES
    ):
        return None
    tail = rest[len(given) :]
    birth = death = ""
    if found := _BORN_RE.search(tail):
        birth = found.group(1)
    if found := _DIED_RE.search(tail):
        death = found.group(1)
    if not birth and not death:
        if found := _RANGE_RE.search(tail):
            birth, death = found.group(1), found.group(2)
        elif found := _DEATH_ONLY_RE.search(tail):
            death = found.group(1)
    return {
        "surname": surname,
        "given_name": given,
        "birth_date": birth,
        "death_date": death,
        "inscription": line.strip(),
    }


def parse_cemetery_html(
    html_text: str,
    source_url: str = "",
    default_cemetery: str = "",
    county: str = "",
    state: str = "",
) -> list[dict[str, Any]]:
    """
    Parse static HTML table or delimited text into structured burial entries.
    """
    if not html_text:
        return []
    return burials_on_page(
        read_page(html_text), source_url, default_cemetery, county, state
    )


def _header_columns(row: list[str]) -> dict[str, int]:
    """Return which column holds what, if a table's row is its heading."""
    columns: dict[str, int] = {}
    if len(row) < 2 or any(re.search(r"\d{4}", cell) for cell in row):
        return columns
    for idx, cell in enumerate(row):
        col = cell.lower()
        if "cemeter" in col:
            # "Cemetery Name" is not a person's name.
            key = "cemetery"
        elif any(k in col for k in ("last", "surname")):
            key = "last"
        elif any(k in col for k in ("first", "given")):
            key = "first"
        elif any(k in col for k in ("name", "deceased", "person")):
            key = "name"
        elif any(k in col for k in ("birth", "born")) or col in ("b.", "b"):
            key = "birth"
        elif any(k in col for k in ("death", "died")) or col in ("d.", "d"):
            key = "death"
        elif any(k in col for k in ("burial", "place")):
            key = "cemetery"
        elif any(
            k in col
            for k in ("inscript", "epitaph", "remark", "note", "comment", "military")
        ):
            key = "notes"
        else:
            continue
        columns.setdefault(key, idx)
    # One word alone can be in any row: a heading names two columns.
    return columns if len(columns) > 1 else {}


def _split_name(name: str) -> tuple[str, str]:
    """Split a whole name into surname and given names."""
    if "," in name:
        last, first = (part.strip() for part in name.split(",", 1))
        return last, first
    parts = name.split()
    if len(parts) > 1:
        return parts[-1], " ".join(parts[:-1])
    return name.strip(), ""


def burials_on_page(
    page: _PageReader,
    source_url: str = "",
    default_cemetery: str = "",
    county: str = "",
    state: str = "",
) -> list[dict[str, Any]]:
    """Return the burials in a page's tables, or else in its lines of text."""
    found: list[dict[str, str]] = []
    columns: dict[str, int] = {}
    for row in page.rows:
        header = _header_columns(row)
        if header:
            columns = header
            continue
        if not {"name", "last"} & set(columns) or len(row) < 2:
            continue
        cells = {key: row[idx] for key, idx in columns.items() if idx < len(row)}
        last, first = cells.get("last", ""), cells.get("first", "")
        if not last and not first:
            last, first = _split_name(cells.get("name", ""))
        if not (last or first) or not re.search(r"[A-Za-z]", last + first):
            continue
        found.append(
            {
                "surname": last,
                "given_name": first,
                "birth_date": cells.get("birth", ""),
                "death_date": cells.get("death", ""),
                "cemetery_name": cells.get("cemetery", ""),
                "inscription": cells.get("notes", ""),
            }
        )
    if not found:
        found = [entry for line in page.lines if (entry := parse_burial_line(line))]

    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in found:
        text = "|".join(
            (source_url, entry["surname"], entry["given_name"], entry["death_date"])
        )
        ident = "usgw:" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        # Two people of one name on a page are told apart by the whole entry.
        if ident in seen:
            text = "|".join((text, entry["birth_date"], entry["inscription"]))
            ident = "usgw:" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
            if ident in seen:
                continue
        seen.add(ident)
        records.append(
            {
                **entry,
                "identifier": ident,
                "cemetery_name": entry.get("cemetery_name") or default_cemetery,
                "county": county,
                "state": state,
                "url": source_url,
            }
        )
    return records


def _cemetery_name(link_text: str, title: str) -> str:
    """Name a page's cemetery by the link to it, or by the page's title."""
    for text in (link_text, title):
        name = " ".join(text.split()).strip(" -:|")
        if len(name) > 3 and re.search(r"[A-Za-z]{3}", name):
            if not re.fullmatch(
                r"(?:click )?(?:here|index|cemeter(?:y|ies)|transcriptions?|"
                r"tombstones?|burials?|view|list|home|next|back)",
                name,
                re.IGNORECASE,
            ):
                return name[:100]
    return ""


def _given_name_matches(wanted: str, given: str) -> bool:
    """Compare given names loosely: "John William" finds "John" and "J. W."."""
    if not wanted or not given or wanted.lower() in given.lower():
        return True
    first, other = (
        re.split(r"[\s.]+", name.strip().lower())[0] for name in (wanted, given)
    )
    return bool(first and other) and (
        first.startswith(other) or other.startswith(first)
    )


# ------------------------------------------------------------
#
# CountyCrawl
#
# ------------------------------------------------------------
@dataclass
class CountyCrawl:
    """
    How far the reading of one county's cemetery pages has got. It is kept, so
    that a search that was stopped, or that the site asked to wait, goes on
    from there, and the next person in the county needs no page again.
    """

    county: str
    state: str
    host: str = ""
    folder: str = ""
    # Address, link text, links away from the home page.
    queue: deque[tuple[str, str, int]] = field(default_factory=deque)
    seen: set[str] = field(default_factory=set)
    records: list[dict[str, Any]] = field(default_factory=list)
    pages: int = 0
    skipped: int = 0
    # Pages read only for the way to the cemetery list.
    hubs: int = 0


# Told the pages read, the pages known of and the burials found; returns
# False to stop.
CrawlProgress = Callable[[int, int, int], bool]


# ------------------------------------------------------------
#
# USGenWebInterface
#
# ------------------------------------------------------------
class USGenWebInterface:
    """Client for querying county-level USGenWeb cemetery archives."""

    def __init__(
        self, verify_ssl: bool | str | None = None, pause: float = CRAWL_PAUSE
    ) -> None:
        """Initialize the USGenWeb client."""
        self.headers = {
            "User-Agent": "Gramps-GWizard-USGenWeb/1.0",
            "Accept": "text/html,application/xhtml+xml,text/plain",
        }
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.pause = pause
        self._crawls: dict[str, CountyCrawl] = {}
        self._no_site: dict[str, tuple[float, str]] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_request = 0.0

    @staticmethod
    def county_homes(county: str, state: str) -> list[str]:
        """Return the addresses a county's site may have, likeliest first."""
        code = (state or "").strip().upper()
        name = re.sub(r"\s+county\b", "", county or "", flags=re.IGNORECASE)
        name = re.sub(r"[^A-Za-z0-9]", "", name)
        if not name:
            return []
        if (code, name.lower()) in COUNTY_HOMES:
            return [COUNTY_HOMES[code, name.lower()]]
        return [
            pattern.format(county=name.lower(), County=name[0].upper() + name[1:])
            for pattern in COUNTY_HOME_PATTERNS.get(code, ())
        ]

    def _get(self, url: str, timeout: int) -> Any:
        """Ask for an address, no sooner than the pause after the last one."""
        import requests

        wait = self._last_request + self.pause - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return requests.get(
                url, headers=self.headers, timeout=timeout, verify=self.verify_ssl
            )
        except requests.RequestException as err:
            LOG.warning("Failed to fetch USGenWeb page %s: %s", url, err)
            raise search_failure("USGenWeb", err=err) from err
        finally:
            self._last_request = time.monotonic()

    def _may_read(self, url: str) -> bool:
        """Return False for a page the site asks programs not to read."""
        parts = urlparse(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self._robots:
            rules: RobotFileParser | None = None
            try:
                resp = self._get(site + "/robots.txt", 15)
                if resp.status_code == 200:
                    rules = RobotFileParser()
                    rules.parse(resp.text.splitlines())
            except RuntimeError:
                rules = None
            self._robots[site] = rules
        rules = self._robots[site]
        return rules is None or rules.can_fetch(self.headers["User-Agent"], url)

    def fetch_page(self, url: str, timeout: int = 15) -> str:
        """
        Fetch raw HTML or text from a county USGenWeb page.

        Raises the shared search failure if the site does not answer or has
        no such page.
        """
        return self._fetch(url, timeout)[0]

    def _fetch(self, url: str, timeout: int = 15) -> tuple[str, str]:
        """Return a page's text and the address it was in the end found at."""
        resp = self._get(url, timeout)
        if resp.status_code != 200:
            LOG.warning("USGenWeb page %s: HTTP %s", url, resp.status_code)
            message = ""
            if resp.status_code in (404, 410):
                message = _("USGenWeb has no page at %s") % url
            raise search_failure("USGenWeb", status=resp.status_code, message=message)
        kind = str(resp.headers.get("Content-Type") or "text/html").lower()
        if "text" not in kind and "html" not in kind:
            return "", url
        final = resp.url if isinstance(resp.url, str) and resp.url else url
        return resp.text, final

    def _start_crawl(self, county: str, state: str, url: str) -> CountyCrawl:
        """Open the given page, or the county's site, to begin reading it."""
        crawl = CountyCrawl(county=county, state=state)
        # A page the user gives is a cemetery page or a list of them already.
        homes = [url] if url else self.county_homes(county, state)
        depth = 1 if url else 0
        if not homes:
            raise RuntimeError(
                _(
                    "The address of the USGenWeb site for this county is not known. "
                    "Paste the address of its cemetery page instead."
                )
            )
        failure: RuntimeError | None = None
        for home in homes:
            try:
                if not self._may_read(home):
                    raise RuntimeError(
                        _("%s asks programs not to read its pages.") % home
                    )
                text, final = self._fetch(home)
            except RecordSourceThrottled:
                raise
            except RuntimeError as err:
                failure = err
                continue
            parts = urlparse(final)
            crawl.host = parts.netloc.lower()
            crawl.folder = parts.path.rsplit("/", 1)[0].lower() + "/"
            crawl.seen.update((home, final))
            self._read(crawl, text, final, "", depth)
            if url and crawl.records:
                # One cemetery's page: its neighbours were not asked for.
                crawl.queue.clear()
            return crawl
        assert failure is not None
        if url:
            raise failure
        # Not RecordSourceNoAnswer: one county without a site must not make a
        # scan give up on every other county.
        raise RuntimeError(
            _(
                "The USGenWeb site for %(county)s County, %(state)s did not open: %(error)s"
            )
            % {"county": county, "state": state, "error": failure}
        ) from failure

    @staticmethod
    def _belongs(crawl: CountyCrawl, url: str) -> bool:
        """
        Return True for an address of the county's own pages: on its site, or
        on another of the project's sites with the county in the address.
        """
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or _NOT_A_PAGE_RE.search(parts.path):
            return False
        host, path = parts.netloc.lower(), parts.path.lower()
        slug = re.sub(r"[^a-z0-9]", "", crawl.county.lower())
        own_site = bool(slug) and slug in crawl.host
        if host.removeprefix("www.") == crawl.host.removeprefix("www."):
            # Some states keep every county on one site, each in its folder.
            return own_site or path.startswith(crawl.folder)
        if not slug or _USGENWEB_HOST_RE.fullmatch(host) is None:
            return False
        names = {slug, crawl.state.lower() + slug}
        if "usgwarchives" in host:
            # Its Pennsylvania counties are also written so: /pa/berksp/
            names.add(slug + "p")
        return slug in host.split(".") or any(
            part.lstrip("~") in names for part in path.split("/")
        )

    def _read(
        self, crawl: CountyCrawl, text: str, url: str, link: str, depth: int
    ) -> None:
        """Keep a page's burials and queue the cemetery pages it links to."""
        page = read_page(text)
        crawl.pages += 1
        crawl.records.extend(
            burials_on_page(
                page, url, _cemetery_name(link, page.title), crawl.county, crawl.state
            )
        )
        if depth >= MAX_DEPTH:
            return
        base = urljoin(url, page.base) if page.base else url
        folder = url.rsplit("/", 1)[0] + "/"
        for href, label in page.links:
            try:
                target = urldefrag(urljoin(base, href.strip()))[0]
                follow = self._belongs(crawl, target)
            except ValueError:
                continue
            if target in crawl.seen or not follow:
                continue
            crawl.seen.add(target)
            # From the home page only the cemetery links; from a list of
            # cemeteries also the pages beside or below it, which are often
            # named for the cemetery alone. The home page's other links, but
            # for its archives, are never cemeteries: they stay marked as seen.
            if _CEMETERY_LINK_RE.search(f"{label} {urlparse(target).path}") or (
                depth > 0 and target.startswith(folder)
            ):
                crawl.queue.append((target, label, depth + 1))
            elif depth == 0 and crawl.hubs < MAX_HUBS and _HUB_LINK_RE.search(label):
                # Read like the home page: only for its cemetery links.
                crawl.hubs += 1
                crawl.queue.append((target, label, 0))

    def _crawl(self, crawl: CountyCrawl, progress: CrawlProgress | None = None) -> None:
        """Read the county's queued pages until done, stopped or refused."""
        failures = 0
        while crawl.queue and crawl.pages < MAX_COUNTY_PAGES:
            if progress is not None and not progress(
                crawl.pages, crawl.pages + len(crawl.queue), len(crawl.records)
            ):
                return
            url, link, depth = crawl.queue[0]
            try:
                if self._may_read(url):
                    text, final = self._fetch(url)
                    self._read(crawl, text, final, link, depth)
                failures = 0
            except RecordSourceThrottled:
                # The page stays queued for when the site allows it again.
                raise
            except RecordSourceNoAnswer:
                failures += 1
                if failures >= MAX_FAILURES:
                    raise
                crawl.skipped += 1
            except RuntimeError:
                # A link to a page that is gone.
                crawl.skipped += 1
            crawl.queue.popleft()

    def search_county_records(
        self,
        surname: str = "",
        given_name: str = "",
        state: str = "",
        county: str = "",
        url: str = "",
        page_html: str = "",
        limit: int = 50,
        progress: CrawlProgress | None = None,
    ) -> list[dict[str, Any]]:
        """
        Search a county's cemetery pages, or the page at ``url`` and the ones
        it links to. Each county is read once and then searched in memory.

        :param progress: Called before each page; return False to stop. What
            was read is searched, and the next search reads on from there.
        """
        if page_html:
            records = parse_cemetery_html(
                page_html, source_url=url, county=county, state=state
            )
        else:
            key = url or f"{state}|{county}".lower()
            crawl = self._crawls.get(key)
            if crawl is None:
                until, message = self._no_site.get(key, (0.0, ""))
                if message and time.monotonic() < until:
                    raise RuntimeError(message)
                try:
                    crawl = self._start_crawl(county, state, url)
                except (RecordSourceThrottled, RecordSourceNoAnswer):
                    raise
                except RuntimeError as err:
                    self._no_site[key] = (time.monotonic() + NO_SITE_PAUSE, str(err))
                    raise
                self._crawls[key] = crawl
            self._crawl(crawl, progress)
            records = crawl.records
            if not records and not crawl.queue:
                # Not the same as finding nobody of that name.
                raise RuntimeError(
                    _(
                        "No burials could be read from %(site)s (%(pages)d pages "
                        "read). If you know a page of it that lists burials, "
                        "paste its address."
                    )
                    % {"site": url or crawl.host, "pages": crawl.pages}
                )

        # Several, such as a maiden and a married name: "Smith, Jones".
        wanted = [name for part in surname.lower().split(",") if (name := part.strip())]
        found = [
            rec
            for rec in records
            if not wanted
            or any(name in str(rec.get("surname") or "").lower() for name in wanted)
        ]
        found = [
            rec
            for rec in found
            if _given_name_matches(given_name.strip(), str(rec.get("given_name") or ""))
        ]
        # A surname that only contains the one searched for comes after.
        found.sort(key=lambda rec: str(rec.get("surname") or "").lower() not in wanted)
        return found[:limit]

    def pages_left(self, state: str = "", county: str = "", url: str = "") -> int:
        """Return how many known pages of a county have not been read."""
        crawl = self._crawls.get(url or f"{state}|{county}".lower())
        return len(crawl.queue) if crawl is not None else 0

    @staticmethod
    def detect_tree_counties(
        db: DbWriteBase, target_handle: PersonHandle | None = None
    ) -> list[tuple[str, str]]:
        """
        Return the (county, state) pairs of the tree's places, or of a
        person's events: where they were buried and died first.
        """
        found: dict[tuple[str, str], None] = {}

        def inspect_place_handle(pl_handle: str | None) -> None:
            if not pl_handle:
                return
            pl = db.get_place_from_handle(pl_handle)
            if not pl:
                return
            county_name = ""
            state_name = ""

            curr: Place | None = pl
            while curr:
                ptype = curr.get_type()
                pname = curr.get_name().get_value()
                if ptype == PlaceType.COUNTY or "county" in pname.lower():
                    clean_c = re.sub(
                        r"\s+county\b", "", pname, flags=re.IGNORECASE
                    ).strip()
                    if not county_name:
                        county_name = clean_c
                elif ptype == PlaceType.STATE or len(pname.strip()) == 2:
                    if not state_name:
                        state_name = pname.strip()

                refs = curr.get_placeref_list()
                if refs:
                    curr = db.get_place_from_handle(refs[0].ref)
                else:
                    curr = None

            if county_name and state_name:
                state = normalize_state(state_name)
                found.setdefault((county_name.title(), state))
                return
            # A place with its whole name in one: "Reading, Berks, Pennsylvania".
            named = county_of_place(place_displayer.display(db, pl))
            if named:
                found.setdefault((named[1], named[0]))

        if target_handle:
            person = db.get_person_from_handle(target_handle)
            if person:
                events = [
                    db.get_event_from_handle(ref.ref)
                    for ref in person.get_event_ref_list()
                ]
                order = {EventType.BURIAL: 0, EventType.DEATH: 1}
                events.sort(key=lambda ev: order.get(int(ev.get_type()), 2))
                for ev in events:
                    inspect_place_handle(ev.get_place_handle())
        else:
            for pl_h in db.iter_place_handles():
                inspect_place_handle(pl_h)
                if len(found) >= 20:
                    break

        return list(found) if target_handle else sorted(found)


# ------------------------------------------------------------
#
# USGenWebGWizard
#
# ------------------------------------------------------------
class USGenWebGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging USGenWeb county cemetery
    inscriptions into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the USGenWebGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the USGenWeb query."""
        surname = str(kwargs.get("surname", "") or kwargs.get("last_name", "")).strip()
        records_data = kwargs.get("records_data")
        page_html = kwargs.get("page_html")
        page_url = str(kwargs.get("page_url", "") or kwargs.get("url", "")).strip()

        if not surname and records_data is None and not page_html and not page_url:
            LOG.error(
                "A surname, records data, or county page URL is required for USGenWeb merge."
            )
            return False

        self.context["surname"] = surname
        self.context["given_name"] = str(
            kwargs.get("given_name", "") or kwargs.get("first_name", "")
        ).strip()
        self.context["county"] = str(kwargs.get("county", "")).strip()
        self.context["state"] = str(kwargs.get("state", "")).strip()
        self.context["page_url"] = page_url
        self.context["page_html"] = page_html
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load cemetery records into an in-memory staging database."""
        client: USGenWebInterface = self.context.get("client") or USGenWebInterface()

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")

        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        else:
            records = client.search_county_records(
                surname=self.context.get("surname", ""),
                given_name=self.context.get("given_name", ""),
                state=self.context.get("state", ""),
                county=self.context.get("county", ""),
                url=self.context.get("page_url", ""),
                page_html=self.context.get("page_html", ""),
                limit=50,
            )

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load USGenWeb Records"), source_db) as trans:
            # Shared Repository
            repo = Repository()
            repo.set_name(USGENWEB_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            url_obj = Url()
            url_obj.set_path(USGENWEB_SITE_URL)
            url_obj.set_description(USGENWEB_REPOSITORY_NAME)
            repo.add_url(url_obj)
            repo_handle = source_db.add_repository(repo, trans)

            # Shared Source
            st = self.context.get("state") or ""
            co = self.context.get("county") or ""
            source_title = (
                f"{co} County, {st} Cemetery Inscriptions (USGenWeb)"
                if (co and st)
                else USGENWEB_SOURCE_TITLE
            )

            source = Source()
            source.set_title(source_title)
            source.set_author(USGENWEB_SOURCE_AUTHOR)
            r_ref = RepoRef()
            r_ref.ref = repo_handle
            source.add_repo_reference(r_ref)
            source_handle = source_db.add_source(source, trans)

            place_cache: dict[str, str] = {}

            def get_or_create_place_hierarchy(
                cemetery: str, county_name: str, state_name: str
            ) -> str | None:
                key = f"{cemetery}|{county_name}|{state_name}".strip()
                if not key or key == "||":
                    return None
                state_name = _STATE_NAMES_BY_CODE.get(state_name, state_name)
                if key in place_cache:
                    return place_cache[key]

                # Country
                us_h: str | None = None
                for pl_h in source_db.iter_place_handles():
                    pl = source_db.get_place_from_handle(pl_h)
                    if pl and pl.get_name().get_value() == "United States":
                        us_h = pl_h
                        break
                if not us_h:
                    us_p = Place()
                    us_p.set_type(PlaceType(PlaceType.COUNTRY))
                    us_pn = PlaceName()
                    us_pn.set_value("United States")
                    us_p.set_name(us_pn)
                    us_h = source_db.add_place(us_p, trans)

                # State
                st_h: str | None = None
                if state_name:
                    for pl_h in source_db.iter_place_handles():
                        pl = source_db.get_place_from_handle(pl_h)
                        if (
                            pl
                            and pl.get_type() == PlaceType.STATE
                            and pl.get_name().get_value() == state_name
                        ):
                            st_h = pl_h
                            break
                    if not st_h:
                        st_p = Place()
                        st_p.set_type(PlaceType(PlaceType.STATE))
                        st_pn = PlaceName()
                        st_pn.set_value(state_name)
                        st_p.set_name(st_pn)
                        if us_h:
                            pref = PlaceRef()
                            pref.ref = us_h
                            st_p.set_placeref_list([pref])
                        st_h = source_db.add_place(st_p, trans)

                # County
                co_h: str | None = None
                if county_name:
                    c_display = (
                        f"{county_name} County"
                        if "county" not in county_name.lower()
                        else county_name
                    )
                    for pl_h in source_db.iter_place_handles():
                        pl = source_db.get_place_from_handle(pl_h)
                        if (
                            pl
                            and pl.get_type() == PlaceType.COUNTY
                            and pl.get_name().get_value() == c_display
                        ):
                            co_h = pl_h
                            break
                    if not co_h:
                        co_p = Place()
                        co_p.set_type(PlaceType(PlaceType.COUNTY))
                        co_pn = PlaceName()
                        co_pn.set_value(c_display)
                        co_p.set_name(co_pn)
                        if st_h:
                            pref = PlaceRef()
                            pref.ref = st_h
                            co_p.set_placeref_list([pref])
                        co_h = source_db.add_place(co_p, trans)

                # Cemetery
                enclosing = co_h or st_h or us_h
                if not cemetery:
                    if enclosing:
                        place_cache[key] = enclosing
                    return enclosing
                cem_p = Place()
                cem_p.set_type(PlaceType((PlaceType.CUSTOM, "Cemetery")))
                cem_pn = PlaceName()
                cem_pn.set_value(cemetery)
                cem_p.set_name(cem_pn)
                if enclosing:
                    pref = PlaceRef()
                    pref.ref = enclosing
                    cem_p.set_placeref_list([pref])
                cem_h = source_db.add_place(cem_p, trans)

                place_cache[key] = cem_h
                return cem_h

            for rec in records:
                person = Person()
                name_obj = Name()

                given = str(rec.get("given_name") or "").strip()
                surn = str(rec.get("surname") or "").strip()

                name_obj.set_first_name(given)
                if surn:
                    s_obj = Surname()
                    s_obj.set_surname(surn)
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Citation
                ident = str(rec.get("identifier") or "").strip()
                page_url = str(rec.get("url") or "").strip()
                citation = Citation()
                citation.set_reference_handle(source_handle)
                citation.set_page(page_url or ident or _("County Transcription"))
                citation.set_date_object(Today())
                cit_handle = source_db.add_citation(citation, trans)
                person.add_citation(cit_handle)

                # Inscription Note
                inscr = str(rec.get("inscription") or "").strip()
                if inscr:
                    note = Note()
                    note.set_type(NoteType(NoteType.TRANSCRIPT))
                    note.set(inscr)
                    note_h = source_db.add_note(note, trans)
                    citation.add_note(note_h)
                    source_db.commit_citation(citation, trans)

                # Birth Event
                b_date = usgenweb_date_to_gramps(rec.get("birth_date"))
                if not b_date.is_empty():
                    b_evt = Event()
                    b_evt.set_type(EventType(EventType.BIRTH))
                    b_evt.set_date_object(b_date)
                    b_evt.add_citation(cit_handle)
                    b_h = source_db.add_event(b_evt, trans)
                    b_ref = EventRef()
                    b_ref.ref = b_h
                    person.set_birth_ref(b_ref)

                # Death Event
                d_date = usgenweb_date_to_gramps(rec.get("death_date"))
                if not d_date.is_empty():
                    d_evt = Event()
                    d_evt.set_type(EventType(EventType.DEATH))
                    d_evt.set_date_object(d_date)
                    d_evt.add_citation(cit_handle)
                    d_h = source_db.add_event(d_evt, trans)
                    d_ref = EventRef()
                    d_ref.ref = d_h
                    person.set_death_ref(d_ref)

                # Burial Event & Cemetery Place
                cem_name = str(rec.get("cemetery_name") or "").strip()
                co_val = str(rec.get("county") or "").strip()
                st_val = str(rec.get("state") or "").strip()

                bur_evt = Event()
                bur_evt.set_type(EventType(EventType.BURIAL))

                pl_h = get_or_create_place_hierarchy(cem_name, co_val, st_val)
                if pl_h:
                    bur_evt.set_place_handle(pl_h)
                bur_evt.add_citation(cit_handle)
                bur_h = source_db.add_event(bur_evt, trans)
                bur_ref = EventRef()
                bur_ref.ref = bur_h
                person.add_event_ref(bur_ref)

                # ID and URL attributes
                if ident:
                    attr = Attribute()
                    attr.set_type(
                        AttributeType((AttributeType.CUSTOM, USGENWEB_ID_ATTRIBUTE))
                    )
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if page_url:
                    u_obj = Url()
                    u_obj.set_path(page_url)
                    u_obj.set_description(_("USGenWeb Cemetery Record"))
                    person.add_url(u_obj)

                p_handle = source_db.add_person(person, trans)
                person.handle = p_handle
                persons_created.append(person)

        display_name = f"USGenWeb: {self.context.get('surname') or 'Cemeteries'}"
        self.context["source_title"] = display_name
        self.context["gedcom_path"] = display_name
        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply the resolutions, with the record's ID when its row is chosen."""
        return self.apply_with_id("usgenweb_id", USGENWEB_ID_ATTRIBUTE, **kwargs)
