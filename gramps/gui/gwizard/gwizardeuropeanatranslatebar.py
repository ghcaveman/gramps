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
The language choice and Translate button of the GWizard Europeana windows.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import threading
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import GLib
from gi.repository import Gtk

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizardeuropeanatranslate import (
    LANGUAGES,
    TranslateError,
    Translation,
    language_name,
    source_language,
    target_language,
    translate_record,
)

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def text_with_translation(parsed: dict[str, Any], original: str) -> str:
    """Return a record's text to show: its translation, if any, then the original."""
    translation = parsed.get("translation")
    if not isinstance(translation, Translation):
        return original
    return "\n\n".join(
        (
            f"{translation.heading()}:",
            translation.body(),
            _("Original:"),
            original,
        )
    )


# ------------------------------------------------------------
#
# TranslateBar
#
# ------------------------------------------------------------
class TranslateBar:
    """
    A row to translate the shown record; add ``box`` to a window. The
    translation is kept in the parsed record, as parsed["translation"].
    """

    def __init__(
        self,
        on_translated: Callable[[dict[str, Any]], None],
        on_status: Callable[[str], None],
    ) -> None:
        """
        :param on_translated: Called with the record once it is translated.
        :param on_status: Called with progress and error messages.
        """
        self.on_translated = on_translated
        self.on_status = on_status
        self.target = target_language()
        self.parsed: dict[str, Any] | None = None
        self.running = False
        self.closed = False

        self.box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.box.connect("destroy", self.cb_destroy)
        self.box.pack_start(Gtk.Label(label=_("Language:")), False, False, 0)
        self.cb_source = Gtk.ComboBoxText()
        for code, name in sorted(LANGUAGES.items(), key=lambda item: item[1]):
            self.cb_source.append(code, name)
        self.cb_source.connect("changed", self.cb_source_changed)
        self.box.pack_start(self.cb_source, False, False, 0)
        self.button = Gtk.Button(
            label=_("Translate to %s") % language_name(self.target)
        )
        self.button.set_tooltip_text(
            _(
                "Translate the title and description on this computer with "
                "Argos Translate. The first use of a language downloads its "
                "model."
            )
        )
        self.button.connect("clicked", self.cb_translate)
        self.box.pack_start(self.button, False, False, 0)
        self.set_record(None)

    def set_record(self, parsed: dict[str, Any] | None) -> None:
        """Show the language of another record."""
        self.parsed = parsed
        code = source_language(parsed, self.target) if parsed else ""
        if code:
            self.cb_source.set_active_id(code)
        else:
            self.cb_source.set_active(-1)
        self._update_button()

    def _update_button(self) -> None:
        """Enable the button when there is something to translate."""
        source = self.cb_source.get_active_id()
        self.button.set_sensitive(
            bool(self.parsed and source and source != self.target and not self.running)
        )

    def cb_destroy(self, _widget: Any) -> None:
        """Remember that the window is gone, for a translation still running."""
        self.closed = True

    def cb_source_changed(self, _widget: Any) -> None:
        """Update the button for the chosen language."""
        self._update_button()

    def cb_translate(self, _widget: Any) -> None:
        """Translate the record in the background."""
        parsed = self.parsed
        source = self.cb_source.get_active_id()
        if parsed is None or not source or self.running:
            return
        self.running = True
        self._update_button()
        self.on_status(_("Translating... (the first use of a language takes longer)"))

        def cb_translate_worker() -> None:
            """Translate, then report in the main thread."""
            translation: Translation | None = None
            message = ""
            try:
                translation = translate_record(parsed, source, self.target)
            except TranslateError as err:
                message = str(err)
            except Exception as err:
                LOG.warning("Translation failed", exc_info=True)
                message = _("The translation failed: %s") % err

            def cb_translate_finish() -> bool:
                """Show the translation or what went wrong."""
                self.running = False
                if translation is not None:
                    parsed["translation"] = translation
                if self.closed:
                    return False
                self._update_button()
                self.on_status(message)
                if translation is not None:
                    self.on_translated(parsed)
                return False

            GLib.idle_add(cb_translate_finish)

        threading.Thread(target=cb_translate_worker, daemon=True).start()
