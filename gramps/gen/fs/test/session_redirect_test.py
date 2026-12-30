#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  Gramps developers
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
Redirects answered through the Gramps FamilySearch sign-in service are
followed back through the service, never straight to FamilySearch.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import threading
import unittest
from typing import Any
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.fs.session import AUTH_PROVIDER_FOUNDATION, ENV_PROD, Session

PORTAL = "https://portal.example"


def _response(status: int, location: str = "") -> Any:
    """Return a fake response."""
    response = MagicMock()
    response.status_code = status
    response.headers = {"Location": location} if location else {}
    return response


# ------------------------------------------------------------
#
# FoundationRedirectTest
#
# ------------------------------------------------------------
class FoundationRedirectTest(unittest.TestCase):
    """Session._request_through_foundation."""

    def setUp(self) -> None:
        """A signed-in session using the sign-in service, sending nothing."""
        session = Session.__new__(Session)
        session.auth_provider = AUTH_PROVIDER_FOUNDATION
        session.foundation_base_url = PORTAL
        session.foundation_access_code = "code"
        session.foundation_session_token = "token"
        session.access_token = "token"
        session.api_url = "https://api.familysearch.org"
        session.fs_url = "https://www.familysearch.org"
        session.web_url = "https://www.familysearch.org"
        session.api_timeout_s = 30
        session.ident_url = "https://ident.familysearch.org"
        session.foundation_login_id = "login"
        session.auth_generation = 0
        session._auth_state_lock = threading.RLock()
        profile = MagicMock()
        profile.env = ENV_PROD
        session._profile = profile
        self.sent: list[tuple[str, str, dict[str, Any]]] = []
        self.answers: list[Any] = []

        def send(method_name: str, url: str, **kwargs: Any) -> Any:
            """Record the request and give the next answer."""
            self.sent.append((method_name, url, dict(kwargs)))
            return self.answers.pop(0)

        session._request_with_api_retry = send  # type: ignore[method-assign]
        self.session = session

    def test_merged_person_followed_through_the_service(self) -> None:
        """A redirect to api.familysearch.org goes back through the service."""
        done = _response(200)
        self.answers = [
            _response(
                301, "https://api.familysearch.org/platform/tree/persons/KWQS-BBB"
            ),
            done,
        ]
        result = self.session.get("/platform/tree/persons/KWQS-AAA")
        self.assertIs(result, done)
        self.assertEqual(len(self.sent), 2)
        self.assertTrue(self.sent[0][1].startswith(PORTAL + "/v1/fs/proxy/"))
        self.assertTrue(self.sent[1][1].startswith(PORTAL + "/v1/fs/proxy-abs?"))
        self.assertIn("KWQS-BBB", self.sent[1][1])
        self.assertTrue(all(kw["allow_redirects"] is False for _m, _u, kw in self.sent))

    def test_relative_redirect(self) -> None:
        """An API path in the redirect is sent through the service too."""
        self.answers = [
            _response(307, "/platform/tree/persons/KWQS-BBB"),
            _response(200),
        ]
        self.session.get("/platform/tree/persons/KWQS-AAA")
        self.assertEqual(
            self.sent[1][1], PORTAL + "/v1/fs/proxy/platform/tree/persons/KWQS-BBB"
        )

    def test_redirect_elsewhere_not_followed(self) -> None:
        """A redirect to another site is handed back, not followed."""
        moved = _response(302, "https://elsewhere.example/page")
        self.answers = [moved]
        self.assertIs(self.session.get("/platform/tree/persons/KWQS-AAA"), moved)
        self.assertEqual(len(self.sent), 1)

    def test_caller_can_have_the_redirect(self) -> None:
        """allow_redirects=False gives the caller the redirect itself."""
        moved = _response(301, "/platform/tree/persons/KWQS-BBB")
        self.answers = [moved]
        result = self.session.get(
            "/platform/tree/persons/KWQS-AAA", allow_redirects=False
        )
        self.assertIs(result, moved)
        self.assertEqual(len(self.sent), 1)

    def test_see_other_becomes_get(self) -> None:
        """A 303 after a POST is fetched with GET, without the body."""
        self.answers = [
            _response(303, "/platform/tree/persons/KWQS-BBB"),
            _response(200),
        ]
        self.session.post("/platform/tree/persons", json={"a": 1})
        self.assertEqual(self.sent[1][0], "get")
        self.assertNotIn("json", self.sent[1][2])

    def test_redirect_loop_stops(self) -> None:
        """Redirects are followed a few times at most."""
        self.answers = [
            _response(302, "/platform/tree/persons/KWQS-AAA") for _ in range(10)
        ]
        self.session.get("/platform/tree/persons/KWQS-AAA")
        self.assertEqual(len(self.sent), 6)


if __name__ == "__main__":
    unittest.main()
