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

"""Unit tests for Library of Congress citation source plugin."""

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
from gramps.plugins.tool.gwizardloccitesource import (
    LCCN_ATTRIBUTE,
    LOC_URL_ATTRIBUTE,
    LocCitationSource,
    load_on_reg,
)


# ------------------------------------------------------------
#
# TestGwLocCiteSource
#
# ------------------------------------------------------------
class TestGwLocCiteSource(unittest.TestCase):
    """Test suite for LocCitationSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "loc")

    def test_record_keys_extraction(self) -> None:
        """Test reading LCCN and LOC_URL from citation attributes."""
        cite_src = LocCitationSource()
        cit = Citation()

        a1 = SrcAttribute()
        a1.set_type(LCCN_ATTRIBUTE)
        a1.set_value("sn83045462")
        cit.add_attribute(a1)

        a2 = SrcAttribute()
        a2.set_type(LOC_URL_ATTRIBUTE)
        a2.set_value("https://www.loc.gov/resource/sn83045462/1865-04-15/ed-1/?sp=1")
        cit.add_attribute(a2)

        keys = cite_src.record_keys(None, cit)
        self.assertIn("sn83045462", keys)
        self.assertIn(
            "https://www.loc.gov/resource/sn83045462/1865-04-15/ed-1/?sp=1", keys
        )

    def test_extra_issues_missing_media(self) -> None:
        """Test flagging citations that have LOC identifiers but no attached media."""
        cite_src = LocCitationSource()
        cit = Citation()
        issues = cite_src.extra_issues(None, cit, ["sn83045462"])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, RECORD_NO_MEDIA)

    def test_relevance_calculation(self) -> None:
        """Test relevance matching between CitationItem and SourceMatch."""
        cite_src = LocCitationSource()
        item = CitationItem(
            handle=CitationHandle("c1"),
            gramps_id=CitationGrampsID("C0001"),
            source_handle=SourceHandle("s1"),
            source_title="Evening Star",
            page="Page 1",
            date_text="1865-04-15",
            year=1865,
            people=[(PersonHandle("p1"), "Abraham Lincoln")],
        )
        match = SourceMatch(
            key="rec1",
            label="The Evening Star, 1865",
            candidate=RecordCandidate(given="Abraham", surnames=["Lincoln"]),
            data={
                "hit": {
                    "title": "The Evening Star (Washington, D.C.)",
                    "partof_title": ["The Evening Star"],
                    "date": "1865-04-15",
                    "description": ["President Abraham Lincoln"],
                }
            },
        )
        rel = cite_src.relevance(item, match)
        self.assertTrue(rel > 0.5)


if __name__ == "__main__":
    unittest.main()
