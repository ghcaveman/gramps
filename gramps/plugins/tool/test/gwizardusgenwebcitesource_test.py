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

"""Unit tests for USGenWeb CitationSource adapter."""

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
from gramps.plugins.tool.gwizardusgenwebcitesource import (
    USGenWebCitationSource,
    load_on_reg,
)


class TestUSGenWebCitationSource(unittest.TestCase):
    """Test USGenWebCitationSource adapter."""

    def setUp(self) -> None:
        """Set up adapter instance."""
        self.adapter = USGenWebCitationSource()

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns USGenWebCitationSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "usgenweb")

    def test_find_key(self) -> None:
        """Verify extracting key from citation page, source, or attribute."""
        cit = Citation()
        cit.set_page("https://www.pagenweb.org/~lancaster/cemetery/spring_grove.html")
        src = Source()
        src.set_title("Lancaster County Cemetery Inscriptions (USGenWeb)")
        self.assertEqual(
            self.adapter.find_key(cit, src),
            "usgw:www.pagenweb.org/~lancaster/cemetery/spring_grove.html",
        )

        cit2 = Citation()
        attr = Attribute()
        attr.set_value("usgw:allegheny:42")
        cit2.add_attribute(attr)
        self.assertEqual(self.adapter.find_key(cit2, src), "usgw:allegheny:42")

    def test_open_record(self) -> None:
        """Verify open_record delegates to USGenWebSource.open_merge."""
        mock_source = Mock()
        mock_source.open_merge.return_value = True
        with patch(
            "gramps.plugins.tool.gwizardusgenwebsource.USGenWebSource",
            return_value=mock_source,
        ):
            ok = self.adapter.open_record(
                Mock(), Mock(), PersonHandle("p1"), "usgw:test"
            )
            self.assertTrue(ok)
            mock_source.open_merge.assert_called_once()
