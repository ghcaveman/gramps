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
Wikidata implementation of the GWizard import and merge framework.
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
from urllib.parse import quote, urlparse

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    ChildRef,
    Citation,
    Date,
    Event,
    EventRef,
    EventType,
    Family,
    Media,
    MediaRef,
    Name,
    NameType,
    Person,
    Place,
    PlaceName,
    RepoRef,
    Repository,
    RepositoryType,
    Source,
    SourceMediaType,
    Surname,
    Url,
    UrlType,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import (
    CitationHandle,
    PersonHandle,
    PlaceHandle,
    SourceHandle,
)
from gramps.gen.utils.file import media_path
from .gwizard_filemerge_media import base_path_configured
from .gwizard_filemerge_recordscan import search_failure
from .gwizardgedcom import GedGWizard
from .gwizardwikidatanorm import (
    extract_wikidata_qid,
    is_wikidata_qid,
    wikidata_url,
)

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

WIKIDATA_REPOSITORY_NAME = "Wikidata"
WIKIDATA_SOURCE_TITLE = "Wikidata"
WIKIDATA_SOURCE_AUTHOR = "Wikidata contributors"
WIKIDATA_SITE_URL = "https://www.wikidata.org"
WIKIDATA_ID_ATTRIBUTE = "Wikidata ID"
WIKIDATA_MEDIA_FOLDER = "Wikidata"

# The values of "sex or gender" (P21) that Gramps has a gender for.
GENDER_ITEMS: dict[str, int] = {"Q6581097": Person.MALE, "Q6581072": Person.FEMALE}

EXTERNAL_ID_PROPERTIES: dict[str, tuple[str, str]] = {
    "P2949": ("WikiTree ID", "https://www.wikitree.com/wiki/%s"),
    "P2889": (
        "FamilySearch ID",
        "https://www.familysearch.org/tree/person/details/%s",
    ),
    "P535": ("Find a Grave ID", "https://www.findagrave.com/memorial/%s"),
    "P10887": ("BillionGraves ID", "https://billiongraves.com/grave/%s"),
    "P214": ("VIAF ID", "https://viaf.org/viaf/%s"),
    "P244": ("LOC ID", "https://id.loc.gov/authorities/names/%s"),
    "P227": ("GND ID", "https://d-nb.info/gnd/%s"),
    "P2600": ("Geni ID", "https://www.geni.com/people/%s"),
}


# ------------------------------------------------------------
#
# Identifier and URL helpers
#
# ------------------------------------------------------------
def get_wikidata_id(gr_obj: Any) -> str:
    """
    Return the Wikidata QID stored on a Gramps object, or empty string.

    :returns: Bare QID (e.g. 'Q23') or empty string.
    """
    if not gr_obj:
        return ""

    try:
        attrs = (
            gr_obj.get_attribute_list()
            if hasattr(gr_obj, "get_attribute_list")
            else getattr(gr_obj, "attribute_list", []) or []
        )
    except Exception:
        attrs = []

    for attr in attrs or []:
        try:
            attr_type = str(attr.get_type() or "").lower()
            val = str(attr.get_value() or "").strip()
            if "wikidata" in attr_type or attr_type == "_qid":
                qid = extract_wikidata_qid(val)
                if qid:
                    return qid
                if val and is_wikidata_qid(val):
                    return val.upper()
        except Exception:
            continue

    try:
        urls = (
            gr_obj.get_url_list()
            if hasattr(gr_obj, "get_url_list")
            else getattr(gr_obj, "urls", []) or []
        )
    except Exception:
        urls = []

    for url in urls or []:
        try:
            path = (
                url.get_path() if hasattr(url, "get_path") else getattr(url, "path", "")
            )
            qid = extract_wikidata_qid(path)
            if qid:
                return qid
        except Exception:
            continue

    return ""


def store_wikidata_id(person: Any, qid: str) -> bool:
    """
    Record a Wikidata QID on a person as an attribute and canonical URL.

    :param qid: Wikidata QID (e.g. 'Q23').
    """
    clean_qid = extract_wikidata_qid(qid)
    if not clean_qid:
        return False

    changed = False
    has_attr = False
    for attr in person.get_attribute_list():
        if str(attr.get_type()) == WIKIDATA_ID_ATTRIBUTE:
            has_attr = True
            if attr.get_value().strip() != clean_qid:
                attr.set_value(clean_qid)
                changed = True
            break

    if not has_attr:
        attr = Attribute()
        attr.set_type(AttributeType((AttributeType.CUSTOM, WIKIDATA_ID_ATTRIBUTE)))
        attr.set_value(clean_qid)
        person.add_attribute(attr)
        changed = True

    canonical = wikidata_url(clean_qid)
    has_url = any(
        (url.get_path() or "").strip() == canonical for url in person.get_url_list()
    )
    if not has_url:
        url_obj = Url()
        url_obj.set_path(canonical)
        url_obj.set_type(UrlType.WEB_HOME)
        url_obj.set_description(_("Wikidata entity"))
        person.add_url(url_obj)
        changed = True

    return changed


def commons_image_url(filename: str, width: int | None = None) -> str:
    """
    Return the Wikimedia Commons URL for a filename.
    """
    clean_name = (filename or "").strip().replace(" ", "_")
    if not clean_name:
        return ""
    encoded = quote(clean_name, safe=":/_.~-")
    url = f"https://commons.wikimedia.org/wiki/Special:FilePath/{encoded}"
    if width and width > 0:
        url += f"?width={width}"
    return url


def raise_error_reply(data: Any) -> None:
    """
    Raise when a Wikidata reply is an error message, which is sent with
    HTTP 200 all the same.
    """
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return
    code = str(error.get("code") or "")
    if code in ("ratelimited", "maxlag"):
        raise search_failure("Wikidata", 429)
    raise search_failure("Wikidata", message=str(error.get("info") or code))


def is_wikidata_url(url: str) -> bool:
    """
    Return True if url is a Wikidata entity or Wikimedia Commons address.
    """
    text = (url or "").strip().lower()
    return "wikidata.org" in text or "wikimedia.org" in text


def entity_image_data(entity: dict[str, Any]) -> dict[str, Any]:
    """
    Return image data dictionary for Multi-Archive Citation Scan.

    :returns: Dict with image presence and URL.
    """
    if not isinstance(entity, dict):
        return {}
    claims = entity.get("claims") or {}
    for prop in ("P18", "P1442"):
        for claim in claims.get(prop) or []:
            val = (claim.get("mainsnak") or {}).get("datavalue", {}).get("value")
            if isinstance(val, str) and val.strip():
                url = commons_image_url(val.strip())
                return {"image": True, "image_url": url, "download": "file"}
    return {"image": False}


# ------------------------------------------------------------
#
# Date conversion
#
# ------------------------------------------------------------
def wikidata_date_to_gramps(time_val: Any) -> Date:
    """
    Convert a Wikidata time datavalue or ISO string to a Gramps Date object.

    :param time_val: Dict from datavalue['value'] or time string.
    """
    date = Date()
    time_str = ""
    precision = 11

    if isinstance(time_val, dict):
        time_str = str(time_val.get("time") or "").strip()
        precision = int(time_val.get("precision") or 11)
    elif isinstance(time_val, str):
        time_str = time_val.strip()

    if not time_str:
        return date

    m = re.match(r"^([+-]?)(\d+)-(\d{2})-(\d{2})", time_str)
    if not m:
        return date

    sign, yr_str, mo_str, day_str = m.groups()
    year = int(yr_str)
    if sign == "-":
        year = -year
    month = int(mo_str)
    day = int(day_str)

    modifier = Date.MOD_NONE

    if precision == 8:
        modifier = Date.MOD_ABOUT
        day = 0
        month = 0
    elif precision == 9:
        day = 0
        month = 0
    elif precision == 10:
        day = 0

    date.set(
        quality=Date.QUAL_NONE,
        modifier=modifier,
        calendar=Date.CAL_GREGORIAN,
        value=(day, month, year, False),
    )
    return date


def claim_values(entity: dict[str, Any], prop: str) -> list[Any]:
    """
    Return the value of each claim an entity makes for a property, in order.

    A claim without a value (Wikidata's "unknown value" and "no value")
    gives None.
    """
    claims = entity.get("claims") or {}
    return [
        ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        for claim in claims.get(prop) or []
    ]


def first_value(entity: dict[str, Any], prop: str) -> Any:
    """Return the value of an entity's first claim for a property, or None."""
    return next(iter(claim_values(entity, prop)), None)


def item_id(value: Any) -> str:
    """Return the QID in a claim value that names another item, or ''."""
    return str(value.get("id") or "").upper() if isinstance(value, dict) else ""


def entity_qid(entity: dict[str, Any]) -> str:
    """Return an entity's own QID, or ''."""
    return str(entity.get("id") or "").upper()


def name_from_text(text: str, name_type: int) -> Name:
    """Return a Name whose first word is the given name and the rest the surname."""
    name = Name()
    name.set_type(NameType(name_type))
    words = text.split()
    if words:
        name.set_first_name(words[0])
    if len(words) > 1:
        surname = Surname()
        surname.set_surname(" ".join(words[1:]))
        name.add_surname(surname)
    return name


def other_names(entity: dict[str, Any]) -> list[str]:
    """Return an entity's names in its own language, then its English aliases."""
    names = [
        str((value.get("text") if isinstance(value, dict) else value) or "")
        for value in claim_values(entity, "P1559")
    ]
    aliases = entity.get("aliases") or {}
    if isinstance(aliases, dict):
        names.extend(
            str(alias.get("value") or "")
            for alias in aliases.get("en", [])
            if isinstance(alias, dict)
        )
    elif isinstance(aliases, list):
        names.extend(str(alias or "") for alias in aliases)
    return [name for name in names if name.strip()]


# ------------------------------------------------------------
#
# WikidataInterface
#
# ------------------------------------------------------------
class WikidataInterface:
    """
    API client for searching and retrieving entities from Wikidata.
    """

    DEFAULT_BASE_URL = "https://www.wikidata.org/w/api.php"
    USER_AGENT = "Gramps-GWizard-Wikidata/1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
    ) -> None:
        """
        Initialize the Wikidata API client.

        :param verify_ssl: SSL certificate verification flag or bundle path.
        """
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "Accept": "application/json",
            "User-Agent": self.USER_AGENT,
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
                self.verify_ssl = True

    def search_entities(
        self,
        search: str,
        language: str = "en",
        limit: int = 20,
        timeout: int = 30,
        raise_errors: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Search Wikidata items by keyword using action=wbsearchentities.

        :param timeout: Request timeout in seconds.
        """
        import requests

        clean_search = (search or "").strip()
        if not clean_search:
            return []

        params: dict[str, str | int] = {
            "action": "wbsearchentities",
            "search": clean_search,
            "language": language,
            "type": "item",
            "limit": limit,
            "format": "json",
        }
        try:
            resp = requests.get(
                self.base_url,
                headers=self.headers,
                params=params,
                verify=self.verify_ssl,
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                if raise_errors:
                    raise_error_reply(data)
                return data.get("search", [])
            if raise_errors:
                raise search_failure("Wikidata", resp.status_code)
        except Exception as exc:
            LOG.warning("Wikidata search failed for %r: %s", search, exc)
            if raise_errors:
                raise
        return []

    def search_full_entities(
        self,
        search: str,
        limit: int = 20,
        raise_errors: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Search Wikidata items by keyword and fetch each one's full record.

        The search itself only returns a name and a description; the full
        record adds what a match is scored on (birth and death dates, sex)
        and the portrait image. A result whose full record could not be
        fetched is returned as the search gave it.

        :returns: List of entities, in search order.
        """
        found = [
            item
            for item in self.search_entities(
                search, limit=limit, raise_errors=raise_errors
            )
            if isinstance(item, dict) and item.get("id")
        ]
        if not found:
            return []
        full = self.get_entities(
            [str(item["id"]) for item in found], raise_errors=raise_errors
        )
        # The search result's own label and description stay underneath, for
        # entities with no English ones.
        return [{**item, **full.get(str(item["id"]).upper(), {})} for item in found]

    def get_entities(
        self,
        ids: list[str] | str,
        props: str = "info|claims|labels|descriptions|aliases",
        languages: str = "en",
        timeout: int = 30,
        raise_errors: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """
        Retrieve full entity data for one or more Q-identifiers.

        :param ids: List of QIDs or pipe-separated string.
        :param timeout: Timeout in seconds.
        :returns: Dict mapping QID to entity data dictionary.
        """
        import requests

        id_list = (
            [qid.strip().upper() for qid in ids if qid and qid.strip()]
            if isinstance(ids, list)
            else [q.strip().upper() for q in ids.split("|") if q.strip()]
        )
        if not id_list:
            return {}

        results: dict[str, dict[str, Any]] = {}
        batch_size = 50
        for i in range(0, len(id_list), batch_size):
            chunk = id_list[i : i + batch_size]
            params: dict[str, str | int] = {
                "action": "wbgetentities",
                "ids": "|".join(chunk),
                "props": props,
                "languages": languages,
                "format": "json",
            }
            try:
                resp = requests.get(
                    self.base_url,
                    headers=self.headers,
                    params=params,
                    verify=self.verify_ssl,
                    timeout=timeout,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if raise_errors:
                        raise_error_reply(data)
                    entities = data.get("entities") or {}
                    for qid, edata in entities.items():
                        if isinstance(edata, dict) and "missing" not in edata:
                            results[qid.upper()] = edata
                elif raise_errors:
                    raise search_failure("Wikidata", resp.status_code)
            except Exception as exc:
                LOG.warning("Wikidata get_entities failed: %s", exc)
                if raise_errors:
                    raise

        return results

    def get_entity(
        self,
        qid: str,
        timeout: int = 30,
        raise_errors: bool = False,
    ) -> dict[str, Any] | None:
        """
        Retrieve a single entity by QID.

        :param timeout: Request timeout in seconds.
        """
        clean_qid = extract_wikidata_qid(qid) or qid.strip().upper()
        if not is_wikidata_qid(clean_qid):
            return None
        res = self.get_entities(clean_qid, timeout=timeout, raise_errors=raise_errors)
        return res.get(clean_qid)

    def download_image(
        self,
        url_or_filename: str,
        dest_path: str,
        timeout: int = 30,
    ) -> bool:
        """
        Download a media image into a destination file path.

        :param url_or_filename: Direct image URL or Wikimedia Commons filename.
        :param timeout: Timeout in seconds.
        """
        import requests

        source = (url_or_filename or "").strip()
        if not source:
            return False

        url = (
            source
            if source.startswith("http://") or source.startswith("https://")
            else commons_image_url(source)
        )

        try:
            os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
            resp = requests.get(
                url,
                headers=self.headers,
                verify=self.verify_ssl,
                timeout=timeout,
                stream=True,
            )
            if resp.status_code == 200:
                with open(dest_path, "wb") as f_out:
                    for chunk in resp.iter_content(chunk_size=65536):
                        f_out.write(chunk)
                return True
        except Exception as exc:
            LOG.warning("Failed to download Wikidata image from %s: %s", url, exc)
        return False


# ------------------------------------------------------------
#
# WikidataImporter
#
# ------------------------------------------------------------
class WikidataImporter:
    """Adds Wikidata entities to a database as people, events and families."""

    def __init__(
        self, db: DbWriteBase, trans: DbTxn, places: dict[str, dict[str, Any]]
    ) -> None:
        """
        Prepare to add entities to a database.

        :param places: The entities of the places the people's claims name, by
            QID. A place that is not among them is named by its QID.
        """
        self.db = db
        self.trans = trans
        self.places = places
        self.place_handles: dict[str, PlaceHandle] = {}
        self.person_handles: dict[str, PersonHandle] = {}

    def add_entities(self, entities: list[dict[str, Any]]) -> None:
        """Add every entity as a person, then the families that link them."""
        source_handle = self._add_source()
        for entity in entities:
            if entity_qid(entity):
                self._add_person(entity, source_handle)
        for entity in entities:
            self._link_spouses(entity)
        for entity in entities:
            self._link_parents(entity)

    def _add_source(self) -> SourceHandle:
        """Add the Wikidata repository and source; return the source's handle."""
        repository = Repository()
        repository.set_name(WIKIDATA_REPOSITORY_NAME)
        repository.set_type(RepositoryType.WEBSITE)
        url = Url()
        url.set_path(WIKIDATA_SITE_URL)
        url.set_type(UrlType.WEB_HOME)
        url.set_description(WIKIDATA_REPOSITORY_NAME)
        repository.add_url(url)
        repository_ref = RepoRef()
        repository_ref.set_reference_handle(
            self.db.add_repository(repository, self.trans)
        )
        repository_ref.set_media_type(SourceMediaType.ELECTRONIC)

        source = Source()
        source.set_title(WIKIDATA_SOURCE_TITLE)
        source.set_author(WIKIDATA_SOURCE_AUTHOR)
        source.set_publication_info(WIKIDATA_SITE_URL)
        source.add_repo_reference(repository_ref)
        return self.db.add_source(source, self.trans)

    def _add_person(self, entity: dict[str, Any], source_handle: SourceHandle) -> None:
        """Add an entity as a person, with its citation, events and images."""
        qid = entity_qid(entity)
        labels = entity.get("labels") or {}
        label = str(
            labels.get("en", {}).get("value") or entity.get("label") or qid
        ).strip()

        citation = Citation()
        citation.set_reference_handle(source_handle)
        citation.set_page(qid)
        citation.set_date_object(Today())
        citation_handle = self.db.add_citation(citation, self.trans)

        person = Person()
        person.add_citation(citation_handle)
        person.set_primary_name(name_from_text(label, NameType.BIRTH))
        for text in other_names(entity):
            if text != label:
                person.add_alternate_name(name_from_text(text, NameType.AKA))
        self._set_gender(person, entity)
        burial = self._add_life_events(person, entity, citation_handle)
        store_wikidata_id(person, qid)
        self._add_external_ids(person, entity)
        self._add_images(person, entity, label, burial)
        self.person_handles[qid] = self.db.add_person(person, self.trans)

    @staticmethod
    def _set_gender(person: Person, entity: dict[str, Any]) -> None:
        """Set the gender from the first claim that is male or female."""
        for value in claim_values(entity, "P21"):
            gender = GENDER_ITEMS.get(item_id(value))
            if gender is not None:
                person.set_gender(gender)
                return

    def _add_life_events(
        self, person: Person, entity: dict[str, Any], citation_handle: CitationHandle
    ) -> Event | None:
        """Add the birth, death and burial; return the burial, if there is one."""
        birth = self._add_event(
            EventType.BIRTH,
            wikidata_date_to_gramps(first_value(entity, "P569")),
            item_id(first_value(entity, "P19")),
            citation_handle,
        )
        if birth:
            person.set_birth_ref(self._event_ref(birth))
        death = self._add_event(
            EventType.DEATH,
            wikidata_date_to_gramps(first_value(entity, "P570")),
            item_id(first_value(entity, "P20")),
            citation_handle,
        )
        if death:
            person.set_death_ref(self._event_ref(death))
        burial = self._add_event(
            EventType.BURIAL,
            Date(),
            item_id(first_value(entity, "P119")),
            citation_handle,
        )
        if burial:
            person.add_event_ref(self._event_ref(burial))
        return burial

    def _add_event(
        self,
        event_type: int,
        date: Date,
        place_qid: str = "",
        citation_handle: CitationHandle | None = None,
    ) -> Event | None:
        """Add an event, or return None when it has neither a date nor a place."""
        if date.is_empty() and not place_qid:
            return None
        event = Event()
        event.set_type(EventType(event_type))
        if not date.is_empty():
            event.set_date_object(date)
        if place_qid:
            event.set_place_handle(self._place_handle(place_qid))
        if citation_handle:
            event.add_citation(citation_handle)
        self.db.add_event(event, self.trans)
        return event

    @staticmethod
    def _event_ref(event: Event) -> EventRef:
        """Return a reference to an event."""
        event_ref = EventRef()
        event_ref.ref = event.get_handle()
        return event_ref

    def _place_handle(self, qid: str) -> PlaceHandle:
        """Return the handle of a place, adding the place when it is new."""
        if qid in self.place_handles:
            return self.place_handles[qid]
        entity = self.places.get(qid) or {}
        labels = entity.get("labels") or {}
        title = str(labels.get("en", {}).get("value") or qid)
        name = PlaceName()
        name.set_value(title)
        place = Place()
        place.set_name(name)
        place.set_title(title)
        coordinates = first_value(entity, "P625") or {}
        latitude = coordinates.get("latitude")
        longitude = coordinates.get("longitude")
        if latitude is not None and longitude is not None:
            place.set_latitude(str(latitude))
            place.set_longitude(str(longitude))
        self.place_handles[qid] = self.db.add_place(place, self.trans)
        return self.place_handles[qid]

    @staticmethod
    def _add_external_ids(person: Person, entity: dict[str, Any]) -> None:
        """Add the person's IDs on other sites, each with its web address."""
        for prop, (title, address) in EXTERNAL_ID_PROPERTIES.items():
            for value in claim_values(entity, prop):
                text = str(value or "").strip()
                if not text:
                    continue
                attribute = Attribute()
                attribute.set_type(AttributeType((AttributeType.CUSTOM, title)))
                attribute.set_value(text)
                person.add_attribute(attribute)
                url = Url()
                url.set_path(address % text)
                url.set_type(UrlType.WEB_HOME)
                url.set_description(title)
                person.add_url(url)

    def _add_images(
        self, person: Person, entity: dict[str, Any], label: str, burial: Event | None
    ) -> None:
        """Add the portrait, and the grave's image to the person and the burial."""
        portrait = str(first_value(entity, "P18") or "").strip()
        if portrait:
            person.add_media_reference(
                self._add_media(portrait, f"{label} - Wikimedia Commons")
            )
        grave = str(first_value(entity, "P1442") or "").strip()
        if grave:
            media_ref = self._add_media(grave, f"{label} - Grave / Monument")
            person.add_media_reference(media_ref)
            if burial:
                burial.add_media_reference(MediaRef(media_ref))
                self.db.commit_event(burial, self.trans)

    def _add_media(self, filename: str, description: str) -> MediaRef:
        """Add a Wikimedia Commons image; return a reference to it."""
        media = Media()
        media.set_path(commons_image_url(filename))
        media.set_description(description)
        media_ref = MediaRef()
        media_ref.ref = self.db.add_media(media, self.trans)
        return media_ref

    def _family(
        self, father_handle: PersonHandle | None, mother_handle: PersonHandle | None
    ) -> Family:
        """Return the family with exactly these parents, adding it when it is new."""
        for family in self.db.iter_families():
            if (family.get_father_handle() or None) == father_handle and (
                family.get_mother_handle() or None
            ) == mother_handle:
                return family

        family = Family()
        if father_handle:
            family.set_father_handle(father_handle)
        if mother_handle:
            family.set_mother_handle(mother_handle)
        family_handle = self.db.add_family(family, self.trans)
        for handle in (father_handle, mother_handle):
            if handle:
                parent = self.db.get_person_from_handle(handle)
                parent.add_family_handle(family_handle)
                self.db.commit_person(parent, self.trans)
        return family

    def _link_spouses(self, entity: dict[str, Any]) -> None:
        """Add a family for each spouse who was added too."""
        person_handle = self.person_handles.get(entity_qid(entity))
        if not person_handle:
            return
        person = self.db.get_person_from_handle(person_handle)
        claims = (entity.get("claims") or {}).get("P26") or []
        for claim, value in zip(claims, claim_values(entity, "P26")):
            spouse_handle = self.person_handles.get(item_id(value))
            if not spouse_handle or spouse_handle == person_handle:
                continue
            if person.get_gender() == Person.MALE:
                family = self._family(person_handle, spouse_handle)
            else:
                family = self._family(spouse_handle, person_handle)
            self._add_marriage(family, claim)

    def _add_marriage(self, family: Family, claim: dict[str, Any]) -> None:
        """Add the marriage when a spouse claim says when it began (P580)."""
        starts = (claim.get("qualifiers") or {}).get("P580") or []
        if not starts or family.get_event_ref_list():
            return
        date = wikidata_date_to_gramps((starts[0].get("datavalue") or {}).get("value"))
        marriage = self._add_event(EventType.MARRIAGE, date)
        if marriage:
            family.add_event_ref(self._event_ref(marriage))
            self.db.commit_family(family, self.trans)

    def _link_parents(self, entity: dict[str, Any]) -> None:
        """Add the person as a child of those parents who were added too."""
        child_handle = self.person_handles.get(entity_qid(entity))
        father_handle = self.person_handles.get(item_id(first_value(entity, "P22")))
        mother_handle = self.person_handles.get(item_id(first_value(entity, "P25")))
        if not child_handle or not (father_handle or mother_handle):
            return
        family = self._family(father_handle, mother_handle)
        if any(ref.ref == child_handle for ref in family.get_child_ref_list()):
            return
        child_ref = ChildRef()
        child_ref.ref = child_handle
        family.add_child_ref(child_ref)
        self.db.commit_family(family, self.trans)
        child = self.db.get_person_from_handle(child_handle)
        child.add_parent_family_handle(family.get_handle())
        self.db.commit_person(child, self.trans)


# ------------------------------------------------------------
#
# WikidataGWizard
#
# ------------------------------------------------------------
class WikidataGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging Wikidata biographical
    entities into an active Gramps database.
    """

    def _connect(self, **kwargs: Any) -> bool:
        """
        Configure connection details for the Wikidata query.

        :param query: Search query or QID.
        :param entity_data: Pre-fetched entity dict or list for tests.
        :param client: Optional pre-configured WikidataInterface instance.
        :param include_relatives: Whether to fetch parents, spouses, and children.
        :param download_media: Download portrait photos after merge.
        :returns: True if valid query or entity data is provided.
        """
        query = str(kwargs.get("query") or "").strip()
        clean_qid = extract_wikidata_qid(query)
        if clean_qid:
            query = clean_qid

        entity_data = kwargs.get("entity_data")
        if not query and entity_data is None:
            LOG.error("A search query or entity data is required for Wikidata merge.")
            return False

        self.context["query"] = query
        self.context["entity_data"] = entity_data
        self.context["client"] = kwargs.get("client")
        self.context["include_relatives"] = bool(kwargs.get("include_relatives", False))
        self.context["download_media"] = bool(
            kwargs.get("download_media", entity_data is None)
        )
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """
        Load records from Wikidata into an in-memory database.
        """
        client: WikidataInterface = self.context.get("client") or WikidataInterface()
        entities = self._fetch_entities(client)
        if not entities:
            LOG.warning("No Wikidata entities found for merge.")
            return []
        if self.context.get("include_relatives", False):
            entities.extend(self._fetch_relatives(client, entities))
        # Entities given to _connect are used as they are, without a request.
        places: dict[str, dict[str, Any]] = {}
        if self.context.get("entity_data") is None:
            places = self._fetch_places(client, entities)

        source_db = self._new_source_db()
        with DbTxn(_("Import Wikidata Entities"), source_db) as trans:
            WikidataImporter(source_db, trans, places).add_entities(entities)

        self.source_db = source_db
        self.context["source_db"] = source_db
        primary_qid = entity_qid(entities[0])
        display_name = f"Wikidata: {primary_qid}" if primary_qid else _("Wikidata")
        self.context["source_title"] = display_name
        self.context["gedcom_path"] = display_name
        return list(source_db.iter_people())

    def _fetch_entities(self, client: WikidataInterface) -> list[dict[str, Any]]:
        """Return the entities given to _connect, or the one its query finds."""
        entity_data = self.context.get("entity_data")
        if entity_data is not None:
            if isinstance(entity_data, list):
                return list(entity_data)
            return [entity_data] if isinstance(entity_data, dict) else []

        query = str(self.context.get("query") or "").strip()
        qid = extract_wikidata_qid(query)
        if not qid:
            results = client.search_entities(query, limit=1)
            qid = entity_qid(results[0]) if results else ""
        entity = client.get_entity(qid) if qid else None
        return [entity] if entity else []

    @staticmethod
    def _fetch_relatives(
        client: WikidataInterface, entities: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Return the parents, spouses and children not among the entities."""
        known = {entity_qid(entity) for entity in entities}
        # A dict, as it keeps the order the relatives are named in.
        wanted = dict.fromkeys(
            qid
            for entity in entities
            for prop in ("P22", "P25", "P26", "P40")
            for qid in map(item_id, claim_values(entity, prop))
            if qid.startswith("Q") and qid not in known
        )
        if not wanted:
            return []
        fetched = client.get_entities(list(wanted))
        return [entity for qid, entity in fetched.items() if qid not in known]

    @staticmethod
    def _fetch_places(
        client: WikidataInterface, entities: list[dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Return the entities of the birth, death and burial places, by QID."""
        wanted = {
            qid
            for entity in entities
            for prop in ("P19", "P20", "P119")
            for qid in map(item_id, claim_values(entity, prop))
            if qid.startswith("Q")
        }
        if not wanted:
            return {}
        return client.get_entities(list(wanted), props="labels|claims")

    @staticmethod
    def _new_source_db() -> Any:
        """Return an empty in-memory database with the user's ID formats."""
        source_db = make_database("sqlite")
        source_db.load(":memory:")
        try:
            source_db.set_prefixes(
                config.get("preferences.iprefix"),
                config.get("preferences.oprefix"),
                config.get("preferences.fprefix"),
                config.get("preferences.sprefix"),
                config.get("preferences.cprefix"),
                config.get("preferences.pprefix"),
                config.get("preferences.eprefix"),
                config.get("preferences.rprefix"),
                config.get("preferences.nprefix"),
                config.get("preferences.tprefix"),
                config.get("preferences.mprefix"),
            )
        except (AttributeError, TypeError):
            LOG.debug("ID prefixes not set: this Gramps version differs")
        return source_db

    def open(self, **kwargs: Any) -> bool:
        """
        Configure and load Wikidata records into the source database.
        """
        if kwargs and not self._connect(**kwargs):
            return False
        people = self._load()
        return bool(people)

    def _apply(self, **kwargs: Any) -> bool:
        """
        Apply resolutions for Wikidata merge, ensuring Wikidata ID is stored.
        """
        resolutions = kwargs.get("resolutions")
        target_person_handle = kwargs.get("target_person_handle")
        source_person_handle = kwargs.get("source_person_handle")

        store_qid = True
        if resolutions is not None:
            store_qid = resolutions.pop("wikidata_id", "source") == "source"

        applied = super()._apply(**kwargs)

        if applied and self.context.get("download_media"):
            merged_handle = target_person_handle or self.context.get(
                "person_map", {}
            ).get(source_person_handle)
            if merged_handle:
                self.download_person_photos(merged_handle)

        if applied and target_person_handle and source_person_handle:
            source_db = self.context.get("source_db")
            if source_db:
                s_p = source_db.get_person_from_handle(source_person_handle)
                t_p = self.db.get_person_from_handle(target_person_handle)
                if s_p and t_p and store_qid:
                    qid = get_wikidata_id(s_p)
                    if qid:
                        with DbTxn(_("Store Wikidata ID"), self.db) as trans:
                            if store_wikidata_id(t_p, qid):
                                self.db.commit_person(t_p, trans)

        return applied

    def download_person_photos(self, person_handle: PersonHandle) -> dict[str, Any]:
        """
        Download Wikidata/Wikimedia Commons portrait photos for person.
        """
        found: dict[str, Any] = {
            "downloaded": 0,
            "failed": [],
            "no_base_path": 0,
        }
        person = self.db.get_person_from_handle(person_handle)
        if person is None:
            return found
        if not base_path_configured(self.db):
            found["no_base_path"] = sum(
                1
                for media_ref in person.get_media_list()
                if is_wikidata_url(
                    (self.db.get_media_from_handle(media_ref.ref) or Media()).get_path()
                )
            )
            return found

        client: WikidataInterface = self.context.get("client") or WikidataInterface()
        base = media_path(self.db)
        for media_ref in person.get_media_list():
            media = self.db.get_media_from_handle(media_ref.ref)
            if media is None or not is_wikidata_url(media.get_path()):
                continue
            url = media.get_path()
            file_name = os.path.basename(urlparse(url).path) or "photo.jpg"
            dest = os.path.join(base, WIKIDATA_MEDIA_FOLDER, file_name)
            if not client.download_image(url, dest):
                found["failed"].append(url)
                continue
            media.set_path(dest)
            with DbTxn(_("Update Wikidata Media Path"), self.db) as trans:
                self.db.commit_media(media, trans)
            found["downloaded"] += 1

        return found
