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
Unit tests for FamilySearch GWizard engine and provenance.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import copy
import os
import shutil
import tempfile
import types
import unittest
from typing import Any
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Test environment setup
#
# -------------------------------------------------------------------------
ROOT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)


def _ensure_test_resources() -> str:
    """Return a Gramps resource folder for the tests, making one if needed."""
    resource_path = os.environ.get("GRAMPS_RESOURCES")
    if resource_path and os.path.exists(
        os.path.join(resource_path, "gramps", "authors.xml")
    ):
        return resource_path

    build_share = os.path.join(ROOT_DIR, "build", "share")
    if os.path.exists(os.path.join(build_share, "gramps", "authors.xml")):
        return build_share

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
    return resource_path


os.environ["GRAMPS_RESOURCES"] = _ensure_test_resources()
os.environ["HOME"] = os.environ.get("HOME") or tempfile.mkdtemp(prefix="gramps-home-")

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.fs import utils as fs_utilities
from gramps.gen.fs.fs_import import deserializer as deserialize
from gramps.gen.fs.tree import Tree
from gramps.gen.gwizard.gwizardfamilysearch import (
    FamilySearchAuthenticationError,
    FamilySearchGWizard,
    FamilySearchInterface,
    FamilySearchNoAccessError,
    FamilySearchRateLimitError,
    extract_familysearch_id,
    get_familysearch_id,
    is_familysearch_id,
    linked_people,
)
from gramps.gen.gwizard.gwizardfsprovenance import (
    ensure_provenance,
    normalize_fs_id,
    profile_url,
)
from gramps.gen.lib import Attribute, Name, Person


# ------------------------------------------------------------
#
# TestFamilySearchUtilities
#
# ------------------------------------------------------------
class TestFamilySearchUtilities(unittest.TestCase):
    """
    Tests for identifier extraction, validation, and URLs.
    """

    def test_is_familysearch_id(self) -> None:
        """Check which strings are FamilySearch person IDs."""
        self.assertTrue(is_familysearch_id("ABRA-LNC"))
        self.assertTrue(is_familysearch_id("KWCR-123"))
        self.assertTrue(is_familysearch_id("kwcr-1234"))
        self.assertFalse(is_familysearch_id(""))
        self.assertFalse(is_familysearch_id(None))
        self.assertFalse(is_familysearch_id("John Doe"))
        self.assertFalse(is_familysearch_id("12345"))

    def test_extract_familysearch_id(self) -> None:
        """Check an ID is found in plain text and in profile URLs."""
        self.assertEqual(extract_familysearch_id("ABRA-LNC"), "ABRA-LNC")
        self.assertEqual(extract_familysearch_id("id: kwcr-1234"), "KWCR-1234")
        url = "https://www.familysearch.org/tree/person/details/L123-ABC"
        self.assertEqual(extract_familysearch_id(url), "L123-ABC")
        platform_url = "https://api.familysearch.org/platform/tree/persons/M987-654"
        self.assertEqual(extract_familysearch_id(platform_url), "M987-654")
        self.assertEqual(extract_familysearch_id("no id here"), "")

    def test_get_familysearch_id_from_person(self) -> None:
        """Check a person's FamilySearch ID is read from its attribute."""
        p = Person()
        self.assertEqual(get_familysearch_id(p), "")

        attr = Attribute()
        attr.set_type("_FSFTID")
        attr.set_value("ABRA-LNC")
        p.add_attribute(attr)
        self.assertEqual(get_familysearch_id(p), "ABRA-LNC")

    def test_normalize_fs_id_and_url(self) -> None:
        """Check IDs are normalized and turned into profile URLs."""
        self.assertEqual(normalize_fs_id("abra-lnc"), "ABRA-LNC")
        self.assertEqual(
            profile_url("abra-lnc"),
            "https://www.familysearch.org/tree/person/details/ABRA-LNC",
        )
        with self.assertRaises(ValueError):
            normalize_fs_id("invalid-format")

    def test_session_sees_a_later_sign_in(self) -> None:
        """
        The client finds the session signed in after this module was
        imported (it used to keep the None it imported and so 401'd).
        """
        from gramps.gen.fs import session as fs_session

        signed_in = MagicMock()
        saved = fs_session.GLOBAL_SESSION
        fs_session.GLOBAL_SESSION = signed_in
        try:
            self.assertIs(FamilySearchInterface().session, signed_in)
        finally:
            fs_session.GLOBAL_SESSION = saved


# ------------------------------------------------------------
#
# TestFamilySearchProvenance
#
# ------------------------------------------------------------
class TestFamilySearchProvenance(unittest.TestCase):
    """
    Tests for FamilySearch repository, source, and citation provenance.
    """

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()

    def test_ensure_provenance_creates_and_links(self) -> None:
        """Check provenance is created once and linked to the person."""
        p = Person()
        name = Name()
        name.set_first_name("Thomas")
        name.get_primary_surname().set_surname("Lincoln")
        p.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            self.db.add_person(p, trans)
            res = ensure_provenance(self.db, trans, p, "KWCR-987")

        self.assertTrue(res.changed)
        self.assertEqual(get_familysearch_id(p), "KWCR-987")
        self.assertEqual(len(p.get_url_list()), 1)
        self.assertEqual(
            p.get_url_list()[0].get_path(),
            "https://www.familysearch.org/tree/person/details/KWCR-987",
        )
        self.assertEqual(len(p.get_citation_list()), 1)

        # Idempotence: running again should not duplicate anything
        with DbTxn("Ensure again", self.db) as trans:
            res2 = ensure_provenance(self.db, trans, p, "KWCR-987")

        self.assertFalse(res2.changed)
        self.assertEqual(len(p.get_citation_list()), 1)
        self.assertEqual(len(p.get_url_list()), 1)


# ------------------------------------------------------------
#
# FakeTreeSession
#
# ------------------------------------------------------------
class FakeTreeSession:
    """Answers FamilySearch requests from canned data, by address."""

    fs_url = "https://www.familysearch.org"

    def __init__(self, answers: dict[str, Any]) -> None:
        """
        Remember the answers: a dict is sent as JSON with status 200, a
        number as that status with no content.
        """
        self.answers = answers
        self.asked: list[str] = []

    def get_url(self, url: str, headers: Any = None, params: Any = None) -> Any:
        """Return the canned answer for an address (204 when there is none)."""
        self.asked.append(url)
        answer = self.answers.get(url, 204)
        response = MagicMock()
        response.headers = {}
        response.status_code = answer if isinstance(answer, int) else 200
        response.json.side_effect = lambda: (
            {} if isinstance(answer, int) else copy.deepcopy(answer)
        )
        return response


def john_smith_answers(fsid: str = "TEST-111") -> dict[str, Any]:
    """Return the FamilySearch answers for a person with a note and a source."""
    person = f"/platform/tree/persons/{fsid}"
    return {
        person: {
            "persons": [
                {
                    "id": fsid,
                    "gender": {"type": "http://gedcomx.org/Male"},
                    "names": [
                        {
                            "id": fsid + "-name",
                            "preferred": True,
                            "nameForms": [
                                {
                                    "fullText": "John Smith",
                                    "parts": [
                                        {
                                            "type": "http://gedcomx.org/Given",
                                            "value": "John",
                                        },
                                        {
                                            "type": "http://gedcomx.org/Surname",
                                            "value": "Smith",
                                        },
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        },
        person
        + "/notes": {
            "persons": [
                {
                    "id": fsid,
                    "notes": [
                        {
                            "id": fsid + "-note",
                            "subject": "Trade",
                            "text": "He was a cooper.",
                        }
                    ],
                }
            ]
        },
        person
        + "/sources": {
            "persons": [
                {
                    "id": fsid,
                    "sources": [
                        {
                            "id": fsid + "-ref",
                            "description": "#" + fsid + "-src",
                            "descriptionId": fsid + "-src",
                        }
                    ],
                }
            ],
            "sourceDescriptions": [
                {
                    "id": fsid + "-src",
                    "titles": [{"value": "John Smith, Example Census, 1850"}],
                    "citations": [{"value": "Example Census, 1850, page 4"}],
                    "about": "https://familysearch.org/ark:/61903/1:1:TEST-REC",
                }
            ],
        },
    }


# ------------------------------------------------------------
#
# TestFamilySearchDetails
#
# ------------------------------------------------------------
class TestFamilySearchDetails(unittest.TestCase):
    """
    Test loading a profile's notes and sources, and linking its ID.
    """

    def setUp(self) -> None:
        """Set up an in-memory Gramps database holding John Smith."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.target = Person()
        name = Name()
        name.set_first_name("John")
        name.get_primary_surname().set_surname("Smith")
        self.target.set_primary_name(name)
        with DbTxn("Add target", self.db) as trans:
            self.db.add_person(self.target, trans)

    def tearDown(self) -> None:
        """Close the database and forget the index of linked people."""
        self.db.close()
        fs_utilities.FS_INDEX_PEOPLE.clear()

    def _load(self, session: Any, fsid: str = "TEST-111", **options: Any) -> Any:
        """Return a wizard with this profile loaded, and its staged person."""
        wizard = FamilySearchGWizard(self.db)
        wizard._connect(query=fsid, session=session, **options)
        wizard._load()
        for handle in wizard.source_db.get_person_handles():
            person = wizard.source_db.get_person_from_handle(handle)
            if get_familysearch_id(person) == fsid:
                return wizard, person
        self.fail("Profile not loaded")

    @staticmethod
    def _source_ids(db: Any, person: Person) -> list[str]:
        """Return the FamilySearch source IDs a person's citations hold."""
        found = [
            fs_utilities.get_fsftid(db.get_citation_from_handle(handle))
            for handle in person.get_citation_list()
        ]
        return [value for value in found if value]

    def _merge(
        self, wizard: Any, person: Person, resolutions: dict[str, str]
    ) -> Person:
        """Merge the staged person into John Smith and return him."""
        self.assertTrue(
            wizard._apply(
                source_person_handle=person.handle,
                target_person_handle=self.target.handle,
                resolutions=resolutions,
            )
        )
        return self.db.get_person_from_handle(self.target.handle)

    def test_notes_and_sources_are_loaded(self) -> None:
        """Check a profile is staged with its note and its source."""
        messages: list[str] = []
        wizard, person = self._load(
            FakeTreeSession(john_smith_answers()), progress=messages.append
        )
        self.assertEqual(self._source_ids(wizard.source_db, person), ["TEST-111-src"])
        notes = [
            wizard.source_db.get_note_from_handle(handle).get()
            for handle in person.get_note_list()
        ]
        self.assertEqual(len(notes), 1)
        self.assertIn("He was a cooper.", notes[0])
        self.assertEqual(wizard.context["load_failures"], 0)
        self.assertTrue(messages)

    def test_loading_again_does_not_double_details(self) -> None:
        """Check a second look at a profile lists each detail once."""
        session = FakeTreeSession(john_smith_answers())
        self._load(session)
        wizard, person = self._load(session)
        self.assertEqual(len(self._source_ids(wizard.source_db, person)), 1)
        self.assertEqual(len(person.get_note_list()), 1)

    def test_details_can_be_left_out(self) -> None:
        """Check notes and sources are not asked for when not wanted."""
        session = FakeTreeSession(john_smith_answers("TEST-222"))
        self._load(session, "TEST-222", include_notes=False, include_sources=False)
        self.assertEqual(session.asked, ["/platform/tree/persons/TEST-222"])

    def test_sources_reach_the_tree_once(self) -> None:
        """Check merged sources are cited, and not again by a second merge."""
        for _time in range(2):
            wizard, person = self._load(FakeTreeSession(john_smith_answers()))
            merged = self._merge(wizard, person, {"person_sources": "source"})
            self.assertEqual(self._source_ids(self.db, merged), ["TEST-111-src"])
        # The record, and the profile itself.
        self.assertEqual(self.db.get_number_of_citations(), 2)

    def test_failed_request_is_counted(self) -> None:
        """Check a failed request is counted and the rest still loaded."""
        answers = john_smith_answers("TEST-333")
        answers["/platform/tree/persons/TEST-333/notes"] = 500
        wizard, person = self._load(FakeTreeSession(answers), "TEST-333")
        self.assertEqual(wizard.context["load_failures"], 1)
        self.assertEqual(self._source_ids(wizard.source_db, person), ["TEST-333-src"])

    def test_throttled_stops_asking(self) -> None:
        """Check no more details are asked for after too many requests."""
        answers = john_smith_answers("TEST-444")
        answers["/platform/tree/persons/TEST-444/notes"] = 429
        session = FakeTreeSession(answers)
        wizard, _person = self._load(session, "TEST-444")
        self.assertEqual(wizard.context["load_failures"], 2)
        self.assertNotIn("/platform/tree/persons/TEST-444/sources", session.asked)

    def _link_target(self, fsid: str) -> None:
        """Link John Smith to this FamilySearch ID."""
        fs_utilities.link_gramps_fs_id(self.db, self.target, fsid)

    def test_linked_people(self) -> None:
        """Check people are found by ID, both when two share one."""
        self.assertEqual(linked_people(self.db), {})
        self._link_target("TEST-999")
        double = Person()
        with DbTxn("Add double", self.db) as trans:
            self.db.add_person(double, trans)
        fs_utilities.link_gramps_fs_id(self.db, double, "TEST-999")
        self.assertEqual(
            {fsid: set(found) for fsid, found in linked_people(self.db).items()},
            {"TEST-999": {self.target.handle, double.handle}},
        )

    def test_other_id_is_kept(self) -> None:
        """Check a person linked elsewhere keeps the ID and gains no link."""
        self._link_target("TEST-999")
        wizard, person = self._load(FakeTreeSession(john_smith_answers()))
        merged = self._merge(wizard, person, {})
        self.assertEqual(get_familysearch_id(merged), "TEST-999")
        self.assertEqual(merged.get_url_list(), [])
        pages = [
            self.db.get_citation_from_handle(handle).get_page()
            for handle in merged.get_citation_list()
        ]
        self.assertEqual(pages, ["TEST-111"])

    def test_other_id_is_changed_when_asked(self) -> None:
        """Check the ID is changed, in one attribute, when the user says so."""
        self._link_target("TEST-999")
        wizard, person = self._load(FakeTreeSession(john_smith_answers()))
        wizard.context["replace_fs_id"] = True
        merged = self._merge(wizard, person, {})
        values = [
            attribute.get_value()
            for attribute in merged.get_attribute_list()
            if str(attribute.get_type()) == "_FSFTID"
        ]
        self.assertEqual(values, ["TEST-111"])
        self.assertEqual(len(merged.get_url_list()), 1)
        self.assertNotIn("TEST-999", fs_utilities.FS_INDEX_PEOPLE)
        self.assertEqual(fs_utilities.FS_INDEX_PEOPLE["TEST-111"], self.target.handle)


# ------------------------------------------------------------
#
# TestFamilySearchGWizardFlow
#
# ------------------------------------------------------------
class TestFamilySearchGWizardFlow(unittest.TestCase):
    """
    Tests for FamilySearchGWizard connect, load, match, and apply.
    """

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()

    def _create_mock_tree(
        self, fsid: str = "ABRA-LNC", name_str: str = "Abraham Lincoln"
    ) -> Tree:
        """Return a FamilySearch tree holding one person with this ID and name."""
        tree = Tree()
        # Plain values stand in for the deserializer's own types.
        fs_p: Any = deserialize.Person()
        fs_p.id = fsid

        name: Any = deserialize.Name()
        name_form: Any = deserialize.NameForm()
        parts = name_str.split(" ", 1)
        p1 = deserialize.NamePart()
        p1.type = "http://gedcomx.org/Given"
        p1.value = parts[0]
        p2 = deserialize.NamePart()
        p2.type = "http://gedcomx.org/Surname"
        p2.value = parts[1] if len(parts) > 1 else ""
        name_form.parts = [p1, p2]
        name.nameForms = [name_form]
        name.preferred = True
        fs_p.names = [name]

        gender = deserialize.Gender()
        gender.type = "http://gedcomx.org/Male"
        fs_p.gender = gender

        # Add birth fact
        fact = deserialize.Fact()
        fact.type = "http://gedcomx.org/Birth"
        date_obj: Any = deserialize.Date()
        date_obj.original = "12 February 1809"
        formal = types.SimpleNamespace()
        formal.start_date = types.SimpleNamespace(year=1809, month=2, day=12)
        formal.end_date = None
        formal.approximate = False
        formal.is_range = False
        date_obj.formal = formal
        fact.date = date_obj
        place_obj = deserialize.PlaceReference()
        place_obj.original = "Hodgenville, Kentucky"
        fact.place = place_obj
        fs_p.facts = [fact]

        deserialize.Person.index[fsid] = fs_p
        tree._persons[fsid] = fs_p
        return tree

    def test_connect_validation(self) -> None:
        """Check connecting needs a query."""
        wizard = FamilySearchGWizard(self.db)
        self.assertFalse(wizard._connect(query=""))
        self.assertTrue(wizard._connect(query="ABRA-LNC"))
        self.assertEqual(wizard.context["fsid"], "ABRA-LNC")

    def test_load_and_match_flow(self) -> None:
        """Check a loaded profile is matched to the target person."""
        fsid = "ABRA-LNC"
        mock_tree = self._create_mock_tree(fsid, "Abraham Lincoln")

        # Create target person in self.db
        target_p = Person()
        t_name = Name()
        t_name.set_first_name("Abraham")
        t_name.get_primary_surname().set_surname("Lincoln")
        target_p.set_primary_name(t_name)
        with DbTxn("Add target", self.db) as trans:
            self.db.add_person(target_p, trans)

        wizard = FamilySearchGWizard(self.db)
        self.assertTrue(wizard._connect(query=fsid, tree_data=mock_tree))

        loaded = wizard._load()
        self.assertEqual(len(loaded), 1)
        staged_person = loaded[0]
        self.assertEqual(get_familysearch_id(staged_person), fsid)

        # Match against self.db
        matches = wizard._match(source_person_handle=staged_person.handle)
        self.assertTrue(len(matches) > 0)
        top_match = matches[0]
        self.assertEqual(top_match["handle"], target_p.handle)

    def test_compare_and_apply_merge(self) -> None:
        """Check comparing and merging fills in the target person."""
        fsid = "ABRA-LNC"
        mock_tree = self._create_mock_tree(fsid, "Abraham Lincoln")

        # Create target person in self.db with no birth event and no FSID
        target_p = Person()
        t_name = Name()
        t_name.set_first_name("Abraham")
        t_name.get_primary_surname().set_surname("Lincoln")
        target_p.set_primary_name(t_name)
        with DbTxn("Add target", self.db) as trans:
            self.db.add_person(target_p, trans)

        wizard = FamilySearchGWizard(self.db)
        wizard._connect(query=fsid, tree_data=mock_tree)
        wizard._load()

        staged_handle = wizard.source_db.get_person_handles()[0]

        # Apply merge resolutions
        resolutions = {
            "birth_event": "source",
            "fsid": "source",
        }
        success = wizard._apply(
            source_person_handle=staged_handle,
            target_person_handle=target_p.handle,
            resolutions=resolutions,
        )
        self.assertTrue(success)

        # Refresh target person and verify birth event and FSID
        updated_p = self.db.get_person_from_handle(target_p.handle)
        self.assertEqual(get_familysearch_id(updated_p), fsid)
        self.assertIsNotNone(updated_p.get_birth_ref())

        birth_evt = self.db.get_event_from_handle(
            updated_p.get_birth_ref().get_reference_handle()
        )
        self.assertEqual(birth_evt.get_date_object().get_year(), 1809)

    def test_apply_add_new_person(self) -> None:
        """Check an unmatched profile is added as a new person."""
        fsid = "ABRA-LNC"
        mock_tree = self._create_mock_tree(fsid, "Abraham Lincoln")

        wizard = FamilySearchGWizard(self.db)
        wizard._connect(query=fsid, tree_data=mock_tree)
        wizard._load()

        staged_handle = wizard.source_db.get_person_handles()[0]

        # Add as new person (target_person_handle=None)
        success = wizard._apply(
            source_person_handle=staged_handle,
            target_person_handle=None,
            resolutions={},
        )
        self.assertTrue(success)

        # Check self.db has one person with FSID and citation
        handles = self.db.get_person_handles()
        self.assertEqual(len(handles), 1)
        new_p = self.db.get_person_from_handle(handles[0])
        self.assertEqual(get_familysearch_id(new_p), fsid)
        self.assertEqual(len(new_p.get_citation_list()), 1)

    def test_interface_search_person(self) -> None:
        """Check a name search returns the found people."""
        mock_session = MagicMock()
        mock_session.get_url.return_value = {
            "entries": [
                {
                    "content": {
                        "gedcomx": {
                            "persons": [
                                {
                                    "id": "ABRA-LNC",
                                    "display": {
                                        "name": "Abraham Lincoln",
                                        "lifespan": "1809-1865",
                                        "gender": "Male",
                                        "birthDate": "12 February 1809",
                                        "birthPlace": "Hodgenville, Kentucky",
                                        "deathDate": "15 April 1865",
                                        "deathPlace": "Springfield, Illinois",
                                    },
                                }
                            ]
                        }
                    }
                }
            ]
        }
        client = FamilySearchInterface(session=mock_session)
        results = client.search_person(query="Abraham Lincoln")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["fsid"], "ABRA-LNC")
        self.assertEqual(results[0]["name"], "Abraham Lincoln")
        self.assertEqual(results[0]["life"], "1809-1865")
        self.assertEqual(results[0]["gender"], "Male")
        self.assertEqual(results[0]["birth_date"], "12 February 1809")
        self.assertEqual(results[0]["birth_place"], "Hodgenville, Kentucky")
        self.assertEqual(results[0]["death_date"], "15 April 1865")
        self.assertEqual(results[0]["death_place"], "Springfield, Illinois")

    def test_search_result_has_familysearch_name_parts(self) -> None:
        """Check a result holds the preferred name as FamilySearch divides it."""

        def name(given: str, surname: str, preferred: bool) -> dict[str, Any]:
            """Return a name as FamilySearch sends it."""
            parts = [("Given", given), ("Surname", surname), ("Suffix", "Jr.")]
            return {
                "preferred": preferred,
                "nameForms": [
                    {
                        "parts": [
                            {"type": "http://gedcomx.org/" + kind, "value": value}
                            for kind, value in parts
                        ]
                    }
                ],
            }

        person = {
            "id": "TEST-111",
            "display": {"name": "Juan García López Jr."},
            "names": [
                name("John", "Garcia", False),
                name("Juan", "García López", True),
            ],
        }
        session = MagicMock()
        session.get_url.return_value = {
            "entries": [
                {"id": "TEST-111", "content": {"gedcomx": {"persons": [person]}}}
            ]
        }
        results = FamilySearchInterface(session=session).search_person(
            last_name="García"
        )
        self.assertEqual(results[0]["given"], "Juan")
        self.assertEqual(results[0]["surname"], "García López")

    def test_search_with_relatives(self) -> None:
        """Check relatives are searched on, and read from the results."""

        def person(fsid: str, name: str, gender: str) -> dict[str, Any]:
            """Return a person as FamilySearch lists one in a result."""
            return {"id": fsid, "display": {"name": name, "gender": gender}}

        def link(kind: str, first: str, second: str) -> dict[str, Any]:
            """Return a relationship between two of them."""
            return {
                "type": "http://gedcomx.org/" + kind,
                "person1": {"resource": "#" + first, "resourceId": first},
                "person2": {"resource": "#" + second},
            }

        gedcomx = {
            # The person found is not always listed first.
            "persons": [
                person("TEST-MOM", "Mary Brown", "Female"),
                person("TEST-111", "John Smith", "Male"),
                person("TEST-DAD", "Peter Smith", "Male"),
                person("TEST-WIF", "Ann Jones", "Female"),
                person("TEST-SON", "James Smith", "Male"),
            ],
            "relationships": [
                link("ParentChild", "TEST-MOM", "TEST-111"),
                link("ParentChild", "TEST-DAD", "TEST-111"),
                link("Couple", "TEST-111", "TEST-WIF"),
                link("ParentChild", "TEST-111", "TEST-SON"),
            ],
        }
        session = MagicMock()
        session.get_url.return_value = {
            "entries": [{"id": "TEST-111", "content": {"gedcomx": gedcomx}}]
        }
        results = FamilySearchInterface(session=session).search_person(
            last_name="Smith",
            relatives={"father_given": "Peter", "spouse_surname": "Jones"},
        )
        params = session.get_url.call_args.kwargs["params"]
        self.assertEqual(params["q.fatherGivenName"], "Peter")
        self.assertEqual(params["q.spouseSurname"], "Jones")
        self.assertNotIn("q.motherGivenName", params)
        found = results[0]
        self.assertEqual((found["fsid"], found["name"]), ("TEST-111", "John Smith"))
        self.assertEqual(
            [parent["name"] for parent in found["parents"]],
            ["Peter Smith", "Mary Brown"],
        )
        self.assertEqual([wife["name"] for wife in found["spouses"]], ["Ann Jones"])

    def test_interface_search_person_by_id(self) -> None:
        """Check a search by ID returns that person."""
        mock_session = MagicMock()
        mock_session.get_url.return_value = {
            "persons": [
                {
                    "id": "ABRA-LNC",
                    "display": {
                        "name": "Abraham Lincoln",
                        "birthDate": "12 February 1809",
                        "birthPlace": "Hodgenville, Kentucky",
                        "deathDate": "15 April 1865",
                        "deathPlace": "Springfield, Illinois",
                    },
                }
            ]
        }
        client = FamilySearchInterface(session=mock_session)

        results = client.search_person(query="ABRA-LNC")

        mock_session.get_url.assert_called_once_with("/platform/tree/persons/ABRA-LNC")
        self.assertEqual(
            results,
            [
                {
                    "fsid": "ABRA-LNC",
                    "name": "Abraham Lincoln",
                    "life": "12 February 1809 - 15 April 1865",
                    "gender": "",
                    "birth_date": "12 February 1809",
                    "birth_place": "Hodgenville, Kentucky",
                    "death_date": "15 April 1865",
                    "death_place": "Springfield, Illinois",
                }
            ],
        )

    def test_interface_search_person_with_vital_filters(self) -> None:
        """Check birth and death terms are sent with the search."""
        mock_session = MagicMock()
        mock_session.get_url.return_value = {"entries": []}
        client = FamilySearchInterface(session=mock_session)

        results = client.search_person(
            first_name="Mary Jane",
            last_name="Smith",
            birth_date="1900",
            birth_place="Springfield, Illinois",
            death_date="1980",
            death_place="Boston",
            gender="Female",
        )

        self.assertEqual(results, [])
        mock_session.get_url.assert_called_once_with(
            "/platform/tree/search",
            headers={"Accept": "application/x-gedcomx-atom+json"},
            params={
                "q.givenName": "Mary Jane",
                "q.surname": "Smith",
                "q.sex": "Female",
                "q.birthLikeDate": "+1900",
                "q.birthLikePlace": "Springfield, Illinois",
                "q.deathLikeDate": "+1980",
                "q.deathLikePlace": "Boston",
                "count": "25",
            },
        )

    def test_interface_search_person_by_surname(self) -> None:
        """Check a surname-only search is sent."""
        mock_session = MagicMock()
        mock_session.get_url.return_value = {"entries": []}
        client = FamilySearchInterface(session=mock_session)

        self.assertEqual(client.search_person(last_name="Schmidt"), [])

        mock_session.get_url.assert_called_once_with(
            "/platform/tree/search",
            headers={"Accept": "application/x-gedcomx-atom+json"},
            params={"q.surname": "Schmidt", "count": "25"},
        )

    def test_interface_search_person_free_text_splits_name(self) -> None:
        """Check free text is split into given name and surname."""
        mock_session = MagicMock()
        mock_session.get_url.return_value = {"entries": []}
        client = FamilySearchInterface(session=mock_session)

        client.search_person(query="John Henry Smith")

        mock_session.get_url.assert_called_once_with(
            "/platform/tree/search",
            headers={"Accept": "application/x-gedcomx-atom+json"},
            params={
                "q.givenName": "John Henry",
                "q.surname": "Smith",
                "count": "25",
            },
        )

    def test_interface_search_person_reports_error_detail(self) -> None:
        """Check FamilySearch's error message is reported."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {
            "errors": [{"code": 400, "message": "Unable to parse query."}]
        }
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(
            RuntimeError, r"HTTP 400\)\. Unable to parse query\."
        ):
            client.search_person(last_name="Smith")

    def test_interface_merged_profile_gives_survivor(self) -> None:
        """
        A profile merged on FamilySearch answers with a redirect: the
        surviving profile is read instead, marked as merged from the ID
        asked for (not "failed authentication").
        """
        moved = MagicMock()
        moved.status_code = 301
        moved.headers = {
            "Location": "https://api.familysearch.org/platform/tree/persons/KWQS-BBB"
        }
        survivor = {"persons": [{"id": "KWQS-BBB", "display": {"name": "John Smith"}}]}
        mock_session = MagicMock()
        mock_session.get_url.side_effect = [moved, survivor]
        client = FamilySearchInterface(session=mock_session)

        results = client.search_person(query="KWQS-AAA")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["fsid"], "KWQS-BBB")
        self.assertEqual(results[0]["merged_from"], "KWQS-AAA")
        self.assertEqual(
            mock_session.get_url.call_args_list[1].args,
            ("/platform/tree/persons/KWQS-BBB",),
        )

    def test_interface_merged_profile_through_sign_in_service(self) -> None:
        """The redirect can come wrapped in the sign-in service's address."""
        moved = MagicMock()
        moved.status_code = 302
        moved.headers = {
            "location": "https://portal.example/v1/fs/proxy-abs?url=https%3A%2F%2F"
            "api.familysearch.org%2Fplatform%2Ftree%2Fpersons%2FKWQS-BBB"
        }
        survivor = {"persons": [{"id": "KWQS-BBB", "display": {"name": "J S"}}]}
        mock_session = MagicMock()
        mock_session.get_url.side_effect = [moved, survivor]
        results = FamilySearchInterface(session=mock_session).search_person(
            query="KWQS-AAA"
        )
        self.assertEqual(results[0]["fsid"], "KWQS-BBB")

    def test_interface_deleted_profile(self) -> None:
        """A deleted profile is no profile, not an error."""
        gone = MagicMock()
        gone.status_code = 410
        mock_session = MagicMock()
        mock_session.get_url.return_value = gone
        client = FamilySearchInterface(session=mock_session)
        self.assertEqual(client.search_person(query="KWQS-AAA"), [])

    def test_interface_profile_lookup_does_not_follow_redirects(self) -> None:
        """With a real session, the lookup asks not to follow redirects."""
        import requests

        # ------------------------------------------------------------
        #
        # FakeSession
        #
        # ------------------------------------------------------------
        class FakeSession(requests.Session):
            """Answers every GET with an empty profile."""

            def __init__(self) -> None:
                """Start with no calls recorded."""
                super().__init__()
                self.calls: list[dict[str, Any]] = []

            def get(self, url: Any, **kwargs: Any) -> Any:  # type: ignore[override]
                """Record the call and answer it."""
                self.calls.append(dict(kwargs, url=url))
                return {"persons": [{"id": "KWQS-AAA", "display": {"name": "J S"}}]}

        session = FakeSession()
        FamilySearchInterface(session=session).search_person(  # type: ignore[arg-type]
            query="KWQS-AAA"
        )
        self.assertIs(session.calls[0]["allow_redirects"], False)

    def test_interface_search_person_reports_http_errors(self) -> None:
        """Check an HTTP error is reported."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(
            FamilySearchAuthenticationError, "Failed authentication"
        ):
            client.search_person(last_name="Schmidt")

    def test_interface_search_person_session_mismatch(self) -> None:
        """
        HTTP 403 invalid_foundation_session (the Gramps sign-in service no
        longer accepts the session) is a refused sign-in, so the record
        scans stop searching FamilySearch.
        """
        from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
            RecordSourceSignedOut,
        )

        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_response.json.return_value = {
            "error": "invalid_foundation_session",
            "message": "Foundation session token mismatch",
        }
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(
            FamilySearchAuthenticationError, "Failed authentication"
        ) as ctx:
            client.search_person(last_name="Schmidt")
        self.assertIsInstance(ctx.exception, RecordSourceSignedOut)

    def test_profile_signed_out_answer_checks_session(self) -> None:
        """
        A signed-out answer for one profile is checked against the session:
        if the session still works, only that profile is refused (no
        access); if not, it is a real sign-out that stops the scan.
        """
        refused = MagicMock()
        refused.status_code = 403
        refused.json.return_value = {
            "error": "invalid_foundation_session",
            "message": "Foundation session token mismatch",
        }
        for probe_status, expected in (
            (200, FamilySearchNoAccessError),
            (401, FamilySearchAuthenticationError),
        ):
            with self.subTest(probe_status=probe_status):
                probe = MagicMock()
                probe.status_code = probe_status
                mock_session = MagicMock()
                mock_session.get_url.side_effect = lambda url, *a, **k: (
                    probe if url == "platform/users/current" else refused
                )
                client = FamilySearchInterface(session=mock_session)
                with self.assertRaises(expected) as ctx:
                    client.search_person(query="ABCD-123")
                if expected is FamilySearchNoAccessError:
                    self.assertIn("ABCD-123", str(ctx.exception))
                    self.assertNotIsInstance(
                        ctx.exception, FamilySearchAuthenticationError
                    )

    def test_interface_profile_forbidden_is_not_signed_out(self) -> None:
        """
        A 403 for one profile FamilySearch will not show affects only that
        person (no access), not a reason to stop the scan.
        """
        from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
            RecordSourceNoAccess,
            RecordSourceSignedOut,
        )

        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_response.json.return_value = {
            "errors": [
                {
                    "code": 403,
                    "label": "Forbidden",
                    "message": "Failure in upstream call: Unable to read Person",
                }
            ]
        }
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(RuntimeError, "Unable to read Person") as ctx:
            client.search_person(query="ABCD-123")
        self.assertNotIsInstance(ctx.exception, RecordSourceSignedOut)
        # A no-access outcome, so the scan caches the person as linked.
        self.assertIsInstance(ctx.exception, FamilySearchNoAccessError)
        self.assertIsInstance(ctx.exception, RecordSourceNoAccess)
        self.assertIn("ABCD-123", str(ctx.exception))

    def test_interface_search_person_throttled(self) -> None:
        """
        HTTP 429 raises FamilySearchRateLimitError with the wait the
        Retry-After header gives, so the record scans stop searching.
        """
        from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
            RecordSourceThrottled,
        )

        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {"Retry-After": "300"}
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(FamilySearchRateLimitError, "5 minutes") as ctx:
            client.search_person(last_name="Taylor")
        self.assertEqual(ctx.exception.retry_after, 300.0)
        self.assertIsInstance(ctx.exception, RecordSourceThrottled)

    def test_interface_search_person_throttled_without_wait(self) -> None:
        """HTTP 429 with no Retry-After header has no wait."""
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {}
        mock_session = MagicMock()
        mock_session.get_url.return_value = mock_response
        client = FamilySearchInterface(session=mock_session)

        with self.assertRaisesRegex(FamilySearchRateLimitError, "Wait a while") as ctx:
            client.search_person(last_name="Taylor")
        self.assertIsNone(ctx.exception.retry_after)

    def test_interface_is_authenticated(self) -> None:
        """Check the login state is read from the session."""
        mock_session = MagicMock()
        mock_session.access_token = "valid_token"
        mock_session.connected = True
        mock_session.logged = True
        client = FamilySearchInterface(session=mock_session)
        self.assertTrue(client.is_authenticated())

        mock_session.access_token = None
        mock_session.connected = False
        mock_session.logged = False
        self.assertFalse(client.is_authenticated())

    def test_interface_search_cemetery_records_findagrave(self) -> None:
        """Check searching FamilySearch Find a Grave indexed collection (2221801)."""
        from gramps.gen.gwizard.gwizardfamilysearch import (
            FS_COLLECTION_FINDAGRAVE,
        )

        mock_session = MagicMock()
        mock_session.get_url.return_value = {
            "entries": [
                {
                    "id": "ARK-FG-1",
                    "title": "Abraham Lincoln",
                    "collectionUri": f"https://www.familysearch.org/platform/records/collections/{FS_COLLECTION_FINDAGRAVE}",
                    "content": {
                        "gedcomx": {
                            "persons": [
                                {
                                    "id": "P-1",
                                    "display": {
                                        "name": "Abraham Lincoln",
                                        "birthDate": "12 February 1809",
                                        "deathDate": "15 April 1865",
                                        "burialDate": "4 May 1865",
                                        "burialPlace": "Oak Ridge Cemetery, Springfield, Sangamon, Illinois",
                                    },
                                    "facts": [
                                        {
                                            "type": "http://gedcomx.org/Burial",
                                            "date": {"original": "4 May 1865"},
                                            "place": {
                                                "original": "Oak Ridge Cemetery, Springfield, Sangamon, Illinois"
                                            },
                                        }
                                    ],
                                }
                            ],
                            "sourceDescriptions": [
                                {
                                    "about": "https://www.findagrave.com/memorial/12345678/abraham-lincoln"
                                }
                            ],
                        }
                    },
                }
            ]
        }
        client = FamilySearchInterface(session=mock_session)
        records = client.search_cemetery_records(
            collection_id=FS_COLLECTION_FINDAGRAVE,
            last_name="Lincoln",
            death_date="1865",
        )

        mock_session.get_url.assert_called_once_with(
            "/platform/records/search",
            headers={"Accept": "application/x-gedcomx-atom+json"},
            params={
                "q.surname": "Lincoln",
                "q.deathLikeDate": "+1865",
                "q.collectionId": FS_COLLECTION_FINDAGRAVE,
                "count": "25",
            },
        )
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["name"], "Abraham Lincoln")
        self.assertEqual(rec["provider"], "Find a Grave")
        self.assertEqual(rec["memorial_id"], "12345678")
        self.assertEqual(
            rec["url"],
            "https://www.findagrave.com/memorial/12345678/abraham-lincoln",
        )
        self.assertEqual(
            rec["cemetery"],
            "Oak Ridge Cemetery, Springfield, Sangamon, Illinois",
        )

    def test_interface_search_cemetery_records_billiongraves(self) -> None:
        """Check searching FamilySearch BillionGraves indexed collection (2026977)."""
        from gramps.gen.gwizard.gwizardfamilysearch import (
            FS_COLLECTION_BILLIONGRAVES,
        )

        mock_session = MagicMock()
        mock_session.get_url.return_value = {
            "entries": [
                {
                    "id": "ARK-BG-1",
                    "title": "Mary Lincoln",
                    "collectionUri": f"https://www.familysearch.org/platform/records/collections/{FS_COLLECTION_BILLIONGRAVES}",
                    "content": {
                        "gedcomx": {
                            "persons": [
                                {
                                    "id": "P-2",
                                    "display": {
                                        "name": "Mary Lincoln",
                                        "birthDate": "1818",
                                        "deathDate": "1882",
                                        "burialPlace": "Oak Ridge Cemetery",
                                    },
                                    "fields": [
                                        {
                                            "label": "Memorial ID",
                                            "values": [{"text": "87654321"}],
                                        }
                                    ],
                                }
                            ],
                            "sourceDescriptions": [
                                {"about": "https://billiongraves.com/grave/87654321"}
                            ],
                        }
                    },
                }
            ]
        }
        client = FamilySearchInterface(session=mock_session)
        records = client.search_cemetery_records(
            collection_id=FS_COLLECTION_BILLIONGRAVES,
            last_name="Lincoln",
            death_date="1882",
        )

        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["name"], "Mary Lincoln")
        self.assertEqual(rec["provider"], "BillionGraves")
        self.assertEqual(rec["memorial_id"], "87654321")
        self.assertEqual(rec["url"], "https://billiongraves.com/grave/87654321")


if __name__ == "__main__":
    unittest.main()
