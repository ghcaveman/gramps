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

"""Tests for gwizardwikidataprovenance."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import shutil
import tempfile
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Name, Person, Surname
from gramps.plugins.tool import gwizardwikidataprovenance as prov


# ------------------------------------------------------------
#
# ProvenanceTest
#
# ------------------------------------------------------------
class ProvenanceTest(unittest.TestCase):
    """Test Wikidata provenance tracking and creation."""

    def setUp(self) -> None:
        """Create a temporary SQLite database."""
        self.tmp = tempfile.mkdtemp()
        self.db = make_database("sqlite")
        path = os.path.join(self.tmp, "t")
        os.makedirs(path)
        self.db.load(path)

        person = Person()
        pname = Name()
        pname.set_first_name("George")
        surn = Surname()
        surn.set_surname("Washington")
        pname.add_surname(surn)
        person.set_primary_name(pname)
        with DbTxn("Add Person", self.db) as trans:
            self.person_handle = self.db.add_person(person, trans)
        self.person = self.db.get_person_from_handle(self.person_handle)

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_normalize_entity_id(self) -> None:
        """Verify normalization of various QID formats."""
        self.assertEqual(prov.normalize_entity_id("Q23"), "Q23")
        self.assertEqual(prov.normalize_entity_id("q23"), "Q23")
        self.assertEqual(
            prov.normalize_entity_id("https://www.wikidata.org/wiki/Q23"), "Q23"
        )
        self.assertEqual(prov.normalize_entity_id("wikidata.org/entity/Q76"), "Q76")
        with self.assertRaises(ValueError):
            prov.normalize_entity_id("invalid-id")

    def test_ensure_provenance_idempotent(self) -> None:
        """Verify ensure_provenance creates objects once and is idempotent."""
        with DbTxn("First provenance", self.db) as trans:
            res1 = prov.ensure_provenance(self.db, trans, self.person, "Q23")

        self.assertTrue(res1.changed)
        self.assertIn("repository", res1.created)
        self.assertIn("source", res1.created)
        self.assertIn("citation", res1.created)
        self.assertIn("attribute", res1.created)
        self.assertIn("link", res1.created)

        # Second call should not recreate anything
        self.person = self.db.get_person_from_handle(self.person_handle)
        with DbTxn("Second provenance", self.db) as trans:
            res2 = prov.ensure_provenance(self.db, trans, self.person, "Q23")

        self.assertFalse(res2.changed)
        self.assertEqual(len(list(self.db.iter_repositories())), 1)
        self.assertEqual(len(list(self.db.iter_sources())), 1)
        self.assertEqual(len(list(self.db.iter_citations())), 1)

    def test_other_id_is_kept(self) -> None:
        """A person's different Wikidata ID stays, and is reported."""
        person = Person()
        with DbTxn("Test", self.db) as trans:
            self.db.add_person(person, trans)
            prov.ensure_provenance(self.db, trans, person, "Q23")
            result = prov.ensure_provenance(self.db, trans, person, "Q42")
        self.assertEqual(len(result.conflicts), 1)
        self.assertIn("Q23", result.conflicts[0])
        self.assertIn("Q42", result.conflicts[0])

    def test_invalid_id(self) -> None:
        """Text that holds no QID is refused."""
        with self.assertRaises(ValueError):
            prov.normalize_entity_id("George Washington")


if __name__ == "__main__":
    unittest.main()
