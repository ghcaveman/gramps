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

"""Unit tests for DPLA record source plugin."""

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
from gramps.plugins.tool.gwizarddplasource import DplaSource, load_on_reg


class TestGwDplaSource(unittest.TestCase):
    """Test suite for DplaSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "dpla")

    def test_available(self) -> None:
        """Test availability check."""
        src = DplaSource()
        avail, reason = src.available()
        self.assertTrue(avail)
        self.assertEqual(src.title, "DPLA")

    def test_wants_search(self) -> None:
        """Test search eligibility."""
        src = DplaSource()
        q_no_name = RecordQuery(given="", surnames=[])
        self.assertFalse(src.wants_search(q_no_name))

        q_valid = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        self.assertTrue(src.wants_search(q_valid))

    def test_search_with_mock_client(self) -> None:
        """Test search execution returning SourceMatch."""
        mock_client = MagicMock()
        mock_client.search_items.return_value = {
            "docs": [
                {
                    "id": "item123",
                    "sourceResource": {
                        "title": ["Abraham Lincoln portrait"],
                        "date": {"displayDate": "1864"},
                        "description": ["Photograph of Lincoln."],
                    },
                    "isShownAt": "https://dp.la/item/item123",
                }
            ]
        }
        mock_client.extract_hits = lambda resp: resp.get("docs", [])

        src = DplaSource(client=mock_client)
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].key, "item123")


if __name__ == "__main__":
    unittest.main()
