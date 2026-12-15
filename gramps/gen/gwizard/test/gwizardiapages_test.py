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

"""Unit tests for Internet Archive genealogy item/page classification."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizardiapages import (
    CONTINUATION,
    LITTLE_TEXT,
    NO_TEXT,
    UNKNOWN,
    classify_page,
    classify_pages,
    name_mentions,
    page_number,
    snippet,
)


# ------------------------------------------------------------
#
# TestGwIaPages
#
# ------------------------------------------------------------
class TestGwIaPages(unittest.TestCase):
    """Test suite for gwizardiapages functions."""

    def test_page_number_extraction(self) -> None:
        """Test extraction of page/sequence numbers from filenames or IDs."""
        self.assertEqual(page_number("item_001.jpg", 0), 1)
        self.assertEqual(page_number("seq-14.png", 0), 14)
        self.assertEqual(page_number("n25.jpg", 0), 25)
        self.assertEqual(page_number("p=7", 0), 7)
        self.assertEqual(page_number("unrecognized_name.pdf", 3), 4)

    def test_snippet_generation(self) -> None:
        """Test snippet extraction."""
        txt = "Title Line\n\nSecond Line\nThird Line\nFourth Line"
        self.assertEqual(snippet(txt, lines=2), "Title Line / Second Line")

    def test_classify_empty_and_short(self) -> None:
        """Test classification of empty or short text."""
        self.assertEqual(classify_page(""), NO_TEXT)
        self.assertEqual(classify_page("Short text", page_num=2), LITTLE_TEXT)

    def test_classify_vital_records(self) -> None:
        """Test classification of vital records books."""
        txt = "Vital Records of Scituate, Massachusetts, to the year 1850. Record of Births, Marriages, and Deaths."
        self.assertIn("Vital records", classify_page(txt, page_num=1))

    def test_classify_family_genealogy(self) -> None:
        """Test classification of family history books."""
        txt = "Genealogy of the Lincoln family : an account of the descendants of Samuel Lincoln, 1637-1920."
        self.assertIn("Family genealogy", classify_page(txt, page_num=1))

    def test_classify_cemetery_records(self) -> None:
        """Test classification of cemetery records."""
        txt = "Cemetery inscriptions and epitaphs from Old North Cemetery, interments and burial records."
        self.assertIn("Cemetery", classify_page(txt, page_num=2))

    def test_classify_census_and_directory(self) -> None:
        """Test classification of city directories and census rolls."""
        txt = "Boston City Directory for 1885, containing a register of inhabitants, poll lists, and addresses."
        self.assertIn("Census", classify_page(txt, page_num=2))

    def test_classify_military(self) -> None:
        """Test classification of military registers."""
        txt = "Roster of soldiers and sailors who served in the Civil War from Ohio, 102nd Regiment."
        self.assertIn("Military", classify_page(txt, page_num=2))

    def test_name_mentions(self) -> None:
        """Test detecting search names in text."""
        txt = "Samuel Lincoln and his brother Thomas settled in Hingham, Massachusetts."
        mentions = name_mentions(txt, ["Samuel", "Lincoln", "Thomas", "Unknown", "X"])
        self.assertIn("Samuel", mentions)
        self.assertIn("Lincoln", mentions)
        self.assertIn("Thomas", mentions)
        self.assertNotIn("Unknown", mentions)

    def test_classify_pages(self) -> None:
        """Test batch classification."""
        files = ["item_001.jpg", "item_002.jpg"]
        texts = [
            "Title page. Published by the New England Historic Genealogical Society.",
            "Record of births and marriages in the town of Lincoln.",
        ]
        pages = classify_pages(files, texts, names=["Lincoln"])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].page, 1)
        self.assertEqual(pages[1].page, 2)
        self.assertIn("Lincoln", pages[1].mentions)


if __name__ == "__main__":
    unittest.main()
