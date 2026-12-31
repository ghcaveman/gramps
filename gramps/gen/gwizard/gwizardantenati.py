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
Portale Antenati (Italian State Archives) implementation of the GWizard import framework.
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
from urllib.parse import quote, urlencode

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
    Place,
    PlaceName,
    Attribute,
    AttributeType,
    Url,
    Date,
)
from gramps.gen.lib.date import Today
from gramps.gen.const import GRAMPS_LOCALE as glocale
from .gwizardantenatimatch import extract_year_from_record, record_kind
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext

ANTENATI_REPOSITORY_NAME = "Portale Antenati (Archivi di Stato Italiani)"
ANTENATI_SOURCE_TITLE = "Portale Antenati - Registri dello Stato Civile"
ANTENATI_ID_ATTRIBUTE = "Antenati ARK"
ANTENATI_SITE_URL = "https://antenati.cultura.gov.it"

# Antenati's own ARKs ("ark:/12657/an_ua19944535", with a second part for one
# page of a register). Other archives, such as FamilySearch, have ARKs too.
_ARK_REGEX = re.compile(
    r"ark:/(12657|12648)/([a-zA-Z0-9_-]+(?:/(?!manifest\b)[a-zA-Z0-9_-]+)?)",
    re.IGNORECASE,
)

# Why the Multi-Archive scans cannot use this source.
NO_SEARCH_TEXT = _(
    "Portale Antenati can only be searched in a web browser. Use Open Search "
    "to search it, then add the record you find by its link."
)


def is_antenati_ark(value: str) -> bool:
    """Check if a string matches a Portale Antenati ARK identifier."""
    val = (value or "").strip()
    return bool(_ARK_REGEX.search(val))


def extract_antenati_ark(text: str) -> str | None:
    """Extract a Portale Antenati ARK identifier from a string or URL."""
    val = (text or "").strip()
    match = _ARK_REGEX.search(val)
    if match:
        return f"ark:/{match.group(1)}/{match.group(2)}"
    return None


def get_antenati_ark(person: Person) -> str | None:
    """Return the person's Antenati ARK attribute value if present."""
    for attr in person.get_attribute_list():
        attr_name = str(attr.get_type())
        if attr_name in (ANTENATI_ID_ATTRIBUTE, "Portale Antenati ID", "Antenati ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val
    return None


def antenati_date_to_gramps(value: Any) -> Date:
    """Convert an Antenati date representation to a Gramps Date."""
    date = Date()
    if not value:
        return date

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
# AntenatiInterface
#
# ------------------------------------------------------------
class AntenatiInterface:
    """
    URL builder for Portale Antenati.

    The site has no search service for programs, so searches are opened in the
    web browser (build_search_url) and the records found there are added by
    their links (record_from_link).
    """

    BASE_URL = "https://antenati.cultura.gov.it"
    SEARCH_NOMINATIVE_URL = "https://antenati.cultura.gov.it/search-nominative/"
    SEARCH_REGISTRY_URL = "https://antenati.cultura.gov.it/search-registry/"

    def __init__(self, base_url: str = BASE_URL) -> None:
        """Initialize the Antenati interface."""
        self.base_url = base_url.rstrip("/")
        self.search_url = f"{self.base_url}/search-nominative/"

    def build_search_url(
        self,
        cognome: str = "",
        nome: str = "",
        anno: int | None = None,
        tipologia: str = "",
        archivio: str = "",
        comune: str = "",
    ) -> str:
        """Generate the web search URL for Portale Antenati."""
        params: dict[str, str] = {}
        if cognome:
            params["cognome"] = cognome.strip()
        if nome:
            params["nome"] = nome.strip()
        if anno:
            params["anno"] = str(anno)
        if tipologia:
            params["tipologia"] = tipologia.strip()
        if archivio:
            params["archivio"] = archivio.strip()
        if comune:
            params["comune"] = comune.strip()

        qs = urlencode(params)
        return f"{self.search_url}?{qs}" if qs else self.search_url


def record_from_link(
    link: str,
    cognome: str = "",
    nome: str = "",
    anno: int | None = None,
    tipologia: str = "",
    comune: str = "",
) -> dict[str, Any]:
    """
    Return the record of an Antenati page found in the browser, described by
    what the user read on it. Raises ValueError when the link is not an
    Antenati ARK, so that nothing is cited that does not exist.
    """
    ark = extract_antenati_ark(link)
    if not ark:
        raise ValueError(
            _(
                "This is not the link of an Antenati record. It should have "
                "ark:/12657/ in it, as in %s"
            )
            % f"{ANTENATI_SITE_URL}/ark:/12657/an_ua19944535"
        )
    details = " ".join(part for part in (tipologia, str(anno or "")) if part)
    name = " ".join(part for part in (nome, cognome) if part)
    return {
        "title": " - ".join(part for part in (name, details) if part) or ark,
        "cognome": cognome,
        "nome": nome,
        "anno": anno,
        "tipologia": tipologia,
        "comune": comune,
        "identifier": ark,
        "url": f"{ANTENATI_SITE_URL}/{ark}",
    }


# ------------------------------------------------------------
#
# AntenatiGWizard
#
# ------------------------------------------------------------
class AntenatiGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging Portale Antenati
    civil registration records into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """Initialize the AntenatiGWizard."""
        super().__init__(db)

    def _connect(self, **kwargs: Any) -> bool:
        """Configure connection parameters for the Antenati query."""
        records_data = kwargs.get("records_data")
        if records_data is None:
            LOG.error("Records data is required for Antenati.")
            return False

        self.context["cognome"] = str(kwargs.get("cognome", "")).strip()
        self.context["nome"] = str(kwargs.get("nome", "")).strip()
        self.context["records_data"] = records_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """Load records from Antenati into an in-memory database."""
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

        with DbTxn(_("Load Antenati Records"), source_db) as trans:
            repo = Repository()
            repo.set_name(ANTENATI_REPOSITORY_NAME)
            repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
            url = Url()
            url.set_path(ANTENATI_SITE_URL)
            url.set_description(ANTENATI_REPOSITORY_NAME)
            repo.add_url(url)
            repo_handle = source_db.add_repository(repo, trans)

            source = Source()
            source.set_title(ANTENATI_SOURCE_TITLE)
            source.set_author(_("Ministero della Cultura - Direzione Generale Archivi"))
            ref = RepoRef()
            ref.ref = repo_handle
            source.add_repo_reference(ref)
            source_handle = source_db.add_source(source, trans)

            for rec in records:
                person = Person()
                name_obj = Name()

                nome = rec.get("nome") or rec.get("first_name") or ""
                cognome = rec.get("cognome") or rec.get("surname") or ""
                if not nome and not cognome:
                    nome = self.context.get("nome", "")
                    cognome = self.context.get("cognome", "")

                name_obj.set_first_name(str(nome).strip())
                if cognome:
                    s_obj = Surname()
                    s_obj.set_surname(str(cognome).strip())
                    name_obj.add_surname(s_obj)
                person.set_primary_name(name_obj)

                event = self._record_event(source_db, rec, trans)
                if event is not None:
                    eref = EventRef()
                    eref.ref = source_db.add_event(event, trans)
                    person.add_event_ref(eref)

                # Citation
                ident = str(rec.get("identifier") or rec.get("ark") or "")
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
                    attr.set_type(AttributeType(ANTENATI_ID_ATTRIBUTE))
                    attr.set_value(ident)
                    person.add_attribute(attr)

                if rec_url:
                    url_obj = Url()
                    url_obj.set_path(rec_url)
                    url_obj.set_description(_("Portale Antenati record"))
                    person.add_url(url_obj)

                source_db.add_person(person, trans)
                persons_created.append(person)

        return persons_created

    def _record_event(
        self, source_db: DbWriteBase, rec: dict[str, Any], trans: DbTxn
    ) -> Event | None:
        """Return the event a record is of, or None when nothing is known of it."""
        kind = record_kind(rec)
        year = extract_year_from_record(rec)
        comune = str(rec.get("comune") or "").strip()
        if not (kind or year or comune):
            return None
        event = Event()
        types = {
            "birth": EventType.BIRTH,
            "marriage": EventType.MARRIAGE,
            "death": EventType.DEATH,
        }
        if kind in types:
            event.set_type(EventType(types[kind]))
        else:
            event.set_type(EventType((EventType.CUSTOM, _("Civil record"))))
            event.set_description(str(rec.get("tipologia") or ""))
        if year:
            date = Date()
            date.set(calendar=Date.CAL_GREGORIAN, value=(0, 0, year[0], False))
            event.set_date_object(date)
        if comune:
            place = Place()
            place_name = PlaceName()
            place_name.set_value(comune)
            place.set_name(place_name)
            event.set_place_handle(source_db.add_place(place, trans))
        return event

    def _apply(self, **kwargs: Any) -> bool:
        """Apply the resolutions, with the record's ID when its row is chosen."""
        return self.apply_with_id("antenati_ark", ANTENATI_ID_ATTRIBUTE, **kwargs)
