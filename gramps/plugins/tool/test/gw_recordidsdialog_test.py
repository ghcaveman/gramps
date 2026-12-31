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
"""Tests for the Record IDs and Links step."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps test modules: GTK test doubles (shared with the Media Fix tests)
#
# -------------------------------------------------------------------------
from gramps.plugins.tool.test import gwizard_gtk_fakes

# Install before importing a GWizard module, so its dialogs subclass the fakes.
Gtk = gwizard_gtk_fakes.install()


def setUpModule() -> None:
    """Put the fake widgets back on Gtk for this module's tests."""
    gwizard_gtk_fakes.install()


def tearDownModule() -> None:
    """Restore Gtk so other Gramps tests see the real widgets."""
    gwizard_gtk_fakes.uninstall()


# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.generic import DbWriteBase
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Attribute,
    Citation,
    Event,
    EventRef,
    EventType,
    Name,
    Note,
    NoteType,
    Person,
    Source,
    SrcAttribute,
    Surname,
    Url,
)
from gramps.gen.types import CitationHandle, PersonHandle
from gramps.plugins.tool.gw_citationattributesdialog import (
    build_citation_attribute_rows,
)
from gramps.plugins.tool.gw_recordidsdialog import RecordIdsDialog
from gramps.plugins.tool.gwizardcitationrecordids import (
    auto_record_ids,
    build_record_id_rows,
)
from gramps.plugins.tool.gwizardcitationreport import GWizardCitationReport

FS_PAGE = "https://www.familysearch.org/tree/person/details/KWQS-BBZ"
ARK = "https://www.familysearch.org/ark:/61903/1:1:MZ8V-Y3K"


# ------------------------------------------------------------
#
# RecordIdsBase
#
# ------------------------------------------------------------
class RecordIdsBase(unittest.TestCase):
    """A database with people and citations of one source."""

    def setUp(self) -> None:
        """Open an in-memory database with a source."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        with DbTxn("source", self.db) as trans:
            source = Source()
            source.set_title("1910 United States Federal Census")
            self.source = self.db.add_source(source, trans)

    def tearDown(self) -> None:
        """Close the database."""
        self.db.close()

    def person(
        self,
        attributes: tuple[tuple[str, str], ...] = (),
        links: tuple[str, ...] = (),
        ancestry_event: str = "",
        fs_event: str = "",
        event_note: str = "",
    ) -> PersonHandle:
        """Add John Smith with these attributes and Internet links."""
        person = Person()
        name = Name()
        name.set_first_name("John")
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        person.set_primary_name(name)
        for key, value in attributes:
            attribute = Attribute()
            attribute.set_type(key)
            attribute.set_value(value)
            person.add_attribute(attribute)
        for path in links:
            url = Url()
            url.set_path(path)
            person.add_url(url)
        with DbTxn("person", self.db) as trans:
            for kind, text in (("_AMTID", ancestry_event), ("_FSLINK", fs_event)):
                if not text:
                    continue
                event = Event()
                event.set_type(kind)
                event.set_description(text)
                if event_note:
                    event.add_note(self.db.add_note(Note(event_note), trans))
                ref = EventRef()
                ref.set_reference_handle(self.db.add_event(event, trans))
                person.add_event_ref(ref)
            return self.db.add_person(person, trans)

    def citation(
        self,
        page: str = "",
        notes: tuple[str, ...] = (),
        attributes: tuple[tuple[str, str], ...] = (),
    ) -> CitationHandle:
        """Add a citation with these notes and attributes."""
        citation = Citation()
        citation.set_reference_handle(self.source)
        citation.set_page(page)
        for key, value in attributes:
            attribute = SrcAttribute()
            attribute.set_type(key)
            attribute.set_value(value)
            citation.add_attribute(attribute)
        with DbTxn("citation", self.db) as trans:
            for text in notes:
                note = Note(text)
                note.set_type(NoteType.CITATION)
                citation.add_note(self.db.add_note(note, trans))
            return self.db.add_citation(citation, trans)

    def ids(self, obj: Any) -> list[tuple[str, str]]:
        """Return an object's attributes as names and values."""
        return [
            (str(attr.get_type()), attr.get_value())
            for attr in obj.get_attribute_list()
        ]

    def person_state(
        self, handle: PersonHandle
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """Return a person's attributes and links."""
        person = self.db.get_person_from_handle(handle)
        return self.ids(person), [url.get_path() for url in person.get_url_list()]

    def citation_state(
        self, handle: CitationHandle
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """Return a citation's attributes and the text of its notes."""
        citation = self.db.get_citation_from_handle(handle)
        return self.ids(citation), [
            str(self.db.get_note_from_handle(note).get())
            for note in citation.get_note_list()
        ]


# ------------------------------------------------------------
#
# PeopleTest
#
# ------------------------------------------------------------
class PeopleTest(RecordIdsBase):
    """IDs and Internet links of people."""

    def test_id_gets_a_link(self) -> None:
        """An ID without a link gets the profile's link, described."""
        handle = self.person((("_FSFTID", "KWQS-BBZ"),))
        self.assertEqual(auto_record_ids(self.db), 1)
        self.assertEqual(
            self.person_state(handle), ([("_FSFTID", "KWQS-BBZ")], [FS_PAGE])
        )
        url = self.db.get_person_from_handle(handle).get_url_list()[0]
        self.assertEqual(url.get_description(), "FamilySearch profile")
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_link_gets_an_id(self) -> None:
        """A link without an ID gets the attribute its site's merge uses."""
        for link, attribute in (
            (FS_PAGE, ("_FSFTID", "KWQS-BBZ")),
            ("https://www.wikitree.com/wiki/Smith-1", ("WikiTree ID", "Smith-1")),
            ("https://www.wikidata.org/wiki/Q42", ("Wikidata ID", "Q42")),
            (
                "https://www.geni.com/people/John-Smith/6000000012345678",
                ("Geni ID", "6000000012345678"),
            ),
            (
                "https://www.findagrave.com/memorial/45678/john-smith",
                ("Find a Grave ID", "45678"),
            ),
        ):
            with self.subTest(link=link):
                handle = self.person(links=(link,))
                self.assertEqual(auto_record_ids(self.db), 1)
                self.assertEqual(self.person_state(handle), ([attribute], [link]))

    def test_ancestry_event(self) -> None:
        """The _AMTID event of a RootsMagic file gives both ID and link."""
        handle = self.person(ancestry_event="111:1030:222")
        self.assertEqual(auto_record_ids(self.db), 1)
        self.assertEqual(
            self.person_state(handle),
            (
                [("_AMTID", "111:1030:222")],
                [
                    "https://www.ancestry.com/family-tree/person/tree/222/person/111/facts"
                ],
            ),
        )
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_event_is_removed(self) -> None:
        """A link event goes once its person has the ID and link; undo restores."""
        fs_ids = (("_FSFTID", "KWQS-BBZ"),)
        people = [
            self.person(fs_ids, fs_event=FS_PAGE),
            self.person(fs_event=FS_PAGE),
            self.person(fs_ids, (FS_PAGE,), fs_event=FS_PAGE),
            self.person(ancestry_event="111:1030:222"),
        ]
        self.assertEqual(auto_record_ids(self.db), 4)
        self.assertEqual(self.db.get_number_of_events(), 0)
        for handle in people:
            person = self.db.get_person_from_handle(handle)
            self.assertEqual(person.get_event_ref_list(), [])
        for handle in people[:3]:
            self.assertEqual(self.person_state(handle), ([fs_ids[0]], [FS_PAGE]))
        self.assertEqual(build_record_id_rows(self.db), [])
        self.db.undo()
        self.assertEqual(self.db.get_number_of_events(), 4)

    def test_event_removal_keeps_birth(self) -> None:
        """Removing an event does not lose which event is the birth."""
        handle = self.person((("_FSFTID", "KWQS-BBZ"),), fs_event=FS_PAGE)
        with DbTxn("birth", self.db) as trans:
            person = self.db.get_person_from_handle(handle)
            birth = Event()
            birth.set_type(EventType.BIRTH)
            ref = EventRef()
            ref.set_reference_handle(self.db.add_event(birth, trans))
            person.set_birth_ref(ref)
            self.db.commit_person(person, trans)
        auto_record_ids(self.db)
        kept = self.db.get_person_from_handle(handle).get_birth_ref()
        self.assertEqual(kept.ref, ref.ref)

    def test_event_with_more_is_kept(self) -> None:
        """An event with a note of its own gives the link but stays."""
        handle = self.person(
            (("_FSFTID", "KWQS-BBZ"),), fs_event=FS_PAGE, event_note="Seen in 2020"
        )
        self.assertEqual(auto_record_ids(self.db), 1)
        self.assertEqual(self.person_state(handle)[1], [FS_PAGE])
        self.assertEqual(self.db.get_number_of_events(), 1)
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_event_naming_another_record(self) -> None:
        """An ID and an event that differ are only reported."""
        for links in ((), (FS_PAGE.replace("KWQS-BBZ", "LZZZ-999"),)):
            with self.subTest(links=links):
                handle = self.person(
                    (("_FSFTID", "LZZZ-999"),), links, fs_event=FS_PAGE
                )
                before = self.person_state(handle)
                rows = build_record_id_rows(self.db)
                self.assertTrue(all(row["conflict"] for row in rows))
                self.assertIn("_FSLINK", rows[0]["hint_text"])
                self.assertEqual(auto_record_ids(self.db), 0)
                self.assertEqual(self.person_state(handle), before)
        self.assertEqual(self.db.get_number_of_events(), 2)

    def test_two_ancestry_trees(self) -> None:
        """A person can be in two trees; that is no conflict."""
        page = "https://www.ancestry.com/family-tree/person/tree/%s/person/%s/facts"
        handle = self.person(links=(page % (5, 7), page % (6, 8)))
        self.assertEqual(auto_record_ids(self.db), 2)
        self.assertEqual(
            self.person_state(handle)[0],
            [("_AMTID", "7:1030:5"), ("_AMTID", "8:1030:6")],
        )
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_complete(self) -> None:
        """An ID and its link, however the two are written, need nothing."""
        self.person(
            (("FamilySearch ID", "KWQS-BBZ"), ("Find A Grave ID", "45678")),
            (
                "https://familysearch.org/tree/person/KWQS-BBZ",
                "https://www.findagrave.com/memorial/45678/john-smith",
            ),
        )
        self.person((("Occupation", "Farmer"),), ("https://example.com/smith/",))
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_conflicts_are_left_alone(self) -> None:
        """Different records, different IDs and a bad ID are only reported."""
        people = [
            self.person((("_FSFTID", "LZZZ-999"),), (FS_PAGE,)),
            self.person((("_FSFTID", "LZZZ-999"), ("FamilySearch ID", "KWQS-BBZ"))),
            self.person((("WikiTree ID", "unknown"),)),
            self.person(links=(FS_PAGE, FS_PAGE.replace("BBZ", "CCC"))),
        ]
        before = [self.person_state(handle) for handle in people]
        rows = build_record_id_rows(self.db)
        self.assertEqual([row["conflict"] for row in rows], [True] * 4)
        self.assertEqual(auto_record_ids(self.db), 0)
        self.assertEqual([self.person_state(handle) for handle in people], before)


# ------------------------------------------------------------
#
# CitationsTest
#
# ------------------------------------------------------------
class CitationsTest(RecordIdsBase):
    """IDs and web addresses of citations."""

    def test_ancestry_id_gets_a_link(self) -> None:
        """An _APID gives the record's address, in one note for all."""
        first = self.citation("Sheet 3", attributes=(("_APID", "1,7884::1234567"),))
        second = self.citation("Sheet 4", attributes=(("_APID", "1,7884::1234567"),))
        self.assertEqual(auto_record_ids(self.db), 2)
        link = "https://www.ancestry.com/discoveryui-content/view/1234567:7884"
        self.assertEqual(self.citation_state(first)[1], [link])
        self.assertEqual(
            self.db.get_citation_from_handle(first).get_note_list(),
            self.db.get_citation_from_handle(second).get_note_list(),
        )
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_ancestry_link_does_not_change_the_evidence(self) -> None:
        """The added link is not read as "this was only an index"."""
        self.citation("Sheet 3", attributes=(("_APID", "1,7884::1234567"),))
        before = build_citation_attribute_rows(self.db)[0]["suggested_src_type"]
        auto_record_ids(self.db)
        after = build_citation_attribute_rows(self.db)[0]["suggested_src_type"]
        self.assertEqual((before, after), ("Original", "Original"))

    def test_address_in_a_note_gets_an_id(self) -> None:
        """A record's address in a note or page gives its ID."""
        noted = self.citation("Sheet 3", (f'"Census," ({ARK} : 3 May 2020).',))
        paged = self.citation("https://catalog.archives.gov/id/300392")
        self.assertEqual(auto_record_ids(self.db), 2)
        self.assertEqual(
            self.citation_state(noted)[0],
            [("FamilySearch ARK", "ark:/61903/1:1:MZ8V-Y3K")],
        )
        self.assertEqual(self.citation_state(paged)[0], [("NAID", "300392")])
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_record_and_image(self) -> None:
        """A FamilySearch record and its image are two IDs, not a conflict."""
        image = "https://www.familysearch.org/ark:/61903/3:1:33SQ-GYB3-9Q2"
        handle = self.citation("", (ARK, image))
        self.assertEqual(auto_record_ids(self.db), 2)
        self.assertEqual(
            [name for name, _value in self.citation_state(handle)[0]],
            ["FamilySearch ARK", "FamilySearch Image ARK"],
        )
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_words_get_both(self) -> None:
        """A person ID named in words has neither link nor attribute."""
        handle = self.citation("entry for John Smith, person ID KWQS-BBZ.")
        auto_record_ids(self.db)
        self.assertEqual(
            self.citation_state(handle),
            ([("FamilySearch ID", "KWQS-BBZ")], [FS_PAGE]),
        )

    def test_archive_merge_citations(self) -> None:
        """What the archive merges write is already complete."""
        dpla = "0a" * 16
        newspaper = "https://www.loc.gov/resource/sn84026749/1898-03-12/ed-1/?sp=4"
        geni = "https://www.geni.com/people/John-Smith/6000000012345678"
        for attributes, note in (
            ((("DPLA_ID", dpla),), f"https://dp.la/item/{dpla}\n1898"),
            ((("LCCN", "sn84026749"), ("LOC_URL", newspaper)), newspaper),
            ((("GENI_ID", "profile-34828568"), ("GENI_URL", geni)), geni),
            ((("NAID", "300392"),), "https://catalog.archives.gov/id/300392"),
        ):
            self.citation("", (note,), attributes)
        # A FamilySearch import's own number, which names no person.
        self.citation("", attributes=(("_FSFTID", "MMMM-XXX"),))
        # An Ancestry collection names no record.
        self.citation("", attributes=(("_APID", "1,7884::0"),))
        self.assertEqual(build_record_id_rows(self.db), [])

    def test_conflicts_are_left_alone(self) -> None:
        """A wrong ID, or several records and no ID, is only reported."""
        citations = [
            self.citation(
                "", (ARK,), (("FamilySearch ARK", "ark:/61903/1:1:AAAA-BBB"),)
            ),
            self.citation("", (ARK, ARK.replace("Y3K", "Y3L"))),
        ]
        before = [self.citation_state(handle) for handle in citations]
        rows = build_record_id_rows(self.db)
        self.assertEqual([row["conflict"] for row in rows], [True, True])
        self.assertEqual(auto_record_ids(self.db), 0)
        self.assertEqual([self.citation_state(handle) for handle in citations], before)

    def test_report(self) -> None:
        """The report counts what is missing and names the conflicts."""
        self.person((("_FSFTID", "KWQS-BBZ"),))
        self.person((("WikiTree ID", "unknown"),))
        self.citation("", (ARK,))
        engine = GWizardCitationReport()
        stats = engine.collect_db_stats(self.db)
        text = engine.format_analysis(stats)
        self.assertEqual(stats["scan_errors"], [])
        self.assertIn("RECORD IDS AND LINKS", text)
        self.assertIn("People: 1 IDs without an Internet link", text)
        self.assertIn("Citations: 0 IDs without a link, 1 records", text)
        self.assertIn("WikiTree ID: unknown", text)


# ------------------------------------------------------------
#
# DialogTest
#
# ------------------------------------------------------------
class DialogTest(RecordIdsBase):
    """The review window."""

    def _dialog(self) -> RecordIdsDialog:
        """Open the dialog on the test database."""
        return RecordIdsDialog(dbstate=SimpleNamespace(db=self.db))

    @patch("gramps.plugins.tool.gw_recordidsdialog.OkDialog")
    def test_accept_and_apply(self, _ok: MagicMock) -> None:
        """Nothing is filled in or saved until asked; conflicts stay closed."""
        wrong = self.person((("_FSFTID", "LZZZ-999"),), (FS_PAGE,))
        right = self.person((("_FSFTID", "KWQS-BBZ"),))
        before = self.person_state(wrong)
        dialog = self._dialog()
        conflict, target = dialog.row_targets
        self.assertFalse(conflict["link_entry"]._sensitive)
        self.assertEqual(target["link_entry"].get_text(), "")
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.person_state(right)[1], [])
        dialog.cb_accept_hints(MagicMock())
        self.assertEqual(conflict["link_entry"].get_text(), "")
        self.assertEqual(target["link_entry"].get_text(), FS_PAGE)
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.person_state(right)[1], [FS_PAGE])
        self.assertEqual(self.person_state(wrong), before)
        self.assertEqual(target["link_entry"].get_text(), "")

    @patch("gramps.plugins.tool.gw_recordidsdialog.OkDialog")
    def test_typed_link_is_used(self, _ok: MagicMock) -> None:
        """An edited link is saved as typed."""
        handle = self.person((("_FSFTID", "KWQS-BBZ"),))
        dialog = self._dialog()
        dialog.row_targets[0]["link_entry"].set_text(FS_PAGE + "?lang=en")
        dialog.cb_accept_hints(MagicMock())
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.person_state(handle)[1], [FS_PAGE + "?lang=en"])

    @patch("gramps.plugins.tool.gw_recordidsdialog.OkDialog")
    def test_event_waits_for_accept(self, _ok: MagicMock) -> None:
        """Apply removes an event only after Accept hints."""
        self.person((("_FSFTID", "KWQS-BBZ"),), (FS_PAGE,), fs_event=FS_PAGE)
        dialog = self._dialog()
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.db.get_number_of_events(), 1)
        dialog.cb_accept_hints(MagicMock())
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.db.get_number_of_events(), 0)

    @patch("gramps.plugins.tool.gw_recordidsdialog.OkDialog")
    def test_event_stays_with_another_link(self, _ok: MagicMock) -> None:
        """An event stays when the link typed is a different person's."""
        self.person((("_FSFTID", "KWQS-BBZ"),), fs_event=FS_PAGE)
        dialog = self._dialog()
        dialog.row_targets[0]["link_entry"].set_text("https://example.com/smith")
        dialog.cb_accept_hints(MagicMock())
        dialog.cb_apply(MagicMock())
        self.assertEqual(self.db.get_number_of_events(), 1)

    def test_nothing_to_do(self) -> None:
        """A tree without IDs opens a window that says so."""
        dialog = self._dialog()
        self.assertEqual(dialog.row_targets, [])


if __name__ == "__main__":
    unittest.main()
