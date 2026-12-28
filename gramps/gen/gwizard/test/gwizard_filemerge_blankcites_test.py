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
Tests for completing tree citations that name a source but no page.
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
from typing import Any, cast

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_blankcites import blank_citations
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.user import User

PAGE = "Year: 1910; Census Place: Springfield, Ohio; Page: 6B"
OTHER = "Year: 1910; Census Place: Dayton, Ohio; Page: 2A"
# A citation: its page, whether it has a picture, and its note.
Cite = tuple[str, bool, str]
BLANK: Cite = ("", False, "")
FULL: Cite = (PAGE, True, "Household of six")


# ------------------------------------------------------------
#
# BlankCitationTest
#
# ------------------------------------------------------------
class BlankCitationTest(unittest.TestCase):
    """John Smith's birth cites a census, in the tree without a page."""

    def setUp(self) -> None:
        """Make a folder with a picture."""
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self._file("census.jpg", "census page")

    def _file(self, name: str, text: str) -> str:
        """Write a file and return its path."""
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _ged(
        self,
        name: str,
        cites: list[Cite],
        born: str = "1880",
        title: str = "1910 Census",
    ) -> str:
        """Write John Smith with these citations on his birth."""
        lines = ["0 HEAD", "1 CHAR UTF-8", "0 @I1@ INDI", "1 NAME John /Smith/"]
        lines += ["1 SEX M", "1 BIRT", "2 DATE %s" % born]
        for page, picture, note in cites:
            lines.append("2 SOUR @S1@")
            if page:
                lines.append("3 PAGE %s" % page)
            if note:
                lines.append("3 NOTE %s" % note)
            if picture:
                lines += ["3 OBJE", "4 FILE census.jpg", "4 FORM jpg"]
        lines += ["0 @S1@ SOUR", "1 TITL %s" % title, "0 TRLR"]
        return self._file(name, "\n".join(lines) + "\n")

    def _open(self, tree: str, incoming: str) -> None:
        """Load the tree and the incoming file."""
        self.db = cast(Any, import_as_dict(tree, User()))
        self.addCleanup(self.db.close)
        self.gwizard = GedGWizard(self.db)
        self.gwizard.run_step("connect", gedcom_path=incoming)
        self.gwizard.run_step("load")
        self.source_db = self.gwizard.context["source_db"]
        self.addCleanup(self.source_db.close)
        (self.s_person,) = list(self.source_db.iter_people())
        (self.t_person,) = list(self.db.iter_people())

    def _keys(self) -> list[str]:
        """Return the resolution keys of the citations offered."""
        return [
            blank.key
            for blank in blank_citations(
                self.db, self.t_person, self.source_db, self.s_person
            )
        ]

    def _merge(self, *keys: str) -> None:
        """Merge these rows."""
        self.assertTrue(
            self.gwizard.run_step(
                "apply",
                source_person_handle=self.s_person.handle,
                target_person_handle=self.t_person.handle,
                resolutions={key: "source" for key in keys},
            )
        )

    def test_chosen_citation_is_completed(self) -> None:
        """It gets the page, note and picture, and stays the same citation."""
        self._open(self._ged("tree.ged", [BLANK]), self._ged("in.ged", [FULL]))
        (before,) = [cite.handle for cite in self.db.iter_citations()]
        rows = self.gwizard.run_step(
            "compare",
            source_person_handle=self.s_person.handle,
            target_person_handle=self.t_person.handle,
        )
        self.assertIn("blank_citation", [row.field_type for row in rows])
        self._merge(*self._keys(), "birth_event")
        (cite,) = list(self.db.iter_citations())
        self.assertEqual((cite.handle, cite.get_page()), (before, PAGE))
        self.assertEqual(len(cite.get_media_list()), 1)
        self.assertEqual(len(cite.get_note_list()), 1)
        self.assertEqual(self._keys(), [])

    def test_nothing_is_completed_unasked(self) -> None:
        """Merging the birth alone adds a citation and leaves the blank one."""
        self._open(self._ged("tree.ged", [BLANK]), self._ged("in.ged", [FULL]))
        self._merge("birth_event")
        pages = sorted(cite.get_page() for cite in self.db.iter_citations())
        self.assertEqual(pages, ["", PAGE])

    def test_what_the_tree_holds_is_kept(self) -> None:
        """The tree citation's own note stays."""
        self._open(
            self._ged("tree.ged", [("", False, "Checked by Mary")]),
            self._ged("in.ged", [FULL]),
        )
        self._merge(*self._keys())
        (cite,) = list(self.db.iter_citations())
        self.assertEqual(len(cite.get_note_list()), 2)

    def test_births_of_different_dates_are_the_same_event(self) -> None:
        """The main births stand side by side whatever their dates."""
        self._open(
            self._ged("tree.ged", [BLANK]), self._ged("in.ged", [FULL], born="1881")
        )
        self.assertEqual(len(self._keys()), 1)

    def test_picture_decides_between_pages(self) -> None:
        """The page with a picture is offered before others."""
        self._open(
            self._ged("tree.ged", [BLANK]),
            self._ged("in.ged", [(OTHER, False, ""), FULL]),
        )
        self._merge(*self._keys())
        (cite,) = list(self.db.iter_citations())
        self.assertEqual(cite.get_page(), PAGE)

    def test_not_offered(self) -> None:
        """Nothing is offered when the record could be another one."""
        for name, tree, incoming, title in (
            ("two pages", [BLANK], [(PAGE, False, ""), (OTHER, False, "")], ""),
            ("no page", [BLANK], [BLANK], ""),
            ("tree has a page", [(OTHER, False, "")], [FULL], ""),
            ("other source", [BLANK], [FULL], "1920 Census"),
        ):
            with self.subTest(name):
                self._open(
                    self._ged("tree.ged", tree),
                    self._ged("in.ged", incoming, title=title or "1910 Census"),
                )
                self.assertEqual(self._keys(), [])

    def test_citation_with_another_picture_is_not_offered(self) -> None:
        """A tree citation with a picture of its own is of that record."""
        self._file("other.jpg", "another page")
        tree = self._ged("tree.ged", [("", True, "")])
        with open(tree, encoding="utf-8") as handle:
            text = handle.read().replace("census.jpg", "other.jpg")
        self._open(self._file("tree.ged", text), self._ged("in.ged", [FULL]))
        self.assertEqual(self._keys(), [])

    def test_shared_citation_is_not_offered(self) -> None:
        """A citation something else uses too is left out."""
        self._open(self._ged("tree.ged", [BLANK]), self._ged("in.ged", [FULL]))
        (cite,) = [cite.handle for cite in self.db.iter_citations()]
        self.t_person.add_citation(cite)
        with DbTxn("Test", self.db) as trans:
            self.db.commit_person(self.t_person, trans)
        self.assertEqual(self._keys(), [])


if __name__ == "__main__":
    unittest.main()
