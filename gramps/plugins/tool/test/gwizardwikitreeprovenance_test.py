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

"""Tests for gwizardwikitreeprovenance (run with: python -m unittest)."""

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
from gramps.gen.lib import Date, Event, Name, Person, Source, Citation, Surname
from gramps.plugins.tool import gwizardwikitreeprovenance as prov


# ------------------------------------------------------------
#
# ProvenanceTest
#
# ------------------------------------------------------------
class ProvenanceTest(unittest.TestCase):
    """Run against a real, throw-away SQLite Gramps database."""

    def setUp(self) -> None:
        """Set up the test fixtures."""
        self.tmp = tempfile.mkdtemp()
        self.db = make_database("sqlite")
        path = os.path.join(self.tmp, "t")
        os.makedirs(path)
        self.db.load(path)
        self.person = self._add_person("Daniel Foster", "Grant")

    def tearDown(self) -> None:
        """Clean up the test fixtures."""
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _add_person(self, given: str, surname: str) -> Person:
        """Add a person with this name and return it."""
        person = Person()
        name = Name()
        name.set_first_name(given)
        sn = Surname()
        sn.set_surname(surname)
        name.add_surname(sn)
        person.set_primary_name(name)
        with DbTxn("add", self.db) as trans:
            self.db.add_person(person, trans)
        return self.db.get_person_from_handle(person.handle)

    def _ensure(
        self, person: Person | None = None, pid: str = "Grant-48213"
    ) -> prov.ProvenanceResult:
        """Attach WikiTree provenance to a person in its own transaction."""
        person = self.db.get_person_from_handle((person or self.person).handle)
        with DbTxn("wt", self.db) as trans:
            return prov.ensure_provenance(self.db, trans, person, pid)

    def test_first_run_creates_everything(self) -> None:
        """Check the first run creates the repository, source, citation, ID and link."""
        res = self._ensure()
        self.assertEqual(
            set(res.created),
            {
                "repository",
                "source",
                "citation",
                "attribute",
                "link",
                "person citation",
            },
        )
        person = self.db.get_person_from_handle(self.person.handle)
        self.assertEqual(
            [
                a.get_value()
                for a in person.get_attribute_list()
                if str(a.get_type()) == "WikiTree ID"
            ],
            ["Grant-48213"],
        )
        self.assertEqual(
            [u.get_path() for u in person.get_url_list()],
            ["https://www.wikitree.com/wiki/Grant-48213"],
        )
        self.assertEqual(len(person.get_citation_list()), 1)

    def test_idempotent(self) -> None:
        """Check a second run changes nothing."""
        self._ensure()
        res = self._ensure()
        self.assertEqual(res.created, [])
        self.assertFalse(res.changed)
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 1)
        person = self.db.get_person_from_handle(self.person.handle)
        self.assertEqual(len(person.get_attribute_list()), 1)
        self.assertEqual(len(person.get_url_list()), 1)
        self.assertEqual(len(person.get_citation_list()), 1)

    def test_shared_source_across_profiles(self) -> None:
        """Check profiles share one source."""
        other = self._add_person("Celeste", "Grant")
        self._ensure()
        self._ensure(other, "Grant-12345")
        self.assertEqual(self.db.get_number_of_sources(), 1)
        self.assertEqual(self.db.get_number_of_repositories(), 1)
        self.assertEqual(self.db.get_number_of_citations(), 2)

    def test_citation_has_retrieval_date_and_bare_page(self) -> None:
        """Check the citation has a retrieval date and the bare ID as page."""
        res = self._ensure()
        assert res.citation is not None
        citation = self.db.get_citation_from_handle(res.citation.handle)
        self.assertEqual(citation.get_page(), "Grant-48213")
        self.assertFalse(citation.get_date_object().is_empty())

    def test_conflicting_id_is_reported_not_overwritten(self) -> None:
        """Check a conflicting ID is reported, not overwritten."""
        self._ensure()
        res = self._ensure(pid="Grant-99999")
        self.assertEqual(len(res.conflicts), 1)
        person = self.db.get_person_from_handle(self.person.handle)
        values = [a.get_value() for a in person.get_attribute_list()]
        self.assertEqual(values, ["Grant-48213"])

    def test_existing_link_variants_not_duplicated(self) -> None:
        """Check existing variants of the profile link are not duplicated."""
        from gramps.gen.lib import Url, UrlType

        url = Url()
        url.set_path("http://wikitree.com/wiki/Grant-48213/")
        url.set_type(UrlType.WEB_HOME)
        person = self.db.get_person_from_handle(self.person.handle)
        person.add_url(url)
        with DbTxn("u", self.db) as trans:
            self.db.commit_person(person, trans)
        self._ensure()
        person = self.db.get_person_from_handle(self.person.handle)
        self.assertEqual(len(person.get_url_list()), 1)

    def test_bad_id_rejected_before_any_write(self) -> None:
        """Check a bad ID is rejected before anything is written."""
        with self.assertRaises(ValueError):
            self._ensure(pid="not an id")
        self.assertEqual(self.db.get_number_of_sources(), 0)

    def test_normalize_forms(self) -> None:
        """Check the forms of a profile ID that are normalized."""
        for raw in (
            "Grant-48213",
            "WikiTree: Grant-48213",
            "https://www.wikitree.com/wiki/Grant-48213",
            "http://wikitree.com/wiki/Grant-48213?x=1",
        ):
            self.assertEqual(prov.normalize_profile_id(raw), "Grant-48213")
        self.assertEqual(prov.normalize_profile_id("O'Brien-12"), "O'Brien-12")

    def test_event_level_citation(self) -> None:
        """Check an event is cited once."""
        res = self._ensure()
        assert res.citation is not None
        event = Event()
        with DbTxn("e", self.db) as trans:
            self.db.add_event(event, trans)
        self.assertTrue(prov.cite(event, res.citation))
        self.assertFalse(prov.cite(event, res.citation))
        self.assertEqual(event.get_citation_list(), [res.citation.handle])

    def test_dates(self) -> None:
        """Check WikiTree dates and their certainty become Gramps dates."""
        d = prov.wikitree_date_to_gramps("1972-08-14", "certain")
        self.assertEqual(d.get_dmy(), (14, 8, 1972))
        self.assertEqual(d.get_modifier(), Date.MOD_NONE)
        d = prov.wikitree_date_to_gramps("1972-00-00", "guess")
        self.assertEqual(d.get_dmy(), (0, 0, 1972))
        self.assertEqual(d.get_modifier(), Date.MOD_ABOUT)
        d = prov.wikitree_date_to_gramps("1972-08-00", "before")
        self.assertEqual(d.get_dmy(), (0, 8, 1972))
        self.assertEqual(d.get_modifier(), Date.MOD_BEFORE)
        self.assertEqual(
            prov.wikitree_date_to_gramps("after", "").get_modifier(), Date.MOD_NONE
        )
        self.assertTrue(prov.wikitree_date_to_gramps("0000-00-00").is_empty())
        self.assertTrue(prov.wikitree_date_to_gramps(None).is_empty())
        self.assertEqual(
            prov.wikitree_date_to_gramps("1900-01-01", "after").get_modifier(),
            Date.MOD_AFTER,
        )

    def test_migrate_legacy_per_profile_sources(self) -> None:
        """Check per-profile sources are folded into the shared one."""
        # Rebuild what the first version produced.
        with DbTxn("r", self.db) as trans:
            repo = prov.find_or_create_repository(self.db, trans)
        legacy_handles = []
        for pid in ("Grant-48213", "Grant-12345"):
            with DbTxn("legacy", self.db) as trans:
                src = Source()
                src.set_title(f"WikiTree - {pid}")
                from gramps.gen.lib import RepoRef

                rr = RepoRef()
                rr.set_reference_handle(repo.handle)
                src.add_repo_reference(rr)
                self.db.add_source(src, trans)
                cit = Citation()
                cit.set_reference_handle(src.handle)
                cit.set_page(f"WikiTree: {pid}")
                self.db.add_citation(cit, trans)
                legacy_handles.append((src.handle, cit.handle))
        with DbTxn("m", self.db) as trans:
            folded = prov.migrate_legacy_sources(self.db, trans)
        self.assertEqual(folded, 2)
        titles = [s.get_title() for s in self.db.iter_sources()]
        self.assertEqual(titles, ["WikiTree"])
        pages = sorted(c.get_page() for c in self.db.iter_citations())
        self.assertEqual(pages, ["Grant-12345", "Grant-48213"])
        shared = next(self.db.iter_sources())
        for _src, cit in legacy_handles:
            self.assertEqual(
                self.db.get_citation_from_handle(cit).get_reference_handle(),
                shared.handle,
            )
        # Second run is a no-op.
        with DbTxn("m2", self.db) as trans:
            self.assertEqual(prov.migrate_legacy_sources(self.db, trans), 0)


if __name__ == "__main__":
    unittest.main()
