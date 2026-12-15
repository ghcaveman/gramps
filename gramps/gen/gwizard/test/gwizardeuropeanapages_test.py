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

"""Unit tests for Europeana record classification."""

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
from gramps.gen.gwizard.gwizardeuropeanapages import (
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
# TestGwEuropeanaPages
#
# ------------------------------------------------------------
class TestGwEuropeanaPages(unittest.TestCase):
    """Test suite for gwizardeuropeanapages functions."""

    def test_page_number_extraction(self) -> None:
        """Test extraction of sequence numbers."""
        self.assertEqual(page_number("item_001.jpg", 0), 1)
        self.assertEqual(page_number("rec_14", 0), 14)
        self.assertEqual(page_number("no_numbers", 3), 4)

    def test_snippet_generation(self) -> None:
        """Test snippet extraction."""
        txt = "First Line\n\nSecond Line\nThird Line"
        self.assertEqual(snippet(txt, lines=2), "First Line / Second Line")

    def test_classify_empty_and_short(self) -> None:
        """Test empty/short text."""
        self.assertEqual(classify_page(""), NO_TEXT)
        self.assertEqual(classify_page("Short entry", page_num=1), LITTLE_TEXT)

    def test_classify_portrait(self) -> None:
        """Test portrait and painting classification."""
        txt = "Portrait of Johann Sebastian Bach, oil painting on canvas by Haussmann."
        self.assertIn("Portrait", classify_page(txt))

    def test_classify_manuscript(self) -> None:
        """Test letter and correspondence classification."""
        txt = (
            "Personal correspondence and letters from Voltaire to Frederick the Great."
        )
        self.assertIn("Manuscript", classify_page(txt))

    def test_classify_church_record(self) -> None:
        """Test church and parish record classification."""
        txt = "Parish register containing baptism and marriage records from Saint-Germain."
        self.assertIn("Church", classify_page(txt))

    def test_name_mentions(self) -> None:
        """Test name detection in descriptions."""
        txt = "Portrait of Johann Sebastian Bach composed in Leipzig."
        mentions = name_mentions(txt, ["Johann", "Bach", "Mozart"])
        self.assertIn("Johann", mentions)
        self.assertIn("Bach", mentions)
        self.assertNotIn("Mozart", mentions)

    def test_classify_pages(self) -> None:
        """Test batch classification."""
        files = ["asset_1", "asset_2"]
        texts = [
            "Portrait engraving of Rembrandt.",
            "Historical chronicle and history of Amsterdam.",
        ]
        pages = classify_pages(files, texts, names=["Rembrandt"])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].page, 1)
        self.assertEqual(pages[1].page, 2)


if __name__ == "__main__":
    unittest.main()
