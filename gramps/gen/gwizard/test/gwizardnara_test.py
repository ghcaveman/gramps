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
Unit tests for the NARA Catalog API interface and GWizard NARA merge backend.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import json
import os
import shutil
import tempfile
import unittest
from collections.abc import Iterator
from unittest.mock import Mock, patch
from typing import Any

_RESOURCE_FILES = (
    ("data", "authors.xml"),
    ("images", "gramps.png"),
    ("COPYING",),
)


def _find_source_root() -> str | None:
    """Return a Gramps source checkout root holding the resources, or None."""
    candidates = [
        os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..")
        )
    ]
    try:
        import importlib.util

        spec = importlib.util.find_spec("gramps")
        for location in (spec.submodule_search_locations or []) if spec else []:
            candidates.append(os.path.dirname(os.path.abspath(location)))
    except (ImportError, ValueError):
        pass
    for candidate in candidates:
        if all(os.path.isfile(os.path.join(candidate, *f)) for f in _RESOURCE_FILES):
            return candidate
    return None


resource_path = os.environ.get("GRAMPS_RESOURCES")
if not resource_path or not os.path.exists(
    os.path.join(resource_path, "gramps", "authors.xml")
):
    ROOT_DIR = _find_source_root()
    if ROOT_DIR is not None:
        resource_path = tempfile.mkdtemp(prefix="gramps-resources-")
        os.makedirs(os.path.join(resource_path, "gramps", "images"), exist_ok=True)
        os.makedirs(os.path.join(resource_path, "doc", "gramps"), exist_ok=True)
        os.makedirs(os.path.join(resource_path, "locale"), exist_ok=True)

        shutil.copyfile(
            os.path.join(ROOT_DIR, "data", "authors.xml"),
            os.path.join(resource_path, "gramps", "authors.xml"),
        )
        shutil.copyfile(
            os.path.join(ROOT_DIR, "images", "gramps.png"),
            os.path.join(resource_path, "gramps", "images", "gramps.png"),
        )
        shutil.copyfile(
            os.path.join(ROOT_DIR, "COPYING"),
            os.path.join(resource_path, "doc", "gramps", "COPYING"),
        )
        os.environ["GRAMPS_RESOURCES"] = resource_path

os.environ["HOME"] = os.environ.get("HOME") or tempfile.mkdtemp(prefix="gramps-home-")

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Date, Event, EventRef, EventType, Person, Name, Surname
from gramps.gen.types import PersonHandle
from gramps.gen.utils.file import media_path

# -------------------------------------------------------------------------
#
# Local imports
#
# -------------------------------------------------------------------------
from ..gwizardnaramerge import (
    IMAGE_IN_TREE,
    IMAGE_LINKED,
    IMAGE_NEW,
    NAID_ATTRIBUTE,
    NARA_REPOSITORY_NAME,
    OBJECT_ID_ATTRIBUTE,
    NaraCatalogInterface,
    NaraGWizard,
    NaraRecordAttacher,
    ImageStatus,
    _same_event_type,
    event_date,
    event_description,
    media_fix_filename,
    nara_date_text,
    parse_nara_date,
    record_date,
    record_doc_type,
    record_year,
    service_problem,
)

_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _load_sample(name: str) -> dict[str, Any]:
    """
    Load a NARA Catalog API v2 response saved in the test data folder.

    nara_record_naturalization.json (NAID 90361620) and
    nara_search_pension.json ("john smith pension") are real responses,
    trimmed to two hits and two digital objects each, with the archives'
    contact details removed.
    """
    with open(os.path.join(_DATA_DIR, name), encoding="utf-8") as sample:
        return json.load(sample)


# ------------------------------------------------------------
#
# TestNaraCatalogInterface
#
# ------------------------------------------------------------
class TestNaraCatalogInterface(unittest.TestCase):
    """Test suite for NaraCatalogInterface API client."""

    def test_init_defaults_and_api_key(self) -> None:
        """Verify headers and base url configuration."""
        with patch.dict(os.environ, {}, clear=True):
            client_no_key = NaraCatalogInterface()
        self.assertEqual(client_no_key.base_url, "https://catalog.archives.gov/api/v2")
        self.assertNotIn("x-api-key", client_no_key.headers)

        client_with_key = NaraCatalogInterface(api_key="secret123")
        self.assertEqual(client_with_key.headers.get("x-api-key"), "secret123")

        with patch.dict(os.environ, {"NARA_API_KEY": "environment_key"}):
            client_from_environment = NaraCatalogInterface()
        self.assertEqual(
            client_from_environment.headers.get("x-api-key"), "environment_key"
        )

    @patch("requests.get")
    def test_validate_api_key(self, mock_get: Mock) -> None:
        """Check valid and rejected keys through the catalog search endpoint."""
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"body": {"hits": {"hits": []}}}
        mock_get.return_value = response

        client = NaraCatalogInterface(api_key="secret123")
        self.assertIsNone(client.validate_api_key())
        kwargs = mock_get.call_args.kwargs
        self.assertEqual(kwargs["params"], {"q": "constitution", "limit": 1})
        self.assertEqual(kwargs["headers"]["x-api-key"], "secret123")

        response.json.return_value = {"statusCode": 403}
        self.assertIn("rejected", client.validate_api_key() or "")

        response.json.return_value = {"statusCode": 200}
        response.status_code = 403
        self.assertIn("rejected", client.validate_api_key() or "")

    @patch("requests.get")
    def test_search_records_success(self, mock_get: Mock) -> None:
        """Verify search query parameter construction and successful response."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "statusCode": 200,
            "body": {
                "hits": {
                    "total": {"value": 1},
                    "hits": [
                        {
                            "_id": "1001",
                            "_source": {
                                "naId": "1001",
                                "record": {"title": "Sample Document"},
                            },
                        }
                    ],
                }
            },
        }
        mock_get.return_value = mock_response

        client = NaraCatalogInterface(api_key="key99")
        result = client.search_records(
            query="Civil War",
            rows=5,
            material_type="textual records",
            available_online=True,
            level_of_description="item,fileUnit",
        )

        self.assertIsNotNone(result)
        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        self.assertEqual(args[0], "https://catalog.archives.gov/api/v2/records/search")
        self.assertEqual(kwargs["params"]["q"], "Civil War")
        self.assertEqual(kwargs["params"]["limit"], 5)
        self.assertEqual(kwargs["params"]["generalRecordsTypes"], "textual records")
        self.assertEqual(kwargs["params"]["availableOnline"], "true")
        self.assertEqual(kwargs["params"]["levelOfDescription"], "item,fileUnit")

    @patch("requests.get")
    def test_search_records_record_years(self, mock_get: Mock) -> None:
        """Verify record years are sent as a NARA date range only when set."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"body": {"hits": {"hits": []}}}
        mock_get.return_value = mock_response
        client = NaraCatalogInterface(api_key="key99")

        client.search_records(query="Smith", start_year="1840", end_year="1935")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["dateRange"], "1840 TO 1935")

        client.search_records(query="Smith", start_year="1840")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["dateRange"], "1840 TO *")

        client.search_records(query="Smith", end_year="1935")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["dateRange"], "* TO 1935")

        client.search_records(query="Smith")
        params = mock_get.call_args.kwargs["params"]
        self.assertNotIn("dateRange", params)

    @patch("requests.get")
    def test_search_records_error_handling(self, mock_get: Mock) -> None:
        """Verify graceful failure on HTTP error status or network exception."""
        mock_response = Mock()
        mock_response.status_code = 403
        mock_response.text = "Forbidden"
        mock_get.return_value = mock_response

        client = NaraCatalogInterface()
        self.assertIsNone(client.search_records(query="test"))

        import requests

        mock_get.side_effect = requests.exceptions.ConnectionError("Connection lost")
        self.assertIsNone(client.search_records(query="test"))

    def test_extract_hits(self) -> None:
        """Verify hit extraction from standard and flat responses."""
        nested = {"body": {"hits": {"hits": [{"_id": "1"}, {"_id": "2"}]}}}
        self.assertEqual(len(NaraCatalogInterface.extract_hits(nested)), 2)

        flat = {"hits": [{"_id": "3"}]}
        self.assertEqual(len(NaraCatalogInterface.extract_hits(flat)), 1)

        self.assertEqual(NaraCatalogInterface.extract_hits({}), [])
        self.assertEqual(NaraCatalogInterface.extract_hits(None), [])

    def test_parse_record(self) -> None:
        """Verify normalization of raw NARA hit data."""
        hit = {
            "_id": "999",
            "_source": {
                "naId": "999",
                "record": {
                    "title": "Lincoln, Abraham - Pension Application",
                    "creators": [
                        {
                            "heading": "Lincoln, Abraham, 1809-1865",
                            "authorityType": "person",
                        }
                    ],
                    "scopeAndContentNote": "Contains pension files.",
                    "generalRecordsTypes": ["Textual Records"],
                    "inclusiveStartDate": {"year": 1861, "logicalDate": "1861-01-01"},
                    "digitalObjects": [
                        {
                            "objectUrl": "https://catalog.archives.gov/image.jpg",
                            "mimeType": "image/jpeg",
                        }
                    ],
                },
            },
        }

        parsed = NaraCatalogInterface.parse_record(hit)
        self.assertEqual(parsed["naid"], "999")
        self.assertEqual(parsed["title"], "Lincoln, Abraham - Pension Application")
        self.assertEqual(parsed["creators"], ["Lincoln, Abraham, 1809-1865"])
        self.assertEqual(parsed["person_creators"], ["Lincoln, Abraham, 1809-1865"])
        self.assertEqual(parsed["scope_note"], "Contains pension files.")
        self.assertEqual(parsed["material_type"], "Textual Records")
        self.assertEqual(parsed["date_str"], "1861")
        self.assertEqual(parsed["web_url"], "https://catalog.archives.gov/id/999")
        self.assertEqual(len(parsed["digital_objects"]), 1)
        self.assertEqual(
            parsed["digital_objects"][0]["url"],
            "https://catalog.archives.gov/image.jpg",
        )

    def test_is_person_creator_headings(self) -> None:
        """Verify personal-name headings are told apart from agency headings."""
        people = [
            "Lincoln, Abraham, 1809-1865",
            "Washington, George",
            "Smith, John, Jr., 1900-",
            "Smith, J. R.",
            "O'Brien, Mary-Kate",
            "House, Edward M. (Edward Mandell), 1858-1938",
            "Church, Frederic Edwin, b. 1826",
            "John Adams",
        ]
        agencies = [
            "Department of Veterans Affairs",
            "Department of Veterans Affairs. 1989-",
            "United States. War Department.",
            "United States. Army. Corps of Engineers. Missouri River Division, 1937-",
            "Bureau of Pensions, 1833-1930",
            "Office of the Secretary, War",
            "Veterans Administration",
            "Library of Congress",
            "U.S. Army",
            "Peace Corps",
            "Jefferson",
            "",
        ]
        for heading in people:
            self.assertTrue(
                NaraCatalogInterface.is_person_creator({}, heading), heading
            )
        for heading in agencies:
            self.assertFalse(
                NaraCatalogInterface.is_person_creator({}, heading), heading
            )

    def test_is_person_creator_type_field_wins(self) -> None:
        """Verify a person/organization type on the creator overrides the heading."""
        self.assertFalse(
            NaraCatalogInterface.is_person_creator(
                {"authorityType": "organization"}, "Smith, John"
            )
        )
        self.assertTrue(
            NaraCatalogInterface.is_person_creator(
                {"authorityType": "Person"}, "Peace Corps"
            )
        )
        self.assertTrue(
            NaraCatalogInterface.is_person_creator("Smith, John", "Smith, John")
        )

    def test_parse_record_separates_person_creators(self) -> None:
        """Verify agency creators stay in 'creators' but not 'person_creators'."""
        hit = {
            "_source": {
                "naId": "777",
                "record": {
                    "title": "Pension File of John Smith",
                    "creators": [
                        {
                            "heading": "Department of Veterans Affairs. 1989-",
                            "authorityType": "organization",
                        },
                        {
                            "heading": "Smith, John, 1840-1910",
                            "authorityType": "person",
                        },
                    ],
                },
            }
        }
        parsed = NaraCatalogInterface.parse_record(hit)
        self.assertEqual(
            parsed["creators"],
            ["Department of Veterans Affairs. 1989-", "Smith, John, 1840-1910"],
        )
        self.assertEqual(parsed["person_creators"], ["Smith, John, 1840-1910"])

    def test_parse_real_naturalization_record(self) -> None:
        """Verify parsing of a real file unit whose creators are on its series."""
        hits = NaraCatalogInterface.extract_hits(
            _load_sample("nara_record_naturalization.json")
        )
        self.assertEqual(len(hits), 1)

        parsed = NaraCatalogInterface.parse_record(hits[0])
        self.assertEqual(parsed["naid"], "90361620")
        self.assertEqual(parsed["title"], "MacDonald, Lyman Angus - 1942")
        self.assertEqual(parsed["level"], "fileUnit")
        self.assertEqual(
            parsed["creators"], ["California. Superior Court (San Diego County)"]
        )
        self.assertEqual(parsed["creators_from"], "series")
        self.assertEqual(parsed["person_creators"], [])
        self.assertEqual(parsed["date_str"], "1929-1956")
        self.assertEqual(parsed["date_from"], "series")
        self.assertEqual(parsed["material_type"], "Textual Records")
        self.assertEqual(len(parsed["digital_objects"]), 2)
        self.assertEqual(parsed["digital_objects"][0]["mime_type"], "image/jpeg")
        self.assertTrue(
            parsed["digital_objects"][0]["url"].endswith("/images/2480.jpg")
        )
        self.assertEqual(
            parsed["digital_objects"][0]["description"], "Image provided by Fold3."
        )

    def test_parse_real_pension_search(self) -> None:
        """Verify real pension file units take the nearest ancestor's creators."""
        hits = NaraCatalogInterface.extract_hits(
            _load_sample("nara_search_pension.json")
        )
        self.assertEqual(len(hits), 2)
        for hit in hits:
            parsed = NaraCatalogInterface.parse_record(hit)
            self.assertIn("Approved Pension Application File for", parsed["title"])
            self.assertEqual(parsed["person_creators"], [])
            self.assertEqual(
                parsed["creators"],
                [
                    "Veterans Administration. (7/21/1930 - 3/15/1989)",
                    "Department of the Interior. Bureau of Pensions. 1849-1930",
                ],
            )
            self.assertEqual(parsed["creators_from"], "series")
            self.assertEqual(parsed["date_str"], "1861-1934")
            self.assertEqual(parsed["material_type"], "Textual Records")
            self.assertEqual(len(parsed["digital_objects"]), 2)

    def test_parse_record_own_dates_win(self) -> None:
        """Verify a record's own dates are used before its ancestors'."""
        hit = {
            "_source": {
                "record": {
                    "naId": 5,
                    "coverageStartDate": {"year": 1918, "logicalDate": "1918-01-01"},
                    "ancestors": [
                        {
                            "distance": 1,
                            "levelOfDescription": "series",
                            "inclusiveStartDate": {"year": 1900},
                            "inclusiveEndDate": {"year": 1950},
                        }
                    ],
                }
            }
        }
        parsed = NaraCatalogInterface.parse_record(hit)
        self.assertEqual(parsed["naid"], "5")
        self.assertEqual(parsed["date_str"], "1918")
        self.assertEqual(parsed["date_from"], "")


# ------------------------------------------------------------
#
# TestNaraGWizard
#
# ------------------------------------------------------------
class TestNaraGWizard(unittest.TestCase):
    """Test suite for NaraGWizard import and merge backend."""

    def setUp(self) -> None:
        """Set up an in-memory test database."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close the test database."""
        self.db.close()

    def test_parse_person_name(self) -> None:
        """Verify parsing of various author and creator heading formats."""
        given, surn, b_yr, d_yr = NaraGWizard._parse_person_name(
            "Lincoln, Abraham, 1809-1865"
        )
        self.assertEqual(given, "Abraham")
        self.assertEqual(surn, "Lincoln")
        self.assertEqual(b_yr, "1809")
        self.assertEqual(d_yr, "1865")

        given, surn, b_yr, d_yr = NaraGWizard._parse_person_name("Washington, George")
        self.assertEqual(given, "George")
        self.assertEqual(surn, "Washington")
        self.assertEqual(b_yr, "")
        self.assertEqual(d_yr, "")

        given, surn, b_yr, d_yr = NaraGWizard._parse_person_name("John Adams")
        self.assertEqual(given, "John")
        self.assertEqual(surn, "Adams")

        given, surn, b_yr, d_yr = NaraGWizard._parse_person_name("Jefferson")
        self.assertEqual(given, "Jefferson")
        self.assertEqual(surn, "")

    def test_connect_validation(self) -> None:
        """Verify connect step checks required query or hits arguments."""
        gw = NaraGWizard(self.db)
        self.assertFalse(gw.run_step("connect"))
        self.assertTrue(gw.run_step("connect", query="Lincoln"))
        self.assertEqual(gw.context["query"], "Lincoln")

    def test_load_and_data_creation(self) -> None:
        """Verify NARA records are populated into in-memory source_db."""
        gw = NaraGWizard(self.db)
        mock_hits = [
            {
                "_id": "54321",
                "_source": {
                    "naId": "54321",
                    "record": {
                        "title": "Abraham Lincoln Military Papers",
                        "scopeAndContentNote": "Official papers and orders.",
                        "creators": [
                            {
                                "heading": "Lincoln, Abraham, 1809-1865",
                                "authorityType": "person",
                            }
                        ],
                        "digitalObjects": [
                            {
                                "objectUrl": "https://catalog.archives.gov/doc1.png",
                                "objectType": "image/png",
                            }
                        ],
                    },
                },
            }
        ]

        gw.run_step("connect", query="Abraham Lincoln", hits=mock_hits)
        people = gw.run_step("load")
        self.assertEqual(len(people), 1)

        person = people[0]
        self.assertEqual(person.get_primary_name().get_name(), "Lincoln, Abraham")

        source_db = gw.context.get("source_db")
        assert source_db is not None

        # Check repository and source creation
        repositories = [r.get_name() for r in source_db.iter_repositories()]
        self.assertEqual(repositories, [NARA_REPOSITORY_NAME])
        sources = list(source_db.iter_source_handles())
        self.assertEqual(len(sources), 1)
        source = source_db.get_source_from_handle(sources[0])
        self.assertIn("Abraham Lincoln", source.get_title())

        # Check citation creation
        citations = list(source_db.iter_citation_handles())
        self.assertEqual(len(citations), 1)
        cit = source_db.get_citation_from_handle(citations[0])
        self.assertIn("54321", cit.get_page())
        self.assertEqual(len(cit.get_media_list()), 1)

        # Check events (Birth and Death)
        self.assertEqual(len(person.get_event_ref_list()), 2)

    def test_load_skips_agency_creators(self) -> None:
        """Verify only the person creator of a mixed record becomes a person."""
        gw = NaraGWizard(self.db)
        hits = [
            {
                "_source": {
                    "naId": "888",
                    "record": {
                        "title": "Pension File of John Smith",
                        "creators": [
                            {
                                "heading": "Department of Veterans Affairs",
                                "authorityType": "organization",
                            },
                            {
                                "heading": "Smith, John, 1840-1910",
                                "authorityType": "person",
                            },
                        ],
                    },
                }
            }
        ]
        gw.run_step("connect", query="John Smith", hits=hits)
        people = gw.run_step("load")

        self.assertEqual(len(people), 1)
        self.assertEqual(people[0].get_primary_name().get_name(), "Smith, John")
        source_db = gw.context["source_db"]
        self.assertEqual(source_db.get_number_of_people(), 1)
        source = source_db.get_source_from_handle(
            next(iter(source_db.iter_source_handles()))
        )
        self.assertIn("Department of Veterans Affairs", source.get_author())

    def test_load_agency_only_record_raises(self) -> None:
        """Verify a record created only by agencies makes no fake people."""
        gw = NaraGWizard(self.db)
        hits = [
            {
                "_source": {
                    "naId": "889",
                    "record": {
                        "title": "Civil War Pension Index",
                        "creators": [
                            {
                                "heading": "United States. Bureau of Pensions.",
                                "authorityType": "organization",
                            },
                            {
                                "heading": "Veterans Administration",
                                "authorityType": "organization",
                            },
                        ],
                    },
                }
            }
        ]
        gw.run_step("connect", query="pension", hits=hits)
        with self.assertRaises(RuntimeError) as ctx:
            gw.run_step("load")
        self.assertIn("names no person", str(ctx.exception))

    def test_load_real_record_without_person_raises(self) -> None:
        """Verify the real naturalization record makes no person."""
        gw = NaraGWizard(self.db)
        hits = NaraCatalogInterface.extract_hits(
            _load_sample("nara_record_naturalization.json")
        )
        gw.run_step("connect", query="90361620", hits=hits)
        with self.assertRaises(RuntimeError) as ctx:
            gw.run_step("load")
        self.assertIn("names no person", str(ctx.exception))

    def test_compare_and_apply_merge(self) -> None:
        """Verify comparing and applying NARA merge to existing target person."""
        target_p = Person()
        t_name = Name()
        t_name.set_first_name("Abraham")
        t_surn = Surname()
        t_surn.set_surname("Lincoln")
        t_name.add_surname(t_surn)
        target_p.set_primary_name(t_name)

        with DbTxn("Add target person", self.db) as trans:
            t_handle = self.db.add_person(target_p, trans)

        gw = NaraGWizard(self.db)
        mock_hits = [
            {
                "_id": "111",
                "_source": {
                    "naId": "111",
                    "record": {
                        "title": "Lincoln, Abraham - Orders",
                        "creators": [
                            {
                                "heading": "Lincoln, Abraham, 1809-1865",
                                "authorityType": "person",
                            }
                        ],
                    },
                },
            }
        ]
        gw.run_step("connect", query="Abraham Lincoln", hits=mock_hits)
        people = gw.run_step("load")
        s_handle = people[0].get_handle()

        # Step 3: Match
        matches = gw.run_step("match", source_person_handle=s_handle)
        self.assertTrue(len(matches) >= 1)
        self.assertEqual(matches[0]["handle"], t_handle)

        # Step 4: Compare
        rows = gw.run_step(
            "compare", source_person_handle=s_handle, target_person_handle=t_handle
        )
        self.assertTrue(len(rows) > 0)
        fields = [r.field for r in rows]
        self.assertIn("Given Name", fields)
        self.assertIn("Surname", fields)
        self.assertIn("Birth", fields)

        # Step 5: Apply merge
        success = gw.run_step(
            "apply",
            source_person_handle=s_handle,
            target_person_handle=t_handle,
            resolutions={
                "person_sources": "source",
                "birth_event": "source",
                "death_event": "source",
            },
        )
        self.assertTrue(success)

        updated_p = self.db.get_person_from_handle(t_handle)
        self.assertTrue(len(updated_p.get_citation_list()) >= 1)
        self.assertIsNotNone(updated_p.get_birth_ref())


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------
#
# TestNaraRecordAttacher
#
# ------------------------------------------------------------
# ------------------------------------------------------------
#
# _FakeReply
#
# ------------------------------------------------------------
class _FakeReply:
    """A requests-style reply with fixed content."""

    def __init__(self, status_code: int = 200, content: bytes = b"jpegdata") -> None:
        """Keep the status code and content of the fake reply."""
        self.status_code = status_code
        self.content = content

    def iter_content(self, chunk_size: int = 65536) -> Iterator[bytes]:
        """Yield the content in one chunk."""
        yield self.content


# ------------------------------------------------------------
#
# TestNaraRecordAttacher
#
# ------------------------------------------------------------
class TestNaraRecordAttacher(unittest.TestCase):
    """Test attaching real NARA records to an existing person."""

    def setUp(self) -> None:
        """Set up a family tree with one person and a temporary media folder."""
        self.media_dir = tempfile.mkdtemp(prefix="nara-media-")
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        self.db.set_mediapath(self.media_dir)
        person = Person()
        name = Name()
        name.set_first_name("Lyman Angus")
        surname = Surname()
        surname.set_surname("MacDonald")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Add person", self.db) as trans:
            self.person_handle = PersonHandle(self.db.add_person(person, trans))
        hits = NaraCatalogInterface.extract_hits(
            _load_sample("nara_record_naturalization.json")
        )
        self.parsed = NaraCatalogInterface.parse_record(hits[0])
        self.session = Mock()
        self.session.get.return_value = _FakeReply()

    def tearDown(self) -> None:
        """Close the tree and remove the media folder."""
        self.db.close()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def test_parse_record_series(self) -> None:
        """Verify the series title and NAID are taken from the ancestors."""
        self.assertEqual(self.parsed["series_title"], "Index to Naturalization Records")
        self.assertEqual(self.parsed["series_naid"], "7551473")

    def test_attach_with_downloads(self) -> None:
        """Verify repository, source, citation and downloaded media are created."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(self.person_handle, self.parsed)

        self.assertTrue(result.repository_created)
        self.assertTrue(result.source_created)
        self.assertTrue(result.citation_created)
        self.assertTrue(result.person_linked)
        self.assertEqual(result.downloaded, 2)
        self.assertEqual(result.media_added, 2)
        self.assertEqual(result.failed, [])

        repositories = list(self.db.iter_repositories())
        self.assertEqual([r.get_name() for r in repositories], [NARA_REPOSITORY_NAME])
        sources = list(self.db.iter_sources())
        self.assertEqual(sources[0].get_title(), "Index to Naturalization Records")
        self.assertEqual(
            sources[0].get_reporef_list()[0].get_call_number(), "NAID 7551473"
        )

        citation = self.db.get_citation_from_handle(result.citation_handle)
        self.assertEqual(
            citation.get_page(), "MacDonald, Lyman Angus - 1942 (NAID 90361620)"
        )
        note = self.db.get_note_from_handle(citation.get_note_list()[0])
        self.assertIn("https://catalog.archives.gov/id/90361620", note.get())

        person = self.db.get_person_from_handle(self.person_handle)
        self.assertIn(result.citation_handle, person.get_citation_list())

        # Verify event linking: Naturalization event created on person with citation
        self.assertTrue(result.event_linked)
        from gramps.gen.lib import EventType

        events = [
            self.db.get_event_from_handle(r.ref) for r in person.get_event_ref_list()
        ]
        nat_events = [e for e in events if e.get_type() == EventType.NATURALIZATION]
        self.assertEqual(len(nat_events), 1)
        self.assertIn(result.citation_handle, nat_events[0].get_citation_list())

        # Verify citation date was populated
        self.assertFalse(citation.get_date_object().is_empty())

        media = [
            self.db.get_media_from_handle(r.ref) for r in citation.get_media_list()
        ]
        paths = sorted(m.get_path() for m in media)
        # Named with Media Fix's template in the base media path; the
        # download cache folder is removed once it is empty.
        self.assertEqual(
            paths,
            [
                "I00000_MacDonald_Lyman_Angus-Naturalization_image_1_of_2-1942.jpg",
                "I00000_MacDonald_Lyman_Angus-Naturalization_image_2_of_2-1942.jpg",
            ],
        )
        self.assertFalse(os.path.exists(os.path.join(self.media_dir, "NARA")))
        self.assertEqual(citation.get_date_object().get_year(), 1942)
        for item in media:
            self.assertEqual(item.get_mime_type(), "image/jpeg")
            self.assertTrue(item.get_checksum())
            self.assertTrue(
                os.path.isfile(os.path.join(media_path(self.db), item.get_path()))
            )

    def test_attach_twice_reuses_everything(self) -> None:
        """Verify attaching the same record again adds nothing new."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        first = attacher.attach(self.person_handle, self.parsed)
        second = attacher.attach(self.person_handle, self.parsed)

        self.assertEqual(second.citation_handle, first.citation_handle)
        self.assertFalse(second.repository_created)
        self.assertFalse(second.source_created)
        self.assertFalse(second.citation_created)
        self.assertFalse(second.person_linked)
        self.assertEqual(second.media_added, 0)
        self.assertEqual(second.media_linked, 0)
        self.assertEqual(second.downloaded, 0)
        self.assertEqual(second.already_downloaded, 0)
        self.assertEqual(self.session.get.call_count, 2)
        self.assertEqual(self.db.get_number_of_media(), 2)
        self.assertEqual(self.db.get_number_of_citations(), 1)

    def test_attach_without_download_links_urls(self) -> None:
        """Verify images are linked by URL when not downloaded."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(self.person_handle, self.parsed, download=False)

        self.session.get.assert_not_called()
        self.assertEqual(result.media_added, 2)
        paths = [m.get_path() for m in self.db.iter_media()]
        self.assertTrue(all(p.startswith("https://") for p in paths), paths)

    def test_failed_download_falls_back_to_url(self) -> None:
        """Verify a failed download leaves the image linked by its URL."""
        self.session.get.return_value = _FakeReply(status_code=403)
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(self.person_handle, self.parsed, max_images=1)

        self.assertEqual(result.downloaded, 0)
        self.assertEqual(len(result.failed), 1)
        paths = [m.get_path() for m in self.db.iter_media()]
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].startswith("https://"))
        folder = attacher.download_folder("90361620")
        self.assertFalse(
            os.path.exists(os.path.join(folder, "2480.jpg.part")), "partial left"
        )

    def test_cancel_keeps_downloaded_images(self) -> None:
        """Verify cancelling after the first image keeps only that image."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(
            self.person_handle, self.parsed, progress=lambda done, total: False
        )

        self.assertTrue(result.cancelled)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(self.db.get_number_of_media(), 1)
        self.assertEqual(self.session.get.call_count, 1)

    def test_existing_nara_repository_is_reused(self) -> None:
        """Verify a repository named like Citation Fix's NARA entry is reused."""
        from gramps.gen.lib import Repository

        repository = Repository()
        repository.set_name(NARA_REPOSITORY_NAME)
        with DbTxn("Add repository", self.db) as trans:
            self.db.add_repository(repository, trans)

        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(self.person_handle, self.parsed, download=False)

        self.assertFalse(result.repository_created)
        self.assertEqual(self.db.get_number_of_repositories(), 1)

    def test_parse_record_image_details(self) -> None:
        """Verify each image's object ID, file name and size are parsed."""
        first = self.parsed["digital_objects"][0]
        self.assertEqual(first["filename"], "2480.jpg")
        self.assertTrue(first["object_id"])
        self.assertGreater(first["size"], 0)

    def test_review_before_attaching(self) -> None:
        """Verify a record not yet in the tree shows every image as new."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        review = attacher.review(self.person_handle, self.parsed)

        self.assertEqual(review.citation_handle, "")
        self.assertFalse(review.citation_on_person)
        self.assertEqual([i.status for i in review.images], [IMAGE_NEW, IMAGE_NEW])
        self.assertEqual(len(review.new_images), 2)
        self.assertEqual(review.person_citations, [])
        self.session.get.assert_not_called()

    def test_review_after_attaching_part(self) -> None:
        """Verify attached images show as linked and the rest as new."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        attacher.attach(self.person_handle, self.parsed, selected=[1])
        review = attacher.review(self.person_handle, self.parsed)

        self.assertTrue(review.citation_handle)
        self.assertTrue(review.citation_on_person)
        self.assertEqual([i.status for i in review.images], [IMAGE_NEW, IMAGE_LINKED])
        self.assertEqual(len(review.person_citations), 1)
        existing = review.person_citations[0]
        self.assertTrue(existing.is_this_record)
        self.assertEqual(existing.naid, "90361620")
        self.assertEqual(existing.source_title, "Index to Naturalization Records")
        self.assertEqual(existing.media_count, 1)

    def test_attach_selected_images_only(self) -> None:
        """Verify only the chosen images are downloaded and added."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(self.person_handle, self.parsed, selected=[1])

        self.assertEqual(result.downloaded, 1)
        self.assertEqual(result.media_added, 1)
        self.assertEqual(self.session.get.call_count, 1)
        self.assertTrue(self.session.get.call_args[0][0].endswith("2481.jpg"))
        media = list(self.db.iter_media())
        self.assertEqual(len(media), 1)
        attributes = {
            str(a.get_type()): a.get_value() for a in media[0].get_attribute_list()
        }
        self.assertEqual(
            attributes[OBJECT_ID_ATTRIBUTE],
            self.parsed["digital_objects"][1]["object_id"],
        )
        citation = self.db.get_citation_from_handle(result.citation_handle)
        naids = [
            a.get_value()
            for a in citation.get_attribute_list()
            if str(a.get_type()) == NAID_ATTRIBUTE
        ]
        self.assertEqual(naids, ["90361620"])

    def test_renamed_media_still_recognised(self) -> None:
        """Verify an image moved and renamed (as Media Fix does) is still found."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        attacher.attach(self.person_handle, self.parsed, selected=[0])
        media = next(iter(self.db.iter_media()))
        media.set_path("I0001_MacDonald_Lyman-Naturalization-1942.jpg")
        with DbTxn("Rename", self.db) as trans:
            self.db.commit_media(media, trans)

        review = attacher.review(self.person_handle, self.parsed)
        self.assertEqual(review.images[0].status, IMAGE_LINKED)
        self.assertEqual(
            review.images[0].media_path,
            "I0001_MacDonald_Lyman-Naturalization-1942.jpg",
        )

    def test_media_in_tree_but_not_on_citation(self) -> None:
        """Verify an image in the tree under another citation is linked, not added."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        attacher.attach(self.person_handle, self.parsed, selected=[0])
        citation = self.db.get_citation_from_handle(
            attacher.review(self.person_handle, self.parsed).citation_handle
        )
        citation.set_media_list([])
        with DbTxn("Unlink", self.db) as trans:
            self.db.commit_citation(citation, trans)

        review = attacher.review(self.person_handle, self.parsed)
        self.assertEqual(review.images[0].status, IMAGE_IN_TREE)
        result = attacher.attach(self.person_handle, self.parsed, selected=[0])
        self.assertEqual(result.media_added, 0)
        self.assertEqual(result.media_linked, 1)
        self.assertEqual(self.db.get_number_of_media(), 1)

    def test_citation_found_by_naid_after_page_edit(self) -> None:
        """Verify the record's citation is found by its NAID attribute."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        first = attacher.attach(self.person_handle, self.parsed, download=False)
        citation = self.db.get_citation_from_handle(first.citation_handle)
        citation.set_page("Naturalization index card, Lyman Angus MacDonald")
        with DbTxn("Edit page", self.db) as trans:
            self.db.commit_citation(citation, trans)

        second = attacher.attach(self.person_handle, self.parsed, download=False)
        self.assertEqual(second.citation_handle, first.citation_handle)
        self.assertFalse(second.citation_created)

    def test_download_one_for_preview(self) -> None:
        """Verify a preview download is reused by a later attach."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        review = attacher.review(self.person_handle, self.parsed)
        path = attacher.download_one(self.parsed, review.images[0])
        self.assertTrue(os.path.isfile(path))

        result = attacher.attach(self.person_handle, self.parsed, selected=[0])
        self.assertEqual(result.already_downloaded, 1)
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(self.session.get.call_count, 1)

    def test_attach_with_page_descriptions_and_text(self) -> None:
        """Verify page descriptions and Transcript notes on new media."""
        from gramps.gen.lib import NoteType

        attacher = NaraRecordAttacher(self.db, session=self.session)
        attacher.attach(
            self.person_handle,
            self.parsed,
            download=False,
            descriptions={0: "MacDonald, Lyman Angus - 1942, page 1: Cover or jacket"},
            page_texts={0: "Box 123 Cert. 456", 1: "   "},
        )
        media = sorted(self.db.iter_media(), key=lambda m: m.get_path())
        self.assertEqual(
            media[0].get_description(),
            "MacDonald, Lyman Angus - Naturalization 1942, page 1: Cover or jacket",
        )
        self.assertEqual(
            media[1].get_description(),
            "MacDonald, Lyman Angus - Naturalization 1942, image 2 of 2",
        )
        self.assertEqual(media[0].get_date_object().get_year(), 1942)
        notes = [self.db.get_note_from_handle(h) for h in media[0].get_note_list()]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].get_type(), NoteType.TRANSCRIPT)
        self.assertIn("Box 123 Cert. 456", notes[0].get())
        self.assertIn("machine-read", notes[0].get())
        self.assertEqual(media[1].get_note_list(), [])

        # Verify Transcript note is also on the Citation
        person = self.db.get_person_from_handle(self.person_handle)
        citation = self.db.get_citation_from_handle(person.get_citation_list()[0])
        cit_notes = [self.db.get_note_from_handle(h) for h in citation.get_note_list()]
        self.assertTrue(any(n.get_type() == NoteType.TRANSCRIPT for n in cit_notes))


# ------------------------------------------------------------
#
# TestNaraMergeWindowFlow
#
# ------------------------------------------------------------
class TestNaraMergeWindowFlow(unittest.TestCase):
    """
    Test attaching a record through the GWizard merge window: an incoming
    copy of the person, the window's own apply step, then finish_merge.
    """

    # The same tree, record and download stub as TestNaraRecordAttacher.
    # Borrowing its setUp hides the attributes from mypy, so name them here.
    media_dir: str
    db: DbWriteBase
    person_handle: PersonHandle
    parsed: dict[str, Any]
    session: Mock

    setUp = TestNaraRecordAttacher.setUp
    tearDown = TestNaraRecordAttacher.tearDown

    def _merge(self, resolutions: dict[str, str]) -> bool:
        """Load the record as an incoming person and apply the resolutions."""
        gwizard = NaraGWizard(self.db)
        handle = gwizard.load_for_person(self.person_handle, self.parsed)
        try:
            return gwizard.run_step(
                "apply",
                source_person_handle=handle,
                target_person_handle=self.person_handle,
                resolutions=resolutions,
            )
        finally:
            gwizard.context["source_db"].close()

    def test_incoming_person(self) -> None:
        """Verify the incoming copy has the name, the citation and the images."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        source_db, handle = attacher.build_incoming(
            self.person_handle, self.parsed, descriptions={0: "Page one"}
        )
        try:
            incoming = source_db.get_person_from_handle(handle)
            self.assertEqual(
                incoming.get_primary_name().get_first_name(), "Lyman Angus"
            )
            self.assertEqual(len(incoming.get_citation_list()), 1)
            citation = source_db.get_citation_from_handle(
                incoming.get_citation_list()[0]
            )
            self.assertEqual(
                [str(a.get_type()) for a in citation.get_attribute_list()],
                [NAID_ATTRIBUTE],
            )
            self.assertEqual(citation.get_media_list(), [])
            media = [
                source_db.get_media_from_handle(r.ref)
                for r in incoming.get_media_list()
            ]
            self.assertEqual(len(media), 2)
            self.assertTrue(media[0].get_path().startswith("https://"))
            self.assertEqual(
                media[0].get_description(),
                "MacDonald, Lyman Angus - Naturalization 1942, Page one",
            )
            self.assertEqual(
                str(media[0].get_attribute_list()[0].get_type()), OBJECT_ID_ATTRIBUTE
            )
            # Nothing is written to the family tree.
            self.assertEqual(self.db.get_number_of_citations(), 0)
            self.assertEqual(self.db.get_number_of_media(), 0)
        finally:
            source_db.close()

    def test_merge_copies_chosen_image_then_downloads_it(self) -> None:
        """Verify the chosen image is copied, downloaded and cited."""
        self.assertTrue(self._merge({"person_sources": "source", "media:0": "source"}))
        person = self.db.get_person_from_handle(self.person_handle)
        self.assertEqual(len(person.get_citation_list()), 1)
        self.assertEqual(len(person.get_media_list()), 1)
        self.assertEqual(self.db.get_number_of_media(), 1)

        attacher = NaraRecordAttacher(self.db, session=self.session)
        images, online = attacher.merged_images(self.person_handle, self.parsed)
        self.assertEqual(len(images), 1)
        self.assertEqual(len(online), 1)

        result = attacher.finish_merge(self.person_handle, self.parsed, download=True)
        self.assertEqual(result.downloaded, 1)
        self.assertEqual(result.media_linked, 1)
        media = self.db.get_media_from_handle(person.get_media_list()[0].ref)
        self.assertEqual(
            media.get_path(),
            "I00000_MacDonald_Lyman_Angus-Naturalization_image_1_of_2-1942.jpg",
        )
        self.assertTrue(media.get_checksum())
        citation = self.db.get_citation_from_handle(person.get_citation_list()[0])
        self.assertEqual([r.ref for r in citation.get_media_list()], [media.handle])
        self.assertEqual(attacher.merged_images(self.person_handle, self.parsed)[1], [])

    def test_finish_without_download_keeps_web_address(self) -> None:
        """Verify an image not downloaded keeps its web address but is cited."""
        self._merge({"person_sources": "source", "media:0": "source"})
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.finish_merge(self.person_handle, self.parsed)
        self.assertEqual(result.downloaded, 0)
        self.assertEqual(result.media_linked, 1)
        self.session.get.assert_not_called()
        media = next(self.db.iter_media())
        self.assertTrue(media.get_path().startswith("https://"))

    def test_second_merge_reuses_citation_and_image(self) -> None:
        """Verify merging the record again adds no duplicates."""
        self._merge({"person_sources": "source", "media:0": "source"})
        NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed, download=True
        )
        self._merge(
            {"person_sources": "source", "media:0": "source", "media:1": "source"}
        )
        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)
        self.assertEqual(self.db.get_number_of_media(), 2)
        person = self.db.get_person_from_handle(self.person_handle)
        self.assertEqual(len(person.get_citation_list()), 1)
        self.assertEqual(len(person.get_media_list()), 2)


# ------------------------------------------------------------
#
# TestNaraMergeWindowEvent
#
# ------------------------------------------------------------
class TestNaraMergeWindowEvent(unittest.TestCase):
    """
    The event a record documents (Naturalization, Military Service, ...)
    through the merge window: offered as an event row when the person has
    none, cited after the merge when they have one.
    """

    media_dir: str
    db: DbWriteBase
    person_handle: PersonHandle
    parsed: dict[str, Any]
    session: Mock

    setUp = TestNaraRecordAttacher.setUp
    tearDown = TestNaraRecordAttacher.tearDown

    # A Civil War card file record: no year in its title, and a date that is
    # the span over which the card index was compiled.
    MILITARY = {
        "title": "MacDonald, Lyman A - 214th Infantry, Company K",
        "series_title": "Civil War Veterans' Card File, 1861 - 1866",
        "date_str": "1899-1927",
    }

    def _incoming_events(self, parsed: dict[str, Any]) -> list[Event]:
        """Return the events of the incoming person built from this record."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        source_db, handle = attacher.build_incoming(self.person_handle, parsed)
        self.addCleanup(source_db.close)
        incoming = source_db.get_person_from_handle(handle)
        events = []
        for ref in incoming.get_event_ref_list():
            event = source_db.get_event_from_handle(ref.ref)
            self.assertEqual(event.get_citation_list(), incoming.get_citation_list())
            events.append(event)
        return events

    def _merge(self, with_event: bool) -> None:
        """Merge the record into the person, with or without its event row."""
        gwizard = NaraGWizard(self.db)
        handle = gwizard.load_for_person(self.person_handle, self.parsed)
        source_db = gwizard.context["source_db"]
        try:
            resolutions = {"person_sources": "source"}
            if with_event:
                incoming = source_db.get_person_from_handle(handle)
                for ref in incoming.get_event_ref_list():
                    resolutions["event:" + ref.ref] = "source"
            self.assertTrue(
                gwizard.run_step(
                    "apply",
                    source_person_handle=handle,
                    target_person_handle=self.person_handle,
                    resolutions=resolutions,
                )
            )
        finally:
            source_db.close()

    def _events(self, event_type: int) -> list[Event]:
        """Return the person's events of this type."""
        person = self.db.get_person_from_handle(self.person_handle)
        events = [
            self.db.get_event_from_handle(r.ref) for r in person.get_event_ref_list()
        ]
        return [e for e in events if e.get_type() == event_type]

    def _add_tree_event(self, event_type: int) -> str:
        """Add an event of this type to the person and return its handle."""
        with DbTxn("Add event", self.db) as trans:
            event = Event()
            event.set_type(EventType(event_type))
            handle = self.db.add_event(event, trans)
            person = self.db.get_person_from_handle(self.person_handle)
            ref = EventRef()
            ref.ref = handle
            person.add_event_ref(ref)
            self.db.commit_person(person, trans)
        return handle

    def test_incoming_person_has_the_records_event(self) -> None:
        """Check the incoming person has the record's event."""
        (event,) = self._incoming_events(self.parsed)
        self.assertEqual(event.get_type(), EventType.NATURALIZATION)
        self.assertEqual(event.get_date_object().get_year(), 1942)
        # The title is only the name and year, so no description.
        self.assertEqual(event.get_description(), "")

    def test_military_card_event_is_not_dated_by_the_series(self) -> None:
        """Check a military card's event is not dated by its series dates."""
        parsed = dict(self.parsed, **self.MILITARY)
        (event,) = self._incoming_events(parsed)
        self.assertEqual(event.get_type(), EventType.MILITARY_SERV)
        self.assertTrue(event.get_date_object().is_empty())
        self.assertEqual(event.get_description(), "214th Infantry, Company K")
        # The citation keeps the record's date.
        date = record_date(parsed)
        assert date is not None
        self.assertEqual(date.get_year(), 1899)

    def test_an_event_the_person_has_is_not_offered(self) -> None:
        """Check an event the person already has is not offered."""
        self._add_tree_event(EventType.NATURALIZATION)
        self.assertEqual(self._incoming_events(self.parsed), [])

    def test_merging_the_event_row_adds_it_with_the_records_citation(self) -> None:
        """Check merging the event row adds it with the record's citation."""
        self._merge(with_event=True)
        (event,) = self._events(EventType.NATURALIZATION)
        person = self.db.get_person_from_handle(self.person_handle)
        self.assertEqual(event.get_citation_list(), person.get_citation_list())
        self.assertEqual(self.db.get_number_of_citations(), 1)
        result = NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed
        )
        self.assertTrue(result.event_linked)
        self.assertEqual(len(self._events(EventType.NATURALIZATION)), 1)

    def test_finish_merge_cites_the_event_the_person_has(self) -> None:
        """Check finishing the merge cites the event the person has."""
        handle = self._add_tree_event(EventType.NATURALIZATION)
        self._merge(with_event=False)
        result = NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed
        )
        self.assertTrue(result.event_linked)
        event = self.db.get_event_from_handle(handle)
        person = self.db.get_person_from_handle(self.person_handle)
        self.assertEqual(event.get_citation_list(), person.get_citation_list())
        self.assertEqual(len(self._events(EventType.NATURALIZATION)), 1)

    def test_no_citation_merged_leaves_the_event_alone(self) -> None:
        """Check the event is left alone when no citation is merged."""
        handle = self._add_tree_event(EventType.NATURALIZATION)
        result = NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed
        )
        self.assertFalse(result.event_linked)
        self.assertEqual(self.db.get_event_from_handle(handle).get_citation_list(), [])

    def test_event_helpers(self) -> None:
        """Check the event date and description helpers."""
        self.assertIsNone(event_date({"title": "Doe, John - 214th Infantry"}))
        date = event_date({"title": "Doe, John - 1942", "date_str": "1899-1927"})
        assert date is not None
        self.assertEqual(date.get_year(), 1942)
        self.assertEqual(
            event_description({"title": "Doe, John Q - Company K, 3rd Regiment"}),
            "Company K, 3rd Regiment",
        )
        self.assertEqual(
            event_description({"title": "Petition for Naturalization"}),
            "Petition for Naturalization",
        )

    def test_custom_event_types_match_by_name(self) -> None:
        """Check custom event types match by name."""
        pension = EventType((EventType.CUSTOM, "Pension"))
        self.assertTrue(
            _same_event_type(pension, EventType((EventType.CUSTOM, "Pension")))
        )
        self.assertFalse(
            _same_event_type(pension, EventType((EventType.CUSTOM, "Probate")))
        )
        self.assertTrue(
            _same_event_type(EventType(EventType.CENSUS), EventType(EventType.CENSUS))
        )


# ------------------------------------------------------------
#
# TestNaraPageOrder
#
# ------------------------------------------------------------
class TestNaraPageOrder(unittest.TestCase):
    """A record's images are put in page order when it is read."""

    @staticmethod
    def _hit(filenames: list[str]) -> dict[str, Any]:
        """Return a search hit whose record has these image files."""
        return {
            "_id": "999",
            "_source": {
                "naId": "999",
                "record": {
                    "title": "1950 Census Population Schedules - Example County",
                    "digitalObjects": [
                        {
                            "objectUrl": "https://catalog.archives.gov/%s" % name,
                            "objectFilename": name,
                            "mimeType": "image/tiff",
                        }
                        for name in filenames
                    ],
                },
            },
        }

    def test_images_sorted_by_page_number(self) -> None:
        """Check images are sorted by page number."""
        names = ["ed_%05d.tif" % page for page in (1, 2, 9, 10, 8, 11, 3)]
        parsed = NaraCatalogInterface.parse_record(self._hit(names))
        self.assertEqual(
            [item["filename"] for item in parsed["digital_objects"]],
            ["ed_%05d.tif" % page for page in (1, 2, 3, 8, 9, 10, 11)],
        )

    def test_names_without_page_numbers_keep_their_order(self) -> None:
        """Check image names without page numbers keep their order."""
        names = ["2480.jpg", "2477.jpg", "2479.jpg"]
        parsed = NaraCatalogInterface.parse_record(self._hit(names))
        self.assertEqual(
            [item["filename"] for item in parsed["digital_objects"]], names
        )


# ------------------------------------------------------------
#
# TestNaraYearProblem
#
# ------------------------------------------------------------
class TestNaraYearProblem(unittest.TestCase):
    """A record dated before the person was born is not theirs."""

    media_dir: str
    db: DbWriteBase
    person_handle: PersonHandle
    parsed: dict[str, Any]
    session: Mock

    setUp = TestNaraRecordAttacher.setUp
    tearDown = TestNaraRecordAttacher.tearDown

    CENSUS = {
        "title": "1950 Census Population Schedules - California - ED 66-1026",
        "series_title": "Population Schedules for the 1950 Census",
        "date_str": "1950",
    }

    def _event(self, event_type: int, date_text: str) -> None:
        """Add a dated event of this type to the person."""
        with DbTxn("Add event", self.db) as trans:
            event = Event()
            event.set_type(EventType(event_type))
            date = Date()
            if date_text.startswith("abt "):
                date.set(
                    modifier=Date.MOD_ABOUT, value=(0, 0, int(date_text[4:]), False)
                )
            else:
                date.set_yr_mon_day(int(date_text), 0, 0)
            event.set_date_object(date)
            handle = self.db.add_event(event, trans)
            person = self.db.get_person_from_handle(self.person_handle)
            ref = EventRef()
            ref.ref = handle
            person.add_event_ref(ref)
            if event_type == EventType.BIRTH:
                person.set_birth_ref(ref)
            elif event_type == EventType.DEATH:
                person.set_death_ref(ref)
            self.db.commit_person(person, trans)

    def _problem(self, **fields: str) -> str:
        """Return the year problem for the record with these fields changed."""
        parsed = dict(self.parsed, **fields)
        return NaraRecordAttacher(self.db, session=self.session).year_problem(
            self.person_handle, parsed
        )

    def test_census_before_the_birth(self) -> None:
        """Check a census from before the birth is a problem."""
        self._event(EventType.BIRTH, "1953")
        self.assertEqual(
            self._problem(**self.CENSUS),
            "This 1950 record is from before Lyman Angus MacDonald was born (1953).",
        )

    def test_record_after_the_birth_is_fine(self) -> None:
        """Check a record from after the birth is fine."""
        self._event(EventType.BIRTH, "1900")
        self.assertEqual(self._problem(**self.CENSUS), "")

    def test_estimated_birth_allows_five_years(self) -> None:
        """Check an estimated birth year allows five years either way."""
        self._event(EventType.BIRTH, "abt 1953")
        self.assertEqual(self._problem(**self.CENSUS), "")
        self._event(EventType.DEATH, "1940")
        self.assertIn("after", self._problem(**self.CENSUS))

    CARD = {
        "title": "[Pennsylvania] Smith, John - 213th Infantry, Company K",
        "series_title": "Indexes to the Carded Records of Soldiers Who Served "
        "in Volunteer Organizations During the Civil War",
        "date_str": "1899-1927",
    }

    def test_civil_war_card_for_someone_too_young(self) -> None:
        """A Civil War card is not for someone born in 1855."""
        self._event(EventType.BIRTH, "1855")
        self._event(EventType.DEATH, "1910")
        self.assertEqual(
            self._problem(**self.CARD),
            "This is a Civil War (1861-1865) service record, but the person was "
            "born in 1855, so was at most 10 when it ended.",
        )

    def test_civil_war_card_for_someone_old_enough(self) -> None:
        """A Civil War card can be for someone born in 1822."""
        self._event(EventType.BIRTH, "1822")
        self._event(EventType.DEATH, "1898")
        self.assertEqual(self._problem(**self.CARD), "")

    def test_estimated_birth_allows_five_years_for_service(self) -> None:
        """Born about 1852 may have been 15 by 1865."""
        self._event(EventType.BIRTH, "abt 1852")
        self.assertEqual(self._problem(**self.CARD), "")

    def test_service_record_for_a_child(self) -> None:
        """Any service record is ruled out for someone who died at 4."""
        self._event(EventType.BIRTH, "1887")
        self._event(EventType.DEATH, "1891")
        problem = self._problem(
            title="Smith, John - 29th Militia", series_title="", date_str="1899-1927"
        )
        self.assertIn("died at about 4", problem)

    def test_pension_files_after_the_war(self) -> None:
        """A widow's pension file may name someone born after the war."""
        self._event(EventType.BIRTH, "1870")
        problem = self._problem(
            title="Smith, Mary - Widow of John Smith, 4th Infantry",
            series_title="Case Files of Approved Pension Applications of Widows "
            "... Who Served Mainly in the Civil War",
            date_str="1861-1934",
        )
        self.assertEqual(problem, "")

    REV_PENSION = {
        "title": "Revolutionary War Pension and Bounty Land Warrant Application "
        "File W. 1234, John Smith, Pa.",
        "series_title": "Case Files of Pension and Bounty-Land Warrant "
        "Applications Based on Revolutionary War Service",
        "date_str": "1800-1912",
    }

    def test_pension_files_long_after_the_war(self) -> None:
        """No one born in 1905 filed a Revolutionary War pension."""
        self._event(EventType.BIRTH, "1905")
        self._event(EventType.DEATH, "1906")
        self.assertEqual(
            self._problem(**self.REV_PENSION),
            "This is a Revolutionary War (1775-1783) pension or bounty land "
            "record, but the person was born in 1905, 122 years after it ended.",
        )

    def test_pension_files_for_a_late_widow(self) -> None:
        """A widow born 1810 could still claim a Revolutionary War pension."""
        self._event(EventType.BIRTH, "1810")
        self._event(EventType.DEATH, "1890")
        self.assertEqual(self._problem(**self.REV_PENSION), "")

    def test_pension_files_for_someone_dead_before_the_war(self) -> None:
        """A Civil War pension is not for someone who died in 1850."""
        self.assertIn(
            "died in 1850, before it began",
            service_problem(
                {
                    "title": "Smith, Mary - Widow of John Smith, 4th Infantry",
                    "series_title": "Pension Applications ... Civil War",
                },
                1800,
                1850,
            ),
        )

    NATURALIZATION = {
        "title": "SMITH, MARY - Born: 1904, Naturalized: 1953",
        "series_title": "Naturalization Index Cards",
        "date_str": "1865-1990",
    }

    def test_naturalization_for_a_child(self) -> None:
        """Someone who died at about 1 has no naturalization record."""
        self._event(EventType.BIRTH, "1905")
        self._event(EventType.DEATH, "1906")
        self.assertEqual(
            self._problem(**self.NATURALIZATION),
            "This is a naturalization record, but the person died at about 1 "
            "(1905-1906).",
        )

    def test_naturalization_for_an_adult(self) -> None:
        """Born 1904, died 1970: the 1953 naturalization can be theirs."""
        self._event(EventType.BIRTH, "1904")
        self._event(EventType.DEATH, "1970")
        self.assertEqual(self._problem(**self.NATURALIZATION), "")

    def test_a_birth_year_in_the_title_is_not_the_records_year(self) -> None:
        """ "Born: 1904, Naturalized: 1953" is a 1953 record."""
        self.assertEqual(record_year(self.NATURALIZATION), 1953)
        date_obj = event_date(self.NATURALIZATION)
        assert date_obj is not None
        self.assertEqual(date_obj.get_year(), 1953)

    def test_died_before_the_war(self) -> None:
        """A Civil War card is not for someone who died in 1850."""
        self._event(EventType.BIRTH, "1800")
        self._event(EventType.DEATH, "1850")
        self.assertIn("died in 1850, before it began", self._problem(**self.CARD))

    DRAFT = {
        "title": "Smith, John - Smith, William",
        "series_title": "World War II Draft Registration Cards",
        "date_str": "1940-1947",
    }

    def test_draft_card_after_the_death(self) -> None:
        """A World War II draft card is not for someone who died in 1910."""
        self._event(EventType.BIRTH, "1855")
        self._event(EventType.DEATH, "1910")
        self.assertEqual(
            self._problem(**self.DRAFT),
            "This is a World War II draft registration (1940-1947), but the "
            "person died in 1910, before it began.",
        )

    def test_draft_card_for_someone_of_draft_age(self) -> None:
        """Born 1890, alive in 1942: of draft age."""
        self._event(EventType.BIRTH, "1890")
        self._event(EventType.DEATH, "1960")
        self.assertEqual(self._problem(**self.DRAFT), "")

    def test_draft_card_for_someone_too_young_or_too_old(self) -> None:
        """Born 1935 is too young; born 1860 was over 65 by 1940."""
        self._event(EventType.BIRTH, "1935")
        self.assertIn("so was at most 12 then", self._problem(**self.DRAFT))
        self.assertIn(
            "so was already 80",
            service_problem(dict(self.parsed, **self.DRAFT), 1860, None),
        )

    def test_draft_war_from_the_dates(self) -> None:
        """Selective Service cards with no war named go by their dates."""
        self._event(EventType.BIRTH, "1855")
        self._event(EventType.DEATH, "1910")
        problem = self._problem(
            title="Smith, John - Smith, William",
            series_title="Selective Service System. Arkansas State Headquarters",
            date_str="1940-1947",
        )
        self.assertIn("World War II draft registration", problem)
        self.assertEqual(
            self._problem(
                title="Smith, John - Smith, William",
                series_title="Selective Service System. Arkansas State Headquarters",
                date_str="1917-1918",
            ),
            "This is a World War I draft registration (1917-1918), but the "
            "person died in 1910, before it began.",
        )

    def test_census_after_the_death(self) -> None:
        """Check a census from after the death is a problem."""
        self._event(EventType.BIRTH, "1880")
        self._event(EventType.DEATH, "1940")
        self.assertEqual(
            self._problem(**self.CENSUS),
            "This 1950 census is from after Lyman Angus MacDonald died (1940).",
        )

    def test_other_records_after_the_death_are_fine(self) -> None:
        """A naturalization file (or a pension) can be dated after a death."""
        self._event(EventType.DEATH, "1930")
        self.assertEqual(self._problem(), "")

    def test_a_series_span_is_not_the_records_year(self) -> None:
        """A card index compiled 1899-1927 can be about someone who died earlier."""
        self._event(EventType.DEATH, "1890")
        problem = self._problem(
            title="MacDonald, Lyman A - 214th Infantry, Company K",
            series_title="Index to Civil War census cards",
            date_str="1899-1927",
        )
        self.assertEqual(problem, "")

    def test_no_dates_no_problem(self) -> None:
        """Check a person without dates has no year problem."""
        self.assertEqual(self._problem(**self.CENSUS), "")


# ------------------------------------------------------------
#
# TestNaraRecordText
#
# ------------------------------------------------------------
class TestNaraRecordText(unittest.TestCase):
    """Test fetching a record's machine-read page text."""

    @patch("requests.get")
    def test_fetch_record_text(self, mock_get: Mock) -> None:
        """Verify one call returns every page's text by object ID."""
        reply = Mock()
        reply.status_code = 200
        reply.json.return_value = _load_sample("nara_record_pension_text.json")
        mock_get.return_value = reply
        client = NaraCatalogInterface(api_key="key99")

        texts = client.fetch_record_text("115768360")
        assert texts is not None

        self.assertEqual(mock_get.call_count, 1)
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params, {"naId": "115768360", "includeExtractedText": "true"})
        self.assertEqual(len(texts), 12)
        self.assertIn("Box 31981", texts["115768361"])
        self.assertIn("CLAIM FOR WIDOW'S PENSION", texts["115768362"])

    @patch("requests.get")
    def test_fetch_record_text_failure(self, mock_get: Mock) -> None:
        """Verify a failed call returns None."""
        reply = Mock()
        reply.status_code = 403
        mock_get.return_value = reply
        self.assertIsNone(NaraCatalogInterface().fetch_record_text("1"))

        import requests

        mock_get.side_effect = requests.exceptions.ConnectionError("down")
        self.assertIsNone(NaraCatalogInterface().fetch_record_text("1"))

    def test_texts_from_hits_without_text(self) -> None:
        """Verify images without extracted text map to ''."""
        hits = [
            {
                "_source": {
                    "record": {
                        "digitalObjects": [{"objectId": "9"}, {"objectUrl": "x"}]
                    }
                }
            }
        ]
        self.assertEqual(NaraCatalogInterface.texts_from_hits(hits), {"9": ""})


# ------------------------------------------------------------
#
# Media Fix naming of NARA images
#
# ------------------------------------------------------------
def _card_record() -> dict[str, Any]:
    """A one-image NARA index card record (invented person)."""
    return {
        "naid": "100000001",
        "title": "[Ohio] Doe, John Q - 99th Infantry, Company A",
        "series_title": (
            "Indexes to the Carded Records of Soldiers Who Served in "
            "Volunteer Organizations During the Civil War"
        ),
        "series_naid": "100000000",
        "date_str": "1899-1927",
        "creators": ["War Department"],
        "web_url": "https://catalog.archives.gov/id/100000001",
        "scope_note": "",
        "digital_objects": [
            {
                "object_id": "200000001",
                "filename": "1234.jpg",
                "size": 100,
                "url": "https://example.org/1234.jpg",
                "mime_type": "image/jpeg",
            }
        ],
    }


# ------------------------------------------------------------
#
# TestNaraMediaFixNaming
#
# ------------------------------------------------------------
class TestNaraMediaFixNaming(unittest.TestCase):
    """NARA images, dates and repository references follow Media Fix."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.media_dir = tempfile.mkdtemp(prefix="nara-media-")
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        self.db.set_mediapath(self.media_dir)
        person = Person()
        name = Name()
        name.set_first_name("John Quincy")
        surname = Surname()
        surname.set_surname("Doe")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Add person", self.db) as trans:
            self.person_handle = PersonHandle(self.db.add_person(person, trans))
        self.parsed = _card_record()
        self.session = Mock()
        self.session.get.return_value = _FakeReply(content=b"card image")

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()
        shutil.rmtree(self.media_dir, ignore_errors=True)

    def test_record_helpers(self) -> None:
        """Check the record type, year and date helpers."""
        self.assertEqual(record_doc_type(self.parsed), "Military")
        self.assertEqual(record_year(self.parsed), 1899)
        self.assertEqual(nara_date_text("1899-1927"), "from 1899 to 1927")
        span = parse_nara_date("1899-1927")
        assert span is not None
        self.assertTrue(span.is_valid())
        self.assertEqual(span.get_year(), 1899)
        self.assertEqual(span.get_stop_year(), 1927)
        dated = dict(self.parsed, title="Doe, John Q - 1942")
        self.assertEqual(record_year(dated), 1942)
        dated_date = record_date(dated)
        assert dated_date is not None
        self.assertEqual(dated_date.get_year(), 1942)

    def test_media_fix_filename(self) -> None:
        """Check the Media Fix file name for a record image."""
        person = self.db.get_person_from_handle(self.person_handle)
        self.assertEqual(
            media_fix_filename(person, "Doe, John Quincy - Military 1899", 0, ".jpg"),
            "I00000_Doe_John_Quincy-Military-1899.jpg",
        )

    def test_single_image_is_named_and_dated(self) -> None:
        """Check a single image is named and dated."""
        attacher = NaraRecordAttacher(self.db, session=self.session)
        result = attacher.attach(
            self.person_handle,
            self.parsed,
            descriptions={0: self.parsed["title"] + ", page 1"},
        )
        self.assertEqual(result.downloaded, 1)
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "I00000_Doe_John_Quincy-Military-1899.jpg")
        self.assertEqual(media.get_description(), "Doe, John Quincy - Military 1899")
        self.assertEqual(media.get_date_object().get_year(), 1899)
        self.assertTrue(os.path.isfile(os.path.join(self.media_dir, media.get_path())))
        citation = self.db.get_citation_from_handle(result.citation_handle)
        self.assertTrue(citation.get_date_object().is_valid())
        self.assertEqual(citation.get_date_object().get_stop_year(), 1927)
        (source,) = list(self.db.iter_sources())
        from gramps.gen.lib import SourceMediaType

        self.assertEqual(
            source.get_reporef_list()[0].get_media_type(), SourceMediaType.CARD
        )

    def test_different_file_with_same_name_is_kept(self) -> None:
        """Check a different file with the same name is kept."""
        with open(
            os.path.join(self.media_dir, "I00000_Doe_John_Quincy-Military-1899.jpg"),
            "wb",
        ) as out:
            out.write(b"another card")
        NaraRecordAttacher(self.db, session=self.session).attach(
            self.person_handle, self.parsed
        )
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "I00000_Doe_John_Quincy-Military-1899_2.jpg")
        with open(
            os.path.join(self.media_dir, "I00000_Doe_John_Quincy-Military-1899.jpg"),
            "rb",
        ) as kept:
            self.assertEqual(kept.read(), b"another card")

    def test_identical_file_with_same_name_is_reused(self) -> None:
        """Check an identical file with the same name is reused."""
        with open(
            os.path.join(self.media_dir, "I00000_Doe_John_Quincy-Military-1899.jpg"),
            "wb",
        ) as out:
            out.write(b"card image")
        NaraRecordAttacher(self.db, session=self.session).attach(
            self.person_handle, self.parsed
        )
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "I00000_Doe_John_Quincy-Military-1899.jpg")
        self.assertEqual(os.listdir(self.media_dir), [media.get_path()])

    def test_merge_window_names_download_and_cites_transcript(self) -> None:
        """Check the merge window names the download and cites the transcript."""
        from gramps.gen.lib import NoteType

        gwizard = NaraGWizard(self.db)
        handle = gwizard.load_for_person(
            self.person_handle,
            self.parsed,
            {0: self.parsed["title"] + ", page 1"},
            {0: "Co. A, 99 Ohio Inf."},
        )
        try:
            source_db = gwizard.context["source_db"]
            incoming = source_db.get_person_from_handle(handle)
            citation = source_db.get_citation_from_handle(
                incoming.get_citation_list()[0]
            )
            notes = [
                source_db.get_note_from_handle(h) for h in citation.get_note_list()
            ]
            self.assertTrue(any(n.get_type() == NoteType.TRANSCRIPT for n in notes))
            self.assertTrue(
                gwizard.run_step(
                    "apply",
                    source_person_handle=handle,
                    target_person_handle=self.person_handle,
                    resolutions={"person_sources": "source", "media:0": "source"},
                )
            )
        finally:
            gwizard.context["source_db"].close()
        result = NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed, download=True
        )
        self.assertEqual(result.downloaded, 1)
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "I00000_Doe_John_Quincy-Military-1899.jpg")
        self.assertTrue(media.get_checksum())

    def test_no_base_path_keeps_web_addresses(self) -> None:
        """Without a base media path nothing is downloaded or written."""
        self.db.set_mediapath("")
        result = NaraRecordAttacher(self.db, session=self.session).attach(
            self.person_handle, self.parsed
        )
        self.assertTrue(result.no_base_path)
        self.assertEqual(result.downloaded, 0)
        self.session.get.assert_not_called()
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "https://example.org/1234.jpg")

    def test_no_base_path_finish_merge_skips_download(self) -> None:
        """Check finishing a merge without a base media path skips the download."""
        gwizard = NaraGWizard(self.db)
        handle = gwizard.load_for_person(self.person_handle, self.parsed, {}, {})
        try:
            gwizard.run_step(
                "apply",
                source_person_handle=handle,
                target_person_handle=self.person_handle,
                resolutions={"person_sources": "source", "media:0": "source"},
            )
        finally:
            gwizard.context["source_db"].close()
        self.db.set_mediapath("")
        result = NaraRecordAttacher(self.db, session=self.session).finish_merge(
            self.person_handle, self.parsed, download=True
        )
        self.assertTrue(result.no_base_path)
        self.session.get.assert_not_called()
        (media,) = list(self.db.iter_media())
        self.assertEqual(media.get_path(), "https://example.org/1234.jpg")

    def test_no_base_path_preview_uses_temporary_folder(self) -> None:
        """Check a preview without a base media path uses a temporary folder."""
        self.db.set_mediapath("")
        folder = NaraRecordAttacher(self.db).download_folder("100000001")
        self.assertTrue(folder.startswith(tempfile.gettempdir()))

    def test_final_path_uses_media_base_path(self) -> None:
        """Check the final path is under the base media path."""
        attacher = NaraRecordAttacher(self.db)
        person = self.db.get_person_from_handle(self.person_handle)
        image = ImageStatus(0, "1", "1234.jpg", 1, "https://example.org/1234.jpg", "")
        self.assertEqual(
            os.path.normcase(attacher.final_path(person, self.parsed, image, "")),
            os.path.normcase(
                os.path.join(self.media_dir, "I00000_Doe_John_Quincy-Military-1899.jpg")
            ),
        )
