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
Geni world family tree implementation of the GWizard import and merge framework.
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
from .gwizardgenipages import classify_page
from .gwizardgedcom import GedGWizard
from .gwizardgeniusage import (
    KIND_FAMILY,
    KIND_PROFILE,
    KIND_SEARCH,
    GeniUsage,
    shared_usage,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

GENI_REPOSITORY_NAME = "Geni"
GENI_REPOSITORY_URL = "https://www.geni.com"
GENI_ID_ATTRIBUTE = "GENI_ID"
GENI_URL_ATTRIBUTE = "GENI_URL"
GENI_MEDIA_FOLDER = "Geni"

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


def parse_geni_date(date_dict_or_str: Any) -> Date | None:
    """Parse a Geni date dictionary or string into a Gramps Date object."""
    if isinstance(date_dict_or_str, dict):
        yr = date_dict_or_str.get("year")
        mo = date_dict_or_str.get("month")
        day = date_dict_or_str.get("day")
        if yr:
            dt = Date()
            if mo and day:
                dt.set_yr_mon_day(int(yr), int(mo), int(day))
            else:
                dt.set_year(int(yr))
            return dt
        fmt = date_dict_or_str.get("formatted_date")
        if fmt:
            date_dict_or_str = fmt

    date_str = str(date_dict_or_str or "").strip()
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


# ------------------------------------------------------------
#
# GeniCatalogInterface
#
# ------------------------------------------------------------
class GeniCatalogInterface:
    """Client for the Geni REST API."""

    DEFAULT_BASE_URL = "https://www.geni.com/api"
    SEARCH_ENDPOINT = "/profile/search"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
        usage: GeniUsage | None = None,
        timeout: int = 45,
    ) -> None:
        """
        Initialize the Geni API client.

        :param api_key: Geni API key or OAuth access token; defaults to the GENI_API_KEY
            environment variable. Sent only in the Authorization header.
        :param base_url: Base URL of Geni API.
        :param verify_ssl: SSL certificate verification flag or CA bundle.
        :param usage: Usage counter instance.
        :param timeout: Network timeout in seconds.
        """
        self.api_key = api_key.strip() or os.environ.get("GENI_API_KEY", "").strip()
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.usage = usage if usage is not None else shared_usage()
        self.timeout = timeout
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-Geni/1.0 (https://gramps-project.org)",
        }
        if self.api_key:
            self.headers["Authorization"] = f"Bearer {self.api_key}"
        self.session = requests.Session()
        # Why the latest search returned None (see search_failure).
        self.last_failure: RuntimeError | None = None
        # Why the latest request failed ("" after a success), and why Geni
        # refused this token ("" unless it answered 401) or refused profile
        # search (403, e.g. "Subscription required").
        self.last_error = ""
        self.access_refused = ""
        self.search_refused = ""

    def _paused(self) -> bool:
        """
        Return True, and log it, while Geni has asked GWizard to slow
        down: a request then would only be refused again.
        """
        if not self.usage.blocked():
            return False
        LOG.warning("Geni asked GWizard to slow down; not requesting")
        return True

    @staticmethod
    def _error_message(resp: Any) -> str:
        """Return Geni's error message from a failed response."""
        try:
            data = resp.json()
        except ValueError:
            data = None
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"]).strip()
            if isinstance(err, str) and err.strip():
                return err.strip()
            if data.get("error_description"):
                return str(data["error_description"]).strip()
        return str(getattr(resp, "text", "") or "").strip()[:200]

    def refusal_text(self, status: int, message: str) -> str:
        """Return a user-facing explanation of a refused Geni request."""
        if not self.api_key:
            return _(
                "Geni needs an access token, and the GENI_API_KEY environment "
                "variable is not set."
            )
        if status == 401:
            return _(
                "Geni rejected the access token in GENI_API_KEY (%s). "
                "Access tokens expire; get a new one, set GENI_API_KEY "
                "and restart Gramps."
            ) % (message or _("invalid access token"))
        if status == 403 and "subscription" in message.casefold():
            return (
                _(
                    "Geni refused the search: %s. Searching Geni profiles needs "
                    "a Geni Pro subscription on your Geni account."
                )
                % message
            )
        return _("Geni refused the request (HTTP %(status)s): %(message)s") % {
            "status": status,
            "message": message or _("no reason given"),
        }

    def _note_failure(self, kind: str, resp: Any) -> None:
        """Remember why a request failed."""
        status = int(getattr(resp, "status_code", 0) or 0)
        message = self._error_message(resp)
        self.last_error = (
            self.refusal_text(status, message)
            if status in (401, 403)
            else _("Geni request failed (HTTP %(status)s): %(message)s")
            % {"status": status, "message": message or _("no reason given")}
        )
        if status == 401:
            self.access_refused = self.last_error
        elif status == 403 and kind == KIND_SEARCH:
            self.search_refused = self.last_error

    def search_blocked_reason(self) -> str:
        """Return why profile search cannot work with this token, or ''."""
        return self.access_refused or self.search_refused

    def failure_text(self) -> str:
        """Return why the latest request failed, for showing to the user."""
        return self.last_error or _(
            "Could not reach Geni; check the internet connection."
        )

    def search_profiles(
        self,
        query: str = "",
        first_name: str = "",
        last_name: str = "",
        birth_year: str = "",
        death_year: str = "",
        location: str = "",
        rows: int = 20,
        page: int = 1,
    ) -> dict[str, Any] | None:
        """
        Search profiles in Geni World Family Tree.

        :param query: Combined name search string.
        :param first_name: Given name.
        :param last_name: Surname.
        :param birth_year: Birth year.
        :param death_year: Death year.
        :param location: Location / place string.
        :param rows: Results per page.
        :param page: Page number.
        :returns: Parsed JSON response dictionary or None.
        """
        endpoint = f"{self.base_url}{self.SEARCH_ENDPOINT}"
        params: dict[str, Any] = {}

        if query:
            params["names"] = query.strip()
        if first_name:
            params["first_name"] = first_name.strip()
        if last_name:
            params["last_name"] = last_name.strip()
        if birth_year:
            params["birth_year"] = birth_year.strip()
        if death_year:
            params["death_year"] = death_year.strip()
        if location:
            params["location"] = location.strip()

        params["count"] = rows
        params["page"] = page

        self.last_failure = None
        if self._paused():
            self.last_failure = search_failure(
                "Geni", 429, until=self.usage.blocked_until()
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
                data = resp.json()
                self.last_error = ""
                return data
            self._note_failure(KIND_SEARCH, resp)
            LOG.warning(
                "Geni profile search failed (HTTP %s): %s",
                resp.status_code,
                resp.text[:200],
            )
            self.last_failure = search_failure(
                "Geni",
                resp.status_code,
                until=self.usage.blocked_until(),
                message=self.last_error,
            )
            return None
        except (requests.RequestException, ValueError) as err:
            self.last_error = _("Could not reach Geni: %s") % err
            LOG.warning("Error querying Geni API: %s", err)
            self.last_failure = search_failure("Geni", err=err, message=self.last_error)
            return None

    def fetch_profile(self, profile_id: str) -> dict[str, Any] | None:
        """Retrieve profile details by profile ID or GUID."""
        pid = profile_id.strip().lstrip("/")
        if not pid.startswith("profile-") and pid.isdigit():
            pid = f"profile-{pid}"
        endpoint = f"{self.base_url}/{pid}"
        params: dict[str, Any] = {}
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
            self.usage.record(KIND_PROFILE, resp.status_code, resp.headers)
            if resp.status_code == 200:
                data = resp.json()
                self.last_error = ""
                return data
            self._note_failure(KIND_PROFILE, resp)
            LOG.warning(
                "Geni profile %s failed (HTTP %s): %s",
                pid,
                resp.status_code,
                resp.text[:200],
            )
            return None
        except (requests.RequestException, ValueError) as err:
            self.last_error = _("Could not reach Geni: %s") % err
            LOG.warning("Error fetching Geni profile %s: %s", pid, err)
            return None

    def fetch_immediate_family(self, profile_id: str) -> dict[str, Any] | None:
        """Retrieve immediate family nodes for a profile."""
        pid = profile_id.strip().lstrip("/")
        if not pid.startswith("profile-") and pid.isdigit():
            pid = f"profile-{pid}"
        endpoint = f"{self.base_url}/{pid}/immediate-family"
        params: dict[str, Any] = {}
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
            self.usage.record(KIND_FAMILY, resp.status_code, resp.headers)
            if resp.status_code == 200:
                data = resp.json()
                self.last_error = ""
                return data
            self._note_failure(KIND_FAMILY, resp)
            LOG.warning(
                "Geni family for %s failed (HTTP %s): %s",
                pid,
                resp.status_code,
                resp.text[:200],
            )
            return None
        except (requests.RequestException, ValueError) as err:
            self.last_error = _("Could not reach Geni: %s") % err
            LOG.warning("Error fetching Geni family for %s: %s", pid, err)
            return None

    @staticmethod
    def extract_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract profile result dicts from a search response."""
        if not isinstance(response, dict):
            return []
        for key in ("results", "profiles", "items"):
            val = response.get(key)
            if isinstance(val, list):
                return [d for d in val if isinstance(d, dict)]
        return []

    @staticmethod
    def parse_record(hit: dict[str, Any]) -> dict[str, Any]:
        """Normalize a Geni profile JSON dictionary into standard record shape."""
        ident = str(hit.get("id") or hit.get("guid") or "").strip()
        guid = str(hit.get("guid") or ident.replace("profile-", "")).strip()

        fn = str(hit.get("first_name") or "").strip()
        mn = str(hit.get("middle_name") or "").strip()
        ln = str(hit.get("last_name") or "").strip()
        maiden = str(hit.get("maiden_name") or "").strip()
        display_name = str(
            hit.get("display_name") or hit.get("name") or f"{fn} {ln}"
        ).strip()

        raw_gender = str(hit.get("gender") or "").strip().lower()
        gender = (
            "M"
            if raw_gender.startswith("m")
            else ("F" if raw_gender.startswith("f") else "")
        )

        # Birth
        birth_data = hit.get("birth") or {}
        b_date_obj = parse_geni_date(birth_data.get("date"))
        b_year = hit.get("birth_year") or (
            b_date_obj.get_year() if b_date_obj else None
        )
        b_loc = birth_data.get("location") or {}
        b_place = str(
            hit.get("birth_place")
            or b_loc.get("place_name")
            or b_loc.get("city")
            or b_loc.get("country")
            or ""
        ).strip()

        # Death
        death_data = hit.get("death") or {}
        d_date_obj = parse_geni_date(death_data.get("date"))
        d_year = hit.get("death_year") or (
            d_date_obj.get_year() if d_date_obj else None
        )
        d_loc = death_data.get("location") or {}
        d_place = str(
            hit.get("death_place")
            or d_loc.get("place_name")
            or d_loc.get("city")
            or d_loc.get("country")
            or ""
        ).strip()

        web_url = str(hit.get("url") or f"https://www.geni.com/people/{ident}")
        mugshots = hit.get("mugshot_urls") or {}
        best_photo = (
            mugshots.get("large")
            or mugshots.get("medium")
            or mugshots.get("print")
            or mugshots.get("thumb")
            or ""
        )

        digital_objects: list[dict[str, Any]] = []
        if best_photo:
            digital_objects.append(
                {
                    "object_id": f"{ident}_photo",
                    "url": best_photo,
                    "mime_type": "image/jpeg",
                    "description": f"{display_name} (Geni portrait)",
                    "filename": f"{ident}_portrait.jpg",
                    "size": 0,
                }
            )

        return {
            "id": ident,
            "guid": guid,
            "identifier": ident,
            "first_name": fn,
            "middle_name": mn,
            "last_name": ln,
            "maiden_name": maiden,
            "display_name": display_name,
            "gender": gender,
            "birth_date": b_date_obj,
            "birth_year": b_year,
            "birth_place": b_place,
            "death_date": d_date_obj,
            "death_year": d_year,
            "death_place": d_place,
            "web_url": web_url,
            "image_url": best_photo,
            "digital_objects": digital_objects,
            "raw": hit,
        }


def client_failure_text(client: Any) -> str:
    """Return the client's reason for its latest failure, or a generic one."""
    text = getattr(client, "failure_text", None)
    if callable(text):
        try:
            value = text()
        except Exception:
            value = None
        if isinstance(value, str) and value:
            return value
    return _("Geni profile search failed.")


def client_search_blocked(client: Any) -> str:
    """Return why the client cannot search Geni, or '' if it may try."""
    reason = getattr(client, "search_blocked_reason", None)
    if callable(reason):
        try:
            value = reason()
        except Exception:
            value = None
        if isinstance(value, str):
            return value
    return ""


# ------------------------------------------------------------
#
# GeniGWizard
#
# ------------------------------------------------------------
class GeniGWizard(GedGWizard):
    """Load Geni profiles into an in-memory database for merge and comparison."""

    def connect(self, **kwargs: Any) -> bool:
        """Run connect step."""
        return self.run_step("connect", **kwargs)

    def load(self, **kwargs: Any) -> list[Person]:
        """Run load step and return loaded individuals."""
        return self.run_step("load", **kwargs)

    def close(self) -> None:
        """Close in-memory source database."""
        if self.db is not None:
            self.db.close()

    def _connect(self, **kwargs: Any) -> bool:
        """Configure search parameters or hits for loading."""
        query = str(kwargs.get("query") or "").strip()
        hits = kwargs.get("hits")
        if not query and not hits:
            LOG.error("Geni connection requires a query or selected hits")
            return False

        self.context["query"] = query
        self.context["hits"] = hits
        self.context["rows"] = kwargs.get("limit", kwargs.get("rows", 20))
        self.context["client"] = kwargs.get("client") or GeniCatalogInterface()
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load selected Geni profiles into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            raise RuntimeError("Geni connection has not been configured.")

        hits = self.context.get("hits")
        if hits is None:
            resp = client.search_profiles(
                query=self.context["query"],
                rows=int(self.context.get("rows", 20)),
            )
            if resp is None:
                raise RuntimeError(client_failure_text(client))
            hits = GeniCatalogInterface.extract_hits(resp)
        elif isinstance(hits, dict):
            hits = GeniCatalogInterface.extract_hits(hits)

        if not isinstance(hits, list):
            raise RuntimeError(_("Invalid Geni results list."))

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        people: list[Person] = []

        try:
            with DbTxn(_("Load Geni Profiles"), source_db) as trans:
                repo = Repository()
                repo.set_name(GENI_REPOSITORY_NAME)
                repo.set_type(RepositoryType(RepositoryType.WEBSITE))
                url = Url()
                url.set_path(GENI_REPOSITORY_URL)
                url.set_type(UrlType(UrlType.WEB_HOME))
                repo.add_url(url)
                source_db.add_repository(repo, trans)

                source = Source()
                source.set_title(_("Geni World Family Tree"))
                source.set_author(GENI_REPOSITORY_NAME)
                rref = RepoRef()
                rref.set_reference_handle(repo.handle)
                rref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
                source.add_repo_reference(rref)
                source_db.add_source(source, trans)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = GeniCatalogInterface.parse_record(hit)

                    citation = Citation()
                    citation.set_reference_handle(source.handle)
                    citation.set_page(f"Profile {parsed['id']}")
                    if parsed.get("id"):
                        attr = SrcAttribute()
                        attr.set_type(GENI_ID_ATTRIBUTE)
                        attr.set_value(parsed["id"])
                        citation.add_attribute(attr)
                    if parsed.get("web_url"):
                        attr = SrcAttribute()
                        attr.set_type(GENI_URL_ATTRIBUTE)
                        attr.set_value(parsed["web_url"])
                        citation.add_attribute(attr)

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
                    if parsed.get("gender") == "M":
                        person.set_gender(Person.MALE)
                    elif parsed.get("gender") == "F":
                        person.set_gender(Person.FEMALE)

                    name = Name()
                    name.set_first_name(parsed["first_name"])
                    if parsed["last_name"]:
                        s = Surname()
                        s.set_surname(parsed["last_name"])
                        name.add_surname(s)
                    person.set_primary_name(name)
                    person.add_citation(citation.handle)

                    # Birth event
                    if parsed.get("birth_date") or parsed.get("birth_place"):
                        b_evt = Event()
                        b_evt.set_type(EventType(EventType.BIRTH))
                        if parsed.get("birth_date"):
                            b_evt.set_date_object(parsed["birth_date"])
                        b_evt.add_citation(citation.handle)
                        e_handle = source_db.add_event(b_evt, trans)
                        eref = EventRef()
                        eref.ref = e_handle
                        person.set_birth_ref(eref)

                    # Death event
                    if parsed.get("death_date") or parsed.get("death_place"):
                        d_evt = Event()
                        d_evt.set_type(EventType(EventType.DEATH))
                        if parsed.get("death_date"):
                            d_evt.set_date_object(parsed["death_date"])
                        d_evt.add_citation(citation.handle)
                        e_handle = source_db.add_event(d_evt, trans)
                        eref = EventRef()
                        eref.ref = e_handle
                        person.set_death_ref(eref)

                    source_db.add_person(person, trans)
                    people.append(person)
        except Exception:
            source_db.close()
            raise

        if not people:
            source_db.close()
            raise RuntimeError(
                _("No individuals could be recognized in the selected Geni profiles.")
            )

        self.db = source_db
        return people


# ------------------------------------------------------------
#
# Status dataclasses for Attacher
#
# ------------------------------------------------------------
@dataclass
class ImageStatus:
    """Status of an image / portrait from a Geni profile."""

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
    """A Geni citation already on the person."""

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
    """Comparison of a Geni profile against the tree."""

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
# GeniRecordAttacher
#
# ------------------------------------------------------------
class GeniRecordAttacher:
    """Attach a Geni profile, source, citation, and portrait to a Person."""

    def __init__(self, db: DbWriteBase, session: Any = None, timeout: int = 60) -> None:
        """
        :param db: Active Gramps database.
        :param session: Requests session for downloading.
        :param timeout: Network timeout in seconds.
        """
        self.db = db
        self.session = session if session is not None else requests
        self.timeout = timeout

    def download_folder(self, profile_id: str) -> str:
        """Return the target directory for downloaded portraits."""
        base = (
            media_path(self.db)
            if base_path_configured(self.db)
            else os.path.join(tempfile.gettempdir(), "GWizardGeni")
        )
        return os.path.join(base, GENI_MEDIA_FOLDER, profile_id or "unknown")

    def download_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Return the absolute path for a downloaded portrait."""
        fname = image.filename or f"portrait_{image.index + 1}.jpg"
        return os.path.join(self.download_folder(str(parsed.get("id") or "")), fname)

    def review(
        self, person_handle: PersonHandle, parsed: dict[str, Any]
    ) -> RecordReview:
        """Analyze how the profile compares with citations and media in the tree."""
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
        """Find existing Geni citations linked to this person."""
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
                if str(a.get_type()) == GENI_ID_ATTRIBUTE:
                    ident = str(a.get_value() or "").strip()
            if ident or "Geni" in src_title:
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
        """Find the Geni repository in the tree."""
        wanted = GENI_REPOSITORY_NAME.casefold()
        for r in self.db.iter_repositories():
            if str(r.get_name() or "").strip().casefold() == wanted:
                return r
        return None

    def _repository(self, trans: DbTxn, result: AttachResult) -> Repository:
        """Return or create the Geni repository."""
        existing = self._find_repository()
        if existing is not None:
            return existing
        repo = Repository()
        repo.set_name(GENI_REPOSITORY_NAME)
        repo.set_type(RepositoryType(RepositoryType.WEBSITE))
        url = Url()
        url.set_path(GENI_REPOSITORY_URL)
        url.set_type(UrlType(UrlType.WEB_HOME))
        repo.add_url(url)
        self.db.add_repository(repo, trans)
        result.repository_created = True
        return repo

    def _find_source(self, repo_handle: RepositoryHandle) -> Source | None:
        """Find existing Geni World Family Tree source."""
        title = _("Geni World Family Tree")
        for s in self.db.iter_sources():
            if str(s.get_title() or "").strip().casefold() == title.casefold():
                if any(
                    r.get_reference_handle() == repo_handle
                    for r in s.get_reporef_list()
                ):
                    return s
        return None

    def _source(self, trans: DbTxn, repo: Repository, result: AttachResult) -> Source:
        """Return or create Source object for Geni."""
        existing = self._find_source(repo.get_handle())
        if existing is not None:
            return existing
        src = Source()
        src.set_title(_("Geni World Family Tree"))
        src.set_author(GENI_REPOSITORY_NAME)
        src.set_publication_info("https://www.geni.com")
        rref = RepoRef()
        rref.set_reference_handle(repo.get_handle())
        rref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
        src.add_repo_reference(rref)
        self.db.add_source(src, trans)
        result.source_created = True
        return src

    def _find_citation(self, parsed: dict[str, Any]) -> Citation | None:
        """Find an existing Citation by Geni ID or URL."""
        target_id = str(parsed.get("id") or "").strip()
        target_url = str(parsed.get("web_url") or "").strip()
        for cit in self.db.iter_citations():
            for a in cit.get_attribute_list():
                if str(a.get_type()) == GENI_ID_ATTRIBUTE and target_id:
                    if str(a.get_value() or "").strip() == target_id:
                        return cit
                if str(a.get_type()) == GENI_URL_ATTRIBUTE and target_url:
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
        cit.set_page(f"Profile {parsed['id']}")
        if parsed.get("id"):
            attr = SrcAttribute()
            attr.set_type(GENI_ID_ATTRIBUTE)
            attr.set_value(parsed["id"])
            cit.add_attribute(attr)
        if parsed.get("web_url"):
            attr = SrcAttribute()
            attr.set_type(GENI_URL_ATTRIBUTE)
            attr.set_value(parsed["web_url"])
            cit.add_attribute(attr)

        note_text = (
            f"{parsed.get('display_name')}\nGeni Profile: {parsed.get('web_url')}"
        )
        note = Note(note_text)
        note.set_type(NoteType(NoteType.CITATION))
        self.db.add_note(note, trans)
        cit.add_note(note.get_handle())

        self.db.add_citation(cit, trans)
        result.citation_created = True
        return cit

    def download_one(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Download portrait to disk and return path."""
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
                headers={"User-Agent": "Gramps-GWizard-Geni/1.0"},
            )
            if resp.status_code != 200:
                LOG.warning(
                    "Geni download failed (HTTP %s): %s", resp.status_code, image.url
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
            LOG.warning("Could not download Geni portrait %s: %s", image.url, err)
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
        """Attach a Geni profile to a Person."""
        result = AttachResult()
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return result

        downloaded_paths: dict[int, str] = {}
        images = images_to_attach if images_to_attach is not None else []
        for img in images:
            if progress_callback:
                progress_callback(
                    _("Downloading portrait %(num)d...") % {"num": img.index + 1}
                )
            local_p = self.download_one(parsed, img)
            if local_p:
                downloaded_paths[img.index] = local_p
                result.downloaded += 1
            else:
                result.failed.append(img.url)

        with DbTxn(_("Attach Geni Profile"), self.db) as trans:
            repo = self._repository(trans, result)
            source = self._source(trans, repo, result)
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
                    desc = f"{parsed['display_name']} (Geni Portrait)"
                    media.set_description(desc)
                    if img.object_id:
                        attr = SrcAttribute()
                        attr.set_type("Geni Object ID")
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
        if ev_int == EventType.BIRTH and parsed.get("birth_date"):
            evt.set_date_object(parsed["birth_date"])
        elif ev_int == EventType.DEATH and parsed.get("death_date"):
            evt.set_date_object(parsed["death_date"])

        evt.set_description(f"Geni Profile: {parsed['display_name']}")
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
    Return what the Multi-Archive Citation Scan needs to know of a
    profile's photo: its largest size, when the profile has one.
    """
    url = str(parsed.get("image_url") or "")
    if not url:
        return {}
    return {"image": True, "image_url": url, "download": "file"}
