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

"""Unit tests for Geni profile classification."""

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
from gramps.gen.gwizard.gwizardgenipages import (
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
# TestGwGeniPages
#
# ------------------------------------------------------------
class TestGwGeniPages(unittest.TestCase):
    """Test suite for gwizardgenipages functions."""

    def test_page_number_extraction(self) -> None:
        """Test extraction of page/sequence numbers."""
        self.assertEqual(page_number("profile-12345", 0), 12345)
        self.assertEqual(page_number("item_2.jpg", 0), 2)
        self.assertEqual(page_number("no_digits", 4), 5)

    def test_snippet_generation(self) -> None:
        """Test snippet extraction."""
        txt = "Line 1\n\nLine 2\nLine 3"
        self.assertEqual(snippet(txt, lines=2), "Line 1 / Line 2")

    def test_classify_empty_and_short(self) -> None:
        """Test empty/short text."""
        self.assertEqual(classify_page(""), NO_TEXT)
        self.assertEqual(classify_page("Brief note", page_num=1), LITTLE_TEXT)

    def test_classify_direct_ancestor(self) -> None:
        """Test direct ancestor profile classification."""
        txt = "Focus person and direct ancestor of the primary tree lineage."
        self.assertIn("Direct ancestor", classify_page(txt))

    def test_classify_spouse(self) -> None:
        """Test spouse classification."""
        txt = "Spouse and husband of Mary Todd Lincoln, married to her in 1842."
        self.assertIn("Spouse", classify_page(txt))

    def test_classify_child(self) -> None:
        """Test child classification."""
        txt = "Daughter of Thomas and Nancy Lincoln."
        self.assertIn("Child", classify_page(txt))

    def test_name_mentions(self) -> None:
        """Test name detection in profile notes."""
        txt = "Abraham Lincoln married Mary Todd and had son Robert Todd Lincoln."
        mentions = name_mentions(txt, ["Abraham", "Lincoln", "Mary", "Todd", "Unknown"])
        self.assertIn("Abraham", mentions)
        self.assertIn("Lincoln", mentions)
        self.assertIn("Mary", mentions)
        self.assertIn("Todd", mentions)
        self.assertNotIn("Unknown", mentions)

    def test_classify_pages(self) -> None:
        """Test batch classification."""
        files = ["node_1", "node_2"]
        texts = [
            "Primary profile and direct ancestor.",
            "Son of the focus person.",
        ]
        pages = classify_pages(files, texts, names=["Lincoln"])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].page, 1)
        self.assertEqual(pages[1].page, 2)


if __name__ == "__main__":
    unittest.main()
