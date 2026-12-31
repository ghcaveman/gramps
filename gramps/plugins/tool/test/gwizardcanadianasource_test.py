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

"""Unit tests for Canadiana as a GWizard Multi-Archive Record Scan source."""

from __future__ import annotations
import unittest
from unittest.mock import Mock, patch

from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardcanadianasource import (
    CanadianaSource,
    load_on_reg,
)

SAMPLE_REC = {
    "title": "Tremblay family records : C-4217",
    "identifier": "lac_reel_c4217",
    "given_name": "Joseph",
    "surname": "Tremblay",
    "url": "https://heritage.canadiana.ca/view/oocihm.lac_reel_c4217",
}


class TestCanadianaSource(unittest.TestCase):
    """Test Canadiana RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.client = Mock()
        self.client.search_records.return_value = [SAMPLE_REC]
        self.source = CanadianaSource(client=self.client)
        self.query = RecordQuery(
            given="Joseph",
            surnames=["Tremblay"],
            birth_year=1810,
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns CanadianaSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "canadiana")

    def test_search(self) -> None:
        """Verify search maps records to SourceMatch instances."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "lac_reel_c4217")
        self.assertIn("Tremblay", match.label)
        self.assertEqual(match.candidate.given, "Joseph")

    def test_linked_key(self) -> None:
        """Verify reading stored Canadiana ID attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("Canadiana ID"))
        attr.set_value("lac_reel_c4217")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "lac_reel_c4217")

    def test_open_merge(self) -> None:
        """Verify open_merge delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_canadiana_record.return_value = (True, "Merged")
        match = self.source.search(self.query)[0]
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardcanadianalauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_canadiana_record.assert_called_once()

    def test_open_search(self) -> None:
        """Verify open_search runs the search window for the person."""
        mock_launcher = Mock()
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardcanadianalauncher": mock_launcher},
        ):
            self.assertTrue(self.source.open_search(Mock(), Mock(), PersonHandle("h1")))
        dialog = mock_launcher.CanadianaSearchDialog
        self.assertEqual(dialog.call_args.kwargs["target_handle"], "h1")
        dialog.return_value.run.assert_called_once()
        dialog.return_value.destroy.assert_called_once()
