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
from gramps.plugins.tool.gwizarddplasource import DplaSource, load_on_reg


# ------------------------------------------------------------
#
# TestGwDplaSource
#
# ------------------------------------------------------------
class TestGwDplaSource(unittest.TestCase):
    """Test suite for DplaSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual([s.source_id for s in sources], ["dpla"])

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

    @staticmethod
    def _client(*responses: list[dict]) -> MagicMock:
        """Return a fake client answering each search with the next docs."""
        mock_client = MagicMock()
        mock_client.search_items.side_effect = [{"docs": docs} for docs in responses]
        mock_client.extract_hits = lambda resp: resp.get("docs", [])
        return mock_client

    def test_search_drops_surname_only_hits(self) -> None:
        """Items that only share the surname are not offered."""
        client = self._client(
            [
                {"id": "a", "sourceResource": {"title": "Green River ferry"}},
                {"id": "b", "sourceResource": {"title": "Portrait of Edna Green"}},
                {
                    "id": "c",
                    "sourceResource": {
                        "title": "Mill workers",
                        "subject": [{"name": "Green, Walter, 1880-1950"}],
                        "date": {"displayDate": "1910"},
                    },
                },
            ]
        )
        src = DplaSource(client=client)
        query = RecordQuery(
            given="Walter", surnames=["Green"], birth_year=1880, death_year=1950
        )
        matches = src.search(query)
        self.assertEqual([m.key for m in matches], ["c"])
        self.assertGreaterEqual(matches[0].data["confidence"], 90.0)

    def test_search_never_kept_to_a_state(self) -> None:
        """DPLA is searched everywhere; the state only counts in the score."""
        query = RecordQuery(
            given="Oswin",
            surnames=["Thackeray"],
            birth_year=1880,
            death_year=1950,
            places=["Erie, Pennsylvania, United States"],
        )
        hit = [
            {
                "id": "d",
                "sourceResource": {
                    "title": "Oswin Thackeray, grocer",
                    "spatial": [{"state": "Pennsylvania"}],
                },
            }
        ]
        client = self._client(hit)
        matches = DplaSource(client=client).search(query)
        self.assertEqual([m.key for m in matches], ["d"])
        self.assertEqual(client.search_items.call_args.kwargs["state"], "")
        self.assertEqual(client.search_items.call_count, 1)

    def test_search_best_first(self) -> None:
        """Matches are ordered by confidence."""
        client = self._client(
            [
                {"id": "x", "sourceResource": {"title": "Oswin Thackeray"}},
                {
                    "id": "y",
                    "sourceResource": {
                        "title": "Diary",
                        "subject": [{"name": "Thackeray, Oswin, 1851-1922"}],
                    },
                },
            ]
        )
        src = DplaSource(client=client)
        query = RecordQuery(
            given="Oswin", surnames=["Thackeray"], birth_year=1851, death_year=1922
        )
        self.assertEqual([m.key for m in src.search(query)], ["y", "x"])

    def test_wants_search_skips(self) -> None:
        """No dates, recent births and foreign-only people are skipped."""
        src = DplaSource()
        base: dict[str, Any] = {"given": "Oswin", "surnames": ["Thackeray"]}
        self.assertFalse(src.wants_search(RecordQuery(**base)))
        self.assertFalse(src.wants_search(RecordQuery(birth_year=1980, **base)))
        self.assertFalse(
            src.wants_search(RecordQuery(birth_year=1850, places=["Genova"], **base))
        )
        self.assertTrue(src.wants_search(RecordQuery(birth_year=1850, **base)))


# ------------------------------------------------------------
#
# TestNoAnswer
#
# ------------------------------------------------------------
class TestNoAnswer(unittest.TestCase):
    """A query that fails is never reported as nothing found."""

    def _error(self, answer: Any) -> Exception:
        """Return what a search raises when every request gets ``answer``."""
        from gramps.gen.gwizard.gwizarddplamerge import DplaCatalogInterface

        usage = MagicMock()
        usage.blocked.return_value = False
        usage.blocked_until.return_value = None
        api = DplaCatalogInterface(usage=usage)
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
            DplaSource(client=api).search(query)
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
