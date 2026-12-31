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

"""Tests for the media file naming the GWizard tools share."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import shutil
import tempfile
import unittest
from unittest import mock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.db import DbTxn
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
    Source,
    Surname,
)
from gramps.gen.types import MediaGrampsID
from ..gwizard_filemerge_media import title_media
from ..gwizard_filemerge_medianaming import (
    covers_years,
    is_file_path,
    media_title,
    record_year,
    DEFAULT_FILENAME_TEMPLATE,
    FILENAME_TEMPLATE_KEY,
    MAX_STEM_LEN,
    extract_year_and_clean_doctype,
    file_content_hash,
    filename_template,
    format_standard_filename,
    numbered_name,
    numbered_variant,
    person_media_filename,
    person_year,
    place_file,
)


def _person(given: str = "John", surname: str = "Smith", gid: str = "I0042") -> Person:
    """Return an unsaved person with this name and ID."""
    person = Person()
    name = Name()
    name.set_first_name(given)
    part = Surname()
    part.set_surname(surname)
    name.add_surname(part)
    person.set_primary_name(name)
    person.set_gramps_id(gid)
    return person


# ------------------------------------------------------------
#
# FormatTest
#
# ------------------------------------------------------------
class FormatTest(unittest.TestCase):
    """format_standard_filename and the tokens it is given."""

    CONTEXT = {
        "ref_id": "I0042",
        "surname": "Smith",
        "given": "John",
        "doc_type": "Census",
        "year": "1920",
        "id": "O0001",
        "orig": "scan 1",
    }

    def test_default_template(self) -> None:
        """Default template."""
        context = dict(self.CONTEXT, ext="JPG")
        self.assertEqual(
            format_standard_filename(DEFAULT_FILENAME_TEMPLATE, context),
            "I0042_Smith_John-Census-1920.jpg",
        )

    def test_missing_extension_is_jpg(self) -> None:
        """Missing extension is jpg."""
        self.assertEqual(
            format_standard_filename(DEFAULT_FILENAME_TEMPLATE, self.CONTEXT),
            "I0042_Smith_John-Census-1920.jpg",
        )

    def test_empty_extension_gives_none(self) -> None:
        """A file without an extension keeps having none."""
        context = dict(self.CONTEXT, ext="")
        self.assertEqual(
            format_standard_filename(DEFAULT_FILENAME_TEMPLATE, context),
            "I0042_Smith_John-Census-1920",
        )
        self.assertEqual(format_standard_filename("{orig}.{ext}", context), "scan_1")

    def test_long_names_are_cut(self) -> None:
        """Long names are cut."""
        context = dict(self.CONTEXT, ext="png", doc_type="Census " * 30)
        name = format_standard_filename(DEFAULT_FILENAME_TEMPLATE, context)
        stem, ext = os.path.splitext(name)
        self.assertEqual(ext, ".png")
        self.assertLessEqual(len(stem), MAX_STEM_LEN)
        self.assertFalse(stem.endswith(("_", "-")))

    def test_year_and_name_are_taken_out_of_the_document_type(self) -> None:
        """Year and name are taken out of the document type."""
        self.assertEqual(
            extract_year_and_clean_doctype(
                "Smith, John - Census 1920", "Smith", "John"
            ),
            ("Census", "1920"),
        )

    def test_given_surname_order_is_taken_out(self) -> None:
        """The "Given Surname" order is taken out with only the first given name, or
        with middle names or initials."""
        for text in (
            "John Smith 1910 Census",
            "John William Smith 1910 Census",
            "John W. Smith 1910 Census",
            "1910 Census - John Smith",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    extract_year_and_clean_doctype(text, "Smith", "John William"),
                    ("Census", "1910"),
                )

    def test_names_run_together_are_taken_out(self) -> None:
        """Names run together in CamelCase ("JohnSmith") are taken out."""
        self.assertEqual(
            extract_year_and_clean_doctype("JohnSmith_portrait", "Smith", "John"),
            ("portrait", ""),
        )
        self.assertEqual(
            extract_year_and_clean_doctype("JohnSmith", "Smith", "John William"),
            ("", ""),
        )
        # Without a capital the words could be anything: left alone.
        self.assertEqual(
            extract_year_and_clean_doctype("Rosewood box", "Wood", "Rose"),
            ("Rosewood_box", ""),
        )

    def test_other_names_are_taken_out(self) -> None:
        """Other names of the person (a married name) are taken out too."""
        self.assertEqual(
            extract_year_and_clean_doctype(
                "MarySmith_portrait 1913", "Jones", "Mary Ann", [("Smith", "Mary Ann")]
            ),
            ("portrait", "1913"),
        )

    def test_earlier_standard_name_is_taken_out(self) -> None:
        """A file's earlier standard name used as its description loses its
        ID and name ("I00012_Smith_John_William-portrait")."""
        self.assertEqual(
            extract_year_and_clean_doctype(
                "I00012_Smith_John_William-JohnSmith_portrait-1950",
                "Smith",
                "John William",
            ),
            ("portrait", "1950"),
        )

    def test_name_only_matches_whole_words(self) -> None:
        """A surname inside a longer word is left alone."""
        self.assertEqual(
            extract_year_and_clean_doctype("Smithfield deed 1900", "Smith", "John"),
            ("Smithfield_deed", "1900"),
        )
        self.assertEqual(
            extract_year_and_clean_doctype("John Street Census", "Smith", "John"),
            ("John_Street_Census", ""),
        )

    def test_template_setting(self) -> None:
        """Template setting."""
        old = config.get(FILENAME_TEMPLATE_KEY)
        try:
            config.set(FILENAME_TEMPLATE_KEY, "{surname}-{year}.{ext}")
            self.assertEqual(filename_template(), "{surname}-{year}.{ext}")
        finally:
            config.set(FILENAME_TEMPLATE_KEY, old)


# ------------------------------------------------------------
#
# PersonMediaTest
#
# ------------------------------------------------------------
class PersonMediaTest(unittest.TestCase):
    """person_media_filename: Media Fix's naming of a person's media."""

    def setUp(self) -> None:
        """Open in-memory databases for each test."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.person = _person()
        with DbTxn("setup", self.db) as trans:
            birth = Event()
            birth.set_type(EventType.BIRTH)
            date = Date()
            date.set_yr_mon_day(1880, 5, 2)
            birth.set_date_object(date)
            self.db.add_event(birth, trans)
            ref = EventRef()
            ref.ref = birth.handle
            self.person.add_event_ref(ref)
            self.person.set_birth_ref(ref)
            self.db.add_person(self.person, trans)

    def tearDown(self) -> None:
        """Close the databases."""
        self.db.close()

    def _name(self, description: str, year: int | str = "") -> str:
        """Return the file name chosen for a picture of the test person."""
        return person_media_filename(
            self.db,
            self.person,
            description,
            ".JPG",
            year=year,
            template=DEFAULT_FILENAME_TEMPLATE,
        )

    def test_year_from_the_description(self) -> None:
        """Year from the description."""
        self.assertEqual(
            self._name("Smith, John - Census 1920", 1925),
            "I0042_Smith_John-Census-1920.jpg",
        )

    def test_year_from_the_media_date(self) -> None:
        """Year from the media date."""
        self.assertEqual(
            self._name("Smith, John - Census", 1925), "I0042_Smith_John-Census-1925.jpg"
        )

    def test_year_from_the_person(self) -> None:
        """Year from the person."""
        self.assertEqual(person_year(self.db, self.person), "1880")
        self.assertEqual(
            self._name("Smith, John - Photo"), "I0042_Smith_John-Photo-1880.jpg"
        )

    def test_no_description_is_a_photo(self) -> None:
        """No description is a photo."""
        self.assertEqual(self._name(""), "I0042_Smith_John-Photo-1880.jpg")

    def test_no_person(self) -> None:
        """No person."""
        name = person_media_filename(
            None,
            None,
            "",
            "png",
            media_id=MediaGrampsID("O0007"),
            template=DEFAULT_FILENAME_TEMPLATE,
        )
        self.assertEqual(name, "O0007-Photo.png")

    def test_hash_token(self) -> None:
        """Hash token."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "scan.jpg")
        with open(path, "wb") as handle:
            handle.write(b"image bytes")
        name = person_media_filename(
            self.db,
            self.person,
            "",
            "jpg",
            file_path=path,
            template="{surname}-{hash}.{ext}",
        )
        self.assertEqual(name, "Smith-%s.jpg" % file_content_hash(path))


# ------------------------------------------------------------
#
# PathDescriptionTest
#
# ------------------------------------------------------------
class PathDescriptionTest(unittest.TestCase):
    """An imported record that has only its path for a description."""

    PATH = "C:/Users/me/Tree_media/4115209_00028.jpg"

    def setUp(self) -> None:
        """Open an in-memory database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)

    def _media(self, desc: str, title: str = "", *events: tuple[int, int]) -> Media:
        """Add media, cited from a source for events of a type and year."""
        with DbTxn("media", self.db) as trans:
            media = Media()
            media.set_path(desc)
            media.set_description(desc)
            self.db.add_media(media, trans)
            if title:
                source = Source()
                source.set_title(title)
                self.db.add_source(source, trans)
                citation = Citation()
                citation.set_reference_handle(source.handle)
                ref = MediaRef()
                ref.set_reference_handle(media.handle)
                citation.add_media_reference(ref)
                self.db.add_citation(citation, trans)
                for kind, year in events:
                    event = Event()
                    event.set_type(EventType(kind))
                    date = Date()
                    date.set_yr_mon_day(year, 1, 1)
                    event.set_date_object(date)
                    event.add_citation(citation.handle)
                    self.db.add_event(event, trans)
        return media

    def test_is_file_path(self) -> None:
        """A path is told from a title with slashes or a colon in it."""
        for text in (self.PATH, "C:\\a\\b.jpg", "\\\\pc\\a\\b.jpg", "/home/me/b.jpg"):
            with self.subTest(text=text):
                self.assertTrue(is_file_path(text))
        for text in ("", "Census 1900", "Births/Deaths 1900", "Will: J. Smith"):
            with self.subTest(text=text):
                self.assertFalse(is_file_path(text))

    def test_title(self) -> None:
        """The source's title is used, else a file name with a word in it."""
        cited = self._media(self.PATH, "1900 Example Census")
        self.assertEqual(media_title(self.db, cited), "1900 Example Census")
        self.assertEqual(media_title(self.db, self._media(self.PATH)), "")
        named = self._media("C:\\Pictures\\Family house.jpg")
        self.assertEqual(media_title(self.db, named), "Family house")

    def test_title_media(self) -> None:
        """An incoming file's media are described; other text is kept."""
        cited = self._media(self.PATH, "1900 Example Census")
        kept = self._media("Family house", "1900 Example Census")
        self.assertEqual(title_media(self.db), 1)
        for media, text in ((cited, "1900 Example Census"), (kept, "Family house")):
            stored = self.db.get_media_from_handle(media.handle)
            self.assertEqual(stored.get_description(), text)

    def test_years_of_a_collection(self) -> None:
        """The years a collection covers are not the record's year."""
        title = "Example, Death Certificates, 1906-1974"
        self.assertTrue(covers_years(title))
        self.assertFalse(covers_years("1900 Example Census, page 1906"))
        self.assertEqual(
            extract_year_and_clean_doctype(title), ("Example_Death_Certificates", "")
        )
        self.assertEqual(
            person_media_filename(
                None, None, title, "jpg", media_id=MediaGrampsID("O1")
            ),
            "O1-Example_Death_Certificates.jpg",
        )

    def test_record_year(self) -> None:
        """The year is that of the event, when the events agree."""
        birth, death = EventType.BIRTH, EventType.DEATH
        deaths = "Death Certificates, 1906-1974"
        for title, events, expected in (
            (deaths, [(birth, 1910), (death, 1930)], "1930"),
            (deaths, [(birth, 1910)], ""),
            (deaths, [(death, 1890)], ""),
            (deaths, [(death, 1930), (EventType.BURIAL, 1931)], ""),
            ("Birth Certificates, 1906-1914", [(birth, 1909)], "1909"),
        ):
            with self.subTest(title=title, events=events):
                media = self._media(self.PATH, title, *events)
                self.assertEqual(record_year(self.db, media, title), expected)


# ------------------------------------------------------------
#
# NumberedNameTest
#
# ------------------------------------------------------------
class NumberedNameTest(unittest.TestCase):
    """The "_2", "_3", ... names a file gets when its name is taken."""

    def test_numbered_name(self) -> None:
        """Numbered name."""
        self.assertEqual(
            numbered_name(os.path.join("pics", "I1_Smith-Census-1920.jpg"), 2),
            os.path.join("pics", "I1_Smith-Census-1920_2.jpg"),
        )

    def test_numbered_variant(self) -> None:
        """Numbered variant."""
        std = "I1_Smith_John-Census-1920.jpg"
        self.assertEqual(numbered_variant("I1_Smith_John-Census-1920_2.jpg", std), 2)
        self.assertEqual(numbered_variant("i1_smith_john-census-1920_12.JPG", std), 12)
        self.assertEqual(numbered_variant(std, std), 0)
        self.assertEqual(numbered_variant("I1_Smith_John-Census-1920_1.jpg", std), 0)
        self.assertEqual(numbered_variant("I1_Smith_John-Census-1920_2.png", std), 0)
        self.assertEqual(numbered_variant("I1_Smith_John-Census-1921_2.jpg", std), 0)
        self.assertEqual(numbered_variant("I1_Smith_John-Census-1920-2.jpg", std), 0)


# ------------------------------------------------------------
#
# PlaceFileTest
#
# ------------------------------------------------------------
class PlaceFileTest(unittest.TestCase):
    """place_file: moving a download to its name without replacing a file."""

    def setUp(self) -> None:
        """Make a temporary folder for each test."""
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base)

    def _download(self, data: bytes, *folders: str) -> str:
        """Write a downloaded file into these folders and return its path."""
        folder = os.path.join(self.base, *folders)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "download.jpg")
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def _write(self, name: str, data: bytes) -> str:
        """Write a file in the base folder and return its path."""
        path = os.path.join(self.base, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_moves_and_removes_the_cache_folder(self) -> None:
        """Moves and removes the cache folder."""
        cache = self._download(b"one", "WikiTree")
        wanted = os.path.join(self.base, "I1_Smith_John-Photo-1880.jpg")
        self.assertEqual(place_file(cache, wanted), wanted)
        self.assertTrue(os.path.isfile(wanted))
        self.assertFalse(os.path.exists(os.path.join(self.base, "WikiTree")))

    def test_two_cache_levels(self) -> None:
        """Two cache levels."""
        cache = self._download(b"one", "NARA", "12345")
        wanted = os.path.join(self.base, "I1_Smith_John-Military-1899.jpg")
        place_file(cache, wanted, cache_levels=2)
        self.assertEqual(os.listdir(self.base), ["I1_Smith_John-Military-1899.jpg"])

    def test_a_different_file_is_never_replaced(self) -> None:
        """A different file is never replaced."""
        wanted = self._write("I1_Smith_John-Photo-1880.jpg", b"older picture")
        final = place_file(self._download(b"new picture", "WikiTree"), wanted)
        self.assertEqual(
            final, os.path.join(self.base, "I1_Smith_John-Photo-1880_2.jpg")
        )
        with open(wanted, "rb") as handle:
            self.assertEqual(handle.read(), b"older picture")

    def test_the_same_file_is_reused(self) -> None:
        """The same file is reused."""
        wanted = self._write("I1_Smith_John-Photo-1880.jpg", b"same picture")
        cache = self._download(b"same picture", "WikiTree")
        self.assertEqual(place_file(cache, wanted), wanted)
        self.assertFalse(os.path.exists(cache))
        self.assertEqual(os.listdir(self.base), ["I1_Smith_John-Photo-1880.jpg"])

    def test_moves_to_another_drive(self) -> None:
        """Where a plain rename is refused, the file is copied and removed."""
        cache = self._download(b"one", "staging")
        wanted = os.path.join(self.base, "I1_Smith_John-Photo-1880.jpg")
        real_replace = os.replace

        def replace(source: str, target: str) -> None:
            """Refuse to rename out of the staging folder."""
            if "staging" in source:
                raise OSError(18, "Invalid cross-device link")
            real_replace(source, target)

        with mock.patch("os.replace", replace):
            self.assertEqual(place_file(cache, wanted), wanted)
        with open(wanted, "rb") as handle:
            self.assertEqual(handle.read(), b"one")
        self.assertEqual(os.listdir(self.base), ["I1_Smith_John-Photo-1880.jpg"])


if __name__ == "__main__":
    unittest.main()
