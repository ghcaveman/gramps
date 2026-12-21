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

"""Unit tests for translating Europeana records."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.txn import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Name, Person, Surname
from gramps.gen.gwizard import gwizardeuropeanatranslate as translate
from gramps.gen.gwizard import gwizardeuropeanatranslateworker as worker
from gramps.gen.gwizard.gwizardeuropeanamerge import (
    EuropeanaCatalogInterface,
    EuropeanaGWizard,
    EuropeanaRecordAttacher,
)
from gramps.gen.gwizard.gwizardeuropeanatranslate import (
    TRANSLATION_NOTE_TYPE,
    TranslateError,
    Translation,
    language_code,
    run_argos,
    source_language,
    translate_record,
)

HIT = {
    "id": "/1/rossi",
    "title": ["Ritratto di Luigi Rossi"],
    "dcDescription": ["Fotografia è del 1910.", "A photograph."],
    "dcDescriptionLangAware": {
        "it": ["Fotografia è del 1910."],
        "en": ["A photograph."],
    },
    "language": ["it"],
    "dataProvider": ["Archivio di Stato"],
}

# Stands in for Argos Translate: translates by upper-casing.
FAKE_PACKAGE = """
class P:
    def __init__(self, a, b): self.from_code, self.to_code = a, b
def get_installed_packages(): return [P("it", "en")]
def update_package_index(): pass
def get_available_packages(): return []
"""
FAKE_TRANSLATE = """
import os
def translate(text, source, target):
    print("library chatter")
    return text.upper() + os.environ.get("ARGOS_CHUNK_TYPE", "")
"""


# ------------------------------------------------------------
#
# TestLanguages
#
# ------------------------------------------------------------
class TestLanguages(unittest.TestCase):
    """Finding out which language a record is in."""

    def test_language_code(self) -> None:
        """Codes in any of Europeana's forms are recognized."""
        value: Any
        for value in ("it", "it-IT", "it_IT", "ita", ["it"], " IT "):
            self.assertEqual(language_code(value), "it")
        for value in ("", None, [], "mul", "def", "la"):
            self.assertEqual(language_code(value), "")

    def test_source_language(self) -> None:
        """Tagged texts count before the record's language."""
        parsed = EuropeanaCatalogInterface.parse_record({**HIT, "language": ["de"]})
        self.assertEqual(source_language(parsed, "en"), "it")
        self.assertEqual(source_language(parsed, "it"), "en")
        untagged = {"title": "Brief", "language": ["de"]}
        self.assertEqual(source_language(untagged, "en"), "de")
        self.assertEqual(source_language({"title": "Brief"}, "en"), "")


# ------------------------------------------------------------
#
# TestTranslateRecord
#
# ------------------------------------------------------------
class TestTranslateRecord(unittest.TestCase):
    """Translating a record's texts."""

    def test_only_foreign_texts_are_sent(self) -> None:
        """A text already in the target language is kept as it is."""
        runner = MagicMock(
            return_value=["Portrait of Luigi Rossi", "From 1910.", "State Archive"]
        )
        parsed = EuropeanaCatalogInterface.parse_record(HIT)
        result = translate_record(parsed, "it", "en", runner)
        runner.assert_called_once_with(
            ["Ritratto di Luigi Rossi", "Fotografia è del 1910.", "Archivio di Stato"],
            "it",
            "en",
        )
        self.assertEqual(result.title, "Portrait of Luigi Rossi")
        self.assertEqual(result.description, ["From 1910.", "A photograph."])
        self.assertEqual(result.institution, "State Archive")
        self.assertIn("Institution: State Archive", result.note_text())
        self.assertEqual(parsed["title"], "Ritratto di Luigi Rossi")

    def test_nothing_to_translate(self) -> None:
        """A record in the target language is refused without running Argos."""
        runner = MagicMock()
        with self.assertRaises(TranslateError):
            translate_record({"title": "Letter"}, "en", "en", runner)
        runner.assert_not_called()


# ------------------------------------------------------------
#
# TestRunArgos
#
# ------------------------------------------------------------
class TestRunArgos(unittest.TestCase):
    """Running Argos Translate in its own process, with a fake library."""

    def setUp(self) -> None:
        """Make a folder for a fake argostranslate package."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        env = patch.dict(os.environ, {translate.PYTHON_VARIABLE: sys.executable})
        env.start()
        self.addCleanup(env.stop)

    def _install(self, translate_code: str = FAKE_TRANSLATE) -> None:
        """Let the worker process find the fake library."""
        package = os.path.join(self.folder, "argostranslate")
        os.makedirs(package)
        for name, code in (
            ("__init__", ""),
            ("package", FAKE_PACKAGE),
            ("translate", translate_code),
        ):
            path = os.path.join(package, f"{name}.py")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(code)
        self._use({**os.environ, "PYTHONPATH": self.folder})

    def _use(self, environment: dict[str, str]) -> None:
        """Run the worker process with this environment."""
        fake = patch.object(translate, "_worker_environment", return_value=environment)
        fake.start()
        self.addCleanup(fake.stop)

    def test_translates(self) -> None:
        """Accents survive, and what the library prints does no harm."""
        self._install()
        environment = dict(os.environ)
        environment.pop(worker.CHUNK_VARIABLE, None)
        self._use({**environment, "PYTHONPATH": self.folder})
        self.assertEqual(
            run_argos(["è così", "due"], "it", "en"),
            ["È COSÌMINISBD", "DUEMINISBD"],
        )

    def test_chunk_type_chosen_by_user(self) -> None:
        """An ARGOS_CHUNK_TYPE the user set is kept."""
        self._install()
        self._use({**os.environ, "PYTHONPATH": self.folder, "ARGOS_CHUNK_TYPE": "X"})
        self.assertEqual(run_argos(["uno"], "it", "en"), ["UNOX"])

    def test_not_installed(self) -> None:
        """Without Argos Translate the user is told how to install it."""
        stub = os.path.join(self.folder, "argostranslate.py")
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write("raise ModuleNotFoundError('no', name='argostranslate')")
        self._use({**os.environ, "PYTHONPATH": self.folder})
        with self.assertRaisesRegex(TranslateError, "pip install argostranslate"):
            run_argos(["uno"], "it", "en")

    def test_no_model(self) -> None:
        """A language without a model is named."""
        self._install()
        with self.assertRaisesRegex(TranslateError, "German"):
            run_argos(["eins"], "de", "en")

    def test_library_error(self) -> None:
        """An error in the library reaches the user."""
        self._install("def translate(*args): raise RuntimeError('out of memory')")
        with self.assertRaisesRegex(TranslateError, "out of memory"):
            run_argos(["uno"], "it", "en")

    def test_wrong_python(self) -> None:
        """A GWIZARD_ARGOS_PYTHON that does not exist is named."""
        missing = os.path.join(self.folder, "missing")
        with patch.dict(os.environ, {translate.PYTHON_VARIABLE: missing}):
            with self.assertRaisesRegex(TranslateError, "no Python there"):
                run_argos(["uno"], "it", "en")

    def test_virtual_environment_folder(self) -> None:
        """GWIZARD_ARGOS_PYTHON may name a virtual environment folder."""
        python = os.path.join(self.folder, "Scripts", "python.exe")
        os.makedirs(os.path.dirname(python))
        with open(python, "w", encoding="utf-8"):
            pass
        with patch.dict(os.environ, {translate.PYTHON_VARIABLE: self.folder}):
            self.assertEqual(translate.argos_python(), python)


# ------------------------------------------------------------
#
# TestEnsureModels
#
# ------------------------------------------------------------
class TestEnsureModels(unittest.TestCase):
    """Downloading language models."""

    def _package(self, installed: list[str], available: list[str]) -> Any:
        """Return a fake argostranslate.package; pairs are like "it-en"."""

        def models(pairs: list[str]) -> list[Any]:
            """Return fake models for the pairs."""
            return [
                SimpleNamespace(
                    from_code=pair[:2],
                    to_code=pair[3:],
                    download=MagicMock(return_value=pair),
                )
                for pair in pairs
            ]

        return MagicMock(
            **{
                "get_installed_packages.return_value": models(installed),
                "get_available_packages.return_value": models(available),
            }
        )

    def _downloads(self, package: Any) -> list[str]:
        """Return the pairs that were installed."""
        return [c.args[0] for c in package.install_from_path.call_args_list]

    def test_installed_model_needs_no_network(self) -> None:
        """Nothing is requested when the model is there."""
        package = self._package(["it-en"], [])
        worker.ensure_models(package, "it", "en")
        package.update_package_index.assert_not_called()

    def test_downloads_once(self) -> None:
        """Only the missing model is downloaded."""
        package = self._package(["de-en"], ["de-en", "it-en"])
        worker.ensure_models(package, "it", "en")
        self.assertEqual(self._downloads(package), ["it-en"])

    def test_through_english(self) -> None:
        """German to Italian uses the two models with English."""
        package = self._package(["de-en"], ["de-en", "en-it"])
        worker.ensure_models(package, "de", "it")
        self.assertEqual(self._downloads(package), ["en-it"])

    def test_no_model(self) -> None:
        """A missing model is an error, with nothing downloaded."""
        package = self._package([], ["de-en"])
        with self.assertRaises(worker.NoModelError):
            worker.ensure_models(package, "de", "it")
        self.assertEqual(self._downloads(package), [])


# ------------------------------------------------------------
#
# TestTranslationNote
#
# ------------------------------------------------------------
class TestTranslationNote(unittest.TestCase):
    """Keeping a translation in the tree."""

    def setUp(self) -> None:
        """Make a tree with one invented person."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)
        person = Person()
        name = Name()
        name.set_first_name("Luigi")
        surname = Surname()
        surname.set_surname("Rossi")
        name.add_surname(surname)
        person.set_primary_name(name)
        with DbTxn("Add Person", self.db) as trans:
            self.handle = self.db.add_person(person, trans)
        self.parsed = EuropeanaCatalogInterface.parse_record(HIT)
        self.translation = Translation(
            "it", "en", "Portrait of Luigi Rossi", ["Photograph."]
        )

    def _notes(self, db: Any, citation: Any) -> list[Any]:
        """Return the citation's notes."""
        return [db.get_note_from_handle(h) for h in citation.get_note_list()]

    def test_note_is_added_beside_the_original(self) -> None:
        """The source and the original note keep the record's own words."""
        attacher = EuropeanaRecordAttacher(self.db, session=MagicMock())
        result = attacher.attach_record(
            self.handle, self.parsed, translation=self.translation
        )
        self.assertTrue(result.translation_added)
        citation = self.db.get_citation_from_handle(result.citation_handle)
        original, translated = self._notes(self.db, citation)
        self.assertIn("Fotografia", original.get())
        self.assertEqual(translated.get_type().xml_str(), TRANSLATION_NOTE_TYPE)
        self.assertIn("Portrait of Luigi Rossi", translated.get())
        self.assertIn("Italian", translated.get())
        source = self.db.get_source_from_handle(citation.get_reference_handle())
        self.assertEqual(source.get_title(), "Ritratto di Luigi Rossi")

    def test_added_later_but_only_once(self) -> None:
        """A record attached before can get its translation, once."""
        attacher = EuropeanaRecordAttacher(self.db, session=MagicMock())
        first = attacher.attach_record(self.handle, self.parsed)
        self.assertFalse(first.translation_added)
        for expected in (True, False):
            result = attacher.attach_record(
                self.handle, self.parsed, translation=self.translation
            )
            self.assertEqual(result.citation_handle, first.citation_handle)
            self.assertEqual(result.translation_added, expected)
        citation = self.db.get_citation_from_handle(first.citation_handle)
        self.assertEqual(len(citation.get_note_list()), 2)

    def test_merge_window_gets_the_translation(self) -> None:
        """The record loaded for merging has the translation note too."""
        wizard = EuropeanaGWizard(self.db)
        wizard.connect(
            query="Luigi Rossi",
            hits=[HIT],
            translations={"/1/rossi": self.translation},
        )
        wizard.load()
        self.addCleanup(wizard.close)
        source_db = wizard.context["source_db"]
        citation = next(source_db.iter_citations())
        self.assertIn(
            "Portrait of Luigi Rossi", self._notes(source_db, citation)[-1].get()
        )


if __name__ == "__main__":
    unittest.main()
