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
import datetime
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
from .gwizard_filemerge_recordscan import RecordSourceSignedOut, search_failure
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

GENEALOGIEONLINE_REPOSITORY_NAME = "Genealogie Online (Coret Genealogie)"
GENEALOGIEONLINE_SOURCE_TITLE = "Genealogie Online Publication"
GENEALOGIEONLINE_ID_ATTRIBUTE = "Genealogie Online ID"
GENEALOGIEONLINE_SITE_URL = "https://www.genealogieonline.nl"

TOKEN_VARIABLE = "GENEALOGIEONLINE_ACCESS_TOKEN"

# A person's page: "https://www.genealogieonline.nl/en/<tree>/I001640.php".
_PERSON_URL_RE = re.compile(
    r"genealogieonline\.nl/(?:[a-z]{2}/)?([a-zA-Z0-9_-]+)/([a-zA-Z_]*\d+)\.php",
    re.IGNORECASE,
)
_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]+/[a-zA-Z_]*\d+$")
# "Cornelia /Brizee/": the surname is between the slashes.
_GEDCOM_NAME_RE = re.compile(r"^([^/]*)/([^/]*)/?(.*)$")


def is_genealogieonline_id(value: str) -> bool:
    """Check if a string is a "<tree>/<person>" identifier."""
    return bool(_ID_REGEX.match((value or "").strip()))


def extract_genealogieonline_id(text: str) -> str | None:
    """Return the "<tree>/<person>" identifier in a URL or text, if any."""
    val = (text or "").strip()
    if is_genealogieonline_id(val):
        return val
    match = _PERSON_URL_RE.search(val)
    return f"{match.group(1)}/{match.group(2)}" if match else None


def split_gedcom_name(name: str) -> tuple[str, str, str]:
    """Return the (given names, surname, suffix) of a GEDCOM-style name."""
    text = " ".join((name or "").split())
    match = _GEDCOM_NAME_RE.match(text)
    if not match:
        return text, "", ""
    given, surname, suffix = match.groups()
    return given.strip(), surname.strip(), suffix.strip()


def record_from_individual(
    individual: dict[str, Any], publication: dict[str, Any]
) -> dict[str, Any]:
    """
    Return the API's description of a person in the form used here, with the
    name in parts and an ID that names the tree: "I001640" alone is a person
    in every tree.
    """
    given, surname, suffix = split_gedcom_name(str(individual.get("gedcom_name") or ""))
    url = str(individual.get("url") or "")
    person_id = str(individual.get("id") or "")
    return {
        "id": extract_genealogieonline_id(url)
        or f"{publication.get('id') or ''}/{person_id}",
        "given_name": given,
        "surname": surname,
        "suffix": suffix,
        "birth_date": str(individual.get("birth_date") or ""),
        "birth_place": str(individual.get("birth_place") or ""),
        "death_date": str(individual.get("death_date") or ""),
        "death_place": str(individual.get("death_place") or ""),
        "url": url,
        "publication": str(publication.get("title") or ""),
    }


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

    # Dates come as in a GEDCOM file ("ABT 1789", "09 APR 1843"), in English
    # whatever language Gramps runs in.
    from gramps.plugins.lib.libgedcom import GedcomDateParser

    parsed = GedcomDateParser().parse(text)
    if not parsed.is_empty():
        return parsed

    return date


def retry_until(response: Any) -> datetime.datetime | None:
    """Return when the site's Retry-After header (in seconds) says to ask again."""
    text = str(response.headers.get("Retry-After") or "").strip()
    if not text.isdigit():
        return None
    now = datetime.datetime.now(datetime.timezone.utc)
    return now + datetime.timedelta(seconds=int(text))


# ------------------------------------------------------------
#
# GenealogieOnlineInterface
#
# ------------------------------------------------------------
class GenealogieOnlineInterface:
    """
    Client for the Genealogie Online OAuth2 Data API
    (https://api.genealogieonline.nl).

    The API gives access to the family trees published by the user the access
    token belongs to. It does not search other people's trees.
    """

    BASE_URL = "https://api.genealogieonline.nl/v1"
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
        self.access_token = access_token or os.environ.get(TOKEN_VARIABLE, "").strip()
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

    def _get(self, path: str, params: dict[str, Any], timeout: int) -> Any:
        """
        Return the JSON answer to a request. Raises when the site does not
        answer properly, so that a failure is never taken for "nothing found".
        """
        import requests

        if not self.access_token:
            raise RecordSourceSignedOut(
                _("Set %s to a Genealogie Online access token and restart Gramps.")
                % TOKEN_VARIABLE
            )
        try:
            response = requests.get(
                f"{self.base_url}{path}",
                headers=self.headers,
                params=params,
                timeout=timeout,
                verify=self.verify_ssl,
            )
        except Exception as err:
            LOG.warning("Genealogie Online request failed: %s", err)
            raise search_failure("Genealogie Online", err=err) from err
        if response.status_code in (401, 403):
            raise RecordSourceSignedOut(
                _(
                    "Genealogie Online refused the access token. Tokens expire "
                    "after an hour: set %s to a new one and restart Gramps."
                )
                % TOKEN_VARIABLE
            )
        if response.status_code != 200:
            LOG.warning(
                "Genealogie Online request failed: HTTP %s", response.status_code
            )
            raise search_failure(
                "Genealogie Online", response.status_code, until=retry_until(response)
            )
        try:
            return response.json()
        except ValueError as err:
            raise search_failure("Genealogie Online", err=err) from err

    def _get_list(
        self,
        path: str,
        key: str,
        params: dict[str, Any] | None = None,
        limit: int = 0,
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """Return the items of a paged list, from every page up to ``limit``."""
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            data = self._get(path, {**(params or {}), "page": page}, timeout)
            # The specification calls the answer an array of page objects.
            pages = data if isinstance(data, list) else [data]
            found = [
                item
                for part in pages
                if isinstance(part, dict)
                for item in part.get(key) or []
                if isinstance(item, dict)
            ]
            items.extend(found)
            total = max(
                (
                    int(part.get("total_pages") or 1)
                    for part in pages
                    if isinstance(part, dict)
                ),
                default=1,
            )
            if not found or page >= total or (limit and len(items) >= limit):
                return items[:limit] if limit else items
            page += 1

    def get_publications(self, timeout: int = 30) -> list[dict[str, Any]]:
        """Return the family trees the user has published."""
        return self._get_list("/publications", "publications", timeout=timeout)

    def get_individuals(
        self,
        publication: dict[str, Any],
        name: str = "",
        limit: int = 0,
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Return the people of a publication whose name has ``name`` in it, in
        the form record_from_individual gives.
        """
        params = {"gedcom_name": name} if name else {}
        found = self._get_list(
            f"/publications/{publication.get('id')}/individuals",
            "individuals",
            params,
            limit,
            timeout,
        )
        return [record_from_individual(item, publication) for item in found]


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
        records_data = kwargs.get("records_data")
        if records_data is None:
            LOG.error("Records data is required.")
            return False

        self.context["publication_title"] = kwargs.get("publication_title", "")
        self.context["records_data"] = records_data
        self.context["given_name"] = str(kwargs.get("given_name", "")).strip()
        self.context["surname"] = str(kwargs.get("surname", "")).strip()
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load individuals from publication into transient in-memory database."""
        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")
        if isinstance(preloaded, list):
            records = preloaded
        elif isinstance(preloaded, dict):
            records = [preloaded]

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
            pub_title = self.context.get("publication_title")
            source.set_title(
                f"{GENEALOGIEONLINE_SOURCE_TITLE}: {pub_title}"
                if pub_title
                else GENEALOGIEONLINE_SOURCE_TITLE
            )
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

                if not given and not surn:
                    given = self.context.get("given_name", "")
                    surn = self.context.get("surname", "")

                name_obj.set_first_name(str(given).strip())
                name_obj.set_suffix(str(rec.get("suffix") or ""))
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
        """Apply the resolutions, with the record's ID when its row is chosen."""
        return self.apply_with_id("goid", GENEALOGIEONLINE_ID_ATTRIBUTE, **kwargs)
