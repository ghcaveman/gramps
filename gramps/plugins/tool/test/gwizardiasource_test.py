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

"""Unit tests for Internet Archive record source plugin."""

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
from gramps.plugins.tool.gwizardiasource import IaSource, load_on_reg


class TestGwIaSource(unittest.TestCase):
    """Test suite for IaSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "ia")

    def test_available(self) -> None:
        """Test availability check."""
        src = IaSource()
        avail, reason = src.available()
        self.assertTrue(avail)
        self.assertEqual(src.title, "Internet Archive")

    def test_wants_search(self) -> None:
        """Test search eligibility."""
        src = IaSource()
        q_no_years = RecordQuery(given="John", surnames=["Smith"])
        self.assertFalse(src.wants_search(q_no_years))

        q_valid = RecordQuery(
            given="Samuel",
            surnames=["Lincoln"],
            birth_year=1622,
            death_year=1690,
        )
        self.assertTrue(src.wants_search(q_valid))

        q_estimated = RecordQuery(
            given="John", surnames=["Smith"], estimated_birth_year=1850
        )
        self.assertTrue(src.wants_search(q_estimated))

    @staticmethod
    def _mock_client(docs: list[dict]) -> MagicMock:
        """Return a client whose searches return docs."""
        mock_client = MagicMock()
        mock_client.search_records.return_value = {"response": {"docs": docs}}
        mock_client.extract_hits = lambda resp: resp.get("response", {}).get("docs", [])
        return mock_client

    def test_search_with_mock_client(self) -> None:
        """An item naming the person is returned as a match."""
        src = IaSource(
            client=self._mock_client(
                [
                    {
                        "identifier": "memorialofsamue00linc",
                        "title": "Memorial of Samuel Lincoln (1622-1690)",
                        "creator": "Hingham Historical Society",
                        "date": "1908",
                    }
                ]
            )
        )
        query = RecordQuery(
            given="Samuel",
            surnames=["Lincoln"],
            birth_year=1622,
            death_year=1690,
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].key, "memorialofsamue00linc")

    def test_search_skips_surname_only_items(self) -> None:
        """A town or family sharing the surname is not a person match."""
        docs = [
            {
                "identifier": "vitalrecordsofli00linco",
                "title": "Vital records of Lincoln, Massachusetts",
                "creator": "Lincoln, Mass.",
                "date": "1908",
                "description": ["Vital records of Lincoln."],
            }
        ]
        query = RecordQuery(
            given="Samuel",
            surnames=["Lincoln"],
            birth_year=1622,
            death_year=1690,
        )
        self.assertEqual(IaSource(client=self._mock_client(docs)).search(query), [])
        src = IaSource(client=self._mock_client(docs))
        src.include_surname_only = True
        self.assertEqual(len(src.search(query)), 1)


if __name__ == "__main__":
    unittest.main()
