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
Checks made when a citation, source or repository is saved from its editor.

GWizard Citation Fix cleans these problems up afterwards. The checks here use
the same rules, so the editors and the tool never disagree, and the fixes are
made by the tool's own code. There is no user interface in this module; see
``citationentrydialog.py`` for that.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import difflib
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbReadBase, DbWriteBase
from gramps.gen.lib import (
    Citation,
    Repository,
    Source,
    StyledText,
    StyledTextTag,
)
from gramps.gen.types import CitationHandle, RepositoryHandle, SourceHandle
from gramps.plugins.tool.gw_goldstandardrepos import GoldStandardRepositories
from gramps.plugins.tool.gwizardcitationrepairengine import (
    GWizardCitationRepairEngine,
)
from gramps.plugins.tool.gwizardcitationreport import (
    _citation_detail_category,
    _citation_has_expected_detail,
    _page_is_fragment,
    _page_looks_like_source_text,
    kind_of_non_title,
)
from gramps.plugins.tool.gwizardcitationshared import (
    build_family_titles,
    build_title_repo_index,
    closest_golden_name,
    extract_access_date,
    extract_note_entry,
    extract_pasted_entry,
    extract_url,
    golden_repository_for,
    normalize_repo_name,
    normalize_source_title,
    note_text,
    parse_citation_date,
    same_collection_titles,
    suggest_repository,
)

_ = glocale.translation.sgettext

# Makes one fix to a record that has just been saved: (database, transaction,
# handle of the record, which may be a citation, a source or a repository).
FixFunction = Callable[[DbWriteBase, Any, Any], Any]

# The attribute names that Citation Fix gives a citation (Genealogical Proof
# Standard). Like the tool's, these are stored untranslated.
GPS_ATTRIBUTE_TYPES = ("Source Type", "Information Type", "Evidence Type")


# ------------------------------------------------------------
#
# EntryIssue
#
# ------------------------------------------------------------
@dataclass
class EntryIssue:
    """
    One problem found in a record that is about to be saved.

    ``fix`` corrects it, ``existing`` is the record already in the tree that
    this one repeats. An issue with neither is only a warning. ``ticked`` is
    False for a fix that is a guess, so the user has to choose it.
    """

    code: str
    text: str
    fix: FixFunction | None = None
    existing: Any = None
    ticked: bool = True


def new_issues(now: list[EntryIssue], before: list[EntryIssue]) -> list[EntryIssue]:
    """
    Return the issues the user's edit caused, leaving out those already there.

    Old problems are for Citation Fix: adding a note to an imported citation
    should not bring up everything else that is wrong with it.
    """
    known = {(issue.code, issue.text) for issue in before}
    return [issue for issue in now if (issue.code, issue.text) not in known]


# ------------------------------------------------------------
#
# Stray spaces
#
# ------------------------------------------------------------
def tidy_text(text: str | None) -> str:
    """Return one-line text with the spaces collapsed and trimmed."""
    return " ".join((text or "").split())


def strip_styledtext(styled: StyledText) -> StyledText:
    """Return the text without blank space around it, keeping its formatting."""
    plain = styled.get_string()
    text = plain.strip()
    offset = len(plain) - len(plain.lstrip())
    tags = []
    for tag in styled.get_tags():
        ranges = [
            (max(start - offset, 0), min(end - offset, len(text)))
            for start, end in tag.ranges
        ]
        ranges = [(start, end) for start, end in ranges if start < end]
        if ranges:
            tags.append(StyledTextTag(int(tag.name), tag.value, ranges))
    return StyledText(text, tags)


def tidy_citation(citation: Citation) -> None:
    """Remove stray spaces from a citation's Volume/Page."""
    citation.set_page(tidy_text(citation.get_page()))


def tidy_source(source: Source) -> None:
    """Remove stray spaces from a source's text fields."""
    source.set_title(tidy_text(source.get_title()))
    source.set_author(tidy_text(source.get_author()))
    source.set_publication_info(tidy_text(source.get_publication_info()))
    source.set_abbreviation(tidy_text(source.get_abbreviation()))


def tidy_repository(repository: Repository) -> None:
    """Remove stray spaces from a repository's name."""
    repository.set_name(tidy_text(repository.get_name()))


# ------------------------------------------------------------
#
# Citations
#
# ------------------------------------------------------------
def _note_texts(db: DbReadBase, citation: Citation) -> list[str]:
    """Return the text of each of a citation's notes."""
    texts = []
    for handle in citation.get_note_list():
        note = db.get_note_from_handle(handle)
        if note is not None:
            texts.append(note_text(note).strip())
    return texts


def _split_page(page: str, has_date: bool) -> tuple[str, str, str]:
    """
    Separate a Volume/Page from a web address and access date typed into it.

    Returns ``(page, date, note)``. The date is empty when the citation has
    one already or it cannot be read; it is then kept in the note, so nothing
    typed is lost. All three are unchanged or empty when there is nothing to
    separate.
    """
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_unpackcitationsdialog import _clean_page_field

    # A whole citation pasted from a website, '"Title," database, FamilySearch
    # (https://... : date), Entry for Jane Doe, 1910.': keep the entry as the
    # page and the full text as a note.
    entry = extract_pasted_entry(page)
    if entry:
        found = extract_access_date(page, allow_timestamp=True)
        usable = not has_date and parse_citation_date(found) is not None
        return entry, found if usable else "", page

    found = extract_access_date(page)
    usable = not has_date and parse_citation_date(found) is not None
    rest = page
    urls: list[str] = []
    while url := extract_url(rest):
        urls.append(url)
        rest = _clean_page_field(rest, url, found)
    if not urls and not found:
        return page, "", ""
    rest = _clean_page_field(rest, "", found)
    notes = list(urls)
    if found and not usable:
        # Not translated: "accessed" is how the tool recognises the date.
        notes.append("accessed %s" % found)
    return rest, found if usable else "", ", ".join(notes)


def _recover_page(notes: str) -> str:
    """Return the record detail given in a citation's notes, or ""."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_unpackcitationsdialog import (
        _note_entry_detail,
        _note_identifier_detail,
    )

    return (
        extract_note_entry(notes)
        or _note_entry_detail(notes)
        or _note_identifier_detail(notes)
    )


def _unpack_fix(page: str, date: str = "", note: str = "") -> FixFunction:
    """Return the fix that writes unpacked text into a citation."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_unpackcitationsdialog import apply_unpack_citation

    def fix(db: DbWriteBase, trans: Any, handle: CitationHandle) -> None:
        """Write the page, date and note."""
        apply_unpack_citation(
            db,
            trans,
            handle,
            page=page,
            date=date,
            notes=note,
            clear_page=not page,
        )

    return fix


def _confidence_issue(title: str, page: str, notes: str, level: int) -> list[Any]:
    """Return an issue when the confidence is high for this kind of source."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_citationattributesdialog import (
        limit_quay_to_current,
        suggest_citation_attributes,
    )

    hint = suggest_citation_attributes(title, page, notes, level)
    lower = limit_quay_to_current(hint["quay"], level)
    if not lower:
        return []
    target = int(lower[0])
    names = {
        Citation.CONF_VERY_LOW: _("Very Low"),
        Citation.CONF_LOW: _("Low"),
        Citation.CONF_NORMAL: _("Normal"),
        Citation.CONF_HIGH: _("High"),
    }

    def fix(db: DbWriteBase, trans: Any, handle: CitationHandle) -> None:
        """Lower the confidence."""
        citation = db.get_citation_from_handle(handle)
        citation.set_confidence_level(target)
        db.commit_citation(citation, trans)

    return [
        EntryIssue(
            "confidence",
            _("Lower the confidence to {level}, usual for this kind of source.").format(
                level=names[target]
            ),
            fix,
            # Normal is only the default; anything higher was chosen.
            ticked=level == Citation.CONF_NORMAL,
        )
    ]


def _expected_detail_text(category: str) -> str:
    """Return the example shown when a citation lacks its record detail."""
    examples = {
        "tree": _("'Person ID ABCD-123' or 'Entry for' and the name"),
        "memorial": _("'Memorial ID' and its number"),
        "census": _("the sheet or page, enumeration district (ED) or image"),
        "death_certificate": _("'Certificate No.' and its number"),
        "familysearch": _("'Entry for' and the name"),
        "index": _("the page, image, certificate or entry"),
    }
    return _("Volume/Page does not say where the record is: give {example}.").format(
        example=examples[category]
    )


def find_same_citation(db: DbReadBase, citation: Citation) -> Citation | None:
    """Return another citation that is identical in every field, or None."""
    key = GWizardCitationRepairEngine._citation_key(citation)
    source_handle = citation.get_reference_handle()
    for _class, handle in db.find_backlink_handles(source_handle, ["Citation"]):
        other = db.get_citation_from_handle(handle)
        if (
            other is not None
            and other.get_handle() != citation.get_handle()
            and GWizardCitationRepairEngine._citation_key(other) == key
        ):
            return other
    return None


def citation_issues(db: DbReadBase, citation: Citation) -> list[EntryIssue]:
    """Return the problems Citation Fix would find in this citation."""
    source_handle = citation.get_reference_handle()
    source = db.get_source_from_handle(source_handle) if source_handle else None
    if source is None:
        return []
    issues: list[EntryIssue] = []

    same = find_same_citation(db, citation)
    if same is not None:
        issues.append(
            EntryIssue(
                "duplicate",
                _("Citation {gramps_id} is identical to this one.").format(
                    gramps_id=same.get_gramps_id()
                ),
                existing=same,
            )
        )

    title = str(source.get_title() or "")
    typed = tidy_text(citation.get_page())
    texts = _note_texts(db, citation)
    page, date, note = _split_page(typed, not citation.get_date_object().is_empty())
    if note or date:
        changes = [
            (
                _("Volume/Page becomes '{page}'").format(page=page)
                if page
                else _("Volume/Page is cleared")
            )
        ]
        if date:
            changes.append(_("the date is set to {date}").format(date=date))
        if note:
            changes.append(_("a note keeps '{text}'").format(text=note))
        issues.append(
            EntryIssue(
                "page-mixed",
                _(
                    "Move web address or access date out of Volume/Page: {changes}."
                ).format(changes="; ".join(changes)),
                _unpack_fix(page, date, note),
            )
        )
        texts.append(note)
    if not page:
        page = _recover_page("\n".join(texts))
        if page:
            issues.append(
                EntryIssue(
                    "page-from-note",
                    _("Set Volume/Page to '{page}', found in the note.").format(
                        page=page
                    ),
                    _unpack_fix(page),
                )
            )

    if _page_is_fragment(page):
        issues.append(
            EntryIssue(
                "page-fragment",
                _("Volume/Page '{page}' looks cut off at the start.").format(page=page),
            )
        )
    elif _page_looks_like_source_text(page):
        issues.append(
            EntryIssue(
                "page-source-text",
                _(
                    "Volume/Page '{page}' reads like the title of a collection, "
                    "which belongs in the source."
                ).format(page=page),
            )
        )
    else:
        category = _citation_detail_category(title)
        if category and not _citation_has_expected_detail(category, page):
            issues.append(EntryIssue("page-detail", _expected_detail_text(category)))

    issues.extend(
        _confidence_issue(
            title, page, " ".join(texts), int(citation.get_confidence_level())
        )
    )
    return issues


# ------------------------------------------------------------
#
# Sources
#
# ------------------------------------------------------------
def _title_split(source: Source) -> dict[str, Any] | None:
    """Return Citation Fix's plan to unpack this source's title, or None."""
    # The step works on a database; show it one that holds only this source.
    only: Any = SimpleNamespace(iter_sources=lambda: [source])
    plan = GWizardCitationRepairEngine().plan_unpack_conflated_sources(only)
    return plan[0] if plan else None


def _unpack_source_fix(entry: dict[str, Any]) -> FixFunction:
    """Return the fix that applies an unpack entry to a saved source."""

    def fix(db: DbWriteBase, trans: Any, handle: SourceHandle) -> None:
        """Set the title, publication information and repository."""
        GWizardCitationRepairEngine().apply_unpack_entries(
            db, [dict(entry, handle=handle)], trans
        )

    return fix


def find_same_source(db: DbReadBase, source: Source, title: str) -> Source | None:
    """
    Return the source that Citation Fix would merge this one with, or None.

    An exact title comes first, then the closest wording. Titles have to name
    the same collection, with years that agree.
    """
    key = normalize_source_title(title)
    if not key:
        return None
    repos = {ref.get_reference_handle() for ref in source.get_reporef_list()}
    best: Source | None = None
    best_ratio = 0.0
    for other in db.iter_sources():
        if other.get_handle() == source.get_handle():
            continue
        other_title = str(other.get_title() or "")
        shared = any(
            ref.get_reference_handle() in repos for ref in other.get_reporef_list()
        )
        if not same_collection_titles(title, other_title, shared_repository=shared):
            continue
        if other_title.casefold() == title.casefold():
            return other
        ratio = difflib.SequenceMatcher(
            None, key, normalize_source_title(other_title)
        ).ratio()
        if ratio >= (0.7 if shared else 0.8) and ratio > best_ratio:
            best, best_ratio = other, ratio
    return best


def _repository_for_title(
    db: DbReadBase, source: Source, title: str
) -> tuple[str, str] | None:
    """Return the repository suggested for a source, with the reason."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_repomergedialog import collect_source_rows

    rows = collect_source_rows(db)
    return suggest_repository(
        title,
        SourceHandle(str(source.get_handle() or "")),
        "",
        build_title_repo_index([row for row in rows if row["repo_handle"]]),
        GoldStandardRepositories.get_names(),
        build_family_titles([row["title"] for row in rows]),
    )


def source_issues(db: DbReadBase, source: Source) -> list[EntryIssue]:
    """Return the problems Citation Fix would find in this source."""
    issues: list[EntryIssue] = []
    title = tidy_text(source.get_title())
    repo_name = ""
    split = _title_split(source) if title else None
    if split:
        title = split["new_title"]
        repo_name = split["repo_name"]
        changes = [_("the title becomes '{title}'").format(title=title)]
        if repo_name:
            changes.append(
                _("the repository is {repository}").format(repository=repo_name)
            )
        if split["moved_text"]:
            changes.append(
                _("publication information gains '{text}'").format(
                    text=split["moved_text"]
                )
            )
        issues.append(
            EntryIssue(
                "title-mixed",
                _("Keep only the title in the Title field: {changes}.").format(
                    changes="; ".join(changes)
                ),
                _unpack_source_fix(split),
            )
        )

    if not title:
        issues.append(EntryIssue("title-blank", _("The source has no title.")))
    elif kind_of_non_title(title):
        issues.append(
            EntryIssue(
                "title-not-title",
                _(
                    "'{title}' is a web address or file name. Use the name of the "
                    "collection, book or document as the title."
                ).format(title=title),
            )
        )

    same = find_same_source(db, source, title)
    if same is not None:
        issues.insert(
            0,
            EntryIssue(
                "duplicate",
                _("Source {gramps_id} looks the same: '{title}'.").format(
                    gramps_id=same.get_gramps_id(), title=same.get_title()
                ),
                existing=same,
            ),
        )

    if not repo_name and not source.get_reporef_list():
        found = _repository_for_title(db, source, title)
        if found:
            issues.append(
                EntryIssue(
                    "repository-missing",
                    _("Link the source to repository {repository} ({reason}).").format(
                        repository=found[0], reason=found[1]
                    ),
                    _unpack_source_fix({"repo_name": found[0]}),
                )
            )
        else:
            issues.append(
                EntryIssue(
                    "repository-missing",
                    _(
                        "The source has no repository. Add the place or website "
                        "that holds it on the Repositories tab."
                    ),
                )
            )
    return issues


# ------------------------------------------------------------
#
# _OneRepositoryDb
#
# ------------------------------------------------------------
class _OneRepositoryDb:
    """
    Shows Citation Fix a single repository, so that its "fill in the
    well-known details" step leaves every other repository alone.
    """

    def __init__(self, repository: Repository, db: DbWriteBase | None = None) -> None:
        """Hold the repository, and the database to save it to, if any."""
        self.repository = repository
        self.db = db

    def iter_repositories(self) -> list[Repository]:
        """Return the one repository."""
        return [self.repository]

    def commit_repository(self, repository: Repository, trans: Any) -> None:
        """Save the repository, or do nothing when only trying it out."""
        if self.db is not None:
            self.db.commit_repository(repository, trans)


def _fill_known_details(
    repository: Repository, db: DbWriteBase | None, trans: Any
) -> bool:
    """Give a well-known repository its type and web address."""
    only: Any = _OneRepositoryDb(repository, db)
    return bool(GWizardCitationRepairEngine().apply_gold_standard_details(only, trans))


def _rename_fix(name: str) -> FixFunction:
    """Return the fix that gives a repository its standard name and details."""

    def fix(db: DbWriteBase, trans: Any, handle: RepositoryHandle) -> None:
        """Rename the repository and fill in its details."""
        repository = db.get_repository_from_handle(handle)
        repository.set_name(name)
        db.commit_repository(repository, trans)
        _fill_known_details(repository, db, trans)

    return fix


def _fix_known_details(db: DbWriteBase, trans: Any, handle: RepositoryHandle) -> None:
    """Fill in a saved repository's type and web address."""
    _fill_known_details(db.get_repository_from_handle(handle), db, trans)


def _fix_address(db: DbWriteBase, trans: Any, handle: RepositoryHandle) -> None:
    """Take the repository's own name out of its address."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_repoconsolidatedialog import _tidy_keeper_address

    _tidy_keeper_address(db, handle, trans)


def find_same_repository(
    db: DbReadBase, repository: Repository, name: str
) -> Repository | None:
    """Return another repository with this name, however it is written."""
    key = normalize_repo_name(name)
    if not key:
        return None
    golden = golden_repository_for(name)
    for other in db.iter_repositories():
        if other.get_handle() == repository.get_handle():
            continue
        other_name = str(other.get_name() or "")
        if normalize_repo_name(other_name) == key or (
            golden and golden_repository_for(other_name) == golden
        ):
            return other
    return None


def repository_names(db: DbReadBase) -> list[str]:
    """Return the names offered while a repository name is being typed."""
    names = {str(repo.get_name() or "") for repo in db.iter_repositories()}
    names.update(GoldStandardRepositories.get_names())
    return sorted(names - {""}, key=str.casefold)


def repository_issues(db: DbReadBase, repository: Repository) -> list[EntryIssue]:
    """Return the problems Citation Fix would find in this repository."""
    # Imported here: the tool's dialogs import the editors.
    from gramps.plugins.tool.gw_repoconsolidatedialog import classify_repo_street

    name = tidy_text(repository.get_name())
    if not name:
        return [EntryIssue("name-blank", _("The repository has no name."))]
    issues: list[EntryIssue] = []

    same = find_same_repository(db, repository, name)
    if same is not None:
        issues.append(
            EntryIssue(
                "duplicate",
                _("Repository {gramps_id} is the same: '{name}'.").format(
                    gramps_id=same.get_gramps_id(), name=same.get_name()
                ),
                existing=same,
            )
        )

    golden = golden_repository_for(name)
    trial = Repository()
    trial.unserialize(repository.serialize())
    if golden and golden != name:
        issues.append(
            EntryIssue(
                "name-standard",
                _("Use the standard name '{name}', with its type and website.").format(
                    name=golden
                ),
                _rename_fix(golden),
            )
        )
    elif golden and _fill_known_details(trial, None, object()):
        issues.append(
            EntryIssue(
                "details-missing",
                _("Fill in the type and website for {name}.").format(name=golden),
                _fix_known_details,
            )
        )
    elif not golden:
        near = closest_golden_name(name, GoldStandardRepositories.get_names())
        if near:
            issues.append(
                EntryIssue(
                    "name-similar",
                    _("Rename to '{name}', if that is the one you mean.").format(
                        name=near
                    ),
                    _rename_fix(near),
                    ticked=False,
                )
            )

    if any(
        classify_repo_street(name, address.get_street())[0] != "keep"
        for address in repository.get_address_list()
    ):
        issues.append(
            EntryIssue(
                "address-name",
                _("Remove the repository's own name from its address."),
                _fix_address,
            )
        )
    return issues
