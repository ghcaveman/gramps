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
Library of Congress Chronicling America historic newspapers implementation
of the GWizard import and merge framework.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import copy
import logging
import mimetypes
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Person,
    Name,
    Surname,
    Date,
    Event,
    EventRef,
    EventRoleType,
    EventType,
    Citation,
    Source,
    Repository,
    RepositoryType,
    RepoRef,
    SourceMediaType,
    Media,
    MediaRef,
    Note,
    NoteType,
    SrcAttribute,
    Url,
    UrlType,
)
from gramps.gen.datehandler import parser as dateparser
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.utils.file import create_checksum, media_path, relative_path
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.types import (
    CitationHandle,
    MediaHandle,
    PersonHandle,
    RepositoryHandle,
)

# -------------------------------------------------------------------------
#
# Local imports
#
# -------------------------------------------------------------------------
from .gwizard_filemerge_media import base_path_configured
from .gwizard_filemerge_medianaming import person_media_filename, place_file
from .gwizard_filemerge_recordscan import search_failure
from .gwizardlocpages import page_number
from .gwizardlocmatch import Candidate, candidates_from_record, extract_year_from_text
from .gwizardgedcom import GedGWizard
from .gwizardlocusage import (
    KIND_IMAGE,
    KIND_PAGE,
    KIND_SEARCH,
    LOC_REQUESTS_PER_MINUTE,
    LocUsage,
    shared_usage,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

LOC_REPOSITORY_NAME = "Library of Congress, Chronicling America"
LOC_REPOSITORY_URL = "https://chroniclingamerica.loc.gov"
LOC_REPOSITORY_ADDRESS = "101 Independence Ave SE, Washington, DC 20540, USA"
LCCN_ATTRIBUTE = "LCCN"
LOC_URL_ATTRIBUTE = "LOC_URL"
LOC_MEDIA_FOLDER = "LibraryOfCongress"

IMAGE_NEW = "new"
IMAGE_IN_TREE = "in_tree"
IMAGE_LINKED = "linked"


# ------------------------------------------------------------
#
# Helper functions
#
# ------------------------------------------------------------
def format_size(bytes_count: int) -> str:
    """Format a byte size into human readable string (e.g. 1.2 MB)."""
    if bytes_count <= 0:
        return ""
    if bytes_count < 1024:
        return f"{bytes_count} B"
    if bytes_count < 1024 * 1024:
        return f"{bytes_count / 1024:.1f} KB"
    return f"{bytes_count / (1024 * 1024):.1f} MB"


def _clean_words(text: str) -> list[str]:
    """Split text into clean word tokens."""
    return [w.strip(".,'\"();:[]") for w in text.split() if any(c.isalpha() for c in w)]


def parse_loc_date(date_str: str) -> Date | None:
    """Parse a date string (YYYY-MM-DD or YYYY) into a Gramps Date object."""
    date_str = (date_str or "").strip()
    if not date_str:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", date_str)
    if m:
        dt = Date()
        dt.set_yr_mon_day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return dt
    year = extract_year_from_text(date_str)
    if year:
        dt = Date()
        dt.set_year(year)
        return dt
    try:
        return dateparser.parse(date_str)
    except Exception:
        return None


# ------------------------------------------------------------
#
# LocCatalogInterface
#
# ------------------------------------------------------------
class LocCatalogInterface:
    """Client for the Library of Congress Chronicling America collections API."""

    DEFAULT_BASE_URL = "https://www.loc.gov"
    COLLECTION_ENDPOINT = "/collections/chronicling-america/"
    # loc.gov allows 20 JSON requests a minute; going over blocks the client
    # for an hour. Every client in Gramps shares this pace.
    MIN_GAP_SECONDS = 60.0 / LOC_REQUESTS_PER_MINUTE + 0.1
    _pace_lock = threading.Lock()
    _last_request = 0.0

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
        usage: LocUsage | None = None,
        timeout: int = 45,
    ) -> None:
        """
        Initialize the Library of Congress API client.

        :param base_url: Base URL of loc.gov.
        :param verify_ssl: SSL certificate verification flag or CA bundle path.
        :param usage: Usage counter instance (shared_usage() by default).
        :param timeout: Network request timeout in seconds.
        """
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.usage = usage if usage is not None else shared_usage()
        self.timeout = timeout
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-LOC/1.0 (https://gramps-project.org)",
        }
        self.session = requests.Session()
        # Why the latest search returned None (see search_failure).
        self.last_failure: RuntimeError | None = None

    def _pace(self) -> bool:
        """
        Wait until a request is allowed. Returns False, without waiting,
        while loc.gov's block for going over its rate limit is on: a request
        then would only extend the block.
        """
        if self.usage.blocked():
            LOG.warning("Library of Congress rate limit block is on; not requesting")
            return False
        cls = LocCatalogInterface
        with cls._pace_lock:
            wait = cls._last_request + self.MIN_GAP_SECONDS - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            cls._last_request = time.monotonic()
        return True

    def _get_json(self, url: str, params: dict[str, Any], kind: str) -> Any:
        """
        Send one paced GET to loc.gov and return its JSON, or None. A 429 or
        a CAPTCHA page in place of JSON is recorded as a rate-limit block.
        """
        self.last_failure = None
        if not self._pace():
            self.last_failure = search_failure(
                "Library of Congress", 429, until=self.usage.blocked_until()
            )
            return None
        resp = self.session.get(
            url,
            headers=self.headers,
            params=params,
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        status = resp.status_code
        ctype = str(resp.headers.get("Content-Type") or "")
        if status == 200 and "html" in ctype.lower():
            status = 429
        self.usage.record(kind, status, resp.headers)
        if status != 200:
            LOG.warning("LOC request failed (HTTP %s): %s", status, resp.text[:200])
            self.last_failure = search_failure(
                "Library of Congress", status, until=self.usage.blocked_until()
            )
            return None
        return resp.json()

    def search_pages(
        self,
        query: str,
        start_year: str = "",
        end_year: str = "",
        state: str = "",
        city: str = "",
        newspaper_title: str = "",
        rows: int = 20,
        page: int = 1,
        ops: str = "PHRASE",
    ) -> dict[str, Any] | None:
        """
        Search digitized newspaper pages in Chronicling America.

        :param query: Search query words or phrase.
        :param start_year: Starting publication year (e.g. '1860' or '1860-01-01').
        :param end_year: Ending publication year (e.g. '1865' or '1865-12-31').
        :param state: U.S. State filter.
        :param city: City filter.
        :param newspaper_title: Newspaper publication title filter.
        :param rows: Number of results to return per page.
        :param page: Page number of results.
        :param ops: Query operator ('PHRASE', 'AND', 'OR', '~5', '~10').
        :returns: Parsed JSON response dictionary or None on failure.
        """
        endpoint = f"{self.base_url}{self.COLLECTION_ENDPOINT}"
        params: dict[str, Any] = {
            "fo": "json",
            "dl": "page",
            "searchType": "advanced",
            "qs": query.strip(),
            "ops": ops,
            "c": rows,
            "sp": page,
            "at": "results,pagination",
        }

        if start_year:
            s_yr = start_year.strip()
            params["start_date"] = s_yr if "-" in s_yr else f"{s_yr}-01-01"
        if end_year:
            e_yr = end_year.strip()
            params["end_date"] = e_yr if "-" in e_yr else f"{e_yr}-12-31"
        if state:
            params["location_state"] = state.strip().lower()
        if city:
            params["location_city"] = city.strip().lower()
        if newspaper_title:
            params["partof_title"] = newspaper_title.strip().lower()

        try:
            return self._get_json(endpoint, params, KIND_SEARCH)
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error querying Chronicling America: %s", err)
            self.last_failure = search_failure("Library of Congress", err=err)
            return None

    def fetch_page(self, url_or_id: str) -> dict[str, Any] | None:
        """
        Retrieve resource metadata for a specific newspaper page.

        :param url_or_id: Full resource URL or item path.
        :returns: Parsed JSON dictionary or None.
        """
        url = url_or_id.strip()
        if not url.startswith("http"):
            url = f"{self.base_url}/{url.lstrip('/')}"
        params = {"fo": "json"}
        try:
            return self._get_json(url, params, KIND_PAGE)
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error fetching LOC page resource %s: %s", url, err)
            return None

    @staticmethod
    def extract_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract the list of result item dicts from a search response."""
        if not isinstance(response, dict):
            return []
        results = response.get("results")
        if isinstance(results, list):
            return [r for r in results if isinstance(r, dict)]
        items = response.get("items")
        if isinstance(items, list):
            return [i for i in items if isinstance(i, dict)]
        return []

    @staticmethod
    def parse_record(hit: dict[str, Any]) -> dict[str, Any]:
        """
        Normalize a LOC Chronicling America search result or resource dict
        into a consistent data structure.
        """
        title = str(hit.get("title") or "").strip()
        date_str = str(hit.get("date") or "").strip()
        year = extract_year_from_text(date_str)

        lccns = hit.get("number_lccn") or []
        lccn = str(lccns[0]) if lccns else ""
        if not lccn:
            m = re.search(r"/(sn\d{8,10})/", hit.get("url") or "")
            if m:
                lccn = m.group(1)

        partof_title = hit.get("partof_title") or []
        newspaper_title = (
            str(partof_title[0]).strip().rstrip(".") if partof_title else ""
        )
        if not newspaper_title and title:
            m_title = re.search(r"of\s+(.+?)\s*\([^)]*\)", title)
            if m_title:
                newspaper_title = m_title.group(1).strip()
            else:
                newspaper_title = title.split(",", 1)[0].strip()

        web_url = str(hit.get("url") or "").strip()
        if web_url.startswith("http:"):
            web_url = "https:" + web_url[5:]

        p_num = hit.get("shelf_id") or hit.get("number_page")
        if isinstance(p_num, list) and p_num:
            p_val = page_number(str(p_num[0]), 0)
        elif p_num is not None:
            p_val = page_number(str(p_num), 0)
        else:
            p_val = page_number(title, 0)

        cities = [
            str(c).strip() for c in (hit.get("location_city") or []) if str(c).strip()
        ]
        counties = [
            str(c).strip() for c in (hit.get("location_county") or []) if str(c).strip()
        ]
        states = [
            str(s).strip() for s in (hit.get("location_state") or []) if str(s).strip()
        ]

        raw_images = hit.get("image_url") or []
        if isinstance(raw_images, str):
            raw_images = [raw_images]
        image_urls: list[str] = []
        for img in raw_images:
            if isinstance(img, str) and (
                img.endswith(".jpg") or "/image-services/iiif/" in img
            ):
                image_urls.append(img.split("#")[0])

        best_image = ""
        thumb_image = ""
        if image_urls:
            thumb_image = image_urls[0]
            for img in image_urls:
                if "pct:12.5" in img or "pct:25" in img or "pct:50" in img:
                    best_image = img
                    break
            if not best_image:
                best_image = image_urls[-1]
            if not thumb_image:
                thumb_image = image_urls[0]

        descriptions = [
            str(d).strip() for d in (hit.get("description") or []) if str(d).strip()
        ]
        # The page's OCR text, when loc.gov includes it with the result.
        raw_full = hit.get("full_text") or []
        if isinstance(raw_full, str):
            raw_full = [raw_full]
        full_text = [str(t) for t in raw_full if str(t).strip()]

        digital_objects: list[dict[str, Any]] = []
        if best_image:
            digital_objects.append(
                {
                    "object_id": f"{lccn}_{date_str}_p{p_val}",
                    # Search results give small images, too small to read.
                    "url": full_size_image(best_image),
                    "mime_type": "image/jpeg",
                    "description": f"{newspaper_title}, {date_str}, Page {p_val}",
                    "filename": f"{lccn}_{date_str.replace('-', '')}_p{p_val}_full.jpg",
                    "size": 0,
                }
            )

        rec_id = f"{lccn}/{date_str}/p{p_val}" if (lccn and date_str) else web_url

        return {
            "id": rec_id,
            "lccn": lccn,
            "title": title or f"{newspaper_title}, {date_str}",
            "newspaper_title": newspaper_title,
            "date": date_str,
            "date_str": date_str,
            "year": year,
            "page": p_val,
            "city": cities,
            "county": counties,
            "state": states,
            "web_url": web_url,
            "image_url": best_image,
            "thumbnail_url": thumb_image,
            "ocr_text": descriptions,
            "description": descriptions,
            "full_text": full_text,
            "digital_objects": digital_objects,
        }


# ------------------------------------------------------------
#
# Pages by address (Multi-Archive Citation Scan)
#
# ------------------------------------------------------------
_LEGACY_PAGE_RE = re.compile(
    r"chroniclingamerica\.loc\.gov/lccn/((?:sn|sf|ca|n)\d{8,10})/"
    r"(\d{4}-\d{2}-\d{2})/ed-(\d+)(?:/seq-(\d+))?",
    re.I,
)
_IIIF_SIZE_RE = re.compile(r"/full/pct:[\d.]+/")


def loc_resource_url(key: str) -> str:
    """
    Return the loc.gov resource address of a newspaper page named by a
    citation: a loc.gov resource URL as it is, a legacy Chronicling America
    page URL (chroniclingamerica.loc.gov/lccn/.../seq-N/) moved to loc.gov,
    or '' for anything that does not name one page (an LCCN alone names a
    newspaper, not a page).
    """
    text = (key or "").strip()
    if "loc.gov/resource/" in text:
        return text if text.startswith("http") else "https://" + text.lstrip("/")
    match = _LEGACY_PAGE_RE.search(text)
    if not match:
        return ""
    lccn, day, edition, seq = match.groups()
    return (
        f"https://www.loc.gov/resource/{lccn.lower()}/{day}/ed-{edition}/"
        f"?sp={seq or 1}"
    )


def full_size_image(url: str) -> str:
    """
    Return a IIIF page image address at full size (search results give
    small ones, too small to read).
    """
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    return _IIIF_SIZE_RE.sub("/full/pct:100/", url)


def _image_strings(value: Any, depth: int = 0) -> list[str]:
    """Return the image addresses (.jpg or IIIF) anywhere in a value."""
    if depth > 4:
        return []
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("//"):
            text = "https:" + text
        if text.endswith(".jpg") or "/image-services/iiif/" in text:
            return [text.split("#")[0]]
        return []
    found: list[str] = []
    if isinstance(value, dict):
        for key in ("image", "url", "thumbnail_url", "download", "image_url"):
            if key in value:
                found.extend(_image_strings(value[key], depth + 1))
        for key in ("files", "resources"):
            if key in value:
                found.extend(_image_strings(value[key], depth + 1))
    elif isinstance(value, list):
        for entry in value:
            found.extend(_image_strings(entry, depth + 1))
    return found


def resource_hit(page_data: dict[str, Any], url: str = "") -> dict[str, Any]:
    """
    Turn a loc.gov resource response (fetch_page) into the shape of a search
    hit, so parse_record and the LoC window accept it: the "item"
    description, the page's address and its images.
    """
    if not isinstance(page_data, dict):
        return {}
    item = page_data.get("item")
    hit: dict[str, Any] = dict(item) if isinstance(item, dict) else dict(page_data)
    if url:
        hit["url"] = url
    images = _image_strings(page_data.get("resource"))
    images += _image_strings(page_data.get("page"))
    old = hit.get("image_url") or []
    images += _image_strings(old if isinstance(old, list) else [old])
    if images:
        hit["image_url"] = list(dict.fromkeys(images))
    return hit


def image_data(parsed: dict[str, Any]) -> dict[str, Any]:
    """
    Return what the Multi-Archive Citation Scan needs to know of a page's
    image: whether there is one and its full-size address.
    """
    image = str(parsed.get("image_url") or "")
    if not image:
        return {"image": False}
    return {"image": True, "image_url": full_size_image(image), "download": "file"}


# ------------------------------------------------------------
#
# LocGWizard
#
# ------------------------------------------------------------
class LocGWizard(GedGWizard):
    """Load Chronicling America records and reuse the GWizard merge workflow."""

    def connect(self, **kwargs: Any) -> bool:
        """Run the connect step."""
        return self.run_step("connect", **kwargs)

    def load(self, **kwargs: Any) -> list[Person]:
        """Run the load step and return the loaded people."""
        return self.run_step("load", **kwargs)

    def close(self) -> None:
        """Close the in-memory database of loaded pages (never the tree)."""
        source_db = self.context.pop("source_db", None)
        if source_db is not None:
            source_db.close()

    def _connect(self, **kwargs: Any) -> bool:
        """Configure search parameters or selected hits for loading."""
        query = str(kwargs.get("query") or "").strip()
        hits = kwargs.get("hits")
        if not query and not hits:
            LOG.error("LOC connection requires a query or selected hits")
            return False

        self.context["query"] = query
        self.context["hits"] = hits
        self.context["rows"] = kwargs.get("limit", kwargs.get("rows", 20))
        self.context["start_year"] = str(kwargs.get("start_year") or "")
        self.context["end_year"] = str(kwargs.get("end_year") or "")
        self.context["state"] = str(kwargs.get("state") or "")
        self.context["city"] = str(kwargs.get("city") or "")
        self.context["newspaper_title"] = str(kwargs.get("newspaper_title") or "")
        self.context["ops"] = str(kwargs.get("ops") or "PHRASE")
        self.context["client"] = kwargs.get("client") or LocCatalogInterface()
        # The person as the page shows them (given, middle, surname,
        # birth_year, death_year); when absent, the query's name is used.
        self.context["person"] = dict(kwargs.get("person") or {})
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load selected Chronicling America records into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            raise RuntimeError("LOC connection has not been configured.")

        hits = self.context.get("hits")
        if hits is None:
            resp = client.search_pages(
                query=self.context["query"],
                start_year=self.context.get("start_year", ""),
                end_year=self.context.get("end_year", ""),
                state=self.context.get("state", ""),
                city=self.context.get("city", ""),
                newspaper_title=self.context.get("newspaper_title", ""),
                rows=int(self.context.get("rows", 20)),
                ops=self.context.get("ops", "PHRASE"),
            )
            if resp is None:
                raise RuntimeError(_("Chronicling America search failed."))
            hits = LocCatalogInterface.extract_hits(resp)
        elif isinstance(hits, dict):
            hits = LocCatalogInterface.extract_hits(hits)

        if not isinstance(hits, list):
            raise RuntimeError(_("Invalid Chronicling America results list."))

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        people: list[Person] = []

        try:
            with DbTxn(_("Load Chronicling America Records"), source_db) as trans:
                repo = Repository()
                repo.set_name(LOC_REPOSITORY_NAME)
                repo.set_type(RepositoryType(RepositoryType.LIBRARY))
                url = Url()
                url.set_path(LOC_REPOSITORY_URL)
                url.set_type(UrlType(UrlType.WEB_HOME))
                repo.add_url(url)
                source_db.add_repository(repo, trans)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = LocCatalogInterface.parse_record(hit)
                    shown = self.context.get("person") or {}
                    q_words = _clean_words(self.context.get("query") or "")
                    if shown.get("surname") or len(q_words) > 1:
                        # The person searched for, as the page shows them.
                        candidates = [
                            Candidate(
                                given=str(shown.get("given") or "")
                                or (q_words[0] if q_words else ""),
                                middle=str(shown.get("middle") or ""),
                                surname=str(shown.get("surname") or "") or q_words[-1],
                                birth_year=shown.get("birth_year"),
                                death_year=shown.get("death_year"),
                                role="subject",
                                source="query",
                            )
                        ]
                    else:
                        candidates = candidates_from_record(parsed)[:1]

                    if not candidates:
                        continue

                    # Source: Newspaper Title
                    source = Source()
                    source.set_title(parsed["newspaper_title"] or parsed["title"])
                    source.set_author(LOC_REPOSITORY_NAME)
                    pub_lines = [
                        parsed.get("lccn") and f"LCCN: {parsed['lccn']}",
                        parsed.get("date_str") and f"Date: {parsed['date_str']}",
                        parsed.get("web_url"),
                    ]
                    source.set_publication_info("\n".join(l for l in pub_lines if l))
                    repo_ref = RepoRef()
                    repo_ref.set_reference_handle(repo.handle)
                    repo_ref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
                    source.add_repo_reference(repo_ref)
                    source_db.add_source(source, trans)

                    # Citation
                    citation = Citation()
                    citation.set_reference_handle(source.handle)
                    page_str = _("%(date)s, Page %(page)d") % {
                        "date": parsed["date_str"],
                        "page": parsed["page"],
                    }
                    citation.set_page(page_str)
                    if parsed.get("lccn"):
                        attr = SrcAttribute()
                        attr.set_type(LCCN_ATTRIBUTE)
                        attr.set_value(parsed["lccn"])
                        citation.add_attribute(attr)
                    if parsed.get("web_url"):
                        attr = SrcAttribute()
                        attr.set_type(LOC_URL_ATTRIBUTE)
                        attr.set_value(parsed["web_url"])
                        citation.add_attribute(attr)

                    dt_obj = parse_loc_date(parsed["date_str"])
                    if dt_obj:
                        citation.set_date_object(dt_obj)

                    note_parts = []
                    if shown.get("snippet"):
                        note_parts.append(
                            _("Text around the name:") + "\n" + str(shown["snippet"])
                        )
                    note_parts.extend(parsed["ocr_text"])
                    note_text = "\n\n".join(note_parts)
                    if note_text:
                        note = Note(note_text[:2000])
                        note.set_type(NoteType(NoteType.CITATION))
                        source_db.add_note(note, trans)
                        citation.add_note(note.handle)

                    for dobj in parsed.get("digital_objects") or []:
                        media = Media()
                        media.set_path(dobj["url"])
                        media.set_mime_type(dobj["mime_type"])
                        media.set_description(dobj["description"])
                        source_db.add_media(media, trans)
                        mref = MediaRef()
                        mref.set_reference_handle(media.handle)
                        citation.add_media_reference(mref)

                    source_db.add_citation(citation, trans)

                    for cand in candidates:
                        person = Person()
                        name = Name()
                        name.set_first_name(cand.given)
                        if cand.surname:
                            s = Surname()
                            s.set_surname(cand.surname)
                            name.add_surname(s)
                        person.set_primary_name(name)
                        person.add_citation(citation.handle)

                        # Birth and death come only from years printed for
                        # the person; the page's date is the citation's date,
                        # never an event date of the person.
                        for year, etype in (
                            (cand.birth_year, EventType.BIRTH),
                            (cand.death_year, EventType.DEATH),
                        ):
                            if not year:
                                continue
                            event = Event()
                            event.set_type(EventType(etype))
                            date = Date()
                            date.set_yr_mon_day(int(year), 0, 0)
                            event.set_date_object(date)
                            event.set_description(parsed["title"])
                            event.add_citation(citation.handle)
                            e_handle = source_db.add_event(event, trans)
                            eref = EventRef()
                            eref.ref = e_handle
                            if etype == EventType.BIRTH:
                                person.set_birth_ref(eref)
                            else:
                                person.set_death_ref(eref)

                        source_db.add_person(person, trans)
                        people.append(person)
        except Exception:
            source_db.close()
            raise

        if not people:
            source_db.close()
            raise RuntimeError(
                _(
                    "No individuals could be recognized in the selected Chronicling America records."
                )
            )

        # Like GedGWizard: the loaded pages are the merge's source, and
        # self.db stays the Family Tree they are merged into.
        old = self.context.get("source_db")
        if old is not None and old is not source_db:
            old.close()
        self.context["source_db"] = source_db
        self.context["handle_map"] = {}
        self.context["person_map"] = {}
        self.context.pop("place_index", None)
        self.context.pop("media_index", None)
        return people


# ------------------------------------------------------------
#
# Status dataclasses for Attacher
#
# ------------------------------------------------------------
@dataclass
class ImageStatus:
    """Status of an image in the Chronicling America record."""

    index: int
    object_id: str
    filename: str
    size: int
    url: str
    mime_type: str
    status: str = IMAGE_NEW
    media_handle: MediaHandle = MediaHandle("")
    media_path: str = ""


# ------------------------------------------------------------
#
# ExistingCitation
#
# ------------------------------------------------------------
@dataclass
class ExistingCitation:
    """A Chronicling America citation already present on the person."""

    handle: CitationHandle
    page: str
    source_title: str
    lccn: str
    media_count: int
    is_this_record: bool = False


# ------------------------------------------------------------
#
# RecordReview
#
# ------------------------------------------------------------
@dataclass
class RecordReview:
    """Comparison of a Chronicling America record against the database."""

    citation_handle: CitationHandle = CitationHandle("")
    citation_on_person: bool = False
    images: list[ImageStatus] = field(default_factory=list)
    person_citations: list[ExistingCitation] = field(default_factory=list)

    @property
    def new_images(self) -> list[ImageStatus]:
        """
        Return the images not yet in the tree.
        """
        return [img for img in self.images if img.status == IMAGE_NEW]


# ------------------------------------------------------------
#
# AttachResult
#
# ------------------------------------------------------------
@dataclass
class AttachResult:
    """Summary of operations performed when attaching a record."""

    citation_handle: CitationHandle = CitationHandle("")
    repository_created: bool = False
    source_created: bool = False
    citation_created: bool = False
    person_linked: bool = False
    event_linked: bool = False
    event_created: bool = False
    event_type: str = ""
    media_added: int = 0
    media_linked: int = 0
    downloaded: int = 0
    already_downloaded: int = 0
    failed: list[str] = field(default_factory=list)
    cancelled: bool = False
    no_base_path: bool = False


# ------------------------------------------------------------
#
# LocRecordAttacher
#
# ------------------------------------------------------------
class LocRecordAttacher:
    """
    Attach a Chronicling America newspaper record, source, citation,
    and digitized page images directly to a person in the family tree.
    """

    def __init__(self, db: DbWriteBase, session: Any = None, timeout: int = 60) -> None:
        """
        :param db: The active Gramps database.
        :param session: Requests session or module for downloading.
        :param timeout: Network timeout in seconds for downloads.
        """
        self.db = db
        self.session = session if session is not None else requests
        self.timeout = timeout

    def download_folder(self, lccn: str) -> str:
        """Return the target directory for downloading images."""
        base = (
            media_path(self.db)
            if base_path_configured(self.db)
            else os.path.join(tempfile.gettempdir(), "GWizardLOC")
        )
        return os.path.join(base, LOC_MEDIA_FOLDER, lccn or "unknown")

    def download_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Return the absolute path for an image."""
        fname = image.filename or f"image_{image.index + 1}.jpg"
        return os.path.join(self.download_folder(str(parsed.get("lccn") or "")), fname)

    def review(
        self, person_handle: PersonHandle, parsed: dict[str, Any]
    ) -> RecordReview:
        """Analyze how the record compares with citations and media in the tree."""
        person = self.db.get_person_from_handle(person_handle)
        review = RecordReview()
        citation = self._find_citation(parsed)
        linked: set[MediaHandle] = set()
        if citation is not None:
            review.citation_handle = citation.get_handle()
            linked = {ref.ref for ref in citation.get_media_list()}
            if person is not None:
                review.citation_on_person = (
                    citation.get_handle() in person.get_citation_list()
                )

        index = self._media_index()
        for number, dobj in enumerate(parsed.get("digital_objects") or []):
            img = ImageStatus(
                index=number,
                object_id=str(dobj.get("object_id") or ""),
                filename=str(dobj.get("filename") or ""),
                size=int(dobj.get("size") or 0),
                url=str(dobj.get("url") or ""),
                mime_type=str(dobj.get("mime_type") or "image/jpeg"),
            )
            media_handle = index.get(img.url) or index.get(img.object_id)
            if media_handle:
                img.media_handle = media_handle
                img.status = IMAGE_LINKED if media_handle in linked else IMAGE_IN_TREE
            review.images.append(img)

        if person is not None:
            review.person_citations = self._find_person_citations(person, parsed)

        return review

    def _media_index(self) -> dict[str, MediaHandle]:
        """
        Index existing Media objects by URL, path, or object attribute. A
        page linked at a reduced size by an earlier version is also found by
        its full-size address, so it is not added again.
        """
        idx: dict[str, MediaHandle] = {}
        for m in self.db.iter_media():
            h = m.get_handle()
            p = str(m.get_path() or "").strip()
            if p:
                idx[p] = h
                idx.setdefault(full_size_image(p), h)
            for attr in m.get_attribute_list():
                v = str(attr.get_value() or "").strip()
                if v:
                    idx[v] = h
        return idx

    def _find_person_citations(
        self, person: Person, parsed: dict[str, Any]
    ) -> list[ExistingCitation]:
        """Find existing Chronicling America citations linked to this person."""
        found: list[ExistingCitation] = []
        target_lccn = str(parsed.get("lccn") or "").strip()
        for c_handle in person.get_citation_list():
            citation = self.db.get_citation_from_handle(c_handle)
            if citation is None:
                continue
            src = self.db.get_source_from_handle(citation.get_reference_handle())
            src_title = str(src.get_title() or "") if src else ""
            lccn = ""
            for a in citation.get_attribute_list():
                if str(a.get_type()) == LCCN_ATTRIBUTE:
                    lccn = str(a.get_value() or "").strip()
            if lccn or "Chronicling America" in src_title:
                found.append(
                    ExistingCitation(
                        handle=c_handle,
                        page=str(citation.get_page() or ""),
                        source_title=src_title,
                        lccn=lccn,
                        media_count=len(citation.get_media_list()),
                        is_this_record=(lccn == target_lccn and bool(lccn)),
                    )
                )
        return found

    def _find_repository(self) -> Repository | None:
        """Find the existing Library of Congress repository in the tree."""
        wanted = LOC_REPOSITORY_NAME.casefold()
        for r in self.db.iter_repositories():
            if str(r.get_name() or "").strip().casefold() == wanted:
                return r
        return None

    def _repository(self, trans: DbTxn, result: AttachResult) -> Repository:
        """Return or create the Library of Congress repository."""
        existing = self._find_repository()
        if existing is not None:
            return existing
        repo = Repository()
        repo.set_name(LOC_REPOSITORY_NAME)
        repo.set_type(RepositoryType(RepositoryType.LIBRARY))
        url = Url()
        url.set_path(LOC_REPOSITORY_URL)
        url.set_type(UrlType(UrlType.WEB_HOME))
        repo.add_url(url)
        self.db.add_repository(repo, trans)
        result.repository_created = True
        return repo

    def _find_source(
        self, parsed: dict[str, Any], repo_handle: RepositoryHandle
    ) -> Source | None:
        """Find existing source for the newspaper title."""
        title = parsed.get("newspaper_title") or parsed.get("title") or ""
        for s in self.db.iter_sources():
            if str(s.get_title() or "").strip().casefold() == title.strip().casefold():
                if any(
                    r.get_reference_handle() == repo_handle
                    for r in s.get_reporef_list()
                ):
                    return s
        return None

    def _source(
        self,
        trans: DbTxn,
        parsed: dict[str, Any],
        repo: Repository,
        result: AttachResult,
    ) -> Source:
        """Return or create the Source object for the newspaper."""
        existing = self._find_source(parsed, repo.get_handle())
        if existing is not None:
            return existing
        src = Source()
        src.set_title(parsed.get("newspaper_title") or parsed.get("title") or "")
        src.set_author(LOC_REPOSITORY_NAME)
        pub_parts = [
            parsed.get("lccn") and f"LCCN: {parsed['lccn']}",
            parsed.get("web_url"),
        ]
        src.set_publication_info("\n".join(p for p in pub_parts if p))
        rref = RepoRef()
        rref.set_reference_handle(repo.get_handle())
        rref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
        src.add_repo_reference(rref)
        self.db.add_source(src, trans)
        result.source_created = True
        return src

    def _find_citation(self, parsed: dict[str, Any]) -> Citation | None:
        """Find an existing Citation by URL or LCCN and page."""
        target_url = str(parsed.get("web_url") or "").strip()
        target_lccn = str(parsed.get("lccn") or "").strip()
        target_page = parsed.get("page")
        for cit in self.db.iter_citations():
            for a in cit.get_attribute_list():
                if str(a.get_type()) == LOC_URL_ATTRIBUTE and target_url:
                    if str(a.get_value() or "").strip() == target_url:
                        return cit
                if str(a.get_type()) == LCCN_ATTRIBUTE and target_lccn:
                    if str(a.get_value() or "").strip() == target_lccn:
                        if target_page and f"Page {target_page}" in str(
                            cit.get_page() or ""
                        ):
                            return cit
        return None

    def _citation(
        self,
        trans: DbTxn,
        parsed: dict[str, Any],
        source: Source,
        result: AttachResult,
    ) -> Citation:
        """Return or create the Citation object."""
        existing = self._find_citation(parsed)
        if existing is not None:
            return existing
        cit = Citation()
        cit.set_reference_handle(source.get_handle())
        page_str = _("%(date)s, Page %(page)d") % {
            "date": parsed["date_str"],
            "page": parsed["page"],
        }
        cit.set_page(page_str)
        if parsed.get("lccn"):
            attr = SrcAttribute()
            attr.set_type(LCCN_ATTRIBUTE)
            attr.set_value(parsed["lccn"])
            cit.add_attribute(attr)
        if parsed.get("web_url"):
            attr = SrcAttribute()
            attr.set_type(LOC_URL_ATTRIBUTE)
            attr.set_value(parsed["web_url"])
            cit.add_attribute(attr)

        dt_obj = parse_loc_date(parsed["date_str"])
        if dt_obj:
            cit.set_date_object(dt_obj)

        note_lines = [
            parsed.get("web_url"),
            parsed.get("date_str"),
            "\n".join(parsed.get("ocr_text") or []),
        ]
        text = "\n".join(l for l in note_lines if l)
        if text:
            note = Note(text[:3000])
            note.set_type(NoteType(NoteType.CITATION))
            self.db.add_note(note, trans)
            cit.add_note(note.get_handle())

        self.db.add_citation(cit, trans)
        result.citation_created = True
        return cit

    def download_one(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Download one image to disk and return its path, or '' on failure."""
        target_path = self.download_path(parsed, image)
        if os.path.isfile(target_path) and os.path.getsize(target_path) > 0:
            return target_path
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        part_path = target_path + ".part"
        try:
            resp = self.session.get(
                image.url,
                stream=True,
                timeout=self.timeout,
                headers={"User-Agent": "Gramps-GWizard-LOC/1.0"},
            )
            if resp.status_code != 200:
                LOG.warning(
                    "LOC image download failed (HTTP %s): %s",
                    resp.status_code,
                    image.url,
                )
                return ""
            with open(part_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
            if os.path.getsize(part_path) == 0:
                os.remove(part_path)
                return ""
            os.replace(part_path, target_path)
            return target_path
        except (OSError, requests.RequestException) as err:
            LOG.warning("Could not download LOC image %s: %s", image.url, err)
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            return ""

    def attach_record(
        self,
        person_handle: PersonHandle,
        parsed: dict[str, Any],
        event_type: EventType | None = None,
        images_to_attach: list[ImageStatus] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> AttachResult:
        """
        Execute the full attachment of a Chronicling America record to a person.

        :param person_handle: Gramps handle of target Person.
        :param parsed: Normalized record dictionary.
        :param event_type: Desired genealogical event to attach or create.
        :param images_to_attach: Images to download and link.
        :param progress_callback: Optional callable for status updates.
        :returns: AttachResult tracking changes.
        """
        result = AttachResult()
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return result

        # Step 1: Pre-download images so network errors do not disrupt database transactions
        downloaded_paths: dict[int, str] = {}
        images = images_to_attach if images_to_attach is not None else []
        for img in images:
            if img.media_handle:
                # Already in the tree: it is linked below as it is.
                continue
            if progress_callback:
                progress_callback(
                    _("Downloading image %(num)d...") % {"num": img.index + 1}
                )
            local_p = self.download_one(parsed, img)
            if local_p:
                downloaded_paths[img.index] = local_p
                result.downloaded += 1
            else:
                result.failed.append(img.url)

        # Step 2: Database transaction
        with DbTxn(_("Attach Chronicling America Record"), self.db) as trans:
            repo = self._repository(trans, result)
            source = self._source(trans, parsed, repo, result)
            citation = self._citation(trans, parsed, source, result)
            result.citation_handle = citation.get_handle()

            # Attach citation to person if not already linked
            if citation.get_handle() not in person.get_citation_list():
                person.add_citation(citation.get_handle())
                result.person_linked = True

            # Link or create genealogical event
            if event_type is not None:
                self._link_or_create_event(
                    person, event_type, citation, parsed, trans, result
                )

            # Link media to citation
            cit_media = set(citation.get_media_list())
            for img in images:
                local_file = downloaded_paths.get(img.index)
                m_path = local_file or img.url
                m_handle = img.media_handle
                if not m_handle:
                    media = Media()
                    media.set_path(m_path)
                    media.set_mime_type(img.mime_type)
                    desc = f"{parsed['newspaper_title']}, {parsed['date_str']}, Page {parsed['page']}"
                    media.set_description(desc)
                    if img.object_id:
                        attr = SrcAttribute()
                        attr.set_type("LOC Object ID")
                        attr.set_value(img.object_id)
                        media.add_attribute(attr)
                    m_handle = self.db.add_media(media, trans)
                    result.media_added += 1

                if m_handle not in cit_media:
                    mref = MediaRef()
                    mref.set_reference_handle(m_handle)
                    citation.add_media_reference(mref)
                    cit_media.add(m_handle)
                    result.media_linked += 1

            self.db.commit_citation(citation, trans)
            self.db.commit_person(person, trans)

        return result

    def _link_or_create_event(
        self,
        person: Person,
        event_type: EventType,
        citation: Citation,
        parsed: dict[str, Any],
        trans: DbTxn,
        result: AttachResult,
    ) -> Event:
        """Find matching event or create a new one for this record."""
        target_event: Event | None = None
        ev_int = int(event_type)

        if ev_int == EventType.DEATH:
            dref = person.get_death_ref()
            if dref and dref.ref:
                target_event = self.db.get_event_from_handle(dref.ref)
        elif ev_int == EventType.BIRTH:
            bref = person.get_birth_ref()
            if bref and bref.ref:
                target_event = self.db.get_event_from_handle(bref.ref)
        else:
            for eref in person.get_event_ref_list():
                evt = self.db.get_event_from_handle(eref.ref)
                if evt and int(evt.get_type()) == ev_int:
                    target_event = evt
                    break

        if target_event is not None:
            if citation.get_handle() not in target_event.get_citation_list():
                target_event.add_citation(citation.get_handle())
                self.db.commit_event(target_event, trans)
                result.event_linked = True
            return target_event

        # Create new event
        evt = Event()
        evt.set_type(event_type)
        dt_obj = parse_loc_date(parsed["date_str"])
        if dt_obj:
            evt.set_date_object(dt_obj)
        evt.set_description(parsed["title"])
        evt.add_citation(citation.get_handle())
        new_handle = self.db.add_event(evt, trans)

        new_ref = EventRef()
        new_ref.ref = new_handle
        new_ref.role = EventRoleType.PRIMARY

        if ev_int == EventType.DEATH and not person.get_death_ref():
            person.set_death_ref(new_ref)
        elif ev_int == EventType.BIRTH and not person.get_birth_ref():
            person.set_birth_ref(new_ref)
        else:
            person.add_event_ref(new_ref)

        result.event_created = True
        result.event_type = str(event_type)
        return evt
