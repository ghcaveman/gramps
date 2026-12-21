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
Run Argos Translate for gwizardeuropeanatranslate.py.

This script is run by the Python that has Argos Translate, which need not
have Gramps: it must not import anything from Gramps. It reads a JSON request
{"texts", "source", "target"} from standard input and writes {"texts"} or
{"error", "detail"} to standard output. A missing language model is
downloaded first.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import importlib
import json
import os
import sys
import traceback
from typing import Any

# Split sentences with MiniSBD. Older language models (Italian among them)
# carry a Stanza splitter saved in a format that PyTorch 2.6 and later refuse
# to load. Read by Argos Translate when it is imported; a value already set
# by the user wins.
CHUNK_VARIABLE = "ARGOS_CHUNK_TYPE"
CHUNK_TYPE = "MINISBD"


# ------------------------------------------------------------
#
# NoModelError
#
# ------------------------------------------------------------
class NoModelError(Exception):
    """Argos Translate has no model for the languages."""


def ensure_models(package: Any, source: str, target: str) -> None:
    """
    Download the model for the languages unless it is installed. Without a
    direct one, Argos Translate goes through English.

    :param package: The argostranslate.package module.
    :raises NoModelError: if there is no model for the languages.
    """
    installed = {
        (getattr(pkg, "from_code", ""), getattr(pkg, "to_code", ""))
        for pkg in package.get_installed_packages()
    }
    direct = [(source, target)]
    by_english = [(source, "en"), ("en", target)]
    routes = [direct] if "en" in (source, target) else [direct, by_english]
    if any(all(pair in installed for pair in route) for route in routes):
        return

    package.update_package_index()
    available = {
        (pkg.from_code, pkg.to_code): pkg for pkg in package.get_available_packages()
    }
    for route in routes:
        if all(pair in installed or pair in available for pair in route):
            for pair in route:
                if pair not in installed:
                    package.install_from_path(available[pair].download())
            return
    raise NoModelError(f"{source} -> {target}")


def answer(request: dict[str, Any]) -> dict[str, Any]:
    """Translate the request's texts; return the answer to send back."""
    os.environ.setdefault(CHUNK_VARIABLE, CHUNK_TYPE)
    try:
        package = importlib.import_module("argostranslate.package")
        translate = importlib.import_module("argostranslate.translate")
    except ModuleNotFoundError as err:
        missing = (err.name or "").split(".")[0] == "argostranslate"
        return {"error": "not_installed" if missing else "failed", "detail": str(err)}
    source, target = request["source"], request["target"]
    try:
        ensure_models(package, source, target)
    except NoModelError as err:
        return {"error": "no_model", "detail": str(err)}
    return {
        "texts": [
            translate.translate(text, source, target) for text in request["texts"]
        ]
    }


def main() -> None:
    """Answer one request."""
    # Anything the libraries print must not end up in the answer.
    output, sys.stdout = sys.stdout, sys.stderr
    try:
        result = answer(json.load(sys.stdin))
    except Exception as err:
        traceback.print_exc()
        result = {"error": "failed", "detail": str(err) or type(err).__name__}
    output.write(json.dumps(result))
    output.flush()


if __name__ == "__main__":
    main()
