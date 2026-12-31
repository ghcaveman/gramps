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

"""Unit tests for Portale Antenati as a GWizard Multi-Archive Record Scan source."""

from __future__ import annotations
import unittest
from unittest.mock import Mock, patch

from gramps.gen.gwizard.gwizard_base import RecordCandidate, RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardantenatisource import (
    AntenatiSource,
    load_on_reg,
)


class TestAntenatiSource(unittest.TestCase):
    """Test Antenati RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.source = AntenatiSource()
        self.query = RecordQuery(
            given="Giuseppe",
            surnames=["Rossi"],
            birth_year=1875,
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns AntenatiSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "antenati")

    def test_never_claims_a_search(self) -> None:
        """Verify the scans are told Antenati cannot be searched from here."""
        available, reason = self.source.available()
        self.assertFalse(available)
        self.assertIn("browser", reason)
        with self.assertRaises(RuntimeError):
            self.source.search(self.query)

    def test_open_search(self) -> None:
        """Verify open_search runs the search window for the person."""
        mock_launcher = Mock()
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardantenatilauncher": mock_launcher},
        ):
            self.assertTrue(self.source.open_search(Mock(), Mock(), PersonHandle("h1")))
        dialog = mock_launcher.AntenatiSearchDialog
        self.assertEqual(dialog.call_args.kwargs["target_handle"], "h1")
        dialog.return_value.run.assert_called_once()

    def test_linked_key(self) -> None:
        """Verify reading stored Antenati ARK attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("Antenati ARK"))
        attr.set_value("ark:/12657/ws93j2")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "ark:/12657/ws93j2")

    def test_open_merge(self) -> None:
        """Verify open_merge delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_antenati_record.return_value = (True, "Merged")
        key = "ark:/12657/an_ua1"
        match = SourceMatch(key, key, RecordCandidate())
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardantenatilauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_antenati_record.assert_called_once()
        record = mock_launcher.merge_antenati_record.call_args.args[1]
        self.assertEqual(record["identifier"], key)
