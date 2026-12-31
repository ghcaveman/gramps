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

"""Unit tests for VA Nationwide Gravesite Locator as a Multi-Archive Record Scan source."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import Mock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizardvaopendata import va_record_url
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardvaopendatasource import (
    VAOpenDataSource,
    load_on_reg,
)

SAMPLE_REC = {
    "decedent_id": "8421099",
    "d_first_name": "JOHN",
    "d_last_name": "SMITH",
    "d_birth_date": "04/15/1920",
    "d_death_date": "11/20/1995",
    "cem_name": "NATIONAL CEMETERY",
    "city": "PHOENIX",
    "state": "AZ",
}


class TestVAOpenDataSource(unittest.TestCase):
    """Test VAOpenDataSource RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.client = Mock()
        self.client.search_records.return_value = [SAMPLE_REC]
        self.source = VAOpenDataSource(client=self.client)
        self.query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1920,
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns VAOpenDataSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "vaopendata")

    def test_search(self) -> None:
        """Verify search maps records to SourceMatch instances."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "8421099")
        self.assertIn("SMITH", match.label)
        self.assertEqual(match.candidate.given, "JOHN")
        self.assertEqual(match.url, va_record_url("8421099"))
        # People are buried in other states than they lived in.
        self.assertNotIn("state", self.client.search_records.call_args.kwargs)

    def test_failure_is_raised(self) -> None:
        """A failed search is not saved as one that found nothing."""
        self.client.search_records.side_effect = RuntimeError("down")
        with self.assertRaises(RuntimeError):
            self.source.search(self.query)

    def test_lookup(self) -> None:
        """A linked record is read again by its ID."""
        self.client.get_record.return_value = SAMPLE_REC
        match = self.source.lookup("8421099")
        assert match is not None
        self.assertEqual(match.label, "SMITH, JOHN (NATIONAL CEMETERY)")
        self.client.get_record.return_value = None
        self.assertIsNone(self.source.lookup("1"))

    def test_linked_key(self) -> None:
        """Verify reading stored VA Decedent ID attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("VA Decedent ID"))
        attr.set_value("8421099")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "8421099")

    def test_open_merge(self) -> None:
        """Verify open_merge delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_va_record.return_value = (True, "Merged")
        match = self.source.search(self.query)[0]
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardvaopendatalauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_va_record.assert_called_once()
