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
Internet Archive genealogy collection implementation of the GWizard import
and merge framework.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import copy
import datetime
import logging
import mimetypes
import os
import re
import tempfile
from dataclasses import dataclass, field
from xml.etree import ElementTree
from typing import Any, Callable
from urllib.parse import quote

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
from .gwizardiapages import page_number
from .gwizardgedcom import GedGWizard
from .gwizardiausage import (
    KIND_DOWNLOAD,
    KIND_METADATA,
    KIND_SEARCH,
    IaUsage,
    shared_usage,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

IA_REPOSITORY_NAME = "Internet Archive"
IA_REPOSITORY_URL = "https://archive.org"
IA_REPOSITORY_ADDRESS = "300 Funston Ave, San Francisco, CA 94118, USA"
IA_ID_ATTRIBUTE = "IA_ID"
IA_URL_ATTRIBUTE = "IA_URL"
IA_MEDIA_FOLDER = "InternetArchive"
# The scan of the book a citation is for, such as "leaf17".
IA_PAGE_ATTRIBUTE = "IA_PAGE"
# The key of a search hit that holds the page chosen in the preview window.
PAGE_KEY = "gwizard_page"

# Volumes of one item searched for a name, at most.
MAX_VOLUMES = 6
# Asked of a page image: at least this many pixels wide (or the full size).
PAGE_WIDTH = 2000
# HTTP answers of a server that is overloaded or down for the moment.
BUSY_STATUSES = (500, 502, 503, 504)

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


def citation_page(parsed: dict[str, Any]) -> str:
    """Return a citation's volume/page: the page chosen, and the identifier."""
    label = str(parsed.get("page_label") or "")
    ident = f"Identifier {parsed['identifier']}"
    return f"{label}, {ident}" if label else ident


def parse_ia_date(date_str: str) -> Date | None:
    """Parse date or year string into Gramps Date object."""
    date_str = (date_str or "").strip()
    if not date_str:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", date_str)
    if m:
        dt = Date()
        dt.set_yr_mon_day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return dt
    year_match = re.search(r"\b(1[6-9]\d\d|20\d\d)\b", date_str)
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
# IaTemporaryError
#
# ------------------------------------------------------------
class IaTemporaryError(RuntimeError):
    """
    A search got no answer this time but may well get one later.

    ``paused`` is True when Internet Archive asked GWizard to slow down, so
    asking again at once is no use; otherwise it was too slow to answer,
    could not be reached or was overloaded.
    """

    def __init__(self, message: str, paused: bool = False) -> None:
        """Remember whether Internet Archive asked for a pause."""
        super().__init__(message)
        self.paused = paused


# ------------------------------------------------------------
#
# Pages of a book
#
# ------------------------------------------------------------
class IaPagesError(RuntimeError):
    """The pages of a book cannot be shown; the message says why."""


@dataclass
class BookPages:
    """
    The pages of one book (or one volume of an item) and where a name is.

    Internet Archive numbers a book's scans ("leaves") from 0. Some, such as
    colour cards, are not shown to readers, so a scan's place among the pages
    shown ("n14") is not its number ("leaf17"). The search inside a book
    answers with scan numbers, which "/page/leaf17" takes as they are.
    """

    identifier: str
    base_url: str
    # The volume's name; the identifier for an item that is one book.
    volume: str
    # The scans shown to readers, in order.
    leaves: list[int]
    # Text around the name, by scan; and the page numbers printed.
    texts: dict[int, str] = field(default_factory=dict)
    printed: dict[int, str] = field(default_factory=dict)

    def _address(self, kind: str) -> str:
        """Return the start of the book's page addresses."""
        address = f"{self.base_url}/{kind}/{quote(self.identifier)}"
        if self.volume != self.identifier:
            address += f"/{quote(self.volume)}"
        return address

    def image_url(self, leaf: int) -> str:
        """Return the address of a page's picture."""
        return f"{self._address('download')}/page/leaf{leaf}_w{PAGE_WIDTH}.jpg"

    def web_url(self, leaf: int) -> str:
        """Return the address that opens the online book at a page."""
        return f"{self._address('details')}/page/n{self.leaves.index(leaf)}"

    def label(self, leaf: int) -> str:
        """Return a page's name: "Page 12 (scan 17)", or "Scan 17"."""
        printed = self.printed.get(leaf, "")
        text = (
            _("Page %(page)s (scan %(scan)d)") % {"page": printed, "scan": leaf}
            if printed
            else _("Scan %d") % leaf
        )
        if self.volume != self.identifier:
            text = f"{self.volume}, {text}"
        return text

    def page(self, leaf: int) -> dict[str, Any]:
        """Return a page as parse_record reads it from a hit's PAGE_KEY."""
        key = f"leaf{leaf}"
        if self.volume != self.identifier:
            key = f"{self.volume}/{key}"
        return {
            "key": key,
            "label": self.label(leaf),
            "image_url": self.image_url(leaf),
            "web_url": self.web_url(leaf),
            "text": self.texts.get(leaf, ""),
        }


# Collections of books that can only be borrowed (or not even that).
_LENDING_COLLECTIONS = {"inlibrary", "printdisabled"}


def is_borrow_only(details: dict[str, Any]) -> bool:
    """
    Return whether a book can only be borrowed, from its metadata or a search
    hit (which names the collections it is in).
    """
    if str(details.get("access-restricted-item")).lower() == "true":
        return True
    names = details.get("collection") or []
    if isinstance(names, str):
        names = [names]
    return any(str(name) in _LENDING_COLLECTIONS for name in names)


def borrow_only_text() -> str:
    """Return why a book that can only be borrowed is not shown."""
    return _(
        "This book can only be borrowed, so Internet Archive does not let its "
        "pages be shown here. You can open it in your browser and borrow it there."
    )


def item_volumes(meta: dict[str, Any]) -> list[str]:
    """Return an item's volumes: the names its page text files start with."""
    names = [str(f.get("name") or "") for f in meta.get("files") or []]
    for ending in ("_djvu.xml", "_djvu.txt", "_scandata.xml"):
        found = {name[: -len(ending)] for name in names if name.endswith(ending)}
        if found:
            return sorted(found)
    return []


def shown_leaves(scandata: bytes) -> list[int]:
    """Return the scans shown to readers, from a book's scandata.xml."""
    try:
        root = ElementTree.fromstring(scandata)
    except ElementTree.ParseError:
        return []
    leaves = []
    for page in root.iter():
        if page.tag.rsplit("}", 1)[-1] != "page":
            continue
        shown = "true"
        for child in page:
            if child.tag.rsplit("}", 1)[-1] == "addToAccessFormats":
                shown = (child.text or "").strip().lower()
        number = str(page.get("leafNum") or "")
        if shown != "false" and number.isdigit():
            leaves.append(int(number))
    return leaves


def passages_by_leaf(reply: Any) -> dict[int, list[str]]:
    """Return the passages of a search inside a book, by scan."""
    found: dict[int, list[str]] = {}
    matches = reply.get("matches") if isinstance(reply, dict) else None
    for match in matches if isinstance(matches, list) else []:
        text = re.sub(
            r"</?IA_FTS_MATCH>|\{\{\{|\}\}\}", "", str(match.get("text") or "")
        )
        text = " ".join(text.split())
        for part in match.get("par") or []:
            leaf = part.get("page")
            if isinstance(leaf, int) and text not in found.setdefault(leaf, []):
                found[leaf].append(text)
    return found


# ------------------------------------------------------------
#
# IaCatalogInterface
#
# ------------------------------------------------------------
class IaCatalogInterface:
    """Client for the Internet Archive search and metadata APIs."""

    DEFAULT_BASE_URL = "https://archive.org"
    SEARCH_ENDPOINT = "/advancedsearch.php"
    # Full-text search inside the scanned books (the service behind the
    # site's "Search text contents"). It is marked beta by Internet Archive,
    # so callers fall back to search_records() when it fails.
    FULLTEXT_ENDPOINT = "/services/search/beta/page_production/"
    METADATA_ENDPOINT = "/metadata"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
        usage: IaUsage | None = None,
        timeout: int = 45,
    ) -> None:
        """
        Initialize the Internet Archive API client.

        :param base_url: Base URL of Internet Archive.
        :param verify_ssl: SSL verification flag or CA bundle.
        :param usage: Usage counter instance.
        :param timeout: Network timeout in seconds.
        """
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl if verify_ssl is not None else True
        self.usage = usage if usage is not None else shared_usage()
        self.timeout = timeout
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-IA/1.0 (https://gramps-project.org)",
        }
        self.session = requests.Session()

    def _paused(self) -> bool:
        """
        Return True, and log it, while Internet Archive has asked GWizard to slow
        down: a request then would only be refused again.
        """
        if not self.usage.blocked():
            return False
        LOG.warning("Internet Archive asked GWizard to slow down; not requesting")
        return True

    def search_records(
        self,
        query: str,
        collection: str = "genealogy",
        mediatype: str = "texts",
        start_year: str = "",
        end_year: str = "",
        rows: int = 20,
        page: int = 1,
        sort: str = "downloads desc",
    ) -> dict[str, Any] | None:
        """
        Search historical records in Internet Archive.

        :param query: Free-text search terms or query fragment.
        :param collection: Primary collection name, default 'genealogy'.
        :param mediatype: Media type, default 'texts'.
        :param start_year: Optional start year.
        :param end_year: Optional end year.
        :param rows: Number of results per page.
        :param page: Page number of results.
        :param sort: Sort field and direction.
        :returns: Parsed JSON dictionary or None.
        """
        endpoint = f"{self.base_url}{self.SEARCH_ENDPOINT}"

        query_parts: list[str] = []
        if collection:
            query_parts.append(f"collection:({collection})")
        if mediatype:
            query_parts.append(f"mediatype:({mediatype})")

        clean_q = query.strip()
        if clean_q:
            query_parts.append(f"({clean_q})")

        if start_year or end_year:
            s_yr = start_year.strip() or "1600"
            e_yr = end_year.strip() or str(datetime.date.today().year)
            query_parts.append(f"year:[{s_yr} TO {e_yr}]")

        full_query = " AND ".join(query_parts) if query_parts else "*:*"

        params: dict[str, Any] = {
            "q": full_query,
            "fl[]": [
                "identifier",
                "title",
                "creator",
                "date",
                "year",
                "description",
                "mediatype",
                "collection",
                "publisher",
            ],
            "rows": rows,
            "page": page,
            "output": "json",
        }
        if sort:
            params["sort[]"] = sort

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
            self.usage.record(KIND_SEARCH, resp.status_code, resp.headers)
            if resp.status_code == 200:
                return resp.json()
            LOG.warning(
                "IA search failed (HTTP %s): %s", resp.status_code, resp.text[:200]
            )
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error querying Internet Archive: %s", err)
            return None

    def search_fulltext(
        self,
        query: str,
        rows: int = 25,
        page: int = 1,
        raise_temporary: bool = False,
    ) -> list[dict[str, Any]] | None:
        """
        Search the text inside Internet Archive books.

        Each returned hit is the item's metadata (identifier, title, year,
        creator, collection, ...) plus ``snippets``: the passages that
        matched, with the matched words wrapped in {{{ and }}}. Returns
        None when the search fails.

        :param query: Lucene-style query, e.g. '"John Smith" AND
            (collection:allen_county OR collection:americana)'.
        :param rows: Number of hits per page.
        :param page: Page number of results.
        :param raise_temporary: Raise IaTemporaryError, instead of returning
            None, for a failure that may well be gone later (no answer in
            time, an overloaded server, or a pause Internet Archive asked
            for).
        """
        endpoint = f"{self.base_url}{self.FULLTEXT_ENDPOINT}"
        params: dict[str, Any] = {
            "service_backend": "fts",
            "user_query": query,
            "hits_per_page": rows,
            "page": page,
        }
        slow_down = _("Internet Archive asked GWizard to slow down.")
        if self._paused():
            if raise_temporary:
                raise IaTemporaryError(slow_down, paused=True)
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
            if resp.status_code != 200:
                LOG.warning(
                    "IA full-text search failed (HTTP %s): %s",
                    resp.status_code,
                    resp.text[:200],
                )
                if raise_temporary and resp.status_code == 429:
                    raise IaTemporaryError(slow_down, paused=True)
                if raise_temporary and resp.status_code in BUSY_STATUSES:
                    raise IaTemporaryError(
                        _("Internet Archive is busy (HTTP %s).") % resp.status_code
                    )
                return None
            return self.extract_fulltext_hits(resp.json())
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error in Internet Archive full-text search: %s", err)
            if raise_temporary and isinstance(
                err, (requests.Timeout, requests.ConnectionError)
            ):
                raise IaTemporaryError(
                    _("Internet Archive did not answer in time.")
                    if isinstance(err, requests.Timeout)
                    else _("Internet Archive could not be reached.")
                ) from err
            return None

    @staticmethod
    def extract_fulltext_hits(response: Any) -> list[dict[str, Any]] | None:
        """
        Return the hits of a full-text search response as item dictionaries
        with a ``snippets`` list, or None when the response is not a
        successful search.
        """
        if not isinstance(response, dict):
            return None
        body = (response.get("response") or {}).get("body")
        if not isinstance(body, dict):
            return None
        hits = (body.get("hits") or {}).get("hits")
        if not isinstance(hits, list):
            return None
        found: list[dict[str, Any]] = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            fields = hit.get("fields")
            if not isinstance(fields, dict) or not fields.get("identifier"):
                continue
            item = dict(fields)
            text = (hit.get("highlight") or {}).get("text") or []
            if isinstance(text, str):
                text = [text]
            item["snippets"] = [str(t) for t in text if str(t).strip()]
            found.append(item)
        return found

    def fetch_metadata(self, identifier: str) -> dict[str, Any] | None:
        """Retrieve full metadata for an Internet Archive item."""
        ident = identifier.strip().strip("/")
        if not ident:
            return None
        endpoint = f"{self.base_url}{self.METADATA_ENDPOINT}/{ident}"
        if self._paused():
            return None
        try:
            resp = self.session.get(
                endpoint,
                headers=self.headers,
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            self.usage.record(KIND_METADATA, resp.status_code, resp.headers)
            if resp.status_code == 200:
                return resp.json()
            return None
        except (requests.RequestException, ValueError) as err:
            LOG.warning("Error fetching IA metadata for %s: %s", ident, err)
            return None

    def _get(self, url: str, **params: str) -> Any:
        """
        Return a successful response, or None. Counts as a details query.
        Raises IaPagesError when the search inside a book is refused (403).
        """
        if self._paused():
            return None
        try:
            resp = self.session.get(
                url,
                headers=self.headers,
                params=params or None,
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
        except requests.RequestException as err:
            LOG.warning("Error fetching %s: %s", url, err)
            return None
        self.usage.record(KIND_METADATA, resp.status_code, resp.headers)
        if resp.status_code != 200:
            LOG.warning("%s returned HTTP %s", url, resp.status_code)
            if resp.status_code == 403 and url.endswith("/inside.php"):
                # What the search inside a borrow-only book answers.
                raise IaPagesError(borrow_only_text())
            return None
        return resp

    def _get_json(self, url: str, **params: str) -> Any:
        """Return a JSON reply, or None."""
        resp = self._get(url, **params)
        try:
            return resp.json() if resp is not None else None
        except ValueError:
            return None

    def find_pages(self, identifier: str, phrases: list[str]) -> BookPages:
        """
        Return a book's pages, with the text around a name on those that
        have it. About five requests; more for an item of several volumes,
        whose volumes are searched until one has the name.

        :param identifier: The item's identifier.
        :param phrases: The name as it may be written: "John Smith",
            "Smith John" (punctuation does not matter).
        :raises IaPagesError: When the pages cannot be shown.
        """
        meta = self.fetch_metadata(identifier)
        if not meta or not meta.get("files"):
            raise IaPagesError(
                _("Internet Archive did not return this book's details.")
            )
        if is_borrow_only(meta.get("metadata") or {}):
            raise IaPagesError(borrow_only_text())
        volumes = item_volumes(meta)
        if not volumes:
            raise IaPagesError(_("This item has no scanned pages."))
        server = str(meta.get("server") or meta.get("d1") or "")
        passages: dict[int, list[str]] = {}
        volume = volumes[0]
        if server.endswith(".archive.org"):
            for candidate in volumes[:MAX_VOLUMES]:
                for phrase in phrases:
                    reply = self._get_json(
                        f"https://{server}/fulltext/inside.php",
                        item_id=identifier,
                        doc=candidate,
                        path=str(meta.get("dir") or ""),
                        q=f'"{phrase}"',
                    )
                    for leaf, texts in passages_by_leaf(reply).items():
                        passages.setdefault(leaf, []).extend(texts)
                if passages:
                    volume = candidate
                    break

        files = f"{self.base_url}/download/{quote(identifier)}/{quote(volume)}"
        resp = self._get(f"{files}_scandata.xml")
        leaves = shown_leaves(resp.content) if resp is not None else []
        if not leaves:
            leaves = sorted(passages)
        if not leaves:
            raise IaPagesError(_("Internet Archive did not list this book's pages."))
        numbers = self._get_json(f"{files}_page_numbers.json")
        listed = numbers.get("pages") if isinstance(numbers, dict) else None
        return BookPages(
            identifier=identifier,
            base_url=self.base_url,
            volume=volume,
            leaves=leaves,
            texts={
                leaf: "\n".join(texts)
                for leaf, texts in sorted(passages.items())
                if leaf in leaves
            },
            printed={
                entry["leafNum"]: str(entry["pageNumber"])
                for entry in (listed if isinstance(listed, list) else [])
                if isinstance(entry, dict)
                and isinstance(entry.get("leafNum"), int)
                and entry.get("pageNumber")
            },
        )

    @staticmethod
    def extract_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract item doc dictionaries from a search response."""
        if not isinstance(response, dict):
            return []
        resp_obj = response.get("response")
        if isinstance(resp_obj, dict):
            docs = resp_obj.get("docs")
            if isinstance(docs, list):
                return [d for d in docs if isinstance(d, dict)]
        docs_direct = response.get("docs")
        if isinstance(docs_direct, list):
            return [d for d in docs_direct if isinstance(d, dict)]
        return []

    @staticmethod
    def parse_record(hit: dict[str, Any]) -> dict[str, Any]:
        """Normalize an Internet Archive item doc into a standard record structure."""
        ident = str(hit.get("identifier") or "").strip()
        title = str(hit.get("title") or ident or "").strip()

        raw_creator = hit.get("creator") or []
        if isinstance(raw_creator, str):
            creators = [raw_creator.strip()]
        elif isinstance(raw_creator, list):
            creators = [str(c).strip() for c in raw_creator if str(c).strip()]
        else:
            creators = []

        date_str = str(hit.get("date") or hit.get("year") or "").strip()
        year_match = re.search(r"\b(1[6-9]\d\d|20\d\d)\b", date_str)
        year = int(year_match.group(1)) if year_match else None

        raw_desc = hit.get("description") or []
        if isinstance(raw_desc, str):
            descriptions = [raw_desc.strip()]
        elif isinstance(raw_desc, list):
            descriptions = [str(d).strip() for d in raw_desc if str(d).strip()]
        else:
            descriptions = []

        web_url = f"https://archive.org/details/{ident}" if ident else ""
        thumb_url = f"https://archive.org/services/img/{ident}" if ident else ""
        pdf_url = f"https://archive.org/download/{ident}/{ident}.pdf" if ident else ""

        digital_objects: list[dict[str, Any]] = []
        if thumb_url:
            digital_objects.append(
                {
                    "object_id": f"{ident}_thumb",
                    "url": thumb_url,
                    "mime_type": "image/jpeg",
                    "description": f"{title} (Cover thumbnail)",
                    "filename": f"{ident}_thumb.jpg",
                    "size": 0,
                }
            )

        # The page chosen in the preview window takes the cover's place.
        page = hit.get(PAGE_KEY) or {}
        if page:
            name = re.sub(r"[^\w.-]+", "_", f"{ident}_{page['key']}")
            digital_objects = [
                {
                    "object_id": f"{ident}/{page['key']}",
                    "url": page["image_url"],
                    "mime_type": "image/jpeg",
                    "description": f"{title}, {page['label']}",
                    "filename": f"{name}.jpg",
                    "size": 0,
                }
            ]

        publisher = str(hit.get("publisher") or "").strip()
        raw_snippets = hit.get("snippets") or []
        if isinstance(raw_snippets, str):
            raw_snippets = [raw_snippets]
        snippets = [str(s) for s in raw_snippets if str(s).strip()]

        return {
            "id": ident,
            "identifier": ident,
            "title": title,
            "creators": creators,
            "creator_str": "; ".join(creators),
            "date": date_str,
            "date_str": date_str,
            "year": year,
            "page": 1,
            "publisher": publisher,
            "web_url": web_url,
            "image_url": thumb_url,
            "thumbnail_url": thumb_url,
            "pdf_url": pdf_url,
            "description": descriptions,
            "ocr_text": descriptions,
            "digital_objects": digital_objects,
            "snippets": snippets,
            "borrow_only": is_borrow_only(hit),
            "page_key": page.get("key", ""),
            "page_label": page.get("label", ""),
            "page_url": page.get("web_url", ""),
            "page_text": page.get("text", ""),
        }


# ------------------------------------------------------------
#
# IaGWizard
#
# ------------------------------------------------------------
class IaGWizard(GedGWizard):
    """Load Internet Archive records and reuse the GWizard merge workflow."""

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
            LOG.error("IA connection requires a query or selected hits")
            return False

        self.context["query"] = query
        self.context["hits"] = hits
        # The person as the record shows them (given, middle, surname,
        # birth_year, death_year), e.g. read from a matched passage. When
        # absent, the name is taken from the query.
        self.context["person"] = dict(kwargs.get("person") or {})
        self.context["rows"] = kwargs.get("limit", kwargs.get("rows", 20))
        self.context["start_year"] = str(kwargs.get("start_year") or "")
        self.context["end_year"] = str(kwargs.get("end_year") or "")
        self.context["collection"] = str(kwargs.get("collection") or "genealogy")
        self.context["mediatype"] = str(kwargs.get("mediatype") or "texts")
        self.context["client"] = kwargs.get("client") or IaCatalogInterface()
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load selected Internet Archive records into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            raise RuntimeError("IA connection has not been configured.")

        hits = self.context.get("hits")
        if hits is None:
            resp = client.search_records(
                query=self.context["query"],
                collection=self.context.get("collection", "genealogy"),
                mediatype=self.context.get("mediatype", "texts"),
                start_year=self.context.get("start_year", ""),
                end_year=self.context.get("end_year", ""),
                rows=int(self.context.get("rows", 20)),
            )
            if resp is None:
                raise RuntimeError(_("Internet Archive search failed."))
            hits = IaCatalogInterface.extract_hits(resp)
        elif isinstance(hits, dict):
            hits = IaCatalogInterface.extract_hits(hits)

        if not isinstance(hits, list):
            raise RuntimeError(_("Invalid Internet Archive results list."))

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        people: list[Person] = []

        try:
            with DbTxn(_("Load Internet Archive Records"), source_db) as trans:
                repo = Repository()
                repo.set_name(IA_REPOSITORY_NAME)
                repo.set_type(RepositoryType(RepositoryType.LIBRARY))
                url = Url()
                url.set_path(IA_REPOSITORY_URL)
                url.set_type(UrlType(UrlType.WEB_HOME))
                repo.add_url(url)
                source_db.add_repository(repo, trans)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = IaCatalogInterface.parse_record(hit)

                    # The person as the record shows them, else the query's
                    # name, else a name in the title.
                    shown = self.context.get("person") or {}
                    q_words = _clean_words(self.context.get("query") or "")
                    cand_given = " ".join(
                        p for p in (shown.get("given"), shown.get("middle")) if p
                    ) or (q_words[0] if q_words else "")
                    cand_surname = str(shown.get("surname") or "") or (
                        q_words[-1] if len(q_words) > 1 else ""
                    )

                    if not cand_given and not cand_surname:
                        t_words = _clean_words(parsed["title"])
                        if len(t_words) >= 2:
                            cand_given = t_words[0]
                            cand_surname = t_words[-1]

                    if not cand_given and not cand_surname:
                        continue

                    # Source: Book / Document
                    source = Source()
                    source.set_title(parsed["title"])
                    source.set_author(parsed["creator_str"] or IA_REPOSITORY_NAME)
                    pub_lines = [
                        parsed.get("publisher"),
                        parsed.get("date_str") and f"Date: {parsed['date_str']}",
                        parsed.get("identifier")
                        and f"Identifier: {parsed['identifier']}",
                        parsed.get("web_url"),
                    ]
                    source.set_publication_info("\n".join(l for l in pub_lines if l))
                    rref = RepoRef()
                    rref.set_reference_handle(repo.handle)
                    rref.set_media_type(SourceMediaType(SourceMediaType.BOOK))
                    source.add_repo_reference(rref)
                    source_db.add_source(source, trans)

                    # Citation
                    citation = Citation()
                    citation.set_reference_handle(source.handle)
                    citation.set_page(citation_page(parsed))
                    if parsed.get("page_key"):
                        attr = SrcAttribute()
                        attr.set_type(IA_PAGE_ATTRIBUTE)
                        attr.set_value(parsed["page_key"])
                        citation.add_attribute(attr)
                    if parsed.get("identifier"):
                        attr = SrcAttribute()
                        attr.set_type(IA_ID_ATTRIBUTE)
                        attr.set_value(parsed["identifier"])
                        citation.add_attribute(attr)
                    if parsed.get("web_url"):
                        attr = SrcAttribute()
                        attr.set_type(IA_URL_ATTRIBUTE)
                        attr.set_value(parsed.get("page_url") or parsed["web_url"])
                        citation.add_attribute(attr)

                    dt_obj = parse_ia_date(parsed["date_str"])
                    if dt_obj:
                        citation.set_date_object(dt_obj)

                    passages = [
                        re.sub(r"\{\{\{|\}\}\}", "", text)
                        for text in parsed.get("snippets") or []
                    ]
                    note_parts = []
                    if parsed.get("page_text"):
                        note_parts.append(
                            _("Text on this page:") + "\n" + parsed["page_text"]
                        )
                    elif passages:
                        note_parts.append(
                            _("Passages naming the person:")
                            + "\n"
                            + "\n".join(f"\u2022 {p}" for p in passages)
                        )
                    note_parts.extend(parsed["description"])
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

                    person = Person()
                    name = Name()
                    name.set_first_name(cand_given)
                    if cand_surname:
                        s = Surname()
                        s.set_surname(cand_surname)
                        name.add_surname(s)
                    person.set_primary_name(name)
                    person.add_citation(citation.handle)

                    # Birth and death come only from years the record gives
                    # for the person; the publication date is the citation's
                    # date, never an event date of the person.
                    for year, etype in (
                        (shown.get("birth_year"), EventType.BIRTH),
                        (shown.get("death_year"), EventType.DEATH),
                    ):
                        if not year:
                            continue
                        event = Event()
                        event.set_type(EventType(etype))
                        date = Date()
                        date.set_yr_mon_day(int(year), 0, 0)
                        event.set_date_object(date)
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
                    "No individuals could be recognized in the selected Internet Archive records."
                )
            )

        self.db = source_db
        self.context["source_db"] = source_db
        return people


# ------------------------------------------------------------
#
# Status dataclasses for Attacher
#
# ------------------------------------------------------------
@dataclass
class ImageStatus:
    """Status of an image / document in the Internet Archive record."""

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
    """An Internet Archive citation already on the person."""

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
    """Comparison of an Internet Archive record against the tree."""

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
# IaRecordAttacher
#
# ------------------------------------------------------------
class IaRecordAttacher:
    """Attach an Internet Archive record, source, citation, and images to a Person."""

    def __init__(self, db: DbWriteBase, session: Any = None, timeout: int = 60) -> None:
        """
        :param db: The active Gramps database.
        :param session: Requests session for downloading.
        :param timeout: Network timeout in seconds.
        """
        self.db = db
        self.session = session if session is not None else requests
        self.timeout = timeout

    def download_folder(self, identifier: str) -> str:
        """Return the target directory for downloaded files."""
        base = (
            media_path(self.db)
            if base_path_configured(self.db)
            else os.path.join(tempfile.gettempdir(), "GWizardIA")
        )
        return os.path.join(base, IA_MEDIA_FOLDER, identifier or "unknown")

    def download_path(self, parsed: dict[str, Any], image: ImageStatus) -> str:
        """Return the absolute path for a downloaded image."""
        fname = image.filename or f"item_{image.index + 1}.jpg"
        return os.path.join(
            self.download_folder(str(parsed.get("identifier") or "")), fname
        )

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
        """Find existing Internet Archive citations linked to this person."""
        found: list[ExistingCitation] = []
        target_id = str(parsed.get("identifier") or "").strip()
        for c_handle in person.get_citation_list():
            citation = self.db.get_citation_from_handle(c_handle)
            if citation is None:
                continue
            src = self.db.get_source_from_handle(citation.get_reference_handle())
            src_title = str(src.get_title() or "") if src else ""
            ident = ""
            for a in citation.get_attribute_list():
                if str(a.get_type()) == IA_ID_ATTRIBUTE:
                    ident = str(a.get_value() or "").strip()
            if ident or "Internet Archive" in src_title:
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
        """Find the Internet Archive repository in the tree."""
        wanted = IA_REPOSITORY_NAME.casefold()
        for r in self.db.iter_repositories():
            if str(r.get_name() or "").strip().casefold() == wanted:
                return r
        return None

    def _repository(self, trans: DbTxn, result: AttachResult) -> Repository:
        """Return or create the Internet Archive repository."""
        existing = self._find_repository()
        if existing is not None:
            return existing
        repo = Repository()
        repo.set_name(IA_REPOSITORY_NAME)
        repo.set_type(RepositoryType(RepositoryType.LIBRARY))
        url = Url()
        url.set_path(IA_REPOSITORY_URL)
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
        """Return or create Source object for the Internet Archive item."""
        existing = self._find_source(parsed, repo.get_handle())
        if existing is not None:
            return existing
        src = Source()
        src.set_title(parsed.get("title") or "")
        src.set_author(parsed.get("creator_str") or IA_REPOSITORY_NAME)
        pub_parts = [
            parsed.get("publisher"),
            parsed.get("date_str") and f"Date: {parsed['date_str']}",
            parsed.get("identifier") and f"Identifier: {parsed['identifier']}",
            parsed.get("web_url"),
        ]
        src.set_publication_info("\n".join(p for p in pub_parts if p))
        rref = RepoRef()
        rref.set_reference_handle(repo.get_handle())
        rref.set_media_type(SourceMediaType(SourceMediaType.BOOK))
        src.add_repo_reference(rref)
        self.db.add_source(src, trans)
        result.source_created = True
        return src

    def _find_citation(self, parsed: dict[str, Any]) -> Citation | None:
        """
        Find an existing Citation by identifier or URL, and for the same page:
        another page of the same book needs a citation of its own.
        """
        target_id = str(parsed.get("identifier") or "").strip()
        target_url = str(parsed.get("web_url") or "").strip()
        target_page = str(parsed.get("page_key") or "")
        for cit in self.db.iter_citations():
            cited_page = ""
            for a in cit.get_attribute_list():
                if str(a.get_type()) == IA_PAGE_ATTRIBUTE:
                    cited_page = str(a.get_value() or "").strip()
            if cited_page != target_page:
                continue
            for a in cit.get_attribute_list():
                if str(a.get_type()) == IA_ID_ATTRIBUTE and target_id:
                    if str(a.get_value() or "").strip() == target_id:
                        return cit
                if str(a.get_type()) == IA_URL_ATTRIBUTE and target_url:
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
        cit.set_page(citation_page(parsed))
        if parsed.get("page_key"):
            attr = SrcAttribute()
            attr.set_type(IA_PAGE_ATTRIBUTE)
            attr.set_value(parsed["page_key"])
            cit.add_attribute(attr)
        if parsed.get("identifier"):
            attr = SrcAttribute()
            attr.set_type(IA_ID_ATTRIBUTE)
            attr.set_value(parsed["identifier"])
            cit.add_attribute(attr)
        if parsed.get("web_url"):
            attr = SrcAttribute()
            attr.set_type(IA_URL_ATTRIBUTE)
            attr.set_value(parsed.get("page_url") or parsed["web_url"])
            cit.add_attribute(attr)

        dt_obj = parse_ia_date(parsed["date_str"])
        if dt_obj:
            cit.set_date_object(dt_obj)

        note_lines = [
            parsed.get("page_url") or parsed.get("web_url"),
            parsed.get("date_str"),
            parsed.get("page_text"),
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
                headers={"User-Agent": "Gramps-GWizard-IA/1.0"},
            )
            if resp.status_code != 200:
                LOG.warning(
                    "IA download failed (HTTP %s): %s", resp.status_code, image.url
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
            LOG.warning("Could not download IA file %s: %s", image.url, err)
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
        """Attach an Internet Archive record to a Person."""
        result = AttachResult()
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return result

        downloaded_paths: dict[int, str] = {}
        images = images_to_attach if images_to_attach is not None else []
        for img in images:
            if img.media_handle:
                # Already in the tree: it is linked below as it is.
                continue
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

        with DbTxn(_("Attach Internet Archive Record"), self.db) as trans:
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
                    desc = f"{parsed['title']} ({citation_page(parsed)})"
                    media.set_description(desc)
                    if img.object_id:
                        attr = SrcAttribute()
                        attr.set_type("IA Object ID")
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
        dt_obj = parse_ia_date(parsed["date_str"])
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


# ------------------------------------------------------------
#
# Images (Multi-Archive Citation Scan)
#
# ------------------------------------------------------------
def image_data(parsed: dict[str, Any]) -> dict[str, Any]:
    """
    Return what the Multi-Archive Citation Scan needs to know of an item's
    images. Internet Archive items are mostly whole books, so the item is
    linked (its page opens the book) rather than downloaded.
    """
    if not parsed.get("identifier"):
        return {}
    return {"image": True, "download": "link"}
