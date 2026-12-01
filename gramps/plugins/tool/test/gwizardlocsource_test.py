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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""Unit tests for Library of Congress record source plugin."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.plugins.tool.gwizardlocsource import LocSource, load_on_reg


class TestGwLocSource(unittest.TestCase):
    """Test suite for LocSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "loc")

    def test_available_and_metadata(self) -> None:
        """Test availability check and basic metadata."""
        src = LocSource()
        avail, reason = src.available()
        self.assertTrue(avail)
        self.assertEqual(reason, "")
        self.assertEqual(src.title, "Library of Congress")

    def test_wants_search(self) -> None:
        """Test criteria for determining if a person should be searched."""
        src = LocSource()
        # Missing vital years
        q_no_years = RecordQuery(given="John", surnames=["Smith"])
        self.assertFalse(src.wants_search(q_no_years))

        # Person alive within Chronicling America date range
        q_valid = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
            places=["Illinois"],
        )
        self.assertTrue(src.wants_search(q_valid))

        # Died before 1770
        q_ancient = RecordQuery(
            given="Ancient",
            surnames=["Ancestor"],
            birth_year=1600,
            death_year=1660,
        )
        self.assertFalse(src.wants_search(q_ancient))

    def test_search_with_mock_client(self) -> None:
        """Test search dispatching to client and returning SourceMatch."""
        mock_client = MagicMock()
        mock_client.search_pages.return_value = {
            "results": [
                {
                    "title": "The Star, 1865",
                    "partof_title": ["The Star"],
                    "date": "1865-04-15",
                    "shelf_id": 1,
                    "number_lccn": ["sn12345678"],
                    "url": "https://www.loc.gov/resource/sn12345678/1865-04-15/ed-1/?sp=1",
                    "description": ["President Abraham Lincoln death."],
                    "location_city": ["Washington"],
                    "location_state": ["District of Columbia"],
                }
            ]
        }
        mock_client.extract_hits = lambda resp: resp.get("results", [])

        src = LocSource(client=mock_client)
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "sn12345678/1865-04-15/p1")
        self.assertIn("The Star", match.label)


if __name__ == "__main__":
    unittest.main()
