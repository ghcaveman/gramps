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
"""Tests for the Check Shared Images step."""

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
    Citation,
    Date,
    Event,
    EventRef,
    EventType,
    Media,
    MediaRef,
    Name,
    Person,
    Place,
    PlaceName,
    Source,
    Surname,
)
from gramps.gen.types import CitationHandle, EventHandle, MediaHandle, PersonHandle
from gramps.plugins.tool.gw_sharedmediadialog import SharedMediaDialog
from gramps.plugins.tool.gwizardcitationreport import GWizardCitationReport
from gramps.plugins.tool.gwizardcitationsharedmedia import (
    Where,
    auto_shared_images,
    build_shared_image_rows,
    could_be_same,
    detach_images,
)

SPRINGFIELD = "Springfield, Sangamon, Illinois, USA"
PORTLAND = "Portland Ward 3, Multnomah, Oregon, USA"
DETAILS = "Year: 1930; Census Place: Springfield, Sangamon, Illinois; Page: 5A"


# ------------------------------------------------------------
#
# SharedImagesBase
#
# ------------------------------------------------------------
class SharedImagesBase(unittest.TestCase):
    """A database with one image of one source."""

    def setUp(self) -> None:
        """Open an in-memory database with a source and an image."""
        self.db: DbWriteBase = make_database("sqlite")
        self.db.load(":memory:")
        with DbTxn("setup", self.db) as trans:
            source = Source()
            source.set_title("1930 United States Federal Census")
            self.source = self.db.add_source(source, trans)
            media = Media()
            media.set_path("census.jpg")
            media.set_description("1930 census")
            self.image = MediaHandle(self.db.add_media(media, trans))

    def tearDown(self) -> None:
        """Close the database."""
        self.db.close()

    def citation(self, page: str = "") -> CitationHandle:
        """Add a citation with the image."""
        citation = Citation()
        citation.set_reference_handle(self.source)
        citation.set_page(page)
        ref = MediaRef()
        ref.set_reference_handle(self.image)
        citation.add_media_reference(ref)
        with DbTxn("citation", self.db) as trans:
            return CitationHandle(self.db.add_citation(citation, trans))

    def event(
        self, place: str, citation: CitationHandle, kind: int, year: int
    ) -> EventHandle:
        """Add an event at a place that cites the citation."""
        event = Event()
        event.set_type(kind)
        event.add_citation(citation)
        if year:
            date = Date()
            date.set_yr_mon_day(year, 0, 0)
            event.set_date_object(date)
        with DbTxn("event", self.db) as trans:
            if place:
                record = Place()
                record.set_title(place)
                record.set_name(PlaceName(value=place))
                event.set_place_handle(self.db.add_place(record, trans))
            return EventHandle(self.db.add_event(event, trans))

    def person(
        self,
        given: str,
        place: str,
        citation: CitationHandle | None = None,
        kind: int = EventType.RESIDENCE,
        year: int = 1930,
    ) -> PersonHandle:
        """Add a Smith whose name and event cite the citation (a new blank one)."""
        citation = citation or self.citation()
        person = Person()
        name = Name()
        name.set_first_name(given)
        surname = Surname()
        surname.set_surname("Smith")
        name.add_surname(surname)
        name.add_citation(citation)
        person.set_primary_name(name)
        ref = EventRef()
        ref.set_reference_handle(self.event(place, citation, kind, year))
        person.add_event_ref(ref)
        with DbTxn("person", self.db) as trans:
            return PersonHandle(self.db.add_person(person, trans))

    def images(self, handle: PersonHandle) -> int:
        """Return how many images the person's name and events cite."""
        person = self.db.get_person_from_handle(handle)
        records = [person] + [
            self.db.get_event_from_handle(ref.ref)
            for ref in person.get_event_ref_list()
        ]
        return sum(
            len(self.db.get_citation_from_handle(citation).get_media_list())
            for record in records
            for name, citation in record.get_referenced_handles_recursively()
            if name == "Citation"
        )

    def found(self) -> list[tuple[str, bool]]:
        """Return the name and suggestion of each row."""
        return [
            (row["name"].partition(", ")[2], row["suggested"])
            for row in build_shared_image_rows(self.db)
        ]


# ------------------------------------------------------------
#
# PlaceTest
#
# ------------------------------------------------------------
class PlaceTest(unittest.TestCase):
    """Only plain differences between places count."""

    def test_same(self) -> None:
        """Other wordings of one place, and unclear ones, are not a difference."""
        for one, two in (
            ("Springfield, Sangamon, Illinois", "Springfield, Springfield, Sangamon"),
            ("Portland Ward 3, Multnomah, Oregon", "Portland, Multnomah, Oregon"),
            ("Portland (Districts 1-50), Multnomah, Oregon, USA", "Portland, Oregon"),
            ("Sangamon, Illinois, USA", "Springfield, Sangamon, Illinois, USA"),
            ("Ward 3, Portland, Oregon, USA", "Salem, Marion, Oregon, USA"),
            ("", "Springfield, Sangamon, Illinois"),
        ):
            with self.subTest(one=one, two=two):
                self.assertTrue(could_be_same(Where(one, 0), Where(two, 0)))
                self.assertTrue(could_be_same(Where(two, 0), Where(one, 0)))

    def test_different(self) -> None:
        """Another town, ward or year is a difference."""
        for one, two in (
            (Where(SPRINGFIELD, 1930), Where(PORTLAND, 1930)),
            (Where("Salem, Marion, Oregon, USA", 0), Where(PORTLAND, 0)),
            (Where("Portland Ward 7, Multnomah, Oregon", 0), Where(PORTLAND, 0)),
            (Where(PORTLAND, 1925), Where(PORTLAND, 1932)),
        ):
            with self.subTest(one=one, two=two):
                self.assertFalse(could_be_same(one, two))
                self.assertFalse(could_be_same(two, one))


# ------------------------------------------------------------
#
# RowsTest
#
# ------------------------------------------------------------
class RowsTest(SharedImagesBase):
    """Which people are listed and suggested."""

    def test_details_tell_what_it_shows(self) -> None:
        """People elsewhere are suggested, neighbours and the owner are not."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        self.person("Mary", SPRINGFIELD)
        self.person("Peter", PORTLAND)
        self.assertEqual(self.found(), [("Peter", True)])
        (row,) = build_shared_image_rows(self.db)
        self.assertIn("Springfield", row["shows"])
        self.assertIn("Portland", row["where"])

    def test_details_without_a_place(self) -> None:
        """Other details still mark the owner, whose event gives the place."""
        self.person("John", SPRINGFIELD, self.citation("Page 5A"))
        self.person("Peter", PORTLAND)
        self.assertEqual(self.found(), [("Peter", True)])

    def test_no_details_anywhere(self) -> None:
        """Without details everybody is listed, and nobody suggested."""
        self.person("John", SPRINGFIELD)
        self.person("Mary", SPRINGFIELD)
        self.assertEqual(self.found(), [])
        self.person("Peter", PORTLAND)
        self.assertEqual(
            self.found(), [("John", False), ("Mary", False), ("Peter", False)]
        )
        self.assertEqual(auto_shared_images(self.db), 0)

    def test_no_evidence_no_row(self) -> None:
        """A birthplace, or no place at all, says nothing of the image."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        self.person("Mary", PORTLAND, kind=EventType.BIRTH)
        self.person("Anna", "")
        self.assertEqual(self.found(), [])

    def test_any_place_that_agrees(self) -> None:
        """A 1935 residence in the 1940 census does not outweigh the 1940 one."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        blank = self.citation()
        handle = self.person("Mary", SPRINGFIELD, blank)
        ref = EventRef()
        ref.set_reference_handle(self.event(PORTLAND, blank, EventType.RESIDENCE, 1925))
        with DbTxn("second home", self.db) as trans:
            person = self.db.get_person_from_handle(handle)
            person.add_event_ref(ref)
            self.db.commit_person(person, trans)
        self.assertEqual(self.found(), [])

    def test_report(self) -> None:
        """The report counts and lists them."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        self.person("Peter", PORTLAND)
        report = GWizardCitationReport()
        stats = report.collect_db_stats(self.db)
        text = "\n".join(report._format_shared_images(stats))
        self.assertIn("image of another place: 1", text)
        self.assertIn("Smith, Peter", text)


# ------------------------------------------------------------
#
# DeathRecordTest
#
# ------------------------------------------------------------
class DeathRecordTest(SharedImagesBase):
    """One certificate on the deaths of several people."""

    def setUp(self) -> None:
        """Make the image a death certificate."""
        super().setUp()
        with DbTxn("certificate", self.db) as trans:
            media = self.db.get_media_from_handle(self.image)
            media.set_path("Ohio_Death_Certificates.jpg")
            media.set_description("Ohio, Death Certificates")
            self.db.commit_media(media, trans)

    def test_listed_but_never_suggested(self) -> None:
        """Both deaths are listed, with or without details, for the user."""
        self.person("John", "", self.citation("No. 7"), EventType.DEATH, 1904)
        self.person("Mary", "", kind=EventType.DEATH, year=1930)
        rows = build_shared_image_rows(self.db)
        self.assertEqual([row["where"] for row in rows], ["Died 1904", "Died 1930"])
        self.assertFalse(any(row["suggested"] for row in rows))
        self.assertEqual(auto_shared_images(self.db), 0)
        stats = {"shared_image_rows": rows}
        self.assertEqual(GWizardCitationReport._format_shared_images(stats), [])

    def test_detach_from_one(self) -> None:
        """The person ticked loses the image everywhere, the other keeps it."""
        john = self.person("John", "", self.citation("No. 7"), EventType.DEATH, 1904)
        mary = self.person("Mary", "", kind=EventType.DEATH, year=1930)
        (row,) = [r for r in build_shared_image_rows(self.db) if r["person"] == john]
        self.assertEqual(detach_images(self.db, [row]), 1)
        self.assertEqual((self.images(john), self.images(mary)), (0, 2))
        self.assertEqual(build_shared_image_rows(self.db), [])

    def test_one_death_is_no_problem(self) -> None:
        """A son's certificate may be cited for his father's birth."""
        self.person("John", "", kind=EventType.BIRTH, year=1830)
        self.person("George", "", kind=EventType.DEATH, year=1930)
        self.assertEqual(build_shared_image_rows(self.db), [])


# ------------------------------------------------------------
#
# DetachTest
#
# ------------------------------------------------------------
class DetachTest(SharedImagesBase):
    """Taking the image off the right people only."""

    def test_own_citations(self) -> None:
        """The person's citations stay, without the image; one undo."""
        john = self.person("John", SPRINGFIELD, self.citation(DETAILS))
        peter = self.person("Peter", PORTLAND)
        citations = self.db.get_number_of_citations()
        self.assertEqual(auto_shared_images(self.db), 1)
        self.assertEqual((self.images(john), self.images(peter)), (2, 0))
        self.assertEqual(self.db.get_number_of_citations(), citations)
        self.assertEqual(self.db.get_number_of_media(), 1)
        self.assertEqual(self.found(), [])
        self.db.undo()
        self.assertEqual(self.images(peter), 2)

    def test_citation_shared_with_the_right_people(self) -> None:
        """Merged citations are split: one copy for all the wrong people."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        blank = self.citation()
        mary = self.person("Mary", SPRINGFIELD, blank)
        wrong = [self.person(name, PORTLAND, blank) for name in ("Peter", "Paul")]
        self.assertEqual(auto_shared_images(self.db), 2)
        self.assertEqual(self.images(mary), 2)
        self.assertEqual([self.images(handle) for handle in wrong], [0, 0])
        self.assertEqual(self.db.get_number_of_citations(), 3)
        self.assertEqual(self.found(), [])

    def test_event_of_two_people(self) -> None:
        """An event that somebody else has too is left alone."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        peter = self.person("Peter", PORTLAND)
        shared = self.db.get_person_from_handle(peter).get_event_ref_list()[0]
        witness = Person()
        witness.add_event_ref(EventRef(shared))
        with DbTxn("witness", self.db) as trans:
            self.db.add_person(witness, trans)
        auto_shared_images(self.db)
        event = self.db.get_event_from_handle(shared.ref)
        (handle,) = event.get_citation_list()
        citation = self.db.get_citation_from_handle(handle)
        self.assertEqual(len(citation.get_media_list()), 1)


# ------------------------------------------------------------
#
# DialogTest
#
# ------------------------------------------------------------
class DialogTest(SharedImagesBase):
    """The review dialog."""

    def _dialog(self) -> SharedMediaDialog:
        """Open the dialog on the test database."""
        return SharedMediaDialog(dbstate=SimpleNamespace(db=self.db))

    def _apply(self, dialog: SharedMediaDialog) -> Any:
        """Press Apply; return the message shown."""
        with patch("gramps.plugins.tool.gw_sharedmediadialog.OkDialog") as shown:
            dialog.cb_apply(MagicMock())
        return shown.call_args.args[0]

    def test_accept_and_apply(self) -> None:
        """Apply changes only ticked rows, and each only once."""
        self.person("John", SPRINGFIELD, self.citation(DETAILS))
        peter = self.person("Peter", PORTLAND)
        dialog = self._dialog()
        self.assertEqual(self._apply(dialog), "Nothing to apply")
        self.assertEqual(self.images(peter), 2)
        dialog.cb_accept_hints(MagicMock())
        self.assertEqual(self._apply(dialog), "Shared images detached")
        self.assertEqual(self.images(peter), 0)
        dialog.cb_accept_hints(MagicMock())
        self.assertEqual(self._apply(dialog), "Nothing to apply")

    def test_unsure_rows_are_ticked_by_hand(self) -> None:
        """Accept hints leaves them; a tick detaches."""
        john = self.person("John", SPRINGFIELD)
        peter = self.person("Peter", PORTLAND)
        dialog = self._dialog()
        dialog.cb_accept_hints(MagicMock())
        self.assertFalse(any(t["check"].get_active() for t in dialog.row_targets))
        for target in dialog.row_targets:
            if target["entry"]["person"] == peter:
                target["check"].set_active(True)
        self._apply(dialog)
        self.assertEqual((self.images(john), self.images(peter)), (2, 0))

    def test_missing_file_is_said(self) -> None:
        """The preview tells that there is no file to look at."""
        self.person("John", SPRINGFIELD)
        self.person("Peter", PORTLAND)
        self.assertIn("missing", self._dialog().preview.shown["caption"])

    def test_nothing_to_do(self) -> None:
        """An empty list opens too."""
        self.assertEqual(self._dialog().row_targets, [])


if __name__ == "__main__":
    unittest.main()
