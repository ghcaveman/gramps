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
Tests for bringing in the pictures of citations the tree already has.

An Ancestry tree exported by RootsMagic cites records the family tree cites
too, with a picture the tree lacks. The picture goes to the tree's citation,
the difference is listed, and RootsMagic's sources are recognised although
it writes a whole reference as their title.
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
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.user import User

CENSUS = "1910 United States Federal Census"
PAGE = "Year: 1910; Census Place: Springfield, Ohio; Page: 6B"
FOOTNOTE = "Example.com, <i>%s</i> (N.p.: Name: Example Inc;, n.d.)." % CENSUS


# ------------------------------------------------------------
#
# CitationMediaTest
#
# ------------------------------------------------------------
class CitationMediaTest(unittest.TestCase):
    """John Smith cites a census page in both files."""

    def setUp(self) -> None:
        """Make a folder with a picture of the census page."""
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.picture = self._file("census.jpg", "census page")

    def _file(self, name: str, text: str) -> str:
        """Write a file and return its path."""
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _ged(
        self,
        name: str,
        picture: str = "",
        where: str = "BIRT",
        title: str = CENSUS,
        abbreviation: str = "",
        note: str = "",
    ) -> str:
        """Write John Smith citing the census on ``where``; return the path."""
        cite = ["SOUR @S1@", "+PAGE %s" % PAGE]
        if note:
            cite.append("+NOTE %s" % note)
        if picture:
            cite += ["+OBJE", "++FILE %s" % picture, "++FORM jpg"]

        def cited(owner: str, level: int) -> list[str]:
            """Return the citation's lines if it belongs to ``owner``."""
            if owner != where:
                return []
            return [
                "%d %s" % (level + line.count("+", 0, 2), line.lstrip("+"))
                for line in cite
            ]

        lines = ["0 HEAD", "1 CHAR UTF-8", "0 @I1@ INDI", "1 NAME John /Smith/"]
        lines += cited("NAME", 2) + ["1 SEX M", "1 BIRT", "2 DATE 1880"]
        lines += cited("BIRT", 2) + ["1 RESI", "2 DATE 1910"] + cited("RESI", 2)
        lines += cited("INDI", 1) + ["0 @S1@ SOUR", "1 TITL %s" % title]
        if abbreviation:
            lines.append("1 ABBR %s" % abbreviation)
        return self._file(name, "\n".join(lines + ["0 TRLR"]) + "\n")

    def _open(self, tree: str, incoming: str) -> None:
        """Load the tree and the incoming file."""
        self.db = cast(Any, import_as_dict(tree, User()))
        self.addCleanup(self.db.close)
        self.gwizard = GedGWizard(self.db)
        self.gwizard.run_step("connect", gedcom_path=incoming)
        self.gwizard.run_step("load")
        self.source_db = self.gwizard.context["source_db"]
        self.addCleanup(self.source_db.close)
        (s_person,) = list(self.source_db.iter_people())
        (t_person,) = list(self.db.iter_people())
        self.pair = {
            "source_person_handle": s_person.handle,
            "target_person_handle": t_person.handle,
        }

    def _changed(self) -> list[str]:
        """Return the kinds of row the comparison lists as different."""
        rows = self.gwizard.run_step("compare", **self.pair)
        return [row.field_type for row in rows if row.status != "match"]

    def _merge(self, key: str) -> None:
        """Merge one row."""
        self.assertTrue(
            self.gwizard.run_step("apply", **self.pair, resolutions={key: "source"})
        )

    def _pictures(self) -> list[int]:
        """Return the number of pictures of each citation in the tree."""
        return [len(cite.get_media_list()) for cite in self.db.iter_citations()]

    def _residence_key(self) -> str:
        """Return the resolution key of the incoming residence."""
        for event in self.source_db.iter_events():
            if event.get_date_object().get_year() == 1910:
                return "event:" + event.handle
        self.fail("no residence")

    def test_picture_goes_to_the_citation_in_the_tree(self) -> None:
        """Wherever the record is cited, its citation gains the picture."""
        for where, row, key in (
            ("BIRT", "birth_event", "birth_event"),
            ("RESI", "event", ""),
            ("NAME", "name_sources", "name_sources"),
            ("INDI", "person_sources", "person_sources"),
        ):
            with self.subTest(where=where):
                self._open(
                    self._ged("tree.ged", where=where),
                    self._ged("in.ged", self.picture, where=where),
                )
                self.assertEqual(self._changed(), [row])
                self._merge(key or self._residence_key())
                self.assertEqual(self._pictures(), [1])
                self.assertEqual(self._changed(), [])

    def test_merging_again_adds_no_second_picture(self) -> None:
        """The picture is added once."""
        self._open(self._ged("tree.ged"), self._ged("in.ged", self.picture))
        self._merge("birth_event")
        self._merge("birth_event")
        self.assertEqual(self._pictures(), [1])
        self.assertEqual(self.db.get_number_of_media(), 1)

    def test_same_picture_under_another_name_is_not_new(self) -> None:
        """A renamed copy of the picture is recognised by its content."""
        renamed = self._file("smith_john-census-1910.jpg", "census page")
        self._open(self._ged("tree.ged", renamed), self._ged("in.ged", self.picture))
        self.assertEqual(self._changed(), [])
        self._merge("birth_event")
        self.assertEqual(self._pictures(), [1])

    def test_a_different_picture_is_added_beside_the_first(self) -> None:
        """A picture the tree has is kept."""
        other = self._file("other.jpg", "another page")
        self._open(self._ged("tree.ged", other), self._ged("in.ged", self.picture))
        self.assertEqual(self._changed(), ["birth_event"])
        self._merge("birth_event")
        self.assertEqual(self._pictures(), [2])

    def test_a_page_naming_only_a_film_keeps_the_records_apart(self) -> None:
        """Two burials on one reel are two citations, each with its picture."""
        for page in ("Town Records; Reel: 798", "Certificate Number Range: 10-99"):
            for other, expected in ("another page", [1, 1]), ("", [1]):
                with self.subTest(page=page, other=other):

                    def on_film(path: str) -> str:
                        """Cite the film instead of the census page."""
                        with open(path, encoding="utf-8") as handle:
                            text = handle.read()
                        return self._file(
                            os.path.basename(path), text.replace(PAGE, page)
                        )

                    first = self._file("other.jpg", other) if other else ""
                    self._open(
                        on_film(self._ged("tree.ged", first, where="RESI")),
                        on_film(self._ged("in.ged", self.picture)),
                    )
                    self._merge("birth_event")
                    self._merge("birth_event")
                    self.assertEqual(self._pictures(), expected)

    def test_citation_with_notes_of_its_own_is_used(self) -> None:
        """The tree's note on the citation does not make it another one."""
        self._open(
            self._ged("tree.ged", note="Household of six"),
            self._ged("in.ged", self.picture),
        )
        self._merge("birth_event")
        self.assertEqual(self._pictures(), [1])
        (cite,) = list(self.db.iter_citations())
        self.assertEqual(len(cite.get_note_list()), 1)

    def test_without_a_page_another_citation_is_left_alone(self) -> None:
        """A citation with no page never gives its picture to a stranger's."""

        def without_page(path: str) -> str:
            """Drop the page lines of a file."""
            with open(path, encoding="utf-8") as handle:
                lines = [line for line in handle if " PAGE " not in line]
            return self._file(os.path.basename(path), "".join(lines))

        tree = without_page(self._ged("tree.ged", where="RESI"))
        self._open(tree, without_page(self._ged("in.ged", self.picture)))
        (before,) = [cite.handle for cite in self.db.iter_citations()]
        self._merge("birth_event")
        self._merge("birth_event")
        self.assertEqual(sorted(self._pictures()), [0, 1])
        kept = self.db.get_citation_from_handle(before)
        self.assertEqual(kept.get_media_list(), [])

    def test_no_picture_is_no_difference(self) -> None:
        """The same record without a picture is still a match."""
        self._open(self._ged("tree.ged"), self._ged("in.ged"))
        self.assertEqual(self._changed(), [])

    def test_rootsmagic_source_is_recognised(self) -> None:
        """A footnote as title is replaced by the source's name."""
        self._open(
            self._ged("tree.ged"),
            self._ged("in.ged", self.picture, title=FOOTNOTE, abbreviation=CENSUS),
        )
        self._merge("birth_event")
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self._pictures(), [1])

    def test_rootsmagic_reference_is_kept(self) -> None:
        """A new source keeps the whole reference as an attribute."""
        self._open(
            self._ged("tree.ged", title="Another Source"),
            self._ged("in.ged", title=FOOTNOTE, abbreviation=CENSUS),
        )
        self._merge("birth_event")
        (source,) = [s for s in self.db.iter_sources() if s.get_title() == CENSUS]
        self.assertIn(FOOTNOTE, [a.get_value() for a in source.get_attribute_list()])

    def test_other_abbreviations_leave_the_title_alone(self) -> None:
        """An ordinary short name does not replace the title."""
        self._open(
            self._ged("tree.ged"),
            self._ged("in.ged", title="Records of Ohio", abbreviation="Ohio"),
        )
        (source,) = list(self.source_db.iter_sources())
        self.assertEqual(source.get_title(), "Records of Ohio")


if __name__ == "__main__":
    unittest.main()
