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

"""Unit tests for the Translate row of the Europeana windows."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib
import sys
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizardeuropeanatranslate import TranslateError, Translation

_GI = MagicMock()
_STUB_MODULES: dict[str, Any] = {"gi": _GI, "gi.repository": _GI.repository}
_SAVED_MODULES: dict[str, Any] = {}
bar_module: Any


def _uses_gtk(name: str) -> bool:
    """Return True if the module imports GTK and must be stubbed."""
    if ".test." in name or name.endswith(".test"):
        return False
    return name in ("gi", "gramps.gui") or name.startswith(("gi.", "gramps.gui."))


def setUpModule() -> None:
    """Stub out GTK and import the module under test."""
    _SAVED_MODULES.clear()
    _SAVED_MODULES.update(sys.modules)
    for name in [n for n in sys.modules if _uses_gtk(n)]:
        del sys.modules[name]
    sys.modules.update(_STUB_MODULES)
    globals()["bar_module"] = importlib.import_module(
        "gramps.gui.gwizard.gwizardeuropeanatranslatebar"
    )


def tearDownModule() -> None:
    """Restore the real modules."""
    for name in list(sys.modules):
        if name in _STUB_MODULES or _uses_gtk(name):
            del sys.modules[name]
    sys.modules.update(_SAVED_MODULES)


# ------------------------------------------------------------
#
# _Now
#
# ------------------------------------------------------------
class _Now:
    """Stand-in for threading.Thread that runs the target at once."""

    def __init__(self, target: Any, **_kwargs: Any) -> None:
        """Keep the target."""
        self.start = target


# ------------------------------------------------------------
#
# TestTranslateBar
#
# ------------------------------------------------------------
class TestTranslateBar(unittest.TestCase):
    """The Translate button."""

    def setUp(self) -> None:
        """Make a row whose work happens at once."""
        for target, name, value in (
            (bar_module.threading, "Thread", _Now),
            (bar_module.GLib, "idle_add", lambda func: func()),
            (bar_module, "target_language", lambda: "en"),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.on_translated = MagicMock()
        self.on_status = MagicMock()
        self.bar = bar_module.TranslateBar(self.on_translated, self.on_status)
        self.bar.cb_source = MagicMock()
        self.bar.button = MagicMock()
        self.parsed: dict[str, Any] = {"title": "Ritratto", "language": ["it"]}

    def _show(self, code: str | None) -> None:
        """Show the record with this language chosen."""
        self.bar.cb_source.get_active_id.return_value = code
        self.bar.set_record(self.parsed)

    def test_record_language_is_chosen(self) -> None:
        """The record's language is selected and the button enabled."""
        self._show("it")
        self.bar.cb_source.set_active_id.assert_called_once_with("it")
        self.bar.button.set_sensitive.assert_called_with(True)

    def test_button_needs_a_foreign_language(self) -> None:
        """Nothing to translate without a language, or from the target's own."""
        for code in (None, "en"):
            self._show(code)
            self.bar.button.set_sensitive.assert_called_with(False)

    def test_translates(self) -> None:
        """The translation is kept in the record and reported."""
        translation = Translation("it", "en", "Portrait")
        self._show("it")
        with patch.object(bar_module, "translate_record", return_value=translation):
            self.bar.cb_translate(None)
        self.assertIs(self.parsed["translation"], translation)
        self.on_translated.assert_called_once_with(self.parsed)
        self.on_status.assert_called_with("")
        self.bar.button.set_sensitive.assert_called_with(True)
        shown = bar_module.text_with_translation(self.parsed, "Ritratto")
        self.assertLess(shown.index("Portrait"), shown.index("Ritratto"))

    def test_failure_is_shown(self) -> None:
        """A failure leaves the record alone and can be retried."""
        self._show("it")
        error = TranslateError("No model")
        with patch.object(bar_module, "translate_record", side_effect=error):
            self.bar.cb_translate(None)
        self.on_status.assert_called_with("No model")
        self.assertNotIn("translation", self.parsed)
        self.bar.button.set_sensitive.assert_called_with(True)

    def test_window_closed_meanwhile(self) -> None:
        """A translation finishing after the window closed touches no widget."""
        self._show("it")
        self.bar.cb_destroy(None)
        with patch.object(
            bar_module, "translate_record", return_value=Translation("it", "en")
        ):
            self.bar.cb_translate(None)
        self.on_translated.assert_not_called()


if __name__ == "__main__":
    unittest.main()
