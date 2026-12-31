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

"""Unit tests for FamilySearch as a GWizard Multi-Archive Record Scan source."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import unittest
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizard_base import RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citeids import ID_FS_PERSON
from gramps.gen.lib import Attribute, Person
from gramps.gen.types import PersonHandle
from gramps.gen.gwizard.gwizardfamilysearch import FamilySearchAuthenticationError
from gramps.plugins.tool.gwizardfssource import (
    FamilySearchSource,
    candidate_from_fs_result,
    load_on_reg,
)


# ------------------------------------------------------------------
#
# FamilySearchSourceTest
#
# ------------------------------------------------------------------
class FamilySearchSourceTest(unittest.TestCase):
    """Searching, looking up, and opening merges through FamilySearchSource."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.mock_client = MagicMock()
        self.mock_client.search_person.return_value = [
            {
                "fsid": "ABRA-LNC",
                "name": "Abraham Lincoln",
                "life": "1809 - 1865",
            }
        ]
        self.source = FamilySearchSource(client=self.mock_client)
        self.query = RecordQuery(given="Abraham", surnames=["Lincoln"], birth_year=1809)

    def test_load_on_reg_returns_source(self) -> None:
        """Check registration returns one FamilySearch source."""
        sources = load_on_reg(None, None, None)
        self.assertEqual(len(sources), 1)
        self.assertIsInstance(sources[0], FamilySearchSource)
        self.assertEqual(sources[0].source_id, "familysearch")
        self.assertEqual(sources[0].checks_ids, (ID_FS_PERSON,))

    def test_candidate_from_fs_result(self) -> None:
        """Check a search result becomes a match candidate."""
        cand = candidate_from_fs_result(
            {
                "fsid": "ABRA-LNC",
                "name": "Abraham Lincoln",
                "life": "1809 - 1865",
            }
        )
        self.assertEqual(cand.given, "Abraham")
        self.assertEqual(cand.surnames, ["Lincoln"])
        self.assertEqual(cand.birth_years, (1809, 1809))
        self.assertEqual(cand.death_years, (1865, 1865))

    def test_linked_key(self) -> None:
        """Check a person's linked FamilySearch ID is found."""
        p = Person()
        self.assertEqual(self.source.linked_key(None, p), "")

        attr = Attribute()
        attr.set_type("_FSFTID")
        attr.set_value("ABRA-LNC")
        p.add_attribute(attr)
        self.assertEqual(self.source.linked_key(None, p), "ABRA-LNC")

    def test_search(self) -> None:
        """Check a search returns the match."""
        matches = self.source.search(self.query)
        self.assertEqual(len(matches), 1)
        m = matches[0]
        self.assertEqual(m.key, "ABRA-LNC")
        self.assertIn("Abraham Lincoln", m.label)
        self.assertIn(
            "https://www.familysearch.org/tree/person/details/ABRA-LNC", m.url
        )

    def test_search_sends_every_known_part(self) -> None:
        """Birth and death years and gender go into the search."""
        query = RecordQuery(
            given="John",
            surnames=["Smith"],
            birth_year=1850,
            death_year=1920,
            gender="male",
        )
        self.source.search(query)
        kwargs = self.mock_client.search_person.call_args.kwargs
        self.assertEqual((kwargs["first_name"], kwargs["last_name"]), ("John", "Smith"))
        self.assertEqual((kwargs["birth_date"], kwargs["death_date"]), ("1850", "1920"))
        self.assertEqual(kwargs["gender"], "male")

    def test_search_sends_relatives(self) -> None:
        """The parents and the first spouse go into the search."""
        self.source.search(
            RecordQuery(
                given="John",
                surnames=["Smith"],
                father_first_name="Peter",
                mother_first_name="Unknown",
                spouses=[("Ann", "Jones"), ("Jane", "Brown")],
            )
        )
        sent = self.mock_client.search_person.call_args.kwargs["relatives"]
        self.assertEqual(
            sent,
            {
                "father_given": "Peter",
                "mother_given": "",
                "spouse_given": "Ann",
                "spouse_surname": "Jones",
            },
        )

    def test_search_leaves_unknown_parts_out(self) -> None:
        """Unknown years and gender are sent empty (left out of the search)."""
        self.source.search(RecordQuery(given="John", surnames=["Smith"]))
        kwargs = self.mock_client.search_person.call_args.kwargs
        self.assertEqual(
            (kwargs["birth_date"], kwargs["death_date"], kwargs["gender"]),
            ("", "", ""),
        )

    def test_lookup(self) -> None:
        """Check looking up an ID returns its match."""
        m = self.source.lookup("ABRA-LNC")
        self.assertIsNotNone(m)
        assert m is not None
        self.assertEqual(m.key, "ABRA-LNC")
        self.assertEqual(
            m.url, "https://www.familysearch.org/tree/person/details/ABRA-LNC"
        )

    def test_lookup_reads_the_profile(self) -> None:
        """The linked profile is read, so it has a name and years to score."""
        m = self.source.lookup("abra-lnc")
        assert m is not None
        self.mock_client.search_person.assert_called_once_with(query="ABRA-LNC")
        self.assertEqual(m.candidate.given, "Abraham")
        self.assertEqual(m.candidate.surnames, ["Lincoln"])
        self.assertEqual(m.candidate.birth_years, (1809, 1809))

    def test_lookup_merged_profile(self) -> None:
        """A linked profile merged on FamilySearch gives the surviving one."""
        self.mock_client.search_person.return_value = [
            {"fsid": "KWQS-BBB", "name": "John Smith", "merged_from": "KWQS-AAA"}
        ]
        m = self.source.lookup("KWQS-AAA")
        assert m is not None
        self.assertEqual(m.key, "KWQS-BBB")
        self.assertIn("merged from KWQS-AAA", m.label)
        self.assertEqual(m.data, {"merged_from": "KWQS-AAA"})

    def test_update_link(self) -> None:
        """Update Links points the person at the surviving profile."""
        from gramps.gen.db import DbTxn
        from gramps.gen.db.utils import make_database
        from gramps.gen.gwizard.gwizardfamilysearch import get_familysearch_id

        db = make_database("sqlite")
        db.load(":memory:")
        self.addCleanup(db.close)
        person = Person()
        attr = Attribute()
        attr.set_type("_FSFTID")
        attr.set_value("KWQS-AAA")
        person.add_attribute(attr)
        with DbTxn("add", db) as trans:
            db.add_person(person, trans)
        handle = person.get_handle()

        self.assertTrue(self.source.update_link(db, handle, "kwqs-bbb"))
        stored = db.get_person_from_handle(handle)
        self.assertEqual(get_familysearch_id(stored), "KWQS-BBB")
        self.assertEqual(len(stored.get_attribute_list()), 1)
        # Already pointing there: nothing to change.
        self.assertFalse(self.source.update_link(db, handle, "KWQS-BBB"))

    def test_lookup_missing_profile(self) -> None:
        """A linked ID FamilySearch does not return gives no match."""
        self.mock_client.search_person.return_value = []
        self.assertIsNone(self.source.lookup("ABRA-LNC"))

    def test_available_when_signed_in(self) -> None:
        """A signed-in session can be scanned."""
        self.mock_client.is_authenticated.return_value = True
        self.assertEqual(self.source.available(), (True, ""))

    def test_unavailable_when_signed_out(self) -> None:
        """A signed-out session says to sign in instead of failing per person."""
        self.mock_client.is_authenticated.return_value = False
        ok, reason = self.source.available()
        self.assertFalse(ok)
        self.assertIn("Sign in", reason)

    def test_client_uses_the_signed_in_session(self) -> None:
        """The scan's client uses the session the search window uses."""
        session = MagicMock()
        manager = MagicMock()
        manager.get_session.return_value = session
        with patch.dict("sys.modules", {"gramps.gui.fs.manager": manager}):
            client = FamilySearchSource().client()
        self.assertIs(client.session, session)

    def test_client_follows_a_new_sign_in(self) -> None:
        """
        The source outlives a sign-in: a later scan uses the session signed
        in now, not the one the first scan found.
        """
        first, second = MagicMock(), MagicMock()
        manager = MagicMock()
        source = FamilySearchSource()
        with patch.dict("sys.modules", {"gramps.gui.fs.manager": manager}):
            manager.get_session.return_value = first
            self.assertIs(source.client().session, first)
            self.assertIs(source.client(), source.client())
            manager.get_session.return_value = second
            self.assertIs(source.client().session, second)

    def test_sign_in_error_drops_the_client(self) -> None:
        """A refused sign-in during a scan makes the next scan look again."""
        session = MagicMock()
        manager = MagicMock()
        manager.get_session.return_value = session
        source = FamilySearchSource()
        with patch.dict("sys.modules", {"gramps.gui.fs.manager": manager}):
            client = source.client()
            with patch.object(
                client,
                "search_person",
                side_effect=FamilySearchAuthenticationError("signed out"),
            ):
                with self.assertRaises(FamilySearchAuthenticationError):
                    source.lookup("ABRA-LNC")
            self.assertIsNone(source._client)

    def test_open_merge(self) -> None:
        """Check Open Merge hands the person to the launcher."""
        mock_launcher = MagicMock()
        mock_launcher.merge_familysearch_person.return_value = (True, "Merged")
        with patch.dict(
            "sys.modules",
            {"gramps.gui.gwizard.gwizardfslauncher": mock_launcher},
        ):
            m = self.source.lookup("ABRA-LNC")
            assert m is not None
            result = self.source.open_merge(None, None, PersonHandle("handle_123"), m)
            self.assertTrue(result)
            mock_launcher.merge_familysearch_person.assert_called_once()

    def test_other_first_name_is_searched_too(self) -> None:
        """Someone with another first name is searched under both."""
        self.source.min_interval = 0.0
        query = RecordQuery(
            given="Margaret",
            surnames=["Brown"],
            birth_year=1895,
            death_year=1970,
            gender="female",
            places=["Boston, Massachusetts, USA"],
        )
        if not hasattr(query, "other_givens"):
            self.skipTest("needs a GWizard File Merge with other_givens")
        query.other_givens = ["Peggy"]
        matches = self.source.search(query)
        names = [
            c.kwargs["first_name"]
            for c in self.mock_client.search_person.call_args_list
        ]
        self.assertEqual(names, ["Margaret", "Peggy"])
        self.assertEqual(len(matches), 1)


if __name__ == "__main__":
    unittest.main()
