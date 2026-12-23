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
Digital Public Library of America (DPLA) implementation of the GWizard import
and merge framework.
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
from gramps.gen.utils.file import (
    create_checksum,
    media_path,
    media_path_full,
    relative_path,
)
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
from .gwizarddplamatch import MAX_QUERY_CHARS, extract_us_states
from .gwizarddplapages import page_number, classify_page
from .gwizardgedcom import GedGWizard
from .gwizarddplausage import (
    KIND_DOWNLOAD,
    KIND_ITEM,
    KIND_SEARCH,
    DplaUsage,
    shared_usage,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

DPLA_REPOSITORY_NAME = "Digital Public Library of America (DPLA)"
DPLA_REPOSITORY_URL = "https://dp.la"
DPLA_REPOSITORY_ADDRESS = "Boston, MA 02108, USA"
DPLA_ID_ATTRIBUTE = "DPLA_ID"
DPLA_URL_ATTRIBUTE = "DPLA_URL"
DPLA_MEDIA_FOLDER = "DPLA"

IMAGE_NEW = "new"
IMAGE_IN_TREE = "in_tree"
IMAGE_LINKED = "linked"


# ------------------------------------------------------------
#
# Helper functions
#
# ------------------------------------------------------------
def _clean_words(text: str) -> list[str]:
    """Split text into clean word tokens."""
    return [w.strip(".,'\"();:[]") for w in text.split() if any(c.isalpha() for c in w)]


def format_size(bytes_count: int) -> str:
    """Format byte size into readable text."""
    if bytes_count <= 0:
        return ""
    if bytes_count < 1024:
        return f"{bytes_count} B"
    if bytes_count < 1024 * 1024:
        return f"{bytes_count / 1024:.1f} KB"
    return f"{bytes_count / (1024 * 1024):.1f} MB"


def parse_dpla_date(date_data: Any) -> Date | None:
    """Parse date string or dictionary from DPLA sourceResource into Date object."""
    date_str = ""
    if isinstance(date_data, dict):
        date_str = str(
            date_data.get("displayDate")
            or date_data.get("begin")
            or date_data.get("end")
            or ""
        ).strip()
    elif isinstance(date_data, list) and date_data:
        date_str = str(date_data[0]).strip()
    else:
        date_str = str(date_data or "").strip()

    if not date_str:
        return None

    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", date_str)
    if m:
        dt = Date()
        dt.set_yr_mon_day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return dt
    year_match = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", date_str)
    if year_match:
        dt = Date()
        dt.set_year(int(year_match.group(1)))
        return dt
    try:
        return dateparser.parse(date_str)
    except Exception:
        return None


def _date_end_year(date_data: Any) -> int | None:
    """
    Return the last year of a DPLA date ({"begin", "end", "displayDate"},
    a list of them, or text), or None.
    """
    entries = date_data if isinstance(date_data, list) else [date_data]
    years: list[int] = []
    for entry in entries:
        if isinstance(entry, dict):
            text = str(entry.get("end") or entry.get("displayDate") or "")
        else:
            text = str(entry or "")
        years.extend(int(y) for y in re.findall(r"\b(1[5-9]\d\d|20\d\d)\b", text))
    return max(years) if years else None


def _date_param(value: Any) -> str:
    """
    Return a year or date as DPLA takes it (YYYY, YYYY-MM or YYYY-MM-DD),
    padding a short year ("850" becomes "0850"); "" for anything else, which
    is then left out of the search rather than failing it.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if text.isdigit() and len(text) <= 4:
        return f"{int(text):04d}"
    if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", text):
        return text
    LOG.warning("Leaving out a DPLA date DPLA cannot read: %r", text)
    return ""


def _query_param(query: str) -> str:
    """
    Return a search DPLA accepts (at most MAX_QUERY_CHARS characters): a
    longer one is cut at the last whole " OR " part that fits, or else at
    the limit.
    """
    text = " ".join(query.split())
    if len(text) <= MAX_QUERY_CHARS:
        return text
    cut = text[:MAX_QUERY_CHARS]
    if " OR " in cut:
        return cut[: cut.rindex(" OR ")]
    return cut


def _spatial_name_state(name: str) -> str:
    """Return the U.S. state a DPLA place name is in, or ""."""
    parts = re.findall(r"\(([^)]+)\)", name)
    parts += [p for p in re.split(r"--|,", re.sub(r"\([^)]*\)", "", name)) if p]
    for part in parts:
        states = extract_us_states([part.strip()])
        if states:
            return states[0]
    return ""


# ------------------------------------------------------------
#
# DplaCatalogInterface
#
# ------------------------------------------------------------
class DplaCatalogInterface:
    """Client for the Digital Public Library of America (DPLA) v2 API."""

    DEFAULT_BASE_URL = "https://api.dp.la/v2"
    ITEMS_ENDPOINT = "/items"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
        usage: DplaUsage | None = None,
        timeout: int = 45,
    ) -> None:
        """
        Initialize DPLA API client.

        :param api_key: DPLA API key (from DPLA_API_KEY environment variable or argument).
        :param base_url: Base URL of DPLA API.
        :param verify_ssl: SSL certificate verification flag or CA bundle.
        :param usage: Usage counter instance.
        :param timeout: Network timeout in seconds.
        """
        self.api_key = api_key.strip() or os.environ.get("DPLA_API_KEY", "").strip()
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.usage = usage if usage is not None else shared_usage()
        self.timeout = timeout
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-DPLA/1.0 (https://gramps-project.org)",
        }
        self.session = requests.Session()
        # Why the latest search returned None (see search_failure).
        self.last_failure: RuntimeError | None = None

    def _paused(self) -> bool:
        """
        Return True, and log it, while DPLA has asked GWizard to slow
        down: a request then would only be refused again.
        """
        if not self.usage.blocked():
            return False
        LOG.warning("DPLA asked GWizard to slow down; not requesting")
        return True

    def search_items(
        self,
        query: str = "",
        title: str = "",
        creator: str = "",
        start_year: str = "",
        end_year: str = "",
        state: str = "",
        city: str = "",
        item_type: str = "",
        rows: int = 20,
        page: int = 1,
    ) -> dict[str, Any] | None:
        """
        Search DPLA aggregated items.

        :param query: General search query string.
        :param title: Specific title search.
        :param creator: Creator / author search.
        :param start_year: Filter after year.
        :param end_year: Filter before year.
        :param state: U.S. State filter.
        :param city: City filter.
        :param item_type: Resource type ('text', 'image', etc.).
        :param rows: Number of results per page.
        :param page: Page number.
        :returns: Parsed JSON response dictionary or None.
        """
        endpoint = f"{self.base_url}{self.ITEMS_ENDPOINT}"
        params: dict[str, Any] = {}
        if self.api_key:
            params["api_key"] = self.api_key

        if query:
            params["q"] = _query_param(query)
        if title:
            params["sourceResource.title"] = title.strip()
        if creator:
            params["sourceResource.creator"] = creator.strip()
        if _date_param(start_year):
            params["sourceResource.date.after"] = _date_param(start_year)
        if _date_param(end_year):
            params["sourceResource.date.before"] = _date_param(end_year)
        if state:
            params["sourceResource.spatial.state"] = state.strip()
        if city:
            params["sourceResource.spatial.city"] = city.strip()
        if item_type:
            params["sourceResource.type"] = item_type.strip()

        params["page_size"] = rows
        params["page"] = page

        self.last_failure = None
        if self._paused():
            self.last_failure = search_failure(
                "DPLA", 429, until=self.usage.blocked_until()
            )
            return None
        try:
            resp = self.session.get(
                endpoint,
                headers=self.headers,
                params=params,
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            self.usage.record(KIND_SEARCH, resp.status_code, resp.headers)
            if resp.status_code == 200:
                return resp.json()
            LOG.warning(
                "DPLA search failed (HTTP %s): %s", resp.status_code, resp.text[:200]
            )
            self.last_failure = search_failure(
                "DPLA", resp.status_code, until=self.usage.blocked_until()
            )
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error querying DPLA API: %s", err)
            self.last_failure = search_failure("DPLA", err=err)
            return None

    def fetch_item(self, item_id: str) -> dict[str, Any] | None:
        """Retrieve full item details by DPLA ID."""
        ident = item_id.strip().lstrip("/")
        endpoint = f"{self.base_url}{self.ITEMS_ENDPOINT}/{ident}"
        params = {}
        if self.api_key:
            params["api_key"] = self.api_key
        if self._paused():
            return None
        try:
            resp = self.session.get(
                endpoint,
                headers=self.headers,
                params=params,
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            self.usage.record(KIND_ITEM, resp.status_code, resp.headers)
            if resp.status_code == 200:
                return resp.json()
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error fetching DPLA item %s: %s", ident, err)
            return None

    @staticmethod
    def extract_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract item doc dictionaries from DPLA response."""
        if not isinstance(response, dict):
            return []
        docs = response.get("docs")
        if isinstance(docs, list):
            return [d for d in docs if isinstance(d, dict)]
        return []

    @staticmethod
    def parse_record(hit: dict[str, Any]) -> dict[str, Any]:
        """Normalize a DPLA item document dictionary into a standardized record."""
        ident = str(hit.get("id") or "").strip()
        sr = hit.get("sourceResource") or {}

        raw_title = sr.get("title") or []
        if isinstance(raw_title, str):
            title = raw_title.strip()
        elif isinstance(raw_title, list) and raw_title:
            title = str(raw_title[0]).strip()
        else:
            title = ident or _("DPLA Record")

        raw_creator = sr.get("creator") or []
        if isinstance(raw_creator, str):
            creators = [raw_creator.strip()]
        elif isinstance(raw_creator, list):
            creators = [str(c).strip() for c in raw_creator if str(c).strip()]
        else:
            creators = []

        date_data = sr.get("date")
        date_obj = parse_dpla_date(date_data)
        date_str = ""
        if isinstance(date_data, dict):
            date_str = str(date_data.get("displayDate") or date_data.get("begin") or "")
        elif isinstance(date_data, str):
            date_str = date_data
        elif isinstance(date_data, list) and date_data:
            date_str = str(date_data[0])

        year = date_obj.get_year() if date_obj else None

        raw_desc = sr.get("description") or []
        if isinstance(raw_desc, str):
            descriptions = [raw_desc.strip()]
        elif isinstance(raw_desc, list):
            descriptions = [str(d).strip() for d in raw_desc if str(d).strip()]
        else:
            descriptions = []

        # Location extraction from spatial
        cities: list[str] = []
        states: list[str] = []
        spatial = sr.get("spatial") or []
        if isinstance(spatial, dict):
            spatial = [spatial]
        for sp in spatial:
            if isinstance(sp, dict):
                c = sp.get("city")
                if c:
                    cities.append(str(c).strip())
                s = sp.get("state")
                if s:
                    states.append(str(s).strip())
                elif sp.get("name"):
                    # Only a name, such as "Philadelphia (Pa.)" or
                    # "Pennsylvania--Philadelphia".
                    found = _spatial_name_state(str(sp.get("name")))
                    if found:
                        states.append(found)
        states = list(dict.fromkeys(states))

        subjects: list[str] = []
        raw_subjects = sr.get("subject") or []
        if isinstance(raw_subjects, (str, dict)):
            raw_subjects = [raw_subjects]
        for subj in raw_subjects:
            name = subj.get("name") if isinstance(subj, dict) else subj
            if name and str(name).strip():
                subjects.append(str(name).strip())

        year_end = _date_end_year(date_data)
        if year is not None and year_end is not None and year_end < year:
            year_end = None

        web_url = str(hit.get("isShownAt") or f"https://dp.la/item/{ident}").strip()
        thumb_url = str(hit.get("object") or "").strip()

        data_provider = str(hit.get("dataProvider") or "").strip()
        provider = str(
            hit.get("provider", {}).get("name")
            if isinstance(hit.get("provider"), dict)
            else ""
        ).strip()

        digital_objects: list[dict[str, Any]] = []
        if thumb_url:
            digital_objects.append(
                {
                    "object_id": f"{ident}_img",
                    "url": thumb_url,
                    "mime_type": "image/jpeg",
                    "description": f"{title} (DPLA image)",
                    "filename": f"{ident}.jpg",
                    "size": 0,
                }
            )

        return {
            "id": ident,
            "identifier": ident,
            "title": title,
            "creators": creators,
            "creator_str": "; ".join(creators),
            "date": date_str,
            "date_str": date_str,
            "year": year,
            "year_end": year_end,
            "subjects": subjects,
            "date_obj": date_obj,
            "city": cities,
            "state": states,
            "description": descriptions,
            "ocr_text": descriptions,
            "web_url": web_url,
            "image_url": thumb_url,
            "data_provider": data_provider,
            "provider": provider,
            "digital_objects": digital_objects,
        }


# ------------------------------------------------------------
#
# DplaGWizard
#
# ------------------------------------------------------------
class DplaGWizard(GedGWizard):
    """
    Load DPLA records and reuse the GWizard merge workflow.

    ``self.db`` stays the Family Tree being merged into; the records are
    loaded into an in-memory database kept in ``context["source_db"]``, as
    GedGWizard and the merge window expect.
    """

    def connect(self, **kwargs: Any) -> bool:
        """Run connect step."""
        return self.run_step("connect", **kwargs)

    def load(self, **kwargs: Any) -> list[Person]:
        """Run load step and return loaded individuals."""
        return self.run_step("load", **kwargs)

    def close(self) -> None:
        """Close the in-memory database of loaded records (never the tree)."""
        source_db = self.context.pop("source_db", None)
        if source_db is not None:
            source_db.close()

    def _connect(self, **kwargs: Any) -> bool:
        """Configure search parameters or hits for loading."""
        query = str(kwargs.get("query") or "").strip()
        hits = kwargs.get("hits")
        if not query and not hits:
            LOG.error("DPLA connection requires a query or selected hits")
            return False

        self.context["query"] = query
        self.context["hits"] = hits
        self.context["rows"] = kwargs.get("limit", kwargs.get("rows", 20))
        self.context["client"] = kwargs.get("client") or DplaCatalogInterface()
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load selected DPLA records into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            raise RuntimeError(_("DPLA connection has not been configured."))

        hits = self.context.get("hits")
        if hits is None:
            resp = client.search_items(
                query=self.context["query"],
                rows=int(self.context.get("rows", 20)),
            )
            if resp is None:
                raise RuntimeError(_("DPLA search failed."))
            hits = DplaCatalogInterface.extract_hits(resp)
        elif isinstance(hits, dict):
            hits = DplaCatalogInterface.extract_hits(hits)

        if not isinstance(hits, list):
            raise RuntimeError(_("Invalid DPLA results list."))

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        people: list[Person] = []

        try:
            with DbTxn(_("Load DPLA Records"), source_db) as trans:
                repo = Repository()
                repo.set_name(DPLA_REPOSITORY_NAME)
                repo.set_type(RepositoryType(RepositoryType.LIBRARY))
                url = Url()
                url.set_path(DPLA_REPOSITORY_URL)
                url.set_type(UrlType(UrlType.WEB_HOME))
                repo.add_url(url)
                source_db.add_repository(repo, trans)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = DplaCatalogInterface.parse_record(hit)

                    # Build candidate from query or author/title
                    q_words = _clean_words(self.context.get("query") or "")
                    cand_given = q_words[0] if q_words else ""
                    cand_surname = q_words[-1] if len(q_words) > 1 else ""

                    if not cand_given and not cand_surname:
                        t_words = _clean_words(parsed["title"])
                        if len(t_words) >= 2:
                            cand_given = t_words[0]
                            cand_surname = t_words[-1]

                    if not cand_given and not cand_surname:
                        continue

                    # Source: Contributing archive / title
                    source = Source()
                    source.set_title(parsed["title"])
                    source.set_author(
                        parsed["creator_str"]
                        or parsed["data_provider"]
                        or DPLA_REPOSITORY_NAME
                    )
                    pub_lines = [
                        parsed.get("data_provider")
                        and f"Contributing Institution: {parsed['data_provider']}",
                        parsed.get("date_str") and f"Date: {parsed['date_str']}",
                        parsed.get("id") and f"DPLA Identifier: {parsed['id']}",
                        parsed.get("web_url"),
                    ]
                    source.set_publication_info("\n".join(l for l in pub_lines if l))
                    rref = RepoRef()
                    rref.set_reference_handle(repo.handle)
                    rref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
                    source.add_repo_reference(rref)
                    source_db.add_source(source, trans)

                    # Citation
                    citation = Citation()
                    citation.set_reference_handle(source.handle)
                    citation.set_page(f"Item {parsed['id']}")
                    if parsed.get("id"):
                        attr = SrcAttribute()
                        attr.set_type(DPLA_ID_ATTRIBUTE)
                        attr.set_value(parsed["id"])
                        citation.add_attribute(attr)
                    if parsed.get("web_url"):
                        attr = SrcAttribute()
                        attr.set_type(DPLA_URL_ATTRIBUTE)
                        attr.set_value(parsed["web_url"])
                        citation.add_attribute(attr)

                    if parsed.get("date_obj"):
                        citation.set_date_object(parsed["date_obj"])

                    note_text = "\n\n".join(parsed["description"])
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

                    person = Person()
                    name = Name()
                    name.set_first_name(cand_given)
                    if cand_surname:
                        s = Surname()
                        s.set_surname(cand_surname)
                        name.add_surname(s)
                    person.set_primary_name(name)
                    person.add_citation(citation.handle)

                    # Event
                    cat = classify_page(
                        f"{parsed['title']} {' '.join(parsed['description'])}"
                    )
                    evt_type = EventType.CUSTOM
                    evt_name = "Historical Record"
                    if "Government" in cat:
                        evt_type = EventType.CENSUS
                        evt_name = ""
                    elif "Local" in cat:
                        evt_type = EventType.RESIDENCE
                        evt_name = ""

                    event = Event()
                    if evt_name:
                        event.set_type(EventType((evt_type, evt_name)))
                    else:
                        event.set_type(EventType(evt_type))
                    if parsed.get("date_obj"):
                        event.set_date_object(parsed["date_obj"])
                    event.set_description(parsed["title"])
                    event.add_citation(citation.handle)
                    e_handle = source_db.add_event(event, trans)
                    eref = EventRef()
                    eref.ref = e_handle
                    person.add_event_ref(eref)

                    source_db.add_person(person, trans)
                    people.append(person)
        except Exception:
            source_db.close()
            raise

        if not people:
            source_db.close()
            raise RuntimeError(
                _("No individuals could be recognized in the selected DPLA records.")
            )

        old_db = self.context.get("source_db")
        if old_db is not None:
            old_db.close()
        self.context["source_db"] = source_db
        # Handles copied for earlier records mean nothing for these.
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
    """Status of an image / media object from DPLA."""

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
    """A DPLA citation already on the person."""

    handle: CitationHandle
    page: str
    source_title: str
    identifier: str
    media_count: int
    is_this_record: bool = False


# ------------------------------------------------------------
#
# RecordReview
#
# ------------------------------------------------------------
@dataclass
class RecordReview:
    """Comparison of a DPLA record against the tree."""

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
# DplaRecordAttacher
#
# ------------------------------------------------------------
class DplaRecordAttacher:
    """Attach a DPLA item, source, citation, and media to a Person."""

    def __init__(self, db: DbWriteBase, session: Any = None, timeout: int = 60) -> None:
        """
        :param db: Active Gramps database.
        :param session: Requests session for downloading.
        :param timeout: Network timeout in seconds.
        """
        self.db = db
        self.session = session if session is not None else requests
        self.timeout = timeout

    def download_folder(self, item_id: str) -> str:
        """Return the target directory for downloaded media."""
        base = (
            media_path(self.db)
            if base_path_configured(self.db)
            else os.path.join(tempfile.gettempdir(), "GWizardDPLA")
        )
        return os.path.join(base, DPLA_MEDIA_FOLDER, item_id or "unknown")

    def download_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Return the absolute path for a downloaded image."""
        fname = image.filename or f"item_{image.index + 1}.jpg"
        return os.path.join(self.download_folder(str(parsed.get("id") or "")), fname)

    def review(
        self, person_handle: PersonHandle, parsed: dict[str, Any]
    ) -> RecordReview:
        """Analyze how the DPLA record compares with citations and media in the tree."""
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
        """Index existing Media objects by path or URL attribute."""
        idx: dict[str, MediaHandle] = {}
        for m in self.db.iter_media():
            h = m.get_handle()
            p = str(m.get_path() or "").strip()
            if p:
                idx[p] = h
            for attr in m.get_attribute_list():
                v = str(attr.get_value() or "").strip()
                if v:
                    idx[v] = h
        return idx

    def _find_person_citations(
        self, person: Person, parsed: dict[str, Any]
    ) -> list[ExistingCitation]:
        """Find existing DPLA citations linked to this person."""
        found: list[ExistingCitation] = []
        target_id = str(parsed.get("id") or "").strip()
        for c_handle in person.get_citation_list():
            citation = self.db.get_citation_from_handle(c_handle)
            if citation is None:
                continue
            src = self.db.get_source_from_handle(citation.get_reference_handle())
            src_title = str(src.get_title() or "") if src else ""
            ident = ""
            for a in citation.get_attribute_list():
                if str(a.get_type()) == DPLA_ID_ATTRIBUTE:
                    ident = str(a.get_value() or "").strip()
            if ident or "DPLA" in src_title:
                found.append(
                    ExistingCitation(
                        handle=c_handle,
                        page=str(citation.get_page() or ""),
                        source_title=src_title,
                        identifier=ident,
                        media_count=len(citation.get_media_list()),
                        is_this_record=(ident == target_id and bool(ident)),
                    )
                )
        return found

    def _find_repository(self) -> Repository | None:
        """Find the DPLA repository in the tree."""
        wanted = DPLA_REPOSITORY_NAME.casefold()
        for r in self.db.iter_repositories():
            if str(r.get_name() or "").strip().casefold() == wanted:
                return r
        return None

    def _repository(self, trans: DbTxn, result: AttachResult) -> Repository:
        """Return or create the DPLA repository."""
        existing = self._find_repository()
        if existing is not None:
            return existing
        repo = Repository()
        repo.set_name(DPLA_REPOSITORY_NAME)
        repo.set_type(RepositoryType(RepositoryType.LIBRARY))
        url = Url()
        url.set_path(DPLA_REPOSITORY_URL)
        url.set_type(UrlType(UrlType.WEB_HOME))
        repo.add_url(url)
        self.db.add_repository(repo, trans)
        result.repository_created = True
        return repo

    def _find_source(
        self, parsed: dict[str, Any], repo_handle: RepositoryHandle
    ) -> Source | None:
        """Find existing source for the item title."""
        title = parsed.get("title") or ""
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
        """Return or create Source object for the DPLA item."""
        existing = self._find_source(parsed, repo.get_handle())
        if existing is not None:
            return existing
        src = Source()
        src.set_title(parsed.get("title") or "")
        src.set_author(
            parsed.get("creator_str")
            or parsed.get("data_provider")
            or DPLA_REPOSITORY_NAME
        )
        pub_parts = [
            parsed.get("data_provider")
            and f"Contributing Institution: {parsed['data_provider']}",
            parsed.get("date_str") and f"Date: {parsed['date_str']}",
            parsed.get("id") and f"DPLA Identifier: {parsed['id']}",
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
        """Find an existing Citation by DPLA ID or URL."""
        target_id = str(parsed.get("id") or "").strip()
        target_url = str(parsed.get("web_url") or "").strip()
        for cit in self.db.iter_citations():
            for a in cit.get_attribute_list():
                if str(a.get_type()) == DPLA_ID_ATTRIBUTE and target_id:
                    if str(a.get_value() or "").strip() == target_id:
                        return cit
                if str(a.get_type()) == DPLA_URL_ATTRIBUTE and target_url:
                    if str(a.get_value() or "").strip() == target_url:
                        return cit
        return None

    def _citation(
        self,
        trans: DbTxn,
        parsed: dict[str, Any],
        source: Source,
        result: AttachResult,
    ) -> Citation:
        """Return or create Citation object."""
        existing = self._find_citation(parsed)
        if existing is not None:
            return existing
        cit = Citation()
        cit.set_reference_handle(source.get_handle())
        cit.set_page(f"Item {parsed['id']}")
        if parsed.get("id"):
            attr = SrcAttribute()
            attr.set_type(DPLA_ID_ATTRIBUTE)
            attr.set_value(parsed["id"])
            cit.add_attribute(attr)
        if parsed.get("web_url"):
            attr = SrcAttribute()
            attr.set_type(DPLA_URL_ATTRIBUTE)
            attr.set_value(parsed["web_url"])
            cit.add_attribute(attr)

        if parsed.get("date_obj"):
            cit.set_date_object(parsed["date_obj"])

        note_lines = [
            parsed.get("web_url"),
            parsed.get("date_str"),
            "\n".join(parsed.get("description") or []),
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
        """Download one image/file and return its path, or '' on failure."""
        return self._fetch(image.url, self.download_path(parsed, image))

    def local_copy(self, image: ImageStatus) -> str:
        """Return the file of an image the tree already has, or ''."""
        if not image.media_handle:
            return ""
        media = self.db.get_media_from_handle(image.media_handle)
        if media is None:
            return ""
        path = media_path_full(self.db, media.get_path())
        return path if os.path.isfile(path) else ""

    def preview_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """
        Return a file to preview an image with: the tree's copy, an earlier
        download, or a fresh download into a temporary preview folder (never
        the media folder, so previewing adds nothing to the tree). '' when
        the image cannot be had.
        """
        found = self.local_copy(image)
        if found:
            return found
        done = self.download_path(parsed, image)
        if os.path.isfile(done) and os.path.getsize(done) > 0:
            return done
        if not image.url:
            return ""
        fname = os.path.basename(done)
        item_id = str(parsed.get("id") or "") or "unknown"
        target = os.path.join(
            tempfile.gettempdir(), "GWizardDPLA", "preview", item_id, fname
        )
        return self._fetch(image.url, target)

    def _fetch(self, url: str, target_path: str) -> str:
        """Download a URL to a file (kept if already there); '' on failure."""
        if os.path.isfile(target_path) and os.path.getsize(target_path) > 0:
            return target_path
        if not url:
            return ""
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        part_path = target_path + ".part"
        try:
            resp = self.session.get(
                url,
                stream=True,
                timeout=self.timeout,
                headers={"User-Agent": "Gramps-GWizard-DPLA/1.0"},
            )
            if resp.status_code != 200:
                LOG.warning("DPLA download failed (HTTP %s): %s", resp.status_code, url)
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
            LOG.warning("Could not download DPLA file %s: %s", url, err)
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
        """Attach a DPLA item to a Person."""
        result = AttachResult()
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return result

        downloaded_paths: dict[int, str] = {}
        images = images_to_attach if images_to_attach is not None else []
        for img in images:
            if progress_callback:
                progress_callback(
                    _("Downloading file %(num)d...") % {"num": img.index + 1}
                )
            local_p = self.download_one(parsed, img)
            if local_p:
                downloaded_paths[img.index] = local_p
                result.downloaded += 1
            else:
                result.failed.append(img.url)

        with DbTxn(_("Attach DPLA Record"), self.db) as trans:
            repo = self._repository(trans, result)
            source = self._source(trans, parsed, repo, result)
            citation = self._citation(trans, parsed, source, result)
            result.citation_handle = citation.get_handle()

            if citation.get_handle() not in person.get_citation_list():
                person.add_citation(citation.get_handle())
                result.person_linked = True

            if event_type is not None:
                self._link_or_create_event(
                    person, event_type, citation, parsed, trans, result
                )

            cit_media = set(citation.get_media_list())
            for img in images:
                local_file = downloaded_paths.get(img.index)
                m_path = local_file or img.url
                m_handle = img.media_handle
                if not m_handle:
                    media = Media()
                    media.set_path(m_path)
                    media.set_mime_type(img.mime_type)
                    desc = f"{parsed['title']} (DPLA Item {parsed['id']})"
                    media.set_description(desc)
                    if img.object_id:
                        attr = SrcAttribute()
                        attr.set_type("DPLA Object ID")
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
        """Link existing event or create new one for this record."""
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

        evt = Event()
        evt.set_type(event_type)
        if parsed.get("date_obj"):
            evt.set_date_object(parsed["date_obj"])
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


# ------------------------------------------------------------
#
# Images (Multi-Archive Citation Scan)
#
# ------------------------------------------------------------
def image_data(parsed: dict[str, Any]) -> dict[str, Any]:
    """
    Return what the Multi-Archive Citation Scan needs to know of an item's
    image. DPLA only has a thumbnail; the full image is on the contributing
    institution's page, so the item is linked rather than downloaded.
    """
    if not parsed.get("image_url"):
        return {}
    return {"image": True, "download": "link"}
