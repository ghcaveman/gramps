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

"""Unit tests for Europeana citation source plugin."""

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
from gramps.plugins.tool.gwizardeuropeanacitesource import (
    EUROPEANA_ID_ATTRIBUTE,
    EUROPEANA_URL_ATTRIBUTE,
    EuropeanaCitationSource,
    load_on_reg,
)


# ------------------------------------------------------------
#
# TestGwEuropeanaCiteSource
#
# ------------------------------------------------------------
class TestGwEuropeanaCiteSource(unittest.TestCase):
    """Test suite for EuropeanaCitationSource plugin."""

    def test_load_on_reg(self) -> None:
        """Test plugin registration callback."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_id, "europeana")

    def test_record_keys_extraction(self) -> None:
        """Test reading EUROPEANA_ID and EUROPEANA_URL from citation attributes."""
        cite_src = EuropeanaCitationSource()
        cit = Citation()

        a1 = SrcAttribute()
        a1.set_type(EUROPEANA_ID_ATTRIBUTE)
        a1.set_value("/9200518/item-12345")
        cit.add_attribute(a1)

        a2 = SrcAttribute()
        a2.set_type(EUROPEANA_URL_ATTRIBUTE)
        a2.set_value("https://www.europeana.eu/item/9200518/item-12345")
        cit.add_attribute(a2)

        keys = cite_src.record_keys(None, cit)
        self.assertIn("/9200518/item-12345", keys)
        self.assertIn("https://www.europeana.eu/item/9200518/item-12345", keys)

    def test_extra_issues_missing_media(self) -> None:
        """Test flagging citations that have Europeana identifiers but no attached media."""
        cite_src = EuropeanaCitationSource()
        cit = Citation()
        issues = cite_src.extra_issues(None, cit, ["/9200518/item-12345"])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, RECORD_NO_MEDIA)

    def test_relevance_calculation(self) -> None:
        """Test relevance matching between CitationItem and SourceMatch."""
        cite_src = EuropeanaCitationSource()
        item = CitationItem(
            handle=CitationHandle("c1"),
            gramps_id=CitationGrampsID("C0001"),
            source_handle=SourceHandle("s1"),
            source_title="Portrait of Johann Sebastian Bach",
            page="Item 12345",
            date_text="1750",
            year=1750,
            people=[(PersonHandle("p1"), "Johann Sebastian Bach")],
        )
        match = SourceMatch(
            key="/9200518/item-12345",
            label="Johann Sebastian Bach portrait",
            candidate=RecordCandidate(
                given="Johann", middle="Sebastian", surnames=["Bach"]
            ),
            data={
                "hit": {
                    "id": "/9200518/item-12345",
                    "title": ["Portrait of Johann Sebastian Bach"],
                    "year": ["1750"],
                }
            },
        )
        rel = cite_src.relevance(item, match)
        self.assertTrue(rel >= 0.5)


if __name__ == "__main__":
    unittest.main()
