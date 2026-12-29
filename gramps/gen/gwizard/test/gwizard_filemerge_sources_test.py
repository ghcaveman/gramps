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
Tests for recognizing the records an object of the tree already cites.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import tempfile
import unittest
from collections.abc import Sequence
from typing import Any, cast

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_sources import new_citations, title_key
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.user import User

ROLLS = "Ohio, Civil War Muster Rolls, 1860-1869"
CENSUS = "1870 United States Federal Census"
CENSUS_PAGE = "Year: 1870; Census Place: Springfield Ward 2, Clark, Ohio; Page: 23A"
LONG_PAGE = "National Archives and Records Administration; Record Group 110; " * 4


# ------------------------------------------------------------
#
# NewCitationsTest
#
# ------------------------------------------------------------
class NewCitationsTest(unittest.TestCase):
    """The same record under another source name is not new."""

    def _load(self, name: str, records: Sequence[tuple[str, ...]], author: str) -> str:
        """Write John Smith, his birth citing (title, page, note) records."""
        cites = sources = ""
        for number, (title, page, *notes) in enumerate(records):
            cites += "2 SOUR @S%d@\n" % number
            if page:
                cites += "3 PAGE %s\n" % page
            for note in notes:
                cites += "3 NOTE %s\n" % note
            sources += "0 @S%d@ SOUR\n1 TITL %s\n" % (number, title)
            if author:
                sources += "1 AUTH %s\n" % author
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, name)
        self.addCleanup(os.rmdir, folder)
        self.addCleanup(os.remove, path)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME John /Smith/\n1 SEX M\n"
                "1 BIRT\n2 DATE 1840\n%s%s0 TRLR\n" % (cites, sources)
            )
        return path

    def _new(
        self, tree: Sequence[tuple[str, ...]], incoming: Sequence[tuple[str, ...]]
    ) -> list[str]:
        """
        Return the titles of the incoming records that are new, and check
        that a merge adds just as many citations.
        """
        db = cast(Any, import_as_dict(self._load("t.ged", tree, "Example.com"), User()))
        self.addCleanup(db.close)
        gwizard = GedGWizard(db)
        gwizard.run_step("connect", gedcom_path=self._load("in.ged", incoming, ""))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        self.addCleanup(source_db.close)
        (s_person,) = list(source_db.iter_people())
        (t_person,) = list(db.iter_people())
        s_birth = source_db.get_event_from_handle(s_person.get_birth_ref().ref)
        t_birth = db.get_event_from_handle(t_person.get_birth_ref().ref)
        new = new_citations(db, t_birth, source_db, s_birth)
        gwizard.run_step(
            "apply",
            source_person_handle=s_person.handle,
            target_person_handle=t_person.handle,
            resolutions={"birth_event": "source"},
        )
        merged = db.get_event_from_handle(t_birth.handle)
        self.assertEqual(len(merged.get_citation_list()), len(tree) + len(new))
        self.assertEqual(new_citations(db, merged, source_db, s_birth), [])
        return [
            source_db.get_source_from_handle(
                source_db.get_citation_from_handle(handle).get_reference_handle()
            ).get_title()
            for handle in new
        ]

    def test_title_key(self) -> None:
        """What a site adds to a collection's name is left out."""
        for title in (
            "Ohio, U.S., Civil War Muster Rolls, 1860-1869",
            "Ohio, USA, Civil War Muster Rolls\u2122, 1860-1869",
            "Ancestry.com, Ohio, Civil War Muster Rolls, 1860-1869",
        ):
            with self.subTest(title=title):
                self.assertEqual(title_key(title), title_key(ROLLS))
        self.assertNotEqual(title_key(ROLLS), title_key("Ohio, Death Records"))

    def test_source_without_its_author_is_known(self) -> None:
        """An incoming source that names no author is still the tree's."""
        records = [(CENSUS, CENSUS_PAGE), (ROLLS, ""), ("Ohio Births", "Page 4")]
        self.assertEqual(self._new(records, records), [])

    def test_renamed_collection_is_known(self) -> None:
        """A full reference is known by itself, a short page by the name."""
        self.assertEqual(
            self._new(
                [("Ohio, Deaths, 1906-1967", CENSUS_PAGE), (ROLLS, "Page 4")],
                [
                    ("Ohio, U.S., Deaths, 1906-1974", CENSUS_PAGE),
                    ("Ohio, U.S., Civil War Muster Rolls, 1860-1869", "page 4"),
                ],
            ),
            [],
        )

    def test_shorter_page_is_known_a_longer_one_is_new(self) -> None:
        """The tree's page may say more; an incoming one that does is new."""
        fuller = CENSUS_PAGE + "; Family History Library Film: 552944"
        self.assertEqual(self._new([(CENSUS, fuller)], [(CENSUS, CENSUS_PAGE)]), [])
        self.assertEqual(
            self._new([(CENSUS, CENSUS_PAGE)], [(CENSUS, fuller)]), [CENSUS]
        )

    def test_page_cut_off_in_a_word_is_known(self) -> None:
        """Very long pages that differ in where they were cut are the same."""
        self.assertEqual(
            self._new([(CENSUS, LONG_PAGE[:-9])], [(CENSUS, LONG_PAGE[:-3])]), []
        )

    def test_other_records_are_new(self) -> None:
        """Another page, or the same page of another source, is new."""
        other_page = CENSUS_PAGE.replace("23A", "230")
        for tree, incoming in (
            ((CENSUS, CENSUS_PAGE), (CENSUS, other_page)),
            ((CENSUS, "Page 4"), ("Ohio Births", "Page 4")),
            ((CENSUS, CENSUS_PAGE), ("Smith Family Letters", CENSUS_PAGE)),
            ((CENSUS, CENSUS_PAGE), (CENSUS, "")),
        ):
            with self.subTest(incoming=incoming):
                self.assertEqual(self._new([tree], [incoming]), [incoming[0]])

    def test_new_note_makes_it_new(self) -> None:
        """A citation with a note the tree lacks is not passed over."""
        self.assertEqual(
            self._new([(CENSUS, CENSUS_PAGE)], [(CENSUS, CENSUS_PAGE, "Age 30")]),
            [CENSUS],
        )

    def test_a_record_cited_twice_is_new_once(self) -> None:
        """Two incoming citations of one record are added as one."""
        renamed = "Ohio, U.S., Civil War Muster Rolls, 1860-1869"
        self.assertEqual(
            self._new(
                [(CENSUS, CENSUS_PAGE)], [(ROLLS, "Page 4"), (renamed, "Page 4")]
            ),
            [ROLLS],
        )


if __name__ == "__main__":
    unittest.main()
