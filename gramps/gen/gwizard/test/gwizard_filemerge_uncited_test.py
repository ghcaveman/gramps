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
Unit tests for the Multi-Archive Citation Scan's facts with no citation
(gwizard_filemerge_uncited).
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    DEFAULT_MIN_WORK,
    GenericCitationSource,
)
from gramps.gen.gwizard.gwizard_filemerge_citeids import (
    ROUTE_MAYBE,
    ROUTE_NO,
    ROUTE_YES,
    TYPE_VITAL,
)
from gramps.gen.gwizard.gwizard_filemerge_citereport import progress_lines, snapshot
from gramps.gen.gwizard.gwizard_filemerge_citesearch import (
    build_citation_query,
    citation_route,
)
from gramps.gen.gwizard.gwizard_filemerge_uncited import (
    KIND_ATTRIBUTE,
    KIND_EVENT,
    KIND_FAMILY,
    KIND_NAME,
    KIND_PERSON,
    SCORE_ALSO,
    SCORE_OWN,
    SCORE_TREE,
    UncitedItem,
    UncitedReader,
    add_citation,
    is_uncited_key,
    item_key,
)
from gramps.gen.lib import (
    Attribute,
    Citation,
    Date,
    Event,
    EventRef,
    Family,
    Name,
    Person,
    Place,
    PlaceName,
    Source,
    Surname,
)
from gramps.gen.lib.date import Today
from gramps.gen.types import CitationHandle


# ------------------------------------------------------------
#
# UncitedTest
#
# ------------------------------------------------------------
class UncitedTest(unittest.TestCase):
    """John Smith (1850-1900), with and without citations."""

    def setUp(self) -> None:
        """An empty tree, and one transaction for the test."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.trans = DbTxn("tree", self.db)
        self.trans.__enter__()
        self.addCleanup(self.db.close)

    def _citation(self, title: str, page: str = "") -> CitationHandle:
        """Add a citation of a new source."""
        source = Source()
        source.set_title(title)
        self.db.add_source(source, self.trans)
        citation = Citation()
        citation.set_reference_handle(source.get_handle())
        citation.set_page(page)
        self.db.add_citation(citation, self.trans)
        return citation.get_handle()

    def _event(
        self, kind: str, year: int = 0, cited: CitationHandle | None = None
    ) -> EventRef:
        """Add an event and return a reference to it."""
        event = Event()
        event.set_type(kind)
        if year:
            date = Date()
            date.set_yr_mon_day(year, 5, 2)
            event.set_date_object(date)
        if cited:
            event.add_citation(cited)
        self.db.add_event(event, self.trans)
        ref = EventRef()
        ref.set_reference_handle(event.get_handle())
        return ref

    def _person(self, *refs: EventRef) -> Person:
        """Add John Smith with these events."""
        person = Person()
        name = Name()
        name.set_first_name("John")
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        person.set_primary_name(name)
        setters = {"Birth": person.set_birth_ref, "Death": person.set_death_ref}
        for ref in refs:
            event = self.db.get_event_from_handle(ref.ref)
            setters.get(event.get_type().xml_str(), person.add_event_ref)(ref)
        self.db.add_person(person, self.trans)
        return person

    def _items(self) -> list[UncitedItem]:
        """Return every uncited fact in the tree."""
        return UncitedReader(self.db).build()

    def test_places(self) -> None:
        """An uncited fact has its person's places."""
        place = Place()
        name = PlaceName()
        name.set_value("Leiden")
        place.set_name(name)
        ref = self._event("Birth", 1850)
        event = self.db.get_event_from_handle(ref.ref)
        event.set_place_handle(self.db.add_place(place, self.trans))
        self.db.commit_event(event, self.trans)
        self._person(ref)
        self.assertEqual([item.places for item in self._items()], [["Leiden"]])

    def test_events(self) -> None:
        """Only events nobody cites are listed, and not a program's markers."""
        cite = self._citation("Ohio Deaths")
        birth = self._event("Birth", 1850)
        by_ref = self._event("Census", 1880)
        by_ref.add_citation(cite)
        self._person(
            birth,
            self._event("Death", 1900, cite),
            by_ref,
            self._event("_FSLINK"),
        )
        items = self._items()
        self.assertEqual([i.what for i in items], ["Birth"])
        item = items[0]
        self.assertTrue(item.uncited)
        self.assertTrue(is_uncited_key(item.handle))
        self.assertEqual(item.handle, item_key(KIND_EVENT, birth.ref))
        self.assertEqual(item.person_text(), "Smith, John")
        self.assertEqual((item.year, item.record_type), (1850, TYPE_VITAL))
        self.assertGreaterEqual(item.work, DEFAULT_MIN_WORK)

    def test_living_not_searched_by_default(self) -> None:
        """Someone who may be living has too little work for a default scan."""
        self._person(self._event("Birth", Today().get_year() - 20))
        item = self._items()[0]
        self.assertTrue(item.living)
        self.assertLess(item.work, DEFAULT_MIN_WORK)

    def test_event_of_nobody(self) -> None:
        """An event nobody has is listed, but not searched for."""
        self._event("Birth", 1850)
        item = self._items()[0]
        self.assertEqual(item.people, [])
        self.assertLess(item.work, DEFAULT_MIN_WORK)

    def test_family_event_and_guest(self) -> None:
        """A marriage is about both parents, not its witness."""
        father, mother = self._person(), self._person()
        marriage = self._event("Marriage", 1875)
        family = Family()
        family.set_father_handle(father.get_handle())
        family.set_mother_handle(mother.get_handle())
        family.add_event_ref(marriage)
        self.db.add_family(family, self.trans)
        witness = EventRef()
        witness.set_reference_handle(marriage.ref)
        witness.set_role("Witness")
        self._person(witness)
        item = next(i for i in self._items() if i.what == "Marriage")
        self.assertEqual(
            [h for h, _name in item.people],
            [father.get_handle(), mother.get_handle()],
        )

    def test_others(self) -> None:
        """
        Other names and attributes are listed (markers are not); a family
        and a person only when they have no event either.
        """
        person = self._person(self._event("Death", 1900, self._citation("Deaths")))
        other = Name()
        other.set_first_name("Jack")
        person.add_alternate_name(other)
        for kind, value in (("Occupation", "Farmer"), ("_UID", "ABC")):
            attribute = Attribute()
            attribute.set_type(kind)
            attribute.set_value(value)
            person.add_attribute(attribute)
        self.db.commit_person(person, self.trans)
        bare = self._person()
        family = Family()
        family.set_father_handle(person.get_handle())
        self.db.add_family(family, self.trans)
        found = {(i.kind, i.target) for i in self._items()}
        self.assertEqual(
            found,
            {
                (KIND_NAME, person.get_handle()),
                (KIND_ATTRIBUTE, person.get_handle()),
                (KIND_PERSON, bare.get_handle()),
                (KIND_FAMILY, family.get_handle()),
            },
        )

    def test_suggestions(self) -> None:
        """
        The person's other citations are offered: a birth record first, then
        a death certificate, then an online tree; one from before the birth
        hardly counts.
        """
        cites = {
            name: self._citation(title, page)
            for name, title, page in (
                ("tree", "FamilySearch Family Tree", ""),
                ("death", "Ohio Death Certificates", "John Smith, 1900"),
                ("birth", "Ohio Birth Registers", "John Smith"),
                ("early", "Boston Births", "Year: 1801"),
            )
        }
        self._person(
            self._event("Birth", 1850),
            *(self._event("Census", 1900, cite) for cite in cites.values()),
        )
        item = self._items()[0]
        scores = {s.handle: s.score for s in item.suggestions}
        self.assertEqual(item.suggestions[0].handle, cites["birth"])
        self.assertEqual(item.best_suggestion(), item.suggestions[0])
        self.assertEqual(scores[cites["birth"]], SCORE_OWN)
        self.assertEqual(scores[cites["death"]], SCORE_ALSO)
        self.assertEqual(scores[cites["tree"]], SCORE_TREE)
        self.assertLess(scores[cites["early"]], SCORE_TREE)

    def test_census_of_another_year(self) -> None:
        """A census of another year does not show a census event."""
        cite = self._citation("United States Census", "Year: 1870; sheet 3")
        self._person(self._event("Census", 1880), self._event("Death", 1900, cite))
        item = self._items()[0]
        self.assertIsNone(item.best_suggestion())
        self.assertIn("1870", item.suggestions[0].reason)

    def test_add_citation(self) -> None:
        """Citing a fact takes it off the list; a second time does nothing."""
        cite = self._citation("Ohio Birth Registers")
        birth = self._event("Birth", 1850)
        person = self._person(birth, self._event("Death", 1900, cite))
        other = Name()
        other.set_first_name("Jack")
        person.add_alternate_name(other)
        self.db.commit_person(person, self.trans)
        for item in self._items():
            self.assertTrue(add_citation(self.db, item, cite, self.trans))
            self.assertFalse(add_citation(self.db, item, cite, self.trans))
        self.assertEqual(self._items(), [])
        event = self.db.get_event_from_handle(birth.ref)
        self.assertEqual(event.get_citation_list(), [cite])
        names = self.db.get_person_from_handle(person.get_handle())
        self.assertEqual(names.get_alternate_names()[0].get_citation_list(), [cite])

    def test_add_citation_to_changed_name(self) -> None:
        """A name that is another one by now is left alone."""
        cite = self._citation("Ohio Birth Registers")
        person = self._person(self._event("Birth", 1850, cite))
        other = Name()
        other.set_first_name("Jack")
        person.add_alternate_name(other)
        self.db.commit_person(person, self.trans)
        item = self._items()[0]
        person.get_alternate_names()[0].set_first_name("Jim")
        self.db.commit_person(person, self.trans)
        self.assertFalse(add_citation(self.db, item, cite, self.trans))

    def test_search(self) -> None:
        """A search is made from the event, on sources likely to have it."""
        self._person(self._event("Birth", 1850), self._event("Death", 1900))
        items = {i.what: i for i in self._items()}
        query = build_citation_query(self.db, items["Birth"])
        self.assertEqual((query.date, query.event_types), ("1850-05-02", ["Birth"]))
        self.assertEqual(query.people[0].given, "John")

        def level(what: str, source_id: str) -> str:
            """Return the route of a fact to a source."""
            adapter = GenericCitationSource(source_id)
            return citation_route(items[what], source_id, adapter)

        self.assertEqual(level("Birth", "familysearch"), ROUTE_YES)
        self.assertEqual(level("Birth", "nara"), ROUTE_NO)
        self.assertEqual(level("Birth", "loc"), ROUTE_NO)
        self.assertEqual(level("Death", "loc"), ROUTE_MAYBE)

    def test_progress(self) -> None:
        """Uncited facts are counted apart and leave the averages alone."""
        self._person(self._event("Birth", 1850))
        before = snapshot(self._items())
        self.assertEqual((before["citations"], before["uncited"]), (0, 1))
        lines = progress_lines(before, snapshot([]))
        self.assertIn("Facts with no citation: 1 → 0 (-1 ✓)", lines)


if __name__ == "__main__":
    unittest.main()
