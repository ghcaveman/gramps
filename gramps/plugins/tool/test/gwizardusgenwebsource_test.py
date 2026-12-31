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

"""Unit tests for USGenWeb as a Multi-Archive Record Scan source."""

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
from gramps.gen.gwizard.gwizard_base import RecordCandidate, RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.gen.lib import Attribute, AttributeType, Person
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardusgenwebsource import (
    USGenWebSource,
    load_on_reg,
)

SAMPLE_REC = {
    "identifier": "usgw:lancaster:123",
    "surname": "SMITH",
    "given_name": "John P.",
    "birth_date": "1845",
    "death_date": "1912",
    "cemetery_name": "Spring Grove Cemetery",
    "county": "Lancaster",
    "state": "PA",
    "url": "https://www.pagenweb.org/~lancaster/cemetery/spring_grove.html",
}


class TestUSGenWebSource(unittest.TestCase):
    """Test USGenWebSource RecordSource adapter."""

    def setUp(self) -> None:
        """Set up mock client and source."""
        self.client = Mock()
        self.client.search_county_records.return_value = [SAMPLE_REC]
        self.source = USGenWebSource(client=self.client)
        self.query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1845,
            places=["Paradise, Lancaster, Pennsylvania, USA"],
        )

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns USGenWebSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "usgenweb")

    def test_search(self) -> None:
        """Verify search maps records to SourceMatch instances."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.key, "usgw:lancaster:123")
        self.assertIn("SMITH", match.label)
        self.assertEqual(match.candidate.given, "John P.")

    def test_search_counties(self) -> None:
        """Each known county of the person's places is searched, others not."""
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            places=[
                "New Martinsville, Wetzel, West Virginia, USA",
                "Belmont County, Ohio",
                "Pittsburgh, Pennsylvania",
                "Austin, Travis, Texas",
            ],
        )
        self.source.search(query)
        calls = self.client.search_county_records.call_args_list
        self.assertEqual(
            [(c.kwargs["state"], c.kwargs["county"]) for c in calls],
            [("WV", "Wetzel"), ("OH", "Belmont")],
        )
        self.client.search_county_records.reset_mock()
        self.assertEqual(self.source.search(RecordQuery(surnames=["Smith"])), [])
        self.client.search_county_records.assert_not_called()

    def test_failed_county(self) -> None:
        """A county that does not open is reported, unless another one did."""
        self.client.search_county_records.side_effect = RuntimeError("no site")
        with self.assertRaises(RuntimeError):
            self.source.search(self.query)

    def test_linked_key(self) -> None:
        """Verify reading stored USGenWeb ID attribute."""
        person = Person()
        attr = Attribute()
        attr.set_type(AttributeType("USGenWeb ID"))
        attr.set_value("usgw:lancaster:123")
        person.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, person), "usgw:lancaster:123")

    def test_open_merge(self) -> None:
        """Verify open_merge delegates to launcher."""
        mock_launcher = Mock()
        mock_launcher.merge_usgenweb_record.return_value = (True, "Merged")
        match = self.source.search(self.query)[0]
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardusgenweblauncher": mock_launcher},
        ):
            ok = self.source.open_merge(
                Mock(), Mock(), PersonHandle("h1"), match, parent=None
            )
            self.assertTrue(ok)
            mock_launcher.merge_usgenweb_record.assert_called_once()

    def test_open_with_only_an_id(self) -> None:
        """A cited page is opened in the search window, to pick the burial."""
        launcher = Mock()
        match = SourceMatch("usgw:a.ohgenweb.org/b.html", "x", RecordCandidate())
        with patch.dict(
            "sys.modules", {"gramps.gui.gwizard.gwizardusgenweblauncher": launcher}
        ):
            self.source.open_merge(Mock(), Mock(), PersonHandle("h1"), match)
        launcher.merge_usgenweb_record.assert_not_called()
        self.assertEqual(
            launcher.USGenWebSearchDialog.call_args.kwargs["page_url"],
            "http://a.ohgenweb.org/b.html",
        )
