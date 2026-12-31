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
Genealogie Online Data API (OAuth2) implementation of the GWizard import framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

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
    Note,
    NoteType,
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
from .gwizardgenealogieonlinematch import extract_years
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

GENEALOGIEONLINE_REPOSITORY_NAME = "Genealogie Online (Coret Genealogie)"
GENEALOGIEONLINE_SOURCE_TITLE = "Genealogie Online Publication"
GENEALOGIEONLINE_ID_ATTRIBUTE = "Genealogie Online ID"
GENEALOGIEONLINE_SITE_URL = "https://www.genealogieonline.nl"

_ID_REGEX = re.compile(
    r"^(?:[a-zA-Z0-9_-]+/)?(?:I|P|IND|person_)?\d+$|^[a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+$",
    re.IGNORECASE,
)


def is_genealogieonline_id(value: str) -> bool:
    """Check if a string matches a Genealogie Online individual identifier."""
    val = (value or "").strip()
    return bool(_ID_REGEX.match(val))


def extract_genealogieonline_id(text: str) -> str | None:
    """Extract a Genealogie Online publication and individual ID from a URL or text."""
    val = (text or "").strip()
    if is_genealogieonline_id(val):
        return val
    match = re.search(
        r"genealogieonline\.nl/(?:[a-z]{2}/)?([a-zA-Z0-9_-]+)/([a-zA-Z0-9_.-]+)",
        val,
        re.IGNORECASE,
    )
    if match:
        return f"{match.group(1)}/{match.group(2)}"
    return None


def get_genealogieonline_id(person: Person) -> str | None:
    """Return the person's Genealogie Online ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (
            GENEALOGIEONLINE_ID_ATTRIBUTE,
            "GenealogieOnline ID",
            "GO ID",
        ):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def genealogieonline_date_to_gramps(value: Any) -> Date:
    """Convert a Genealogie Online date representation to a Gramps Date."""
    date = Date()
    if not value:
        return date

    if isinstance(value, dict):
        y = value.get("year") or value.get("Year") or value.get("jaar")
        m = value.get("month") or value.get("Month") or value.get("maand")
        d = value.get("day") or value.get("Day") or value.get("dag")
        try:
            year = int(y) if y else 0
            month = int(m) if m else 0
            day = int(d) if d else 0
            if year > 0:
                date.set(
                    calendar=Date.CAL_GREGORIAN,
                    value=(day, month, year, False),
                )
                return date
        except (ValueError, TypeError):
            pass

    text = str(value).strip()
    if text.isdigit() and len(text) == 4:
        date.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, int(text), False))
        return date

    parsed = dateparser.parse(text)
    if not parsed.is_empty():
        return parsed

    return date


# ------------------------------------------------------------
#
# GenealogieOnlineInterface
#
# ------------------------------------------------------------
class GenealogieOnlineInterface:
    """Client for the Genealogie Online OAuth2 Data API."""

    BASE_URL = "https://api.genealogieonline.nl"
    OAUTH_AUTHORIZE_URL = "https://www.genealogieonline.nl/oauth/authorize"
    OAUTH_TOKEN_URL = "https://www.genealogieonline.nl/oauth/token"

    def __init__(
        self,
        access_token: str = "",
        base_url: str = BASE_URL,
        verify_ssl: bool | str | None = None,
    ) -> None:
        """Initialize the Genealogie Online API client."""
        self.base_url = base_url.rstrip("/")
        self.access_token = (
            access_token or os.environ.get("GENEALOGIEONLINE_ACCESS_TOKEN", "").strip()
        )
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-GenealogieOnline/1.0",
        }
        if self.access_token:
            self.headers["Authorization"] = f"Bearer {self.access_token}"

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

    def get_profile(self, timeout: int = 30) -> dict[str, Any] | None:
        """Retrieve the authenticated user's profile information."""
        import requests

        url = f"{self.base_url}/profile"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as err:
            LOG.warning("Failed to fetch Genealogie Online profile: %s", err)
        return None

    def get_publications(self, timeout: int = 30) -> list[dict[str, Any]]:
        """Retrieve publications belonging to the authenticated user."""
        import requests

        url = f"{self.base_url}/publications"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return data.get("publications", [])
        except Exception as err:
            LOG.warning("Failed to fetch publications: %s", err)
            search_failure("genealogieonline", err=err)
        return []

    def get_individuals(
        self, publication_id: str, limit: int = 100, timeout: int = 30
    ) -> list[dict[str, Any]]:
        """Fetch structured individual records for a given publication."""
        import requests

        url = f"{self.base_url}/publications/{publication_id}/individuals"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                params={"limit": limit},
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return data.get("individuals", [])
        except Exception as err:
            LOG.warning("Failed to fetch individuals for %s: %s", publication_id, err)
        return []

    def get_startingpoints(
        self, publication_id: str, timeout: int = 30
    ) -> list[dict[str, Any]]:
        """List key root ancestors / starting points in the publication."""
        import requests

        url = f"{self.base_url}/publications/{publication_id}/startingpoints"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return data.get("startingpoints", [])
        except Exception as err:
            LOG.warning(
                "Failed to fetch starting points for %s: %s", publication_id, err
            )
        return []

    def get_images(
        self, publication_id: str, timeout: int = 30
    ) -> list[dict[str, Any]]:
        """Retrieve attached photos, scans, and portrait metadata for a publication."""
        import requests

        url = f"{self.base_url}/publications/{publication_id}/images"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return data.get("images", [])
        except Exception as err:
            LOG.warning("Failed to fetch images for %s: %s", publication_id, err)
        return []

    def get_stories(
        self, publication_id: str, timeout: int = 30
    ) -> list[dict[str, Any]]:
        """Retrieve narrative biographical stories for a publication."""
        import requests

        url = f"{self.base_url}/publications/{publication_id}/stories"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return data.get("stories", [])
        except Exception as err:
            LOG.warning("Failed to fetch stories for %s: %s", publication_id, err)
        return []

    def get_gedcom(self, publication_id: str, timeout: int = 60) -> str:
        """Download raw GEDCOM file for a publication."""
        import requests

        url = f"{self.base_url}/publications/{publication_id}/gedcom"
        try:
            resp = requests.get(
                url,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                return resp.text
        except Exception as err:
            LOG.warning("Failed to fetch GEDCOM for %s: %s", publication_id, err)
        return ""


# ------------------------------------------------------------
#
# GenealogieOnlineGWizard
#
# ------------------------------------------------------------
class GenealogieOnlineGWizard(GedGWizard):
    """
    GWizard implementation for importing, syncing, and merging
    Genealogie Online publications into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the GenealogieOnlineGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for Genealogie Online."""
        pub_id = str(kwargs.get("publication_id", "")).strip()
        records_data = kwargs.get("records_data")
        gedcom_text = kwargs.get("gedcom_text")

        if not pub_id and records_data is None and gedcom_text is None:
            LOG.error("A publication ID or records data is required.")
            return False

        self.context["publication_id"] = pub_id
        self.context["publication_title"] = kwargs.get("publication_title", pub_id)
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        self.context["gedcom_text"] = gedcom_text
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load individuals from publication into transient in-memory database."""
        client = self.context.get("client")
        if client is None:
            client = GenealogieOnlineInterface()

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")
        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        else:
            pub_id = self.context.get("publication_id", "")
            if pub_id:
                records = client.get_individuals(pub_id)

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load Genealogie Online Records"), source_db) as trans:
            repo = Repository()
            repo.set_name(GENEALOGIEONLINE_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.WEBSITE))
            url = Url()
            url.set_path(GENEALOGIEONLINE_SITE_URL)
            url.set_description(GENEALOGIEONLINE_REPOSITORY_NAME)
            repo.add_url(url)
            repo_handle = source_db.add_repository(repo, trans)

            source = Source()
            pub_title = (
                self.context.get("publication_title") or "Genealogie Online Tree"
            )
            source.set_title(f"{GENEALOGIEONLINE_SOURCE_TITLE}: {pub_title}")
            source.set_author(_("Genealogie Online User Publication"))
            ref = RepoRef()
            ref.ref = repo_handle
            source.add_repo_reference(ref)
            source_handle = source_db.add_source(source, trans)

            for rec in records:
                person = Person()
                name_obj = Name()

                given = (
                    rec.get("given_name")
                    or rec.get("first_name")
                    or rec.get("voornaam")
                    or ""
                )
                surn = (
                    rec.get("surname")
                    or rec.get("last_name")
                    or rec.get("achternaam")
                    or ""
                )

                name_obj.set_first_name(str(given).strip())
                if surn:
                    s_obj = Surname()
                    s_obj.set_surname(str(surn).strip())
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Gender
                g_str = (
                    str(rec.get("gender") or rec.get("geslacht") or "").strip().lower()
                )
                if g_str in ("male", "m", "man"):
                    person.set_gender(Person.MALE)
                elif g_str in ("female", "f", "vrouw", "v"):
                    person.set_gender(Person.FEMALE)
                else:
                    person.set_gender(Person.UNKNOWN)

                # Events: Birth
                b_date = (
                    rec.get("birth_date")
                    or rec.get("geboortedatum")
                    or rec.get("birth_year")
                )
                b_place = rec.get("birth_place") or rec.get("geboorteplaats")
                if b_date or b_place:
                    b_evt = Event()
                    b_evt.set_type(EventType(EventType.BIRTH))
                    if b_date:
                        b_evt.set_date_object(genealogieonline_date_to_gramps(b_date))
                    if b_place:
                        pl = Place()
                        pname = PlaceName()
                        pname.set_value(str(b_place))
                        pl.set_name(pname)
                        p_h = source_db.add_place(pl, trans)
                        b_evt.set_place_handle(p_h)
                    ev_h = source_db.add_event(b_evt, trans)
                    er = EventRef()
                    er.ref = ev_h
                    person.add_event_ref(er)

                # Events: Death
                d_date = (
                    rec.get("death_date")
                    or rec.get("overlijdensdatum")
                    or rec.get("death_year")
                )
                d_place = rec.get("death_place") or rec.get("overlijdensplaats")
                if d_date or d_place:
                    d_evt = Event()
                    d_evt.set_type(EventType(EventType.DEATH))
                    if d_date:
                        d_evt.set_date_object(genealogieonline_date_to_gramps(d_date))
                    if d_place:
                        pl = Place()
                        pname = PlaceName()
                        pname.set_value(str(d_place))
                        pl.set_name(pname)
                        p_h = source_db.add_place(pl, trans)
                        d_evt.set_place_handle(p_h)
                    ev_h = source_db.add_event(d_evt, trans)
                    er = EventRef()
                    er.ref = ev_h
                    person.add_event_ref(er)

                # Citation
                ident = str(rec.get("id") or rec.get("identifier") or "")
                rec_url = str(rec.get("url") or "")
                if ident or rec_url:
                    citation = Citation()
                    citation.set_reference_handle(source_handle)
                    citation.set_page(ident or rec_url)
                    citation.set_date_object(Today())
                    c_handle = source_db.add_citation(citation, trans)
                    person.add_citation(c_handle)

                # Attributes & URL
                if ident:
                    attr = Attribute()
                    attr.set_type(AttributeType(GENEALOGIEONLINE_ID_ATTRIBUTE))
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if rec_url:
                    url_obj = Url()
                    url_obj.set_path(rec_url)
                    url_obj.set_description(_("Genealogie Online profile"))
                    person.add_url(url_obj)

                # Media
                images = rec.get("images") or []
                for img in images:
                    img_url = img if isinstance(img, str) else img.get("url", "")
                    if img_url:
                        media = Media()
                        media.set_path(img_url)
                        media.set_mime_type("image/jpeg")
                        media.set_description(str(rec.get("title") or _("Tree Photo")))
                        m_h = source_db.add_media(media, trans)
                        mref = MediaRef()
                        mref.ref = m_h
                        person.add_media_reference(mref)

                source_db.add_person(person, trans)
                persons_created.append(person)

        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply selected merge differences to target database."""
        return True
