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
VA Nationwide Gravesite Locator (VA open data) implementation
of the GWizard import and merge framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import csv
import itertools
import json
import logging
import os
import re
from typing import Any, Iterable
from urllib.parse import quote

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
from .gwizardvaopendatanorm import US_STATE_NAMES, normalize_state

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

VA_REPOSITORY_NAME = "National Cemetery Administration (VA)"
VA_SOURCE_TITLE = "VA Nationwide Gravesite Locator"
VA_SOURCE_AUTHOR = "U.S. Department of Veterans Affairs"
VA_SITE_URL = "https://gravelocator.cem.va.gov"
VA_ID_ATTRIBUTE = "VA Decedent ID"
VA_ID_KEY = "va_decedent_id"  # Its row in the merge window.
# The VA's own copy of the Gravesite Locator's records, as open data.
VA_DATA_URL = "https://www.data.va.gov/resource/3u66-fxug.json"
# A birth or death year this far from the one searched for still matches.
YEAR_SPREAD = 2

_ID_REGEX = re.compile(r"^(?:VA-)?(\d{1,12})$", re.IGNORECASE)
_ID_IN_TEXT = (
    re.compile(r"data\.va\.gov/[^\s\"'<>]*[?&]decedent_id=(\d{1,12})\b", re.I),
    re.compile(r"\bDecedent\s+ID\s*[:#]?\s*(\d{1,12})\b", re.I),
)


# ------------------------------------------------------------
#
# Identifier helpers
#
# ------------------------------------------------------------
def is_va_decedent_id(value: str) -> bool:
    """Check if a string matches a VA decedent ID pattern."""
    val = (value or "").strip()
    return bool(_ID_REGEX.match(val))


def cited_va_decedent_ids(text: str) -> list[str]:
    """
    Return the decedent IDs a text names, by a record's address or as
    "Decedent ID 123". A number alone, or after "VA" (a Virginia ZIP code),
    is not one.
    """
    found: list[str] = []
    for regex in _ID_IN_TEXT:
        for key in regex.findall(text or ""):
            if key not in found:
                found.append(key)
    return found


def extract_va_decedent_id(text: str) -> str | None:
    """Return the decedent ID in what a user typed: a number, or an address."""
    match = _ID_REGEX.match((text or "").strip())
    if match:
        return match.group(1)
    return next(iter(cited_va_decedent_ids(text)), None)


def va_record_url(decedent_id: str) -> str:
    """Return the address of one record in the VA's open data."""
    return f"{VA_DATA_URL}?decedent_id={quote(decedent_id)}" if decedent_id else ""


# ------------------------------------------------------------
#
# Record helpers
#
# ------------------------------------------------------------
def record_text(record: dict[str, Any], *fields: str) -> str:
    """Return the first of these fields of a record that has text."""
    for name in fields:
        text = " ".join(str(record.get(name) or "").split())
        if text:
            return text
    return ""


def is_veteran(record: dict[str, Any]) -> bool:
    """
    Return True when the person buried is the veteran. A wife's or child's
    record gives the branch, rank and war of the veteran it is filed under.
    """
    relationship = record_text(record, "relationship").casefold()
    if relationship:
        return "veteran" in relationship
    buried = [record_text(record, f"d_{part}_name") for part in ("first", "last")]
    veteran = [record_text(record, f"v_{part}_name") for part in ("first", "last")]
    return all(buried) and buried == veteran


def service_text(record: dict[str, Any]) -> str:
    """Return the veteran's rank, branch and war."""
    return " - ".join(
        text
        for text in (
            record_text(record, "rank"),
            record_text(record, "branch", "service_branch"),
            record_text(record, "war", "war_era"),
        )
        if text
    )


def relationship_text(record: dict[str, Any]) -> str:
    """Return how the person buried is related to the veteran."""
    relationship = record_text(record, "relationship")
    if is_veteran(record):
        return relationship or _("Veteran")
    veteran = " ".join(
        text
        for text in (
            record_text(record, "v_first_name"),
            record_text(record, "v_mid_name"),
            record_text(record, "v_last_name"),
            record_text(record, "v_suffix"),
        )
        if text
    )
    if not veteran:
        return relationship
    return _("%(relationship)s of %(veteran)s") % {
        "relationship": relationship or _("Relative"),
        "veteran": veteran,
    }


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
    """
    Client for the VA's open data copy of the Gravesite Locator (a Socrata
    dataset, searched with its SoQL language), and for a downloaded copy.
    """

    DEFAULT_BASE_URL = VA_DATA_URL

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

    def build_where(
        self,
        last_name: str = "",
        first_name: str = "",
        state: str = "",
        birth_year: int | str | None = None,
        death_year: int | str | None = None,
        decedent_id: str | int | None = None,
    ) -> str:
        """
        Return the SoQL condition for a search. ``last_name`` may list
        several, separated by commas (a maiden and a married name). A record
        without one of the dates is still found by the other.
        """
        if decedent_id:
            clean_id = extract_va_decedent_id(str(decedent_id))
            if not clean_id:
                raise search_failure(
                    VA_SOURCE_TITLE,
                    message=_("%s is not a decedent ID: it is a number.") % decedent_id,
                )
            return f"decedent_id='{clean_id}'"

        clauses: list[str] = []
        names: list[str] = []
        for name in last_name.split(","):
            upper = " ".join(name.upper().split())
            # O'Brien is also written OBRIEN.
            for spelling in (upper, upper.replace("'", "")):
                if spelling and spelling not in names:
                    names.append(spelling)
        if names:
            clauses.append(f"upper(d_last_name) in ({', '.join(map(_quoted, names))})")
        if first_name.strip():
            first = re.sub(r"[%_]", "", first_name.strip().upper())
            clauses.append(f"upper(d_first_name) like {_quoted(first + '%')}")
        states = [normalize_state(part) for part in state.split(",") if part.strip()]
        if states:
            clauses.append(f"state in ({', '.join(map(_quoted, states))})")

        dated = [
            (column, _years_clause(column, int(str(year).strip())))
            for column, year in (
                ("d_birth_date", birth_year),
                ("d_death_date", death_year),
            )
            if re.fullmatch(r"\d{4}", str(year or "").strip())
        ]
        if len(dated) == 1:
            clauses.append(dated[0][1])
        elif dated:
            clauses.extend(f"({clause} OR {col} IS NULL)" for col, clause in dated)
            clauses.append("(d_birth_date IS NOT NULL OR d_death_date IS NOT NULL)")
        return " AND ".join(clauses)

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
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Search the VA's burial records.

        :raises RuntimeError: when the site did not answer properly, so that
            a failed search is never taken for one that found nothing.
        """
        import requests

        params: dict[str, str] = {
            "$where": self.build_where(
                last_name=last_name,
                first_name=first_name,
                state=state,
                birth_year=birth_year,
                death_year=death_year,
                decedent_id=decedent_id,
            ),
            "$limit": str(limit),
        }
        if not params["$where"]:
            return []
        if offset:
            params["$offset"] = str(offset)
        try:
            resp = requests.get(
                self.base_url,
                headers=self.headers,
                params=params,
                verify=self.verify_ssl,
                timeout=timeout,
            )
        except Exception as err:
            raise search_failure(VA_SOURCE_TITLE, err=err) from err
        if resp.status_code != 200:
            raise search_failure(VA_SOURCE_TITLE, status=resp.status_code)
        try:
            data = resp.json()
        except ValueError as err:
            raise search_failure(VA_SOURCE_TITLE, err=err) from err
        if not isinstance(data, list):
            raise search_failure(
                VA_SOURCE_TITLE,
                message=_("%s sent an answer that is not a list of records.")
                % VA_SOURCE_TITLE,
            )
        return [record for record in data if isinstance(record, dict)]

    def get_record(
        self, decedent_id: str | int, timeout: int = 15
    ) -> dict[str, Any] | None:
        """Fetch a single VA record by decedent_id."""
        records = self.search_records(decedent_id=decedent_id, limit=1, timeout=timeout)
        if records:
            return records[0]
        return None

    @staticmethod
    def load_file(
        file_path: str,
        limit: int = 5000,
        last_name: str = "",
        first_name: str = "",
        birth_year: int | str | None = None,
        death_year: int | str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Return the records of a downloaded copy of the data (CSV or JSON)
        that match, up to ``limit``. The whole file is read, since the full
        copy has over eight million records in no useful order.

        :raises RuntimeError: when the file cannot be read.
        """
        names = {_letters(name) for name in last_name.split(",") if _letters(name)}
        first = _letters(first_name)
        years = [
            (fields, int(str(year)))
            for fields, year in (
                (("d_birth_date", "birth_date"), birth_year),
                (("d_death_date", "death_date"), death_year),
            )
            if re.fullmatch(r"\d{4}", str(year or "").strip())
        ]

        def wanted(record: dict[str, Any]) -> bool:
            """Return True when a record matches the name and the years."""
            if names and _letters(record_text(record, "d_last_name")) not in names:
                return False
            if not _letters(record_text(record, "d_first_name")).startswith(first):
                return False
            for fields, year in years:
                date = va_date_to_gramps(record_text(record, *fields))
                if date.get_year() and abs(date.get_year() - year) > YEAR_SPREAD:
                    return False
            return True

        results: list[dict[str, Any]] = []
        try:
            if os.path.splitext(file_path)[1].lower() == ".csv":
                with open(
                    file_path, "r", encoding="utf-8-sig", errors="replace", newline=""
                ) as f:
                    rows: Iterable[Any] = csv.DictReader(f)
                    results = list(itertools.islice(filter(wanted, rows), limit))
            else:
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    data = json.load(f)
                if isinstance(data, dict) and "features" in data:
                    data = [item.get("properties") or {} for item in data["features"]]
                rows = [row for row in data if isinstance(row, dict)]
                results = list(itertools.islice(filter(wanted, rows), limit))
        except (OSError, ValueError, csv.Error) as err:
            raise RuntimeError(
                _("Could not read %(file)s: %(error)s")
                % {"file": file_path, "error": err}
            ) from err
        return results


def _quoted(text: str) -> str:
    """Return a text as SoQL writes it."""
    return "'%s'" % text.replace("'", "''")


def _letters(text: str) -> str:
    """Return a name for comparing: upper case letters only."""
    return "".join(char for char in text.upper() if char.isalpha())


def _years_clause(column: str, year: int) -> str:
    """Return the condition for a date (text, MM/DD/YYYY) near a year."""
    years = range(year - YEAR_SPREAD, year + YEAR_SPREAD + 1)
    return "(%s)" % " OR ".join(f"{column} like '%{near}'" for near in years)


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

        if (
            not query
            and records_data is None
            and not file_path
            and not last_name
            and not kwargs.get("decedent_id")
        ):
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
            records = client.load_file(
                file_path,
                last_name=self.context.get("last_name", ""),
                first_name=self.context.get("first_name", ""),
                birth_year=self.context.get("birth_year"),
                death_year=self.context.get("death_year"),
            )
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

                # Country: every state the data names by a US code.
                us_h: str | None = None
                if normalize_state(state_val) in US_STATE_NAMES:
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
                state_val = US_STATE_NAMES.get(normalize_state(state_val), state_val)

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
                enclosing = city_h or st_h or us_h
                if not cemetery:
                    if enclosing:
                        place_cache[key] = enclosing
                    return enclosing
                cem_p = Place()
                cem_p.set_type(PlaceType((PlaceType.CUSTOM, "Cemetery")))
                cem_pn = PlaceName()
                cem_pn.set_value(cemetery)
                cem_p.set_name(cem_pn)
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
                name_obj.set_suffix(record_text(rec, "d_suffix"))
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

                if not is_veteran(rec) and relationship_text(rec):
                    plot_parts.append(relationship_text(rec))
                if plot_parts:
                    bur_evt.set_description(", ".join(plot_parts))

                bur_evt.add_citation(cit_handle)
                bur_h = source_db.add_event(bur_evt, trans)
                bur_ref = EventRef()
                bur_ref.ref = bur_h
                person.add_event_ref(bur_ref)

                # Military service, when it is this person's and not the
                # veteran's they are buried with.
                service = service_text(rec)
                if service and is_veteran(rec):
                    mil_evt = Event()
                    mil_evt.set_type(EventType(EventType.MILITARY_SERV))
                    mil_evt.set_description(service)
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
                    ext_url.set_path(va_record_url(dec_id))
                    ext_url.set_description(f"VA Gravesite Locator ID {dec_id}")
                    person.add_url(ext_url)

                p_handle = source_db.add_person(person, trans)
                person.handle = p_handle
                persons_created.append(person)

        self.context["source_title"] = VA_SOURCE_TITLE
        self.context["gedcom_path"] = VA_SOURCE_TITLE
        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply the resolutions, with the decedent ID when its row is chosen."""
        return self.apply_with_id(VA_ID_KEY, VA_ID_ATTRIBUTE, **kwargs)
