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

"""Unit tests for DPLA citation source plugin."""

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
from gramps.plugins.tool.gwizarddplacitesource import (
    DPLA_ID_ATTRIBUTE,
    DPLA_URL_ATTRIBUTE,
    DplaCitationSource,
    load_on_reg,
)


# ------------------------------------------------------------
#
# TestGwDplaCiteSource
#
# ------------------------------------------------------------
class TestGwDplaCiteSource(unittest.TestCase):
    """Test suite for DplaCitationSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual([s.source_id for s in sources], ["dpla"])

    def test_record_keys_extraction(self) -> None:
        """Test reading DPLA_ID and DPLA_URL from citation attributes."""
        cite_src = DplaCitationSource()
        cit = Citation()

        a1 = SrcAttribute()
        a1.set_type(DPLA_ID_ATTRIBUTE)
        a1.set_value("item-12345")
        cit.add_attribute(a1)

        a2 = SrcAttribute()
        a2.set_type(DPLA_URL_ATTRIBUTE)
        a2.set_value("https://dp.la/item/item-12345")
        cit.add_attribute(a2)

        keys = cite_src.record_keys(None, cit)
        self.assertIn("item-12345", keys)
        self.assertIn("https://dp.la/item/item-12345", keys)

    def test_extra_issues_missing_media(self) -> None:
        """Test flagging citations that have DPLA identifiers but no attached media."""
        cite_src = DplaCitationSource()
        cit = Citation()
        issues = cite_src.extra_issues(None, cit, ["item-12345"])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, RECORD_NO_MEDIA)

    def test_relevance_calculation(self) -> None:
        """Test relevance matching between CitationItem and SourceMatch."""
        cite_src = DplaCitationSource()
        item = CitationItem(
            handle=CitationHandle("c1"),
            gramps_id=CitationGrampsID("C0001"),
            source_handle=SourceHandle("s1"),
            source_title="Portrait of Abraham Lincoln",
            page="Item 12345",
            date_text="1865",
            year=1865,
            people=[(PersonHandle("p1"), "Abraham Lincoln")],
        )
        match = SourceMatch(
            key="item-12345",
            label="Abraham Lincoln portrait",
            candidate=RecordCandidate(given="Abraham", surnames=["Lincoln"]),
            data={
                "hit": {
                    "id": "item-12345",
                    "sourceResource": {
                        "title": ["Portrait of Abraham Lincoln"],
                        "date": {"displayDate": "1865"},
                    },
                }
            },
        )
        rel = cite_src.relevance(item, match)
        self.assertTrue(rel >= 0.5)


if __name__ == "__main__":
    unittest.main()
