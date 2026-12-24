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

"""Unit tests for Europeana record source plugin."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from typing import Any
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Third-party modules
#
# -------------------------------------------------------------------------
import requests

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceThrottled,
)
from gramps.plugins.tool.gwizardeuropeanasource import EuropeanaSource, load_on_reg


# ------------------------------------------------------------
#
# TestGwEuropeanaSource
#
# ------------------------------------------------------------
class TestGwEuropeanaSource(unittest.TestCase):
    """Test suite for EuropeanaSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "europeana")

    def test_available(self) -> None:
        """Test availability check."""
        src = EuropeanaSource()
        avail, reason = src.available()
        self.assertTrue(avail)
        self.assertEqual(src.title, "Europeana")

    def test_wants_search(self) -> None:
        """Test search eligibility."""
        src = EuropeanaSource()
        q_no_name = RecordQuery(given="", surnames=[])
        self.assertFalse(src.wants_search(q_no_name))

        q_valid = RecordQuery(
            given="Johann",
            surnames=["Bach"],
            birth_year=1685,
            death_year=1750,
            places=["Leipzig, Saxony, Germany"],
        )
        self.assertTrue(src.wants_search(q_valid))

    def test_wants_search_needs_a_european_place(self) -> None:
        """Only people with a place in Europe are searched (europe_only)."""
        src = EuropeanaSource()
        q_us = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1900,
            places=["Boston, Massachusetts, USA"],
        )
        q_italy = RecordQuery(
            given="Luigi",
            surnames=["Rossi"],
            birth_year=1880,
            places=["Camogli (GE)"],
        )
        self.assertFalse(src.wants_search(q_us))
        self.assertTrue(src.wants_search(q_italy))
        src.europe_only = False
        self.assertTrue(src.wants_search(q_us))

    def test_search_with_mock_client(self) -> None:
        """Test search execution returning SourceMatch."""
        mock_client = MagicMock()
        mock_client.search_records.return_value = {
            "items": [
                {
                    "id": "/9200518/item123",
                    "title": ["Johann Sebastian Bach portrait"],
                    "year": ["1750"],
                    "guid": "https://www.europeana.eu/item/9200518/item123",
                }
            ]
        }
        mock_client.extract_hits = lambda resp: resp.get("items", [])

        src = EuropeanaSource(client=mock_client)
        query = RecordQuery(
            given="Johann",
            surnames=["Bach"],
            birth_year=1685,
            death_year=1750,
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].key, "/9200518/item123")

    def test_search_skips_other_people_and_firms(self) -> None:
        """Records that only share the surname are not offered as matches."""
        mock_client = MagicMock()
        mock_client.search_records.return_value = {
            "items": [
                {
                    "id": "/1/other",
                    "title": ["Ritratto di Angelo Rossi"],
                    "year": ["1910"],
                },
                {
                    "id": "/1/firm",
                    "title": ["Fratelli Rossi, cantiere"],
                    "year": ["1905"],
                },
                {
                    "id": "/1/right",
                    "title": ["Rossi, Luigi - fotografia"],
                    "year": ["1910"],
                    "dcDescription": ["Camogli"],
                },
            ]
        }
        mock_client.extract_hits = lambda resp: resp.get("items", [])
        src = EuropeanaSource(client=mock_client)
        query = RecordQuery(
            given="Luigi",
            surnames=["Rossi"],
            birth_year=1880,
            death_year=1950,
            places=["Camogli (GE)"],
        )
        matches = src.search(query)
        self.assertEqual([m.key for m in matches], ["/1/right"])
        self.assertIn("Camogli", matches[0].label)
        sent = mock_client.search_records.call_args_list[0].kwargs
        self.assertIn('"Rossi Luigi"', sent["query"])
        self.assertEqual(sent["creator"], "")

    def test_other_first_name_in_the_first_query(self) -> None:
        """Another first name is searched and matched like the birth name."""
        client = MagicMock()
        client.search_records.return_value = {
            "items": [{"id": "/1/a", "title": ["Portrait of Peggy Brown"]}]
        }
        client.extract_hits = lambda resp: resp.get("items", [])
        query = RecordQuery(
            given="Margaret",
            surnames=["Brown"],
            birth_year=1895,
            death_year=1970,
            gender="female",
            places=["London, England"],
        )
        if not hasattr(query, "other_givens"):
            self.skipTest("needs a GWizard File Merge with other_givens")
        query.other_givens = ["Peggy"]
        matches = EuropeanaSource(client=client).search(query)
        text = client.search_records.call_args_list[0].kwargs["query"]
        self.assertIn('"Margaret Brown"', text)
        self.assertIn('"Peggy Brown"', text)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].candidate.given, "Margaret")


# ------------------------------------------------------------
#
# TestNoAnswer
#
# ------------------------------------------------------------
class TestNoAnswer(unittest.TestCase):
    """A query that fails is never reported as nothing found."""

    def _error(self, answer: Any) -> Exception:
        """Return what a search raises when every request gets ``answer``."""
        from gramps.gen.gwizard.gwizardeuropeanamerge import EuropeanaCatalogInterface

        usage = MagicMock()
        usage.blocked.return_value = False
        usage.blocked_until.return_value = None
        api = EuropeanaCatalogInterface(usage=usage)
        api.session = MagicMock()
        api.session.get.side_effect = answer
        query = RecordQuery(
            given="Mary",
            surnames=["Jones", "Brown"],
            birth_year=1850,
            death_year=1910,
            gender="female",
            places=["Genoa, Italy", "Erie, Pennsylvania, USA"],
        )
        with self.assertRaises(RuntimeError) as caught:
            EuropeanaSource(client=api).search(query)
        self.assertEqual(api.session.get.call_count, 1)
        return caught.exception

    def test_failures(self) -> None:
        """No answer, a busy site and too many requests are told apart."""

        def reply(status: int) -> Any:
            """Return a function giving an HTTP status."""
            return lambda *_args, **_kwargs: MagicMock(
                status_code=status, headers={}, text=""
            )

        slow = requests.ReadTimeout("slow")
        self.assertIsInstance(self._error(slow), RecordSourceNoAnswer)
        self.assertIsInstance(self._error(reply(503)), RecordSourceNoAnswer)
        self.assertIsInstance(self._error(reply(429)), RecordSourceThrottled)


if __name__ == "__main__":
    unittest.main()
