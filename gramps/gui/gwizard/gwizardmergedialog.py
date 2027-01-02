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
Modal merge dialog for GWizard.

Shows the incoming GEDCOM file on the left and the current family tree
(destination) on the right, with a per-field arrow button (=>) between
them for any data that does not match exactly. Clicking Apply runs the
gen-side GedGWizard._apply for the collected field resolutions.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import re
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gdk
from gi.repository import Gtk
from gi.repository import GLib

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Citation, Event, EventType, Person
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.constfunc import has_display
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.errors import HandleError
from gramps.gen.types import (
    CitationHandle,
    EventHandle,
    MediaHandle,
    NoteHandle,
    PersonHandle,
    RepositoryHandle,
    SourceHandle,
)
from gramps.gui.gwizard.gwizard_filemerge_widgets import (
    ask_copyable_question,
    order_dialog_buttons,
    show_copyable_error,
    windows_button_order,
)
from gramps.gen.gwizard.gwizard_filemerge_sources import new_citations
from gramps.gen.gwizard.gwizardgedcom import (
    EXTRA_KINDS,
    GedGWizard,
    extra_items,
    extra_label,
    extra_text,
    format_link_preview,
    merge_problems,
    same_birth_day,
    pair_extra_items,
)
from gramps.gen.gwizard.gwizard_filemerge_blankcites import (
    BLANK_CITATION_KIND,
    blank_citations,
)
from gramps.gen.gwizard.gwizard_filemerge_deathcheck import (
    cites_doubtful_record,
    doubtful_death,
)
from gramps.gen.gwizard.gwizard_filemerge_events import (
    adds_nothing,
    has_new_pictures,
    event_covers,
    events_conflict,
    event_kind,
    pair_events,
)
from gramps.gen.gwizard.gwizard_filemerge_media import media_handles_of, media_note
from gramps.gen.gwizard.gwizard_base import (
    is_empty_event,
    read_record,
    safe_get_event,
    safe_get_family,
    safe_get_person,
    safe_get_place,
    safe_get_repository,
    safe_get_source,
    vital_event_ref,
    surname_prefix_text,
    surname_text,
    SourceMatcher,
    compare_date_specificity,
    compare_person_detail,
    compare_place_specificity,
    is_same_parent,
)
from gramps.gen.gwizard.gwizard_filemerge_recordscan import (
    other_given_names,
    split_given_names,
)
from gramps.gui.dialog import WarningDialog
from gramps.gui.gwizard.gwizard_filemerge_launcher import truncate_display_name

try:
    from gramps.gen.fs.utils.attributes import get_fsftid
except ImportError:  # Gramps < 6.1 has no gramps.gen.fs package

    def get_fsftid(gr_obj: Any) -> str:
        """Return the ``_FSFTID`` attribute value, else ``""``."""
        if not gr_obj:
            return ""
        try:
            attrs = (
                gr_obj.get_attribute_list()
                if hasattr(gr_obj, "get_attribute_list")
                else getattr(gr_obj, "attribute_list", []) or []
            )
        except Exception:
            return ""
        for attr in attrs or []:
            try:
                type_names = []
                attr_type = attr.get_type()
                for getter in ("xml_str", "__str__"):
                    try:
                        value = (
                            attr_type.xml_str()
                            if getter == "xml_str"
                            else str(attr_type)
                        )
                        if value:
                            type_names.append(str(value))
                    except Exception:
                        continue
                if "_FSFTID" in type_names:
                    return attr.get_value() or ""
            except Exception:
                continue
        return ""


# -------------------------------------------------------------------------
#
# Log
#
# -------------------------------------------------------------------------
LOG = logging.getLogger(__name__)

# Section keys for GWizardMergeDialog(hidden_sections=...), in display order.
MERGE_SECTIONS = (
    "individual",
    "family_relations",
    "children",
    "events",
    "blank_citations",
    "other",
    "families",
)

_ = glocale.translation.gettext
ngettext = glocale.translation.ngettext


# -------------------------------------------------------------------------
#
# Module level helpers
#
# -------------------------------------------------------------------------
_DIFF_CSS_INSTALLED = False

# CSS class applied to both cells of a row whose values differ.
DIFF_STYLE_CLASS = "diff-line"

# Semi-transparent orange tint so differing values stand out on light and
# dark themes without requiring changes to core Gramps stylesheets.
DIFF_CSS_DATA = b"""
.diff-line {
  background-color: alpha(#ffa726, 0.30);
  border-radius: 3px;
}
"""


def missing_relative_names(
    gwizard: GedGWizard, source_handle: PersonHandle
) -> list[str]:
    """
    Return the names of the incoming person's parents, spouses and children
    who have nobody in the tree (those "add missing relatives" would add).
    """
    source_db = gwizard.context.get("source_db")
    names = []
    for handle in gwizard.missing_relatives(source_handle):
        person = safe_get_person(source_db, handle) if source_db else None
        if person is not None:
            names.append(name_displayer.display(person))
    return names


def ensure_diff_styles_installed() -> bool:
    """
    Install the custom CSS provider so the ``diff-line`` row tint applies.

    Rows whose values differ are tagged with the ``diff-line`` CSS class.
    Loading this directly via a Gtk.CssProvider keeps the dialog self-contained
    and independent of core Gramps stylesheets.

    :returns: True when the ``diff-line`` style was successfully installed
        for the default screen, False when there is no screen.
    """
    global _DIFF_CSS_INSTALLED
    if _DIFF_CSS_INSTALLED:
        return True

    if not has_display():
        return False

    screen = Gdk.Screen.get_default()
    if screen is None:
        return False

    try:
        provider = Gtk.CssProvider()
        provider.load_from_data(DIFF_CSS_DATA)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
    except Exception:  # pragma: no cover - depends on the GTK install
        LOG.warning("Unable to install diff styles", exc_info=True)
        return False

    _DIFF_CSS_INSTALLED = True
    return True


def create_diff_cell(markup: str, differs: bool, xalign: float) -> Gtk.Label:
    """
    Build one value cell of a merge dialog row.

    The ``diff-line`` CSS class is added when the two sides of the row
    differ, so the cell is tinted by the rule in ``data/gramps.css`` even
    when no push arrow applies (a value present on only one side).

    :param markup: Pango markup holding the cell text.
    :param differs: True when the two sides of the row differ.
    :param xalign: Horizontal alignment, 0.0 for the incoming side and
        1.0 for the current tree side.
    """
    cell = Gtk.Label()
    cell.set_markup(markup)
    cell.set_xalign(xalign)
    # At the top, so that a short side starts level with a long one.
    cell.set_yalign(0.0)
    cell.set_halign(Gtk.Align.FILL)
    cell.set_hexpand(True)
    cell.set_line_wrap(True)
    cell.set_selectable(True)
    if differs:
        cell.get_style_context().add_class(DIFF_STYLE_CLASS)
    return cell


def create_source_lists(
    left: list[SourceEntry], right: list[SourceEntry], new: set[CitationHandle]
) -> Gtk.Expander:
    """
    Build the closed "All sources" list under a row: the incoming sources
    beside the tree's, one to a line, with the new ones first and in bold.
    """

    def column(entries: list[SourceEntry], marked: set[CitationHandle]) -> Gtk.Label:
        """Return one side of the list."""
        lines = []
        for entry in sorted(entries, key=lambda entry: entry.handle not in marked):
            text = "\u2022 " + GLib.markup_escape_text(entry.text)
            if entry.handle in marked:
                text = "\u2022 <b>%s</b> %s" % (
                    GLib.markup_escape_text(_("new:")),
                    GLib.markup_escape_text(entry.text),
                )
            lines.append(text)
        side = Gtk.Label()
        side.set_markup("<small>%s</small>" % "\n".join(lines))
        side.set_xalign(0.0)
        side.set_yalign(0.0)
        side.set_line_wrap(True)
        side.set_selectable(True)
        return side

    expander = Gtk.Expander(
        label=_("All sources: %(incoming)d incoming, %(tree)d in your tree")
        % {"incoming": len(left), "tree": len(right)}
    )
    columns = Gtk.Box(
        orientation=Gtk.Orientation.HORIZONTAL, spacing=24, homogeneous=True
    )
    columns.pack_start(column(left, new), True, True, 0)
    columns.pack_start(column(right, set()), True, True, 0)
    expander.add(columns)
    return expander


def field_values_differ(left_val: Any, right_val: Any) -> bool:
    """
    Return True when the two sides of a merge dialog row differ.

    ``None`` is treated as an empty string so that a value present on only
    one side is still reported as a difference.

    :param left_val: Value from the incoming GEDCOM (source) side.
    :param right_val: Value from the current family tree (target) side.
    """
    left_str = "" if left_val is None else str(left_val)
    right_str = "" if right_val is None else str(right_val)
    return left_str != right_str


_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")
_NOTE_MAX = 150

# A row shows its sources in full up to this many, and this much text. Longer
# lists are counted, with the titles of the new ones, and can be opened.
_SOURCES_MAX = 3
_SOURCES_TEXT_MAX = 400
_TITLES_MAX = 6


def _plain_text(text: str) -> str:
    """Return ``text`` without simple HTML tags and with collapsed whitespace."""
    return " ".join(_TAG_RE.sub("", text or "").split())


# ------------------------------------------------------------
#
# SourceEntry
#
# ------------------------------------------------------------
class SourceEntry(NamedTuple):
    """One cited record of a person, name or event."""

    handle: CitationHandle
    title: str
    text: str


def source_entries(db: Any, obj: Any) -> list[SourceEntry]:
    """
    Return the cited records of an object, each with the title of its source
    and a compact text: title, author, page, repositories and notes.

    :param db: Database that owns the citations.
    :param obj: One object providing ``get_citation_list()``, or a list or
        tuple of such objects (a family and its marriage event, say).
    """
    if obj is None:
        return []
    objs = list(obj) if isinstance(obj, (list, tuple)) else [obj]

    entries: list[SourceEntry] = []
    summaries: set[str] = set()
    for item in objs:
        if item is None or not hasattr(item, "get_citation_list"):
            continue
        for citation_handle in item.get_citation_list() or []:
            try:
                citation = read_record(db, citation_handle, "get_citation_from_handle")
                if not citation:
                    continue
                source = safe_get_source(db, citation.get_reference_handle())
                if not source:
                    continue

                title = _plain_text(
                    source.get_title() or source.get_author() or source.gramps_id or ""
                ) or _("Untitled source")
                author = _plain_text(source.get_author() or "")

                if author and author.casefold() not in title.casefold():
                    lead = f"{author}, {title}"
                else:
                    lead = title

                page = _plain_text(citation.get_page())
                summary = f"{lead} ({_('page %s') % page})" if page else lead

                repos: list[str] = []
                if hasattr(source, "get_reporef_list"):
                    try:
                        raw_refs = source.get_reporef_list()
                        if isinstance(raw_refs, (list, tuple)):
                            for rr in raw_refs:
                                repo_handle = getattr(rr, "ref", None)
                                repo = safe_get_repository(db, repo_handle)
                                if repo and hasattr(repo, "get_name"):
                                    rname = _plain_text(repo.get_name())
                                    if (
                                        rname
                                        and rname not in repos
                                        and rname.casefold() not in summary.casefold()
                                    ):
                                        repos.append(rname)
                    except Exception:
                        pass

                if repos:
                    summary += " " + (_("via %s") % " / ".join(repos))

                notes: list[str] = []
                for note_handle in citation.get_note_list() or []:
                    note = read_record(db, note_handle, "get_note_from_handle")
                    note_text = _plain_text(note.get()) if note else ""
                    if note_text:
                        if len(note_text) > _NOTE_MAX:
                            note_text = note_text[:_NOTE_MAX] + "..."
                        notes.append(note_text)
                if notes:
                    summary += " - " + " / ".join(notes)

                if summary not in summaries:
                    summaries.add(summary)
                    entries.append(SourceEntry(citation_handle, title, summary))
            except Exception:
                continue

    return entries


def citation_sources_summary(db: Any, obj: Any) -> str:
    """Return the texts of an object's source entries joined with "; ", or ''."""
    return "; ".join(entry.text for entry in source_entries(db, obj))


def too_long(entries: list[SourceEntry]) -> bool:
    """Return whether a source list is too long to show whole in a row."""
    return (
        len(entries) > _SOURCES_MAX
        or sum(len(entry.text) for entry in entries) > _SOURCES_TEXT_MAX
    )


def short_source_titles(entries: list[SourceEntry]) -> list[str]:
    """
    Return the titles of a few entries, one per line, a title cited more
    than once with its count, and how many titles were left out.
    """
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry.title] = counts.get(entry.title, 0) + 1
    lines = [
        "\u2022 " + (title if count == 1 else "%s (\u00d7%d)" % (title, count))
        for title, count in counts.items()
    ]
    if len(lines) > _TITLES_MAX:
        left_out = len(lines) - _TITLES_MAX
        lines = lines[:_TITLES_MAX] + ["\u2022 " + _("%d more") % left_out]
    return lines


def new_source_handles(
    tree_db: Any, tree_obj: Any, s_db: Any, s_obj: Any
) -> set[CitationHandle]:
    """
    Return the incoming object's citations the tree's lacks. Empty when
    either side has no object: there is nothing to compare then.
    """
    if not hasattr(tree_obj, "get_citation_list") or not hasattr(
        s_obj, "get_citation_list"
    ):
        return set()
    try:
        return set(new_citations(tree_db, tree_obj, s_db, s_obj))
    except Exception:
        LOG.debug("Could not compare the sources of two objects", exc_info=True)
        return set()


def sources_value(db: Any, obj: Any) -> str:
    """
    Return the source summary for ``obj``, ``none`` when it has no
    citations, or '' when there is no object on this side at all.
    """
    if obj is None:
        return ""
    return citation_sources_summary(db, obj) or _("none")


def sources_line(db: Any, obj: Any) -> str:
    """
    Return ``Sources: ...`` (``Sources: none`` when uncited) for an object
    or list of objects, or '' when there is nothing to attach sources to.
    """
    if obj is None:
        return ""
    if not isinstance(obj, (list, tuple)) and not hasattr(obj, "get_citation_list"):
        return ""
    return _("Sources: %s") % (citation_sources_summary(db, obj) or _("none"))


def known_first_name(incoming: str, person: Person) -> str:
    """
    Return what the Family Tree already has an incoming first name as, for a
    person whose own first name is another one: '"Peggy" (nickname)' when
    "Peggy Ann" comes in for a Margaret nicknamed Peggy. Return "" when the
    name is the person's own or is not in the tree.
    """
    words, _nicknames = split_given_names(incoming)
    if not words:
        return ""
    wanted = words[0].casefold()
    known = {name.casefold(): name for name in other_given_names(person)}
    if wanted not in known:
        return ""
    alternates = person.get_alternate_names()
    alternate_firsts = [split_given_names(n.get_first_name())[0] for n in alternates]
    call_names = [
        str(n.get_call_name() or "") for n in [person.get_primary_name()] + alternates
    ]
    if wanted in {first[0].casefold() for first in alternate_firsts if first}:
        kind = _("alternate name")
    elif wanted in {name.strip().casefold() for name in call_names}:
        kind = _("call name")
    else:
        kind = _("nickname")
    return _('"%(name)s" (%(kind)s)') % {"name": known[wanted], "kind": kind}


def choice_label(choice: str | None, sources_only: bool = False) -> str:
    """
    Return what a field's button shows for the choice made. ``sources_only``
    says that merging keeps the tree's event and adds sources to it.
    """
    if choice is None:
        return _("=>")
    if choice == "alternate":
        return _("+ALT")
    return _("\u2713 Sources") if sources_only else _("\u2713")


def pair_relatives(
    source_items: list[Any], target_items: list[Any], resolve: Any
) -> list[tuple[Any, Any]]:
    """
    Pair incoming relatives with the tree person's relatives of one role.

    ``resolve`` maps the handle of an incoming person to the handle of the
    person in the tree that it stands for (None when there is none). A
    relative the tree person already has is paired with it whatever the
    order of the two lists. Returns (incoming, tree) pairs: the pairs first,
    in incoming order, then incoming relatives the tree person lacks, then
    relatives only the tree person has. The missing side of an unpaired
    relative is None.
    """
    unused = list(target_items)
    paired: list[tuple[Any, Any]] = []
    source_only: list[tuple[Any, Any]] = []
    for s_rel in source_items:
        wanted = resolve(s_rel.handle) if unused else None
        for position, t_rel in enumerate(unused):
            if wanted and t_rel.handle == wanted:
                del unused[position]
                paired.append((s_rel, t_rel))
                break
        else:
            source_only.append((s_rel, None))
    return paired + source_only + [(None, t_rel) for t_rel in unused]


def pair_near_matches(
    rows: list[tuple[Any, Any]], near_match: Any
) -> list[tuple[Any, Any]]:
    """
    Put an incoming relative beside the tree's relative who is most likely
    the same person, though not a match. ``near_match`` maps the handle of an
    incoming person to the handle of that person in the tree, or to None.
    """
    rows = list(rows)
    for index, (s_rel, t_rel) in enumerate(rows):
        if s_rel is None or t_rel is not None:
            continue
        wanted = near_match(s_rel.handle)
        for position, (other, tree_rel) in enumerate(rows):
            if wanted and other is None and tree_rel and tree_rel.handle == wanted:
                rows[index] = (s_rel, tree_rel)
                rows[position] = (None, None)
                break
    return [row for row in rows if row != (None, None)]


def same_birthdays(db: Any, children: list[Any]) -> dict[Any, str]:
    """
    Return, for each child born on the same day as another of the children,
    the name of that other one.
    """
    return {
        child.handle: other.get_primary_name().get_regular_name()
        for child in children
        for other in children
        if other is not child and same_birth_day(db, child, db, other)
    }


def pair_known_parents(
    rows: list[tuple[Any, Any]], source_db: Any, target_db: Any, settled: set[Any]
) -> list[tuple[Any, Any]]:
    """
    Pair the fathers (or mothers) that name matching left apart.

    ``rows`` is what pair_relatives returned for one of the two roles. An
    incoming parent on its own is put beside the one parent the tree person
    has that it can be (see is_same_parent); with several to choose from it
    stays on its own. So does an incoming person in ``settled``, the handles
    of those whose match is already decided.
    """
    rows = list(rows)
    for index, (s_rel, t_rel) in enumerate(rows):
        if s_rel is None or t_rel is not None or s_rel.handle in settled:
            continue
        fits = [
            position
            for position, (other, parent) in enumerate(rows)
            if other is None
            and parent is not None
            and is_same_parent(s_rel, source_db, parent, target_db)
        ]
        if len(fits) == 1:
            rows[index] = (s_rel, rows[fits[0]][1])
            rows[fits[0]] = (None, None)
    return [row for row in rows if row != (None, None)]


def person_events_by_type(db: Any, person: Person) -> dict[str, list[EventHandle]]:
    """
    Return visible event handles grouped by event type, preserving order.

    Internal ``_PPEXCLUDE``/``_FSLINK``/``_AMTID`` markers and empty events (no date,
    place or description) are left out, matching the compare window.
    """
    groups: dict[str, list[EventHandle]] = {}
    for event_ref in person.get_event_ref_list():
        try:
            event = safe_get_event(db, event_ref.ref)
            if not event:
                continue
            event_type = str(event.get_type())
            if event_type in ("_PPEXCLUDE", "_FSLINK", "_AMTID"):
                continue
            if is_empty_event(event, db):
                continue
            groups.setdefault(event_type, []).append(event.handle)
        except Exception:
            continue
    return groups


# -------------------------------------------------------------------------
#
# GWizardAddNewDialog
#
# -------------------------------------------------------------------------
class GWizardAddNewDialog(Gtk.Dialog):
    """
    Confirm adding an incoming person as new, and choose whether to link
    their families to people who are already in the tree.
    """

    def __init__(
        self,
        gwizard: GedGWizard,
        source_handle: PersonHandle,
        parent: Gtk.Window | None = None,
    ) -> None:
        """
        :param gwizard: A GedGWizard whose connect/load steps already ran.
        :param source_handle: Handle of the incoming person to add.
        """
        Gtk.Dialog.__init__(self, transient_for=parent, modal=True)
        self.set_title(_("Add as New Person"))
        self.set_default_size(460, 380)
        self.set_border_width(6)

        source_db = gwizard.context.get("source_db")
        person = safe_get_person(source_db, source_handle) if source_db else None
        if person is None:
            raise HandleError(_("Source person no longer exists: %s") % source_handle)
        entries = gwizard.link_preview(source_handle)

        box = self.get_content_area()
        box.set_spacing(8)
        heading = Gtk.Label(xalign=0.0)
        heading.set_markup(
            "<b>%s</b>" % GLib.markup_escape_text(name_displayer.display(person))
        )
        box.pack_start(heading, False, False, 0)

        self._link_check = Gtk.CheckButton(label=_("Link family relationships"))
        self._link_check.set_active(True)
        self._link_check.set_sensitive(bool(entries))
        box.pack_start(self._link_check, False, False, 0)

        # Parents, spouses and children with nobody in the tree.
        missing = missing_relative_names(gwizard, source_handle)
        self._relatives_check = Gtk.CheckButton(
            label=_("Also add relatives who are not in your tree as new people")
        )
        self._relatives_check.set_active(False)
        self._relatives_check.set_sensitive(bool(missing))
        if missing:
            self._relatives_check.set_tooltip_text(", ".join(missing))
        self._relatives_check.set_margin_start(18)
        box.pack_start(self._relatives_check, False, False, 0)
        self._link_check.connect(
            "toggled",
            lambda check: self._relatives_check.set_sensitive(
                check.get_active() and bool(missing)
            ),
        )

        if entries:
            intro = _(
                "Relatives who are already in your tree are linked to the new "
                "person. The others are linked when they are added."
            )
            preview = Gtk.Label(
                label=format_link_preview(entries), xalign=0.0, selectable=True
            )
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            scroll.set_shadow_type(Gtk.ShadowType.IN)
            scroll.add(preview)
        else:
            intro = _("This person has no families in the incoming file.")
            scroll = None
        note = Gtk.Label(label=intro, xalign=0.0)
        note.set_line_wrap(True)
        box.pack_start(note, False, False, 0)
        if scroll is not None:
            box.pack_start(scroll, True, True, 0)
        # Pictures whose files are missing, or a tree without a base path.
        pictures = media_note(
            media_handles_of(person, source_db), source_db, gwizard.db
        )
        if pictures:
            media_label = Gtk.Label(label=pictures, xalign=0.0)
            media_label.set_line_wrap(True)
            box.pack_start(media_label, False, False, 0)

        self.add_button(_("_Cancel"), Gtk.ResponseType.CANCEL)
        self.add_button(_("_Add"), Gtk.ResponseType.OK)
        order_dialog_buttons(self)
        self.set_default_response(Gtk.ResponseType.OK)
        self.show_all()

    @property
    def link_families(self) -> bool:
        """Return True when the families should be linked."""
        return bool(self._link_check.get_active())

    @property
    def add_missing_relatives(self) -> bool:
        """Return True when relatives the tree lacks should be added too."""
        return self.link_families and bool(
            self._relatives_check.get_active() and self._relatives_check.get_sensitive()
        )


# ------------------------------------------------------------
#
# GWizardMergeDialog
#
# ------------------------------------------------------------
class GWizardMergeDialog(Gtk.Dialog):
    """
    Modal dialog to review one source/target person pair and move
    fields between the two trees before committing to the database.
    """

    def __init__(
        self,
        dbstate: Any,
        gwizard: GedGWizard,
        source_handle: PersonHandle,
        target_handle: PersonHandle | None,
        parent: Gtk.Window | None = None,
        hidden_sections: Iterable[str] = (),
        incoming_title: str | None = None,
        show: bool = True,
    ) -> None:
        """
        Build the modal merge dialog for one source/target person pair.

        :param dbstate: Active Gramps DB state manager (target tree).
        :param gwizard: A GedGWizard whose connect/load steps already ran.
        :param source_handle: Handle of the person in the GEDCOM (source) DB.
        :param target_handle: Handle of the person in the target DB, or None
            to add the source person as a new one.
        :param hidden_sections: Sections to leave out, by key (see
            MERGE_SECTIONS), for callers whose incoming person has no
            family, such as a record attached to an existing person.
        :param incoming_title: Heading for the incoming (left) column;
            defaults to "Incoming GEDCOM: <file name>".
        :param show: False to build the window without showing it, to find
            out what it would offer (see pair_offers_anything).
        """
        Gtk.Dialog.__init__(self, transient_for=parent, modal=True)
        self.set_title(_("GWizard Merge"))
        self.set_default_size(1290, 850)
        self.set_border_width(6)
        ensure_diff_styles_installed()

        self.dbstate = dbstate
        self.gwizard = gwizard
        # True once a relative has been merged from this window, which
        # changes the tree even when this window is then cancelled.
        self.tree_changed = False
        # The incoming people being merged in this window and in those it was
        # opened from, so that none is opened twice.
        self._open_people: frozenset[PersonHandle] = frozenset({source_handle})
        if isinstance(parent, GWizardMergeDialog):
            self._open_people |= parent._open_people
        source_db = gwizard.context.get("source_db")
        if source_db is None:
            raise HandleError(_("No source database available for merge"))
        self.source_db = source_db
        self.target_db = dbstate.db
        self.source_handle = source_handle
        self.target_handle = target_handle
        source_person = safe_get_person(self.source_db, source_handle)
        if source_person is None:
            # The caller may hold a handle that no longer resolves (the
            # comparison window keeps pairing data across merges).
            raise HandleError(_("Source person no longer exists: %s") % source_handle)
        self.source_person: Person = source_person
        self.target_person: Person | None = safe_get_person(
            self.target_db, target_handle
        )
        if target_handle and self.target_person is None:
            raise HandleError(_("Target person no longer exists: %s") % target_handle)

        self._hidden_sections = frozenset(hidden_sections)
        self._incoming_title = incoming_title
        self._resolutions: dict[str, str] = {}
        self._show = show
        self._mergeable_count: int = 0
        # True when a relative has a "Compare..." button.
        self._relatives_to_compare = False
        # Relative rows (by resolution key) whose relative has nobody in
        # the tree, with the text shown for them.
        self._missing_relatives: dict[str, str] = {}
        self._matched_sources: set[str] = set()

        box = self.get_content_area()
        self._people_row = self._build_people_row()
        box.pack_start(self._people_row, False, False, 0)
        self._fields_table = self._build_fields_table()
        box.pack_start(self._fields_table, True, True, 0)
        self._relatives_check: Gtk.CheckButton | None = None
        self._relatives_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self._relatives_box, False, False, 0)
        self._build_relatives_option()

        bar = self.get_action_area()
        # These two come first, a little apart from Cancel and Apply.
        self._btn_select_all = Gtk.Button(label=_("Select All"))
        self._btn_select_all.set_tooltip_text(
            _(
                "Choose every incoming value offered, except those with a "
                "\u26a0 warning and citations without a page: these are for "
                "you to choose one by one. Nothing is saved until you click "
                "Apply.\n"
                "Relatives with a Compare... button come first: open each of "
                "them, and apply or cancel there."
            )
        )
        self._btn_select_all.connect("clicked", self.cb_select_all)
        self._btn_select_none = Gtk.Button(label=_("Select None"))
        self._btn_select_none.set_tooltip_text(_("Take back every choice made here."))
        self._btn_select_none.connect("clicked", self.cb_select_none)
        for button in (self._btn_select_all, self._btn_select_none):
            bar.pack_start(button, False, False, 0)
        self._btn_select_none.set_margin_end(18)
        # Its text can be long; the other buttons need not be as wide.
        bar.set_child_non_homogeneous(self._btn_select_all, True)
        btn_cancel = Gtk.Button(label=_("Cancel"))
        btn_cancel.connect("clicked", self.cb_cancel)
        bar.pack_start(btn_cancel, False, False, 0)
        self._btn_apply = Gtk.Button(label=_("Apply"))
        self._btn_apply.get_style_context().add_class("suggested-action")
        self._btn_apply.connect("clicked", self.cb_apply)
        self._btn_apply.set_sensitive(self._mergeable_count > 0)
        bar.pack_start(self._btn_apply, False, False, 0)
        if windows_button_order():
            bar.reorder_child(btn_cancel, -1)
        self._update_buttons()

        if show:
            self.show_all()

    def offers_anything(self, relatives: bool = True) -> bool:
        """
        Return True when there is something to do in this window: a value to
        merge, or a relative to open with a "Compare..." button.

        :param relatives: False to leave out the "Compare..." buttons, which
            are about the relatives and not about this person.
        """
        return self._mergeable_count > 0 or (
            relatives and getattr(self, "_relatives_to_compare", False)
        )

    @classmethod
    def pair_offers_anything(
        cls,
        dbstate: Any,
        gwizard: GedGWizard,
        source_handle: PersonHandle,
        target_handle: PersonHandle,
        relatives: bool = True,
    ) -> bool:
        """
        Return True when the merge window of two people would offer something
        (see offers_anything).

        The window itself is built, unseen, so that the answer is always what
        the user would find on opening it.
        """
        dialog = cls(dbstate, gwizard, source_handle, target_handle, show=False)
        try:
            return dialog.offers_anything(relatives)
        finally:
            dialog.destroy()

    def _build_relatives_option(self) -> None:
        """Offer to add the incoming relatives the tree lacks, if any."""
        box = self._relatives_box
        if self._missing_relatives:
            self._relatives_check = Gtk.CheckButton(
                label=_("Add chosen relatives who are not in your tree as new people")
            )
            self._relatives_check.set_active(True)
            self._relatives_check.set_tooltip_text(
                _(
                    "A relative row you move across links that relative to "
                    "the matching person in your tree. These have nobody in "
                    "your tree, so with this off they are left out."
                )
            )
            box.pack_start(self._relatives_check, False, False, 0)
            names = Gtk.Label(
                label=_("Not in your tree: %s")
                % "; ".join(self._missing_relatives.values()),
                xalign=0.0,
            )
            names.set_line_wrap(True)
            names.set_margin_start(24)
            box.pack_start(names, False, False, 0)

    # ------------------------------------------------------------------
    # Styling helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _format_diff_line(
        label: str,
        left_val: str,
        right_val: str,
        show_label: bool,
        is_left: bool,
    ) -> str:
        """
        Format a line with Pango markup for the merge dialog.

        The entire line is rendered in italic. Words that differ between
        the left and right values are rendered in bold.

        :param label: The field label (e.g., "Given Name").
        :param left_val: The value for this side.
        :param right_val: The value for the other side (for comparison).
        :param show_label: Whether to include the label in the display.
        :param is_left: True if this is the left cell, False for right.
        :returns: Pango markup string.
        """
        # If values are the same, just return plain text (no highlighting)
        if left_val == right_val:
            if show_label:
                plain_text = glocale.translation.gettext("%(label)s: %(value)s") % {
                    "label": label,
                    "value": left_val,
                }
            else:
                plain_text = left_val
            return GLib.markup_escape_text(plain_text)

        # Split into words for word-level comparison
        left_words = left_val.split()
        right_words = right_val.split()

        def _strip_trailing_punct(word: str) -> tuple[str, str]:
            """Split an unescaped word into (word_part, trailing_punct).

            :returns: Tuple of (cleaned_word, trailing_punctuation).
            """
            idx = len(word)
            while idx > 0 and word[idx - 1] in ",.;:!?)}":
                idx -= 1
            return word[:idx], word[idx:]

        # Word-by-word comparison
        parts: list[str] = []
        for i, word in enumerate(left_words):
            # Strip punctuation from the UNESCAPED word
            left_content, left_punct = _strip_trailing_punct(word)

            if i < len(right_words):
                other_word = right_words[i]
                right_content, _ = _strip_trailing_punct(other_word)
                # Compare unescaped content
                if left_content == right_content:
                    # Word matches (ignoring trailing punctuation) - just italic
                    parts.append("<i>%s</i>" % GLib.markup_escape_text(word))
                else:
                    # Word differs - bold only the word content, keep punct in italic
                    parts.append(
                        "<i><b>%s</b></i>%s"
                        % (
                            GLib.markup_escape_text(left_content),
                            GLib.markup_escape_text(left_punct),
                        )
                    )
            else:
                # Extra word in left_val - bold the content, keep punct in italic
                parts.append(
                    "<i><b>%s</b></i>%s"
                    % (
                        GLib.markup_escape_text(left_content),
                        GLib.markup_escape_text(left_punct),
                    )
                )

        value_markup = " ".join(parts)

        if show_label:
            # Add the label in italic before the value
            label_esc = GLib.markup_escape_text(
                glocale.translation.gettext("%s:") % label
            )
            # Remove inner <i> tags since they're redundant when wrapped in outer <i>
            value_no_i = value_markup.replace("<i>", "").replace("</i>", "")
            return "<i>%s %s</i>" % (label_esc, value_no_i)
        else:
            return value_markup

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_people_row(self) -> Gtk.Widget:
        """
        Build the top bar with the two person names and a single
        right-pointing arrow (data always flows GEDCOM -> Gramps, so the
        source is on the left and the destination on the right).
        """
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left = Gtk.Label(label=name_displayer.display(self.source_person))
        left.set_xalign(0.0)
        dash = Gtk.Label(label=_("\u2192"))
        dash.set_xalign(0.5)
        right = Gtk.Label(
            label=(
                name_displayer.display(self.target_person)
                if self.target_person is not None
                else _("New person")
            )
        )
        right.set_xalign(0.0)
        row.pack_start(left, True, True, 0)
        row.pack_start(dash, False, False, 0)
        row.pack_start(right, True, True, 0)
        return row

    def _build_fields_table(self) -> Gtk.Widget:
        """
        Build the scrollable grid of field rows with arrow buttons.
        """
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_shadow_type(Gtk.ShadowType.IN)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        self._grid = Gtk.Grid(column_spacing=8, row_spacing=4)
        self._value_column_size_group = Gtk.SizeGroup(Gtk.SizeGroupMode.HORIZONTAL)
        scrolled.add(self._grid)
        self._row_index = 0
        self._populate_fields()
        return scrolled

    def _populate_fields(self) -> None:
        """
        Fill the grid with the four sections used by the GWizardCompare
        details panel (Individual Details, Family Relations, Children,
        Events & Other Records), each row showing the source value on the
        left and the target (destination) value on the right with an
        arrow between.
        """
        left = self.source_person
        # The dialog also opens in "add as new" mode, where there is no
        # target person yet; the right column then shows placeholders.
        right = self.target_person if self.target_person is not None else Person()
        td = self.target_db
        sd = self.source_db
        grid = self._grid

        def header(text: str, xalign: float = 0.0) -> Gtk.Label:
            """Return a bold column-heading label."""
            lab = Gtk.Label()
            lab.set_xalign(xalign)
            lab.set_halign(Gtk.Align.FILL)
            lab.set_hexpand(True)
            lab.set_markup("<b>%s</b>" % GLib.markup_escape_text(text))
            return lab

        # Callers set these in __init__; tests that build the dialog by hand
        # may not, so fall back to showing everything.
        hidden_sections: frozenset[str] = getattr(self, "_hidden_sections", frozenset())
        hiding = [False]
        incoming_title = getattr(self, "_incoming_title", None)
        source_path = self.gwizard.context.get("gedcom_path")
        if not incoming_title and source_path:
            filename = truncate_display_name(
                os.path.basename(source_path),
                max_length=30,
                preserve_extension=True,
            )
            incoming_title = _("Incoming GEDCOM: %s") % filename
        if not incoming_title:
            incoming_title = _("Incoming GEDCOM")
        tree_name = self.target_db.get_dbname()
        if tree_name:
            tree_name = truncate_display_name(tree_name, max_length=30)
            current_title = _("Current Family Tree: %s") % tree_name
        else:
            current_title = _("Current Family Tree")

        left_header = header(incoming_title)
        right_header = header(current_title)
        self._value_column_size_group.add_widget(left_header)
        self._value_column_size_group.add_widget(right_header)
        grid.attach(left_header, 0, 0, 1, 1)
        grid.attach(Gtk.Label(label=""), 1, 0, 1, 1)
        grid.attach(right_header, 2, 0, 1, 1)
        self._row_index = 1

        def section(title: str, key: str) -> None:
            """
            Add a bold section heading and a separator beneath it, or, for
            a hidden section, leave out the heading and the rows after it.
            """
            hiding[0] = key in hidden_sections
            if hiding[0]:
                return
            grid.attach(header(title, xalign=0.5), 0, self._row_index, 3, 1)
            self._row_index += 1
            grid.attach(
                Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL),
                0,
                self._row_index,
                3,
                1,
            )
            self._row_index += 1

        def add_row(
            key: str | None,
            label: str,
            left_val: Any,
            right_val: Any,
            is_nullable_identity: bool = False,
            show_label: bool = True,
            left_obj: Any = None,
            right_obj: Any = None,
            in_tree_as: Any = None,
            right_note: str = "",
            new_picture: bool = False,
            is_sources: bool = False,
            more_detail: tuple[bool, bool] = (False, False),
            relatives: tuple[Person | None, Person | None] = (None, None),
            near_note: str = "",
            warning: str = "",
            changes: Sequence[str] = (),
        ) -> None:
            """
            Add a row comparing one field of the two people.

            ``in_tree_as`` is the tree event that already holds all of the
            incoming one: the row then says so and gets no arrow.
            ``right_note`` is a remark shown under the tree's value.
            ``new_picture`` says the incoming side has a picture to add, so
            the row gets an arrow even when it reads the same on both sides,
            and so it does for a source the tree's side lacks.
            ``is_sources`` marks a row whose values are the sources of its two
            objects, not something the sources stand under.
            ``more_detail`` says whether the incoming person, and the tree's,
            is known in more detail than the other: each such side says so.
            ``relatives`` are the incoming and the tree's relative of the row.
            When the incoming one has more detail, a button opens the two.
            ``near_note`` says why the two relatives are only a near match, so
            that they were not matched: it is shown, and the button offered.
            ``warning`` is a reason not to take the incoming value.
            ``changes`` are lines on what merging the row would do. They stand
            under the incoming value, and a row that has a key gets an arrow
            for them even when it reads the same on both sides.
            """
            if hiding[0]:
                return
            ls = "" if left_val is None else str(left_val)
            rs = "" if right_val is None else str(right_val)
            same = not field_values_differ(ls, rs)
            if is_nullable_identity:
                same = bool(ls) == bool(rs)

            # Long source lists are counted here, and listed below the row.
            new_handles = new_source_handles(td, right_obj, sd, left_obj)
            left_entries = source_entries(sd, left_obj)
            right_entries = source_entries(td, right_obj)
            paired = left_obj is not None and right_obj is not None
            condensed = too_long(left_entries) or too_long(right_entries)
            left_sources: str = sources_line(sd, left_obj)
            right_sources: str = sources_line(td, right_obj)
            titles: list[str] = []
            if condensed:
                new_entries = [e for e in left_entries if e.handle in new_handles]
                titles = short_source_titles(new_entries)
                left_count = str(len(left_entries))
                if paired and left_entries:
                    left_count = (
                        _("%(count)d, %(new)d of them new")
                        % {"count": len(left_entries), "new": len(new_entries)}
                        if new_entries
                        else _("%d, all in your tree") % len(left_entries)
                    )
                right_count = str(len(right_entries))
                if is_sources:
                    ls, rs = left_count, right_count
                elif left_sources or right_sources:
                    left_sources = left_sources and _("Sources: %s") % left_count
                    right_sources = right_sources and _("Sources: %s") % right_count
            if is_sources:
                left_sources = right_sources = ""
                same = not new_handles

            # Build Pango markup with italic for entire line and bold for diffs
            left_text = self._format_diff_line(label, ls, rs, show_label, is_left=True)
            right_text = self._format_diff_line(
                label, rs, ls, show_label, is_left=False
            )
            if titles:
                left_sources = "\n".join(filter(None, [left_sources, *titles]))
            if left_sources:
                left_text += "\n<small><i>%s</i></small>" % GLib.markup_escape_text(
                    left_sources
                )
            if right_sources:
                right_text += "\n<small><i>%s</i></small>" % GLib.markup_escape_text(
                    right_sources
                )

            if in_tree_as is not None:
                key = None
                note = "" if same else _("◀ already in tree")
                tree_type = str(in_tree_as.get_type())
                if left_obj is not None and str(left_obj.get_type()) != tree_type:
                    # Held as another kind of event, such as "Alt. Birth".
                    note = _("◀ already in tree as %s") % tree_type
                if note:
                    right_text += "\n<small><b>%s</b></small>" % (
                        GLib.markup_escape_text(note)
                    )

            if near_note:
                same = False
                right_text += "\n<small><b>%s</b></small>" % (
                    GLib.markup_escape_text("\u26a0 " + near_note)
                )

            if right_note:
                right_text += "\n<small><b>%s</b></small>" % (
                    GLib.markup_escape_text(right_note)
                )

            if warning:
                left_text += "\n<small><b>%s</b></small>" % (
                    GLib.markup_escape_text("\u26a0 " + warning)
                )

            for change in changes:
                left_text += "\n<small><b>%s</b></small>" % (
                    GLib.markup_escape_text("\u2022 " + change)
                )

            if more_detail[0]:
                # No arrow: the relative is merged in a window of their own.
                left_text += "\n<small><b>%s</b></small>" % GLib.markup_escape_text(
                    _("incoming has more detail")
                )
            if more_detail[1]:
                right_text += "\n<small><b>%s</b></small>" % GLib.markup_escape_text(
                    _("◀ tree has more detail")
                )

            new_picture = new_picture and key is not None
            if new_picture:
                left_text += "\n<small><b>%s</b></small>" % GLib.markup_escape_text(
                    _("new image ▶")
                )
            new_source = bool(new_handles) and key is not None
            # The tree's event already says all the incoming one does, or
            # more: merging leaves its date and place and adds the sources.
            keeps_event = (
                new_source
                and isinstance(left_obj, Event)
                and isinstance(right_obj, Event)
                and event_covers(td, right_obj, sd, left_obj)
            )
            if not hasattr(self, "_sources_only"):
                self._sources_only: dict[str, bool] = {}
            if key is not None:
                # A birth or death is listed twice; its first row decides.
                self._sources_only.setdefault(key, keeps_event)
            if not hasattr(self, "_one_by_one"):
                self._one_by_one: set[str] = set()
            if key is not None and (
                warning or key.startswith(BLANK_CITATION_KIND + ":")
            ):
                self._one_by_one.add(key)
            if new_source and not condensed:
                left_text += "\n<small><b>%s</b></small>" % GLib.markup_escape_text(
                    _("new source ▶")
                )

            supports_alt = (
                key in ("birth_event", "death_event")
                and left_obj is not None
                and right_obj is not None
            )
            if supports_alt:
                try:
                    date_cmp = compare_date_specificity(
                        left_obj.get_date_object(), right_obj.get_date_object()
                    )
                except Exception:
                    date_cmp = 0
                try:
                    s_pl = safe_get_place(sd, left_obj.get_place_handle())
                    t_pl = safe_get_place(td, right_obj.get_place_handle())
                    place_cmp = compare_place_specificity(s_pl, t_pl, sd, td)
                except Exception:
                    place_cmp = 0

                if date_cmp < 0 or place_cmp < 0:
                    right_text += (
                        "\n<small><b>%s</b></small>"
                        % GLib.markup_escape_text(
                            _("◀ tree has more detail: => keeps it, adds new sources")
                            if keeps_event
                            else _("◀ tree has more detail")
                        )
                    )
                elif date_cmp > 0 or place_cmp > 0:
                    left_text += "\n<small><b>%s</b></small>" % GLib.markup_escape_text(
                        _("incoming has more detail ▶")
                    )

            if is_nullable_identity:
                can_merge = key is not None and bool(ls) and not rs
            else:
                can_merge = (
                    key is not None
                    and bool(ls)
                    and (new_picture or new_source or bool(changes) or not same)
                )
            s_rel, t_rel = relatives
            can_compare = (
                not can_merge
                and bool(more_detail[0] or near_note)
                and s_rel is not None
                and t_rel is not None
                and s_rel.handle not in getattr(self, "_open_people", ())
            )
            if can_merge:
                self._mergeable_count += 1
            if can_compare:
                self._relatives_to_compare = True
            if not getattr(self, "_show", True):
                # Nobody will see the row: what it offers is all there is to it.
                return

            left_cell = create_diff_cell(left_text, not same, 0.0)
            right_cell = create_diff_cell(right_text, not same, 0.0)
            self._value_column_size_group.add_widget(left_cell)
            self._value_column_size_group.add_widget(right_cell)
            btn = None
            if key is not None:

                def _create_btn() -> Gtk.Button:
                    """Return the arrow button for a relative row."""
                    if supports_alt:
                        try:
                            return self._make_arrow(
                                key, label or _("Child"), supports_alternate=True
                            )
                        except TypeError:
                            return self._make_arrow(key, label or _("Child"))
                    return self._make_arrow(key, label or _("Child"))

                if can_merge:
                    btn = _create_btn()
            if can_compare and s_rel is not None and t_rel is not None:
                btn = self._make_compare_button(s_rel, t_rel)
            gap = btn if btn is not None else Gtk.Label(label="")
            grid.attach(left_cell, 0, self._row_index, 1, 1)
            grid.attach(gap, 1, self._row_index, 1, 1)
            grid.attach(right_cell, 2, self._row_index, 1, 1)
            self._row_index += 1
            if condensed:
                grid.attach(
                    create_source_lists(left_entries, right_entries, new_handles),
                    0,
                    self._row_index,
                    3,
                    1,
                )
                self._row_index += 1

        def rel_items(db: Any, person: Person, role: str) -> list[Person]:
            """Return a person's relatives in one role, sorted."""
            if role == "spouse":
                items = self._spouses(db, person)
            elif role == "child":
                items = self._children(db, person)
            else:
                items = self._parents(db, person, role)
            # By name, then birth year, as in the compare window, so rows
            # that do not pair up still line up in the same order.
            return self._sorted_relatives(db, items)

        def rel_sources(
            db: Any, person: Person | None, other: Person | None, role: str
        ) -> list[Any] | None:
            """
            Return the objects whose citations source a relationship:
            the family and the person's child reference for a parent, the
            family and its marriage events for a spouse, the child
            reference for a child. ``None`` when there is no related person.
            """
            if person is None or other is None:
                return None
            objs: list[Any] = []
            try:
                if role in ("father", "mother"):
                    for fh in person.get_parent_family_handle_list():
                        fam = safe_get_family(db, fh)
                        if fam and other.handle in (
                            fam.get_father_handle(),
                            fam.get_mother_handle(),
                        ):
                            objs.append(fam)
                            objs.extend(
                                r
                                for r in fam.get_child_ref_list()
                                if r.ref == person.handle
                            )
                elif role == "spouse":
                    for fh in person.get_family_handle_list():
                        fam = safe_get_family(db, fh)
                        if fam and other.handle in (
                            fam.get_father_handle(),
                            fam.get_mother_handle(),
                        ):
                            objs.append(fam)
                            for ev_ref in fam.get_event_ref_list():
                                ev = safe_get_event(db, ev_ref.ref)
                                if ev and ev.get_type() == EventType.MARRIAGE:
                                    objs.append(ev)
                else:
                    for fh in person.get_family_handle_list():
                        fam = safe_get_family(db, fh)
                        if fam:
                            objs.extend(
                                r
                                for r in fam.get_child_ref_list()
                                if r.ref == other.handle
                            )
            except Exception:
                LOG.debug("Could not gather relationship citations", exc_info=True)
            return objs

        genders = {
            Person.MALE: _("Male"),
            Person.FEMALE: _("Female"),
            Person.OTHER: _("Other"),
            Person.UNKNOWN: _("Unknown"),
        }

        # A parent's or spouse's "death" may come from the record of someone
        # else's, which names them. The sources of the name often include it.
        doubt = doubtful_death(sd, left)
        death_warning = record_warning = ""
        if doubt is not None and doubt.relative is not None:
            death_warning = _(
                "Probably not this person's death: the same record is cited "
                "for the death of %(name)s (%(date)s)."
            ) % {
                "name": name_displayer.display(doubt.relative),
                "date": glocale.date_displayer.display(doubt.date),
            }
            record_warning = _("Includes the record of the death of %s.") % (
                name_displayer.display(doubt.relative)
            )
        elif doubt is not None:
            death_warning = _(
                "No date: check whose death the record is about. It may only "
                "name this person as a parent or spouse."
            )
            record_warning = _("Includes the record cited for the undated death.")

        def sources_warning(obj: Any) -> str:
            """Return the warning for taking all the sources of an object."""
            return record_warning if cites_doubtful_record(sd, doubt, obj) else ""

        # ---------- Individual Details ----------
        section(_("Individual Details"), "individual")
        left_name = left.get_primary_name()
        right_name = right.get_primary_name()
        # "Peggy" for the tree's Margaret is no conflict when the tree lists it.
        also_known = known_first_name(left_name.first_name, right)
        add_row(
            "given_name",
            _("Given Name"),
            left_name.first_name,
            right_name.first_name,
            right_note=(_("◀ also in tree as %s") % also_known if also_known else ""),
        )
        left_surname = surname_text(left_name)
        right_surname = surname_text(right_name)
        add_row(
            "surname",
            _("Surname"),
            left_surname,
            right_surname,
        )
        left_prefix = surname_prefix_text(left_name)
        right_prefix = surname_prefix_text(right_name)
        add_row(
            "surname_prefix",
            _("Surname Prefix"),
            left_prefix,
            right_prefix,
        )
        for key, label, getter in (
            ("nickname", _("Nickname"), "get_nick_name"),
            ("call_name", _("Call Name"), "get_call_name"),
            ("suffix", _("Suffix"), "get_suffix"),
            ("title", _("Title"), "get_title"),
        ):
            left_value = getattr(left_name, getter)()
            right_value = getattr(right_name, getter)()
            if left_value or right_value:
                add_row(key, label, left_value, right_value)
        add_row(
            "name_sources" if left_name.get_citation_list() else None,
            _("Name Sources"),
            sources_value(sd, left_name),
            sources_value(td, right_name),
            left_obj=left_name,
            right_obj=right_name,
            is_sources=True,
            new_picture=has_new_pictures(
                td, right_name, sd, left_name, cited_only=True
            ),
            warning=sources_warning(left_name),
        )
        add_row(
            "gender",
            _("Gender"),
            genders.get(left.get_gender(), _("Unknown")),
            genders.get(right.get_gender(), _("Unknown")),
        )

        def known_event(s_event: Any, t_event: Any) -> Any:
            """Return the tree event if the incoming one adds nothing to it."""
            if s_event is None or t_event is None:
                return None
            return t_event if adds_nothing(td, t_event, sd, s_event) else None

        def known_vital(s_event: Any, t_event: Any) -> Any:
            """
            Return the tree's birth or death that already holds all of the
            incoming one: the primary one, else an alternate.
            """
            known = known_event(s_event, t_event)
            if known is not None or s_event is None:
                return known
            for ref in right.get_event_ref_list():
                other = safe_get_event(td, ref.ref)
                if other is not None and event_kind(other) == event_kind(s_event):
                    known = known or known_event(s_event, other)
            return known

        def kept_apart(s_event: Any, t_event: Any) -> str:
            """Return the remark for a birth or death merging keeps apart."""
            if s_event is None or t_event is None:
                return ""
            if known_vital(s_event, t_event) is not None:
                return ""
            if not events_conflict(td, t_event, sd, s_event):
                return ""
            return _("◀ stays: the incoming one differs and is added as an alternate")

        l_b = self._event_for(sd, left, "birth")
        r_b = self._event_for(td, right, "birth")
        s_birth = safe_get_event(sd, l_b[2]) if l_b[2] else None
        t_birth = safe_get_event(td, r_b[2]) if r_b[2] else None
        add_row(
            "birth_event",
            _("Birth"),
            self._event_display_from(l_b),
            self._event_display_from(r_b),
            left_obj=s_birth,
            right_obj=t_birth,
            in_tree_as=known_vital(s_birth, t_birth),
            right_note=kept_apart(s_birth, t_birth),
            new_picture=has_new_pictures(td, t_birth, sd, s_birth),
        )
        l_d = self._event_for(sd, left, "death")
        r_d = self._event_for(td, right, "death")
        s_death = safe_get_event(sd, l_d[2]) if l_d[2] else None
        t_death = safe_get_event(td, r_d[2]) if r_d[2] else None
        add_row(
            "death_event",
            _("Death"),
            self._event_display_from(l_d),
            self._event_display_from(r_d),
            left_obj=s_death,
            right_obj=t_death,
            in_tree_as=known_vital(s_death, t_death),
            right_note=kept_apart(s_death, t_death),
            new_picture=has_new_pictures(td, t_death, sd, s_death),
            warning=death_warning,
        )
        add_row(
            "fsid",
            _("FamilySearch ID"),
            get_fsftid(left),
            get_fsftid(right),
            is_nullable_identity=True,
        )

        add_row(
            "person_sources" if left.get_citation_list() else None,
            _("Person Sources"),
            sources_value(sd, left),
            sources_value(td, right),
            left_obj=left,
            right_obj=right,
            is_sources=True,
            new_picture=has_new_pictures(td, right, sd, left, cited_only=True),
            warning=sources_warning(left),
        )

        def note_missing_relative(key: str, s_rel: Person, text: str) -> None:
            """Remember a relative row whose relative the tree lacks."""
            if self.gwizard.target_person_for(s_rel.handle) is not None:
                return
            # A near match is for the user to decide on: it is not added.
            if s_rel.handle in (self.gwizard.context.get("refused_matches") or {}):
                return
            if not hasattr(self, "_missing_relatives"):
                self._missing_relatives = {}
            self._missing_relatives[key] = text

        def relative_detail(
            s_rel: Person | None, t_rel: Person | None
        ) -> tuple[bool, bool]:
            """Return which side of a paired relative has more detail."""
            if s_rel is None or t_rel is None:
                return False, False
            return compare_person_detail(s_rel, sd, t_rel, td)

        def near_note(s_rel: Person | None, t_rel: Person | None) -> str:
            """Return the remark for two relatives who are a near match."""
            if s_rel is None or t_rel is None:
                return ""
            if self.gwizard.target_person_for(s_rel.handle) is not None:
                return ""
            if self.gwizard.near_match(s_rel.handle) != t_rel.handle:
                return ""
            if self.gwizard.doubtful_pair(s_rel.handle) == t_rel.handle:
                return _("the closest match, but the first names differ: compare them")
            if self.gwizard.gender_conflict(s_rel.handle) != t_rel.handle:
                if self.gwizard.same_birthday(s_rel.handle) == t_rel.handle:
                    return _(
                        "same birthday: one child under two names, or twins? "
                        "Compare the two"
                    )
                return _("probably the same person: compare and merge the two")
            if t_rel.get_gender() == Person.MALE:
                return _("same name, but male in your tree and female in the file")
            return _("same name, but female in your tree and male in the file")

        # ---------- Family Relations ----------
        section(_("Family Relations"), "family_relations")
        for role, title in (
            ("father", _("Father")),
            ("mother", _("Mother")),
            ("spouse", _("Spouse")),
        ):
            t_items = rel_items(td, right, role)
            s_items = rel_items(sd, left, role)
            rows = pair_relatives(s_items, t_items, self.gwizard.target_person_for)
            if role != "spouse":
                # Matches the user decided on, and people already merged or
                # added, are left as they are.
                context = self.gwizard.context
                settled = set(context.get("chosen_pairs") or {})
                settled.update(context.get("person_map") or {})
                rows = pair_known_parents(rows, sd, td, settled)
            rows = pair_near_matches(rows, self.gwizard.near_match)
            for s_rel, t_rel in rows:
                t_text = self._related_text(t_rel, td) if t_rel else ""
                s_text = self._related_text(s_rel, sd) if s_rel else ""
                # A relative the tree person already has needs no arrow.
                relative_key = (
                    role + ":" + s_rel.handle if s_rel and not t_rel else None
                )
                if relative_key and not hiding[0]:
                    note_missing_relative(relative_key, s_rel, s_text)
                add_row(
                    relative_key,
                    title,
                    s_text,
                    t_text,
                    left_obj=rel_sources(sd, left, s_rel, role),
                    right_obj=rel_sources(td, right, t_rel, role),
                    more_detail=relative_detail(s_rel, t_rel),
                    relatives=(s_rel, t_rel),
                    near_note=near_note(s_rel, t_rel),
                )

        # ---------- Children ----------
        section(_("Children"), "children")
        t_items = rel_items(td, right, "child")
        s_items = rel_items(sd, left, "child")
        rows = pair_relatives(s_items, t_items, self.gwizard.target_person_for)
        birthdays = same_birthdays(td, t_items)
        for s_rel, t_rel in pair_near_matches(rows, self.gwizard.near_match):
            t_text = self._related_text(t_rel, td) if t_rel else ""
            s_text = self._related_text(s_rel, sd) if s_rel else ""
            child_key = "child:" + s_rel.handle if s_rel and not t_rel else None
            if child_key and not hiding[0]:
                note_missing_relative(child_key, s_rel, s_text)
            add_row(
                child_key,
                "",
                s_text,
                t_text,
                show_label=False,
                left_obj=rel_sources(sd, left, s_rel, "child"),
                right_obj=rel_sources(td, right, t_rel, "child"),
                more_detail=relative_detail(s_rel, t_rel),
                relatives=(s_rel, t_rel),
                near_note=near_note(s_rel, t_rel),
                right_note=(
                    _("same birthday as %s: twins, or one child twice?")
                    % birthdays[t_rel.handle]
                    if t_rel and t_rel.handle in birthdays
                    else ""
                ),
            )

        # ---------- Events & Other Records ----------
        section(_("Events & Other Records"), "events")
        primary_source_fields = {
            handle: field
            for handle, field in (
                (l_b[2], "birth_event"),
                (l_d[2], "death_event"),
            )
            if handle
        }
        source_groups = person_events_by_type(sd, left)
        target_groups = person_events_by_type(td, right)

        # Pair on event data, not rendered text: the same event can be written
        # differently on the two sides. The apply step pairs the same way.
        for s_handle, t_handle in pair_events(
            sd,
            [handle for group in source_groups.values() for handle in group],
            td,
            [handle for group in target_groups.values() for handle in group],
        ):
            s_event = safe_get_event(sd, s_handle) if s_handle else None
            t_event = safe_get_event(td, t_handle) if t_handle else None
            shown = s_event or t_event
            if shown is None:
                continue
            source_event_key: str | None = (
                primary_source_fields.get(s_handle, "event:" + s_handle)
                if s_handle
                else None
            )
            known = known_event(s_event, t_event)
            type_note = ""
            if s_event is not None and t_event is not None and known is None:
                tree_type = str(t_event.get_type())
                if tree_type != str(s_event.get_type()):
                    # The same type by another name, such as "Military".
                    type_note = _("◀ in tree as %s") % tree_type
            add_row(
                source_event_key,
                str(shown.get_type()),
                self._event_line_from(sd, s_event) if s_event else "",
                self._event_line_from(td, t_event) if t_event else "",
                left_obj=s_event,
                right_obj=t_event,
                in_tree_as=known,
                right_note=type_note,
                new_picture=has_new_pictures(td, t_event, sd, s_event),
                warning=death_warning if s_handle and s_handle == l_d[2] else "",
            )

        # ---------- Citations Without a Page ----------
        # A tree citation that names only a source, beside the page of it
        # the incoming person cites for the same event. Whether the tree's
        # means that page is for the user to say, one by one.
        blanks = blank_citations(td, right, sd, left)
        if blanks:
            section(_("Citations Without a Page"), "blank_citations")
        for blank in blanks:
            s_citation = sd.get_citation_from_handle(blank.incoming_handle)
            t_citation = td.get_citation_from_handle(blank.tree_handle)
            source = safe_get_source(td, t_citation.get_reference_handle())
            add_row(
                blank.key,
                source.get_title() if source is not None else _("Citation"),
                self._blank_citation_text(
                    sd, blank.incoming_event, _plain_text(s_citation.get_page())
                ),
                self._blank_citation_text(td, blank.tree_event, _("no page")),
                new_picture=has_new_pictures(
                    td, t_citation, sd, s_citation, own_only=True
                ),
            )

        # ---------- Other Details ----------
        # Alternate names, attributes, addresses and notes are added to the
        # person, never replaced, so each incoming item the tree person
        # lacks gets an arrow that copies it over.
        other_rows = [
            (kind, row)
            for kind in EXTRA_KINDS
            for row in pair_extra_items(kind, left, sd, right, td)
        ]
        if other_rows:
            section(_("Other Details"), "other")
        for kind, (s_index, s_item, _t_index, t_item) in other_rows:
            add_row(
                (
                    "%s:%d" % (kind, s_index)
                    if s_item is not None and t_item is None and s_index is not None
                    else None
                ),
                extra_label(kind),
                extra_text(kind, s_item, sd, td) if s_item is not None else "",
                extra_text(kind, t_item, td) if t_item is not None else "",
                # Notes, links and media carry no citations of their own to show.
                left_obj=s_item if kind not in ("note", "url", "media") else None,
                right_obj=t_item if kind not in ("note", "url", "media") else None,
            )

        # ---------- Families ----------
        # The families the incoming person heads, set against the tree's
        # counterparts. An arrow merges one family: it adds a family the
        # tree lacks, fills in missing events and members, and takes the
        # incoming relationship type.
        family_entries = (
            self.gwizard.family_compare(left.handle, right.handle)
            if right.handle
            else []
        )
        if family_entries:
            section(_("Families"), "families")
        for entry in family_entries:
            add_row(
                (
                    "family:%s" % entry["sf_handle"]
                    if entry["differences"] and entry["actionable"]
                    else None
                ),
                _("Family"),
                entry["source_text"],
                entry["target_text"],
                changes=entry["changes"],
            )

    # ------------------------------------------------------------------
    # Data helpers
    # ------------------------------------------------------------------
    def _event_year(self, db: Any, person: Person, kind: str) -> str:
        """
        Return the year of the person's birth/death event, or ''.
        ``kind`` is 'birth' or 'death'.
        """
        try:
            _date, _place, handle = self._event_for(db, person, kind)
            if not handle:
                return ""
            event = safe_get_event(db, handle)
            if event:
                return str(event.get_date_object().get_year() or "")
        except Exception:
            pass
        return ""

    def _event_for(
        self, db: Any, person: Person, kind: str
    ) -> tuple[str, str | None, EventHandle | None]:
        """
        Return (date_display, place_name, event_handle) for the person's
        birth/death event, or ('', None, None). ``kind`` is 'birth' or
        'death'.
        """
        if kind == "birth":
            ref = vital_event_ref(db, person, "birth")
        else:
            ref = vital_event_ref(db, person, "death")
        if not ref:
            return "", None, None
        try:
            event = safe_get_event(db, ref.ref)
            if not event:
                return "", None, None
            # Same place name and spacing as the Events & Other Records
            # lines, so one event reads the same in both places.
            date_str = " ".join(
                glocale.date_displayer.display(event.get_date_object()).split()
            )
            place = ""
            ph = event.get_place_handle()
            if ph:
                place_obj = safe_get_place(db, ph)
                if place_obj:
                    place = " ".join((place_obj.get_name().get_value() or "").split())
            return date_str, place or None, event.handle
        except Exception:
            return "", None, None

    def _event_display_from(self, event: tuple[str, str | None, str | None]) -> str:
        """Format a birth/death event tuple for display."""
        date_str, place, _handle = event
        return ", ".join(p for p in (date_str, place or "") if p)

    def _blank_citation_text(self, db: Any, handle: EventHandle, page: str) -> str:
        """Return a citation's page and the event it is cited for."""
        event = safe_get_event(db, handle)
        return _("%(page)s (for %(event)s: %(details)s)") % {
            "page": page,
            "event": str(event.get_type()) if event is not None else "",
            "details": self._event_line_from(db, event),
        }

    def _event_line_from(self, db: Any, event: Any) -> str:
        """
        Return an event's date, place, and description for display.

        Each part has its whitespace collapsed (leading, trailing and
        embedded runs), matching the compare window's event lines.
        """
        if not event:
            return ""
        date_str = " ".join(
            glocale.date_displayer.display(event.get_date_object()).split()
        )
        place = ""
        ph = event.get_place_handle()
        if ph:
            try:
                place_obj = safe_get_place(db, ph)
                if place_obj:
                    place = " ".join((place_obj.get_name().get_value() or "").split())
            except Exception:
                pass
        details = ", ".join(p for p in (date_str, place) if p)
        description = " ".join((event.get_description() or "").split())
        if description:
            details += f" ({description})" if details else description
        return details

    def _vitals_text(self, person: Person, db: Any) -> str:
        """
        Return the compact vital summary for a person in the form
        ``b.<year> (<birth place>) d.<year>``, or ''.
        """
        birth_year = self._event_year(db, person, "birth")
        death_year = self._event_year(db, person, "death")
        birth_place: str | None = ""
        try:
            _d, birth_place, _h = self._event_for(db, person, "birth")
        except Exception:
            pass
        birth_part = ""
        if birth_year:
            birth_part = "b. %s" % birth_year
            if birth_place:
                birth_part += " (%s)" % birth_place
        parts = [
            p for p in (birth_part, "d. %s" % death_year if death_year else "") if p
        ]
        return " ".join(parts)

    def _related_text(self, person: Person, db: Any) -> str:
        """
        Return ``<display name> (b.<year> ... d.<year>)`` for a related
        person, omitting the parenthetical when no vitals are known.
        """
        name = name_displayer.display(person)
        vitals = self._vitals_text(person, db)
        return "%s (%s)" % (name, vitals) if vitals else name

    def _sorted_relatives(self, db: Any, persons: list[Person]) -> list[Person]:
        """
        Return relatives sorted by display name, then birth year (undated
        last), whatever order the tree stores them in.
        """

        def sort_key(related: Person) -> tuple[str, bool, str]:
            """Return the (name, no year, year) sort key of a relative."""
            try:
                name = name_displayer.display(related).casefold()
            except Exception:
                name = ""
            year = self._event_year(db, related, "birth")
            return (name, not year, year.zfill(4))

        return sorted(persons, key=sort_key)

    def _parents(self, db: Any, person: Person, role: str) -> list[Person]:
        """Return the person's fathers or mothers, depending on role."""
        out = []
        seen = set()
        for fh in person.get_parent_family_handle_list():
            fam = safe_get_family(db, fh)
            if not fam:
                continue
            handle = (
                fam.get_father_handle() if role == "father" else fam.get_mother_handle()
            )
            if handle and handle not in seen:
                seen.add(handle)
                person_obj = safe_get_person(db, handle)
                if person_obj:
                    out.append(person_obj)
        return out

    def _spouses(self, db: Any, person: Person) -> list[Person]:
        """Return the person's spouses."""
        out = []
        seen = set()
        for fh in person.get_family_handle_list():
            fam = safe_get_family(db, fh)
            if not fam:
                continue
            fh_ = fam.get_father_handle()
            mh = fam.get_mother_handle()
            handle = mh if fh_ == person.handle else fh_
            if handle and handle not in seen:
                seen.add(handle)
                person_obj = safe_get_person(db, handle)
                if person_obj:
                    out.append(person_obj)
        return out

    def _children(self, db: Any, person: Person) -> list[Person]:
        """Return the person's children."""
        out = []
        seen = set()
        for fh in person.get_family_handle_list():
            fam = safe_get_family(db, fh)
            if not fam:
                continue
            for child_ref in fam.get_child_ref_list():
                handle = child_ref.ref
                if handle in seen:
                    continue
                seen.add(handle)
                child = safe_get_person(db, handle)
                if child:
                    out.append(child)
        return out

    # ------------------------------------------------------------------
    # Data-loss checks (warning before a merge overwrites better data)
    # ------------------------------------------------------------------

    def _check_data_loss(self) -> list[str]:
        """
        Return a line for each chosen value that replaces a different one
        in the tree without keeping it.

        Everything else a merge does keeps what the tree holds: an empty
        incoming value never clears a field, a replaced given name or
        surname is kept as an alternate name, the more detailed date and
        place of a birth or death stay, one that disagrees with the tree's
        becomes an alternate event, and other events are added.
        """
        if self.target_person is None:
            return []
        incoming = self.source_person.get_primary_name()
        current = self.target_person.get_primary_name()
        warnings: list[str] = []
        for key, label, getter in (
            ("nickname", _("Nickname"), "get_nick_name"),
            ("call_name", _("Call Name"), "get_call_name"),
            ("suffix", _("Suffix"), "get_suffix"),
            ("title", _("Title"), "get_title"),
        ):
            if self._resolutions.get(key) != "source":
                continue
            s_val = (getattr(incoming, getter)() or "").strip()
            t_val = (getattr(current, getter)() or "").strip()
            if s_val and t_val and s_val != t_val:
                warnings.append(
                    _("%(field)s '%(old)s' would be replaced by '%(new)s'.")
                    % {"field": label, "old": t_val, "new": s_val}
                )
        return warnings

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------
    def _make_arrow(
        self, key: str, label: str, supports_alternate: bool = False
    ) -> Gtk.Button:
        """
        Build an action button that transfers or merges the source value
        into the current family tree when clicked.
        """
        # A birth or death is listed twice (Individual Details and Events),
        # so every button of a field shows and changes the same choice.
        if not hasattr(self, "_key_buttons"):
            self._key_buttons: dict[str, list[Gtk.Button]] = {}
            self._alternate_keys: set[str] = set()
        if supports_alternate:
            self._alternate_keys.add(key)
        supports_alternate = key in self._alternate_keys
        sources_only = self._sources_only.get(key, False)
        btn = Gtk.Button(label=_("=>"))
        self._key_buttons.setdefault(key, []).append(btn)
        if supports_alternate and sources_only:
            btn.set_tooltip_text(
                _(
                    "Click to keep your tree's date and place and add the new "
                    "sources to it;\n"
                    "click again to add as Alternate event (+ALT);\n"
                    "click again to keep tree value."
                )
            )
        elif sources_only:
            btn.set_tooltip_text(
                _(
                    "Click to keep your tree's date and place and add the new "
                    "sources to it;\n"
                    "click again to keep tree value."
                )
            )
        elif supports_alternate:
            btn.set_tooltip_text(
                _(
                    "Click to merge (upgrades lower-detail fields and adds citations);\n"
                    "click again to add as Alternate event (+ALT);\n"
                    "click again to keep tree value."
                )
            )
        else:
            btn.set_tooltip_text(
                _("Move %s to current family tree;\nclick again to keep tree value.")
                % label
            )
        btn.connect("clicked", self.cb_field_clicked, key, supports_alternate)
        return btn

    def _make_compare_button(self, s_rel: Person, t_rel: Person) -> Gtk.Button:
        """Build the button that opens a relative's own merge window."""
        btn = Gtk.Button(label=_("Compare..."))
        btn.set_valign(Gtk.Align.CENTER)
        btn.set_tooltip_text(
            _("Compare and merge %s in a separate window.")
            % name_displayer.display(s_rel)
        )
        btn.connect("clicked", self.cb_compare_relative, s_rel.handle, t_rel.handle)
        if not hasattr(self, "_compare_rows"):
            self._compare_rows: list[
                tuple[tuple[PersonHandle, PersonHandle], Gtk.Button]
            ] = []
        self._compare_rows.append(((s_rel.handle, t_rel.handle), btn))
        return btn

    def _is_compared(self, pair: tuple[PersonHandle, PersonHandle]) -> bool:
        """
        Return True when the user is done with a relative: their window was
        opened from any merge window and closed, or they were merged already.
        """
        context = self.gwizard.context
        return (
            pair in context.get("compared_relatives", ())
            or (context.get("person_map") or {}).get(pair[0]) == pair[1]
        )

    def _update_buttons(self) -> None:
        """
        Enable the buttons at the bottom. "Select All" waits until every
        relative with a "Compare..." button has been looked at.
        """
        waiting = set()
        for pair, button in getattr(self, "_compare_rows", []):
            if self._is_compared(pair):
                button.set_label(_("\u2713 Compare..."))
            else:
                waiting.add(pair)
        can_merge = self._mergeable_count > 0
        self._btn_apply.set_sensitive(can_merge)
        self._btn_select_none.set_sensitive(can_merge)
        self._btn_select_all.set_sensitive(can_merge and not waiting)
        self._btn_select_all.set_label(
            _("Select All (%d to compare first)") % len(waiting)
            if can_merge and waiting
            else _("Select All")
        )

    def cb_compare_relative(
        self, _button: Gtk.Button, s_handle: PersonHandle, t_handle: PersonHandle
    ) -> None:
        """
        Open the merge window for a relative. What is merged there is saved
        at once; the choices made in this window are kept.
        """
        # Closing the window without merging anything counts as well.
        self.gwizard.context.setdefault("compared_relatives", set()).add(
            (s_handle, t_handle)
        )
        try:
            dialog = GWizardMergeDialog(
                self.dbstate,
                self.gwizard,
                s_handle,
                t_handle,
                parent=self,
                incoming_title=self._incoming_title,
            )
        except HandleError as error:
            show_copyable_error(_("Cannot open this person"), str(error), parent=self)
            self._update_buttons()
            return
        try:
            response = dialog.run()
            changed = response == Gtk.ResponseType.OK or dialog.tree_changed
        finally:
            dialog.destroy()
        self.present()
        if changed:
            self.tree_changed = True
            self._refresh()
        else:
            self._update_buttons()

    def _refresh(self) -> None:
        """Show the tree as it is now, keeping the choices still offered."""
        self.target_person = safe_get_person(self.target_db, self.target_handle)
        chosen = self._resolutions
        add_relatives = (
            self._relatives_check is None or self._relatives_check.get_active()
        )
        for container in (self._grid, self._relatives_box):
            for child in container.get_children():
                child.destroy()
        self._resolutions = {}
        self._key_buttons = {}
        self._alternate_keys = set()
        self._sources_only = {}
        self._one_by_one = set()
        self._compare_rows = []
        self._relatives_to_compare = False
        self._mergeable_count = 0
        self._missing_relatives = {}
        self._relatives_check = None
        self._populate_fields()
        self._build_relatives_option()
        if self._relatives_check is not None:
            self._relatives_check.set_active(add_relatives)
        for key, choice in chosen.items():
            buttons = self._key_buttons.get(key)
            if not buttons or (
                choice == "alternate" and key not in self._alternate_keys
            ):
                continue
            self._resolutions[key] = choice
            for button in buttons:
                button.set_label(
                    choice_label(choice, self._sources_only.get(key, False))
                )
        self._update_buttons()
        self.show_all()

    def cb_field_clicked(
        self, button: Gtk.Button, key: str, supports_alternate: bool = False
    ) -> None:
        """
        Record the user's choice to merge or add the source value.
        """
        current = self._resolutions.get(key)
        if current is None:
            self._resolutions[key] = "source"
        elif current == "source" and (
            supports_alternate or key in getattr(self, "_alternate_keys", ())
        ):
            self._resolutions[key] = "alternate"
        else:
            # The last click takes the choice back (keep the tree value).
            self._resolutions.pop(key, None)
        label = choice_label(
            self._resolutions.get(key),
            getattr(self, "_sources_only", {}).get(key, False),
        )
        for shown in getattr(self, "_key_buttons", {}).get(key) or [button]:
            shown.set_label(label)

    def cb_select_all(self, _button: Gtk.Button) -> None:
        """
        Choose the incoming value of every row that has a button. Choices
        already made, such as +ALT, stay; so do the rows that are to be
        chosen one by one.
        """
        for key, buttons in getattr(self, "_key_buttons", {}).items():
            if key in self._resolutions or key in self._one_by_one:
                continue
            self._resolutions[key] = "source"
            for button in buttons:
                button.set_label(
                    choice_label("source", self._sources_only.get(key, False))
                )

    def cb_select_none(self, _button: Gtk.Button) -> None:
        """Take back every choice, which keeps the tree's values."""
        self._resolutions.clear()
        for buttons in getattr(self, "_key_buttons", {}).values():
            for button in buttons:
                button.set_label(choice_label(None))

    def _find_dangling_references(self) -> dict[str, list[str]]:
        """
        Scan selected resolutions to find referenced objects (Notes, Media,
        Citations, Sources, Repositories) that do not exist in target DB.
        """
        missing: dict[str, set[str]] = {
            "note": set(),
            "media": set(),
            "source": set(),
            "citation": set(),
            "repository": set(),
        }

        # Gather the primary source objects that will be copied/merged
        events_to_scan = []
        people_to_scan = []
        source_matcher = SourceMatcher(self.target_db)
        matched_sources: set[str] = set()
        self._matched_sources = matched_sources
        extra_citations: list[CitationHandle] = []
        # Objects (LDS ordinances, media references) whose own notes and
        # citations are scanned once the helpers below exist.
        scan_later: list[Any] = []

        if not self.target_handle:  # Adding as new person
            people_to_scan.append(self.source_person)
            # Birth / death
            sb_ref = self.source_person.get_birth_ref()
            if sb_ref:
                events_to_scan.append(sb_ref.ref)
            sd_ref = self.source_person.get_death_ref()
            if sd_ref:
                events_to_scan.append(sd_ref.ref)
            extra_citations.extend(
                self.source_person.get_primary_name().get_citation_list()
            )
            for ordinance in self.source_person.get_lds_ord_list():
                scan_later.append(ordinance)
            for mref in self.source_person.get_media_list():
                scan_later.append(mref)
        else:
            # Merging
            # Check birth_event
            # The same events the Birth/Death rows show and the merge copies.
            if self._resolutions.get("birth_event") == "source":
                sb_ref = vital_event_ref(self.source_db, self.source_person, "birth")
                if sb_ref:
                    events_to_scan.append(sb_ref.ref)
            # Check death_event
            if self._resolutions.get("death_event") == "source":
                sd_ref = vital_event_ref(self.source_db, self.source_person, "death")
                if sd_ref:
                    events_to_scan.append(sd_ref.ref)
            # Check other custom events
            for key, val in self._resolutions.items():
                if val == "source" and key.startswith("event:"):
                    s_evt_h = key.split(":", 1)[1]
                    events_to_scan.append(s_evt_h)
            if self._resolutions.get("name_sources") == "source":
                extra_citations.extend(
                    self.source_person.get_primary_name().get_citation_list()
                )
            if self._resolutions.get("person_sources") == "source":
                extra_citations.extend(self.source_person.get_citation_list())
            if self.target_person is not None and any(
                key.startswith(BLANK_CITATION_KIND + ":") for key in self._resolutions
            ):
                # A completed citation gets the incoming one's notes and
                # pictures; the citation and its source are in the tree.
                for blank in blank_citations(
                    self.target_db,
                    self.target_person,
                    self.source_db,
                    self.source_person,
                ):
                    if blank.key in self._resolutions:
                        scan_later.append(
                            self.source_db.get_citation_from_handle(
                                blank.incoming_handle
                            )
                        )

        # Helper to check target DB existence
        def target_has_note(h: NoteHandle) -> bool:
            """Return True when the target tree has the note."""
            try:
                return bool(self.target_db.get_note_from_handle(h))
            except Exception:
                return False

        def target_has_media(h: MediaHandle) -> bool:
            """Return True when the target tree has the media object."""
            try:
                return bool(self.target_db.get_media_from_handle(h))
            except Exception:
                return False

        def target_has_citation(h: CitationHandle) -> bool:
            """Return True when the target tree has the citation."""
            try:
                return bool(self.target_db.get_citation_from_handle(h))
            except Exception:
                return False

        def target_has_source(h: SourceHandle) -> bool:
            """Return True when the target tree has the source."""
            try:
                return bool(safe_get_source(self.target_db, h))
            except Exception:
                return False

        def target_has_repo(h: RepositoryHandle) -> bool:
            """Return True when the target tree has the repository."""
            try:
                return bool(self.target_db.get_repository_from_handle(h))
            except Exception:
                return False

        # Recursively resolve references
        def scan_notes(nh_list: list[NoteHandle]) -> None:
            """Record the notes the target tree lacks."""
            for nh in nh_list:
                if nh and not target_has_note(nh):
                    missing["note"].add(nh)

        def scan_media(mref_list: list[Any]) -> None:
            """Record the media objects the target tree lacks, with their notes."""
            for mref in mref_list:
                mh = mref.get_reference_handle()
                if mh and mh not in missing["media"] and not target_has_media(mh):
                    missing["media"].add(mh)
                    # Scan media notes
                    try:
                        s_med = self.source_db.get_media_from_handle(mh)
                        if s_med:
                            scan_notes(s_med.get_note_list())
                            for ch in s_med.get_citation_list():
                                scan_citation(ch)
                    except Exception:
                        pass

        def scan_repository(rh: RepositoryHandle | None) -> None:
            """Record a repository the target tree lacks, with its notes."""
            if rh and not target_has_repo(rh):
                missing["repository"].add(rh)
                # Scan repo notes
                try:
                    s_rep = self.source_db.get_repository_from_handle(rh)
                    if s_rep:
                        scan_notes(s_rep.get_note_list())
                except Exception:
                    pass

        def scan_source(sh: SourceHandle | None) -> None:
            """Record a source the target tree lacks, with what it refers to."""
            if not sh or target_has_source(sh):
                return
            s_src = safe_get_source(self.source_db, sh)
            if s_src is not None and source_matcher.find(s_src)[0]:
                # Same source already in the tree: it is reused, not copied.
                matched_sources.add(sh)
                return
            missing["source"].add(sh)
            try:
                if s_src:
                    scan_notes(s_src.get_note_list())
                    scan_media(s_src.media_list)
                    for rref in s_src.reporef_list:
                        scan_repository(rref.get_reference_handle())
            except Exception:
                pass

        def scan_citation(ch: CitationHandle | None) -> None:
            """Record a citation the target tree lacks, with what it refers to."""
            if ch and ch not in missing["citation"] and not target_has_citation(ch):
                missing["citation"].add(ch)
                try:
                    s_cit = self.source_db.get_citation_from_handle(ch)
                    if s_cit:
                        scan_notes(s_cit.get_note_list())
                        scan_media(s_cit.media_list)
                        scan_source(s_cit.get_reference_handle())
                except Exception:
                    pass

        for p_obj in people_to_scan:
            scan_notes(p_obj.get_note_list())
            scan_media(p_obj.media_list)
            for ch in p_obj.get_citation_list():
                scan_citation(ch)

        for ch in extra_citations:
            scan_citation(ch)

        for eh in events_to_scan:
            try:
                s_evt = safe_get_event(self.source_db, eh)
                if s_evt:
                    scan_notes(s_evt.get_note_list())
                    scan_media(s_evt.media_list)
                    for ch in s_evt.get_citation_list():
                        scan_citation(ch)
            except Exception:
                pass

        # Alternate names, attributes, addresses and notes chosen in the
        # "Other Details" section.
        for key, val in self._resolutions.items():
            kind, _separator, raw_index = key.partition(":")
            if val != "source" or kind not in EXTRA_KINDS or not raw_index.isdigit():
                continue
            chosen = dict(extra_items(kind, self.source_person, self.source_db)).get(
                int(raw_index)
            )
            if chosen is None:
                continue
            if kind == "note":
                scan_notes([self.source_person.get_note_list()[int(raw_index)]])
            elif kind == "media":
                scan_later.append(self.source_person.get_media_list()[int(raw_index)])
            elif kind != "url":
                scan_notes(chosen.get_note_list())
                for ch in chosen.get_citation_list():
                    scan_citation(ch)

        for obj in scan_later:
            scan_notes(obj.get_note_list())
            if isinstance(obj, Citation):
                scan_media(obj.get_media_list())
                continue
            for ch in obj.get_citation_list():
                scan_citation(ch)
            if hasattr(obj, "get_reference_handle"):
                # A media reference: the media itself, and the references'
                # attributes, may bring notes and citations too.
                scan_media([obj])
                for attribute in obj.get_attribute_list():
                    scan_notes(attribute.get_note_list())
                    for ch in attribute.get_citation_list():
                        scan_citation(ch)

        # Families chosen in the "Families" section: the events they would
        # bring and, for a family the tree lacks, the family's own notes and
        # citations.
        chosen_families = [
            key.partition(":")[2]
            for key, val in self._resolutions.items()
            if key.startswith("family:") and val == "source"
        ]
        if chosen_families and self.target_handle:
            entries = {
                entry["sf_handle"]: entry
                for entry in self.gwizard.family_compare(
                    self.source_handle, self.target_handle
                )
            }
            for sf_handle in chosen_families:
                entry = entries.get(sf_handle)
                if entry is None:
                    continue
                for event_handle in entry["event_handles"]:
                    event = safe_get_event(self.source_db, event_handle)
                    if event is not None:
                        scan_notes(event.get_note_list())
                        for ch in event.get_citation_list():
                            scan_citation(ch)
                if entry["tf_handle"] is None:
                    s_family = self.source_db.get_family_from_handle(sf_handle)
                    scan_notes(s_family.get_note_list())
                    for ch in s_family.get_citation_list():
                        scan_citation(ch)

        return {k: list(v) for k, v in missing.items()}

    def cb_apply(self, _button: Gtk.Button) -> None:
        """
        Run the apply step for the collected resolutions and close.
        """
        warnings = self._check_data_loss()
        if warnings:
            msg = _(
                "Accepting these changes would lose information already "
                "in your family tree:\n\n%s\n\n"
                "Continue anyway?"
            ) % "\n".join("• " + w for w in warnings)
            if not ask_copyable_question(_("Confirm Data Loss"), msg, parent=self):
                return

        missing = self._find_dangling_references()
        total_missing = sum(len(lst) for lst in missing.values())

        if total_missing > 0:
            details = []
            count = len(missing["citation"])
            if count:
                details.append(ngettext("%d Citation", "%d Citations", count) % count)
            count = len(missing["source"])
            if count:
                details.append(ngettext("%d Source", "%d Sources", count) % count)
            count = len(missing["note"])
            if count:
                details.append(ngettext("%d Note", "%d Notes", count) % count)
            count = len(missing["media"])
            if count:
                details.append(
                    ngettext("%d Media Record", "%d Media Records", count) % count
                )
            count = len(missing["repository"])
            if count:
                details.append(
                    ngettext("%d Repository", "%d Repositories", count) % count
                )

            msg = _(
                "The data being merged contains references to external objects that "
                "do not exist in your family tree:\n\n"
                "%s\n\n"
                "To prevent broken links, these missing references must be imported "
                "along with your selected details. Do you confirm importing these "
                "missing references?"
            ) % ", ".join(details)

            pictures = media_note(
                [MediaHandle(h) for h in missing["media"]],
                self.source_db,
                self.target_db,
            )
            if pictures:
                msg += "\n\n" + pictures

            if self._matched_sources:
                count = len(self._matched_sources)
                msg += (
                    "\n\n"
                    + ngettext(
                        "%d source already in your family tree will be reused "
                        "(matched by title, author and publication info).",
                        "%d sources already in your family tree will be reused "
                        "(matched by title, author and publication info).",
                        count,
                    )
                    % count
                )

            dialog = Gtk.MessageDialog(
                transient_for=self,
                modal=True,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.YES_NO,
                text=_("Confirm Importing Missing References"),
            )
            dialog.format_secondary_text(msg)
            response = dialog.run()
            dialog.destroy()

            if response != Gtk.ResponseType.YES:
                return

        try:
            applied = self.gwizard.run_step(
                "apply",
                source_person_handle=self.source_handle,
                target_person_handle=self.target_handle,
                resolutions=self._resolutions,
                add_missing_relatives=self.add_missing_relatives,
            )
        except Exception as e:  # pragma: no cover
            # The apply runs in one database transaction that is rolled
            # back when an exception escapes, so nothing was changed.
            LOG.exception("Apply failed: %s", e)
            show_copyable_error(
                _("Merge failed"),
                _("No changes were made to your family tree.\n\n%s") % e,
                parent=self,
            )
            return
        if applied is False:
            show_copyable_error(
                _("Merge failed"),
                _("The selected person could not be found in your family tree."),
                parent=self,
            )
            return
        # The merge is saved; say what it left unlinked or could not copy.
        problems = merge_problems(self.gwizard.context)
        if problems:
            WarningDialog(
                problems[0],
                # The dialog reads this text as Pango markup.
                GLib.markup_escape_text(problems[1]),
                parent=self,
            )
        self.response(Gtk.ResponseType.OK)

    @property
    def add_missing_relatives(self) -> bool:
        """Return True when chosen relatives the tree lacks should be added."""
        return bool(self._relatives_check and self._relatives_check.get_active())

    def cb_cancel(self, _button: Gtk.Button) -> None:
        """Close the dialog without applying anything."""
        self.response(Gtk.ResponseType.CANCEL)
