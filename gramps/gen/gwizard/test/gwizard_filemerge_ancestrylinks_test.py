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
Tests for turning the Ancestry IDs in an incoming file into web links.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import shutil
import tempfile
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_ancestrylinks import ancestry_page
from gramps.gen.gwizard.gwizard_filemerge_events import person_event_handles
from gramps.gen.gwizard.gwizardgedcom import GedGWizard, extra_items, same_extra_item
from gramps.gen.user import User

PAGE = "https://www.ancestry.com/family-tree/person/tree/222/person/111/facts"


# ------------------------------------------------------------
#
# AncestryLinksTest
#
# ------------------------------------------------------------
class AncestryLinksTest(unittest.TestCase):
    """John Smith comes from an Ancestry tree."""

    def setUp(self) -> None:
        """Make a folder for the files."""
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _ged(self, ancestry_id: str) -> str:
        """Write John Smith with an Ancestry ID before his birth."""
        path = os.path.join(self.folder, "smith.ged")
        lines = ["0 HEAD", "1 CHAR UTF-8", "0 @I1@ INDI", "1 NAME John /Smith/"]
        lines += ["1 _AMTID %s" % ancestry_id, "1 BIRT", "2 DATE 1880"]
        lines += ["1 DEAT", "2 DATE 1950", "0 TRLR"]
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return path

    def _load(self, ancestry_id: str) -> tuple[Any, Any]:
        """Load the file as File Merge does; return its database and John."""
        path = self._ged(ancestry_id)
        tree = import_as_dict(path, User())
        assert tree is not None
        gwizard = GedGWizard(tree)
        gwizard.run_step("connect", gedcom_path=path)
        person = gwizard.run_step("load")[0]
        return gwizard.context["source_db"], person

    def _types(self, db: Any, person: Any) -> list[str]:
        """Return the types of the person's events."""
        return [
            str(db.get_event_from_handle(ref.ref).get_type())
            for ref in person.get_event_ref_list()
        ]

    def test_page(self) -> None:
        """Only a person in a member tree has a page."""
        self.assertEqual(ancestry_page("111:1030:222"), PAGE)
        for text in ("", "111", "111:1030:", "111:9999:222", "x111:1030:222"):
            with self.subTest(text=text):
                self.assertEqual(ancestry_page(text), "")

    def test_event_becomes_link(self) -> None:
        """The ID is a link to the page, no longer an event."""
        db, person = self._load("111:1030:222")
        self.assertEqual([url.get_path() for url in person.get_url_list()], [PAGE])
        self.assertNotIn("_AMTID", self._types(db, person))
        self.assertEqual(db.get_number_of_events(), 2)

    def test_birth_and_death_stay(self) -> None:
        """Taking the event out does not mix up birth and death."""
        db, person = self._load("111:1030:222")
        for ref, year in (
            (person.get_birth_ref(), 1880),
            (person.get_death_ref(), 1950),
        ):
            event = db.get_event_from_handle(ref.ref)
            self.assertEqual(event.get_date_object().get_year(), year)

    def test_unknown_id(self) -> None:
        """An ID that cannot be read gives no link and is not shown."""
        db, person = self._load("something else")
        self.assertEqual(person.get_url_list(), [])
        self.assertIn("_AMTID", self._types(db, person))
        self.assertEqual(len(person_event_handles(db, person)), 2)

    def test_link_is_known_again(self) -> None:
        """The same person loaded twice has the same link."""
        first_db, first = self._load("111:1030:222")
        second_db, second = self._load("111:1030:222")
        links = [
            extra_items("url", person, db)[0][1]
            for person, db in ((first, first_db), (second, second_db))
        ]
        self.assertTrue(same_extra_item("url", links[0], first_db, links[1], second_db))


if __name__ == "__main__":
    unittest.main()
