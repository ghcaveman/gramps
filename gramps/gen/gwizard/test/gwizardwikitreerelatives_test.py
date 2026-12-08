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
Tests for WikiTree relatives: birth surnames (the API's LastNameAtBirth
field), spouses as the API returns them (an object keyed by Id), and a
merged person's wife linked to the wife already in the tree.
"""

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
from gramps.gen.db.base import DbWriteBase
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Date, Event, EventRef, EventType, Name, Person, Surname
from gramps.gen.types import PersonHandle

# -------------------------------------------------------------------------
#
# Local imports
#
# -------------------------------------------------------------------------
from .. import gwizardwikitree
from ..gwizardwikitree import WikiTreeGWizard, relative_items


def _profiles(spouses: Any) -> list[dict[str, Any]]:
    """Thomas Baker, his wife Ann (born Smith) and their son William."""
    return [
        {
            "Id": 101,
            "Name": "Baker-101",
            "FirstName": "Thomas",
            "LastNameAtBirth": "Baker",
            "LastNameCurrent": "Baker",
            "Gender": "Male",
            "BirthDate": "1753-03-10",
            "Spouses": spouses,
        },
        {
            "Id": 102,
            "Name": "Smith-102",
            "FirstName": "Ann",
            "LastNameAtBirth": "Smith",
            "LastNameCurrent": "Baker",
            "Gender": "Female",
            "BirthDate": "1751-00-00",
        },
        {
            "Id": 103,
            "Name": "Baker-103",
            "FirstName": "William",
            "LastNameAtBirth": "Baker",
            "Gender": "Male",
            "BirthDate": "1791-08-02",
            "Father": 101,
            "Mother": 102,
        },
    ]


SPOUSES_BY_ID = {"102": {"Id": 102, "Name": "Smith-102", "MarriageDate": "1777-11-18"}}


# ------------------------------------------------------------
#
# RelativeItemsTest
#
# ------------------------------------------------------------
class RelativeItemsTest(unittest.TestCase):
    """Parents, Children and Spouses in either shape."""

    def test_object_keyed_by_id(self) -> None:
        """Check relatives keyed by ID become a list with the ID filled in."""
        self.assertEqual(
            relative_items({"7": {"Name": "Doe-7"}}), [{"Name": "Doe-7", "Id": 7}]
        )

    def test_list_and_nothing(self) -> None:
        """Check a list keeps only profiles and nothing gives an empty list."""
        self.assertEqual(relative_items([{"Id": 7}, "x"]), [{"Id": 7}])
        self.assertEqual(relative_items(None), [])

    def test_requests_birth_surname_field(self) -> None:
        """Check the API is asked for LastNameAtBirth."""
        fields = gwizardwikitree._DEFAULT_FIELDS.split(",")
        self.assertIn("LastNameAtBirth", fields)
        self.assertNotIn("LastNameBirth", fields)


# ------------------------------------------------------------
#
# _WikiTreeFixture
#
# ------------------------------------------------------------
class _WikiTreeFixture(unittest.TestCase):
    """A tree with Thomas, Ann and William (no tests of its own)."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        self.handles = {}
        with DbTxn("setup", self.db) as trans:
            for given, surname, gender, year in (
                ("Thomas", "Baker", Person.MALE, 1753),
                ("Ann", "Smith", Person.FEMALE, 1751),
                ("William", "Baker", Person.MALE, 1791),
            ):
                birth = Event()
                birth.set_type(EventType(EventType.BIRTH))
                date = Date()
                date.set_yr_mon_day(year, 0, 0)
                birth.set_date_object(date)
                self.db.add_event(birth, trans)
                person = Person()
                name = Name()
                name.set_first_name(given)
                sur = Surname()
                sur.set_surname(surname)
                name.add_surname(sur)
                person.set_primary_name(name)
                person.set_gender(gender)
                ref = EventRef()
                ref.ref = birth.handle
                person.add_event_ref(ref)
                person.set_birth_ref(ref)
                self.db.add_person(person, trans)
                self.handles[given] = person.handle

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()

    def _load(self, spouses: Any) -> tuple[WikiTreeGWizard, Any]:
        """Load a profile and its relatives into a scratch database."""
        gw = WikiTreeGWizard(self.db)
        gw.run_step("connect", query="Baker-101", people_data=_profiles(spouses))
        gw.run_step("load")
        return gw, gw.context["source_db"]

    def _incoming(self, source_db: Any, given: str) -> Any:
        """Return the incoming person with this given name."""
        for person in source_db.iter_people():
            if person.get_primary_name().get_first_name() == given:
                return person
        raise AssertionError(given)


# ------------------------------------------------------------
#
# WikiTreeWifeTest
#
# ------------------------------------------------------------
class WikiTreeWifeTest(_WikiTreeFixture):
    """The wife's birth surname, and linking her to the tree's wife."""

    def test_wife_has_her_birth_surname(self) -> None:
        """Check the wife is loaded with her birth surname."""
        _gw, source_db = self._load(SPOUSES_BY_ID)
        ann = self._incoming(source_db, "Ann")
        self.assertEqual(ann.get_primary_name().get_surname(), "Smith")
        married = [n.get_surname() for n in ann.get_alternate_names()]
        self.assertIn("Baker", married)

    def test_spouses_keyed_by_id_make_a_family(self) -> None:
        """Check spouses keyed by ID make a family."""
        _gw, source_db = self._load(SPOUSES_BY_ID)
        thomas = self._incoming(source_db, "Thomas")
        (family_handle,) = thomas.get_family_handle_list()
        family = source_db.get_family_from_handle(family_handle)
        self.assertEqual(
            family.get_mother_handle(), self._incoming(source_db, "Ann").handle
        )

    def test_merge_links_the_trees_wife(self) -> None:
        """Check the merge links the wife already in the tree."""
        gw, source_db = self._load(SPOUSES_BY_ID)
        self.assertTrue(
            gw.run_step(
                "apply",
                source_person_handle=self._incoming(source_db, "Thomas").handle,
                target_person_handle=self.handles["Thomas"],
                resolutions={"link_families": "source"},
            )
        )
        thomas = self.db.get_person_from_handle(self.handles["Thomas"])
        (family_handle,) = thomas.get_family_handle_list()
        family = self.db.get_family_from_handle(family_handle)
        self.assertEqual(family.get_mother_handle(), self.handles["Ann"])
        self.assertEqual(
            [ref.ref for ref in family.get_child_ref_list()], [self.handles["William"]]
        )


# ------------------------------------------------------------
#
# WikiTreeAddedRelativesTest
#
# ------------------------------------------------------------
class WikiTreeAddedRelativesTest(_WikiTreeFixture):
    """Relatives the tree lacks, added as new people, with their photos."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        _WikiTreeFixture.setUp(self)
        # A tree with Thomas only.
        with DbTxn("trim", self.db) as trans:
            for given in ("Ann", "William"):
                self.db.remove_person(self.handles.pop(given), trans)

    def test_wife_and_son_are_added_and_their_photos_fetched(self) -> None:
        """Check added relatives have their photos fetched."""
        gw, source_db = self._load(SPOUSES_BY_ID)
        gw.context["download_media"] = True
        fetched: list[str] = []

        def fake_download(handle: PersonHandle) -> dict[str, Any]:
            """Record the person whose photos would be downloaded."""
            fetched.append(handle)
            return {"downloaded": 1, "failed": [], "no_base_path": 0}

        gw.download_person_media = fake_download  # type: ignore[method-assign, assignment]
        self.assertTrue(
            gw.run_step(
                "apply",
                source_person_handle=self._incoming(source_db, "Thomas").handle,
                target_person_handle=self.handles["Thomas"],
                resolutions={"link_families": "source"},
                add_missing_relatives=True,
            )
        )
        self.assertEqual(self.db.get_number_of_people(), 3)
        thomas = self.db.get_person_from_handle(self.handles["Thomas"])
        (family_handle,) = thomas.get_family_handle_list()
        family = self.db.get_family_from_handle(family_handle)
        ann = self.db.get_person_from_handle(family.get_mother_handle())
        self.assertEqual(ann.get_primary_name().get_surname(), "Smith")
        self.assertEqual(len(family.get_child_ref_list()), 1)
        added = gw.context["added_relatives"]
        self.assertEqual(len(added), 2)
        self.assertEqual(fetched, [self.handles["Thomas"]] + added)
        self.assertEqual(gw.context["media_download"]["downloaded"], 3)


# ------------------------------------------------------------
#
# _FakeClient
#
# ------------------------------------------------------------
class _FakeClient:
    """Stands in for WikiTreeInterface: answers from a dict of profiles."""

    def __init__(self, people: dict[str, dict[str, Any]]) -> None:
        """Keep the profiles to serve and record the calls made."""
        self.people = people
        self.calls: list[list[str]] = []
        self.person_calls: list[str] = []

    def get_person(self, key: str, **_kwargs: Any) -> dict[str, Any] | None:
        """Return the profile with this WikiTree ID or numeric ID."""
        self.person_calls.append(key)
        for data in self.people.values():
            if data["Name"] == key or str(data["Id"]) == key:
                return data
        return None

    def get_people(self, keys: Any, **_kwargs: Any) -> dict[str, dict[str, Any]]:
        """Return the profiles for these keys, keyed by numeric ID."""
        keys = list(keys) if isinstance(keys, list) else [keys]
        self.calls.append(keys)
        return {
            str(data["Id"]): data
            for data in self.people.values()
            if data["Name"] in keys or str(data["Id"]) in keys
        }


# ------------------------------------------------------------
#
# ParentsMarriageTest
#
# ------------------------------------------------------------
class ParentsMarriageTest(unittest.TestCase):
    """The marriage of the person's parents comes in with them."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()

    @staticmethod
    def _parent(
        pid: int, name: str, first: str, last: str, gender: str
    ) -> dict[str, Any]:
        """Return a parent profile with a spouse list."""
        return {
            "Id": pid,
            "Name": name,
            "FirstName": first,
            "LastNameAtBirth": last,
            "Gender": gender,
            "BirthDate": "1728-00-00" if gender == "Male" else "1730-00-00",
        }

    def _thomas(self) -> dict[str, Any]:
        """Return the profile of the child whose parents are fetched."""
        return {
            "Id": 1,
            "Name": "Baker-1",
            "FirstName": "Thomas",
            "LastNameAtBirth": "Baker",
            "Gender": "Male",
            "BirthDate": "1753-03-10",
            "Father": 2,
            "Mother": 3,
            "Parents": {
                "2": self._parent(2, "Baker-2", "Joseph", "Baker", "Male"),
                "3": self._parent(3, "Hale-3", "Ruth", "Hale", "Female"),
            },
        }

    def _full_parents(self) -> dict[str, dict[str, Any]]:
        """The parents' own profiles, with their spouse lists."""
        marriage = {
            "marriage_date": "1750-06-01",
            "marriage_location": "Bucks, Pennsylvania",
        }
        joseph = dict(self._parent(2, "Baker-2", "Joseph", "Baker", "Male"))
        joseph["Spouses"] = {
            "3": dict(self._parent(3, "Hale-3", "Ruth", "Hale", "Female"), **marriage),
            # A second wife who is not one of Thomas's parents.
            "9": dict(
                self._parent(9, "Cole-9", "Mary", "Cole", "Female"),
                marriage_date="1760",
            ),
        }
        ruth = dict(self._parent(3, "Hale-3", "Ruth", "Hale", "Female"))
        ruth["Spouses"] = {
            "2": dict(self._parent(2, "Baker-2", "Joseph", "Baker", "Male"), **marriage)
        }
        return {"2": joseph, "3": ruth}

    def _load(self, client: _FakeClient, thomas: dict[str, Any]) -> Any:
        """Load a profile and its relatives into a scratch database."""
        gw = WikiTreeGWizard(self.db)
        gw.run_step(
            "connect",
            query="Baker-1",
            people_data=[thomas],
            include_relatives=True,
            client=client,
        )
        gw.run_step("load")
        self.addCleanup(gw.context["source_db"].close)
        return gw.context["source_db"]

    def _parents_family(self, source_db: Any) -> Any:
        """Return the family of the child's parents."""
        (thomas,) = [
            p
            for p in source_db.iter_people()
            if p.get_primary_name().first_name == "Thomas"
        ]
        (handle,) = thomas.get_parent_family_handle_list()
        return source_db.get_family_from_handle(handle)

    def _marriages(self, source_db: Any, family: Any) -> list[Any]:
        """Return the marriage events of a family."""
        events = [
            source_db.get_event_from_handle(r.ref) for r in family.get_event_ref_list()
        ]
        return [e for e in events if e.get_type() == EventType.MARRIAGE]

    def test_parents_marriage_is_fetched(self) -> None:
        """Check the parents' marriage is fetched."""
        client = _FakeClient(self._full_parents())
        source_db = self._load(client, self._thomas())
        family = self._parents_family(source_db)
        (marriage,) = self._marriages(source_db, family)
        self.assertEqual(marriage.get_date_object().get_year(), 1750)
        self.assertEqual(marriage.get_date_object().get_month(), 6)
        place = source_db.get_place_from_handle(marriage.get_place_handle())
        self.assertIn("Bucks", place.get_name().get_value())
        # The father's profile lists the mother: one request is enough, and
        # his other wife does not come in.
        self.assertEqual(client.person_calls, ["Baker-2"])
        names = sorted(p.get_primary_name().first_name for p in source_db.iter_people())
        self.assertEqual(names, ["Joseph", "Ruth", "Thomas"])
        self.assertEqual(source_db.get_number_of_families(), 1)

    def test_no_marriage_recorded_adds_none(self) -> None:
        """Check no marriage event is added when none is recorded."""
        parents = self._full_parents()
        for data in parents.values():
            for spouse in data["Spouses"].values():
                spouse.pop("marriage_date", None)
                spouse.pop("marriage_location", None)
        client = _FakeClient(parents)
        source_db = self._load(client, self._thomas())
        self.assertEqual(
            self._marriages(source_db, self._parents_family(source_db)), []
        )
        self.assertEqual(client.person_calls, ["Baker-2"])

    def test_parents_with_empty_spouse_lists_are_fetched(self) -> None:
        """Parents that arrive with empty spouse lists still get their marriage."""
        thomas = self._thomas()
        for data in thomas["Parents"].values():
            data["Spouses"] = []
        client = _FakeClient(self._full_parents())
        source_db = self._load(client, thomas)
        self.assertEqual(client.person_calls, ["Baker-2"])
        family = self._parents_family(source_db)
        self.assertEqual(len(self._marriages(source_db, family)), 1)

    def test_the_mother_is_asked_when_the_father_lists_no_spouse(self) -> None:
        """Check the mother is fetched when the father lists no spouse."""
        parents = self._full_parents()
        parents["2"]["Spouses"] = {}
        client = _FakeClient(parents)
        source_db = self._load(client, self._thomas())
        self.assertEqual(client.person_calls, ["Baker-2", "Hale-3"])
        family = self._parents_family(source_db)
        self.assertEqual(len(self._marriages(source_db, family)), 1)

    def test_parents_with_spouse_lists_are_not_fetched_again(self) -> None:
        """Check parents that list their spouses are not fetched again."""
        thomas = self._thomas()
        for pid, data in self._full_parents().items():
            thomas["Parents"][pid]["Spouses"] = data["Spouses"]
        client = _FakeClient(self._full_parents())
        source_db = self._load(client, thomas)
        # The parents are not fetched again for their spouse lists.
        self.assertEqual(client.person_calls, [])
        self.assertEqual(
            len(self._marriages(source_db, self._parents_family(source_db))), 1
        )


if __name__ == "__main__":
    unittest.main()
