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
Unit tests for Geni in the Multi-Archive Citation Scan's image search:
profile photos and fetching a cited profile.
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
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citesearch import (
    IMAGE_UNKNOWN,
    IMAGE_YES,
    image_state,
    image_urls,
)
from gramps.plugins.tool.gwizardgenicitesource import GeniCitationSource
from gramps.plugins.tool.gwizardgenisource import GeniSource


def _profile(photo: bool = True) -> dict:
    """A Geni profile of John Smith."""
    profile = {
        "id": "profile-60000000012345",
        "first_name": "John",
        "last_name": "Smith",
        "name": "John Smith",
        "birth": {"date": {"year": 1850}},
        "death": {"date": {"year": 1898}},
    }
    if photo:
        profile["mugshot_urls"] = {
            "thumb": "https://example.org/t.jpg",
            "large": "https://example.org/l.jpg",
        }
    return profile


# ------------------------------------------------------------
#
# GeniCitationScanTest
#
# ------------------------------------------------------------
class GeniCitationScanTest(unittest.TestCase):
    """GeniSource and GeniCitationSource for the citation scan."""

    def setUp(self) -> None:
        """A source on a stand-in client."""
        self.client = MagicMock()
        self.client.search_profiles.return_value = {"results": [_profile()]}
        self.client.extract_hits = lambda resp: resp.get("results", [])
        self.source = GeniSource(client=self.client)
        self.source._blocked = lambda: ""  # type: ignore[method-assign]

    def test_photo(self) -> None:
        """The largest photo is offered; no photo, unknown."""
        person = RecordQuery(
            given="John", surnames=["Smith"], birth_year=1850, death_year=1898
        )
        match = self.source.search(person)[0]
        self.assertEqual(image_state(match), IMAGE_YES)
        self.assertEqual(image_urls(match), ["https://example.org/l.jpg"])
        self.client.search_profiles.return_value = {"results": [_profile(False)]}
        self.assertEqual(image_state(self.source.search(person)[0]), IMAGE_UNKNOWN)

    def test_fetch_record(self) -> None:
        """A cited profile by ID or address; failures raise."""
        self.client.fetch_profile.return_value = _profile()
        adapter = GeniCitationSource()
        key = "https://www.geni.com/people/John-Smith/60000000012345"
        match = adapter.fetch_record(self.source, key)
        assert match is not None
        self.assertEqual(match.key, key)
        self.assertEqual(image_state(match), IMAGE_YES)
        self.client.fetch_profile.assert_called_once_with("60000000012345")
        self.client.fetch_profile.return_value = None
        with self.assertRaises(RuntimeError):
            adapter.fetch_record(self.source, "60000000012345")
        self.assertIsNone(adapter.fetch_record(self.source, "Smith"))


if __name__ == "__main__":
    unittest.main()
