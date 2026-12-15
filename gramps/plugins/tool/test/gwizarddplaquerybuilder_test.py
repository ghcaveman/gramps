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

"""Unit tests for DPLA query builder."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.gwizarddplaquerybuilder import (
    _extract_name_parts,
    _extract_us_states,
    build_dpla_queries,
    build_primary_dpla_query,
    is_valid_dpla_hit,
    STATE_NEVER,
    STATE_ONLY,
    queries_for_record_query,
    skip_reason,
)
from gramps.gen.gwizard.gwizard_base import RecordQuery


# ------------------------------------------------------------
#
# TestGwDplaQueryBuilder
#
# ------------------------------------------------------------
class TestGwDplaQueryBuilder(unittest.TestCase):
    """Test suite for gwizarddplaquerybuilder functions."""

    def test_extract_name_parts(self) -> None:
        """Test name extraction."""
        names = ["Abraham /Lincoln/"]
        given, surnames = _extract_name_parts(names, married_surnames=set())
        self.assertIn("Abraham", given)
        self.assertIn("Lincoln", surnames)

    def test_extract_us_states(self) -> None:
        """Test US state mapping."""
        places = ["Springfield, Illinois", "Boston, MA"]
        states = _extract_us_states(places)
        self.assertIn("Illinois", states)
        self.assertIn("Massachusetts", states)

    def test_build_dpla_queries(self) -> None:
        """Test query generation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "birth_year": 1809,
            "death_year": 1865,
            "places": ["Springfield, Illinois"],
        }
        queries = build_dpla_queries(ind)
        self.assertTrue(len(queries) >= 1)
        self.assertIn('"Abraham Lincoln"', queries[0]["query"])
        self.assertIn('"Lincoln, Abraham"', queries[0]["query"])

    def test_build_primary_dpla_query(self) -> None:
        """Test primary query generation."""
        ind = {
            "names": ["George /Washington/"],
            "birth_year": 1732,
            "death_year": 1799,
        }
        primary = build_primary_dpla_query(ind)
        self.assertIsNotNone(primary)
        assert primary is not None
        self.assertIn("George Washington", primary["query"])

    def test_is_valid_dpla_hit(self) -> None:
        """Test hit validation."""
        ind = {
            "names": ["Abraham /Lincoln/"],
            "married_surnames": set(),
        }
        self.assertTrue(is_valid_dpla_hit("Portrait of Abraham Lincoln", ind))
        self.assertTrue(is_valid_dpla_hit("Photograph", ind, "Lincoln, Abraham"))
        # The surname alone does not name the person.
        self.assertFalse(is_valid_dpla_hit("Portrait of Lincoln", ind))
        self.assertFalse(is_valid_dpla_hit("Portrait of Washington", ind))

    def test_first_name_before_nickname(self) -> None:
        """The first given name leads; nicknames come last."""
        given, _surnames = _extract_name_parts(
            ['Lettie Ann "Lou" /Brambleton/'], married_surnames=set()
        )
        self.assertEqual(given[0], "Lettie")
        self.assertEqual(given[-1], "Lou")

    def test_skip_reasons(self) -> None:
        """People DPLA is unlikely to hold are not searched."""
        base: dict[str, Any] = {"given": "Oswin", "surnames": ["Thackeray"]}
        self.assertEqual(skip_reason(RecordQuery(given="Oswin")), "name")
        self.assertEqual(skip_reason(RecordQuery(**base)), "dates")
        self.assertEqual(skip_reason(RecordQuery(birth_year=1975, **base)), "recent")
        self.assertEqual(
            skip_reason(RecordQuery(birth_year=1975, death_year=2020, **base)), ""
        )
        # Died as a young child.
        self.assertEqual(
            skip_reason(RecordQuery(birth_year=1889, death_year=1889, **base)),
            "child",
        )
        self.assertEqual(
            skip_reason(
                RecordQuery(birth_year=1850, places=["Genova", "Lyon, France"], **base)
            ),
            "foreign",
        )
        self.assertEqual(
            skip_reason(
                RecordQuery(birth_year=1850, places=["Genova", "Erie, PA"], **base)
            ),
            "",
        )

    def test_state_modes(self) -> None:
        """Searches never kept to a state, or only kept to the main one."""
        query = RecordQuery(
            given="Oswin",
            surnames=["Thackeray"],
            birth_year=1880,
            places=["Erie, PA", "Erie, Pennsylvania", "Salem, Oregon"],
        )
        never = queries_for_record_query(query, STATE_NEVER)
        self.assertEqual(len(never), 1)
        self.assertNotIn("state", never[0])
        only = queries_for_record_query(query, STATE_ONLY)
        self.assertEqual([q["state"] for q in only], ["Pennsylvania"])
        query.places = ["Genova", "Same Place"]
        self.assertEqual(queries_for_record_query(query, STATE_ONLY), [])

    def test_state_only_for_common_surnames(self) -> None:
        """Common surnames search the person's state first; rare ones do not."""
        places = ["Erie, Pennsylvania", "Erie, Pennsylvania"]
        common = queries_for_record_query(
            RecordQuery(
                given="Walter", surnames=["Green"], birth_year=1880, places=places
            )
        )
        self.assertEqual(len(common), 2)
        self.assertEqual(common[0]["state"], "Pennsylvania")
        self.assertNotIn("state", common[1])
        rare = queries_for_record_query(
            RecordQuery(
                given="Oswin", surnames=["Thackeray"], birth_year=1880, places=places
            )
        )
        self.assertEqual(len(rare), 1)
        self.assertNotIn("state", rare[0])
        self.assertEqual(rare[0]["start_year"], "1880")


if __name__ == "__main__":
    unittest.main()
