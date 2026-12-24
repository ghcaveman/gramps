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

"""
Unit tests for Internet Archive in the Multi-Archive Citation Scan's image
search: image data and fetching a cited item.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_filemerge_citesearch import IMAGE_YES, image_state
from gramps.gen.gwizard.gwizardiamerge import image_data
from gramps.plugins.tool.gwizardiacitesource import IaCitationSource
from gramps.plugins.tool.gwizardiasource import IaSource


# ------------------------------------------------------------
#
# IaCitationScanTest
#
# ------------------------------------------------------------
class IaCitationScanTest(unittest.TestCase):
    """IaCitationSource and image data."""

    def test_items_are_linked(self) -> None:
        """A book is linked, not downloaded."""
        self.assertEqual(
            image_data({"identifier": "historyofsmith00"}),
            {"image": True, "download": "link"},
        )
        self.assertEqual(image_data({}), {})

    def test_fetch_record(self) -> None:
        """A cited item by identifier or address; failures raise."""
        client = MagicMock()
        client.fetch_metadata.return_value = {
            "metadata": {"title": "History of the Smith Family", "date": "1908"}
        }
        source = IaSource(client=client)
        adapter = IaCitationSource()
        key = "https://archive.org/details/historyofsmith00"
        match = adapter.fetch_record(source, key)
        assert match is not None
        self.assertEqual(match.key, key)
        self.assertIn("Smith Family", match.label)
        self.assertEqual(image_state(match), IMAGE_YES)
        client.fetch_metadata.assert_called_once_with("historyofsmith00")
        client.fetch_metadata.return_value = None
        with self.assertRaises(RuntimeError):
            adapter.fetch_record(source, "historyofsmith00")

    def test_no_citation_search(self) -> None:
        """Internet Archive leaves citations to the person scan."""
        self.assertIsNone(IaCitationSource().search_citation(IaSource(), None))


if __name__ == "__main__":
    unittest.main()
