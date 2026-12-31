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
VA Nationwide Gravesite Locator (Open Data & OData API) implementation
of the GWizard import and merge framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import csv
import json
import logging
import os
import re
from typing import Any
from urllib.parse import quote, urlencode

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import parser as dateparser
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Citation,
    Date,
    Event,
    EventRef,
    EventType,
    Name,
    Person,
    Place,
    PlaceName,
    PlaceRef,
    PlaceType,
    RepoRef,
    Repository,
    RepositoryType,
    Source,
    Surname,
    Url,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import PersonHandle
from .gwizard_filemerge_recordscan import search_failure
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

VA_REPOSITORY_NAME = "National Cemetery Administration (VA)"
VA_SOURCE_TITLE = "VA Nationwide Gravesite Locator"
VA_SOURCE_AUTHOR = "U.S. Department of Veterans Affairs"
VA_SITE_URL = "https://gravelocator.cem.va.gov"
VA_ID_ATTRIBUTE = "VA Decedent ID"
VA_DEFAULT_ODATA_URL = "https://data.va.gov/api/odata/v4/burials"

_ID_REGEX = re.compile(r"^(?:VA-)?(\d{3,12})$", re.IGNORECASE)


# ------------------------------------------------------------
#
# Identifier helpers
#
# ------------------------------------------------------------
def is_va_decedent_id(value: str) -> bool:
    """Check if a string matches a VA decedent ID pattern."""
    val = (value or "").strip()
    return bool(_ID_REGEX.match(val))


def extract_va_decedent_id(text: str) -> str | None:
    """Extract a VA decedent ID from text or URL."""
    val = (text or "").strip()
    if is_va_decedent_id(val):
        match = _ID_REGEX.match(val)
        return match.group(1) if match else val

    patterns = (
        r"gravelocator\.cem\.va\.gov/[^#\s]*[?&]id=(\d+)",
        r"gravelocator\.cem\.va\.gov/(?:record|burial|details)/(\d+)",
        r"data\.va\.gov/[^#\s]*[?&]decedent_id=(\d+)",
        r"\b(?:VA|Decedent|Gravesite)\s*(?:ID|#|no\.?)?\s*[:#]?\s*(\d{3,12})\b",
    )
    for pat in patterns:
        m = re.search(pat, val, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def get_va_decedent_id(person: Person) -> str | None:
    """Return the person's VA Decedent ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (
            VA_ID_ATTRIBUTE,
            "VA Gravesite ID",
            "VA Burial ID",
            "VA Decedent ID",
        ):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def va_date_to_gramps(value: Any) -> Date:
    """Convert a VA birth/death date string or dict to a Gramps Date."""
    date = Date()
    if not value:
        return date

    text = str(value).strip()
    if not text:
        return date

    # Formats: YYYY-MM-DD or MM/DD/YYYY or YYYY
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        date.set(calendar=Date.CAL_GREGORIAN, value=(d, m, y, False))
        return date

    m_us = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", text)
    if m_us:
        m, d, y = int(m_us.group(1)), int(m_us.group(2)), int(m_us.group(3))
        date.set(calendar=Date.CAL_GREGORIAN, value=(d, m, y, False))
        return date

    if text.isdigit() and len(text) == 4:
        date.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, int(text), False))
        return date

    parsed = dateparser.parse(text)
    if not parsed.is_empty():
        return parsed

    return date


# ------------------------------------------------------------
#
# VAOpenDataInterface
#
# ------------------------------------------------------------
class VAOpenDataInterface:
    """Client for the VA Open Data OData v4 API and bulk file parser."""

    DEFAULT_BASE_URL = VA_DEFAULT_ODATA_URL

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        verify_ssl: bool | str | None = None,
    ) -> None:
        """Initialize the VA Open Data interface."""
        self.base_url = base_url.rstrip("/")
        self.headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "Gramps-GWizard-VAOpenData/1.0",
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

    def build_odata_filter(
        self,
        last_name: str = "",
        first_name: str = "",
        state: str = "",
        birth_year: int | str | None = None,
        death_year: int | str | None = None,
        decedent_id: str | int | None = None,
    ) -> str:
        """Construct an OData v4 $filter string."""
        clauses: list[str] = []

        if decedent_id:
            clean_id = extract_va_decedent_id(str(decedent_id)) or str(decedent_id)
            if clean_id.isdigit():
                clauses.append(f"decedent_id eq {clean_id}")
            else:
                clauses.append(f"decedent_id eq '{clean_id}'")
            return " and ".join(clauses)

        if last_name:
            clean_surn = last_name.strip().replace("'", "''")
            clauses.append(f"d_last_name eq '{clean_surn}'")

        if first_name:
            clean_given = first_name.strip().replace("'", "''")
            clauses.append(f"startswith(d_first_name, '{clean_given}')")

        if state:
            st = state.strip().upper().replace("'", "''")
            if "," in st:
                state_clauses = [
                    f"state eq '{s.strip()}'" for s in st.split(",") if s.strip()
                ]
                if state_clauses:
                    clauses.append(f"({' or '.join(state_clauses)})")
            else:
                clauses.append(f"state eq '{st}'")

        if birth_year:
            by = str(birth_year).strip()
            if by.isdigit() and len(by) == 4:
                clauses.append(f"year(d_birth_date) eq {by}")

        if death_year:
            dy = str(death_year).strip()
            if dy.isdigit() and len(dy) == 4:
                clauses.append(f"year(d_death_date) eq {dy}")

        return " and ".join(clauses)

    def search_records(
        self,
        last_name: str = "",
        first_name: str = "",
        state: str = "",
        birth_year: int | str | None = None,
        death_year: int | str | None = None,
        decedent_id: str | int | None = None,
        limit: int = 20,
        offset: int = 0,
        timeout: int = 15,
    ) -> list[dict[str, Any]]:
        """Search VA burial records using OData v4 endpoint."""
        import requests

        odata_filter = self.build_odata_filter(
            last_name=last_name,
            first_name=first_name,
            state=state,
            birth_year=birth_year,
            death_year=death_year,
            decedent_id=decedent_id,
        )

        params: dict[str, str] = {
            "$top": str(limit),
            "$skip": str(offset),
        }
        if odata_filter:
            params["$filter"] = odata_filter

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
                if isinstance(data, dict):
                    return data.get("value") or data.get("data") or []
                if isinstance(data, list):
                    return data
            else:
                failure = search_failure("VA Open Data", status=resp.status_code)
                if failure:
                    raise failure
                LOG.warning("VA Open Data API returned status %d", resp.status_code)
        except Exception as err:
            LOG.warning("VA Open Data search failed: %s", err)
            raise

        return []

    def get_record(
        self, decedent_id: str | int, timeout: int = 15
    ) -> dict[str, Any] | None:
        """Fetch a single VA record by decedent_id."""
        records = self.search_records(decedent_id=decedent_id, limit=1, timeout=timeout)
        if records:
            return records[0]
        return None

    @staticmethod
    def load_file(file_path: str, limit: int = 5000) -> list[dict[str, Any]]:
        """Load bulk records from a local CSV or JSON export."""
        if not os.path.isfile(file_path):
            return []

        results: list[dict[str, Any]] = []
        ext = os.path.splitext(file_path)[1].lower()

        try:
            if ext == ".csv":
                with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
                    reader = csv.DictReader(f)
                    for idx, row in enumerate(reader):
                        if idx >= limit:
                            break
                        results.append(dict(row))
            elif ext in (".json", ".geojson"):
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        results = data[:limit]
                    elif isinstance(data, dict):
                        if "features" in data:
                            # GeoJSON
                            for feat in data["features"][:limit]:
                                props = feat.get("properties") or {}
                                results.append(props)
                        else:
                            val = data.get("value") or data.get("data") or []
                            results = val[:limit]
        except Exception as err:
            LOG.error("Failed to load VA bulk file %s: %s", file_path, err)

        return results


# ------------------------------------------------------------
#
# VAOpenDataGWizard
#
# ------------------------------------------------------------
class VAOpenDataGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging VA Nationwide Gravesite
    Locator records into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the VAOpenDataGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the VA Open Data query."""
        query = str(kwargs.get("query", "")).strip()
        records_data = kwargs.get("records_data")
        file_path = str(kwargs.get("file_path", "")).strip()
        last_name = str(kwargs.get("last_name", "")).strip()

        if not query and records_data is None and not file_path and not last_name:
            LOG.error(
                "A search query, last name, or records data is required for VA merge."
            )
            return False

        self.context["query"] = query
        self.context["last_name"] = last_name or str(kwargs.get("surname", "")).strip()
        self.context["first_name"] = str(
            kwargs.get("first_name", "") or kwargs.get("given_name", "")
        ).strip()
        self.context["state"] = str(kwargs.get("state", "")).strip()
        self.context["birth_year"] = kwargs.get("birth_year")
        self.context["death_year"] = kwargs.get("death_year")
        self.context["decedent_id"] = kwargs.get("decedent_id")
        self.context["file_path"] = file_path
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load records from VA Open Data into an in-memory database."""
        client: VAOpenDataInterface = (
            self.context.get("client") or VAOpenDataInterface()
        )

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")
        file_path = self.context.get("file_path")

        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        elif file_path and os.path.isfile(file_path):
            records = client.load_file(file_path)
        else:
            q_id = self.context.get("decedent_id") or extract_va_decedent_id(
                self.context.get("query", "")
            )
            surn = self.context.get("last_name", "")
            given = self.context.get("first_name", "")
            state = self.context.get("state", "")
            by = self.context.get("birth_year")
            dy = self.context.get("death_year")

            if not surn and not q_id:
                parts = str(self.context.get("query", "")).strip().split()
                if len(parts) == 1:
                    surn = parts[0]
                elif len(parts) > 1:
                    given, surn = parts[0], parts[-1]

            records = client.search_records(
                last_name=surn,
                first_name=given,
                state=state,
                birth_year=by,
                death_year=dy,
                decedent_id=q_id,
                limit=25,
            )

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load VA Open Data Records"), source_db) as trans:
            # 1. Repository
            repo = Repository()
            repo.set_name(VA_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            url = Url()
            url.set_path(VA_SITE_URL)
            url.set_description(VA_REPOSITORY_NAME)
            repo.add_url(url)
            repo_handle = source_db.add_repository(repo, trans)

            # 2. Source
            source = Source()
            source.set_title(VA_SOURCE_TITLE)
            source.set_author(VA_SOURCE_AUTHOR)
            ref = RepoRef()
            ref.ref = repo_handle
            source.add_repo_reference(ref)
            source_handle = source_db.add_source(source, trans)

            place_cache: dict[str, str] = {}

            def get_or_create_place(
                cemetery: str, city: str, state_val: str
            ) -> str | None:
                """Create structured cemetery place hierarchy."""
                key = f"{cemetery}|{city}|{state_val}".strip()
                if not key or key == "||":
                    return None
                if key in place_cache:
                    return place_cache[key]

                # Country
                us_h: str | None = None
                for pl_h in source_db.iter_place_handles():
                    pl = source_db.get_place_from_handle(pl_h)
                    if pl and pl.get_name().get_value() == "United States":
                        us_h = pl_h
                        break
                if not us_h:
                    us_p = Place()
                    us_p.set_type(PlaceType(PlaceType.COUNTRY))
                    us_pn = PlaceName()
                    us_pn.set_value("United States")
                    us_p.set_name(us_pn)
                    us_h = source_db.add_place(us_p, trans)

                # State
                st_h: str | None = None
                if state_val:
                    for pl_h in source_db.iter_place_handles():
                        pl = source_db.get_place_from_handle(pl_h)
                        if (
                            pl
                            and pl.get_type() == PlaceType.STATE
                            and pl.get_name().get_value() == state_val
                        ):
                            st_h = pl_h
                            break
                    if not st_h:
                        st_p = Place()
                        st_p.set_type(PlaceType(PlaceType.STATE))
                        st_pn = PlaceName()
                        st_pn.set_value(state_val)
                        st_p.set_name(st_pn)
                        if us_h:
                            pref = PlaceRef()
                            pref.ref = us_h
                            st_p.set_placeref_list([pref])
                        st_h = source_db.add_place(st_p, trans)

                # City
                city_h: str | None = None
                if city:
                    city_p = Place()
                    city_p.set_type(PlaceType(PlaceType.CITY))
                    city_pn = PlaceName()
                    city_pn.set_value(city)
                    city_p.set_name(city_pn)
                    if st_h:
                        pref = PlaceRef()
                        pref.ref = st_h
                        city_p.set_placeref_list([pref])
                    city_h = source_db.add_place(city_p, trans)

                # Cemetery
                cem_name_clean = cemetery or (
                    f"{city} Cemetery" if city else "Cemetery"
                )
                cem_p = Place()
                cem_p.set_type(PlaceType((PlaceType.CUSTOM, "Cemetery")))
                cem_pn = PlaceName()
                cem_pn.set_value(cem_name_clean)
                cem_p.set_name(cem_pn)
                enclosing = city_h or st_h or us_h
                if enclosing:
                    pref = PlaceRef()
                    pref.ref = enclosing
                    cem_p.set_placeref_list([pref])
                cem_h = source_db.add_place(cem_p, trans)

                place_cache[key] = cem_h
                return cem_h

            for rec in records:
                person = Person()
                name_obj = Name()

                first = str(
                    rec.get("d_first_name") or rec.get("first_name") or ""
                ).strip()
                mid = str(rec.get("d_mid_name") or rec.get("middle_name") or "").strip()
                last = str(rec.get("d_last_name") or rec.get("last_name") or "").strip()

                full_first = f"{first} {mid}".strip() if mid else first
                name_obj.set_first_name(full_first)
                if last:
                    s_obj = Surname()
                    s_obj.set_surname(last)
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Citation
                dec_id = str(rec.get("decedent_id") or "").strip()
                citation = Citation()
                citation.set_reference_handle(source_handle)
                cit_page = f"Decedent ID {dec_id}" if dec_id else _("Burial Record")
                citation.set_page(cit_page)
                citation.set_date_object(Today())
                cit_handle = source_db.add_citation(citation, trans)
                person.add_citation(cit_handle)

                # Birth Event
                b_raw = rec.get("d_birth_date") or rec.get("birth_date")
                b_date = va_date_to_gramps(b_raw)
                if not b_date.is_empty():
                    b_evt = Event()
                    b_evt.set_type(EventType(EventType.BIRTH))
                    b_evt.set_date_object(b_date)
                    b_evt.add_citation(cit_handle)
                    b_h = source_db.add_event(b_evt, trans)
                    b_ref = EventRef()
                    b_ref.ref = b_h
                    person.set_birth_ref(b_ref)

                # Death Event
                d_raw = rec.get("d_death_date") or rec.get("death_date")
                d_date = va_date_to_gramps(d_raw)
                if not d_date.is_empty():
                    d_evt = Event()
                    d_evt.set_type(EventType(EventType.DEATH))
                    d_evt.set_date_object(d_date)
                    d_evt.add_citation(cit_handle)
                    d_h = source_db.add_event(d_evt, trans)
                    d_ref = EventRef()
                    d_ref.ref = d_h
                    person.set_death_ref(d_ref)

                # Burial Event & Cemetery Place
                cem = str(rec.get("cem_name") or rec.get("cemetery_name") or "").strip()
                city_val = str(rec.get("city") or "").strip()
                state_val = str(rec.get("state") or "").strip()

                bur_evt = Event()
                bur_evt.set_type(EventType(EventType.BURIAL))
                if not d_date.is_empty():
                    bur_evt.set_date_object(d_date)

                pl_h = get_or_create_place(cem, city_val, state_val)
                if pl_h:
                    bur_evt.set_place_handle(pl_h)

                # Plot details as attributes on Burial Event
                sec = str(rec.get("section_id") or "").strip()
                row = str(rec.get("row_num") or "").strip()
                site = str(rec.get("site_num") or "").strip()
                plot_parts = []
                if sec:
                    plot_parts.append(f"Section {sec}")
                    sec_attr = Attribute()
                    sec_attr.set_type(
                        AttributeType((AttributeType.CUSTOM, "Cemetery Section"))
                    )
                    sec_attr.set_value(sec)
                    bur_evt.add_attribute(sec_attr)
                if row:
                    plot_parts.append(f"Row {row}")
                    row_attr = Attribute()
                    row_attr.set_type(
                        AttributeType((AttributeType.CUSTOM, "Cemetery Row"))
                    )
                    row_attr.set_value(row)
                    bur_evt.add_attribute(row_attr)
                if site:
                    plot_parts.append(f"Site {site}")
                    site_attr = Attribute()
                    site_attr.set_type(
                        AttributeType((AttributeType.CUSTOM, "Cemetery Site"))
                    )
                    site_attr.set_value(site)
                    bur_evt.add_attribute(site_attr)

                if plot_parts:
                    bur_evt.set_description(", ".join(plot_parts))

                bur_evt.add_citation(cit_handle)
                bur_h = source_db.add_event(bur_evt, trans)
                bur_ref = EventRef()
                bur_ref.ref = bur_h
                person.add_event_ref(bur_ref)

                # Military Service Event / Attributes
                branch = str(
                    rec.get("branch") or rec.get("service_branch") or ""
                ).strip()
                rank = str(rec.get("rank") or "").strip()
                war = str(rec.get("war") or rec.get("war_era") or "").strip()

                if branch or rank or war:
                    mil_evt = Event()
                    mil_evt.set_type(EventType(EventType.MILITARY_SERV))
                    desc_parts = [p for p in (rank, branch, war) if p]
                    mil_evt.set_description(" - ".join(desc_parts))
                    mil_evt.add_citation(cit_handle)
                    mil_h = source_db.add_event(mil_evt, trans)
                    mref = EventRef()
                    mref.ref = mil_h
                    person.add_event_ref(mref)

                # Attributes & URLs on Person
                if dec_id:
                    attr = Attribute()
                    attr.set_type(
                        AttributeType((AttributeType.CUSTOM, VA_ID_ATTRIBUTE))
                    )
                    attr.set_value(dec_id)
                    person.add_attribute(attr)

                    ext_url = Url()
                    ext_url.set_path(
                        f"https://gravelocator.cem.va.gov/index.html?cemetery=&id={quote(dec_id)}"
                    )
                    ext_url.set_description(f"VA Gravesite Locator ID {dec_id}")
                    person.add_url(ext_url)

                p_handle = source_db.add_person(person, trans)
                person.handle = p_handle
                persons_created.append(person)

        display_name = f"VA Open Data: {self.context.get('last_name') or 'Burials'}"
        self.context["source_title"] = display_name
        self.context["gedcom_path"] = display_name
        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply resolutions and preserve VA Decedent ID on target person."""
        applied = super()._apply(**kwargs)

        target_person_handle = kwargs.get("target_person_handle")
        source_person_handle = kwargs.get("source_person_handle")

        if applied and target_person_handle and source_person_handle:
            source_db = self.context.get("source_db")
            if source_db:
                s_p = source_db.get_person_from_handle(source_person_handle)
                t_p = self.db.get_person_from_handle(target_person_handle)
                if s_p and t_p:
                    dec_id = get_va_decedent_id(s_p)
                    if dec_id:
                        with DbTxn(_("Store VA Decedent ID"), self.db) as trans:
                            found = False
                            for a in t_p.get_attribute_list():
                                if str(a.get_type()) == VA_ID_ATTRIBUTE:
                                    a.set_value(dec_id)
                                    found = True
                                    break
                            if not found:
                                new_attr = Attribute()
                                new_attr.set_type(
                                    AttributeType(
                                        (AttributeType.CUSTOM, VA_ID_ATTRIBUTE)
                                    )
                                )
                                new_attr.set_value(dec_id)
                                t_p.add_attribute(new_attr)

                            # Ensure canonical URL
                            url_target = f"https://gravelocator.cem.va.gov/index.html?cemetery=&id={quote(dec_id)}"
                            has_url = any(
                                u.get_path() == url_target for u in t_p.get_url_list()
                            )
                            if not has_url:
                                u_obj = Url()
                                u_obj.set_path(url_target)
                                u_obj.set_description(
                                    f"VA Gravesite Locator ID {dec_id}"
                                )
                                t_p.add_url(u_obj)

                            self.db.commit_person(t_p, trans)

        return applied
