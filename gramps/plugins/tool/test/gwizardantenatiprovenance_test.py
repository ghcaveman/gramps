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

"""Unit tests for Portail Antenati provenance helper."""

from __future__ import annotations
import unittest

from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person
from gramps.plugins.tool import gwizardantenatiprovenance as prov


class TestAntenatiProvenance(unittest.TestCase):
    """Test ensuring Antenati provenance on a person."""

    def setUp(self) -> None:
        """Set up in-memory database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()

    def test_ensure_provenance(self) -> None:
        """Verify provenance attaches shared repo, source, citation, attribute, and url."""
        person = Person()
        with DbTxn("Add Person", self.db) as trans:
            self.db.add_person(person, trans)

        prov.ensure_provenance(
            self.db,
            person,
            ark="ark:/12648/ws93j2",
            record_url="https://antenati.cultura.gov.it/ark:/12648/ws93j2",
        )

        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)

        p = self.db.get_person_from_handle(person.get_handle())
        self.assertIsNotNone(p)
        attrs = [
            str(a.get_value())
            for a in p.get_attribute_list()
            if str(a.get_type()) == prov.ID_ATTRIBUTE
        ]
        self.assertIn("ark:/12648/ws93j2", attrs)

        urls = [u.get_path() for u in p.get_url_list()]
        self.assertIn("https://antenati.cultura.gov.it/ark:/12648/ws93j2", urls)

        # Idempotence check
        prov.ensure_provenance(
            self.db,
            p,
            ark="ark:/12648/ws93j2",
            record_url="https://antenati.cultura.gov.it/ark:/12648/ws93j2",
        )
        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)
