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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Citation, Source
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

    def test_record_keys(self) -> None:
        """A page of a county's site that is not on one of the project's."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        page = "http://chester.pa-roots.com/cem/a.htm"
        with DbTxn("test", db) as trans:
            for title, text, keys in (
                ("Chester County, PA (USGenWeb)", page, ["usgw:" + page[7:]]),
                ("Chester County, PA (USGenWeb)", "p. 4", []),
                ("Family Bible", page, []),
            ):
                source = Source()
                source.set_title(title)
                db.add_source(source, trans)
                citation = Citation()
                citation.set_reference_handle(source.get_handle())
                citation.set_page(text)
                with self.subTest(title=title, text=text):
                    self.assertEqual(self.adapter.record_keys(db, citation), keys)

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
