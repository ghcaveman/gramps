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
Open Archives implementation of the GWizard import and merge framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import base64
import copy
import datetime
import hashlib
import json
import logging
import os
import re
from typing import Any
from urllib.parse import quote, urlparse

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
    PlaceRef,
    PlaceType,
    Attribute,
    AttributeType,
    Family,
    ChildRef,
    ChildRefType,
    Url,
    UrlType,
    Date,
    NameType,
)
from gramps.gen.lib.date import Today
from gramps.gen.const import GRAMPS_LOCALE as glocale
from .gwizard_filemerge_recordscan import search_failure
from .gwizardgedcom import GedGWizard
from .gwizardopenarchivesmatch import (
    event_kind,
    is_principal,
    parse_name_parts,
    record_key,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

OPENARCHIVES_REPOSITORY_NAME = "Open Archives"
OPENARCHIVES_SOURCE_TITLE = "Open Archives Genealogical Records"
OPENARCHIVES_ID_ATTRIBUTE = "Open Archives ID"

# The kinds of record a search can be limited to: Open Archives' names for
# them, which are Dutch whatever language is asked for, and ours.
SOURCE_TYPES = (
    ("BS Geboorte", _("Civil registration births")),
    ("BS Huwelijk", _("Civil registration marriages")),
    ("BS Overlijden", _("Civil registration deaths")),
    ("DTB Dopen", _("Church records baptisms")),
    ("DTB Trouwen", _("Church records marriages")),
    ("DTB Begraven", _("Church records burials")),
    ("Bevolkingsregister", _("Population registers")),
)
GENEALOGIE_ONLINE_SOURCE_TITLE = "Genealogie Online"

_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+$|^[0-9a-fA-F-]{36}$")


def is_openarchives_id(value: str) -> bool:
    """Check if a string matches an Open Archives record identifier."""
    val = (value or "").strip()
    return bool(_ID_REGEX.match(val))


def extract_openarchives_id(text: str) -> str | None:
    """Extract an Open Archives identifier from a string or URL."""
    val = (text or "").strip()
    if is_openarchives_id(val):
        return val
    # Match openarch URL pattern: openarchieven.nl/archive:identifier
    match = re.search(r"openarchieven\.nl/([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+)", val)
    if match:
        return match.group(1)
    return None


def get_openarchives_id(person: Person) -> str | None:
    """Return the person's Open Archives ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (OPENARCHIVES_ID_ATTRIBUTE, "OpenSearch ID", "OpenArch ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def openarchives_date_to_gramps(value: Any) -> Date:
    """Convert an Open Archives date value (dict, int, or string) to a Gramps Date."""
    date = Date()
    if not value:
        return date

    if isinstance(value, dict):
        year_val = value.get("year") or value.get("Year") or value.get("a2a_Year")
        month_val = value.get("month") or value.get("Month") or value.get("a2a_Month")
        day_val = value.get("day") or value.get("Day") or value.get("a2a_Day")
        try:
            year = int(year_val) if year_val else 0
            month = int(month_val) if month_val else 0
            day = int(day_val) if day_val else 0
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
        date.set(
            calendar=Date.CAL_GREGORIAN,
            value=(0, 0, int(text), False),
        )
        return date

    parsed = dateparser.parse(text)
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


def a2a_text(value: Any) -> str:
    """Return the text of an A2A value, which may be wrapped in objects."""
    while isinstance(value, (dict, list)):
        if not value:
            return ""
        value = value[0] if isinstance(value, list) else next(iter(value.values()))
    return str(value if value is not None else "").strip()


def a2a_list(value: Any) -> list[dict[str, Any]]:
    """Return an A2A value as a list: a single item is not in one."""
    items = value if isinstance(value, list) else [value]
    return [item for item in items if isinstance(item, dict)]


def records_from_a2a(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """
    Return one record per person on an A2A record (what Open Archives' "show"
    gives), in the form its search results have.

    :param key: The record's "archive:identifier".
    """
    event = next(iter(a2a_list(data.get("a2a_Event"))), {})
    raw_date = next(iter(a2a_list(event.get("a2a_EventDate"))), {})
    date = {
        part: a2a_text(raw_date.get(f"a2a_{part.capitalize()}"))
        for part in ("year", "month", "day")
    }
    place = next(iter(a2a_list(event.get("a2a_EventPlace"))), {})
    roles = {
        a2a_text(relation.get("a2a_PersonKeyRef") or relation.get("PersonKeyRef")): (
            a2a_text(relation.get("a2a_RelationType"))
        )
        for relation in a2a_list(data.get("a2a_RelationEP"))
    }
    records = []
    for person in a2a_list(data.get("a2a_Person")):
        name = next(iter(a2a_list(person.get("a2a_PersonName"))), {})
        surname = " ".join(
            part
            for part in (
                a2a_text(name.get("a2a_PersonNamePrefixLastName")),
                a2a_text(name.get("a2a_PersonNameLastName")),
            )
            if part
        )
        pid = a2a_text(person.get("pid"))
        records.append(
            {
                "pid": pid,
                "identifier": key,
                "first_name": a2a_text(name.get("a2a_PersonNameFirstName")),
                "surname": surname,
                "relationtype": roles.get(pid, ""),
                "eventtype": a2a_text(event.get("a2a_EventType")),
                "eventdate": date if date["year"] else None,
                "eventplace": a2a_text(place.get("a2a_Place")),
                "url": f"https://www.openarchieven.nl/{key}",
            }
        )
    return records


# ------------------------------------------------------------
#
# OpenArchivesInterface
#
#
# ------------------------------------------------------------
class OpenArchivesInterface:
    """Client for the Open Archives API."""

    DEFAULT_BASE_URL = "https://api.openarch.nl/1.0/records/search.json"
    DEFAULT_SHOW_URL = "https://api.openarch.nl/1.0/records/show.json"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
    ) -> None:
        """Initialize the Open Archives client."""
        self.base_url = base_url.strip() or self.DEFAULT_BASE_URL
        self.show_url = self.DEFAULT_SHOW_URL
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-OpenArchives/1.0",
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

    def search_person(
        self,
        given_name: str = "",
        surname: str = "",
        birth_year: int | None = None,
        death_year: int | None = None,
        partner_given: str = "",
        partner_surname: str = "",
        limit: int = 10,
        timeout: int = 30,
        archive: str = "",
        source_type: str = "",
    ) -> list[dict[str, Any]]:
        """
        Search for persons across the Open Archives repository. Raises the
        search_failure error when the site does not answer properly, so that
        a failed search is never taken for "nothing found".

        :param archive: The code of the only archive to search, such as "elo".
        :param source_type: The only kind of record to search, by its Dutch
            name (see SOURCE_TYPES).
        """
        name_parts = []
        if given_name:
            name_parts.append(given_name.strip())
        if surname:
            name_parts.append(surname.strip())

        if not name_parts:
            return []

        search_name = " ".join(name_parts)
        if partner_surname:
            search_name = f"{search_name} & {partner_surname}"

        params: dict[str, Any] = {
            "name": search_name,
            "number_show": max(1, min(limit, 100)),
            "lang": "en",
        }
        # Version 1.0 of the API calls this "archive"; it ignores the
        # "archive_code" of version 1.1 and searches every archive.
        if archive.strip():
            params["archive"] = archive.strip().lower()
        if source_type:
            params["sourcetype"] = source_type

        data = self._get_json(self.base_url, params, timeout)
        if isinstance(data, dict):
            data = (data.get("response") or {}).get("docs") or []
        return [doc for doc in data if isinstance(doc, dict)]

    def _get_json(self, url: str, params: dict[str, Any], timeout: int) -> Any:
        """Return a request's JSON answer, or raise a search_failure error."""
        import requests

        try:
            response = requests.get(
                url,
                params=params,
                headers=self.headers,
                timeout=timeout,
                verify=self.verify_ssl,
            )
        except Exception as err:
            LOG.warning("Open Archives request failed: %s", err)
            raise search_failure("Open Archives", err=err) from err
        if response.status_code != 200:
            LOG.warning("Open Archives request failed: HTTP %s", response.status_code)
            raise search_failure(
                "Open Archives", response.status_code, until=retry_until(response)
            )
        try:
            data = response.json()
        except ValueError as err:
            raise search_failure("Open Archives", err=err) from err
        if isinstance(data, dict) and data.get("error_description"):
            raise search_failure(
                "Open Archives", message=str(data["error_description"])
            )
        return data

    def get_record(self, key: str, timeout: int = 30) -> list[dict[str, Any]]:
        """
        Fetch a record by its "archive:identifier" key: one entry per person
        on it, in the form search results have. Raises when the key has no
        archive or the site does not answer properly.
        """
        archive, _sep, ident = key.partition(":")
        if not (archive and ident):
            raise search_failure(
                "Open Archives",
                message=_("%s does not say which archive the record is in.") % key,
            )
        params = {"archive": archive, "identifier": ident, "lang": "en"}
        data = self._get_json(self.show_url, params, timeout)
        return [
            record for item in a2a_list(data) for record in records_from_a2a(item, key)
        ]


# ------------------------------------------------------------
#
# OpenArchivesGWizard
#
# ------------------------------------------------------------
class OpenArchivesGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging Open Archives genealogical
    profiles and records into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the OpenArchivesGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the Open Archives query."""
        query = str(kwargs.get("query", "")).strip()
        records_data = kwargs.get("records_data")
        if not query and records_data is None:
            LOG.error("A search query or records data is required for Open Archives.")
            return False

        self.context["query"] = query
        self.context["given_name"] = str(kwargs.get("given_name", "")).strip()
        self.context["surname"] = str(kwargs.get("surname", "")).strip()
        self.context["birth_year"] = kwargs.get("birth_year")
        self.context["death_year"] = kwargs.get("death_year")
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load records from Open Archives into an in-memory database."""
        client = self.context.get("client")
        if client is None:
            client = OpenArchivesInterface()

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")
        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        else:
            query = self.context.get("query", "")
            given = self.context.get("given_name", "")
            surname = self.context.get("surname", "")
            if not given and not surname and query:
                parts = query.split()
                if len(parts) > 1:
                    given = parts[0]
                    surname = " ".join(parts[1:])
                else:
                    surname = query

            records = client.search_person(
                given_name=given,
                surname=surname,
                birth_year=self.context.get("birth_year"),
                death_year=self.context.get("death_year"),
                limit=10,
            )

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load Open Archives Records"), source_db) as trans:
            # 1. Shared repository and source
            repo = Repository()
            repo.set_name(OPENARCHIVES_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            repo_handle = source_db.add_repository(repo, trans)

            source = Source()
            source.set_title(OPENARCHIVES_SOURCE_TITLE)
            source.set_author(_("Open Archives"))
            ref = RepoRef()
            ref.ref = repo_handle
            source.add_repo_reference(ref)
            source_handle = source_db.add_source(source, trans)

            for rec in records:
                person = Person()
                name_obj = Name()

                person_name = rec.get("personname") or rec.get("name") or ""
                given = rec.get("first_name") or rec.get("given") or ""
                surn = rec.get("surname") or rec.get("family") or ""

                if not given and not surn and person_name:
                    given, surn = parse_name_parts(str(person_name))

                name_obj.set_first_name(str(given).strip())
                if surn:
                    s_obj = Surname()
                    s_obj.set_surname(str(surn).strip())
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Events
                event_date_val = rec.get("eventdate") or rec.get("birth_date")
                event_place_val = rec.get("eventplace") or rec.get("birth_place")

                event = Event()
                kind = event_kind(rec)
                event_type = {
                    "birth": EventType.BIRTH,
                    "death": EventType.DEATH,
                    "marriage": EventType.MARRIAGE,
                    "baptism": EventType.BAPTISM,
                    "burial": EventType.BURIAL,
                }.get(kind, EventType.CUSTOM)
                if not is_principal(rec):
                    # A father on a birth record was not born that day.
                    event_type = EventType.CUSTOM
                event.set_type(EventType(event_type))
                if event_type == EventType.CUSTOM:
                    event.set_type(EventType((event_type, _("Archive record"))))
                    event.set_description(
                        " - ".join(
                            str(rec[part])
                            for part in ("eventtype", "relationtype")
                            if rec.get(part)
                        )
                    )

                if event_date_val:
                    event.set_date_object(openarchives_date_to_gramps(event_date_val))

                if event_place_val:
                    place_str = ""
                    if isinstance(event_place_val, list):
                        place_str = ", ".join(str(p) for p in event_place_val if p)
                    else:
                        place_str = str(event_place_val)
                    if place_str:
                        pl = Place()
                        pname = PlaceName()
                        pname.set_value(place_str)
                        pl.set_name(pname)
                        pl_handle = source_db.add_place(pl, trans)
                        event.set_place_handle(pl_handle)

                ev_handle = source_db.add_event(event, trans)
                eref = EventRef()
                eref.ref = ev_handle
                person.add_event_ref(eref)

                # Citation
                ident = record_key(rec)
                rec_url = str(rec.get("url") or "")
                if ident or rec_url:
                    citation = Citation()
                    citation.set_reference_handle(source_handle)
                    citation.set_page(ident or rec_url)
                    citation.set_date_object(Today())
                    c_handle = source_db.add_citation(citation, trans)
                    person.add_citation(c_handle)

                # Attribute
                if ident:
                    attr = Attribute()
                    attr.set_type(AttributeType(OPENARCHIVES_ID_ATTRIBUTE))
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if rec_url:
                    url_obj = Url()
                    url_obj.set_path(rec_url)
                    url_obj.set_description(_("Open Archives record"))
                    person.add_url(url_obj)

                source_db.add_person(person, trans)
                persons_created.append(person)

        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply the resolutions, with the record's ID when its row is chosen."""
        return self.apply_with_id("osid", OPENARCHIVES_ID_ATTRIBUTE, **kwargs)
