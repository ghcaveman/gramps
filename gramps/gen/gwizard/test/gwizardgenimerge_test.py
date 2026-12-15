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

"""Unit tests for Geni merge backend."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import unittest
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import Person, Name, Surname, EventType
from gramps.gen.gwizard.gwizardgeniusage import GeniUsage
from gramps.gen.gwizard.gwizardgenimerge import (
    GENI_ID_ATTRIBUTE,
    GENI_REPOSITORY_NAME,
    GeniCatalogInterface,
    GeniGWizard,
    GeniRecordAttacher,
    client_failure_text,
    client_search_blocked,
    format_size,
    parse_geni_date,
)


# ------------------------------------------------------------
#
# TestGwGeniMerge
#
# ------------------------------------------------------------
class TestGwGeniMerge(unittest.TestCase):
    """Test suite for GeniCatalogInterface, GeniGWizard, and GeniRecordAttacher."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_format_size(self) -> None:
        """Test formatting sizes."""
        self.assertEqual(format_size(0), "")
        self.assertEqual(format_size(1024), "1.0 KB")
        self.assertEqual(format_size(1048576 * 2), "2.0 MB")

    def test_parse_geni_date(self) -> None:
        """Test parsing dates."""
        d1 = parse_geni_date({"year": 1809, "month": 2, "day": 12})
        self.assertIsNotNone(d1)
        assert d1 is not None
        self.assertEqual(d1.get_year(), 1809)
        self.assertEqual(d1.get_month(), 2)
        self.assertEqual(d1.get_day(), 12)

        d2 = parse_geni_date("1865-04-15")
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertEqual(d2.get_year(), 1865)

    def test_geni_catalog_parse_record(self) -> None:
        """Test parse_record normalizes raw Geni profile JSON."""
        raw_doc = {
            "id": "profile-6000000001234567890",
            "guid": "6000000001234567890",
            "first_name": "Abraham",
            "last_name": "Lincoln",
            "name": "Abraham Lincoln, 16th President of the USA",
            "gender": "male",
            "birth": {
                "date": {"year": 1809, "month": 2, "day": 12},
                "location": {"place_name": "Hardin County, Kentucky"},
            },
            "death": {
                "date": {"year": 1865, "month": 4, "day": 15},
                "location": {"place_name": "Washington, D.C."},
            },
            "mugshot_urls": {
                "large": "https://media.geni.com/p13/large.jpg",
                "thumb": "https://media.geni.com/p13/thumb.jpg",
            },
        }
        parsed = GeniCatalogInterface.parse_record(raw_doc)
        self.assertEqual(parsed["id"], "profile-6000000001234567890")
        self.assertEqual(parsed["first_name"], "Abraham")
        self.assertEqual(parsed["last_name"], "Lincoln")
        self.assertEqual(parsed["gender"], "M")
        self.assertEqual(parsed["birth_year"], 1809)
        self.assertEqual(parsed["death_year"], 1865)
        self.assertEqual(parsed["image_url"], "https://media.geni.com/p13/large.jpg")
        self.assertTrue(len(parsed["digital_objects"]) >= 1)

    def test_geni_gwizard_load(self) -> None:
        """Test GeniGWizard loading profiles into in-memory Gramps database."""
        raw_doc = {
            "id": "profile-600000000999",
            "first_name": "George",
            "last_name": "Washington",
            "name": "George Washington",
            "gender": "male",
            "birth": {"date": {"year": 1732}},
            "death": {"date": {"year": 1799}},
        }
        wizard = GeniGWizard(self.db)
        connected = wizard.connect(query="George Washington", hits=[raw_doc])
        self.assertTrue(connected)

        people = wizard.load()
        self.assertTrue(len(people) >= 1)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "George")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Washington")

        # Verify repository and source
        repo = next(wizard.db.iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), GENI_REPOSITORY_NAME)

        source = next(wizard.db.iter_sources(), None)
        self.assertIsNotNone(source)

        wizard.close()

    def test_geni_record_attacher(self) -> None:
        """Test GeniRecordAttacher attaching profile to existing Person."""
        person = Person()
        name = Name()
        name.set_first_name("Abraham")
        s = Surname()
        s.set_surname("Lincoln")
        name.add_surname(s)
        person.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            p_handle = self.db.add_person(person, trans)

        parsed = {
            "id": "profile-60000000012345",
            "display_name": "Abraham Lincoln",
            "first_name": "Abraham",
            "last_name": "Lincoln",
            "web_url": "https://www.geni.com/people/Abraham-Lincoln/profile-60000000012345",
            "digital_objects": [],
        }

        mock_session = MagicMock()
        attacher = GeniRecordAttacher(self.db, session=mock_session)

        review = attacher.review(p_handle, parsed)
        self.assertFalse(review.citation_on_person)

        res = attacher.attach_record(
            person_handle=p_handle,
            parsed=parsed,
            event_type=EventType(EventType.BIRTH),
        )
        self.assertTrue(res.repository_created)
        self.assertTrue(res.source_created)
        self.assertTrue(res.citation_created)
        self.assertTrue(res.person_linked)
        self.assertTrue(res.event_created)

        cit = self.db.get_citation_from_handle(res.citation_handle)
        self.assertIsNotNone(cit)
        assert cit is not None
        geni_attrs = [
            str(a.get_value())
            for a in cit.get_attribute_list()
            if str(a.get_type()) == GENI_ID_ATTRIBUTE
        ]
        self.assertIn("profile-60000000012345", geni_attrs)


def _response(status: int, body: object, text: str = "") -> MagicMock:
    """Return a fake requests response."""
    resp = MagicMock()
    resp.status_code = status
    resp.headers = {}
    resp.json.return_value = body
    resp.text = text or str(body)
    return resp


def _client(api_key: str, *responses: MagicMock) -> GeniCatalogInterface:
    """Return a client whose requests get the given responses in turn."""
    client = GeniCatalogInterface(api_key=api_key, usage=GeniUsage(None))
    client.session = MagicMock()
    client.session.get.side_effect = list(responses)
    return client


# ------------------------------------------------------------
#
# TestGwGeniRefusals
#
# ------------------------------------------------------------
class TestGwGeniRefusals(unittest.TestCase):
    """Geni's refusals are explained and remembered."""

    def test_subscription_required(self) -> None:
        """A 403 'Subscription required' on search blocks search only."""
        client = _client(
            "test-token",
            _response(
                403,
                {"error": {"type": "ApiException", "message": "Subscription required"}},
            ),
        )
        self.assertIsNone(client.search_profiles(first_name="John", last_name="Smith"))
        self.assertIn("Subscription required", client.failure_text())
        self.assertIn("Geni Pro", client.failure_text())
        self.assertEqual(client.search_blocked_reason(), client.failure_text())
        self.assertEqual(client.access_refused, "")

    def test_invalid_token(self) -> None:
        """A 401 says the token in GENI_API_KEY was rejected."""
        client = _client(
            "expired-token",
            _response(
                401,
                {
                    "error": {
                        "type": "OAuthException",
                        "message": "Invalid access token",
                    }
                },
            ),
        )
        self.assertIsNone(client.search_profiles(last_name="Smith"))
        self.assertIn("GENI_API_KEY", client.failure_text())
        self.assertIn("Invalid access token", client.failure_text())
        self.assertTrue(client.access_refused)
        self.assertTrue(client.search_blocked_reason())

    def test_missing_token(self) -> None:
        """With no token the message says GENI_API_KEY is not set."""
        with patch.dict(os.environ, {"GENI_API_KEY": ""}):
            client = _client(
                "",
                _response(401, {"error": {"message": "Invalid access token"}}),
            )
        self.assertIsNone(client.search_profiles(last_name="Smith"))
        self.assertIn("not set", client.failure_text())

    def test_profile_refusal_does_not_block_search(self) -> None:
        """A 403 on a profile fetch does not stop profile searches."""
        client = _client(
            "test-token",
            _response(403, {"error": {"message": "Access denied"}}),
        )
        self.assertIsNone(client.fetch_profile("profile-1"))
        self.assertIn("Access denied", client.failure_text())
        self.assertEqual(client.search_blocked_reason(), "")

    def test_success_clears_last_error(self) -> None:
        """A later successful request clears the last failure."""
        client = _client(
            "test-token",
            _response(500, {"error": {"message": "Server error"}}),
            _response(200, {"results": []}),
        )
        self.assertIsNone(client.search_profiles(last_name="Smith"))
        self.assertIn("HTTP 500", client.failure_text())
        self.assertEqual(client.search_profiles(last_name="Smith"), {"results": []})
        self.assertEqual(client.last_error, "")

    def test_helpers_accept_other_clients(self) -> None:
        """The helpers give safe answers for clients without these methods."""
        self.assertEqual(client_search_blocked(MagicMock()), "")
        self.assertEqual(client_search_blocked(object()), "")
        self.assertEqual(client_failure_text(object()), "Geni profile search failed.")


if __name__ == "__main__":
    unittest.main()
