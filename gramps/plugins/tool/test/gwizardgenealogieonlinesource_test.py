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

"""Unit tests for Genealogie Online as a GWizard Multi-Archive Record Scan source."""

from __future__ import annotations
import unittest
from unittest.mock import Mock, patch

from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardgenealogieonlinesource import (
    GenealogieOnlineSource,
    load_on_reg,
)

SAMPLE_REC = {
    "id": "stamboom-coret/I1",
    "given_name": "Jan",
    "surname": "Coret",
    "birth_date": "ABT 1860",
    "url": "https://www.genealogieonline.nl/stamboom-coret/I1.php",
}


class TestGenealogieOnlineSource(unittest.TestCase):
    """Test Genealogie Online RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.client = Mock()
        self.client.get_publications.return_value = [{"id": 1}, {"id": 2}]
        self.client.get_individuals.return_value = [SAMPLE_REC]
        self.source = GenealogieOnlineSource(client=self.client)
        self.query = RecordQuery(
            given="Jan",
            surnames=["Coret"],
            birth_year=1860,
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns GenealogieOnlineSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "genealogieonline")

    def test_search(self) -> None:
        """Verify search maps records to SourceMatch instances."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "stamboom-coret/I1")
        self.assertIn("Jan", match.label)
        self.assertEqual(match.candidate.given, "Jan")
        self.assertEqual(self.client.get_individuals.call_count, 2)

    def test_search_reuses_answers(self) -> None:
        """Verify people with the same surname cost no more requests."""
        self.source.search(self.query)
        self.source.search(RecordQuery(given="Anna", surnames=["Coret"]))
        self.assertEqual(self.client.get_publications.call_count, 1)
        self.assertEqual(self.client.get_individuals.call_count, 2)

    def test_needs_token(self) -> None:
        """Verify the scans are told when no token is set."""
        self.client.access_token = ""
        self.assertFalse(self.source.available()[0])
        self.client.access_token = "token"
        self.assertTrue(self.source.available()[0])

    def test_open_search(self) -> None:
        """Verify open_search runs the search window for the person."""
        mock_launcher = Mock()
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardgenealogieonlinelauncher": mock_launcher},
        ):
            self.assertTrue(self.source.open_search(Mock(), Mock(), PersonHandle("h1")))
        dialog = mock_launcher.GenealogieOnlineSearchDialog
        self.assertEqual(dialog.call_args.kwargs["target_handle"], "h1")
        dialog.return_value.run.assert_called_once()

    def test_linked_key(self) -> None:
        """Verify reading stored Genealogie Online ID attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("Genealogie Online ID"))
        attr.set_value("stamboom-coret/I1")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "stamboom-coret/I1")

    def test_open_merge(self) -> None:
        """Verify open_merge delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_genealogieonline_record.return_value = (True, "Merged")
        match = self.source.search(self.query)[0]
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardgenealogieonlinelauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_genealogieonline_record.assert_called_once()
