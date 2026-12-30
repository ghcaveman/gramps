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

"""Unit tests for OpenSearch as a GWizard Multi-Archive Record Scan source."""

from __future__ import annotations
import unittest
from unittest.mock import Mock, patch

from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardopensearchsource import (
    OpenSearchSource,
    load_on_reg,
)

SAMPLE_REC = {
    "identifier": "elo:7dc7b95c",
    "personname": "Jacobus Bavelaar",
    "first_name": "Jacobus",
    "surname": "Bavelaar",
    "eventtype": "Birth",
    "eventdate": {"year": 1862},
    "eventplace": ["Leiden"],
    "archive": "Heritage Leiden and environs",
    "url": "https://www.openarchieven.nl/elo:7dc7b95c",
}


class TestOpenSearchSource(unittest.TestCase):
    """Test OpenSearch RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.client = Mock()
        self.client.search_person.return_value = [SAMPLE_REC]
        self.client.get_record.return_value = SAMPLE_REC
        self.source = OpenSearchSource(client=self.client)
        self.query = RecordQuery(
            given="Jacobus",
            surnames=["Bavelaar"],
            birth_year=1862,
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns OpenSearchSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "opensearch")

    def test_search(self) -> None:
        """Verify search maps records to SourceMatch instances."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "elo:7dc7b95c")
        self.assertIn("Jacobus Bavelaar", match.label)
        self.assertEqual(match.candidate.given, "Jacobus")
        self.assertEqual(match.candidate.birth_years, (1862, 1862))

    def test_linked_key(self) -> None:
        """Verify reading stored OpenSearch ID attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("OpenSearch ID"))
        attr.set_value("elo:12345")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "elo:12345")

    def test_open_merge(self) -> None:
        """Verify open_merge fetches the record and delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_opensearch_record.return_value = (True, "Merged")
        match = self.source.search(self.query)[0]
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardopensearchlauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_opensearch_record.assert_called_once()
