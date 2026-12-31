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
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizardvaopendata import va_record_url
from gramps.gen.lib import Citation, Source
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

    def test_record_keys(self) -> None:
        """The page of the VA's source, or a record named anywhere."""
        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        with DbTxn("test", db) as trans:
            for title, page, keys in (
                ("VA Nationwide Gravesite Locator", "Decedent ID 8421099", ["8421099"]),
                ("VA Nationwide Gravesite Locator", "8421099", ["8421099"]),
                ("Burials", f"see {va_record_url('8421099')}", ["8421099"]),
                ("Burials", "8421099", []),
                ("Virginia Deaths", "Richmond, VA 23220", []),
            ):
                source = Source()
                source.set_title(title)
                db.add_source(source, trans)
                citation = Citation()
                citation.set_reference_handle(source.get_handle())
                citation.set_page(page)
                with self.subTest(title=title, page=page):
                    self.assertEqual(self.adapter.record_keys(db, citation), keys)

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
