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
Provenance handling for the GWizard Wikidata merge.

Ensures idempotent creation and linkage of:
* Shared repository ("Wikidata") and shared source ("Wikidata")
* Citation per (source, QID) with page set to the QID
* Internet link on the person to https://www.wikidata.org/wiki/Q...
* "Wikidata ID" person attribute
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from dataclasses import dataclass, field
import logging
import re
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizardwikidatanorm import (
    extract_wikidata_qid,
    is_wikidata_qid,
    wikidata_url,
)
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Citation,
    RepoRef,
    Repository,
    RepositoryType,
    Source,
    SourceMediaType,
    Url,
    UrlType,
)
from gramps.gen.lib.date import Today

LOG = logging.getLogger(__name__)
_ = glocale.translation.sgettext

REPO_NAME = "Wikidata"
SOURCE_TITLE = "Wikidata"
SOURCE_AUTHOR = "Wikidata contributors"
SITE_URL = "https://www.wikidata.org"
ID_ATTRIBUTE = "Wikidata ID"
URL_DESCRIPTION = "Wikidata entity"


# ------------------------------------------------------------
#
# Identifiers and URLs
#
# ------------------------------------------------------------
def normalize_entity_id(value: str) -> str:
    """
    Return a bare Wikidata QID from a QID, entity URL, or formatted text.

    :param value: Input string (e.g. 'Q23' or URL).
    :returns: Uppercase QID.
    :raises ValueError: If value does not look like a valid QID.
    """
    qid = extract_wikidata_qid(value)
    if not qid:
        raise ValueError(f"Not a valid Wikidata Q-identifier: {value!r}")
    return qid


def entity_url(qid: str) -> str:
    """
    Return the canonical Wikidata entity URL for a QID.

    :param qid: Wikidata Q-identifier.
    :returns: URL string.
    """
    return wikidata_url(qid)


def _url_key(path: str) -> str:
    """Compare URLs ignoring scheme, 'www.', host case, and trailing slash."""
    key = re.sub(r"^https?://", "", (path or "").strip(), flags=re.I)
    key = re.sub(r"^www\.", "", key, flags=re.I)
    return key.rstrip("/").lower()


# ------------------------------------------------------------
#
# ProvenanceResult
#
# ------------------------------------------------------------
@dataclass
class ProvenanceResult:
    """Track created or updated objects during ensure_provenance."""

    repository: Repository | None = None
    source: Source | None = None
    citation: Citation | None = None
    created: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """True if anything was created or updated."""
        return bool(self.created)


# ------------------------------------------------------------
#
# Shared repository and source
#
# ------------------------------------------------------------
def find_or_create_repository(
    db: Any, trans: Any, result: ProvenanceResult | None = None
) -> Repository:
    """
    Return the single Wikidata repository, creating it if needed.

    :param db: Gramps database.
    :param trans: Active transaction.
    :param result: Optional ProvenanceResult tracking object.
    :returns: Repository instance.
    """
    for repo in db.iter_repositories():
        if repo.get_name() == REPO_NAME:
            return repo
    repo = Repository()
    repo.set_name(REPO_NAME)
    repo.set_type(RepositoryType.WEBSITE)
    url = Url()
    url.set_path(SITE_URL)
    url.set_type(UrlType.WEB_HOME)
    url.set_description(REPO_NAME)
    repo.add_url(url)
    db.add_repository(repo, trans)
    if result is not None:
        result.created.append("repository")
    return repo


def find_or_create_source(
    db: Any, trans: Any, repo: Repository, result: ProvenanceResult | None = None
) -> Source:
    """
    Return the single shared Wikidata source, creating it if needed.

    :param db: Gramps database.
    :param trans: Active transaction.
    :param repo: Wikidata repository.
    :param result: Optional ProvenanceResult tracking object.
    :returns: Source instance.
    """
    for source in db.iter_sources():
        if source.get_title() == SOURCE_TITLE and any(
            ref.get_reference_handle() == repo.handle
            for ref in source.get_reporef_list()
        ):
            return source
    source = Source()
    source.set_title(SOURCE_TITLE)
    source.set_author(SOURCE_AUTHOR)
    source.set_publication_info(SITE_URL)
    reporef = RepoRef()
    reporef.set_reference_handle(repo.handle)
    reporef.set_media_type(SourceMediaType.ELECTRONIC)
    source.add_repo_reference(reporef)
    db.add_source(source, trans)
    if result is not None:
        result.created.append("source")
    return source


def find_or_create_citation(
    db: Any,
    trans: Any,
    source: Source,
    qid: str,
    result: ProvenanceResult | None = None,
) -> Citation:
    """
    Return the citation for this QID, creating or refreshing it if needed.

    :param db: Gramps database.
    :param trans: Active transaction.
    :param source: Wikidata source.
    :param qid: Bare QID.
    :param result: Optional ProvenanceResult tracking object.
    :returns: Citation instance.
    """
    for citation in db.iter_citations():
        if (
            citation.get_reference_handle() == source.handle
            and citation.get_page() == qid
        ):
            today = Today()
            if citation.get_date_object().sortval < today.sortval:
                citation.set_date_object(today)
                db.commit_citation(citation, trans)
                if result is not None:
                    result.created.append("citation date refreshed")
            return citation
    citation = Citation()
    citation.set_reference_handle(source.handle)
    citation.set_page(qid)
    citation.set_date_object(Today())
    db.add_citation(citation, trans)
    if result is not None:
        result.created.append("citation")
    return citation


def cite(obj: Any, citation: Citation) -> bool:
    """
    Attach citation to a Gramps object if not already present.

    :param obj: Gramps object (Person, Event, Name, etc.).
    :param citation: Citation to link.
    :returns: True if citation was newly added.
    """
    if citation.handle in obj.get_citation_list():
        return False
    obj.add_citation(citation.handle)
    return True


def _ensure_id_attribute(person: Any, qid: str, result: ProvenanceResult) -> bool:
    """Add or update the Wikidata ID attribute on the person."""
    for attr in person.get_attribute_list():
        if str(attr.get_type()) == ID_ATTRIBUTE:
            if attr.get_value().strip() != qid:
                result.conflicts.append(
                    f"Person already has Wikidata ID {attr.get_value()!r}, "
                    f"incoming is {qid!r}; left unchanged"
                )
            return False
    attr = Attribute()
    attr.set_type(AttributeType((AttributeType.CUSTOM, ID_ATTRIBUTE)))
    attr.set_value(qid)
    person.add_attribute(attr)
    result.created.append("attribute")
    return True


def _ensure_entity_link(person: Any, qid: str, result: ProvenanceResult) -> bool:
    """Add canonical Wikidata entity link to the person."""
    wanted = _url_key(entity_url(qid))
    for url in person.get_url_list():
        if _url_key(url.get_path()) == wanted:
            return False
    url = Url()
    url.set_path(entity_url(qid))
    url.set_type(UrlType.WEB_HOME)
    url.set_description(URL_DESCRIPTION)
    person.add_url(url)
    result.created.append("link")
    return True


def ensure_provenance(
    db: Any, trans: Any, person: Any, qid_or_url: str
) -> ProvenanceResult:
    """
    Attach Wikidata identity and provenance to person idempotently.

    :param db: Gramps database.
    :param trans: Active transaction.
    :param person: Gramps Person object.
    :param qid_or_url: QID or Wikidata entity URL.
    :returns: ProvenanceResult summary.
    """
    qid = normalize_entity_id(qid_or_url)
    result = ProvenanceResult()
    result.repository = find_or_create_repository(db, trans, result)
    result.source = find_or_create_source(db, trans, result.repository, result)
    result.citation = find_or_create_citation(db, trans, result.source, qid, result)

    _ensure_id_attribute(person, qid, result)
    _ensure_entity_link(person, qid, result)
    if cite(person, result.citation):
        result.created.append("person citation")

    if any(item in ("attribute", "link", "person citation") for item in result.created):
        db.commit_person(person, trans)

    return result
