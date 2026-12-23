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

"""Tests for WikidataGWizard and Wikidata data handling."""

from __future__ import annotations

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import Mock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import Attribute, AttributeType, Person, Url, UrlType, Date
from ..gwizard_filemerge_recordscan import (
    RecordSourceNoAnswer,
    RecordSourceThrottled,
)
from ..gwizardwikidata import (
    WikidataGWizard,
    WikidataInterface,
    commons_image_url,
    entity_image_data,
    get_wikidata_id,
    is_wikidata_url,
    store_wikidata_id,
    wikidata_date_to_gramps,
)

SAMPLE_WIKIDATA_PERSON = {
    "id": "Q23",
    "labels": {"en": {"value": "George Washington"}},
    "descriptions": {"en": {"value": "First president of the United States"}},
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
        "P2949": [
            {"mainsnak": {"datavalue": {"type": "string", "value": "Washington-11"}}}
        ],
        "P2889": [{"mainsnak": {"datavalue": {"type": "string", "value": "KNDX-MKG"}}}],
        "P18": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "string",
                        "value": "Gilbert Stuart Portrait.jpg",
                    }
                }
            }
        ],
    },
}

SAMPLE_SPOUSE = {
    "id": "Q191789",
    "labels": {"en": {"value": "Martha Washington"}},
    "claims": {
        "P21": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "wikibase-entityid",
                        "value": {"id": "Q6581072"},
                    }
                }
            }
        ],
        "P26": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "wikibase-entityid",
                        "value": {"id": "Q23"},
                    }
                }
            }
        ],
    },
}


# ------------------------------------------------------------
#
# TestSearchFullEntities
#
# ------------------------------------------------------------
class TestSearchFullEntities(unittest.TestCase):
    """Test the search that fetches full records."""

    FOUND = [
        {"id": "Q2", "label": "John Smith", "description": "farmer"},
        {"id": "Q1", "label": "Johann Smith"},
    ]

    def test_full_records_in_search_order(self) -> None:
        """Full records are merged in, over the search result's own text."""
        full = {
            "Q1": {"id": "Q1", "labels": {}, "claims": {"P569": ["b1"]}},
            "Q2": {"id": "Q2", "claims": {"P569": ["b2"]}},
        }
        client = WikidataInterface()
        with (
            patch.object(client, "search_entities", return_value=self.FOUND),
            patch.object(client, "get_entities", return_value=full) as get,
        ):
            result = client.search_full_entities("John Smith")
        get.assert_called_once_with(["Q2", "Q1"], raise_errors=False)
        self.assertEqual([item["id"] for item in result], ["Q2", "Q1"])
        self.assertEqual(result[0]["claims"], {"P569": ["b2"]})
        self.assertEqual(result[1]["label"], "Johann Smith")

    def test_missing_full_record_keeps_result(self) -> None:
        """A result whose full record was not fetched is still returned."""
        client = WikidataInterface()
        with (
            patch.object(client, "search_entities", return_value=self.FOUND),
            patch.object(client, "get_entities", return_value={}),
        ):
            self.assertEqual(client.search_full_entities("John Smith"), self.FOUND)

    def test_error_replies(self) -> None:
        """Wikidata sends its error messages with HTTP 200."""
        for status, reply, kind in (
            (200, {"error": {"code": "ratelimited"}}, RecordSourceThrottled),
            (200, {"error": {"code": "bad", "info": "Bad search"}}, RuntimeError),
            (429, None, RecordSourceThrottled),
            (503, None, RecordSourceNoAnswer),
        ):
            response = Mock(status_code=status)
            response.json.return_value = reply
            with (
                patch("requests.get", return_value=response),
                self.assertRaises(kind),
            ):
                WikidataInterface().search_full_entities("John", raise_errors=True)

    def test_nothing_found_fetches_nothing(self) -> None:
        """No results means no second request."""
        client = WikidataInterface()
        with (
            patch.object(client, "search_entities", return_value=[]),
            patch.object(client, "get_entities") as get,
        ):
            self.assertEqual(client.search_full_entities("John Smith"), [])
        get.assert_not_called()


# ------------------------------------------------------------
#
# TestWikidataGWizard
#
# ------------------------------------------------------------
class TestWikidataGWizard(unittest.TestCase):
    """Test WikidataGWizard building and import logic."""

    def setUp(self) -> None:
        """Create target in-memory database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_wikidata_id_helpers(self) -> None:
        """Test getting and storing Wikidata IDs on Gramps Person."""
        person = Person()
        self.assertEqual(get_wikidata_id(person), "")

        changed = store_wikidata_id(person, "Q23")
        self.assertTrue(changed)
        self.assertEqual(get_wikidata_id(person), "Q23")

        urls = [u.get_path() for u in person.get_url_list()]
        self.assertIn("https://www.wikidata.org/wiki/Q23", urls)

        # Calling again should not re-add or change anything
        self.assertFalse(store_wikidata_id(person, "Q23"))

    def test_wikidata_date_to_gramps(self) -> None:
        """Test converting Wikidata time datavalues to Gramps Date."""
        val_day = {"time": "+1732-02-22T00:00:00Z", "precision": 11}
        d = wikidata_date_to_gramps(val_day)
        self.assertEqual(d.get_year(), 1732)
        self.assertEqual(d.get_month(), 2)
        self.assertEqual(d.get_day(), 22)

        val_year = {"time": "+1732-00-00T00:00:00Z", "precision": 9}
        d_yr = wikidata_date_to_gramps(val_year)
        self.assertEqual(d_yr.get_year(), 1732)
        self.assertEqual(d_yr.get_month(), 0)
        self.assertEqual(d_yr.get_day(), 0)

    def test_commons_and_image_helpers(self) -> None:
        """Test Commons image URL generation and image data extraction."""
        url = commons_image_url("Portrait.jpg", width=300)
        self.assertTrue(
            url.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/")
        )
        self.assertTrue(url.endswith("?width=300"))
        self.assertTrue(is_wikidata_url(url))

        img_data = entity_image_data(SAMPLE_WIKIDATA_PERSON)
        self.assertTrue(img_data.get("image"))
        self.assertIn("Special:FilePath", img_data.get("image_url", ""))

    def test_gwizard_open_and_load(self) -> None:
        """Test loading Wikidata entities into in-memory source_db."""
        gwizard = WikidataGWizard(self.db)
        connected = gwizard._connect(
            entity_data=[SAMPLE_WIKIDATA_PERSON, SAMPLE_SPOUSE],
            download_media=False,
        )
        self.assertTrue(connected)

        opened = gwizard.open()
        self.assertTrue(opened)

        source_db = gwizard.source_db
        self.assertIsNotNone(source_db)

        # Check Person was added
        people = list(source_db.iter_people())
        self.assertEqual(len(people), 2)

        gw_person = next((p for p in people if get_wikidata_id(p) == "Q23"), None)
        self.assertIsNotNone(gw_person)
        self.assertEqual(gw_person.get_primary_name().get_first_name(), "George")
        self.assertEqual(gw_person.get_primary_name().get_surname(), "Washington")
        self.assertEqual(gw_person.get_gender(), Person.MALE)

        # Check Birth and Death events
        b_ref = gw_person.get_birth_ref()
        self.assertIsNotNone(b_ref)
        b_evt = source_db.get_event_from_handle(b_ref.ref)
        self.assertEqual(b_evt.get_date_object().get_year(), 1732)

        d_ref = gw_person.get_death_ref()
        self.assertIsNotNone(d_ref)
        d_evt = source_db.get_event_from_handle(d_ref.ref)
        self.assertEqual(d_evt.get_date_object().get_year(), 1799)

        # Check external ID attributes (WikiTree and FamilySearch)
        attrs = {
            str(a.get_type()): a.get_value() for a in gw_person.get_attribute_list()
        }
        self.assertEqual(attrs.get("WikiTree ID"), "Washington-11")
        self.assertEqual(attrs.get("FamilySearch ID"), "KNDX-MKG")

        # Check family relationship was linked
        families = list(source_db.iter_families())
        self.assertEqual(len(families), 1)
        fam = families[0]
        self.assertEqual(fam.get_father_handle(), gw_person.handle)

    def test_gwizard_parents_and_children(self) -> None:
        """Test child to parents linkage in WikidataGWizard."""
        father = {
            "id": "Q768342",
            "labels": {"en": {"value": "Augustine Washington"}},
            "claims": {
                "P21": [
                    {
                        "mainsnak": {
                            "datavalue": {
                                "type": "wikibase-entityid",
                                "value": {"id": "Q6581097"},
                            }
                        }
                    }
                ]
            },
        }
        child = {
            "id": "Q23",
            "labels": {"en": {"value": "George Washington"}},
            "claims": {
                "P21": [
                    {
                        "mainsnak": {
                            "datavalue": {
                                "type": "wikibase-entityid",
                                "value": {"id": "Q6581097"},
                            }
                        }
                    },
                ],
                "P22": [
                    {
                        "mainsnak": {
                            "datavalue": {
                                "type": "wikibase-entityid",
                                "value": {"id": "Q768342"},
                            }
                        }
                    },
                ],
            },
        }
        gwizard = WikidataGWizard(self.db)
        self.assertTrue(gwizard.open(entity_data=[father, child], download_media=False))
        source_db = gwizard.source_db
        child_p = next(
            p for p in source_db.iter_people() if get_wikidata_id(p) == "Q23"
        )
        self.assertEqual(len(child_p.get_parent_family_handle_list()), 1)
        fam_h = child_p.get_parent_family_handle_list()[0]
        fam = source_db.get_family_from_handle(fam_h)
        fat_p = source_db.get_person_from_handle(fam.get_father_handle())
        self.assertEqual(get_wikidata_id(fat_p), "Q768342")

    def test_gwizard_apply_stores_id(self) -> None:
        """Test that _apply sets Wikidata ID attribute on target person."""
        target_person = Person()
        target_person.get_primary_name().set_first_name("George")
        with DbTxn("Add target person", self.db) as trans:
            target_handle = self.db.add_person(target_person, trans)

        gwizard = WikidataGWizard(self.db)
        gwizard.open(entity_data=[SAMPLE_WIKIDATA_PERSON], download_media=False)
        source_p = list(gwizard.source_db.iter_people())[0]

        applied = gwizard._apply(
            target_person_handle=target_handle,
            source_person_handle=source_p.handle,
            resolutions={"wikidata_id": "source"},
        )
        self.assertTrue(applied)
        updated = self.db.get_person_from_handle(target_handle)
        self.assertEqual(get_wikidata_id(updated), "Q23")


if __name__ == "__main__":
    unittest.main()
