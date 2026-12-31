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
Canadiana and Héritage (CRKN) implementation of the GWizard import framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import datetime
import html
import logging
import os
import re
from typing import Any
from urllib.parse import urljoin, urlparse

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.datehandler import parser as dateparser
from gramps.gen.types import PersonHandle
from gramps.gen.lib import (
    Person,
    Name,
    Surname,
    Event,
    EventRef,
    EventType,
    Citation,
    Source,
    Repository,
    RepositoryType,
    RepoRef,
    Media,
    MediaRef,
    Place,
    PlaceName,
    Attribute,
    AttributeType,
    Url,
    Date,
)
from gramps.gen.lib.date import Today
from gramps.gen.const import GRAMPS_LOCALE as glocale
from .gwizard_filemerge_recordscan import search_failure
from .gwizardcanadianamatch import extract_years_from_text
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

CANADIANA_REPOSITORY_NAME = "Canadiana / Héritage (CRKN)"
CANADIANA_SOURCE_TITLE = "Canadiana / Héritage Microfilm Collection"
CANADIANA_ID_ATTRIBUTE = "Canadiana ID"
CANADIANA_SITE_URL = "https://heritage.canadiana.ca"

_ID_REGEX = re.compile(
    r"^(?:oocihm\.)?lac_reel_[a-zA-Z0-9_-]+$|^[a-zA-Z]-?\d+$", re.IGNORECASE
)


def is_canadiana_id(value: str) -> bool:
    """Check if a string matches a Canadiana/Héritage reel identifier."""
    val = (value or "").strip()
    return bool(_ID_REGEX.match(val))


def extract_canadiana_id(text: str) -> str | None:
    """Extract a Canadiana/Héritage reel identifier from a string or URL."""
    val = (text or "").strip()
    if is_canadiana_id(val):
        return val
    match = re.search(r"canadiana\.ca/view/([a-zA-Z0-9_.-]+)", val, re.IGNORECASE)
    if match:
        return match.group(1)
    return None


def get_canadiana_id(person: Person) -> str | None:
    """Return the person's Canadiana ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (CANADIANA_ID_ATTRIBUTE, "Héritage ID", "Heritage ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def retry_until(response: Any) -> datetime.datetime | None:
    """Return when the site's Retry-After header (in seconds) says to ask again."""
    text = str(response.headers.get("Retry-After") or "").strip()
    if not text.isdigit():
        return None
    now = datetime.datetime.now(datetime.timezone.utc)
    return now + datetime.timedelta(seconds=int(text))


# ------------------------------------------------------------
#
# CanadianaInterface
#
# ------------------------------------------------------------
class CanadianaInterface:
    """Client for querying Canadiana / Héritage search and IIIF image services."""

    BASE_URL = "https://heritage.canadiana.ca"
    SEARCH_URL = "https://heritage.canadiana.ca/search"

    def __init__(
        self,
        base_url: str = BASE_URL,
        verify_ssl: bool | str | None = None,
    ) -> None:
        """Initialize the Canadiana client."""
        self.base_url = base_url.rstrip("/")
        self.search_url = f"{self.base_url}/search"
        self.headers: dict[str, str] = {
            "Accept": "text/html,application/xhtml+xml,application/json",
            "User-Agent": "Gramps-GWizard-Canadiana/1.0",
        }

        if verify_ssl is not None:
            self.verify_ssl = verify_ssl
        else:
            ca_env = os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get(
                "SSL_CERT_FILE"
            )
            if ca_env and os.path.isfile(ca_env):
                self.verify_ssl = ca_env
            else:
                user_combined = os.path.expanduser(r"~\certs\COMBINED_PEM.pem")
                if os.path.isfile(user_combined):
                    self.verify_ssl = user_combined
                else:
                    self.verify_ssl = True

    def parse_search_html(self, html_text: str) -> list[dict[str, Any]]:
        """Parse structured records from Canadiana search results HTML."""
        records: list[dict[str, Any]] = []
        sections = re.findall(
            r"<section class=\"search-item\">(.*?)</section>", html_text, re.DOTALL
        )

        for sec in sections:
            # 1. Title and URL
            title = ""
            url = ""
            link_match = re.search(
                r"<a\s+[^>]*href=\"([^\"]*view[^\"]*)\"[^>]*>(.*?)</a>",
                sec,
                re.DOTALL,
            )
            if link_match:
                url = link_match.group(1).strip()
                title = re.sub(r"<[^>]+>", " ", link_match.group(2)).strip()
                title = " ".join(html.unescape(title).split())

            # 2. Extract Identifier (reel number or slug)
            ident = ""
            id_match = re.search(
                r"<dt[^>]*>\s*Identifier\s*</dt>\s*<dd[^>]*>(.*?)</dd>",
                sec,
                re.DOTALL | re.IGNORECASE,
            )
            if id_match:
                clean_dd = re.sub(r"<br\s*/?>", "\n", id_match.group(1), flags=re.I)
                id_lines = [
                    re.sub(r"<[^>]+>", "", l).strip() for l in clean_dd.splitlines()
                ]
                valid_ids = [l for l in id_lines if l]
                if valid_ids:
                    ident = valid_ids[0]

            if not ident and url:
                ident = extract_canadiana_id(url) or ""

            # 3. Document Source
            doc_source = ""
            src_match = re.search(
                r"<dt[^>]*>\s*Document source\s*</dt>\s*<dd[^>]*>(.*?)</dd>",
                sec,
                re.DOTALL | re.IGNORECASE,
            )
            if src_match:
                doc_source = re.sub(r"<[^>]+>", " ", src_match.group(1)).strip()
                doc_source = " ".join(html.unescape(doc_source).split())

            # 4. Image count
            image_count = 0
            img_match = re.search(r"(\d+)\s+images", sec, re.IGNORECASE)
            if img_match:
                try:
                    image_count = int(img_match.group(1))
                except (ValueError, TypeError):
                    pass

            if title or url:
                records.append(
                    {
                        "title": title,
                        "url": url,
                        "identifier": ident,
                        "document_source": doc_source or "Library and Archives Canada",
                        "image_count": image_count,
                    }
                )

        return records

    def search_records(
        self,
        query: str,
        limit: int = 10,
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Search Canadiana / Héritage collections by query text. Raises the
        search_failure error when the site does not answer properly, so that
        a failed search is never taken for "nothing found".
        """
        import requests

        clean_q = (query or "").strip()
        if not clean_q:
            return []

        params = {"q": clean_q}
        try:
            response = requests.get(
                self.search_url,
                params=params,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
        except Exception as err:
            LOG.warning("Canadiana search failed: %s", err)
            raise search_failure("Canadiana", err=err) from err
        if response.status_code != 200:
            LOG.warning("Canadiana search failed: HTTP %s", response.status_code)
            raise search_failure(
                "Canadiana", response.status_code, until=retry_until(response)
            )
        return self.parse_search_html(response.text)[:limit]

    def get_item_images(
        self,
        item_url_or_slug: str,
        limit: int = 5,
        timeout: int = 30,
    ) -> list[dict[str, str]]:
        """Fetch IIIF image URLs for a Canadiana item."""
        import requests

        target = item_url_or_slug
        if not target.startswith("http"):
            slug = item_url_or_slug.strip().lstrip("/")
            target = f"{self.base_url}/view/{slug}/1"
        elif not re.search(r"/\d+$", target):
            target = f"{target.rstrip('/')}/1"

        images: list[dict[str, str]] = []
        try:
            response = requests.get(
                target,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if response.status_code == 200:
                for m in re.finditer(
                    r"data-url=\"([^\"]+)\"[^>]*data-uri=\"([^\"]+)\"",
                    response.text,
                ):
                    img_url = m.group(1).strip()
                    iiif_info = m.group(2).strip()
                    images.append(
                        {
                            "image_url": img_url,
                            "iiif_info": iiif_info,
                        }
                    )
                    if len(images) >= limit:
                        break
        except Exception as err:
            LOG.warning("Canadiana get_item_images failed: %s", err)

        return images


# ------------------------------------------------------------
#
# CanadianaGWizard
#
# ------------------------------------------------------------
class CanadianaGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging Canadiana and Héritage
    archival records into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the CanadianaGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the Canadiana query."""
        query = str(kwargs.get("query", "")).strip()
        records_data = kwargs.get("records_data")
        if not query and records_data is None:
            LOG.error("A search query or records data is required for Canadiana.")
            return False

        self.context["query"] = query
        self.context["given_name"] = str(kwargs.get("given_name", "")).strip()
        self.context["surname"] = str(kwargs.get("surname", "")).strip()
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load records from Canadiana into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            client = CanadianaInterface()

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")
        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        else:
            q = self.context.get("query", "")
            if not q:
                given = self.context.get("given_name", "")
                surn = self.context.get("surname", "")
                q = f"{given} {surn}".strip()

            records = client.search_records(query=q, limit=10)

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load Canadiana Records"), source_db) as trans:
            repo = Repository()
            repo.set_name(CANADIANA_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            url = Url()
            url.set_path(CANADIANA_SITE_URL)
            url.set_description(CANADIANA_REPOSITORY_NAME)
            repo.add_url(url)
            repo_handle = source_db.add_repository(repo, trans)

            source = Source()
            source.set_title(CANADIANA_SOURCE_TITLE)
            source.set_author(_("Library and Archives Canada / CRKN"))
            ref = RepoRef()
            ref.ref = repo_handle
            source.add_repo_reference(ref)
            source_handle = source_db.add_source(source, trans)

            for rec in records:
                person = Person()
                name_obj = Name()

                given = rec.get("given_name") or self.context.get("given_name", "")
                surn = rec.get("surname") or self.context.get("surname", "")
                title = rec.get("title", "")

                # A reel's title ("Militia rolls : 1812") is not a person's
                # name, so without a name the person is left unnamed.
                name_obj.set_first_name(str(given).strip())
                if surn:
                    s_obj = Surname()
                    s_obj.set_surname(str(surn).strip())
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Event
                event = Event()
                event.set_type(EventType((EventType.CUSTOM, _("Archive record"))))
                event.set_description(str(title or _("Canadiana Archival Record")))

                years = extract_years_from_text(f"{title} {rec.get('description', '')}")
                if years:
                    y1, _y2 = years
                    d = Date()
                    d.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, y1, False))
                    event.set_date_object(d)

                ev_handle = source_db.add_event(event, trans)
                eref = EventRef()
                eref.ref = ev_handle
                person.add_event_ref(eref)

                # Citation
                ident = str(rec.get("identifier") or "")
                rec_url = str(rec.get("url") or "")
                citation = Citation()
                citation.set_reference_handle(source_handle)
                citation.set_page(ident or rec_url)
                citation.set_date_object(Today())
                c_handle = source_db.add_citation(citation, trans)
                person.add_citation(c_handle)

                # Attributes & URL
                if ident:
                    attr = Attribute()
                    attr.set_type(AttributeType(CANADIANA_ID_ATTRIBUTE))
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if rec_url:
                    url_obj = Url()
                    url_obj.set_path(rec_url)
                    url_obj.set_description(_("Canadiana record"))
                    person.add_url(url_obj)

                # Media if available
                image_urls = rec.get("images") or []
                for img in image_urls:
                    media_url = (
                        img if isinstance(img, str) else img.get("image_url", "")
                    )
                    if media_url:
                        media = Media()
                        media.set_path(media_url)
                        media.set_mime_type("image/jpeg")
                        media.set_description(title or _("Canadiana Microfilm Image"))
                        m_handle = source_db.add_media(media, trans)
                        mref = MediaRef()
                        mref.ref = m_handle
                        person.add_media_reference(mref)

                source_db.add_person(person, trans)
                persons_created.append(person)

        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply the resolutions, with the record's ID when its row is chosen."""
        return self.apply_with_id("canid", CANADIANA_ID_ATTRIBUTE, **kwargs)
