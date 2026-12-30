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
Tests for spotting an incoming death that is really that of a relative.
"""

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
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizard_filemerge_deathcheck import (
    cites_doubtful_record,
    doubtful_death,
)
from gramps.gen.user import User

CERTIFICATE = "\n2 SOUR @S1@\n3 PAGE Box 12, 501-600%s"
PICTURE = "\n3 OBJE\n4 FILE %s\n4 FORM jpg"

GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME John /Smith/%(name)s
1 SEX M
1 DEAT%(death)s
2 PLAC Ohio%(cited)s
1 FAMS @F1@
0 @I2@ INDI
1 NAME Mary /Jones/
1 SEX F
1 FAMS @F1@
0 @I3@ INDI
1 NAME James /Smith/
1 SEX M
1 DEAT
2 DATE 5 MAY 1920%(child)s
1 FAMC @F1@
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 CHIL @I3@
0 @S1@ SOUR
1 TITL Example Death Certificates
0 TRLR
"""


# ------------------------------------------------------------
#
# DeathCheckTest
#
# ------------------------------------------------------------
class DeathCheckTest(unittest.TestCase):
    """John Smith's son James died in 1920."""

    def setUp(self) -> None:
        """Make a folder for the files."""
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _load(
        self,
        death: str = "",
        cited: str = CERTIFICATE % "",
        child: str = CERTIFICATE % "",
        name: str = "",
    ) -> tuple[Any, Any]:
        """Return a file's database and John."""
        path = os.path.join(self.folder, "smith.ged")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                GED % {"death": death, "cited": cited, "child": child, "name": name}
            )
        db: Any = import_as_dict(path, User())
        self.addCleanup(db.close)
        for person in db.iter_people():
            if person.get_primary_name().first_name == "John":
                return db, person
        raise AssertionError("John was not imported")

    def _relative(self, **ged: str) -> str:
        """Return the given name of the relative found."""
        doubt = doubtful_death(*self._load(**ged))
        assert doubt is not None
        relative = doubt.relative
        return relative.get_primary_name().first_name if relative else ""

    def test_record_of_the_child(self) -> None:
        """The son's certificate does not make it the father's death."""
        self.assertEqual(self._relative(), "James")

    def test_pictures_tell_certificates_apart(self) -> None:
        """One page covers many certificates; the pictures say which."""
        one, two = [CERTIFICATE % (PICTURE % name) for name in ("1.jpg", "2.jpg")]
        self.assertEqual(self._relative(cited=one, child=one), "James")
        self.assertEqual(self._relative(cited=one, child=two), "")

    def test_nobody_known(self) -> None:
        """An undated death with a record is doubtful in any case."""
        self.assertEqual(self._relative(child=""), "")

    def test_sound_deaths(self) -> None:
        """A dated death, or one without a record, is not doubted."""
        self.assertIsNone(doubtful_death(*self._load(death="\n2 DATE 1950")))
        self.assertIsNone(doubtful_death(*self._load(cited="")))

    def test_name_cites_it_too(self) -> None:
        """The sources of the name are checked for the same record."""
        for name, expected in ((CERTIFICATE % "", True), ("", False)):
            with self.subTest(expected=expected):
                db, person = self._load(name=name)
                self.assertIs(
                    cites_doubtful_record(
                        db, doubtful_death(db, person), person.get_primary_name()
                    ),
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
