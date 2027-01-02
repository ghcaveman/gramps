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
Tests for adding the relatives a tree lacks as new people.

The incoming file holds Thomas Baker (born 1753), his parents Joseph Baker
and Ruth Hale, his wife Mary Cole and their son William Baker. The tree
holds Thomas, and sometimes Mary. With ``add_missing_relatives`` a merge
adds the parents, spouses and children the tree has nobody for and links
them; without it, it leaves them out as before.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import os
import tempfile
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db import DbTxn
from gramps.gen.db.utils import import_as_dict
from gramps.gen.gwizard.gwizardgedcom import GedGWizard, format_link_summary
from gramps.gen.lib import EventType, Person
from gramps.gen.user import User
from gramps.gen.types import PersonHandle

HEADER = "0 HEAD\n1 CHAR UTF-8\n"
TRLR = "0 TRLR\n"


def source_ged(father_birth: str = "1728") -> str:
    """The incoming family of Thomas Baker."""
    return (
        HEADER
        + "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n"
        + "1 BIRT\n2 DATE 10 MAR 1753\n1 FAMC @F1@\n1 FAMS @F2@\n"
        + "0 @I2@ INDI\n1 NAME Joseph /Baker/\n1 SEX M\n"
        + "1 BIRT\n2 DATE %s\n1 FAMS @F1@\n" % father_birth
        + "0 @I3@ INDI\n1 NAME Ruth /Hale/\n1 SEX F\n"
        + "1 BIRT\n2 DATE 1730\n1 FAMS @F1@\n"
        + "0 @I4@ INDI\n1 NAME Mary /Cole/\n1 SEX F\n"
        + "1 BIRT\n2 DATE 1755\n1 FAMS @F2@\n"
        + "0 @I5@ INDI\n1 NAME William /Baker/\n1 SEX M\n"
        + "1 BIRT\n2 DATE 1780\n1 FAMC @F2@\n"
        + "0 @F1@ FAM\n1 HUSB @I2@\n1 WIFE @I3@\n1 CHIL @I1@\n"
        + "1 MARR\n2 DATE 1750\n"
        + "0 @F2@ FAM\n1 HUSB @I1@\n1 WIFE @I4@\n1 CHIL @I5@\n"
        + "1 MARR\n2 DATE 1777\n"
        + TRLR
    )


THOMAS = "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 10 MAR 1753\n"
MARY = "0 @I4@ INDI\n1 NAME Mary /Cole/\n1 SEX F\n1 BIRT\n2 DATE 1755\n"


# ------------------------------------------------------------
#
# _MergeTreeTestCase
#
# ------------------------------------------------------------
class _MergeTreeTestCase(unittest.TestCase):
    """Temporary GEDCOM files and an open tree, shared by the tests below."""

    def setUp(self) -> None:
        """Prepare the fixtures for each test."""
        self._paths: list[str] = []
        self.db: Any = None
        self._wizards: list[GedGWizard] = []

    def tearDown(self) -> None:
        """Close the databases and delete the temporary files."""
        for gwizard in self._wizards:
            source_db = gwizard.context.get("source_db")
            if source_db is not None:
                source_db.close()
        if self.db is not None:
            self.db.close()
        for path in self._paths:
            if os.path.exists(path):
                os.remove(path)

    def _write(self, text: str) -> str:
        """Write GEDCOM text to a temporary file and return its path."""
        with tempfile.NamedTemporaryFile(
            suffix=".ged", mode="w", encoding="utf-8", delete=False
        ) as handle:
            handle.write(text)
        self._paths.append(handle.name)
        return handle.name

    def _people(self, db: Any, first: str, surname: str) -> list[Any]:
        """Return the people in ``db`` with this name."""
        return [
            person
            for person in db.iter_people()
            if person.get_primary_name().first_name == first
            and person.get_primary_name().get_surname() == surname
        ]

    def _one(self, db: Any, first: str, surname: str) -> Any:
        """Return the one person in ``db`` with this name."""
        found = self._people(db, first, surname)
        self.assertEqual(len(found), 1, "%s %s" % (first, surname))
        return found[0]

    def _open_tree(self, tree_records: str) -> None:
        """Load a tree made of these records."""
        self.db = import_as_dict(self._write(HEADER + tree_records + TRLR), User())


# ------------------------------------------------------------
#
# MissingRelativesTest
#
# ------------------------------------------------------------
class MissingRelativesTest(_MergeTreeTestCase):
    """Adding the relatives the tree has nobody for."""

    def _wizard(self, father_birth: str = "1728") -> GedGWizard:
        """Return a wizard loaded with the incoming family."""
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        self.assertTrue(
            gwizard.run_step(
                "connect", gedcom_path=self._write(source_ged(father_birth))
            )
        )
        gwizard.run_step("load")
        return gwizard

    def _merge(
        self,
        resolutions: dict[str, str] | None = None,
        add: bool = True,
        father_birth: str = "1728",
    ) -> GedGWizard:
        """Merge the incoming Thomas into the tree's Thomas."""
        gwizard = self._wizard(father_birth)
        source_db = gwizard.context["source_db"]
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._one(source_db, "Thomas", "Baker").handle,
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions=(
                    {"link_families": "source"} if resolutions is None else resolutions
                ),
                add_missing_relatives=add,
            )
        )
        return gwizard

    def _source_handle(
        self, gwizard: GedGWizard, first: str, surname: str
    ) -> PersonHandle:
        """Return the handle of the incoming person with this name."""
        return self._one(gwizard.context["source_db"], first, surname).handle

    def _parents(self, person: Any) -> tuple[Any, Any, Any]:
        """Return (family, father, mother) of a person's only parent family."""
        families = person.get_parent_family_handle_list()
        self.assertEqual(len(families), 1)
        family = self.db.get_family_from_handle(families[0])
        return (
            family,
            self.db.get_person_from_handle(family.get_father_handle()),
            self.db.get_person_from_handle(family.get_mother_handle()),
        )

    def _marriage_years(self, family: Any) -> list[int]:
        """Return the years of a family's marriages."""
        years = []
        for ref in family.get_event_ref_list():
            event = self.db.get_event_from_handle(ref.ref)
            if event.get_type() == EventType.MARRIAGE:
                years.append(event.get_date_object().get_year())
        return years

    def _added(self, gwizard: GedGWizard) -> list[str]:
        """Return the details of the people the merge added."""
        return [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "added"
        ]

    # ------------------------------------------------------------------
    # Whole-family linking
    # ------------------------------------------------------------------
    def test_missing_parents_wife_and_son_are_added_and_linked(self) -> None:
        """Joseph, Ruth and William are added; Mary, already there, is linked."""
        self._open_tree(THOMAS + MARY)
        gwizard = self._merge()
        self.assertEqual(self.db.get_number_of_people(), 5)
        thomas = self._one(self.db, "Thomas", "Baker")
        family, father, mother = self._parents(thomas)
        self.assertEqual(father.get_primary_name().first_name, "Joseph")
        self.assertEqual(mother.get_primary_name().first_name, "Ruth")
        self.assertEqual(self._marriage_years(family), [1750])
        self.assertIn(family.handle, father.get_family_handle_list())
        self.assertIn(family.handle, mother.get_family_handle_list())

        own = [
            self.db.get_family_from_handle(h) for h in thomas.get_family_handle_list()
        ]
        self.assertEqual(len(own), 1)
        mary = self._one(self.db, "Mary", "Cole")
        self.assertEqual(own[0].get_mother_handle(), mary.handle)
        william = self._one(self.db, "William", "Baker")
        self.assertEqual([r.ref for r in own[0].get_child_ref_list()], [william.handle])
        self.assertEqual(self._marriage_years(own[0]), [1777])
        self.assertEqual(
            sorted(self._added(gwizard)),
            [
                "Baker, Joseph added as a new person",
                "Baker, William added as a new person",
                "Hale, Ruth added as a new person",
            ],
        )

    def test_without_the_option_nobody_is_added(self) -> None:
        """Off, the merge only links the people the tree already has."""
        self._open_tree(THOMAS + MARY)
        gwizard = self._merge(add=False)
        self.assertEqual(self.db.get_number_of_people(), 2)
        self.assertEqual(self._added(gwizard), [])
        thomas = self._one(self.db, "Thomas", "Baker")
        self.assertEqual(thomas.get_parent_family_handle_list(), [])

    def test_merging_again_adds_nobody_twice(self) -> None:
        """A second merge finds the relatives the first one added."""
        self._open_tree(THOMAS)
        self._merge()
        self.assertEqual(self.db.get_number_of_people(), 5)
        families = self.db.get_number_of_families()
        gwizard = self._merge()
        self.assertEqual(self.db.get_number_of_people(), 5)
        self.assertEqual(self.db.get_number_of_families(), families)
        self.assertEqual(self._added(gwizard), [])

    # ------------------------------------------------------------------
    # Relatives chosen one by one in the merge dialog
    # ------------------------------------------------------------------
    def test_chosen_parents_are_added_into_one_family(self) -> None:
        """The Father and Mother rows add both parents to one family."""
        self._open_tree(THOMAS)
        gwizard = self._wizard()
        father = self._source_handle(gwizard, "Joseph", "Baker")
        mother = self._source_handle(gwizard, "Ruth", "Hale")
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions={
                    "father:" + father: "source",
                    "mother:" + mother: "source",
                },
                add_missing_relatives=True,
            )
        )
        self.assertEqual(self.db.get_number_of_people(), 3)
        self.assertEqual(self.db.get_number_of_families(), 1)
        family, joseph, ruth = self._parents(self._one(self.db, "Thomas", "Baker"))
        self.assertEqual(joseph.get_primary_name().first_name, "Joseph")
        self.assertEqual(ruth.get_primary_name().first_name, "Ruth")
        self.assertEqual(self._marriage_years(family), [1750])

    def test_chosen_wife_and_son_are_added(self) -> None:
        """The Spouse and Children rows add Mary and William to one family."""
        self._open_tree(THOMAS)
        gwizard = self._wizard()
        mary = self._source_handle(gwizard, "Mary", "Cole")
        william = self._source_handle(gwizard, "William", "Baker")
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions={"spouse:" + mary: "source", "child:" + william: "source"},
                add_missing_relatives=True,
            )
        )
        thomas = self._one(self.db, "Thomas", "Baker")
        own = [
            self.db.get_family_from_handle(h) for h in thomas.get_family_handle_list()
        ]
        self.assertEqual(len(own), 1)
        self.assertEqual(
            own[0].get_mother_handle(), self._one(self.db, "Mary", "Cole").handle
        )
        self.assertEqual(
            [r.ref for r in own[0].get_child_ref_list()],
            [self._one(self.db, "William", "Baker").handle],
        )
        self.assertEqual(self._marriage_years(own[0]), [1777])

    def test_unchosen_relatives_are_not_added(self) -> None:
        """Only the rows the user chose bring relatives in."""
        self._open_tree(THOMAS)
        gwizard = self._wizard()
        father = self._source_handle(gwizard, "Joseph", "Baker")
        gwizard.run_step(
            "apply",
            source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
            target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
            resolutions={"father:" + father: "source"},
            add_missing_relatives=True,
        )
        self.assertEqual(self._people(self.db, "Ruth", "Hale"), [])
        self.assertEqual(self._people(self.db, "Mary", "Cole"), [])
        self.assertEqual(len(self._people(self.db, "Joseph", "Baker")), 1)

    # ------------------------------------------------------------------
    # Relatives that are not added
    # ------------------------------------------------------------------
    def test_a_birth_year_refusal_is_not_added(self) -> None:
        """A Joseph Baker in the tree born far from 1728 may still be him."""
        self._open_tree(
            THOMAS + "0 @I9@ INDI\n1 NAME Joseph /Baker/\n1 SEX M\n"
            "1 BIRT\n2 DATE 1700\n"
        )
        gwizard = self._merge()
        self.assertEqual(len(self._people(self.db, "Joseph", "Baker")), 1)
        details = [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "conflict"
        ]
        self.assertTrue(any("1700" in text for text in details), details)

    def test_a_parent_born_too_late_is_not_added(self) -> None:
        """A father born three years before his son is not added."""
        self._open_tree(THOMAS)
        gwizard = self._merge(father_birth="1750")
        self.assertEqual(self._people(self.db, "Joseph", "Baker"), [])
        details = [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "conflict"
        ]
        self.assertTrue(any("was not added" in text for text in details), details)
        # The mother still is.
        self.assertEqual(len(self._people(self.db, "Ruth", "Hale")), 1)

    def test_a_conflicting_birth_is_added_once(self) -> None:
        """Merging again does not add the other birth a second time."""
        for choice in ("source", "alternate"):
            with self.subTest(choice=choice):
                if self.db is not None:
                    self.db.close()
                self._open_tree(THOMAS.replace("1753", "1760"))
                for _time in range(3):
                    self._merge({"birth_event": choice}, add=False)
                thomas = self._one(self.db, "Thomas", "Baker")
                years = [
                    self.db.get_event_from_handle(ref.ref).get_date_object().get_year()
                    for ref in thomas.get_event_ref_list()
                ]
                self.assertEqual(years, [1760, 1753])

    # ------------------------------------------------------------------
    # A parent's place that is already taken
    # ------------------------------------------------------------------
    def _tree_with_parent(self, first: str, surname: str, sex: str, tag: str) -> None:
        """Open a tree where Thomas already has this one parent."""
        self._open_tree(
            THOMAS
            + "1 FAMC @F9@\n"
            + "0 @I9@ INDI\n1 NAME %s /%s/\n1 SEX %s\n" % (first, surname, sex)
            + "1 BIRT\n2 DATE 1725\n1 FAMS @F9@\n"
            + "0 @F9@ FAM\n1 %s @I9@\n1 CHIL @I1@\n" % tag
        )

    def _choose(self, *rows: tuple[str, str, str], add: bool = True) -> GedGWizard:
        """Merge Thomas with these (role, first name, surname) rows chosen."""
        gwizard = self._wizard()
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions={
                    role + ":" + self._source_handle(gwizard, first, surname): "source"
                    for role, first, surname in rows
                },
                add_missing_relatives=add,
            )
        )
        return gwizard

    def _conflicts(self, gwizard: GedGWizard) -> list[str]:
        """Return the details of what the merge could not link."""
        return [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "conflict"
        ]

    def test_chosen_relatives_left_out_are_reported(self) -> None:
        """With adding turned off, each one the tree lacks is named."""
        self._open_tree(THOMAS)
        gwizard = self._choose(
            ("father", "Joseph", "Baker"),
            ("mother", "Ruth", "Hale"),
            ("spouse", "Mary", "Cole"),
            ("child", "William", "Baker"),
            add=False,
        )
        self.assertEqual(self.db.get_number_of_people(), 1)
        conflicts = self._conflicts(gwizard)
        self.assertEqual(len(conflicts), 4, conflicts)
        for name, text in zip(
            ("Baker, Joseph", "Hale, Ruth", "Cole, Mary", "Baker, William"), conflicts
        ):
            self.assertIn(name, text)
            self.assertIn("turned off", text)

    def test_a_chosen_birth_year_refusal_is_reported_once(self) -> None:
        """Joseph's namesake, born 1700, is named once, though Ruth is added."""
        self._open_tree(
            THOMAS + "0 @I9@ INDI\n1 NAME Joseph /Baker/\n1 SEX M\n"
            "1 BIRT\n2 DATE 1700\n"
        )
        gwizard = self._choose(
            ("father", "Joseph", "Baker"), ("mother", "Ruth", "Hale")
        )
        conflicts = self._conflicts(gwizard)
        self.assertEqual(len(conflicts), 1, conflicts)
        self.assertIn("1700", conflicts[0])

    def test_an_impossible_parent_is_reported_once(self) -> None:
        """A chosen father born three years before his son is named once."""
        self._open_tree(THOMAS)
        gwizard = self._wizard(father_birth="1750")
        key = "father:" + self._source_handle(gwizard, "Joseph", "Baker")
        gwizard.run_step(
            "apply",
            source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
            target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
            resolutions={key: "source"},
            add_missing_relatives=True,
        )
        self.assertEqual(len(self._conflicts(gwizard)), 1)

    def test_a_second_father_is_not_added(self) -> None:
        """Thomas has a father: Joseph is reported, not added unlinked."""
        self._tree_with_parent("Albert", "Baker", "M", "HUSB")
        gwizard = self._choose(("father", "Joseph", "Baker"))
        self.assertEqual(self.db.get_number_of_people(), 2)
        self.assertEqual(self.db.get_number_of_families(), 1)
        self.assertEqual(self._added(gwizard), [])
        conflicts = self._conflicts(gwizard)
        self.assertEqual(len(conflicts), 1, conflicts)
        self.assertIn("Baker, Joseph", conflicts[0])
        self.assertIn("Baker, Albert", conflicts[0])

    def test_a_second_mother_is_not_added(self) -> None:
        """Thomas has a mother: Ruth is reported, not added unlinked."""
        self._tree_with_parent("Susan", "Green", "F", "WIFE")
        gwizard = self._choose(("mother", "Ruth", "Hale"))
        self.assertEqual(self.db.get_number_of_people(), 2)
        self.assertEqual(self.db.get_number_of_families(), 1)
        self.assertEqual(len(self._conflicts(gwizard)), 1)

    def test_a_mother_joins_the_family_of_another_father(self) -> None:
        """Ruth fills the empty place, and no second family is made for her."""
        self._tree_with_parent("Albert", "Baker", "M", "HUSB")
        gwizard = self._choose(("mother", "Ruth", "Hale"))
        self.assertEqual(self.db.get_number_of_families(), 1)
        family, father, mother = self._parents(self._one(self.db, "Thomas", "Baker"))
        self.assertEqual(father.get_primary_name().first_name, "Albert")
        self.assertEqual(mother.get_primary_name().first_name, "Ruth")
        self.assertEqual(mother.get_family_handle_list(), [family.handle])
        self.assertEqual(self._conflicts(gwizard), [])

    def test_both_parents_chosen_with_one_place_taken(self) -> None:
        """Ruth is linked; only Joseph is reported, whatever the row order."""
        rows = (("father", "Joseph", "Baker"), ("mother", "Ruth", "Hale"))
        for order in (rows, rows[::-1]):
            with self.subTest(first=order[0][0]):
                if self.db is not None:
                    self.db.close()
                self._tree_with_parent("Albert", "Baker", "M", "HUSB")
                gwizard = self._choose(*order)
                self.assertEqual(self._people(self.db, "Joseph", "Baker"), [])
                self.assertEqual(self.db.get_number_of_families(), 1)
                self.assertEqual(len(self._conflicts(gwizard)), 1)

    def test_whole_family_linking_adds_no_second_father(self) -> None:
        """Linking every family at once leaves the second father out too."""
        self._tree_with_parent("Albert", "Baker", "M", "HUSB")
        gwizard = self._merge()
        self.assertEqual(self._people(self.db, "Joseph", "Baker"), [])
        for family in self.db.iter_families():
            members = [family.get_father_handle(), family.get_mother_handle()]
            members += [ref.ref for ref in family.get_child_ref_list()]
            self.assertGreaterEqual(len([m for m in members if m]), 2)
        self.assertTrue(self._conflicts(gwizard))

    # ------------------------------------------------------------------
    # Adding the incoming person as new
    # ------------------------------------------------------------------
    def test_add_as_new_brings_the_relatives(self) -> None:
        """Adding Thomas as new, with the option, adds his whole family."""
        self._open_tree(MARY)
        gwizard = self._wizard()
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._source_handle(gwizard, "Thomas", "Baker"),
                target_person_handle=None,
                resolutions={},
                link_families=True,
                add_missing_relatives=True,
            )
        )
        self.assertEqual(self.db.get_number_of_people(), 5)
        thomas = self._one(self.db, "Thomas", "Baker")
        _family, joseph, _ruth = self._parents(thomas)
        self.assertEqual(joseph.get_primary_name().first_name, "Joseph")
        own = self.db.get_family_from_handle(thomas.get_family_handle_list()[0])
        self.assertEqual(
            own.get_mother_handle(), self._one(self.db, "Mary", "Cole").handle
        )


# ------------------------------------------------------------
#
# RightFamilyTest
#
# ------------------------------------------------------------
class RightFamilyTest(_MergeTreeTestCase):
    """Children and spouses chosen one by one go in the right family."""

    COUPLES = (
        "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1750\n"
        "1 FAMS @F1@\n1 FAMS @F2@\n"
        "0 @I2@ INDI\n1 NAME Mary /Cole/\n1 SEX F\n1 BIRT\n2 DATE 1752\n"
        "1 FAMS @F1@\n"
        "0 @I3@ INDI\n1 NAME Ann /Webb/\n1 SEX F\n1 BIRT\n2 DATE 1760\n"
        "1 FAMS @F2@\n"
        "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n"
        "0 @F2@ FAM\n1 HUSB @I1@\n1 WIFE @I3@\n"
    )
    WILLIAM = (
        "0 @I4@ INDI\n1 NAME William /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1785\n"
        "1 FAMC @F%d@\n"
    )
    THOMAS = (
        "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1750\n"
        "1 FAMS @F1@\n"
    )

    def _merge(self, incoming: str, *rows: tuple[str, str, str]) -> GedGWizard:
        """Merge the incoming Thomas with these rows chosen."""
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        gwizard.run_step("connect", gedcom_path=self._write(HEADER + incoming + TRLR))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._one(source_db, "Thomas", "Baker").handle,
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions={
                    role + ":" + self._one(source_db, first, surname).handle: "source"
                    for role, first, surname in rows
                },
                add_missing_relatives=True,
            )
        )
        return gwizard

    def _families(self) -> dict[tuple[str, str], list[str]]:
        """Return the tree's families as {(father, mother): children}."""

        def first(handle: PersonHandle | None) -> str:
            """Return a person's given name, '' for nobody."""
            if not handle:
                return ""
            person = self.db.get_person_from_handle(handle)
            return person.get_primary_name().first_name

        return {
            (first(f.get_father_handle()), first(f.get_mother_handle())): [
                first(ref.ref) for ref in f.get_child_ref_list()
            ]
            for f in self.db.iter_families()
        }

    def test_a_child_goes_to_the_right_mother(self) -> None:
        """William is Ann's son, so he does not join Mary's family."""
        self._open_tree(self.COUPLES)
        incoming = self.COUPLES + "1 CHIL @I4@\n" + self.WILLIAM % 2
        self._merge(incoming, ("child", "William", "Baker"))
        self.assertEqual(
            self._families(),
            {("Thomas", "Mary"): [], ("Thomas", "Ann"): ["William"]},
        )

    def test_a_daughter_is_not_made_a_wife(self) -> None:
        """The file's wife Ann matches Thomas's daughter Ann: not married."""
        daughter = (
            "0 @I7@ INDI\n1 NAME Ann /Webb/\n1 SEX F\n1 BIRT\n2 DATE 1775\n"
            "1 FAMC @F1@\n"
        )
        self._open_tree(
            self.THOMAS + daughter + "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I7@\n"
        )
        gwizard = self._merge(
            self.THOMAS
            + "0 @I3@ INDI\n1 NAME Ann /Webb/\n1 SEX F\n1 FAMS @F1@\n"
            + "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I3@\n",
            ("spouse", "Ann", "Webb"),
        )
        self.assertEqual(self._families(), {("Thomas", ""): ["Ann"]})
        details = [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "conflict"
        ]
        self.assertEqual(len(details), 1, details)
        self.assertIn("already related", details[0])

    def test_nobody_becomes_their_own_father(self) -> None:
        """Thomas is a child in the family his own children match: he stays one."""
        william = self.WILLIAM % 1
        self._open_tree(
            self.THOMAS.replace("FAMS", "FAMC")
            + william
            + "0 @F1@ FAM\n1 CHIL @I1@\n1 CHIL @I4@\n"
        )
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        incoming = self.THOMAS + william + "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I4@\n"
        gwizard.run_step("connect", gedcom_path=self._write(HEADER + incoming + TRLR))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        thomas = self._one(source_db, "Thomas", "Baker")
        gwizard.run_step(
            "apply",
            source_person_handle=thomas.handle,
            target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
            resolutions={"family:" + thomas.get_family_handle_list()[0]: "source"},
        )
        self.assertEqual(self._families(), {("", ""): ["Thomas", "William"]})
        self.assertIn("another role", str(gwizard.context["link_summary"]))

    def test_a_child_of_an_unknown_mother_joins_no_wife(self) -> None:
        """With two wives in the tree and no mother named, none is guessed."""
        self._open_tree(self.COUPLES)
        incoming = (
            self.THOMAS + self.WILLIAM % 1 + "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I4@\n"
        )
        self._merge(incoming, ("child", "William", "Baker"))
        families = self._families()
        self.assertEqual(families[("Thomas", "Mary")], [])
        self.assertEqual(families[("Thomas", "Ann")], [])

    def test_a_child_with_other_parents_is_left_and_reported(self) -> None:
        """William keeps his parents in the tree."""
        self._open_tree(
            self.THOMAS.replace("1 FAMS @F1@\n", "")
            + self.WILLIAM % 9
            + "0 @I5@ INDI\n1 NAME Henry /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1755\n"
            + "1 FAMS @F9@\n0 @F9@ FAM\n1 HUSB @I5@\n1 CHIL @I4@\n"
        )
        gwizard = self._merge(
            self.THOMAS + self.WILLIAM % 1 + "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I4@\n",
            ("child", "William", "Baker"),
        )
        self.assertEqual(self._families(), {("Henry", ""): ["William"]})
        conflicts = [
            entry["detail"]
            for entry in gwizard.context["link_summary"]
            if entry["status"] == "conflict"
        ]
        self.assertEqual(len(conflicts), 1, conflicts)
        self.assertIn("Baker, William", conflicts[0])

    def test_a_wife_is_not_made_mother_of_other_children(self) -> None:
        """Ann gets her own family, not the one with Henry's unknown mother."""
        self._open_tree(
            self.THOMAS
            + "0 @I6@ INDI\n1 NAME Henry /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1775\n"
            + "1 FAMC @F1@\n0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I6@\n"
        )
        incoming = (
            self.THOMAS
            + "0 @I3@ INDI\n1 NAME Ann /Webb/\n1 SEX F\n1 BIRT\n2 DATE 1760\n"
            + "1 FAMS @F1@\n"
            + self.WILLIAM % 1
            + "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I3@\n1 CHIL @I4@\n"
        )
        rows = (("child", "William", "Baker"), ("spouse", "Ann", "Webb"))
        self._merge(incoming, *rows)
        expected = {("Thomas", ""): ["Henry"], ("Thomas", "Ann"): ["William"]}
        self.assertEqual(self._families(), expected)

    def test_a_merged_family_is_not_given_other_children(self) -> None:
        """The same, when every family is merged at once."""
        self._open_tree(
            self.THOMAS
            + "0 @I6@ INDI\n1 NAME Henry /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1775\n"
            + "1 FAMC @F1@\n0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I6@\n"
        )
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        incoming = (
            self.THOMAS
            + "0 @I3@ INDI\n1 NAME Ann /Webb/\n1 SEX F\n1 BIRT\n2 DATE 1760\n"
            + "1 FAMS @F1@\n0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I3@\n"
        )
        gwizard.run_step("connect", gedcom_path=self._write(HEADER + incoming + TRLR))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        gwizard.run_step(
            "apply",
            source_person_handle=self._one(source_db, "Thomas", "Baker").handle,
            target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
            resolutions={"link_families": "source"},
            add_missing_relatives=True,
        )
        expected = {("Thomas", ""): ["Henry"], ("Thomas", "Ann"): []}
        self.assertEqual(self._families(), expected)


# ------------------------------------------------------------
#
# ChildOrderTest
#
# ------------------------------------------------------------
class ChildOrderTest(_MergeTreeTestCase):
    """Children added by a merge go in birth order among the tree's children."""

    # Thomas and Mary with their son Henry (born 1785) in the tree; the
    # incoming family also has John (1778) and Peter (1790).
    TREE = (
        "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1753\n"
        "1 FAMS @F1@\n"
        "0 @I4@ INDI\n1 NAME Mary /Cole/\n1 SEX F\n1 BIRT\n2 DATE 1755\n"
        "1 FAMS @F1@\n"
        "0 @I6@ INDI\n1 NAME Henry /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1785\n"
        "1 FAMC @F1@\n"
        "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I4@\n1 CHIL @I6@\n"
    )
    SOURCE = (
        HEADER + "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1753\n"
        "1 FAMS @F2@\n"
        "0 @I4@ INDI\n1 NAME Mary /Cole/\n1 SEX F\n1 BIRT\n2 DATE 1755\n"
        "1 FAMS @F2@\n"
        "0 @I7@ INDI\n1 NAME John /Baker/\n1 SEX M\n1 BIRT\n2 DATE ABT 1778\n"
        "1 FAMC @F2@\n"
        "0 @I6@ INDI\n1 NAME Henry /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1785\n"
        "1 FAMC @F2@\n"
        "0 @I8@ INDI\n1 NAME Peter /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1790\n"
        "1 FAMC @F2@\n"
        "0 @F2@ FAM\n1 HUSB @I1@\n1 WIFE @I4@\n1 CHIL @I7@\n1 CHIL @I6@\n"
        "1 CHIL @I8@\n" + TRLR
    )

    def _children(self) -> list[str]:
        """Return Thomas Baker's children in family order."""
        thomas = self._one(self.db, "Thomas", "Baker")
        (handle,) = thomas.get_family_handle_list()
        family = self.db.get_family_from_handle(handle)
        return [
            self.db.get_person_from_handle(ref.ref).get_primary_name().first_name
            for ref in family.get_child_ref_list()
        ]

    def _apply(self, rows: list[str]) -> None:
        """Merge the incoming Thomas with these rows chosen."""
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        gwizard.run_step("connect", gedcom_path=self._write(self.SOURCE))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        resolutions = {}
        for row in rows:
            first = row.split(":", 1)[1]
            resolutions[
                row.split(":", 1)[0] + ":" + self._one(source_db, first, "Baker").handle
            ] = "source"
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._one(source_db, "Thomas", "Baker").handle,
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions=resolutions,
                add_missing_relatives=True,
            )
        )

    def test_children_chosen_one_by_one_go_in_birth_order(self) -> None:
        """Children chosen one by one go in birth order."""
        self._open_tree(self.TREE)
        self._apply(["child:Peter", "child:John"])
        self.assertEqual(self._children(), ["John", "Henry", "Peter"])

    def test_whole_family_goes_in_birth_order(self) -> None:
        """Whole family goes in birth order."""
        self._open_tree(self.TREE)
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        gwizard.run_step("connect", gedcom_path=self._write(self.SOURCE))
        gwizard.run_step("load")
        source_db = gwizard.context["source_db"]
        self.assertTrue(
            gwizard.run_step(
                "apply",
                source_person_handle=self._one(source_db, "Thomas", "Baker").handle,
                target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
                resolutions={"link_families": "source"},
                add_missing_relatives=True,
            )
        )
        self.assertEqual(self._children(), ["John", "Henry", "Peter"])


# ------------------------------------------------------------
#
# GenderConflictTest
#
# ------------------------------------------------------------
class GenderConflictTest(_MergeTreeTestCase):
    """A child who is male here and female there is not added twice."""

    FAMILY = (
        "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1950\n"
        "1 FAMS @F1@\n"
        "0 @I2@ INDI\n1 NAME %s /Baker/\n1 SEX %s\n1 FAMC @F1@%s\n"
        "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I2@\n"
    )

    def _load(
        self, tree: tuple[str, str, str], incoming: tuple[str, str, str]
    ) -> GedGWizard:
        """Open the tree and the incoming file, each given by its child."""
        self._open_tree(self.FAMILY % tree)
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        path = self._write(HEADER + self.FAMILY % incoming + TRLR)
        gwizard.run_step("connect", gedcom_path=path)
        gwizard.run_step("load")
        return gwizard

    def _merge(self, gwizard: GedGWizard, resolutions: dict[str, str]) -> None:
        """Merge the two Thomases, adding the relatives the tree lacks."""
        gwizard.run_step(
            "apply",
            source_person_handle=self._one(
                gwizard.context["source_db"], "Thomas", "Baker"
            ).handle,
            target_person_handle=self._one(self.db, "Thomas", "Baker").handle,
            resolutions=resolutions,
            add_missing_relatives=True,
        )

    def test_no_route_adds_the_child_again(self) -> None:
        """Choosing the child, the family or all families adds nobody."""
        for route in ("child", "family", "link_families"):
            with self.subTest(route=route):
                gwizard = self._load(("Robin", "M", ""), ("Robin", "F", ""))
                source_db = gwizard.context["source_db"]
                thomas = self._one(source_db, "Thomas", "Baker")
                child = self._one(source_db, "Robin", "Baker").handle
                self.assertEqual(gwizard.missing_relatives(thomas.handle), [])
                key = {
                    "child": "child:%s" % child,
                    "family": "family:%s" % thomas.get_family_handle_list()[0],
                    "link_families": "link_families",
                }[route]
                self._merge(gwizard, {key: "source"})
                self.assertEqual(self.db.get_number_of_people(), 2)
                text = format_link_summary(gwizard.context["link_summary"])
                self.assertIn("male in your tree but female", text)

    def test_user_can_say_they_are_two_people(self) -> None:
        """After "Not a Match" the child is added as the user wants."""
        gwizard = self._load(("Robin", "M", ""), ("Robin", "F", ""))
        child = self._one(gwizard.context["source_db"], "Robin", "Baker").handle
        gwizard.context["chosen_pairs"] = {child: None}
        gwizard.context["pair_map"] = {child: None}
        thomas = self._one(gwizard.context["source_db"], "Thomas", "Baker").handle
        gwizard.context["pair_map"][thomas] = self._one(
            self.db, "Thomas", "Baker"
        ).handle
        self._merge(gwizard, {"child:%s" % child: "source"})
        self.assertEqual(self.db.get_number_of_people(), 3)

    def test_other_children_are_still_added(self) -> None:
        """Another name, or a birth far away, is another child."""
        for tree, incoming in (
            (("Robin", "M", ""), ("Alice", "F", "")),
            (
                ("Robin", "M", "\n1 BIRT\n2 DATE 1975"),
                ("Robin", "F", "\n1 BIRT\n2 DATE 1990"),
            ),
        ):
            with self.subTest(incoming=incoming):
                gwizard = self._load(tree, incoming)
                child = self._one(gwizard.context["source_db"], incoming[0], "Baker")
                self._merge(gwizard, {"child:%s" % child.handle: "source"})
                self.assertEqual(self.db.get_number_of_people(), 3)


# ------------------------------------------------------------
#
# LikelySpouseTest
#
# ------------------------------------------------------------
class LikelySpouseTest(_MergeTreeTestCase):
    """A wife without a surname, or with the married one, is not added twice."""

    COUPLE = (
        "0 @I1@ INDI\n1 NAME Thomas /Baker/\n1 SEX M\n1 BIRT\n2 DATE 1950\n"
        "1 FAMS @F1@\n"
        "0 @I2@ INDI\n1 NAME %s\n1 SEX F\n1 FAMS @F1@\n%s"
    )
    FAMILY = "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n"
    CHILD = "0 @I3@ INDI\n1 NAME William /Baker/\n1 SEX M\n1 FAMC @F1@\n"

    def _load(
        self, tree: str, incoming: str, tree_more: str = "", incoming_more: str = ""
    ) -> GedGWizard:
        """Open the tree and the file, each given by the wife's name."""
        self._open_tree(self.COUPLE % (tree, tree_more) + self.FAMILY)
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        records = self.COUPLE % (incoming, incoming_more) + self.CHILD
        family = self.FAMILY + "1 CHIL @I3@\n"
        gwizard.run_step(
            "connect", gedcom_path=self._write(HEADER + records + family + TRLR)
        )
        gwizard.run_step("load")
        # The compare window found nobody for the wife.
        gwizard.context["pair_map"] = {
            self._source(gwizard, "Thomas"): self._tree("Thomas"),
            self._source(gwizard, "Mary"): None,
        }
        return gwizard

    @staticmethod
    def _first(db: Any, first: str) -> PersonHandle:
        """Return the handle of the person whose given name starts so."""
        return next(
            person.handle
            for person in db.iter_people()
            if person.get_primary_name().first_name.startswith(first)
        )

    def _source(self, gwizard: GedGWizard, first: str) -> PersonHandle:
        """Return the handle of an incoming person."""
        return self._first(gwizard.context["source_db"], first)

    def _tree(self, first: str) -> PersonHandle:
        """Return the handle of a person in the tree."""
        return self._first(self.db, first)

    def _merge(self, gwizard: GedGWizard, resolutions: dict[str, str]) -> None:
        """Merge the two Thomases, adding the relatives the tree lacks."""
        gwizard.run_step(
            "apply",
            source_person_handle=self._source(gwizard, "Thomas"),
            target_person_handle=self._tree("Thomas"),
            resolutions=resolutions,
            add_missing_relatives=True,
        )

    def test_the_wife_is_recognized(self) -> None:
        """No surname, the married one, or a given name spelled otherwise."""
        born = "1 BIRT\n2 DATE FEB 1952\n"
        for tree, incoming, more in (
            ("Mary //", "Mary /Cole/", ""),
            ("Mary /Cole/", "Mary //", ""),
            ("Mary A. /Baker/", "Mary A. /Cole/", ""),
            ("Mary /Cole/", "Mary /Baker/", ""),
            ("Mary Ann-Mari //", "Mary Ann-Marie /Cole/", born),
        ):
            with self.subTest(tree=tree, incoming=incoming):
                gwizard = self._load(tree, incoming, more, more)
                mary = self._source(gwizard, "Mary")
                self.assertEqual(gwizard.near_match(mary), self._tree("Mary"))
                thomas = self._source(gwizard, "Thomas")
                self.assertNotIn(mary, gwizard.missing_relatives(thomas))

    def test_another_wife_is_not(self) -> None:
        """Another name, birth or death is a second wife."""
        for tree, incoming, tree_more, incoming_more in (
            ("Ann /Cole/", "Mary /Cole/", "", ""),
            ("Mary /Cole/", "Mary /Dunn/", "", ""),
            ("Mary Ann //", "Mary Jane /Cole/", "", ""),
            (
                "Mary //",
                "Mary /Cole/",
                "1 BIRT\n2 DATE 1930\n",
                "1 BIRT\n2 DATE 1952\n",
            ),
            (
                "Mary //",
                "Mary /Cole/",
                "1 DEAT\n2 DATE 1980\n",
                "1 DEAT\n2 DATE 2010\n",
            ),
        ):
            with self.subTest(tree=tree, incoming=incoming, more=tree_more):
                gwizard = self._load(tree, incoming, tree_more, incoming_more)
                mary = self._source(gwizard, "Mary")
                self.assertIsNone(gwizard.near_match(mary))

    def test_no_route_adds_the_wife_again(self) -> None:
        """Choosing her, the family or all families adds no second Mary."""
        for route in ("spouse", "family", "link_families"):
            with self.subTest(route=route):
                gwizard = self._load("Mary //", "Mary /Cole/")
                thomas = gwizard.context["source_db"].get_person_from_handle(
                    self._source(gwizard, "Thomas")
                )
                key = {
                    "spouse": "spouse:%s" % self._source(gwizard, "Mary"),
                    "family": "family:%s" % thomas.get_family_handle_list()[0],
                    "link_families": "link_families",
                }[route]
                self._merge(gwizard, {key: "source"})
                names = [p.get_primary_name().first_name for p in self.db.iter_people()]
                self.assertEqual(names.count("Mary"), 1)
                text = format_link_summary(gwizard.context["link_summary"])
                self.assertIn("probably the same person as", text)

    def test_user_can_say_they_are_two_people(self) -> None:
        """After "Not a Match" she is added as the user wants."""
        gwizard = self._load("Mary //", "Mary /Cole/")
        mary = self._source(gwizard, "Mary")
        gwizard.context["chosen_pairs"] = {mary: None}
        self._merge(gwizard, {"spouse:%s" % mary: "source"})
        names = [p.get_primary_name().first_name for p in self.db.iter_people()]
        self.assertEqual(names.count("Mary"), 2)

    def test_the_child_waits_for_the_mother(self) -> None:
        """William joins no family without a mother; he comes after Mary."""
        for route in ("child", "link_families"):
            for in_tree in (False, True):
                with self.subTest(route=route, in_tree=in_tree):
                    gwizard = self._load("Mary //", "Mary /Cole/")
                    william = self._source(gwizard, "William")
                    if in_tree:
                        son = Person()
                        son.set_gender(Person.MALE)
                        source_son = gwizard.context["source_db"]
                        name = source_son.get_person_from_handle(william)
                        son.set_primary_name(name.get_primary_name())
                        with DbTxn("add", self.db) as trans:
                            self.db.add_person(son, trans)
                        gwizard.context["pair_map"][william] = son.handle
                    key = "child:%s" % william if route == "child" else route
                    self._merge(gwizard, {key: "source"})
                    (family,) = self.db.iter_families()
                    self.assertEqual(family.get_child_ref_list(), [])
                    people = self.db.get_number_of_people()
                    self.assertEqual(people, 3 if in_tree else 2)
                    if not in_tree:
                        text = format_link_summary(gwizard.context["link_summary"])
                        self.assertIn("merge Cole, Mary first", text)

                    # Once the two Marys are one, William has his family.
                    gwizard.context["pair_map"].pop(self._source(gwizard, "Mary"))
                    gwizard.context["person_map"] = {
                        self._source(gwizard, "Mary"): self._tree("Mary")
                    }
                    self._merge(gwizard, {key: "source"})
                    (family,) = self.db.iter_families()
                    self.assertEqual(len(family.get_child_ref_list()), 1)

    def test_a_surname_that_only_sounds_alike_is_no_match(self) -> None:
        """ "Dwyer" without a given name is not "Henry Dayer"."""
        self._open_tree("0 @I1@ INDI\n1 NAME Henry /Dayer/\n1 SEX M\n")
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        path = self._write(HEADER + "0 @I1@ INDI\n1 NAME /Dwyer/\n1 SEX M\n" + TRLR)
        gwizard.run_step("connect", gedcom_path=path)
        gwizard.run_step("load")
        (handle,) = gwizard.context["source_db"].get_person_handles()
        self.assertIsNone(gwizard.target_person_for(handle))


# ------------------------------------------------------------
#
# SameBirthdayTest
#
# ------------------------------------------------------------
class SameBirthdayTest(_MergeTreeTestCase):
    """A child born on the day of one in the tree is for the user to decide."""

    PARENT = (
        "0 @I1@ INDI\n1 NAME Ann /Cole/\n1 SEX F\n1 BIRT\n2 DATE 1950\n"
        "1 FAMS @F1@\n0 @F1@ FAM\n1 WIFE @I1@\n"
    )
    CHILD = "0 @I%d@ INDI\n1 NAME %s\n1 SEX %s\n1 BIRT\n2 DATE %s\n1 FAMC @F1@\n"

    def _tree(self, *children: tuple[str, str, str]) -> str:
        """Return the records of Ann and her children (name, sex, birth)."""
        text = self.PARENT
        text += "".join("1 CHIL @I%d@\n" % (n + 2) for n in range(len(children)))
        return text + "".join(
            self.CHILD % (number, *child) for number, child in enumerate(children, 2)
        )

    def _load(self, tree: str, incoming: str) -> GedGWizard:
        """Open the tree and the file."""
        self._open_tree(tree)
        gwizard = GedGWizard(self.db)
        self._wizards.append(gwizard)
        gwizard.run_step("connect", gedcom_path=self._write(HEADER + incoming + TRLR))
        gwizard.run_step("load")
        return gwizard

    @staticmethod
    def _named(db: Any, first: str) -> PersonHandle:
        """Return the handle of the person with this given name."""
        return next(
            person.handle
            for person in db.iter_people()
            if person.get_primary_name().first_name == first
        )

    def test_another_name_on_the_same_day(self) -> None:
        """He is a near match, and not added until the user says so."""
        gwizard = self._load(
            self._tree(("Robert A /Dunn/", "M", "3 MAR 1980")),
            self._tree(("Bobby /Cole/", "M", "3 MAR 1980")),
        )
        source_db = gwizard.context["source_db"]
        bobby = self._named(source_db, "Bobby")
        self.assertEqual(gwizard.near_match(bobby), self._named(self.db, "Robert A"))
        for chosen, people in (({}, 2), ({bobby: None}, 3)):
            gwizard.context["chosen_pairs"] = chosen
            gwizard.run_step(
                "apply",
                source_person_handle=self._named(source_db, "Ann"),
                target_person_handle=self._named(self.db, "Ann"),
                resolutions={"child:%s" % bobby: "source"},
                add_missing_relatives=True,
            )
            self.assertEqual(self.db.get_number_of_people(), people)

    def test_not_the_same_child(self) -> None:
        """Another day, a year alone, the other sex or a twin both have."""
        for tree, incoming in (
            ((("Robert /Dunn/", "M", "3 MAR 1980"),), ("Carl /Cole/", "M", "1980")),
            (
                (("Robert /Dunn/", "M", "3 MAR 1980"),),
                ("Carl /Cole/", "M", "4 MAR 1980"),
            ),
            (
                (("Robert /Dunn/", "M", "3 MAR 1980"),),
                ("Carla /Cole/", "F", "3 MAR 1980"),
            ),
        ):
            with self.subTest(incoming=incoming):
                gwizard = self._load(self._tree(*tree), self._tree(incoming))
                name = incoming[0].split()[0]
                child = self._named(gwizard.context["source_db"], name)
                self.assertIsNone(gwizard.near_match(child))
        twins = (
            ("Robert /Cole/", "M", "3 MAR 1980"),
            ("Carl /Cole/", "M", "3 MAR 1980"),
        )
        gwizard = self._load(self._tree(twins[0]), self._tree(*twins))
        carl = self._named(gwizard.context["source_db"], "Carl")
        self.assertIsNone(gwizard.near_match(carl))


if __name__ == "__main__":
    unittest.main()
