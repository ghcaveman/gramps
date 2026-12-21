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
Translate the text of a Europeana record with Argos Translate.

Argos Translate works offline but needs packages (CTranslate2, PyTorch) that
are not available for every Python Gramps runs on, MSYS2's on Windows among
them. So it is never imported here: gwizardeuropeanatranslateworker.py is run
by the Python named in the GWIZARD_ARGOS_PYTHON environment variable (a
python executable or a virtual environment folder), or by Gramps' own Python
when that is not set.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

PYTHON_VARIABLE = "GWIZARD_ARGOS_PYTHON"
TRANSLATION_NOTE_TYPE = "Translation"

# The first use of a language also downloads its model.
TRANSLATE_TIMEOUT_SECONDS = 1800

_WORKER = "gwizardeuropeanatranslateworker.py"

# Languages of European archives that Argos Translate has models for.
LANGUAGES: dict[str, str] = {
    "cs": _("Czech"),
    "da": _("Danish"),
    "de": _("German"),
    "el": _("Greek"),
    "en": _("English"),
    "es": _("Spanish"),
    "fi": _("Finnish"),
    "fr": _("French"),
    "hu": _("Hungarian"),
    "it": _("Italian"),
    "nb": _("Norwegian"),
    "nl": _("Dutch"),
    "pl": _("Polish"),
    "pt": _("Portuguese"),
    "ro": _("Romanian"),
    "ru": _("Russian"),
    "sk": _("Slovak"),
    "sv": _("Swedish"),
    "uk": _("Ukrainian"),
}

_OTHER_CODES = {
    "ces": "cs",
    "cze": "cs",
    "dan": "da",
    "deu": "de",
    "dut": "nl",
    "ell": "el",
    "eng": "en",
    "fin": "fi",
    "fra": "fr",
    "fre": "fr",
    "ger": "de",
    "gre": "el",
    "hun": "hu",
    "ita": "it",
    "nld": "nl",
    "no": "nb",
    "nor": "nb",
    "pol": "pl",
    "por": "pt",
    "ron": "ro",
    "rum": "ro",
    "rus": "ru",
    "slk": "sk",
    "slo": "sk",
    "spa": "es",
    "swe": "sv",
    "ukr": "uk",
}

Runner = Callable[[list[str], str, str], list[str]]


# ------------------------------------------------------------
#
# TranslateError
#
# ------------------------------------------------------------
class TranslateError(Exception):
    """A translation failed; the message is meant for the user."""


# ------------------------------------------------------------
#
# Translation
#
# ------------------------------------------------------------
@dataclass
class Translation:
    """The translated text of one record."""

    source: str
    target: str
    title: str = ""
    description: list[str] = field(default_factory=list)
    institution: str = ""

    def heading(self) -> str:
        """Return a line saying what this text is and how it was made."""
        return _(
            "%(target)s translation (machine translation from %(source)s "
            "by Argos Translate)"
        ) % {
            "target": language_name(self.target),
            "source": language_name(self.source),
        }

    def body(self) -> str:
        """Return the translated title and description."""
        return "\n\n".join(text for text in (self.title, *self.description) if text)

    def note_text(self) -> str:
        """Return the text of the note that keeps this translation."""
        text = f"{self.heading()}\n\n{self.body()}"
        if self.institution:
            text += "\n\n" + _("Institution: %s") % self.institution
        return text


# ------------------------------------------------------------
#
# Languages
#
# ------------------------------------------------------------
def language_code(value: Any) -> str:
    """
    Return the code in LANGUAGES for a Europeana language ("it", "it-IT",
    "ita", ["it"]), or "" when it is unknown ("mul", "def", "la").
    """
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    code = str(value or "").strip().casefold().replace("_", "-").split("-")[0]
    code = _OTHER_CODES.get(code, code)
    return code if code in LANGUAGES else ""


def language_name(code: str) -> str:
    """Return a language's name, or its code when it has none here."""
    return LANGUAGES.get(code, code)


def target_language() -> str:
    """Return the language Gramps is shown in, else English."""
    return language_code(str(getattr(glocale, "lang", "") or "").split(".")[0]) or "en"


def text_languages(hit: dict[str, Any]) -> dict[str, str]:
    """
    Return the language of each title and description that Europeana tagged
    with one (its "LangAware" fields), by text.
    """
    found: dict[str, str] = {}
    for name in ("dcTitleLangAware", "dcDescriptionLangAware"):
        tagged = hit.get(name)
        if not isinstance(tagged, dict):
            continue
        for key, values in tagged.items():
            code = language_code(key)
            if not code:
                continue
            for text in values if isinstance(values, list) else [values]:
                found.setdefault(str(text).strip(), code)
    return found


def source_language(parsed: dict[str, Any], target: str) -> str:
    """
    Return the language to translate a parsed record from: that of its first
    text tagged with another language than ``target``, else the record's own
    ("" if unknown).
    """
    tagged = parsed.get("text_languages") or {}
    texts = [t for t in _record_texts(parsed) if t]
    known = [tagged.get(text, "") for text in texts]
    for code in known:
        if code and code != target:
            return code
    if known and all(code == target for code in known):
        return target
    return language_code(parsed.get("language"))


def _record_texts(parsed: dict[str, Any]) -> list[str]:
    """Return the record's title followed by its descriptions."""
    return [
        str(parsed.get("title") or ""),
        *(str(text) for text in parsed.get("description") or []),
    ]


# ------------------------------------------------------------
#
# Translating
#
# ------------------------------------------------------------
def argos_python() -> str:
    """
    Return the Python to run Argos Translate with.

    :raises TranslateError: if GWIZARD_ARGOS_PYTHON names nothing usable.
    """
    wanted = os.environ.get(PYTHON_VARIABLE, "").strip().strip('"')
    if not wanted:
        if os.path.basename(sys.executable or "").casefold().startswith("python"):
            return sys.executable
        raise TranslateError(setup_help())
    for path in (
        wanted,
        os.path.join(wanted, "Scripts", "python.exe"),
        os.path.join(wanted, "bin", "python"),
    ):
        if os.path.isfile(path):
            return path
    raise TranslateError(
        _("%(variable)s is set to %(path)s, but there is no Python there.")
        % {"variable": PYTHON_VARIABLE, "path": wanted}
    )


def setup_help() -> str:
    """Return how to make Argos Translate available."""
    return _(
        "Argos Translate was not found. Install it in a regular Python "
        "(pip install argostranslate), set the %s environment variable to "
        "that Python or its virtual environment folder, and restart Gramps."
    ) % (PYTHON_VARIABLE)


def _worker_environment() -> dict[str, str]:
    """Return the environment without settings meant for Gramps' Python."""
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(name, None)
    return env


def run_argos(texts: list[str], source: str, target: str) -> list[str]:
    """
    Translate texts with Argos Translate, in its own process. Slow (seconds,
    or minutes when a language model is downloaded): call it from a thread.

    :raises TranslateError: if the texts could not be translated.
    """
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), _WORKER)
    request = json.dumps({"texts": texts, "source": source, "target": target})
    try:
        done = subprocess.run(
            [argos_python(), worker],
            input=request.encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_worker_environment(),
            timeout=TRANSLATE_TIMEOUT_SECONDS,
            # No console window on Windows.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise TranslateError(_("The translation took too long.")) from err
    except OSError as err:
        raise TranslateError(
            _("Argos Translate could not be started: %s") % err
        ) from err

    log = done.stderr.decode("utf-8", "replace").strip()
    try:
        answer = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        LOG.warning("Argos Translate gave no answer: %s", log)
        last = log.splitlines()[-1] if log else str(done.returncode)
        raise TranslateError(_("Argos Translate failed: %s") % last)

    error = answer.get("error")
    if error:
        detail = str(answer.get("detail") or "")
        LOG.warning("Argos Translate: %s (%s)\n%s", error, detail, log)
        if error == "not_installed":
            raise TranslateError(setup_help())
        if error == "no_model":
            raise TranslateError(
                _("Argos Translate has no model from %(source)s to %(target)s.")
                % {
                    "source": language_name(source),
                    "target": language_name(target),
                }
            )
        raise TranslateError(_("Argos Translate failed: %s") % detail)

    translated = answer.get("texts")
    if not isinstance(translated, list) or len(translated) != len(texts):
        raise TranslateError(_("Argos Translate gave an incomplete answer."))
    return [str(text) for text in translated]


def translate_record(
    parsed: dict[str, Any], source: str, target: str, runner: Runner = run_argos
) -> Translation:
    """
    Translate a parsed record's title, descriptions and institution. Creators
    are left alone, as are texts already in ``target``.

    :raises TranslateError: if there is nothing to translate or it fails.
    """
    tagged = parsed.get("text_languages") or {}
    texts = [*_record_texts(parsed), str(parsed.get("data_provider") or "")]
    wanted = [
        number
        for number, text in enumerate(texts)
        if text.strip() and tagged.get(text.strip()) != target
    ]
    if not wanted or source == target:
        raise TranslateError(_("This record is already in %s.") % language_name(target))
    for number, text in zip(
        wanted, runner([texts[number] for number in wanted], source, target)
    ):
        texts[number] = text.strip()
    return Translation(
        source=source,
        target=target,
        title=texts[0],
        description=texts[1:-1],
        institution=texts[-1],
    )
