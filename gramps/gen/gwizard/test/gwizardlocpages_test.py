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

"""Unit tests for Chronicling America newspaper page classification."""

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
from gramps.gen.gwizard.gwizardlocpages import (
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
# TestGwLocPages
#
# ------------------------------------------------------------
class TestGwLocPages(unittest.TestCase):
    """Test suite for gwizardlocpages functions."""

    def test_page_number_extraction(self) -> None:
        """Test extraction of page numbers from varied identifier formats."""
        self.assertEqual(page_number("seq-1.jpg", 0), 1)
        self.assertEqual(page_number("sn83045462_19150703_ed-1_seq-12.jpg", 0), 12)
        self.assertEqual(page_number("sp=5", 0), 5)
        self.assertEqual(page_number("page_4.png", 0), 4)
        self.assertEqual(page_number("unknown_file.jpg", 2), 3)

    def test_snippet_generation(self) -> None:
        """Test text snippet formatting."""
        text = "Line One\n\nLine Two\nLine Three\nLine Four"
        res = snippet(text, lines=2)
        self.assertEqual(res, "Line One / Line Two")

    def test_classify_empty_and_short(self) -> None:
        """Test classification of empty or short text."""
        self.assertEqual(classify_page(""), NO_TEXT)
        self.assertEqual(classify_page("   "), NO_TEXT)
        self.assertEqual(classify_page("A short note.", page_num=2), LITTLE_TEXT)

    def test_classify_front_page(self) -> None:
        """Test recognition of front page / masthead."""
        txt = "THE EVENING STAR. Volume XLII. No. 12,345. Washington D.C. Today's Weather Forecast: Rain."
        res = classify_page(txt, page_num=1)
        self.assertIn("Front page", res)

    def test_classify_obituary(self) -> None:
        """Test recognition of death notices and obituaries."""
        txt = (
            "OBITUARY RECORD. The funeral services for Mary White, who passed away "
            "yesterday at the age of 74, will be held tomorrow. Interment in Oak Hill Cemetery."
        )
        res = classify_page(txt, page_num=4)
        self.assertIn("Obituary", res)

    def test_classify_marriage(self) -> None:
        """Test recognition of marriage and wedding notices."""
        txt = (
            "SOCIETY NOTES AND WEDDINGS. A marriage license was issued to John Smith and "
            "Helen Vance. They were united in marriage by Rev. Brown yesterday evening."
        )
        res = classify_page(txt, page_num=5)
        self.assertIn("Marriage", res)

    def test_classify_birth(self) -> None:
        """Test recognition of birth notices."""
        txt = "BIRTH NOTICES. Born to Mr. and Mrs. Arthur Davis, a daughter, yesterday morning at Memorial Hospital."
        res = classify_page(txt, page_num=3)
        self.assertIn("Birth", res)

    def test_classify_legal(self) -> None:
        """Test recognition of legal and estate probate notices."""
        txt = (
            "LEGAL NOTICE. Notice to creditors of the estate of Thomas Miller, deceased. "
            "Letters testamentary having been granted to the undersigned by the Probate Court."
        )
        res = classify_page(txt, page_num=7)
        self.assertIn("Legal", res)

    def test_classify_military(self) -> None:
        """Test recognition of military news and honor rolls."""
        txt = "HONOR ROLL OF OUR BOYS. The following soldiers have enlisted in the 102nd Regiment for military service."
        res = classify_page(txt, page_num=2)
        self.assertIn("Military", res)

    def test_classify_continuation(self) -> None:
        """Test recognition of continued pages."""
        txt = "Continued from Page 1. The hearing resumed this morning before the committee."
        res = classify_page(txt, page_num=2, previous="Obituary or death notice")
        self.assertEqual(res, CONTINUATION)

    def test_name_mentions(self) -> None:
        """Test identifying target names in OCR text."""
        txt = "Arthur Davis and Mrs. Davis attended the service with their cousin John Smith."
        mentions = name_mentions(
            txt, ["Arthur", "Davis", "John", "Smith", "Williams", "X"]
        )
        self.assertIn("Arthur", mentions)
        self.assertIn("Davis", mentions)
        self.assertIn("John", mentions)
        self.assertIn("Smith", mentions)
        self.assertNotIn("Williams", mentions)

    def test_classify_pages(self) -> None:
        """Test batch classifying multiple issue pages."""
        files = ["seq-1.jpg", "seq-2.jpg"]
        texts = [
            "THE DAILY PRESS. Vol. 10 No. 5. Weather forecast: Fair.",
            "OBITUARY. Passed away yesterday at his residence, Mr. John Vance, aged 80.",
        ]
        pages = classify_pages(files, texts, names=["Vance"])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].page, 1)
        self.assertIn("Front page", pages[0].label)
        self.assertEqual(pages[1].page, 2)
        self.assertIn("Obituary", pages[1].label)
        self.assertIn("Vance", pages[1].mentions)


if __name__ == "__main__":
    unittest.main()
