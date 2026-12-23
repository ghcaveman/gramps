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
Europeana cultural heritage platform implementation of the GWizard import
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
from urllib.parse import urlparse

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
from .gwizardeuropeanapages import page_number, classify_page
from .gwizardgedcom import GedGWizard
from .gwizardeuropeanatranslate import (
    TRANSLATION_NOTE_TYPE,
    Translation,
    text_languages,
)
from .gwizardeuropeanausage import (
    KIND_DOWNLOAD,
    KIND_RECORD,
    KIND_SEARCH,
    EuropeanaUsage,
    shared_usage,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

EUROPEANA_REPOSITORY_NAME = "Europeana"
EUROPEANA_REPOSITORY_URL = "https://www.europeana.eu"
EUROPEANA_REPOSITORY_ADDRESS = (
    "Prins Willem-Alexanderhof 5, 2595 BE The Hague, Netherlands"
)
EUROPEANA_ID_ATTRIBUTE = "EUROPEANA_ID"
EUROPEANA_URL_ATTRIBUTE = "EUROPEANA_URL"
EUROPEANA_MEDIA_FOLDER = "Europeana"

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


def parse_europeana_date(date_data: Any) -> Date | None:
    """Parse Europeana date into Gramps Date object."""
    date_str = ""
    if isinstance(date_data, list) and date_data:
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
    year_match = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", date_str)
    if year_match:
        dt = Date()
        dt.set_year(int(year_match.group(1)))
        return dt
    try:
        return dateparser.parse(date_str)
    except Exception:
        return None


def translation_note(translation: Translation) -> Note:
    """Return a new note holding a record's translation."""
    note = Note(translation.note_text())
    note.set_type(NoteType((NoteType.CUSTOM, TRANSLATION_NOTE_TYPE)))
    return note


# ------------------------------------------------------------
#
# EuropeanaCatalogInterface
#
# ------------------------------------------------------------
class EuropeanaCatalogInterface:
    """Client for the Europeana REST API v2."""

    DEFAULT_BASE_URL = "https://api.europeana.eu/record/v2"
    SEARCH_ENDPOINT = "/search.json"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
        usage: EuropeanaUsage | None = None,
        timeout: int = 45,
    ) -> None:
        """
        Initialize Europeana API client.

        :param api_key: Europeana API key / wskey (from EUROPEANA_API_KEY env var or argument).
        :param base_url: Base URL of Europeana API.
        :param verify_ssl: SSL certificate verification flag or CA bundle.
        :param usage: Usage counter instance.
        :param timeout: Network timeout in seconds.
        """
        self.api_key = (
            api_key.strip() or os.environ.get("EUROPEANA_API_KEY", "").strip()
        )
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.usage = usage if usage is not None else shared_usage()
        self.timeout = timeout
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-Europeana/1.0 (https://gramps-project.org)",
        }
        self.session = requests.Session()
        # Why the latest search returned None (see search_failure).
        self.last_failure: RuntimeError | None = None

    def _paused(self) -> bool:
        """
        Return True, and log it, while Europeana has asked GWizard to slow
        down: a request then would only be refused again.
        """
        if not self.usage.blocked():
            return False
        LOG.warning("Europeana asked GWizard to slow down; not requesting")
        return True

    def search_records(
        self,
        query: str = "",
        creator: str = "",
        item_type: str = "",
        country: str = "",
        start_year: str = "",
        end_year: str = "",
        rows: int = 20,
        page: int = 1,
    ) -> dict[str, Any] | None:
        """
        Search historical records in Europeana.

        :param query: Free-text search terms or query string.
        :param creator: Creator / who filter.
        :param item_type: Media type filter (TEXT, IMAGE, etc.).
        :param country: Country filter.
        :param start_year: Optional start year.
        :param end_year: Optional end year.
        :param rows: Results per page.
        :param page: Page number.
        :returns: Parsed JSON response dictionary or None.
        """
        endpoint = f"{self.base_url}{self.SEARCH_ENDPOINT}"
        params: dict[str, Any] = {}
        if self.api_key:
            params["wskey"] = self.api_key

        q_terms: list[str] = []
        if query:
            q_terms.append(query.strip())
        if creator:
            q_terms.append(f'who:"{creator.strip()}"')

        params["query"] = " AND ".join(q_terms) if q_terms else "*:*"

        qf_filters: list[str] = []
        if item_type:
            qf_filters.append(f"TYPE:{item_type.upper().strip()}")
        if country:
            qf_filters.append(f"COUNTRY:{country.strip()}")
        if start_year or end_year:
            s_yr = start_year.strip() or "*"
            e_yr = end_year.strip() or "*"
            qf_filters.append(f"YEAR:[{s_yr} TO {e_yr}]")

        if qf_filters:
            params["qf"] = qf_filters

        params["rows"] = rows
        start_idx = max(1, (page - 1) * rows + 1)
        params["start"] = start_idx
        # The fullest profile: it always has the full image's address
        # (edmIsShownBy) and the description.
        params["profile"] = "rich"

        self.last_failure = None
        if self._paused():
            self.last_failure = search_failure(
                "Europeana", 429, until=self.usage.blocked_until()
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
                "Europeana search failed (HTTP %s): %s",
                resp.status_code,
                resp.text[:200],
            )
            self.last_failure = search_failure(
                "Europeana", resp.status_code, until=self.usage.blocked_until()
            )
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error querying Europeana API: %s", err)
            self.last_failure = search_failure("Europeana", err=err)
            return None

    def fetch_record(self, record_id: str) -> dict[str, Any] | None:
        """Retrieve full record details by Europeana ID."""
        rec_id = record_id.strip().lstrip("/")
        endpoint = f"{self.base_url}/{rec_id}.json"
        params = {}
        if self.api_key:
            params["wskey"] = self.api_key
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
            self.usage.record(KIND_RECORD, resp.status_code, resp.headers)
            if resp.status_code == 200:
                return resp.json()
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error fetching Europeana record %s: %s", rec_id, err)
            return None

    @staticmethod
    def extract_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract item result dicts from response."""
        if not isinstance(response, dict):
            return []
        items = response.get("items")
        if isinstance(items, list):
            return [i for i in items if isinstance(i, dict)]
        return []

    @staticmethod
    def parse_record(hit: dict[str, Any]) -> dict[str, Any]:
        """Normalize an item dictionary into a standard record structure."""
        ident = str(hit.get("id") or "").strip()

        raw_title = hit.get("title") or []
        if isinstance(raw_title, str):
            title = raw_title.strip()
        elif isinstance(raw_title, list) and raw_title:
            title = str(raw_title[0]).strip()
        else:
            title = ident or _("Europeana Record")

        raw_creator = hit.get("dcCreator") or []
        if isinstance(raw_creator, str):
            creators = [raw_creator.strip()]
        elif isinstance(raw_creator, list):
            creators = [str(c).strip() for c in raw_creator if str(c).strip()]
        else:
            creators = []

        year_data = hit.get("year")
        date_obj = parse_europeana_date(year_data)
        date_str = (
            str(year_data[0])
            if (isinstance(year_data, list) and year_data)
            else str(year_data or "")
        )
        year = date_obj.get_year() if date_obj else None

        raw_desc = hit.get("dcDescription") or []
        if isinstance(raw_desc, str):
            descriptions = [raw_desc.strip()]
        elif isinstance(raw_desc, list):
            descriptions = [str(d).strip() for d in raw_desc if str(d).strip()]
        else:
            descriptions = []

        raw_country = hit.get("country") or []
        countries = (
            [str(c) for c in raw_country]
            if isinstance(raw_country, list)
            else ([str(raw_country)] if raw_country else [])
        )

        raw_dp = hit.get("dataProvider") or []
        data_provider = (
            str(raw_dp[0])
            if (isinstance(raw_dp, list) and raw_dp)
            else str(raw_dp or "")
        )

        web_url = str(
            hit.get("guid") or f"https://www.europeana.eu/item{ident}"
        ).strip()
        preview_imgs = hit.get("edmPreview") or []
        thumb_url = (
            str(preview_imgs[0])
            if (isinstance(preview_imgs, list) and preview_imgs)
            else str(preview_imgs or "").strip()
        )

        digital_objects = record_media(hit, ident, title, thumb_url)

        return {
            "id": ident,
            "identifier": ident,
            "title": title,
            "creators": creators,
            "creator_str": "; ".join(creators),
            "date": date_str,
            "date_str": date_str,
            "year": year,
            "date_obj": date_obj,
            "country": countries,
            "data_provider": data_provider,
            "description": descriptions,
            "ocr_text": descriptions,
            "language": hit.get("language"),
            "text_languages": text_languages(hit),
            "web_url": web_url,
            "image_url": digital_objects[0]["url"] if digital_objects else "",
            "digital_objects": digital_objects,
        }


# ------------------------------------------------------------
#
# EuropeanaGWizard
#
# ------------------------------------------------------------
class EuropeanaGWizard(GedGWizard):
    """Load Europeana records into an in-memory database."""

    def connect(self, **kwargs: Any) -> bool:
        """Run connect step."""
        return self.run_step("connect", **kwargs)

    def load(self, **kwargs: Any) -> list[Person]:
        """Run load step and return loaded individuals."""
        return self.run_step("load", **kwargs)

    def close(self) -> None:
        """Close in-memory source database."""
        source_db = self.context.get("source_db")
        if source_db is not None:
            source_db.close()

    def _connect(self, **kwargs: Any) -> bool:
        """Configure search parameters or hits for loading."""
        query = str(kwargs.get("query") or "").strip()
        hits = kwargs.get("hits")
        if not query and not hits:
            LOG.error("Europeana connection requires a query or selected hits")
            return False

        self.context["query"] = query
        self.context["hits"] = hits
        # Translations made in the search window, by Europeana ID.
        self.context["translations"] = kwargs.get("translations") or {}
        self.context["rows"] = kwargs.get("limit", kwargs.get("rows", 20))
        self.context["client"] = kwargs.get("client") or EuropeanaCatalogInterface()
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load selected Europeana records into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            raise RuntimeError("Europeana connection has not been configured.")

        hits = self.context.get("hits")
        if hits is None:
            resp = client.search_records(
                query=self.context["query"],
                rows=int(self.context.get("rows", 20)),
            )
            if resp is None:
                raise RuntimeError(_("Europeana search failed."))
            hits = EuropeanaCatalogInterface.extract_hits(resp)
        elif isinstance(hits, dict):
            hits = EuropeanaCatalogInterface.extract_hits(hits)

        if not isinstance(hits, list):
            raise RuntimeError(_("Invalid Europeana results list."))

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        people: list[Person] = []

        try:
            with DbTxn(_("Load Europeana Records"), source_db) as trans:
                repo = Repository()
                repo.set_name(EUROPEANA_REPOSITORY_NAME)
                repo.set_type(RepositoryType(RepositoryType.LIBRARY))
                url = Url()
                url.set_path(EUROPEANA_REPOSITORY_URL)
                url.set_type(UrlType(UrlType.WEB_HOME))
                repo.add_url(url)
                source_db.add_repository(repo, trans)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = EuropeanaCatalogInterface.parse_record(hit)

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

                    source = Source()
                    source.set_title(parsed["title"])
                    source.set_author(
                        parsed["creator_str"]
                        or parsed["data_provider"]
                        or EUROPEANA_REPOSITORY_NAME
                    )
                    pub_lines = [
                        parsed.get("data_provider")
                        and f"Data Provider: {parsed['data_provider']}",
                        parsed.get("date_str") and f"Year: {parsed['date_str']}",
                        parsed.get("id") and f"Europeana ID: {parsed['id']}",
                        parsed.get("web_url"),
                    ]
                    source.set_publication_info("\n".join(l for l in pub_lines if l))
                    rref = RepoRef()
                    rref.set_reference_handle(repo.handle)
                    rref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
                    source.add_repo_reference(rref)
                    source_db.add_source(source, trans)

                    citation = Citation()
                    citation.set_reference_handle(source.handle)
                    citation.set_page(f"Record {parsed['id']}")
                    if parsed.get("id"):
                        attr = SrcAttribute()
                        attr.set_type(EUROPEANA_ID_ATTRIBUTE)
                        attr.set_value(parsed["id"])
                        citation.add_attribute(attr)
                    if parsed.get("web_url"):
                        attr = SrcAttribute()
                        attr.set_type(EUROPEANA_URL_ATTRIBUTE)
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
                    translation = self.context["translations"].get(parsed["id"])
                    if translation is not None:
                        note = translation_note(translation)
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

                    cat = classify_page(
                        f"{parsed['title']} {' '.join(parsed['description'])}"
                    )
                    evt_type = EventType.CUSTOM
                    evt_name = "Cultural Heritage Record"
                    if "Church" in cat:
                        evt_type = EventType.BAPTISM
                        evt_name = ""
                    elif "Government" in cat:
                        evt_type = EventType.PROBATE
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
                _(
                    "No individuals could be recognized in the selected Europeana records."
                )
            )

        self.context["source_db"] = source_db
        return people


# ------------------------------------------------------------
#
# Status dataclasses for Attacher
#
# ------------------------------------------------------------
@dataclass
class ImageStatus:
    """Status of an image from Europeana."""

    index: int
    object_id: str
    filename: str
    size: int
    url: str
    mime_type: str
    status: str = IMAGE_NEW
    media_handle: MediaHandle = MediaHandle("")
    media_path: str = ""
    # Europeana's small copy, saved when the archive's file cannot be had.
    preview_url: str = ""
    # False when the rights statement only allows linking to the file.
    download: bool = True


# ------------------------------------------------------------
#
# ExistingCitation
#
# ------------------------------------------------------------
@dataclass
class ExistingCitation:
    """A Europeana citation already on the person."""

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
    """Comparison of a Europeana record against the tree."""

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
    translation_added: bool = False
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
# EuropeanaRecordAttacher
#
# ------------------------------------------------------------
class EuropeanaRecordAttacher:
    """Attach a Europeana record, source, citation, and media to a Person."""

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
        """Return target directory for downloaded media."""
        base = (
            media_path(self.db)
            if base_path_configured(self.db)
            else os.path.join(tempfile.gettempdir(), "GWizardEuropeana")
        )
        safe_id = re.sub(r"[^\w\-]", "_", item_id or "unknown")
        return os.path.join(base, EUROPEANA_MEDIA_FOLDER, safe_id)

    def download_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Return absolute path for downloaded image."""
        fname = image.filename or f"item_{image.index + 1}.jpg"
        return os.path.join(self.download_folder(str(parsed.get("id") or "")), fname)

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
                preview_url=str(dobj.get("preview_url") or ""),
                download=bool(dobj.get("download", True)),
            )
            # An earlier version linked the small copy: that is this image.
            media_handle = (
                index.get(img.url)
                or index.get(img.object_id)
                or index.get(img.preview_url)
            )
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
        """Find existing Europeana citations linked to this person."""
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
                if str(a.get_type()) == EUROPEANA_ID_ATTRIBUTE:
                    ident = str(a.get_value() or "").strip()
            if ident or "Europeana" in src_title:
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
        """Find the Europeana repository in the tree."""
        wanted = EUROPEANA_REPOSITORY_NAME.casefold()
        for r in self.db.iter_repositories():
            if str(r.get_name() or "").strip().casefold() == wanted:
                return r
        return None

    def _repository(self, trans: DbTxn, result: AttachResult) -> Repository:
        """Return or create Europeana repository."""
        existing = self._find_repository()
        if existing is not None:
            return existing
        repo = Repository()
        repo.set_name(EUROPEANA_REPOSITORY_NAME)
        repo.set_type(RepositoryType(RepositoryType.LIBRARY))
        url = Url()
        url.set_path(EUROPEANA_REPOSITORY_URL)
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
        """Return or create Source object for Europeana."""
        existing = self._find_source(parsed, repo.get_handle())
        if existing is not None:
            return existing
        src = Source()
        src.set_title(parsed.get("title") or "")
        src.set_author(
            parsed.get("creator_str")
            or parsed.get("data_provider")
            or EUROPEANA_REPOSITORY_NAME
        )
        pub_parts = [
            parsed.get("data_provider") and f"Data Provider: {parsed['data_provider']}",
            parsed.get("date_str") and f"Date: {parsed['date_str']}",
            parsed.get("id") and f"Europeana ID: {parsed['id']}",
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
        """Find an existing Citation by Europeana ID or URL."""
        target_id = str(parsed.get("id") or "").strip()
        target_url = str(parsed.get("web_url") or "").strip()
        for cit in self.db.iter_citations():
            for a in cit.get_attribute_list():
                if str(a.get_type()) == EUROPEANA_ID_ATTRIBUTE and target_id:
                    if str(a.get_value() or "").strip() == target_id:
                        return cit
                if str(a.get_type()) == EUROPEANA_URL_ATTRIBUTE and target_url:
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
        cit.set_page(f"Record {parsed['id']}")
        if parsed.get("id"):
            attr = SrcAttribute()
            attr.set_type(EUROPEANA_ID_ATTRIBUTE)
            attr.set_value(parsed["id"])
            cit.add_attribute(attr)
        if parsed.get("web_url"):
            attr = SrcAttribute()
            attr.set_type(EUROPEANA_URL_ATTRIBUTE)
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

    def _add_translation(
        self,
        trans: DbTxn,
        citation: Citation,
        translation: Translation,
        result: AttachResult,
    ) -> None:
        """
        Add the translation to the citation as a note of its own, unless it
        has one between these languages (which the user may have corrected).
        The caller commits the citation.
        """
        for handle in citation.get_note_list():
            note = self.db.get_note_from_handle(handle)
            if (
                note.get_type().xml_str() == TRANSLATION_NOTE_TYPE
                and note.get().startswith(translation.heading())
            ):
                return
        note = translation_note(translation)
        self.db.add_note(note, trans)
        citation.add_note(note.get_handle())
        result.translation_added = True

    def download_one(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """
        Download image to disk and return path: the archive's own file, or
        Europeana's small copy when that cannot be had.
        """
        target_path = self.download_path(parsed, image)
        path = self._fetch(image.url, target_path)
        if not path and image.preview_url and image.preview_url != image.url:
            stem = os.path.splitext(target_path)[0].removesuffix("_full")
            path = self._fetch(image.preview_url, f"{stem}.jpg")
        return path

    def _fetch(self, url: str, target_path: str) -> str:
        """Download url to target_path and return it, or '' on failure."""
        if os.path.isfile(target_path) and os.path.getsize(target_path) > 0:
            return target_path
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        part_path = target_path + ".part"
        try:
            resp = self.session.get(
                url,
                stream=True,
                timeout=self.timeout,
                headers={"User-Agent": "Gramps-GWizard-Europeana/1.0"},
            )
            if resp.status_code != 200:
                LOG.warning(
                    "Europeana download failed (HTTP %s): %s",
                    resp.status_code,
                    url,
                )
                return ""
            if "html" in str(resp.headers.get("Content-Type") or "").lower():
                LOG.warning("Not an image but a web page: %s", url)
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
            LOG.warning("Could not download Europeana image %s: %s", url, err)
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
        translation: Translation | None = None,
    ) -> AttachResult:
        """Attach a Europeana record, and its translation if given, to a Person."""
        result = AttachResult()
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return result

        downloaded_paths: dict[int, str] = {}
        images = images_to_attach if images_to_attach is not None else []
        for img in images:
            if img.media_handle or not img.download:
                # In the tree already, or only to be linked.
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

        with DbTxn(_("Attach Europeana Record"), self.db) as trans:
            repo = self._repository(trans, result)
            source = self._source(trans, parsed, repo, result)
            citation = self._citation(trans, parsed, source, result)
            result.citation_handle = citation.get_handle()
            if translation is not None:
                self._add_translation(trans, citation, translation, result)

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
                    media.set_mime_type(
                        (mimetypes.guess_type(local_file)[0] if local_file else None)
                        or img.mime_type
                    )
                    desc = f"{parsed['title']} (Europeana Record {parsed['id']})"
                    media.set_description(desc)
                    if img.object_id:
                        attr = SrcAttribute()
                        attr.set_type("Europeana Object ID")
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
# Rights statements whose media may be saved: public domain, CC0, CC BY,
# CC BY-SA and "no copyright" statements.
_FREE_RIGHTS = ("/publicdomain/", "/licenses/by/", "/licenses/by-sa/", "/NoC-")


def _first(value: Any) -> str:
    """Return the first text of a Europeana value (text, list or lang map)."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for entry in value:
            text = _first(entry)
            if text:
                return text
    if isinstance(value, dict):
        for key in ("def", "en", *value.keys()):
            if key in value:
                text = _first(value[key])
                if text:
                    return text
    return ""


def rights_allow_saving(hit: dict[str, Any]) -> bool:
    """Return whether a record's rights statement lets its media be saved."""
    rights = " ".join(str(r) for r in (hit.get("rights") or []) if isinstance(r, str))
    return any(mark in rights for mark in _FREE_RIGHTS)


def full_media(hit: dict[str, Any]) -> tuple[str, str]:
    """
    Return the address and type of the archive's own file of a record
    (edmIsShownBy) when it is an image or a PDF, else ('', '').
    """
    url = _first(hit.get("edmIsShownBy"))
    if not url:
        return "", ""
    mime = mimetypes.guess_type(urlparse(url).path)[0] or ""
    if mime.startswith("image/") or mime == "application/pdf":
        return url, mime
    kind = _first(hit.get("type")).upper()
    # Many image servers' addresses do not end in a file extension.
    if not mime and kind in ("", "IMAGE", "TEXT"):
        return url, "image/jpeg"
    return "", ""


def record_media(
    hit: dict[str, Any], ident: str, title: str, preview_url: str
) -> list[dict[str, Any]]:
    """
    Return a record's image: the archive's own file when Europeana has its
    address, else Europeana's small copy. ``download`` is False when the
    rights statement only allows linking to the archive's file.
    """
    stem = ident.replace("/", "_")
    url, mime = full_media(hit)
    if url:
        ext = mimetypes.guess_extension(mime) or ".jpg"
        return [
            {
                "object_id": f"{stem}_img",
                "url": url,
                "preview_url": preview_url,
                "download": rights_allow_saving(hit),
                "mime_type": mime,
                "description": f"{title} (Europeana)",
                # A name of its own: a small copy saved earlier is not reused.
                "filename": f"{stem}_full{ext}",
                "size": 0,
            }
        ]
    if not preview_url:
        return []
    return [
        {
            "object_id": f"{stem}_img",
            "url": preview_url,
            "preview_url": preview_url,
            "download": True,
            "mime_type": "image/jpeg",
            "description": f"{title} (Europeana preview)",
            "filename": f"{stem}.jpg",
            "size": 0,
        }
    ]


def image_data(hit: dict[str, Any]) -> dict[str, Any]:
    """
    Return what the Multi-Archive Citation Scan needs to know of a record's
    media: the full media (edmIsShownBy) or the preview, downloaded only
    when its rights statement allows it, otherwise linked.
    """
    url = _first(hit.get("edmIsShownBy")) or _first(hit.get("edmPreview"))
    if not url:
        return {}
    free = rights_allow_saving(hit)
    return {"image": True, "image_url": url, "download": "file" if free else "link"}


def record_hit(data: dict[str, Any]) -> dict[str, Any]:
    """
    Turn a full record (the record API's {"object": ...}) into the shape of
    a search hit, so parse_record and image_data accept it.
    """
    record = data.get("object") if isinstance(data, dict) else None
    if not isinstance(record, dict):
        return data if isinstance(data, dict) else {}
    aggregation = (record.get("aggregations") or [{}])[0] or {}
    proxies = record.get("proxies") or []
    title = ""
    for proxy in proxies:
        title = _first(proxy.get("dcTitle"))
        if title:
            break
    preview = _first((record.get("europeanaAggregation") or {}).get("edmPreview"))
    hit: dict[str, Any] = {
        "id": str(record.get("about") or ""),
        "title": [title] if title else [],
        "rights": [_first(aggregation.get("edmRights"))],
    }
    shown = _first(aggregation.get("edmIsShownBy"))
    if shown:
        hit["edmIsShownBy"] = [shown]
    if preview:
        hit["edmPreview"] = [preview]
    at = _first(aggregation.get("edmIsShownAt"))
    if at:
        hit["edmIsShownAt"] = [at]
    return hit
