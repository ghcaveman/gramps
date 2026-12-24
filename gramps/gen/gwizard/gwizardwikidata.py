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
from gramps.gen.types import FamilyHandle, PersonHandle, PlaceHandle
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

    :param gr_obj: Gramps object (Person, Event, etc.).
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
    :returns: True if person was modified.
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

    :returns: True if URL belongs to Wikidata or Wikimedia Commons.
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

        :param base_url: Base URL for MediaWiki action API.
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
        :param raise_errors: Whether to re-raise network exceptions.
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

        :param raise_errors: Whether to re-raise network exceptions.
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
        :param props: Properties to retrieve.
        :param languages: Languages for labels and descriptions.
        :param timeout: Timeout in seconds.
        :param raise_errors: Whether to raise exceptions on error.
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
        :param raise_errors: Whether to raise exceptions on error.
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
        :returns: True if download succeeded.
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
        raw_entities: list[dict[str, Any]] = []

        entity_data = self.context.get("entity_data")
        if entity_data is not None:
            if isinstance(entity_data, list):
                raw_entities = list(entity_data)
            elif isinstance(entity_data, dict):
                raw_entities = [entity_data]
        else:
            query = str(self.context.get("query") or "").strip()
            qid = extract_wikidata_qid(query)
            if not qid:
                # Text search
                search_results = client.search_entities(query, limit=1)
                if search_results:
                    qid = str(search_results[0].get("id") or "").upper()

            if qid:
                primary_entity = client.get_entity(qid)
                if primary_entity:
                    raw_entities.append(primary_entity)

        if not raw_entities:
            LOG.warning("No Wikidata entities found for merge.")
            return []

        # Gather relative QIDs if include_relatives is enabled
        include_relatives = self.context.get("include_relatives", False)
        if include_relatives and client:
            known_qids = {
                str(e.get("id") or "").upper() for e in raw_entities if e.get("id")
            }
            relative_qids: list[str] = []

            for ent in raw_entities:
                claims = ent.get("claims") or {}
                for prop in ("P22", "P25", "P26", "P40"):
                    for claim in claims.get(prop, []):
                        val = (
                            (claim.get("mainsnak") or {})
                            .get("datavalue", {})
                            .get("value")
                        )
                        if isinstance(val, dict):
                            rid = str(val.get("id") or "").upper()
                            if (
                                rid
                                and rid.startswith("Q")
                                and rid not in known_qids
                                and rid not in relative_qids
                            ):
                                relative_qids.append(rid)

            if relative_qids:
                fetched_relatives = client.get_entities(relative_qids)
                for rid, rdata in fetched_relatives.items():
                    if rid not in known_qids:
                        raw_entities.append(rdata)
                        known_qids.add(rid)

        # Batch resolve place items to names and coordinates
        place_qids_to_resolve: set[str] = set()
        for ent in raw_entities:
            claims = ent.get("claims") or {}
            for prop in ("P19", "P20", "P119"):
                for claim in claims.get(prop, []):
                    val = (
                        (claim.get("mainsnak") or {}).get("datavalue", {}).get("value")
                    )
                    if isinstance(val, dict):
                        pid = str(val.get("id") or "").upper()
                        if pid.startswith("Q"):
                            place_qids_to_resolve.add(pid)

        resolved_places: dict[str, dict[str, Any]] = {}
        if place_qids_to_resolve and client and entity_data is None:
            resolved_places = client.get_entities(
                list(place_qids_to_resolve), props="labels|claims"
            )

        # Build in-memory source database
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

        place_cache: dict[str, PlaceHandle] = {}
        person_handle_map: dict[str, PersonHandle] = {}

        def get_or_create_place_entity(
            qid_or_name: str, trans: DbTxn
        ) -> PlaceHandle | None:
            """Create a Place from a resolved Wikidata entity QID or name."""
            clean = qid_or_name.strip()
            if not clean:
                return None
            if clean in place_cache:
                return place_cache[clean]

            p_data = resolved_places.get(clean) or {}
            labels = p_data.get("labels") or {}
            name_val = str(
                labels.get("en", {}).get("value")
                or (clean if not clean.startswith("Q") else "")
            )
            if not name_val:
                name_val = clean

            place = Place()
            pname = PlaceName()
            pname.set_value(name_val)
            place.set_name(pname)
            place.set_title(name_val)

            p_claims = p_data.get("claims") or {}
            coord_claims = p_claims.get("P625") or []
            if coord_claims:
                cval = (coord_claims[0].get("mainsnak") or {}).get("datavalue", {}).get(
                    "value"
                ) or {}
                lat = cval.get("latitude")
                lon = cval.get("longitude")
                if lat is not None and lon is not None:
                    place.set_latitude(str(lat))
                    place.set_longitude(str(lon))

            phandle = source_db.add_place(place, trans)
            place_cache[clean] = phandle
            return phandle

        with DbTxn(_("Import Wikidata Entities"), source_db) as trans:
            # 1. Create shared Repository and Source
            repo = Repository()
            repo.set_name(WIKIDATA_REPOSITORY_NAME)
            repo.set_type(RepositoryType.WEBSITE)
            r_url = Url()
            r_url.set_path(WIKIDATA_SITE_URL)
            r_url.set_type(UrlType.WEB_HOME)
            r_url.set_description(WIKIDATA_REPOSITORY_NAME)
            repo.add_url(r_url)
            repo_handle = source_db.add_repository(repo, trans)

            source = Source()
            source.set_title(WIKIDATA_SOURCE_TITLE)
            source.set_author(WIKIDATA_SOURCE_AUTHOR)
            source.set_publication_info(WIKIDATA_SITE_URL)
            reporef = RepoRef()
            reporef.set_reference_handle(repo_handle)
            reporef.set_media_type(SourceMediaType.ELECTRONIC)
            source.add_repo_reference(reporef)
            source_handle = source_db.add_source(source, trans)

            # 2. Add each entity as a Person
            for edata in raw_entities:
                qid = str(edata.get("id") or "").upper()
                if not qid:
                    continue

                person = Person()

                # Citations
                cit = Citation()
                cit.set_reference_handle(source_handle)
                cit.set_page(qid)
                cit.set_date_object(Today())
                cit_handle = source_db.add_citation(cit, trans)
                person.add_citation(cit_handle)

                # Name parsing
                labels = edata.get("labels") or {}
                en_label = str(
                    labels.get("en", {}).get("value") or edata.get("label") or qid
                ).strip()

                primary_name = Name()
                primary_name.set_type(NameType(NameType.BIRTH))

                tokens = [t for t in en_label.split() if t]
                if len(tokens) == 1:
                    primary_name.set_first_name(tokens[0])
                elif len(tokens) >= 2:
                    primary_name.set_first_name(tokens[0])
                    surn = Surname()
                    surn.set_surname(" ".join(tokens[1:]))
                    primary_name.add_surname(surn)

                person.set_primary_name(primary_name)

                # Native label (P1559) or aliases as alternate names
                claims = edata.get("claims") or {}
                p1559 = claims.get("P1559") or []
                for nat_claim in p1559:
                    val = (
                        (nat_claim.get("mainsnak") or {})
                        .get("datavalue", {})
                        .get("value")
                    )
                    text_val = (
                        val.get("text") if isinstance(val, dict) else str(val or "")
                    )
                    if text_val and text_val != en_label:
                        alt_n = Name()
                        alt_n.set_type(NameType(NameType.AKA))
                        n_tokens = text_val.split()
                        alt_n.set_first_name(n_tokens[0])
                        if len(n_tokens) > 1:
                            alt_surname = Surname()
                            alt_surname.set_surname(" ".join(n_tokens[1:]))
                            alt_n.add_surname(alt_surname)
                        person.add_alternate_name(alt_n)

                aliases = edata.get("aliases") or {}
                alias_list: list[str] = []
                if isinstance(aliases, dict):
                    alias_list = [
                        str(item.get("value") or "")
                        for item in aliases.get("en", [])
                        if isinstance(item, dict) and item.get("value")
                    ]
                elif isinstance(aliases, list):
                    alias_list = [str(a) for a in aliases if a]

                for alias in alias_list:
                    if alias != en_label:
                        alt_n = Name()
                        alt_n.set_type(NameType(NameType.AKA))
                        a_toks = alias.split()
                        alt_n.set_first_name(a_toks[0])
                        if len(a_toks) > 1:
                            alt_surname = Surname()
                            alt_surname.set_surname(" ".join(a_toks[1:]))
                            alt_n.add_surname(alt_surname)
                        person.add_alternate_name(alt_n)

                # Gender (P21)
                p21 = claims.get("P21") or []
                for g_claim in p21:
                    gid = (
                        ((g_claim.get("mainsnak") or {}).get("datavalue") or {})
                        .get("value", {})
                        .get("id")
                    )
                    if gid == "Q6581097":
                        person.set_gender(Person.MALE)
                        break
                    if gid == "Q6581072":
                        person.set_gender(Person.FEMALE)
                        break

                # Birth Event (P569, P19)
                p569 = claims.get("P569") or []
                p19 = claims.get("P19") or []
                b_date_obj = Date()
                if p569:
                    val = (
                        (p569[0].get("mainsnak") or {})
                        .get("datavalue", {})
                        .get("value")
                    )
                    b_date_obj = wikidata_date_to_gramps(val)

                b_place_qid = ""
                if p19:
                    pval = (
                        (p19[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                    )
                    if isinstance(pval, dict):
                        b_place_qid = str(pval.get("id") or "")

                if not b_date_obj.is_empty() or b_place_qid:
                    b_evt = Event()
                    b_evt.set_type(EventType(EventType.BIRTH))
                    if not b_date_obj.is_empty():
                        b_evt.set_date_object(b_date_obj)
                    if b_place_qid:
                        p_h = get_or_create_place_entity(b_place_qid, trans)
                        b_evt.set_place_handle(p_h)
                    b_evt.add_citation(cit_handle)
                    b_h = source_db.add_event(b_evt, trans)
                    b_ref = EventRef()
                    b_ref.ref = b_h
                    person.set_birth_ref(b_ref)

                # Death Event (P570, P20)
                p570 = claims.get("P570") or []
                p20 = claims.get("P20") or []
                d_date_obj = Date()
                if p570:
                    val = (
                        (p570[0].get("mainsnak") or {})
                        .get("datavalue", {})
                        .get("value")
                    )
                    d_date_obj = wikidata_date_to_gramps(val)

                d_place_qid = ""
                if p20:
                    pval = (
                        (p20[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                    )
                    if isinstance(pval, dict):
                        d_place_qid = str(pval.get("id") or "")

                if not d_date_obj.is_empty() or d_place_qid:
                    d_evt = Event()
                    d_evt.set_type(EventType(EventType.DEATH))
                    if not d_date_obj.is_empty():
                        d_evt.set_date_object(d_date_obj)
                    if d_place_qid:
                        p_h = get_or_create_place_entity(d_place_qid, trans)
                        d_evt.set_place_handle(p_h)
                    d_evt.add_citation(cit_handle)
                    d_h = source_db.add_event(d_evt, trans)
                    d_ref = EventRef()
                    d_ref.ref = d_h
                    person.set_death_ref(d_ref)

                # Burial Event (P119)
                bur_evt: Event | None = None
                p119 = claims.get("P119") or []
                if p119:
                    bur_val = (
                        (p119[0].get("mainsnak") or {})
                        .get("datavalue", {})
                        .get("value")
                    )
                    if isinstance(bur_val, dict):
                        bur_qid = str(bur_val.get("id") or "")
                        if bur_qid:
                            bur_evt = Event()
                            bur_evt.set_type(EventType(EventType.BURIAL))
                            p_h = get_or_create_place_entity(bur_qid, trans)
                            bur_evt.set_place_handle(p_h)
                            bur_evt.add_citation(cit_handle)
                            bur_h = source_db.add_event(bur_evt, trans)
                            bur_ref = EventRef()
                            bur_ref.ref = bur_h
                            person.add_event_ref(bur_ref)

                # External ID Attributes & URLs
                store_wikidata_id(person, qid)

                for prop_id, (
                    attr_name,
                    url_tmpl,
                ) in EXTERNAL_ID_PROPERTIES.items():
                    for clm in claims.get(prop_id, []):
                        val_str = str(
                            (clm.get("mainsnak") or {})
                            .get("datavalue", {})
                            .get("value")
                            or ""
                        ).strip()
                        if val_str:
                            ext_attr = Attribute()
                            ext_attr.set_type(
                                AttributeType((AttributeType.CUSTOM, attr_name))
                            )
                            ext_attr.set_value(val_str)
                            person.add_attribute(ext_attr)

                            if url_tmpl:
                                ext_url = Url()
                                ext_url.set_path(url_tmpl % val_str)
                                ext_url.set_type(UrlType.WEB_HOME)
                                ext_url.set_description(attr_name)
                                person.add_url(ext_url)

                # Portrait image (P18)
                p18 = claims.get("P18") or []
                if p18:
                    img_name = str(
                        (p18[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                        or ""
                    ).strip()
                    if img_name:
                        media = Media()
                        media.set_path(commons_image_url(img_name))
                        media.set_description(f"{en_label} - Wikimedia Commons")
                        m_h = source_db.add_media(media, trans)
                        m_ref = MediaRef()
                        m_ref.ref = m_h
                        person.add_media_reference(m_ref)

                # Grave / Monument image (P1442)
                p1442 = claims.get("P1442") or []
                if p1442:
                    grave_img = str(
                        (p1442[0].get("mainsnak") or {})
                        .get("datavalue", {})
                        .get("value")
                        or ""
                    ).strip()
                    if grave_img:
                        media = Media()
                        media.set_path(commons_image_url(grave_img))
                        media.set_description(f"{en_label} - Grave / Monument")
                        m_h = source_db.add_media(media, trans)
                        m_ref = MediaRef()
                        m_ref.ref = m_h
                        person.add_media_reference(m_ref)
                        if bur_evt:
                            bur_m_ref = MediaRef()
                            bur_m_ref.ref = m_h
                            bur_evt.add_media_reference(bur_m_ref)
                            source_db.commit_event(bur_evt, trans)

                p_handle = source_db.add_person(person, trans)
                person.handle = p_handle
                person_handle_map[qid] = p_handle

            # 3. Link Families & Relationships
            def get_or_create_family(
                fat_h: PersonHandle | None, mot_h: PersonHandle | None
            ) -> Family:
                """Return existing Family or create a new one."""
                for fam_h in source_db.iter_family_handles():
                    fam = source_db.get_family_from_handle(fam_h)
                    cur_f = fam.get_father_handle()
                    cur_m = fam.get_mother_handle()
                    if fat_h and mot_h and cur_f == fat_h and cur_m == mot_h:
                        return fam
                    if fat_h and not mot_h and cur_f == fat_h and not cur_m:
                        return fam
                    if mot_h and not fat_h and cur_m == mot_h and not cur_f:
                        return fam

                fam = Family()
                if fat_h:
                    fam.set_father_handle(fat_h)
                if mot_h:
                    fam.set_mother_handle(mot_h)
                f_handle: FamilyHandle = source_db.add_family(fam, trans)
                fam.handle = f_handle

                if fat_h:
                    f_person = source_db.get_person_from_handle(fat_h)
                    if f_person and f_handle not in f_person.get_family_handle_list():
                        f_person.add_family_handle(f_handle)
                        source_db.commit_person(f_person, trans)

                if mot_h:
                    m_person = source_db.get_person_from_handle(mot_h)
                    if m_person and f_handle not in m_person.get_family_handle_list():
                        m_person.add_family_handle(f_handle)
                        source_db.commit_person(m_person, trans)

                return fam

            # 3a. Link Spouses (P26)
            for edata in raw_entities:
                qid = str(edata.get("id") or "").upper()
                p_handle = person_handle_map.get(qid)
                if not p_handle:
                    continue
                claims = edata.get("claims") or {}
                for sp_claim in claims.get("P26", []):
                    s_qid = str(
                        (
                            (sp_claim.get("mainsnak") or {})
                            .get("datavalue", {})
                            .get("value")
                            or {}
                        ).get("id")
                        or ""
                    ).upper()
                    s_handle = person_handle_map.get(s_qid)
                    if not s_handle or s_handle == p_handle:
                        continue

                    cur_p = source_db.get_person_from_handle(p_handle)
                    is_male = cur_p.get_gender() == Person.MALE
                    fat_h = p_handle if is_male else s_handle
                    mot_h = s_handle if is_male else p_handle

                    fam = get_or_create_family(fat_h, mot_h)

                    # Check marriage start date qualifier (P580)
                    quals = sp_claim.get("qualifiers") or {}
                    p580 = quals.get("P580") or []
                    if p580 and not fam.get_event_ref_list():
                        m_date = wikidata_date_to_gramps(
                            (p580[0].get("datavalue") or {}).get("value")
                        )
                        if not m_date.is_empty():
                            m_evt = Event()
                            m_evt.set_type(EventType(EventType.MARRIAGE))
                            m_evt.set_date_object(m_date)
                            m_h = source_db.add_event(m_evt, trans)
                            m_evt_ref = EventRef()
                            m_evt_ref.ref = m_h
                            fam.add_event_ref(m_evt_ref)
                            source_db.commit_family(fam, trans)

            # 3b. Link Parents (P22 father, P25 mother) & Children (P40)
            for edata in raw_entities:
                child_qid = str(edata.get("id") or "").upper()
                child_handle = person_handle_map.get(child_qid)
                if not child_handle:
                    continue
                child_p = source_db.get_person_from_handle(child_handle)
                if not child_p:
                    continue

                claims = edata.get("claims") or {}
                f_qid = ""
                m_qid = ""
                p22 = claims.get("P22") or []
                if p22:
                    f_val = (
                        (p22[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                    )
                    if isinstance(f_val, dict):
                        f_qid = str(f_val.get("id") or "").upper()

                p25 = claims.get("P25") or []
                if p25:
                    m_val = (
                        (p25[0].get("mainsnak") or {}).get("datavalue", {}).get("value")
                    )
                    if isinstance(m_val, dict):
                        m_qid = str(m_val.get("id") or "").upper()

                fat_handle = person_handle_map.get(f_qid)
                mot_handle = person_handle_map.get(m_qid)

                if fat_handle or mot_handle:
                    fam = get_or_create_family(fat_handle, mot_handle)
                    if not any(
                        cr.ref == child_handle for cr in fam.get_child_ref_list()
                    ):
                        cr = ChildRef()
                        cr.ref = child_handle
                        fam.add_child_ref(cr)
                        source_db.commit_family(fam, trans)

                        if fam.handle not in child_p.get_parent_family_handle_list():
                            child_p.add_parent_family_handle(fam.handle)
                            source_db.commit_person(child_p, trans)

        self.source_db = source_db
        self.context["source_db"] = source_db
        primary_qid = str(raw_entities[0].get("id") or "").upper()
        display_name = f"Wikidata: {primary_qid}" if primary_qid else _("Wikidata")
        self.context["source_title"] = display_name
        self.context["gedcom_path"] = display_name

        people: list[Person] = []
        for handle in source_db.iter_person_handles():
            loaded = source_db.get_person_from_handle(handle)
            if loaded:
                people.append(loaded)

        return people

    def open(self, **kwargs: Any) -> bool:
        """
        Configure and load Wikidata records into the source database.

        :param kwargs: Arguments passed to _connect.
        :returns: True if records were loaded.
        """
        if kwargs and not self._connect(**kwargs):
            return False
        people = self._load()
        return bool(people)

    def _apply(self, **kwargs: Any) -> bool:
        """
        Apply resolutions for Wikidata merge, ensuring Wikidata ID is stored.

        :param kwargs: Arguments passed to super()._apply.
        :returns: True if apply was successful.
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

        :returns: Dict of download results.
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
