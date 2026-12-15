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

"""Unit tests for Geni citation source plugin."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.types import (
    CitationGrampsID,
    CitationHandle,
    PersonHandle,
    SourceHandle,
)
from gramps.gen.lib import Citation, SrcAttribute
from gramps.gen.gwizard.gwizard_base import RecordCandidate
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    CitationItem,
    RECORD_NO_MEDIA,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import SourceMatch
from gramps.plugins.tool.gwizardgenicitesource import (
    GENI_ID_ATTRIBUTE,
    GENI_URL_ATTRIBUTE,
    GeniCitationSource,
    load_on_reg,
)


# ------------------------------------------------------------
#
# TestGwGeniCiteSource
#
# ------------------------------------------------------------
class TestGwGeniCiteSource(unittest.TestCase):
    """Test suite for GeniCitationSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "geni")

    def test_record_keys_extraction(self) -> None:
        """Test reading GENI_ID and GENI_URL from citation attributes."""
        cite_src = GeniCitationSource()
        cit = Citation()

        a1 = SrcAttribute()
        a1.set_type(GENI_ID_ATTRIBUTE)
        a1.set_value("profile-60000000012345")
        cit.add_attribute(a1)

        a2 = SrcAttribute()
        a2.set_type(GENI_URL_ATTRIBUTE)
        a2.set_value(
            "https://www.geni.com/people/Abraham-Lincoln/profile-60000000012345"
        )
        cit.add_attribute(a2)

        keys = cite_src.record_keys(None, cit)
        self.assertIn("profile-60000000012345", keys)
        self.assertIn(
            "https://www.geni.com/people/Abraham-Lincoln/profile-60000000012345", keys
        )

    def test_extra_issues_missing_media(self) -> None:
        """Test flagging citations that have Geni identifiers but no attached media."""
        cite_src = GeniCitationSource()
        cit = Citation()
        issues = cite_src.extra_issues(None, cit, ["profile-60000000012345"])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, RECORD_NO_MEDIA)

    def test_relevance_calculation(self) -> None:
        """Test relevance matching between CitationItem and SourceMatch."""
        cite_src = GeniCitationSource()
        item = CitationItem(
            handle=CitationHandle("c1"),
            gramps_id=CitationGrampsID("C0001"),
            source_handle=SourceHandle("s1"),
            source_title="Geni World Family Tree",
            page="Profile 12345",
            date_text="1865",
            year=1865,
            people=[(PersonHandle("p1"), "Abraham Lincoln")],
        )
        match = SourceMatch(
            key="profile-60000000012345",
            label="Abraham Lincoln",
            candidate=RecordCandidate(given="Abraham", surnames=["Lincoln"]),
            data={
                "hit": {
                    "id": "profile-60000000012345",
                    "display_name": "Abraham Lincoln",
                    "birth_year": 1809,
                    "death_year": 1865,
                }
            },
        )
        rel = cite_src.relevance(item, match)
        self.assertTrue(rel >= 0.5)


if __name__ == "__main__":
    unittest.main()
