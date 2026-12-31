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
FamilySearch implementation of the GWizard import and merge framework.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import re
import time
import types
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from urllib.parse import unquote, urlencode, urlparse

# -------------------------------------------------------------------------
#
# Third-party modules
#
# -------------------------------------------------------------------------
import requests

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
from gramps.gen.fs import tree as fs_tree_mod
from gramps.gen.fs import utils as fs_utilities
from gramps.gen.fs.fs_import import deserializer as deserialize
from gramps.gen.fs.fs_import.importer import FSToGrampsImporter
from gramps.gen.fs.fs_import.places import add_place
from gramps.gen.fs.fs_import.sources import fetch_source_dates
from gramps.gen.fs.session import Session, get_active_session
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSourceNoAccess,
    RecordSourceSignedOut,
    RecordSourceThrottled,
)
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from .gwizardfsprovenance import (
    ensure_provenance,
    normalize_fs_id,
    profile_url,
)
from .gwizardgedcom import GedGWizard

LOG = logging.getLogger(__name__)
_ = glocale.translation.gettext
ngettext = glocale.translation.ngettext

_FS_ID_REGEX = re.compile(r"^[A-Za-z0-9]{4}-[A-Za-z0-9]{3,4}$")
_URL_ID_REGEX = re.compile(
    r"familysearch\.org/(?:tree/person/(?:details/)?|platform/tree/persons/)([A-Za-z0-9]{4}-[A-Za-z0-9]{3,4})",
    re.IGNORECASE,
)
_BARE_ID_REGEX = re.compile(r"\b([A-Za-z0-9]{4}-[A-Za-z0-9]{3,4})\b")
# The person ID in a profile's API address (a merged profile's redirect).
_PERSON_PATH_REGEX = re.compile(r"/persons/([A-Za-z0-9]{4}-[A-Za-z0-9]{3,4})\b")
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

# Official FamilySearch indexed collection IDs for cemetery memorials
FS_COLLECTION_FINDAGRAVE = "2221801"
FS_COLLECTION_BILLIONGRAVES = "2026977"

_FINDAGRAVE_RE = re.compile(
    r"findagrave\.com/(?:memorial/|cgi-bin/fg\.cgi\?[^\s]*id=)(\d{2,12})",
    re.IGNORECASE,
)
_BILLIONGRAVES_RE = re.compile(
    r"billiongraves\.com/(?:grave/(?:[^/\s]+/)?|record/(?:[^/\s]+/)?|cemetery-record/)(\d+)",
    re.IGNORECASE,
)


def _parse_cemetery_record_entry(entry: dict[str, Any]) -> dict[str, Any] | None:
    """
    Parse a FamilySearch Historical Records search entry from a cemetery index collection.
    """
    content = entry.get("content") or {}
    gedcomx = content.get("gedcomx") or content.get("gedcomX") or {}
    persons = gedcomx.get("persons") or entry.get("persons") or []
    people = [p for p in persons if isinstance(p, dict)]
    if not people:
        return None
    person = people[0]
    display = person.get("display") or {}
    name = str(
        display.get("name") or display.get("fullName") or entry.get("title") or ""
    ).strip()
    if not name:
        return None

    # Check facts for Burial
    facts = person.get("facts") or []
    burial_date = str(display.get("burialDate") or "").strip()
    burial_place = str(display.get("burialPlace") or "").strip()
    for fact in facts:
        ftype = str(fact.get("type") or "")
        if "Burial" in ftype:
            if not burial_date and fact.get("date"):
                burial_date = str(fact.get("date", {}).get("original") or "")
            if not burial_place and fact.get("place"):
                burial_place = str(fact.get("place", {}).get("original") or "")

    # Look for external URLs or memorial IDs in sourceDescriptions or fields
    external_url = ""
    memorial_id = ""
    provider = ""
    source_descs = gedcomx.get("sourceDescriptions") or []
    for sd in source_descs:
        about = str(sd.get("about") or "")
        if "findagrave.com" in about.lower():
            external_url = about
            provider = "Find a Grave"
            m = _FINDAGRAVE_RE.search(about)
            if m:
                memorial_id = m.group(1)
        elif "billiongraves.com" in about.lower():
            external_url = about
            provider = "BillionGraves"
            m = _BILLIONGRAVES_RE.search(about)
            if m:
                memorial_id = m.group(1)

    # Check fields if memorial ID wasn't found in about URL
    if not memorial_id:
        fields = person.get("fields") or []
        for f in fields:
            f_vals = f.get("values") or []
            f_label = str(f.get("label") or f.get("name") or "").lower()
            val = str(f_vals[0].get("text") or "") if f_vals else ""
            if "memorial" in f_label or "grave" in f_label:
                if val.isdigit():
                    memorial_id = val

    # If collection is known from entry
    collection_uri = str(entry.get("collectionUri") or "")
    if FS_COLLECTION_FINDAGRAVE in collection_uri:
        provider = provider or "Find a Grave"
    elif FS_COLLECTION_BILLIONGRAVES in collection_uri:
        provider = provider or "BillionGraves"

    if not external_url and memorial_id:
        if provider == "Find a Grave":
            external_url = f"https://www.findagrave.com/memorial/{memorial_id}"
        elif provider == "BillionGraves":
            external_url = f"https://billiongraves.com/grave/{memorial_id}"

    ark = str(entry.get("id") or person.get("id") or "")

    return {
        "id": ark,
        "name": name,
        "gender": str(display.get("gender") or "").strip(),
        "birth_date": str(display.get("birthDate") or "").strip(),
        "death_date": str(display.get("deathDate") or "").strip(),
        "burial_date": burial_date,
        "burial_place": burial_place,
        "cemetery": burial_place,
        "memorial_id": memorial_id,
        "url": external_url,
        "provider": provider,
    }


# ------------------------------------------------------------
#
# FamilySearchAuthenticationError
#
# ------------------------------------------------------------
class FamilySearchAuthenticationError(RecordSourceSignedOut):
    """
    Raised when a FamilySearch request is not authorized: the sign-in was
    refused (HTTP 401) or the Gramps sign-in service no longer accepts the
    session (HTTP 403 invalid_foundation_session). A RecordSourceSignedOut,
    so the Multi-Archive scans stop searching FamilySearch at once.
    """


# ------------------------------------------------------------
#
# FamilySearchRateLimitError
#
# ------------------------------------------------------------
class FamilySearchRateLimitError(RecordSourceThrottled):
    """
    Raised when FamilySearch refuses a request for too many requests
    (HTTP 429). A RecordSourceThrottled, so the Multi-Archive scans stop
    searching FamilySearch instead of trying every remaining person.
    """


# ------------------------------------------------------------
#
# FamilySearchNoAccessError
#
# ------------------------------------------------------------
class FamilySearchNoAccessError(RecordSourceNoAccess):
    """
    Raised when FamilySearch will not show one person's profile to the
    signed-in user (HTTP 403 "Unable to read Person"): most often a living
    person kept in someone else's private space, or a restricted profile.
    Other profiles and searches still work, so the Multi-Archive scans go
    on and remember the person as linked with no access.
    """


def _retry_after(response: Any) -> float | None:
    """
    Return the seconds a response's Retry-After header asks to wait
    (given as seconds or as an HTTP date), or None.
    """
    headers = getattr(response, "headers", None) or {}
    try:
        value = str(headers.get("Retry-After") or "").strip()
    except Exception:
        return None
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return None


# ------------------------------------------------------------
#
# Search result formatting
#
# ------------------------------------------------------------
def _name_parts(person_data: dict[str, Any]) -> dict[str, str]:
    """
    Return the "given" and "surname" of a profile's preferred name as
    FamilySearch divides it, or {} when it does not say.
    """
    names = [n for n in person_data.get("names") or [] if isinstance(n, dict)]
    names.sort(key=lambda name: not name.get("preferred"))
    for name in names:
        for form in name.get("nameForms") or []:
            found: dict[str, list[str]] = {"given": [], "surname": []}
            for part in form.get("parts") or []:
                kind = str(part.get("type") or "").rsplit("/", 1)[-1].casefold()
                value = " ".join(str(part.get("value") or "").split())
                if kind in found and value:
                    found[kind].append(value)
            if found["given"] or found["surname"]:
                return {kind: " ".join(values) for kind, values in found.items()}
    return {}


def _ref_id(ref: Any) -> str:
    """Return the person ID a relationship's reference names, or ""."""
    if not isinstance(ref, dict):
        return ""
    resource = str(ref.get("resource") or "")
    return str(ref.get("resourceId") or "") or re.split(r"[#/]", resource)[-1]


def _relatives(fsid: str, gedcomx: dict[str, Any]) -> dict[str, Any]:
    """
    Return the "parents" (fathers first) and "spouses" a search result gives
    for its person, each a list of dicts with a name, given name and gender.
    A kind with nobody is left out.
    """
    people = {
        str(person.get("id") or ""): person
        for person in gedcomx.get("persons") or []
        if isinstance(person, dict)
    }
    found: dict[str, list[dict[str, str]]] = {"parents": [], "spouses": []}
    seen: set[tuple[str, str]] = set()
    for relationship in gedcomx.get("relationships") or []:
        if not isinstance(relationship, dict):
            continue
        kind = str(relationship.get("type") or "").rsplit("/", 1)[-1]
        first = _ref_id(relationship.get("person1"))
        second = _ref_id(relationship.get("person2"))
        if kind == "ParentChild" and second == fsid:
            role, other = "parents", first
        elif kind == "Couple" and fsid in (first, second):
            role, other = "spouses", second if first == fsid else first
        else:
            continue
        person = people.get(other)
        if person is None or other == fsid or (role, other) in seen:
            continue
        seen.add((role, other))
        parts = _name_parts(person)
        display = person.get("display") or {}
        name = str(display.get("name") or "").strip() or " ".join(
            part for part in (parts.get("given"), parts.get("surname")) if part
        )
        if not name:
            continue
        gender = str(display.get("gender") or "") or str(
            (person.get("gender") or {}).get("type") or ""
        )
        found[role].append(
            {
                "name": name,
                "given": parts.get("given") or ("" if parts else name.split()[0]),
                "gender": gender.rsplit("/", 1)[-1].casefold(),
            }
        )
    found["parents"].sort(key=lambda parent: parent["gender"] == "female")
    return {role: relatives for role, relatives in found.items() if relatives}


def _search_result(
    fsid: str, person_data: dict[str, Any], fallback_name: str = ""
) -> dict[str, Any] | None:
    """
    Build a search result from FamilySearch display properties, with the
    "given" and "surname" of the name when FamilySearch gives them.
    """
    display = person_data.get("display") or {}
    name = str(display.get("name") or display.get("fullName") or fallback_name).strip()
    if not name:
        return None

    lifespan = str(display.get("lifespan") or display.get("lifeSpan") or "").strip()
    birth_date = str(display.get("birthDate") or "").strip()
    death_date = str(display.get("deathDate") or "").strip()
    if not lifespan:
        if birth_date and death_date:
            lifespan = f"{birth_date} - {death_date}"
        else:
            lifespan = birth_date or death_date

    return {
        "fsid": fsid,
        "name": name,
        "life": lifespan,
        "gender": str(display.get("gender") or "").strip(),
        "birth_date": birth_date,
        "birth_place": str(display.get("birthPlace") or "").strip(),
        "death_date": death_date,
        "death_place": str(display.get("deathPlace") or "").strip(),
        **_name_parts(person_data),
    }


_YEAR_REGEX = re.compile(r"^\d{1,4}$")


def _search_date_value(value: str) -> str:
    """
    Return a search date as a GEDCOM X date (a bare year becomes '+1850').

    Values that are not a bare year are passed through unchanged.
    """
    clean_value = " ".join(value.split())
    if _YEAR_REGEX.match(clean_value):
        return "+" + clean_value.zfill(4)
    return clean_value


def _search_sex_value(value: str) -> str:
    """Return a search sex term value ('Male', 'Female' or 'Unknown')."""
    clean_value = value.strip().lower()
    if clean_value in ("m", "male"):
        return "Male"
    if clean_value in ("f", "female"):
        return "Female"
    if clean_value in ("u", "unknown"):
        return "Unknown"
    return value.strip()


# The search terms for relatives: the name used here -> FamilySearch's.
RELATIVE_TERMS = {
    "father_given": "q.fatherGivenName",
    "father_surname": "q.fatherSurname",
    "mother_given": "q.motherGivenName",
    "mother_surname": "q.motherSurname",
    "spouse_given": "q.spouseGivenName",
    "spouse_surname": "q.spouseSurname",
}


def _search_params(
    query: str = "",
    first_name: str = "",
    last_name: str = "",
    birth_date: str = "",
    death_date: str = "",
    gender: str = "",
    birth_place: str = "",
    death_place: str = "",
    relatives: dict[str, str] | None = None,
) -> dict[str, str]:
    """
    Build the Tree Person Search query parameters (q.givenName, q.surname, ...).

    FamilySearch rejects the old single 'q=givenName:... surname:...' string
    with HTTP 400; each search term is now its own 'q.<term>' parameter.
    Free text with no explicit name is split into given names and a surname
    (its last word).

    :param relatives: Names of the parents and a spouse, by RELATIVE_TERMS key.
    """
    params: dict[str, str] = {}
    given = " ".join(first_name.split())
    surname = " ".join(last_name.split())
    words = query.split()
    if words and not (given or surname):
        surname = words[-1]
        given = " ".join(words[:-1])
    elif words:
        params["q.miscKeyword"] = " ".join(words)

    for field, value in (
        ("q.givenName", given),
        ("q.surname", surname),
        ("q.sex", _search_sex_value(gender)),
        ("q.birthLikeDate", _search_date_value(birth_date)),
        ("q.birthLikePlace", " ".join(birth_place.split())),
        ("q.deathLikeDate", _search_date_value(death_date)),
        ("q.deathLikePlace", " ".join(death_place.split())),
    ):
        if value:
            params[field] = value
    for key, field in RELATIVE_TERMS.items():
        value = " ".join(str((relatives or {}).get(key) or "").split())
        if value:
            params[field] = value
    return params


def _response_error_detail(response: Any) -> str:
    """Return the first FamilySearch error message in a response, if any."""
    try:
        data = response.json()
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    for error in data.get("errors") or []:
        if isinstance(error, dict):
            message = str(error.get("message") or error.get("label") or "").strip()
            if message:
                return message
    return ""


# Error codes the Gramps FamilySearch sign-in service (fs-auth-portal) sends
# with HTTP 403 when it no longer accepts the session: signing in again is
# the only fix.
_SIGNED_OUT_ERRORS = frozenset({"invalid_foundation_session"})


def _session_works(sess: Any) -> bool:
    """
    Return whether the FamilySearch session still answers for the signed-in
    user (GET platform/users/current). Plain request only: no status or
    window updates, so it is safe from the scan's worker thread.
    """
    get_url = getattr(sess, "get_url", None)
    if not callable(get_url):
        return False
    try:
        response = get_url("platform/users/current")
    except Exception:
        LOG.debug("FamilySearch session check failed", exc_info=True)
        return False
    return getattr(response, "status_code", None) == 200


def _response_error_code(response: Any) -> str:
    """Return the sign-in service's ``error`` code in a response, if any."""
    try:
        data = response.json()
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("error") or "").strip()


def _response_data(response: Any, operation: str, fsid: str = "") -> dict[str, Any]:
    """
    Return decoded FamilySearch response data or raise a useful error.

    :param fsid: The person read, for a profile lookup. A 403 for it that is
        not a refused sign-in raises FamilySearchNoAccessError.
    """
    if isinstance(response, dict):
        return response

    status_code = getattr(response, "status_code", None)
    if status_code == 401 or (
        status_code == 403 and _response_error_code(response) in _SIGNED_OUT_ERRORS
    ):
        raise FamilySearchAuthenticationError(
            _(
                "Failed authentication with FamilySearch. In the Family Trees "
                "menu, choose FamilySearch Sign in..., then try again."
            )
        )
    if status_code == 403 and fsid:
        message = (
            _(
                "FamilySearch will not show profile %s to your account. It is "
                "usually a living person in someone else's private space, or "
                "a restricted profile."
            )
            % fsid
        )
        detail = _response_error_detail(response)
        if detail:
            message += " (" + detail + ")"
        raise FamilySearchNoAccessError(message)
    if status_code == 429:
        wait = _retry_after(response)
        LOG.warning(
            "FamilySearch %s refused: too many requests (HTTP 429), retry after %s s",
            operation,
            "?" if wait is None else int(wait),
        )
        if wait:
            minutes = max(1, int(round(wait / 60.0)))
            message = (
                ngettext(
                    "FamilySearch is refusing requests for now (too many in a "
                    "short time). Try again in %d minute.",
                    "FamilySearch is refusing requests for now (too many in a "
                    "short time). Try again in %d minutes.",
                    minutes,
                )
                % minutes
            )
        else:
            message = _(
                "FamilySearch is refusing requests for now (too many in a "
                "short time). Wait a while, then try again."
            )
        raise FamilySearchRateLimitError(message, wait)
    if isinstance(status_code, int) and status_code >= 400:
        message = _("FamilySearch %(operation)s failed (HTTP %(status)s).") % {
            "operation": operation,
            "status": status_code,
        }
        detail = _response_error_detail(response)
        if detail:
            message += " " + detail
        LOG.warning(
            "FamilySearch %s failed (HTTP %s): %s",
            operation,
            status_code,
            str(getattr(response, "text", "") or "")[:500],
        )
        raise RuntimeError(message)

    json_method = getattr(response, "json", None)
    if not callable(json_method):
        raise RuntimeError(
            _("FamilySearch %(operation)s returned an invalid response.")
            % {"operation": operation}
        )
    try:
        data = json_method()
    except Exception as err:
        raise RuntimeError(
            _("FamilySearch %(operation)s returned invalid JSON.")
            % {"operation": operation}
        ) from err
    if not isinstance(data, dict):
        raise RuntimeError(
            _("FamilySearch %(operation)s returned an invalid response.")
            % {"operation": operation}
        )
    return data


# ------------------------------------------------------------
#
# FamilySearch ID utilities
#
# ------------------------------------------------------------
def is_familysearch_id(value: str | None) -> bool:
    """
    Check if a string matches the standard FamilySearch person ID pattern.

    :param value: String to test (e.g. 'ABRA-LNC' or 'KWCR-1234').
    :returns: True if value matches '<4 alphanumeric>-<3 to 4 alphanumeric>'.
    """
    if not value:
        return False
    return bool(_FS_ID_REGEX.match(str(value).strip()))


def extract_familysearch_id(text: str | None) -> str:
    """
    Extract a normalized uppercase FamilySearch person ID from text or URL.

    :param text: Text, URL, or identifier string.
    :returns: Extracted FamilySearch ID or empty string if not found.
    """
    val = (text or "").strip()
    if not val:
        return ""

    match = _URL_ID_REGEX.search(val)
    if match:
        return match.group(1).upper()

    match = _BARE_ID_REGEX.search(val)
    if match:
        return match.group(1).upper()

    return ""


def get_familysearch_id(person: Any) -> str:
    """
    Return the FamilySearch person ID stored on a Gramps Person, if any.

    :returns: FamilySearch ID or empty string.
    """
    if person is None:
        return ""
    fsid = fs_utilities.get_fsftid(person)
    if fsid:
        return str(fsid).strip().upper()

    for attr in getattr(person, "get_attribute_list", lambda: [])():
        attr_type = str(attr.get_type() or "")
        if attr_type in ("_FSFTID", "FamilySearch ID"):
            val = str(attr.get_value() or "").strip()
            if val:
                return val.upper()
    return ""


def linked_people(db: Any) -> dict[str, list[PersonHandle]]:
    """
    Return the people of a Family Tree linked to FamilySearch, by ID. More
    than one person can hold the same ID, usually by mistake.
    """
    found: dict[str, list[PersonHandle]] = {}
    for person in db.iter_people():
        fsid = get_familysearch_id(person)
        if fsid:
            found.setdefault(fsid, []).append(PersonHandle(person.get_handle()))
    return found


# ------------------------------------------------------------
#
# Notes and sources
#
# ------------------------------------------------------------
def _add_details(
    sess: Any,
    tree_obj: fs_tree_mod.Tree,
    include_notes: bool = True,
    include_sources: bool = True,
    progress: Callable[[str], None] | None = None,
) -> int:
    """
    Add the notes and sources of the tree's people and couples to it.

    A person's profile does not hold them: FamilySearch gives each in a
    request of its own.

    :param progress: Called with a message before each request.
    :returns: How many of the requests failed (0 when all is loaded). After
        a refusal for too many requests, or for being signed out, the rest
        are not sent and count as failed.
    """
    kinds = [
        kind
        for kind, wanted in (("notes", include_notes), ("sources", include_sources))
        if wanted
    ]
    owners: list[tuple[str, Any]] = [
        ("persons", person) for person in list(tree_obj._persons.values())
    ]
    owners += [
        ("couple-relationships", relationship)
        for relationship in list(getattr(tree_obj, "relationships", None) or [])
        if getattr(relationship, "type", "") == "http://gedcomx.org/Couple"
        and getattr(relationship, "id", None)
    ]
    todo = [(path, owner, kind) for path, owner in owners for kind in kinds]

    failed = 0
    for index, (path, owner, kind) in enumerate(todo):
        if progress is not None:
            progress(
                _("Loading notes and sources from FamilySearch (%(done)d/%(total)d)...")
                % {"done": index + 1, "total": len(todo)}
            )
        endpoint = f"/platform/tree/{path}/{owner.id}/{kind}"
        try:
            response = sess.get_url(endpoint)
            status = getattr(response, "status_code", None)
            if status in (204, 404):
                continue  # Nothing of this kind.
            data = _response_data(response, _("notes and sources"))
        except (FamilySearchRateLimitError, FamilySearchAuthenticationError) as err:
            LOG.warning("FamilySearch stopped at %s: %s", endpoint, err)
            return failed + len(todo) - index
        except Exception as err:
            LOG.warning("FamilySearch request for %s failed: %s", endpoint, err)
            failed += 1
            continue
        # The deserializer keeps every profile read while Gramps runs and adds
        # to it, so without this a second look would list each note twice.
        setattr(owner, kind, set())
        FSToGrampsImporter()._strip_unknowns(data)
        deserialize.deserialize_json(tree_obj, data)

    if include_sources:
        try:
            # The date, collection and record address of each source.
            fetch_source_dates(tree_obj, progress_callback=progress)
        except Exception:
            LOG.warning("Could not read the FamilySearch source dates", exc_info=True)
            failed += 1
    return failed


# ------------------------------------------------------------
#
# FamilySearchInterface
#
# ------------------------------------------------------------
class FamilySearchInterface:
    """
    Interface for interacting with FamilySearch REST services and Tree API.
    """

    def __init__(self, session: Session | None = None) -> None:
        """
        Initialize the interface with an existing or active Session.
        """
        self._session = session
        # Requests for notes and sources the last get_tree could not complete.
        self.load_failures = 0

    @property
    def session(self) -> Session | None:
        """
        Return the FamilySearch session instance: the one given, else the
        session signed in through Family Trees > FamilySearch Sign in.

        The active session is looked up on every call, not imported: a
        ``from ... import GLOBAL_SESSION`` copies the value at import time
        (None), so a later sign-in was never seen and every call built a
        fresh, signed-out session from the config instead.
        """
        if self._session is not None:
            return self._session
        active = get_active_session()
        if active is not None:
            return active
        try:
            # Remember it: Session() replaces the active session, so a new
            # one per call would throw away any sign-in made on it.
            self._session = Session.from_config()
        except Exception:
            return None
        return self._session

    def is_authenticated(self) -> bool:
        """
        Check if the session is currently authenticated.

        :returns: True if session has valid token or active connection.
        """
        sess = self.session
        if sess is None:
            return False
        if bool(getattr(sess, "access_token", None)):
            return True
        if bool(getattr(sess, "connected", False)):
            return True
        logged_val = getattr(sess, "logged", False)
        if callable(logged_val):
            return bool(logged_val())
        return bool(logged_val)

    def _profile_by_id(
        self, sess: Any, fsid: str, depth: int = 0
    ) -> list[dict[str, Any]]:
        """
        Return the profile with this FamilySearch ID as a one-item result
        list. A profile merged into another gives the surviving profile
        (its result has ``merged_from`` set to the ID asked for); a deleted
        one gives an empty list.
        """
        endpoint = f"/platform/tree/persons/{fsid}"
        get_url = getattr(sess, "get_url", None)
        response: Any
        try:
            if isinstance(sess, requests.Session):
                # Not following redirects: a merged profile answers with a
                # redirect to the surviving one on api.familysearch.org,
                # which would leave the Gramps sign-in service and come back
                # "failed authentication" (and spoil the sign-in).
                response = sess.get(endpoint, headers={}, allow_redirects=False)
            elif callable(get_url):
                response = get_url(endpoint)
            else:
                get_json = getattr(sess, "get_jsonurl", None) or getattr(
                    sess, "get_json", None
                )
                response = get_json(endpoint) if callable(get_json) else None
            status = getattr(response, "status_code", None)
            if status in _REDIRECT_STATUSES:
                return self._merged_profile(sess, fsid, response, depth)
            if status in (404, 410):
                LOG.info("FamilySearch profile %s is deleted (HTTP %s)", fsid, status)
                return []
            profile = _response_data(response, _("profile lookup"), fsid)
        except FamilySearchNoAccessError as err:
            LOG.info("FamilySearch profile %s not readable: %s", fsid, err)
            raise
        except FamilySearchAuthenticationError as err:
            # The sign-in service can refuse one profile with a
            # signed-out answer while the session itself still works.
            # Check before stopping the whole scan on this person.
            if not _session_works(sess):
                LOG.warning("FamilySearch profile lookup failed for %s: %s", fsid, err)
                raise
            LOG.info(
                "FamilySearch refused profile %s, but the sign-in works",
                fsid,
            )
            raise FamilySearchNoAccessError(
                _(
                    "FamilySearch will not show profile %s to your account, "
                    "although you are signed in."
                )
                % fsid
            ) from err
        except Exception as err:
            LOG.warning("FamilySearch profile lookup failed for %s: %s", fsid, err)
            raise
        gedcomx = profile.get("gedcomx") or profile.get("gedcomX") or {}
        persons = profile.get("persons") or gedcomx.get("persons")
        person_data = (
            persons[0]
            if isinstance(persons, list) and persons and isinstance(persons[0], dict)
            else profile
        )
        result = _search_result(fsid, person_data)
        return [result] if result else []

    def _merged_profile(
        self, sess: Any, fsid: str, response: Any, depth: int
    ) -> list[dict[str, Any]]:
        """Return the surviving profile of a merged one, or [] if unknown."""
        headers = getattr(response, "headers", None) or {}
        # Unquoted: through the sign-in service the address can be inside
        # another one (proxy-abs?url=https%3A%2F%2F...).
        location = unquote(
            str(headers.get("Location") or headers.get("location") or "")
        )
        match = _PERSON_PATH_REGEX.search(location)
        survivor = match.group(1).upper() if match else ""
        if not survivor or survivor == fsid or depth >= 3:
            LOG.info("FamilySearch profile %s moved, to no profile: %s", fsid, location)
            return []
        LOG.info("FamilySearch profile %s was merged into %s", fsid, survivor)
        results = self._profile_by_id(sess, survivor, depth + 1)
        for result in results:
            result.setdefault("merged_from", fsid)
        return results

    def search_person(
        self,
        query: str = "",
        first_name: str = "",
        last_name: str = "",
        birth_date: str = "",
        death_date: str = "",
        gender: str = "",
        birth_place: str = "",
        death_place: str = "",
        limit: int = 25,
        relatives: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Search FamilySearch Tree for matching individuals.

        :param query: Free-form search string or FSID.
        :param birth_date: Birth year or date constraint.
        :param death_date: Death year or date constraint.
        :param relatives: Names of the parents and a spouse, by
            RELATIVE_TERMS key.
        :returns: List of result dictionaries containing ID, name, lifespan,
            gender, birth/death dates and places, and the "parents" and
            "spouses" of people found by a search.
        """
        sess = self.session
        if sess is None:
            return []

        clean_query = (query or "").strip()
        fsid = extract_familysearch_id(clean_query)
        if fsid:
            return self._profile_by_id(sess, fsid)

        params = _search_params(
            query=clean_query,
            first_name=first_name,
            last_name=last_name,
            birth_date=birth_date,
            death_date=death_date,
            gender=gender,
            birth_place=birth_place,
            death_place=death_place,
            relatives=relatives,
        )
        if not params:
            return []
        params["count"] = str(limit)

        headers = {"Accept": "application/x-gedcomx-atom+json"}

        data: dict[str, Any] | None = None
        get_url = getattr(sess, "get_url", None)
        if callable(get_url):
            try:
                resp = get_url(
                    "/platform/tree/search",
                    headers=headers,
                    params=params,
                )
                data = _response_data(resp, _("search"))
            except Exception as err:
                LOG.warning("FamilySearch search request failed: %s", err)
                raise
        else:
            get_json = getattr(sess, "get_jsonurl", None) or getattr(
                sess, "get_json", None
            )
            if callable(get_json):
                endpoint = "/platform/tree/search?" + urlencode(params)
                try:
                    data = _response_data(
                        get_json(endpoint, headers=headers), _("search")
                    )
                except Exception as err:
                    LOG.warning("FamilySearch search request failed: %s", err)
                    raise

        if data is None:
            raise RuntimeError(_("FamilySearch search is unavailable."))

        entries = data.get("entries")
        if entries is None:
            entries = (data.get("feed") or {}).get("entries")
        if not isinstance(entries, list):
            return []

        results: list[dict[str, Any]] = []
        seen: set[str] = set()

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            content = entry.get("content") or {}
            gedcomx = content.get("gedcomx") or content.get("gedcomX") or {}
            persons = gedcomx.get("persons") or entry.get("persons") or []
            # The people listed are the one found and their relatives.
            people = [person for person in persons if isinstance(person, dict)]
            p_data = next(
                (p for p in people if entry.get("id") and p.get("id") == entry["id"]),
                people[0] if people else {},
            )

            fid = extract_familysearch_id(
                str(p_data.get("id") or "")
            ) or extract_familysearch_id(str(entry.get("id") or ""))
            if not fid or fid in seen:
                continue
            seen.add(fid)

            result = _search_result(
                fid, p_data, str(entry.get("title") or "").strip() or fid
            )
            if result:
                result.update(_relatives(str(p_data.get("id") or fid), gedcomx))
                results.append(result)

        return results

    def search_cemetery_records(
        self,
        collection_id: str | None = None,
        query: str = "",
        first_name: str = "",
        last_name: str = "",
        birth_date: str = "",
        death_date: str = "",
        gender: str = "",
        death_place: str = "",
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        """
        Search FamilySearch Historical Records for cemetery and grave records
        (Find a Grave Index, collection 2221801; BillionGraves Index, 2026977).

        :param collection_id: Specific collection ID (e.g. FS_COLLECTION_FINDAGRAVE)
            or None to search cemetery records.
        :returns: List of result dicts with record ARK/ID, name, birth/death/burial dates,
            cemetery name, cemetery place, external memorial ID, external URL, provider.
        """
        sess = self.session
        if sess is None:
            return []

        clean_query = (query or "").strip()
        params = _search_params(
            query=clean_query,
            first_name=first_name,
            last_name=last_name,
            birth_date=birth_date,
            death_date=death_date,
            gender=gender,
            death_place=death_place,
        )
        if not params:
            return []
        if collection_id:
            params["q.collectionId"] = str(collection_id)
        params["count"] = str(limit)

        headers = {"Accept": "application/x-gedcomx-atom+json"}
        data: dict[str, Any] | None = None
        get_url = getattr(sess, "get_url", None)
        if callable(get_url):
            try:
                resp = get_url(
                    "/platform/records/search",
                    headers=headers,
                    params=params,
                )
                data = _response_data(resp, _("record search"))
            except Exception as err:
                LOG.warning("FamilySearch record search request failed: %s", err)
                raise
        else:
            get_json = getattr(sess, "get_jsonurl", None) or getattr(
                sess, "get_json", None
            )
            if callable(get_json):
                endpoint = "/platform/records/search?" + urlencode(params)
                try:
                    data = _response_data(
                        get_json(endpoint, headers=headers), _("record search")
                    )
                except Exception as err:
                    LOG.warning("FamilySearch record search request failed: %s", err)
                    raise

        if data is None:
            raise RuntimeError(_("FamilySearch record search is unavailable."))

        entries = data.get("entries")
        if entries is None:
            entries = (data.get("feed") or {}).get("entries")
        if not isinstance(entries, list):
            return []

        results: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rec_result = _parse_cemetery_record_entry(entry)
            if rec_result:
                results.append(rec_result)

        return results

    def get_tree(
        self,
        fsid: str,
        ancestors: int = 0,
        descendants: int = 0,
        include_spouses: bool = False,
        include_notes: bool = True,
        include_sources: bool = True,
        progress: Callable[[str], None] | None = None,
    ) -> fs_tree_mod.Tree:
        """
        Fetch a Tree structure starting at a root FamilySearch ID.

        Notes and sources that could not be read are counted in
        ``load_failures``; the profiles are returned without them.

        :param progress: Called with a message as notes and sources load.
        """
        self.load_failures = 0
        tree_obj = fs_tree_mod.Tree()
        sess = self.session
        if sess is not None:
            setattr(fs_tree_mod, "_fs_session", sess)

        clean_id = normalize_fs_id(fsid)
        tree_obj.add_persons([clean_id])

        if ancestors > 0:
            todo = {clean_id}
            done = set()
            for _ in range(ancestors):
                if not todo:
                    break
                done |= todo
                todo = tree_obj.add_parents(set(todo)) - done

        if descendants > 0:
            todo = {clean_id}
            done = set()
            for _ in range(descendants):
                if not todo:
                    break
                done |= todo
                todo = tree_obj.add_children(set(todo)) - done

        if include_spouses:
            all_ids = set(tree_obj._persons.keys())
            tree_obj.add_spouses(all_ids)

        if sess is not None and (include_notes or include_sources):
            self.load_failures = _add_details(
                sess, tree_obj, include_notes, include_sources, progress
            )

        return tree_obj


# ------------------------------------------------------------
#
# FamilySearchGWizard
#
# ------------------------------------------------------------
class FamilySearchGWizard(GedGWizard):
    """
    GWizard implementation for querying and merging FamilySearch genealogical
    profiles and relatives into an active Gramps database.
    """

    def __init__(self, db: DbWriteBase) -> None:
        """
        Initialize the FamilySearchGWizard.
        """
        super().__init__(db)

    @classmethod
    def is_familysearch_id(cls, value: str) -> bool:
        """
        Check if a string matches the standard FamilySearch ID pattern.
        """
        return is_familysearch_id(value)

    def match(self, source_person_handle: PersonHandle) -> list[dict[str, Any]]:
        """
        Find potential matching persons in the target database.

        :returns: List of target candidates with match details.
        """
        return self._match(source_person_handle=source_person_handle)

    def _connect(self, **kwargs: Any) -> bool:
        """
        Configure connection details for the FamilySearch query.

        :param query: FamilySearch ID or URL.
        :param fsid: Explicit FamilySearch ID.
        :param ancestors: Ancestor generations to crawl (default 0).
        :param descendants: Descendant generations to crawl (default 0).
        :param include_spouses: Whether to fetch spouses.
        :param include_notes: Whether to fetch notes.
        :param include_sources: Whether to fetch sources.
        :param progress: Optional callable given a message as details load.
        :param session: Optional Session instance.
        :param client: Optional FamilySearchInterface instance.
        :param tree_data: Optional pre-loaded Tree or mock data for testing.
        :returns: True if valid query, fsid, or tree_data is supplied.
        """
        tree_data = kwargs.get("tree_data")
        query = str(kwargs.get("query") or kwargs.get("fsid") or "").strip()
        fsid = extract_familysearch_id(query)

        if not fsid and tree_data is None:
            LOG.error(
                "A FamilySearch ID or tree_data is required for FamilySearch merge."
            )
            return False

        client = kwargs.get("client")
        if client is None:
            session = kwargs.get("session")
            client = FamilySearchInterface(session=session)

        self.context["query"] = fsid or query
        self.context["fsid"] = fsid
        self.context["ancestors"] = int(kwargs.get("ancestors", 0))
        self.context["descendants"] = int(kwargs.get("descendants", 0))
        self.context["include_spouses"] = bool(kwargs.get("include_spouses", False))
        self.context["include_notes"] = bool(kwargs.get("include_notes", True))
        self.context["include_sources"] = bool(kwargs.get("include_sources", True))
        self.context["progress"] = kwargs.get("progress")
        self.context["client"] = client
        self.context["tree_data"] = tree_data
        return True

    def _load(self, **kwargs: Any) -> list[Person]:
        """
        Load records from FamilySearch into an in-memory staging database.
        """
        fsid = self.context.get("fsid") or extract_familysearch_id(
            self.context.get("query", "")
        )
        tree_data = self.context.get("tree_data")
        client: FamilySearchInterface = (
            self.context.get("client") or FamilySearchInterface()
        )

        if tree_data is not None:
            tree_obj = tree_data
        else:
            ancestors = int(self.context.get("ancestors", 0))
            descendants = int(self.context.get("descendants", 0))
            include_spouses = bool(self.context.get("include_spouses", False))
            include_notes = bool(self.context.get("include_notes", True))
            include_sources = bool(self.context.get("include_sources", True))

            tree_obj = client.get_tree(
                fsid=fsid,
                ancestors=ancestors,
                descendants=descendants,
                include_spouses=include_spouses,
                include_notes=include_notes,
                include_sources=include_sources,
                progress=self.context.get("progress"),
            )
            self.context["load_failures"] = client.load_failures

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

        # Staging into source_db while keeping global active tree state isolated
        saved_index = dict(fs_utilities.FS_INDEX_PEOPLE)
        try:
            fs_utilities.FS_INDEX_PEOPLE.clear()

            importer = FSToGrampsImporter()
            importer.dbstate = types.SimpleNamespace(db=source_db)
            importer.noreimport = False
            importer.import_cpr = True
            importer.fs_TreeImp = tree_obj

            with DbTxn(_("FamilySearch GWizard Staging"), source_db) as txn:
                importer.txn = txn

                # 1. Places
                for fs_place in list(getattr(tree_obj, "places", []) or []):
                    add_place(source_db, txn, fs_place)

                # 2. Persons
                persons_to_import = list(getattr(tree_obj, "persons", []) or [])
                if not persons_to_import and hasattr(tree_obj, "_persons"):
                    persons_to_import = list(tree_obj._persons.values())

                for fs_person in persons_to_import:
                    importer.add_person(source_db, txn, fs_person)

                # 3. Couple relationships
                for fs_rel in list(getattr(tree_obj, "relationships", []) or []):
                    if getattr(fs_rel, "type", "") == "http://gedcomx.org/Couple":
                        importer.add_family(fs_rel)

                # 4. Parent-child relationships
                for fs_cpr in list(
                    getattr(tree_obj, "childAndParentsRelationships", []) or []
                ):
                    importer.add_child(fs_cpr)

                # 5. Connect single root parent link if needed
                if fsid:
                    importer._ensure_root_parent_link(fsid)

                # 6. Ensure provenance and link URL on all staged persons
                for handle in source_db.get_person_handles():
                    person = source_db.get_person_from_handle(handle)
                    p_fsid = get_familysearch_id(person)
                    if p_fsid:
                        ensure_provenance(source_db, txn, person, p_fsid)

        finally:
            fs_utilities.FS_INDEX_PEOPLE.clear()
            fs_utilities.FS_INDEX_PEOPLE.update(saved_index)

        self.context["source_db"] = source_db
        self.source_db = source_db
        self.context["source_title"] = fsid or _("FamilySearch")

        loaded_persons = [
            source_db.get_person_from_handle(h) for h in source_db.get_person_handles()
        ]
        return loaded_persons

    def _apply(self, **kwargs: Any) -> bool:
        """
        Apply resolutions for FamilySearch merge, ensuring FamilySearch ID
        and provenance are preserved on the target person.

        A person already linked to another profile keeps that link, unless
        ``context["replace_fs_id"]`` is set (the merge dialog asks).
        """
        applied = super()._apply(**kwargs)

        target_person_handle = kwargs.get("target_person_handle")
        source_person_handle = kwargs.get("source_person_handle")

        if applied and target_person_handle and source_person_handle:
            source_db = self.context.get("source_db")
            if source_db:
                s_p = source_db.get_person_from_handle(source_person_handle)
                t_p = self.db.get_person_from_handle(target_person_handle)
                if s_p and t_p:
                    fs_id = get_familysearch_id(s_p)
                    if fs_id:
                        with DbTxn(
                            _("Update FamilySearch Provenance"), self.db
                        ) as trans:
                            old_id = get_familysearch_id(t_p)
                            ensure_provenance(
                                self.db,
                                trans,
                                t_p,
                                fs_id,
                                replace_id=bool(self.context.get("replace_fs_id")),
                            )
                        if old_id and get_familysearch_id(t_p) != old_id:
                            index = fs_utilities.FS_INDEX_PEOPLE
                            if index.get(old_id) == t_p.handle:
                                index.pop(old_id, None)
                            index[fs_id] = t_p.handle

        return applied
