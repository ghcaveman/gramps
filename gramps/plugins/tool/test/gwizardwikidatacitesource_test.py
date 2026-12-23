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

"""Tests for Wikidata citation source in Multi-Archive Citation Scan."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import os
import shutil
import tempfile
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Citation, Source
from gramps.plugins.tool.gwizardwikidatacitesource import (
    WikidataCitationSource,
    entity_qids,
    load_on_reg,
)


# ------------------------------------------------------------
#
# TestWikidataCitationSource
#
# ------------------------------------------------------------
class TestWikidataCitationSource(unittest.TestCase):
    """Test Wikidata CitationSource implementation."""

    def setUp(self) -> None:
        """Create a temporary SQLite database."""
        self.tmp = tempfile.mkdtemp()
        self.db = make_database("sqlite")
        path = os.path.join(self.tmp, "t")
        os.makedirs(path)
        self.db.load(path)

    def tearDown(self) -> None:
        """Clean up database."""
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_load_on_reg(self) -> None:
        """Verify load_on_reg returns WikidataCitationSource."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertIsInstance(sources[0], WikidataCitationSource)
        self.assertEqual(sources[0].source_id, "wikidata")

    def test_entity_qids_from_page(self) -> None:
        """Verify entity QID is extracted when citing Wikidata source."""
        source = Source()
        source.set_title("Wikidata")
        with DbTxn("Add source", self.db) as trans:
            src_handle = self.db.add_source(source, trans)

        cit = Citation()
        cit.set_reference_handle(src_handle)
        cit.set_page("Q23")

        qids = entity_qids(self.db, cit)
        self.assertEqual(qids, ["Q23"])

    def test_waived_issues(self) -> None:
        """Verify waived issues for Wikidata citation."""
        citesource = WikidataCitationSource()
        cit = Citation()
        waived = citesource.waived_issues(self.db, cit, ["Q23"])
        self.assertIn("no_media", waived)
        self.assertIn("page_fragment", waived)


if __name__ == "__main__":
    unittest.main()
