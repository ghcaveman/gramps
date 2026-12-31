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
Provenance handling for the GWizard USGenWeb cemetery merge.
"""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import logging

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import (
    Attribute,
    AttributeType,
    Citation,
    Person,
    Repository,
    RepositoryType,
    RepoRef,
    Source,
    SourceMediaType,
    Url,
)
from gramps.gen.lib.date import Today

LOG = logging.getLogger(__name__)

REPO_NAME = "The USGenWeb Project"
SOURCE_TITLE = "USGenWeb Cemetery Inscriptions and Records"
SOURCE_AUTHOR = "The USGenWeb Project Volunteers"
SITE_URL = "https://www.usgenweb.org"
ID_ATTRIBUTE = "USGenWeb ID"
URL_DESCRIPTION = "USGenWeb Cemetery Record"


def get_or_create_repository(db: DbWriteBase, trans: DbTxn) -> str:
    """Return handle for the shared USGenWeb repository."""
    for repo in db.iter_repositories():
        if repo.get_name() == REPO_NAME:
            return repo.get_handle()

    repo = Repository()
    repo.set_name(REPO_NAME)
    repo.set_type(RepositoryType(RepositoryType.ARCHIVE))
    url = Url()
    url.set_path(SITE_URL)
    url.set_description(REPO_NAME)
    repo.add_url(url)
    return db.add_repository(repo, trans)


def get_or_create_source(
    db: DbWriteBase, repo_handle: str, title: str = "", trans: DbTxn | None = None
) -> str:
    """Return handle for the USGenWeb source."""
    target_title = title or SOURCE_TITLE
    for source in db.iter_sources():
        if source.get_title() == target_title:
            return source.get_handle()

    source = Source()
    source.set_title(target_title)
    source.set_author(SOURCE_AUTHOR)
    ref = RepoRef()
    ref.ref = repo_handle
    ref.set_media_type(SourceMediaType(SourceMediaType.ELECTRONIC))
    source.add_repo_reference(ref)
    return db.add_source(source, trans)


def ensure_provenance(
    db: DbWriteBase,
    person: Person,
    record_id: str,
    record_url: str = "",
    county: str = "",
    state: str = "",
    trans: DbTxn | None = None,
) -> None:
    """
    Ensure the person has USGenWeb provenance: shared repo/source, citation, ID attribute, and URL.
    """
    if trans is None:
        with DbTxn("Add USGenWeb Provenance", db) as local_trans:
            ensure_provenance(
                db, person, record_id, record_url, county, state, trans=local_trans
            )
        return

    repo_h = get_or_create_repository(db, trans)
    title = (
        f"{county} County, {state} Cemetery Inscriptions (USGenWeb)"
        if (county and state)
        else SOURCE_TITLE
    )
    source_h = get_or_create_source(db, repo_h, title, trans)

    # Attribute
    has_id = False
    for attr in person.get_attribute_list():
        if str(attr.get_type()) == ID_ATTRIBUTE and str(attr.get_value()) == record_id:
            has_id = True
            break
    if not has_id and record_id:
        attr = Attribute()
        attr.set_type(AttributeType(ID_ATTRIBUTE))
        attr.set_value(record_id)
        person.add_attribute(attr)

    # URL
    if record_url:
        has_url = False
        for url_obj in person.get_url_list():
            if url_obj.get_path() == record_url:
                has_url = True
                break
        if not has_url:
            new_url = Url()
            new_url.set_path(record_url)
            new_url.set_description(URL_DESCRIPTION)
            person.add_url(new_url)

    # Citation
    page_text = record_url or record_id or "Cemetery Record"
    has_cite = False
    for c_handle in person.get_citation_list():
        cite = db.get_citation_from_handle(c_handle)
        if cite and cite.get_reference_handle() == source_h:
            if cite.get_page() in (record_id, page_text, record_url):
                has_cite = True
                break
    if not has_cite:
        citation = Citation()
        citation.set_reference_handle(source_h)
        citation.set_page(page_text)
        citation.set_date_object(Today())
        c_handle = db.add_citation(citation, trans)
        person.add_citation(c_handle)

    db.commit_person(person, trans)
