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

"""Unit tests for DPLA item/record classification."""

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
from gramps.gen.gwizard.gwizarddplapages import (
    LITTLE_TEXT,
    NO_TEXT,
    classify_page,
    classify_pages,
    name_mentions,
    page_number,
    snippet,
)


# ------------------------------------------------------------
#
# TestGwDplaPages
#
# ------------------------------------------------------------
class TestGwDplaPages(unittest.TestCase):
    """Test suite for gwizarddplapages functions."""

    def test_page_number_extraction(self) -> None:
        """Test extraction of sequence numbers."""
        self.assertEqual(page_number("item_001.jpg", 0), 1)
        self.assertEqual(page_number("dpla_asset_12", 0), 12)
        self.assertEqual(page_number("no_numbers", 3), 4)

    def test_snippet_generation(self) -> None:
        """Test snippet extraction."""
        txt = "First Line\n\nSecond Line\nThird Line"
        self.assertEqual(snippet(txt, lines=2), "First Line / Second Line")

    def test_classify_empty_and_short(self) -> None:
        """Test empty/short text."""
        self.assertEqual(classify_page(""), NO_TEXT)
        self.assertEqual(classify_page("Short entry", page_num=1), LITTLE_TEXT)

    def test_classify_photograph(self) -> None:
        """Test photograph and portrait classification."""
        txt = "Photograph portrait of Abraham Lincoln, seated, by Matthew Brady studio."
        self.assertIn("Photograph", classify_page(txt))

    def test_classify_manuscript(self) -> None:
        """Test letter and correspondence classification."""
        txt = "Personal correspondence and letters from Thomas Jefferson regarding the university."
        self.assertIn("Manuscript", classify_page(txt))

    def test_classify_government_doc(self) -> None:
        """Test legal and government record classification."""
        txt = "Court probate and will records filed in Suffolk County court record archives."
        self.assertIn("Government", classify_page(txt))

    def test_name_mentions(self) -> None:
        """Test name detection in descriptions."""
        txt = "Portrait of George Washington and Martha Washington at Mount Vernon."
        mentions = name_mentions(txt, ["George", "Washington", "Martha", "Lincoln"])
        self.assertIn("George", mentions)
        self.assertIn("Washington", mentions)
        self.assertIn("Martha", mentions)
        self.assertNotIn("Lincoln", mentions)

    def test_classify_pages(self) -> None:
        """Test batch classification."""
        files = ["asset_1", "asset_2"]
        texts = [
            "Photograph of the state house.",
            "Historical sketch and history of the town.",
        ]
        pages = classify_pages(files, texts, names=["Boston"])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].page, 1)
        self.assertEqual(pages[1].page, 2)


if __name__ == "__main__":
    unittest.main()
