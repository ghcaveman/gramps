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

"""Unit tests for VA Nationwide Gravesite Locator CitationSource adapter."""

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
from gramps.gen.lib import Attribute, Citation, Source
from gramps.gen.types import PersonHandle
from gramps.plugins.tool.gwizardvaopendatacitesource import (
    VAOpenDataCitationSource,
    load_on_reg,
)


class TestVAOpenDataCitationSource(unittest.TestCase):
    """Test VAOpenDataCitationSource adapter."""

    def setUp(self) -> None:
        """Set up adapter instance."""
        self.adapter = VAOpenDataCitationSource()

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns VAOpenDataCitationSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "vaopendata")

    def test_find_key(self) -> None:
        """Verify extracting decedent key from page, source, or attribute."""
        cit = Citation()
        cit.set_page("Decedent ID 8421099")
        src = Source()
        src.set_title("VA Nationwide Gravesite Locator")
        self.assertEqual(self.adapter.find_key(cit, src), "8421099")

        cit_url = Citation()
        attr = Attribute()
        attr.set_value(
            "https://gravelocator.cem.va.gov/index.html?cemetery=&id=8421099"
        )
        cit_url.add_attribute(attr)
        self.assertEqual(self.adapter.find_key(cit_url, src), "8421099")

    def test_open_record(self) -> None:
        """Verify open_record delegates to VAOpenDataSource.open_merge."""
        mock_source = Mock()
        mock_source.open_merge.return_value = True
        with patch(
            "gramps.plugins.tool.gwizardvaopendatasource.VAOpenDataSource",
            return_value=mock_source,
        ):
            ok = self.adapter.open_record(Mock(), Mock(), PersonHandle("p1"), "8421099")
            self.assertTrue(ok)
            mock_source.open_merge.assert_called_once()
