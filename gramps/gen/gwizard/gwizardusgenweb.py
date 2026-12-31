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
USGenWeb cemetery transcriptions and county records implementation of the
GWizard import and merge framework.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import hashlib
from html.parser import HTMLParser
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
    Note,
    NoteType,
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

USGENWEB_REPOSITORY_NAME = "The USGenWeb Project"
USGENWEB_SOURCE_TITLE = "USGenWeb Cemetery Inscriptions and Records"
USGENWEB_SOURCE_AUTHOR = "The USGenWeb Project Volunteers"
USGENWEB_SITE_URL = "https://www.usgenweb.org"
USGENWEB_ID_ATTRIBUTE = "USGenWeb ID"

_USGENWEB_URL_RE = re.compile(
    r"(?:usgenweb|pagenweb|wvgenweb|ohgenweb|ilgenweb|mogenweb|ksgenweb|mngenweb)\.org",
    re.IGNORECASE,
)

# Standard County URL templates for focal states
COUNTY_URL_PATTERNS: dict[str, str] = {
    "PA": "https://www.pagenweb.org/~{county}/cemetery/",
    "WV": "https://www.wvgenweb.org/{county}/cemetery/",
    "OH": "https://www.ohgenweb.org/{county}/cemeteries/",
    "IL": "https://www.ilgenweb.org/{county}/cemeteries.html",
    "MO": "https://www.mogenweb.org/{county}/cemeteries.htm",
    "KS": "https://www.ksgenweb.org/{county}/cemetery/",
    "MN": "https://www.mngenweb.org/{county}/cemeteries/",
}


# ------------------------------------------------------------
#
# Identifier helpers
#
# ------------------------------------------------------------
def is_usgenweb_id(value: str) -> bool:
    """Check if value is a USGenWeb record ID or URL."""
    val = (value or "").strip()
    return val.startswith("usgw:") or bool(_USGENWEB_URL_RE.search(val))


def extract_usgenweb_id(text: str) -> str | None:
    """Extract a USGenWeb identifier or canonical URL."""
    val = (text or "").strip()
    if val.startswith("usgw:"):
        return val

    m = re.search(r"https?://[^\s\"'<>]+genweb\.org[^\s\"'<>]*", val, re.IGNORECASE)
    if m:
        url = m.group(0).rstrip(".,;")
        parsed = urlparse(url)
        path_frag = (parsed.netloc + parsed.path).strip("/")
        return f"usgw:{path_frag}"

    m_id = re.search(
        r"\bUSGenWeb\s*(?:ID|#|Record)?\s*[:#]?\s*([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+)\b",
        val,
        re.IGNORECASE,
    )
    if m_id:
        return f"usgw:{m_id.group(1)}"

    return None


def get_usgenweb_id(person: Person) -> str | None:
    """Return the person's USGenWeb ID attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (USGENWEB_ID_ATTRIBUTE, "USGenWeb ID", "USGW ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def usgenweb_date_to_gramps(value: Any) -> Date:
    """Convert a cemetery date string into a Gramps Date."""
    date = Date()
    if not value:
        return date

    text = str(value).strip().strip(".,;")
    if not text or text.lower() in ("unknown", "unk", "?", "n/a"):
        return date

    # Formats: YYYY-MM-DD, MM/DD/YYYY, DD Mon YYYY, YYYY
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

    m_yr = re.match(r"^\b(\d{4})\b$", text)
    if m_yr:
        date.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, int(m_yr.group(1)), False))
        return date

    parsed = dateparser.parse(text)
    if not parsed.is_empty():
        return parsed

    return date


# ------------------------------------------------------------
#
# HTML Cemetery Table Parser
#
# ------------------------------------------------------------
class _HTMLTableExtractor(HTMLParser):
    """Simple HTML table parser for static transcription tables."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._current_row: list[str] = []
        self._current_cell: list[str] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l == "tr":
            self._current_row = []
        elif tag_l in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("td", "th") and self._in_cell:
            self._in_cell = False
            cell_text = " ".join("".join(self._current_cell).split())
            self._current_row.append(cell_text)
        elif tag_l == "tr":
            if self._current_row:
                self.rows.append(self._current_row)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._current_cell.append(data)


def parse_cemetery_html(
    html_text: str,
    source_url: str = "",
    default_cemetery: str = "",
    county: str = "",
    state: str = "",
) -> list[dict[str, Any]]:
    """
    Parse static HTML table or delimited text into structured burial entries.
    """
    if not html_text:
        return []

    parser = _HTMLTableExtractor()
    try:
        parser.feed(html_text)
    except Exception as err:
        LOG.warning("HTML parser error on cemetery page: %s", err)

    records: list[dict[str, Any]] = []

    if parser.rows:
        header_idx: dict[str, int] = {}
        first_row = [c.lower() for c in parser.rows[0]]

        # Detect columns
        for idx, col in enumerate(first_row):
            if any(k in col for k in ("name", "deceased", "person")):
                header_idx.setdefault("name", idx)
            elif any(k in col for k in ("last", "surname")):
                header_idx.setdefault("last", idx)
            elif any(k in col for k in ("first", "given")):
                header_idx.setdefault("first", idx)
            elif any(k in col for k in ("birth", "born", "b.")):
                header_idx.setdefault("birth", idx)
            elif any(k in col for k in ("death", "died", "d.")):
                header_idx.setdefault("death", idx)
            elif any(k in col for k in ("cemeter", "burial", "place")):
                header_idx.setdefault("cemetery", idx)
            elif any(
                k in col
                for k in ("inscript", "epitaph", "remark", "note", "military", "war")
            ):
                header_idx.setdefault("notes", idx)

        data_rows = parser.rows[1:] if header_idx else parser.rows

        for row in data_rows:
            if not row or len(row) < 2:
                continue

            name_val = ""
            last_val = ""
            first_val = ""
            b_val = ""
            d_val = ""
            cem_val = default_cemetery
            note_val = ""

            if header_idx:
                if "name" in header_idx and header_idx["name"] < len(row):
                    name_val = row[header_idx["name"]]
                if "last" in header_idx and header_idx["last"] < len(row):
                    last_val = row[header_idx["last"]]
                if "first" in header_idx and header_idx["first"] < len(row):
                    first_val = row[header_idx["first"]]
                if "birth" in header_idx and header_idx["birth"] < len(row):
                    b_val = row[header_idx["birth"]]
                if "death" in header_idx and header_idx["death"] < len(row):
                    d_val = row[header_idx["death"]]
                if "cemetery" in header_idx and header_idx["cemetery"] < len(row):
                    cem_val = row[header_idx["cemetery"]] or default_cemetery
                if "notes" in header_idx and header_idx["notes"] < len(row):
                    note_val = row[header_idx["notes"]]
            else:
                # Heuristic mapping for unlabeled 3-5 column rows
                name_val = row[0]
                if len(row) >= 3:
                    b_val = row[1]
                    d_val = row[2]
                if len(row) >= 4:
                    note_val = row[3]

            if not last_val and not first_val and name_val:
                if "," in name_val:
                    p = [x.strip() for x in name_val.split(",", 1)]
                    last_val, first_val = p[0], p[1]
                else:
                    parts = name_val.split()
                    if len(parts) > 1:
                        first_val, last_val = " ".join(parts[:-1]), parts[-1]
                    else:
                        last_val = name_val

            if not last_val and not first_val:
                continue

            rec_id_base = f"{source_url}|{last_val}|{first_val}|{d_val}".encode("utf-8")
            rec_id = hashlib.sha1(rec_id_base).hexdigest()[:12]

            records.append(
                {
                    "identifier": f"usgw:{rec_id}",
                    "surname": last_val,
                    "given_name": first_val,
                    "birth_date": b_val,
                    "death_date": d_val,
                    "cemetery_name": cem_val or default_cemetery or "Cemetery",
                    "inscription": note_val,
                    "county": county,
                    "state": state,
                    "url": source_url,
                }
            )

    return records


# ------------------------------------------------------------
#
# USGenWebInterface
#
# ------------------------------------------------------------
class USGenWebInterface:
    """Client for querying county-level USGenWeb cemetery archives."""

    def __init__(self, verify_ssl: bool | str | None = None) -> None:
        """Initialize the USGenWeb client."""
        self.headers = {
            "User-Agent": "Gramps-GWizard-USGenWeb/1.0",
            "Accept": "text/html,application/xhtml+xml,text/plain",
        }
        self.verify_ssl = verify_ssl if verify_ssl is not None else True

    @staticmethod
    def get_county_url(county: str, state: str) -> str:
        """Return the default county USGenWeb cemetery portal URL."""
        st = (state or "").strip().upper()
        c_clean = (
            re.sub(r"\s+county\b", "", county or "", flags=re.IGNORECASE)
            .strip()
            .lower()
        )
        c_slug = re.sub(r"[^a-z0-9]", "", c_clean)

        tmpl = COUNTY_URL_PATTERNS.get(st)
        if tmpl and c_slug:
            return tmpl.format(county=c_slug)

        return (
            f"https://www.usgenweb.org/{st.lower()}/{c_slug}/"
            if st and c_slug
            else USGENWEB_SITE_URL
        )

    def fetch_page(self, url: str, timeout: int = 15) -> str:
        """Fetch raw HTML or text from a county USGenWeb page."""
        import requests

        try:
            resp = requests.get(
                url, headers=self.headers, timeout=timeout, verify=self.verify_ssl
            )
            if resp.status_code == 200:
                return resp.text
            failure = search_failure("USGenWeb", status=resp.status_code)
            if failure:
                raise failure
        except Exception as err:
            LOG.warning("Failed to fetch USGenWeb page %s: %s", url, err)
            raise
        return ""

    def search_county_records(
        self,
        surname: str = "",
        given_name: str = "",
        state: str = "",
        county: str = "",
        url: str = "",
        page_html: str = "",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Search and parse records for a given county."""
        target_url = url or self.get_county_url(county, state)
        html = page_html
        if not html and target_url and target_url != USGENWEB_SITE_URL:
            try:
                html = self.fetch_page(target_url)
            except Exception:
                html = ""

        all_records = parse_cemetery_html(
            html, source_url=target_url, county=county, state=state
        )

        # Filter by surname/given_name if requested
        filtered = []
        s_clean = surname.strip().lower()
        g_clean = given_name.strip().lower()

        for r in all_records:
            r_surn = str(r.get("surname") or "").lower()
            r_given = str(r.get("given_name") or "").lower()

            if s_clean and s_clean not in r_surn:
                continue
            if g_clean and g_clean not in r_given:
                continue
            filtered.append(r)
            if len(filtered) >= limit:
                break

        return filtered if (s_clean or g_clean) else all_records[:limit]

    @staticmethod
    def detect_tree_counties(
        db: DbWriteBase, target_handle: PersonHandle | None = None
    ) -> list[tuple[str, str]]:
        """Detect (county, state) pairs from places referenced in the tree."""
        found: set[tuple[str, str]] = set()

        def inspect_place_handle(pl_handle: str | None) -> None:
            if not pl_handle:
                return
            pl = db.get_place_from_handle(pl_handle)
            if not pl:
                return
            county_name = ""
            state_name = ""

            curr: Place | None = pl
            while curr:
                ptype = curr.get_type()
                pname = curr.get_name().get_value()
                if ptype == PlaceType.COUNTY or "county" in pname.lower():
                    clean_c = re.sub(
                        r"\s+county\b", "", pname, flags=re.IGNORECASE
                    ).strip()
                    if not county_name:
                        county_name = clean_c
                elif ptype == PlaceType.STATE or len(pname.strip()) == 2:
                    if not state_name:
                        state_name = pname.strip()

                refs = curr.get_placeref_list()
                if refs:
                    curr = db.get_place_from_handle(refs[0].ref)
                else:
                    curr = None

            if county_name and state_name:
                found.add((county_name.title(), state_name.upper()))

        if target_handle:
            person = db.get_person_from_handle(target_handle)
            if person:
                for ev_ref in person.get_event_ref_list():
                    ev = db.get_event_from_handle(ev_ref.ref)
                    if ev:
                        inspect_place_handle(ev.get_place_handle())
        else:
            for pl_h in db.iter_place_handles():
                inspect_place_handle(pl_h)
                if len(found) >= 20:
                    break

        return sorted(list(found))


# ------------------------------------------------------------
#
# USGenWebGWizard
#
# ------------------------------------------------------------
class USGenWebGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging USGenWeb county cemetery
    inscriptions into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the USGenWebGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the USGenWeb query."""
        surname = str(kwargs.get("surname", "") or kwargs.get("last_name", "")).strip()
        records_data = kwargs.get("records_data")
        page_html = kwargs.get("page_html")
        page_url = str(kwargs.get("page_url", "") or kwargs.get("url", "")).strip()

        if not surname and records_data is None and not page_html and not page_url:
            LOG.error(
                "A surname, records data, or county page URL is required for USGenWeb merge."
            )
            return False

        self.context["surname"] = surname
        self.context["given_name"] = str(
            kwargs.get("given_name", "") or kwargs.get("first_name", "")
        ).strip()
        self.context["county"] = str(kwargs.get("county", "")).strip()
        self.context["state"] = str(kwargs.get("state", "")).strip()
        self.context["page_url"] = page_url
        self.context["page_html"] = page_html
        self.context["client"] = kwargs.get("client")
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load cemetery records into an in-memory staging database."""
        client: USGenWebInterface = self.context.get("client") or USGenWebInterface()

        records: list[dict[str, Any]] = []
        preloaded = self.context.get("records_data")

        if preloaded is not None:
            if isinstance(preloaded, list):
                records = preloaded
            elif isinstance(preloaded, dict):
                records = [preloaded]
        else:
            records = client.search_county_records(
                surname=self.context.get("surname", ""),
                given_name=self.context.get("given_name", ""),
                state=self.context.get("state", ""),
                county=self.context.get("county", ""),
                url=self.context.get("page_url", ""),
                page_html=self.context.get("page_html", ""),
                limit=50,
            )

        source_db = make_database("sqlite")
        source_db.load(":memory:")
        self.incoming_db = source_db
        self.context["source_db"] = source_db
        persons_created: list[Person] = []

        with DbTxn(_("Load USGenWeb Records"), source_db) as trans:
            # Shared Repository
            repo = Repository()
            repo.set_name(USGENWEB_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            url_obj = Url()
            url_obj.set_path(USGENWEB_SITE_URL)
            url_obj.set_description(USGENWEB_REPOSITORY_NAME)
            repo.add_url(url_obj)
            repo_handle = source_db.add_repository(repo, trans)

            # Shared Source
            st = self.context.get("state") or ""
            co = self.context.get("county") or ""
            source_title = (
                f"{co} County, {st} Cemetery Inscriptions (USGenWeb)"
                if (co and st)
                else USGENWEB_SOURCE_TITLE
            )

            source = Source()
            source.set_title(source_title)
            source.set_author(USGENWEB_SOURCE_AUTHOR)
            r_ref = RepoRef()
            r_ref.ref = repo_handle
            source.add_repo_reference(r_ref)
            source_handle = source_db.add_source(source, trans)

            place_cache: dict[str, str] = {}

            def get_or_create_place_hierarchy(
                cemetery: str, county_name: str, state_name: str
            ) -> str | None:
                key = f"{cemetery}|{county_name}|{state_name}".strip()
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
                if state_name:
                    for pl_h in source_db.iter_place_handles():
                        pl = source_db.get_place_from_handle(pl_h)
                        if (
                            pl
                            and pl.get_type() == PlaceType.STATE
                            and pl.get_name().get_value() == state_name
                        ):
                            st_h = pl_h
                            break
                    if not st_h:
                        st_p = Place()
                        st_p.set_type(PlaceType(PlaceType.STATE))
                        st_pn = PlaceName()
                        st_pn.set_value(state_name)
                        st_p.set_name(st_pn)
                        if us_h:
                            pref = PlaceRef()
                            pref.ref = us_h
                            st_p.set_placeref_list([pref])
                        st_h = source_db.add_place(st_p, trans)

                # County
                co_h: str | None = None
                if county_name:
                    c_display = (
                        f"{county_name} County"
                        if "county" not in county_name.lower()
                        else county_name
                    )
                    for pl_h in source_db.iter_place_handles():
                        pl = source_db.get_place_from_handle(pl_h)
                        if (
                            pl
                            and pl.get_type() == PlaceType.COUNTY
                            and pl.get_name().get_value() == c_display
                        ):
                            co_h = pl_h
                            break
                    if not co_h:
                        co_p = Place()
                        co_p.set_type(PlaceType(PlaceType.COUNTY))
                        co_pn = PlaceName()
                        co_pn.set_value(c_display)
                        co_p.set_name(co_pn)
                        if st_h:
                            pref = PlaceRef()
                            pref.ref = st_h
                            co_p.set_placeref_list([pref])
                        co_h = source_db.add_place(co_p, trans)

                # Cemetery
                cem_p = Place()
                cem_p.set_type(PlaceType((PlaceType.CUSTOM, "Cemetery")))
                cem_pn = PlaceName()
                cem_pn.set_value(cemetery or "Cemetery")
                cem_p.set_name(cem_pn)
                enclosing = co_h or st_h or us_h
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

                given = str(rec.get("given_name") or "").strip()
                surn = str(rec.get("surname") or "").strip()

                name_obj.set_first_name(given)
                if surn:
                    s_obj = Surname()
                    s_obj.set_surname(surn)
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                # Citation
                ident = str(rec.get("identifier") or "").strip()
                page_url = str(rec.get("url") or "").strip()
                citation = Citation()
                citation.set_reference_handle(source_handle)
                citation.set_page(page_url or ident or _("County Transcription"))
                citation.set_date_object(Today())
                cit_handle = source_db.add_citation(citation, trans)
                person.add_citation(cit_handle)

                # Inscription Note
                inscr = str(rec.get("inscription") or "").strip()
                if inscr:
                    note = Note()
                    note.set_type(NoteType(NoteType.TRANSCRIPT))
                    note.set(inscr)
                    note_h = source_db.add_note(note, trans)
                    citation.add_note(note_h)
                    source_db.commit_citation(citation, trans)

                # Birth Event
                b_date = usgenweb_date_to_gramps(rec.get("birth_date"))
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
                d_date = usgenweb_date_to_gramps(rec.get("death_date"))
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
                cem_name = str(rec.get("cemetery_name") or "").strip()
                co_val = str(rec.get("county") or "").strip()
                st_val = str(rec.get("state") or "").strip()

                bur_evt = Event()
                bur_evt.set_type(EventType(EventType.BURIAL))
                if not d_date.is_empty():
                    bur_evt.set_date_object(d_date)

                pl_h = get_or_create_place_hierarchy(cem_name, co_val, st_val)
                if pl_h:
                    bur_evt.set_place_handle(pl_h)
                bur_evt.add_citation(cit_handle)
                bur_h = source_db.add_event(bur_evt, trans)
                bur_ref = EventRef()
                bur_ref.ref = bur_h
                person.add_event_ref(bur_ref)

                # ID and URL attributes
                if ident:
                    attr = Attribute()
                    attr.set_type(
                        AttributeType((AttributeType.CUSTOM, USGENWEB_ID_ATTRIBUTE))
                    )
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if page_url:
                    u_obj = Url()
                    u_obj.set_path(page_url)
                    u_obj.set_description(_("USGenWeb Cemetery Record"))
                    person.add_url(u_obj)

                p_handle = source_db.add_person(person, trans)
                person.handle = p_handle
                persons_created.append(person)

        display_name = f"USGenWeb: {self.context.get('surname') or 'Cemeteries'}"
        self.context["source_title"] = display_name
        self.context["gedcom_path"] = display_name
        return persons_created

    def _apply(self, **kwargs: Any) -> bool:
        """Apply resolutions and preserve USGenWeb ID and URLs."""
        applied = super()._apply(**kwargs)

        target_person_handle = kwargs.get("target_person_handle")
        source_person_handle = kwargs.get("source_person_handle")

        if applied and target_person_handle and source_person_handle:
            source_db = self.context.get("source_db")
            if source_db:
                s_p = source_db.get_person_from_handle(source_person_handle)
                t_p = self.db.get_person_from_handle(target_person_handle)
                if s_p and t_p:
                    gw_id = get_usgenweb_id(s_p)
                    if gw_id:
                        with DbTxn(_("Store USGenWeb ID"), self.db) as trans:
                            found = False
                            for a in t_p.get_attribute_list():
                                if str(a.get_type()) == USGENWEB_ID_ATTRIBUTE:
                                    a.set_value(gw_id)
                                    found = True
                                    break
                            if not found:
                                new_attr = Attribute()
                                new_attr.set_type(
                                    AttributeType(
                                        (AttributeType.CUSTOM, USGENWEB_ID_ATTRIBUTE)
                                    )
                                )
                                new_attr.set_value(gw_id)
                                t_p.add_attribute(new_attr)

                            # Copy URLs
                            for u in s_p.get_url_list():
                                if not any(
                                    tu.get_path() == u.get_path()
                                    for tu in t_p.get_url_list()
                                ):
                                    new_u = Url()
                                    new_u.set_path(u.get_path())
                                    new_u.set_description(u.get_description())
                                    t_p.add_url(new_u)

                            self.db.commit_person(t_p, trans)

        return applied
