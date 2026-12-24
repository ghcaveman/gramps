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

"""Unit tests for Library of Congress record source plugin."""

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
from gramps.plugins.tool.gwizardlocsource import LocSource, load_on_reg


# ------------------------------------------------------------
#
# TestGwLocSource
#
# ------------------------------------------------------------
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

    @staticmethod
    def _page(lccn: str, date: str, text: str, state: str = "pennsylvania") -> dict:
        """Return a loc.gov page result."""
        return {
            "title": f"Image 1 of The Gazette, {date}",
            "partof_title": ["The Gazette"],
            "date": date,
            "shelf_id": 1,
            "number_lccn": [lccn],
            "url": f"https://www.loc.gov/resource/{lccn}/{date}/ed-1/?sp=1",
            "description": [text],
            "location_state": [state],
        }

    def test_search_ranks_and_filters_pages(self) -> None:
        """Pages naming the person rank first; impossible pages drop out."""
        client = MagicMock()
        client.search_pages.return_value = {
            "results": [
                self._page("sn10000001", "1890-03-01", "LOCAL BRIEFS AND NOTES"),
                self._page(
                    "sn10000002",
                    "1912-06-05",
                    "The funeral of John Smith, aged 72, will be held Friday.",
                ),
                self._page("sn10000003", "1835-01-01", "John Smith, merchant."),
                self._page("sn10000004", "1890-03-01", "Henry John Smith was elected."),
            ]
        }
        client.extract_hits = lambda resp: resp.get("results", [])
        src = LocSource(client=client)
        query = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1840, death_year=1912
        )
        matches = src.search(query)
        self.assertEqual(
            [m.key for m in matches],
            ["sn10000002/1912-06-05/p1", "sn10000001/1890-03-01/p1"],
        )
        self.assertIn("funeral of John Smith", matches[0].label)
        self.assertEqual(matches[0].candidate.birth_years, (1840, 1840))
        # The first query found pages, so no further queries were sent.
        self.assertEqual(client.search_pages.call_count, 1)

    def test_search_tries_next_query_when_empty(self) -> None:
        """Later queries run only when earlier ones find nothing."""
        client = MagicMock()
        client.search_pages.side_effect = [
            {"results": []},
            {"results": [self._page("sn10000005", "1880-01-01", "John Smith, clerk.")]},
        ]
        client.extract_hits = lambda resp: resp.get("results", [])
        src = LocSource(client=client)
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1840,
            places=["Erie, Pennsylvania"],
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        first, second = client.search_pages.call_args_list
        self.assertEqual(first.kwargs["state"], "pennsylvania")
        self.assertEqual(second.kwargs["state"], "")

    def test_search_passes_spouses(self) -> None:
        """A wife's scan searches "Mrs" with her husband's name."""
        client = MagicMock()
        client.search_pages.return_value = {"results": []}
        client.extract_hits = lambda resp: resp.get("results", [])
        src = LocSource(client=client)
        query = RecordQuery(
            given="Mary",
            surnames=["Jones", "Brown"],
            birth_year=1850,
            gender="female",
            places=["Erie, Pennsylvania"],
        )
        query.spouses = [("John", "Brown")]
        src.search(query)
        sent = [call.kwargs["query"] for call in client.search_pages.call_args_list]
        self.assertEqual(sent, ["Mary Jones", "Mrs John Brown", "Mary Brown"])

    def test_other_first_name_gets_its_turn(self) -> None:
        """
        Another first name is searched after the usual queries, whatever
        their limit, and a page naming the person by it is a match.
        """
        page = self._page(
            "sn1", "1925-05-01", "A tea was given by Miss Peggy Brown, of this city."
        )
        client = MagicMock()
        client.search_pages.side_effect = lambda **kwargs: {
            "results": [page] if kwargs["query"] == "Peggy Brown" else []
        }
        client.extract_hits = lambda resp: resp.get("results", [])
        query = RecordQuery(
            given="Margaret",
            surnames=["Brown", "Green"],
            birth_year=1895,
            death_year=1970,
            gender="female",
            places=["Boston, Massachusetts, USA"],
        )
        if not hasattr(query, "other_givens"):
            self.skipTest("needs a GWizard File Merge with other_givens")
        query.other_givens = ["Peggy"]
        source = LocSource(client=client)
        matches = source.search(query)
        texts = [c.kwargs["query"] for c in client.search_pages.call_args_list]
        self.assertEqual(texts[0], "Margaret Brown")
        self.assertEqual(len(texts), source.max_queries_per_person + 1)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].candidate.given, "Peggy")


# ------------------------------------------------------------
#
# TestNoAnswer
#
# ------------------------------------------------------------
class TestNoAnswer(unittest.TestCase):
    """A query that fails is never reported as nothing found."""

    def _error(self, answer: Any) -> Exception:
        """Return what a search raises when every request gets ``answer``."""
        from gramps.gen.gwizard.gwizardlocmerge import LocCatalogInterface

        usage = MagicMock()
        usage.blocked.return_value = False
        usage.blocked_until.return_value = None
        api = LocCatalogInterface(usage=usage)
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
            LocSource(client=api).search(query)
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
