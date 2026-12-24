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
The "Check before saving" window of the citation, source and repository editors.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbReadBase, DbWriteBase
from gramps.gen.types import AnyHandle
from ..buttonorder import apply_on_realize
from .citationentrycheck import EntryIssue, FixFunction, new_issues

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

RESPONSE_FIX = 1
RESPONSE_AS_TYPED = 2
RESPONSE_EXISTING = 3


# ------------------------------------------------------------
#
# EntryDecision
#
# ------------------------------------------------------------
@dataclass
class EntryDecision:
    """
    What the user chose: save (with any fixes), use the record that is already
    in the tree, or, when ``save`` is False and ``existing`` None, keep editing.
    """

    save: bool = True
    fixes: list[FixFunction] = field(default_factory=list)
    existing: Any = None

    def apply(self, db: DbWriteBase, trans: Any, handle: AnyHandle) -> None:
        """Make the chosen fixes to the record, in the save's transaction."""
        for fix in self.fixes:
            fix(db, trans, handle)


# ------------------------------------------------------------
#
# EntryCheckDialog
#
# ------------------------------------------------------------
class EntryCheckDialog(Gtk.Dialog):
    """Lists the problems found, with a tick box for each that can be fixed."""

    def __init__(
        self,
        issues: list[EntryIssue],
        parent: Gtk.Window | None = None,
        can_use_existing: bool = False,
    ) -> None:
        """Build the window."""
        super().__init__(
            title=_("Check before saving"), transient_for=parent, modal=True
        )
        self.set_default_size(560, -1)
        self.checks: list[tuple[Gtk.CheckButton, FixFunction]] = []
        self.existing = next(
            (issue.existing for issue in issues if issue.existing is not None), None
        )

        content = self.get_content_area()
        content.set_border_width(12)
        content.set_spacing(8)
        fixable = [issue for issue in issues if issue.fix is not None]
        warnings = [issue for issue in issues if issue.fix is None]
        if warnings:
            content.add(self._make_label(_("Please check:"), bold=True))
        for issue in warnings:
            content.add(self._make_label("\u2022 " + issue.text))
        if fixable:
            content.add(self._make_label(_("Can be fixed for you:"), bold=True))
        for issue in fixable:
            assert issue.fix is not None
            check = Gtk.CheckButton()
            check.add(self._make_label(issue.text))
            check.set_active(issue.ticked)
            check.connect("toggled", self.cb_toggled)
            self.checks.append((check, issue.fix))
            content.add(check)

        self.add_button(_("_Keep Editing"), Gtk.ResponseType.CANCEL)
        if self.existing is not None and can_use_existing:
            button = self.add_button(_("_Use Existing"), RESPONSE_EXISTING)
            button.set_tooltip_text(
                _("Use the one already in the tree and discard this one")
            )
        self.add_button(_("Save as _Typed"), RESPONSE_AS_TYPED)
        if fixable:
            self.add_button(_("_Fix and Save"), RESPONSE_FIX)
        self.cb_toggled()
        # With a duplicate, saving at all is the thing to think about.
        default = (
            RESPONSE_FIX
            if fixable and self.existing is None
            else Gtk.ResponseType.CANCEL
        )
        self.set_default_response(default)
        apply_on_realize(
            self,
            [
                RESPONSE_FIX,
                RESPONSE_AS_TYPED,
                RESPONSE_EXISTING,
                Gtk.ResponseType.CANCEL,
            ],
        )

    @staticmethod
    def _make_label(text: str, bold: bool = False) -> Gtk.Label:
        """Return a wrapped, left-aligned label."""
        label = Gtk.Label(label=text)
        label.set_line_wrap(True)
        label.set_max_width_chars(70)
        label.set_xalign(0)
        if bold:
            label.get_style_context().add_class("heading")
        return label

    def cb_toggled(self, _button: Gtk.CheckButton | None = None) -> None:
        """Allow "Fix and Save" only when something is ticked."""
        if self.checks:
            ticked = any(check.get_active() for check, _fix in self.checks)
            self.set_response_sensitive(RESPONSE_FIX, ticked)

    def decide(self, response: int) -> EntryDecision:
        """Turn the button pressed into a decision."""
        if response == RESPONSE_FIX:
            return EntryDecision(
                fixes=[fix for check, fix in self.checks if check.get_active()]
            )
        if response == RESPONSE_AS_TYPED:
            return EntryDecision()
        if response == RESPONSE_EXISTING:
            return EntryDecision(save=False, existing=self.existing)
        return EntryDecision(save=False)


def review_entry(
    db: DbReadBase,
    obj: Any,
    original: Any,
    find_issues: Callable[[DbReadBase, Any], list[EntryIssue]],
    parent: Gtk.Window | None = None,
    can_use_existing: bool = False,
) -> EntryDecision:
    """
    Check a record that is about to be saved, and ask about any problems.

    :param original: The record as it was when the editor opened, or None for
        a new one. Problems it already had are not mentioned again.
    :param can_use_existing: Offer to use a matching record that is already in
        the tree. Only for a new record, opened from a form that will use it.
    """
    try:
        issues = find_issues(db, obj)
        if original is not None:
            issues = new_issues(issues, find_issues(db, original))
    except Exception:
        # A fault in a check must never stop the user's work being saved.
        LOG.exception("Entry check failed; saving without it")
        return EntryDecision()
    if not issues:
        return EntryDecision()
    dialog = EntryCheckDialog(issues, parent, can_use_existing)
    dialog.show_all()
    decision = dialog.decide(dialog.run())
    dialog.destroy()
    return decision
