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

"""Unit tests for Geni record source plugin."""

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
from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface
from gramps.gen.gwizard.gwizardgeniusage import GeniUsage
from gramps.plugins.tool.gwizardgenisource import GeniSource, load_on_reg


# ------------------------------------------------------------
#
# TestGwGeniSource
#
# ------------------------------------------------------------
class TestGwGeniSource(unittest.TestCase):
    """Test suite for GeniSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "geni")

    def test_available(self) -> None:
        """Test availability check."""
        src = GeniSource()
        avail, reason = src.available()
        self.assertTrue(avail)
        self.assertEqual(src.title, "Geni")

    def test_wants_search(self) -> None:
        """Test search eligibility."""
        src = GeniSource()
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
        mock_client.search_profiles.return_value = {
            "results": [
                {
                    "id": "profile-60000000012345",
                    "first_name": "Abraham",
                    "last_name": "Lincoln",
                    "name": "Abraham Lincoln",
                    "birth": {"date": {"year": 1809}},
                    "death": {"date": {"year": 1865}},
                }
            ]
        }
        mock_client.extract_hits = lambda resp: resp.get("results", [])

        src = GeniSource(client=mock_client)
        query = RecordQuery(
            given="Abraham",
            surnames=["Lincoln"],
            birth_year=1809,
            death_year=1865,
        )
        matches = src.search(query)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].key, "profile-60000000012345")

    def test_refused_search_stops_further_requests(self) -> None:
        """After Geni refuses profile search, no more requests are sent."""
        refused = MagicMock()
        refused.status_code = 403
        refused.headers = {}
        refused.json.return_value = {
            "error": {"type": "ApiException", "message": "Subscription required"}
        }
        refused.text = "Subscription required"
        client = GeniCatalogInterface(api_key="test-token", usage=GeniUsage(None))
        client.session = MagicMock()
        client.session.get.return_value = refused

        src = GeniSource(client=client)
        self.assertEqual(src.available(), (True, ""))
        query = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1850, death_year=1920
        )
        with self.assertRaises(RuntimeError) as first:
            src.search(query)
        self.assertIn("Geni Pro", str(first.exception))
        self.assertEqual(client.session.get.call_count, 1)

        with self.assertRaises(RuntimeError):
            src.search(query)
        self.assertEqual(client.session.get.call_count, 1)

        available, reason = src.available()
        self.assertFalse(available)
        self.assertIn("Subscription required", reason)
        self.assertEqual(src.requests_left(), 0)
        self.assertIn("Subscription required", src.usage_text())

    def test_other_first_name_searched_after_birth_name(self) -> None:
        """Another first name is searched when the birth name finds nobody."""
        profile = {
            "id": "profile-1",
            "first_name": "Peggy",
            "last_name": "Brown",
            "name": "Peggy Brown",
            "birth": {"date": {"year": 1895}},
            "death": {"date": {"year": 1970}},
        }
        client = MagicMock()
        client.search_profiles.side_effect = [{"results": []}, {"results": [profile]}]
        client.extract_hits = lambda resp: resp.get("results", [])
        query = RecordQuery(
            given="Margaret",
            surnames=["Brown"],
            birth_year=1895,
            death_year=1970,
            gender="female",
            places=["Boston, Massachusetts, USA"],
        )
        if not hasattr(query, "other_givens"):
            self.skipTest("needs a GWizard File Merge with other_givens")
        query.other_givens = ["Peggy"]
        matches = GeniSource(client=client).search(query)
        names = [c.kwargs["first_name"] for c in client.search_profiles.call_args_list]
        self.assertEqual(names, ["Margaret", "Peggy"])
        self.assertEqual([m.key for m in matches], ["profile-1"])


# ------------------------------------------------------------
#
# TestNoAnswer
#
# ------------------------------------------------------------
class TestNoAnswer(unittest.TestCase):
    """A query that fails is never reported as nothing found."""

    def _error(self, answer: Any) -> Exception:
        """Return what a search raises when every request gets ``answer``."""
        from gramps.gen.gwizard.gwizardgenimerge import GeniCatalogInterface

        usage = MagicMock()
        usage.blocked.return_value = False
        usage.blocked_until.return_value = None
        api = GeniCatalogInterface(usage=usage)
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
            GeniSource(client=api).search(query)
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
