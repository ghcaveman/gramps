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
Unit tests for WikiTree in the Multi-Archive Citation Scan's image search:
profile photos in searches and in fetching a cited profile.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from unittest.mock import Mock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_filemerge_citesearch import (
    IMAGE_NO,
    IMAGE_UNKNOWN,
    IMAGE_YES,
    image_state,
    image_urls,
)
from gramps.gen.gwizard.gwizardwikitree import profile_image_data
from gramps.plugins.tool.gwizardwikitreecitesource import WikiTreeCitationSource
from gramps.plugins.tool.gwizardwikitreesource import SEARCH_FIELDS, WikiTreeSource

PROFILE = {
    "Id": 12,
    "Name": "Smith-12",
    "FirstName": "John",
    "LastNameAtBirth": "Smith",
    "BirthDate": "1850-01-01",
    "Photo": "Smith-12.jpg",
    "PhotoData": {"path": "/photo.php/a/b/Smith-12.jpg"},
}


# ------------------------------------------------------------
#
# WikiTreeCitationScanTest
#
# ------------------------------------------------------------
class WikiTreeCitationScanTest(unittest.TestCase):
    """Profile photos for the citation scan."""

    def test_photo_data(self) -> None:
        """Full-size path, file name, none, or not asked."""
        data = profile_image_data(PROFILE)
        self.assertEqual(
            data["image_url"], "https://www.wikitree.com/photo.php/a/b/Smith-12.jpg"
        )
        no_path = dict(PROFILE, PhotoData=None)
        self.assertTrue(profile_image_data(no_path)["image"])
        self.assertEqual(
            profile_image_data(dict(PROFILE, Photo=None, PhotoData=None)),
            {"image": False},
        )
        self.assertEqual(profile_image_data({"Name": "Smith-12"}), {})

    def test_searches_ask_for_photos(self) -> None:
        """Search results include the photo fields."""
        self.assertIn("PhotoData", SEARCH_FIELDS)
        match = WikiTreeSource.to_match(PROFILE)
        self.assertEqual(image_state(match), IMAGE_YES)
        self.assertEqual(
            image_state(WikiTreeSource.to_match({"Name": "Smith-12"})), IMAGE_UNKNOWN
        )
        self.assertEqual(
            image_state(
                WikiTreeSource.to_match(dict(PROFILE, Photo="", PhotoData=None))
            ),
            IMAGE_NO,
        )

    def test_fetch_cited_profile(self) -> None:
        """A cited profile is fetched with its photo (through lookup)."""
        client = Mock()
        client.get_person.return_value = dict(PROFILE)
        client.get_people.return_value = {}
        source = WikiTreeSource(client=client)
        match = WikiTreeCitationSource().fetch_record(source, "Smith-12")
        assert match is not None
        self.assertEqual(match.key, "Smith-12")
        self.assertTrue(image_urls(match))


if __name__ == "__main__":
    unittest.main()
