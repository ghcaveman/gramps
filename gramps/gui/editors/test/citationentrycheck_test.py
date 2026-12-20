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


"""Tests for the checks made when citations, sources and repositories are saved."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from types import SimpleNamespace
from typing import Any, Callable
from unittest import mock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import (
    Address,
    Citation,
    Note,
    RepoRef,
    Repository,
    RepositoryType,
    Source,
    StyledText,
    StyledTextTag,
    StyledTextTagType,
)
from gramps.gui.editors import citationentrydialog
from gramps.gui.editors.citationentrycheck import (
    EntryIssue,
    citation_issues,
    new_issues,
    repository_issues,
    repository_names,
    source_issues,
    strip_styledtext,
    tidy_source,
)
from gramps.gui.editors.citationentrydialog import EntryDecision, review_entry
from gramps.gui.editors.displaytabs import CitationEmbedList, NoteTab
from gramps.gui.editors.editcitation import EditCitation
from gramps.gui.editors.editnote import EditNote
from gramps.gui.editors.editreporef import EditRepoRef
from gramps.gui.editors.editrepository import EditRepository
from gramps.gui.editors.editsource import EditSource
import gramps.gui.plug.report  # noqa: F401 (loaded with the real widgets)
from gramps.plugins.tool.test import gwizard_gtk_fakes

# The GWizard dialogs must be imported with the fake widgets in place, as their
# own tests need; everything imported above keeps the real ones.
gwizard_gtk_fakes.install()
from gramps.plugins.tool.gw_repoconsolidatedialog import build_repo_consolidate_rows
from gramps.plugins.tool.gw_unpackcitationsdialog import (
    plan_unpack_conflated_citations,
)
from gramps.plugins.tool.gwizardcitationrepairengine import (
    GWizardCitationRepairEngine,
)

gwizard_gtk_fakes.uninstall()

PASTED = (
    '"Ohio, Births, 1841-2003," database, FamilySearch '
    "(https://familysearch.org/ark:/61903/1:1:ABCD-123 : 3 May 2020), "
    "Entry for John Smith, 1910."
)


# ------------------------------------------------------------
#
# EntryCheckTestCase
#
# ------------------------------------------------------------
class EntryCheckTestCase(unittest.TestCase):
    """A database in memory, with helpers to add records and make fixes."""

    def setUp(self) -> None:
        """Open an empty database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")
        self.addCleanup(self.db.close)

    def add(self, obj: Any) -> Any:
        """Add a record and return it."""
        kind = obj.__class__.__name__.lower()
        with DbTxn("add", self.db) as trans:
            getattr(self.db, "add_" + kind)(obj, trans)
        return obj

    def repository(self, name: str) -> Repository:
        """Add a repository with this name."""
        repo = Repository()
        repo.set_name(name)
        return self.add(repo)

    def source(self, title: str, repo: Repository | None = None) -> Source:
        """Return a source that is not saved yet."""
        source = Source()
        source.set_title(title)
        if repo is not None:
            ref = RepoRef()
            ref.set_reference_handle(repo.get_handle())
            source.add_repo_reference(ref)
        return source

    def citation(self, title: str, page: str, note: str = "") -> Citation:
        """Return a citation, not saved yet, of a saved source."""
        citation = Citation()
        citation.set_reference_handle(self.add(self.source(title)).get_handle())
        citation.set_page(page)
        if note:
            obj = Note()
            obj.set(note)
            citation.add_note(self.add(obj).get_handle())
        return citation

    def fix(self, obj: Any, issues: list[EntryIssue]) -> Any:
        """Save a record with every ticked fix, and return the saved version."""
        kind = obj.__class__.__name__.lower()
        with DbTxn("save", self.db) as trans:
            getattr(self.db, "add_" + kind)(obj, trans)
            for issue in issues:
                if issue.fix is not None and issue.ticked:
                    issue.fix(self.db, trans, obj.get_handle())
        return getattr(self.db, "get_%s_from_handle" % kind)(obj.get_handle())

    def codes(self, issues: list[EntryIssue]) -> list[str]:
        """Return the issue codes."""
        return [issue.code for issue in issues]

    def note_texts(self, citation: Citation) -> list[str]:
        """Return the text of a citation's notes."""
        return [
            self.db.get_note_from_handle(handle).get()
            for handle in citation.get_note_list()
        ]


# ------------------------------------------------------------
#
# CitationIssuesTest
#
# ------------------------------------------------------------
class CitationIssuesTest(EntryCheckTestCase):
    """Volume/Page, date, confidence and duplicates."""

    def test_good_citation(self) -> None:
        """A complete citation raises nothing."""
        citation = self.citation("1900 United States Federal Census", "Sheet 4B")
        self.assertEqual(citation_issues(self.db, citation), [])

    def test_plain_source_may_have_no_page(self) -> None:
        """An interview, say, has no page; that is not a problem."""
        self.assertEqual(
            citation_issues(self.db, self.citation("Interview with Mary", "")), []
        )

    def test_url_and_access_date(self) -> None:
        """The address goes to a note and the access date to the date."""
        citation = self.citation(
            "1900 United States Federal Census",
            "Sheet 4B, https://example.com/r/1, accessed 3 May 2020",
        )
        issues = citation_issues(self.db, citation)
        self.assertEqual(self.codes(issues), ["page-mixed"])
        saved = self.fix(citation, issues)
        self.assertEqual(saved.get_page(), "Sheet 4B")
        self.assertEqual(saved.get_date_object().get_ymd(), (2020, 5, 3))
        self.assertEqual(self.note_texts(saved), ["https://example.com/r/1"])

    def test_access_date_kept_when_dated(self) -> None:
        """An access date is not lost when the citation has a date already."""
        citation = self.citation(
            "1900 United States Federal Census", "Sheet 4B, accessed 3 May 2020"
        )
        citation.get_date_object().set_yr_mon_day(1900, 6, 1)
        saved = self.fix(citation, citation_issues(self.db, citation))
        self.assertEqual(saved.get_page(), "Sheet 4B")
        self.assertEqual(saved.get_date_object().get_year(), 1900)
        self.assertEqual(self.note_texts(saved), ["accessed 3 May 2020"])

    def test_month_first_access_date(self) -> None:
        """The year of "May 3, 2020" is not left behind."""
        citation = self.citation(
            "Book", "p. 5, https://example.com/r/1, accessed May 3, 2020"
        )
        saved = self.fix(citation, citation_issues(self.db, citation))
        self.assertEqual(saved.get_page(), "p. 5")
        self.assertEqual(saved.get_date_object().get_ymd(), (2020, 5, 3))

    def test_several_urls(self) -> None:
        """Every address is moved, not only the first."""
        citation = self.citation("Book", "p. 5 https://a.example/1 https://b.example/2")
        saved = self.fix(citation, citation_issues(self.db, citation))
        self.assertEqual(saved.get_page(), "p. 5")
        self.assertEqual(
            self.note_texts(saved), ["https://a.example/1, https://b.example/2"]
        )

    def test_pasted_citation(self) -> None:
        """A whole citation pasted in keeps its entry and its full text."""
        citation = self.citation("Ohio, Births, 1841-2003", PASTED)
        saved = self.fix(citation, citation_issues(self.db, citation))
        self.assertEqual(saved.get_page(), "Entry for John Smith, 1910")
        self.assertEqual(saved.get_date_object().get_ymd(), (2020, 5, 3))
        self.assertEqual(self.note_texts(saved), [PASTED])

    def test_detail_before_the_address_stays(self) -> None:
        """ "Sheet 4B (address : date), line 14" is not a pasted citation."""
        citation = self.citation(
            "1900 United States Federal Census",
            "Sheet 4B (https://example.com/r/1 : 3 May 2020), line 14",
        )
        saved = self.fix(citation, citation_issues(self.db, citation))
        self.assertEqual(saved.get_page(), "Sheet 4B, line 14")
        self.assertEqual(saved.get_date_object().get_ymd(), (2020, 5, 3))
        self.assertEqual(self.note_texts(saved), ["https://example.com/r/1"])

    def test_page_from_note(self) -> None:
        """An empty page is filled from the citation's note."""
        citation = self.citation("Find a Grave Index", "", "Memorial ID 12345")
        issues = citation_issues(self.db, citation)
        self.assertEqual(self.codes(issues), ["page-from-note"])
        self.assertEqual(self.fix(citation, issues).get_page(), "Memorial ID 12345")

    def test_warnings(self) -> None:
        """Pages that need a person are pointed out, not changed."""
        cases = (
            ("1900 United States Federal Census", "", "page-detail"),
            ("Parish book", "of the parish, 1850", "page-fragment"),
            ("Parish book", "Births Index", "page-source-text"),
        )
        for title, page, code in cases:
            with self.subTest(page=page):
                issues = citation_issues(self.db, self.citation(title, page))
                self.assertEqual(self.codes(issues), [code])
                self.assertIsNone(issues[0].fix)

    def test_tree_confidence(self) -> None:
        """An online tree gets Low; a level chosen by hand is not ticked."""
        citation = self.citation("FamilySearch Family Tree", "Person ID ABCD-123")
        issues = citation_issues(self.db, citation)
        self.assertEqual(self.codes(issues), ["confidence"])
        self.assertTrue(issues[0].ticked)
        citation.set_confidence_level(Citation.CONF_HIGH)
        self.assertFalse(citation_issues(self.db, citation)[0].ticked)
        citation.set_confidence_level(Citation.CONF_NORMAL)
        saved = self.fix(citation, issues)
        self.assertEqual(saved.get_confidence_level(), Citation.CONF_LOW)

    def test_duplicate(self) -> None:
        """An identical citation of the same source is offered instead."""
        first = self.citation("Parish book", "p. 5")
        second = Citation()
        second.set_reference_handle(first.get_reference_handle())
        second.set_page("p. 5")
        self.add(first)
        issues = citation_issues(self.db, second)
        self.assertEqual(self.codes(issues), ["duplicate"])
        self.assertEqual(issues[0].existing.get_handle(), first.get_handle())
        self.assertEqual(citation_issues(self.db, first), [])
        second.set_page("p. 6")
        self.assertEqual(citation_issues(self.db, second), [])


# ------------------------------------------------------------
#
# SourceIssuesTest
#
# ------------------------------------------------------------
class SourceIssuesTest(EntryCheckTestCase):
    """Title, repository and duplicates."""

    def test_good_source(self) -> None:
        """A plain title with a repository raises nothing."""
        repo = self.repository("County Archive")
        self.assertEqual(
            source_issues(self.db, self.source("Parish register", repo)), []
        )

    def test_mixed_title(self) -> None:
        """The repository and page are taken out of the title."""
        source = self.source("Ancestry.com; 1900 US Census; page 7")
        issues = source_issues(self.db, source)
        self.assertEqual(self.codes(issues), ["title-mixed"])
        saved = self.fix(source, issues)
        self.assertEqual(saved.get_title(), "1900 US Census")
        self.assertIn("page 7", saved.get_publication_info())
        (ref,) = saved.get_reporef_list()
        repo = self.db.get_repository_from_handle(ref.ref)
        self.assertEqual(repo.get_name(), "Ancestry.com")

    def test_repository_suggested(self) -> None:
        """A source with no repository gets the one its title points to."""
        source = self.source("U.S., City Directories, 1822-1995")
        issues = source_issues(self.db, source)
        self.assertEqual(self.codes(issues), ["repository-missing"])
        (ref,) = self.fix(source, issues).get_reporef_list()
        self.assertEqual(
            self.db.get_repository_from_handle(ref.ref).get_name(), "Ancestry.com"
        )

    def test_repository_unknown(self) -> None:
        """With nothing to go on it is only a warning."""
        (issue,) = source_issues(self.db, self.source("Family Bible"))
        self.assertEqual(issue.code, "repository-missing")
        self.assertIsNone(issue.fix)

    def test_not_a_title(self) -> None:
        """File names, addresses and blanks are not titles."""
        repo = self.repository("County Archive")
        for title, code in (
            ("scan001.jpg", "title-not-title"),
            ("https://example.com/x", "title-not-title"),
            ("", "title-blank"),
        ):
            with self.subTest(title=title):
                self.assertIn(
                    code,
                    self.codes(source_issues(self.db, self.source(title, repo))),
                )

    def test_duplicate(self) -> None:
        """The same collection is found; another year or event is not."""
        repo = self.repository("Ancestry.com")
        first = self.add(self.source("1900 United States Federal Census", repo))
        for title, same in (
            ("1900 United States Federal Census", True),
            ("1910 United States Federal Census", False),
            ("Ohio Births", False),
        ):
            with self.subTest(title=title):
                found = [
                    issue.existing.get_handle()
                    for issue in source_issues(self.db, self.source(title, repo))
                    if issue.code == "duplicate"
                ]
                self.assertEqual(found, [first.get_handle()] if same else [])

    def test_tidy(self) -> None:
        """Stray spaces go without asking."""
        source = self.source("  Parish   register ")
        source.set_author(" Smith ")
        tidy_source(source)
        self.assertEqual(source.get_title(), "Parish register")
        self.assertEqual(source.get_author(), "Smith")


# ------------------------------------------------------------
#
# RepositoryIssuesTest
#
# ------------------------------------------------------------
class RepositoryIssuesTest(EntryCheckTestCase):
    """Standard names, details, address and duplicates."""

    def unsaved(self, name: str) -> Repository:
        """Return a repository that is not saved yet."""
        repo = Repository()
        repo.set_name(name)
        return repo

    def test_local_repository(self) -> None:
        """A repository not on the list raises nothing."""
        self.assertEqual(
            repository_issues(self.db, self.unsaved("Smith Attic Boxes")), []
        )

    def test_standard_name(self) -> None:
        """Another spelling of a well-known name is replaced."""
        other = self.repository("My Shelf")
        repo = self.unsaved("ancestry")
        issues = repository_issues(self.db, repo)
        self.assertEqual(self.codes(issues), ["name-standard"])
        saved = self.fix(repo, issues)
        self.assertEqual(saved.get_name(), "Ancestry.com")
        self.assertEqual(saved.get_type().value, RepositoryType.WEBSITE)
        self.assertEqual(len(saved.get_url_list()), 1)
        same = self.db.get_repository_from_handle(other.get_handle())
        self.assertEqual(same.serialize(), other.serialize())

    def test_details(self) -> None:
        """The standard name alone still gets its type and website."""
        repo = self.unsaved("FamilySearch")
        issues = repository_issues(self.db, repo)
        self.assertEqual(self.codes(issues), ["details-missing"])
        self.assertEqual(repo.get_url_list(), [])  # checking changes nothing
        self.assertEqual(
            repository_issues(self.db, self.fix(repo, issues)),
            [],
        )

    def test_similar_name_is_not_ticked(self) -> None:
        """A name that is merely close is left for the user."""
        (issue,) = repository_issues(self.db, self.unsaved("Family Serch"))
        self.assertEqual(issue.code, "name-similar")
        self.assertFalse(issue.ticked)

    def test_duplicate(self) -> None:
        """A repository already there is found however it is written."""
        first = self.repository("Ancestry.com")
        issues = repository_issues(self.db, self.unsaved("www.ancestry.com"))
        self.assertEqual(issues[0].code, "duplicate")
        self.assertEqual(issues[0].existing.get_handle(), first.get_handle())

    def test_address_repeats_name(self) -> None:
        """An address that is only the name is removed."""
        repo = self.unsaved("County Archive")
        address = Address()
        address.set_street("The County Archive")
        repo.add_address(address)
        issues = repository_issues(self.db, repo)
        self.assertEqual(self.codes(issues), ["address-name"])
        self.assertEqual(self.fix(repo, issues).get_address_list(), [])

    def test_names_offered(self) -> None:
        """The completion list has the tree's names and the standard ones."""
        self.repository("Smith Attic Boxes")
        names = repository_names(self.db)
        self.assertIn("Smith Attic Boxes", names)
        self.assertIn("FamilySearch", names)


# ------------------------------------------------------------
#
# AgreesWithCitationFixTest
#
# ------------------------------------------------------------
class AgreesWithCitationFixTest(EntryCheckTestCase):
    """Once the fixes are made, Citation Fix has nothing left to suggest."""

    def test_nothing_left(self) -> None:
        """Run the tool's own plans over records saved with their fixes."""
        repo = Repository()
        repo.set_name("ancestry")
        self.fix(repo, repository_issues(self.db, repo))
        for title, page in (
            ("Ancestry.com; 1900 US Census; page 7", "Sheet 4B, https://a.example/1"),
            ("Ohio, Births, 1841-2003", PASTED),
            ('"Maine Marriage Index," database, FamilySearch', "image 12"),
        ):
            source = self.source(title)
            source = self.fix(source, source_issues(self.db, source))
            citation = Citation()
            citation.set_reference_handle(source.get_handle())
            citation.set_page(page)
            self.fix(citation, citation_issues(self.db, citation))
        engine = GWizardCitationRepairEngine()
        self.assertEqual(engine.plan_unpack_conflated_sources(self.db), [])
        self.assertEqual(engine.plan_exact_citation_reuse(self.db), [])
        self.assertEqual(plan_unpack_conflated_citations(self.db), [])
        self.assertEqual(
            [r for r in build_repo_consolidate_rows(self.db) if r["hint_target"]], []
        )


# ------------------------------------------------------------
#
# ReviewEntryTest
#
# ------------------------------------------------------------
class ReviewEntryTest(unittest.TestCase):
    """When the window is shown, without showing it."""

    def review(self, now: list[str], before: list[str] | None) -> tuple[Any, bool]:
        """Return the decision and whether the window was opened."""
        results = {
            "new": [EntryIssue(code, code) for code in now],
            "old": [EntryIssue(code, code) for code in before or []],
        }
        with mock.patch.object(citationentrydialog, "EntryCheckDialog") as dialog:
            dialog.return_value.decide.return_value = EntryDecision(save=False)
            decision = review_entry(
                mock.Mock(),
                "new",
                None if before is None else "old",
                lambda _db, obj: results[obj],
            )
        return decision, dialog.called

    def test_shown_only_for_new_problems(self) -> None:
        """Problems the record already had are not raised again."""
        self.assertEqual(self.review([], None)[1], False)
        self.assertEqual(self.review(["a"], None)[1], True)
        self.assertEqual(self.review(["a"], ["a"])[1], False)
        self.assertEqual(self.review(["a", "b"], ["a"])[1], True)

    def test_new_issues(self) -> None:
        """Only the issue that was not there before is returned."""
        first, second = EntryIssue("a", "x"), EntryIssue("a", "y")
        self.assertEqual(new_issues([first, second], [first]), [second])

    def test_failed_check_still_saves(self) -> None:
        """An error in a check does not stop the save."""
        with self.assertLogs(citationentrydialog.LOG, "ERROR"):
            decision = review_entry(
                mock.Mock(), "new", None, mock.Mock(side_effect=ValueError)
            )
        self.assertTrue(decision.save)


# ------------------------------------------------------------
#
# EditorSaveTest
#
# ------------------------------------------------------------
class EditorSaveTest(EntryCheckTestCase):
    """Each editor's save, with the user's answer supplied."""

    def editor(self, cls: Any, obj: Any) -> Any:
        """Return an editor with its data but no window."""
        editor = cls.__new__(cls)
        editor.db = self.db
        editor.obj = editor.source = obj
        editor.original = None
        editor.window = None
        editor.ok_button = mock.Mock()
        editor.callback = mock.Mock()
        editor.update = mock.Mock()
        editor._do_close = mock.Mock()
        editor.close = mock.Mock()
        editor.source_ref = RepoRef()
        kind = obj.__class__.__name__.lower()
        editor.get_from_gramps_id = getattr(self.db, "get_%s_from_gramps_id" % kind)
        editor.get_from_handle = getattr(self.db, "get_%s_from_handle" % kind)
        return editor

    def save(self, editor: Any, decision: EntryDecision) -> None:
        """Press OK and give this answer."""
        module = editor.__class__.__module__ + ".review_entry"
        with mock.patch(module, return_value=decision):
            if isinstance(editor, EditRepoRef):
                editor.ok_clicked(None)
            else:
                editor.save()

    def records(self) -> list[tuple[Any, Any, Callable[[], int]]]:
        """Return an editor class, a new record and its counter, for each form."""
        repo = Repository()
        repo.set_name("County Archive")
        shared = Repository()
        shared.set_name("County Library")
        return [
            (EditSource, self.source("Book"), self.db.get_number_of_sources),
            (EditRepository, repo, self.db.get_number_of_repositories),
            (EditRepoRef, shared, self.db.get_number_of_repositories),
            (
                EditCitation,
                self.citation("Register", "p. 5"),
                self.db.get_number_of_citations,
            ),
        ]

    def test_keep_editing(self) -> None:
        """Nothing is saved and the window stays open."""
        for cls, obj, count in self.records():
            with self.subTest(editor=cls.__name__):
                before = count()
                editor = self.editor(cls, obj)
                self.save(editor, EntryDecision(save=False))
                self.assertEqual(count(), before)
                editor._do_close.assert_not_called()
                editor.close.assert_not_called()

    def test_save_with_fix(self) -> None:
        """The fix is made in the same undo step as the save."""
        for cls, obj, count in self.records():
            with self.subTest(editor=cls.__name__):
                before = count()
                fix = mock.Mock()
                self.save(self.editor(cls, obj), EntryDecision(fixes=[fix]))
                self.assertEqual(count(), before + 1)
                fix.assert_called_once_with(self.db, mock.ANY, obj.get_handle())
                self.db.undo()
                self.assertEqual(count(), before)

    def test_use_existing(self) -> None:
        """The record in the tree is passed on and the new one dropped."""
        for cls, obj, count in self.records():
            with self.subTest(editor=cls.__name__):
                before = count()
                existing = mock.Mock()
                existing.get_handle.return_value = existing.handle = "H1"
                editor = self.editor(cls, obj)
                self.save(editor, EntryDecision(save=False, existing=existing))
                self.assertEqual(count(), before)
                if cls is EditRepoRef:
                    ((ref, passed),) = editor.update.call_args.args
                    self.assertEqual((ref.ref, passed), ("H1", existing))
                else:
                    expected = "H1" if cls is EditCitation else existing
                    editor.callback.assert_called_once_with(expected)

    def test_note(self) -> None:
        """A note is trimmed, and one with only spaces is not saved."""
        for text, saved in (("  Text \n", "Text"), (" \n ", None)):
            with self.subTest(text=text):
                before = self.db.get_number_of_notes()
                note = Note()
                editor = self.editor(EditNote, note)
                editor.extratype = None
                editor.texteditor = mock.Mock()
                editor.texteditor.get_text.return_value = StyledText(text)
                with mock.patch("gramps.gui.editors.editnote.ErrorDialog") as error:
                    editor.save()
                self.assertEqual(error.called, saved is None)
                self.assertEqual(
                    self.db.get_number_of_notes() - before, 0 if saved is None else 1
                )
                if saved:
                    self.assertEqual(
                        self.db.get_note_from_handle(note.get_handle()).get(), saved
                    )


# ------------------------------------------------------------
#
# ListTabTest
#
# ------------------------------------------------------------
class ListTabTest(unittest.TestCase):
    """The note and citation tabs list each record once."""

    def test_no_repeats(self) -> None:
        """Adding a record already listed changes nothing."""
        tabs: list[tuple[Any, Any]] = [
            (CitationEmbedList, "H1"),
            (NoteTab, SimpleNamespace(handle="H1")),
        ]
        for cls, value in tabs:
            with self.subTest(tab=cls.__name__):
                data = ["H1"]
                tab = mock.Mock()
                tab.get_data.return_value = data
                cls.add_callback(tab, value)
                self.assertEqual(data, ["H1"])
                tab.rebuild.assert_not_called()

    def test_strip_styledtext(self) -> None:
        """Formatting stays on the same words when blank space is removed."""
        bold = StyledTextTag(StyledTextTagType.BOLD, True, [(0, 7)])
        result = strip_styledtext(StyledText("  Smith family \n", [bold]))
        self.assertEqual(result.get_string(), "Smith family")
        self.assertEqual(result.get_tags()[0].ranges, [(0, 5)])


if __name__ == "__main__":
    unittest.main()
