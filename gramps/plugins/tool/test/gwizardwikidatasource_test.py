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

"""Unit tests for Wikidata as a GWizard Multi-Archive Record Scan source."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import Mock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.plugins.tool.gwizardwikidatasource import (
    WikidataSource,
    load_on_reg,
)

SAMPLE_ENTITY = {
    "id": "Q23",
    "labels": {"en": {"value": "George Washington"}},
    "descriptions": {"en": {"value": "First president of the United States"}},
    "claims": {
        "P569": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1732-02-22T00:00:00Z", "precision": 11},
                    }
                }
            }
        ],
        "P570": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1799-12-14T00:00:00Z", "precision": 11},
                    }
                }
            }
        ],
        "P21": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "wikibase-entityid",
                        "value": {"id": "Q6581097"},
                    }
                }
            }
        ],
    },
}


# ------------------------------------------------------------
#
# TestWikidataSource
#
# ------------------------------------------------------------
class TestWikidataSource(unittest.TestCase):
    """Test Wikidata RecordSource implementation."""

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns WikidataSource instance."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertIsInstance(sources[0], WikidataSource)
        self.assertEqual(sources[0].source_id, "wikidata")

    def test_linked_key(self) -> None:
        """Verify linked_key retrieves QID from Person attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType((AttributeType.CUSTOM, "Wikidata ID")))
        attr.set_value("Q23")
        person.add_attribute(attr)

        source = WikidataSource()
        self.assertEqual(source.linked_key(None, person), "Q23")

    def test_search_and_to_match(self) -> None:
        """Verify search with mock client."""
        client = Mock()
        client.search_full_entities.return_value = [SAMPLE_ENTITY]
        client.get_entity.return_value = SAMPLE_ENTITY

        source = WikidataSource(client=client)
        query = RecordQuery("George", "", ["Washington"], 1732, 1799, "male")
        matches = source.search(query)

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].key, "Q23")
        self.assertIn("George Washington", matches[0].label)
        self.assertEqual(matches[0].url, "https://www.wikidata.org/wiki/Q23")
        self.assertEqual(matches[0].candidate.birth_years, (1732, 1732))
        self.assertEqual(matches[0].candidate.death_years, (1799, 1799))

    def test_search_reports_errors(self) -> None:
        """A failed request is raised, so the scan does not save it as no match."""
        client = Mock()
        client.search_full_entities.side_effect = OSError("offline")
        query = RecordQuery("George", "", ["Washington"], 1732, 1799, "male")
        with self.assertRaises(OSError):
            WikidataSource(client=client).search(query)
        self.assertTrue(client.search_full_entities.call_args.kwargs["raise_errors"])


if __name__ == "__main__":
    unittest.main()
