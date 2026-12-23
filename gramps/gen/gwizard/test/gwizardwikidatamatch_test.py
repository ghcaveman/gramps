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

"""Tests for scoring Wikidata entities against the target person."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from ..gwizardwikidatamatch import (
    MatchQuery,
    candidate_from_entity,
    extract_years_from_description,
    extract_years_from_time_claim,
    match_text,
    score_entity,
)

GEORGE_WASHINGTON_SEARCH_RESULT = {
    "id": "Q23",
    "label": "George Washington",
    "description": "Founding Father and first U.S. president (1732–1799)",
    "aliases": ["President Washington"],
}

GEORGE_WASHINGTON_FULL = {
    "id": "Q23",
    "labels": {"en": {"value": "George Washington"}},
    "descriptions": {
        "en": {"value": "Founding Father and first U.S. president (1732–1799)"}
    },
    "claims": {
        "P569": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1732-02-22T00:00:00Z", "precision": 11},
                    }
                }
            }
        ],
        "P570": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1799-12-14T00:00:00Z", "precision": 11},
                    }
                }
            }
        ],
        "P21": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "wikibase-entityid",
                        "value": {"id": "Q6581097"},
                    }
                }
            }
        ],
    },
}


# ------------------------------------------------------------
#
# TestWikidataMatch
#
# ------------------------------------------------------------
class TestWikidataMatch(unittest.TestCase):
    """Test the Match column score for Wikidata entities."""

    def test_extract_years_from_description(self) -> None:
        """Test year range extraction from description."""
        birth, death = extract_years_from_description("American president (1732–1799)")
        self.assertEqual(birth, (1732, 1732))
        self.assertEqual(death, (1799, 1799))

        birth, death = extract_years_from_description("born 1845, died 1910")
        self.assertEqual(birth, (1845, 1845))
        self.assertEqual(death, (1910, 1910))

    def test_extract_years_from_time_claim(self) -> None:
        """Test year extraction from claim time datavalues."""
        claim = [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1732-02-22T00:00:00Z", "precision": 11},
                    }
                }
            }
        ]
        self.assertEqual(extract_years_from_time_claim(claim), (1732, 1732))

        decade_claim = [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "time",
                        "value": {"time": "+1730-00-00T00:00:00Z", "precision": 8},
                    }
                }
            }
        ]
        self.assertEqual(extract_years_from_time_claim(decade_claim), (1730, 1739))

    def test_exact_match_search_result(self) -> None:
        """Verify search result entity matching on all components scores 100%."""
        query = MatchQuery("George", "", ["Washington"], 1732, 1799, gender="male")
        result = score_entity(query, GEORGE_WASHINGTON_SEARCH_RESULT)
        self.assertEqual(result.score, 100.0)
        self.assertEqual(match_text(result), "100%")

    def test_exact_match_full_entity(self) -> None:
        """Verify full entity claims matching on all components scores 100%."""
        query = MatchQuery("George", "", ["Washington"], 1732, 1799, gender="male")
        result = score_entity(query, GEORGE_WASHINGTON_FULL)
        self.assertEqual(result.score, 100.0)
        self.assertEqual(match_text(result), "100%")

    def test_candidate_from_entity(self) -> None:
        """Verify field extraction for candidate."""
        cand = candidate_from_entity(GEORGE_WASHINGTON_FULL)
        self.assertEqual(cand.given, "George")
        self.assertIn("Washington", cand.surnames)
        self.assertEqual(cand.birth_years, (1732, 1732))
        self.assertEqual(cand.death_years, (1799, 1799))
        self.assertEqual(cand.gender, "male")


if __name__ == "__main__":
    unittest.main()
