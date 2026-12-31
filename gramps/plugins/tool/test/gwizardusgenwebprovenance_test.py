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

"""Unit tests for USGenWeb provenance helpers."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person
from gramps.plugins.tool.gwizardusgenwebprovenance import (
    ID_ATTRIBUTE,
    REPO_NAME,
    SOURCE_TITLE,
    ensure_provenance,
    get_or_create_repository,
    get_or_create_source,
)


class TestUSGenWebProvenance(unittest.TestCase):
    """Test USGenWeb provenance repository, source, and citation creation."""

    def setUp(self) -> None:
        """Create test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_repository_and_source(self) -> None:
        """Verify creating shared repository and source."""
        with DbTxn("Create Provenance", self.db) as trans:
            repo_h = get_or_create_repository(self.db, trans)
            source_h = get_or_create_source(self.db, repo_h, trans=trans)

        repo = self.db.get_repository_from_handle(repo_h)
        self.assertEqual(repo.get_name(), REPO_NAME)

        source = self.db.get_source_from_handle(source_h)
        self.assertEqual(source.get_title(), SOURCE_TITLE)

    def test_ensure_provenance(self) -> None:
        """Verify adding ID attribute, citation, and URL to person."""
        with DbTxn("Add Person", self.db) as trans:
            person = Person()
            self.db.add_person(person, trans)

        ensure_provenance(
            self.db,
            person,
            "usgw:lancaster:123",
            "https://www.pagenweb.org/~lancaster/cemetery/",
            "Lancaster",
            "PA",
        )

        updated = self.db.get_person_from_handle(person.get_handle())
        attr_vals = [
            str(a.get_value())
            for a in updated.get_attribute_list()
            if str(a.get_type()) == ID_ATTRIBUTE
        ]
        self.assertIn("usgw:lancaster:123", attr_vals)
        urls = [u.get_path() for u in updated.get_url_list()]
        self.assertTrue(any("pagenweb.org" in u for u in urls))
        self.assertEqual(len(updated.get_citation_list()), 1)
