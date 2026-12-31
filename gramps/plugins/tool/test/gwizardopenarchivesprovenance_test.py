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

"""Unit tests for Open Archives provenance helper."""

from __future__ import annotations
import unittest

from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person
from gramps.plugins.tool import gwizardopenarchivesprovenance as prov


class TestOpenArchivesProvenance(unittest.TestCase):
    """Test ensuring Open Archives provenance on a person."""

    def setUp(self) -> None:
        """Set up in-memory database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_ensure_provenance(self) -> None:
        """Verify provenance attaches shared repo, source, citation, attribute, and url."""
        from gramps.gen.db.txn import DbTxn

        person = Person()
        with DbTxn("Add Person", self.db) as trans:
            self.db.add_person(person, trans)

        prov.ensure_provenance(
            self.db,
            person,
            record_id="elo:7dc7b95c",
            record_url="https://www.openarchieven.nl/elo:7dc7b95c",
        )

        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)

        # Re-fetch person and check attribute and URL
        p = self.db.get_person_from_handle(person.get_handle())
        self.assertIsNotNone(p)
        attrs = [
            str(a.get_value())
            for a in p.get_attribute_list()
            if str(a.get_type()) == prov.ID_ATTRIBUTE
        ]
        self.assertIn("elo:7dc7b95c", attrs)

        urls = [u.get_path() for u in p.get_url_list()]
        self.assertIn("https://www.openarchieven.nl/elo:7dc7b95c", urls)

        # Verify idempotence: running again doesn't add duplicate objects
        prov.ensure_provenance(
            self.db,
            p,
            record_id="elo:7dc7b95c",
            record_url="https://www.openarchieven.nl/elo:7dc7b95c",
        )
        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)
