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
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    RecordSourceUnavailable,
)
from gramps.gen.gwizard.gwizardiamerge import IaTemporaryError
from gramps.plugins.tool.gwizardiasource import IaSource, load_on_reg


# ------------------------------------------------------------
#
# TestGwIaSource
#
# ------------------------------------------------------------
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

    def test_fulltext_search_ranks_mentions(self) -> None:
        """Book passages naming the person are scored; namesakes drop out."""
        client = MagicMock()
        client.search_fulltext.return_value = [
            {
                "identifier": "townrecords00town",
                "title": "Town records",
                "snippets": ["Constable, {{{John Smith}}}. March 26 1676."],
            },
            {
                "identifier": "smithfamily00smit",
                "title": "The Smith family",
                "snippets": ["{{{John Smith}}}, b. Aug. 30, 1837, d. 1901"],
            },
            {
                "identifier": "directory00dire",
                "title": "City directory",
                "snippets": ["Henry {{{John Smith}}} Jennings, clerk"],
            },
        ]
        src = IaSource(client=client)
        query = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1837, death_year=1901
        )
        matches = src.search(query)
        self.assertEqual([m.key for m in matches], ["smithfamily00smit"])
        self.assertIn("b. Aug. 30, 1837", matches[0].label)
        self.assertEqual(matches[0].candidate.birth_years, (1837, 1837))
        client.search_records.assert_not_called()

    def test_fulltext_failure_falls_back_to_catalog(self) -> None:
        """When the full-text service fails, the catalog is searched."""
        client = self._mock_client(
            [{"identifier": "memoirofjohnsm00smit", "title": "Memoir of John Smith"}]
        )
        client.search_fulltext.return_value = None
        src = IaSource(client=client)
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1837)
        matches = src.search(query)
        self.assertEqual([m.key for m in matches], ["memoirofjohnsm00smit"])
        client.search_records.assert_called()

    @staticmethod
    def _source_answering(answers: list) -> IaSource:
        """Return a source whose full-text searches give these answers."""
        client = MagicMock()
        client.search_fulltext.side_effect = answers
        source = IaSource(client=client)
        source.retry_pause = 0.0
        return source

    def test_timeout_is_asked_again(self) -> None:
        """One missing answer is asked for again, and the person is matched."""
        hit = {
            "identifier": "smithfamily00smit",
            "title": "The Smith family",
            "snippets": ["{{{John Smith}}}, b. Aug. 30, 1837, d. 1901"],
        }
        source = self._source_answering([IaTemporaryError("slow"), [hit]])
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1837)
        self.assertEqual([m.key for m in source.search(query)], ["smithfamily00smit"])

    def test_timeout_is_not_no_matches(self) -> None:
        """No answer to one query raises, even if other queries would answer."""
        slow = IaTemporaryError("slow")
        source = self._source_answering([slow, slow, [], []])
        query = RecordQuery(
            given="John", middle="Henry", surnames=["Smith"], birth_year=1837
        )
        with self.assertRaises(IaTemporaryError):
            source.search(query)
        self.assertEqual(source.client().search_fulltext.call_count, 2)
        source.client().search_records.assert_not_called()

    def test_pause_is_not_asked_again(self) -> None:
        """When Internet Archive asks for a pause, it is not asked again."""
        source = self._source_answering([IaTemporaryError("wait", paused=True)])
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1837)
        with self.assertRaises(IaTemporaryError):
            source.search(query)

    def test_stops_when_nobody_gets_an_answer(self) -> None:
        """Three people in a row without an answer: the site is down."""
        slow = IaTemporaryError("slow")
        query = RecordQuery(given="John", surnames=["Smith"], birth_year=1837)
        source = self._source_answering([slow] * 6)
        for _person in range(2):
            with self.assertRaises(IaTemporaryError):
                source.search(query)
        with self.assertRaises(RecordSourceUnavailable):
            source.search(query)

        # An answer in between starts the count again.
        answers = [slow] * 4 + [[]] * 3 + [slow] * 2
        source = self._source_answering(answers)
        source.max_queries_per_person = 1
        for _person in range(2):
            with self.assertRaises(IaTemporaryError):
                source.search(query)
        for _person in range(3):
            self.assertEqual(source.search(query), [])
        with self.assertRaises(IaTemporaryError):
            source.search(query)

    def test_fulltext_search_passes_spouses(self) -> None:
        """A wife's scan searches by her husband's name after her own."""
        client = MagicMock()
        client.search_fulltext.return_value = []
        src = IaSource(client=client)
        query = RecordQuery(
            given="Mary",
            surnames=["Jones", "Brown"],
            birth_year=1850,
            gender="female",
            places=["Erie, Pennsylvania"],
        )
        query.spouses = [("John", "Brown")]
        src.search(query)
        sent = [call.args[0] for call in client.search_fulltext.call_args_list]
        self.assertEqual(len(sent), 3)
        self.assertIn('"Mrs John Brown"', sent[1])


if __name__ == "__main__":
    unittest.main()
