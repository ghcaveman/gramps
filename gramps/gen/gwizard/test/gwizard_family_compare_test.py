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
Tests for comparing and merging the families of people who are already
paired with a person in the tree.

The incoming Dad Doe and Mom Roe have a family with their daughter Ann, a
marriage in 1899 and a divorce in 1910. Each test starts from a tree that
has some of this already.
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
from gramps.gen.gwizard.gwizardgedcom import GedGWizard
from gramps.gen.lib import Date, EventType, FamilyRelType
from gramps.gen.user import User

HEADER = "0 HEAD\n1 CHAR UTF-8\n"
TRLR = "0 TRLR\n"
ZED = "0 @I9@ INDI\n1 NAME Zed /Zoe/\n1 SEX M\n"
DAD = "0 @I1@ INDI\n1 NAME Dad /Doe/\n1 SEX M\n{fams}"
MOM = "0 @I2@ INDI\n1 NAME Mom /Roe/\n1 SEX F\n{fams}"
ANN = "0 @I3@ INDI\n1 NAME Ann /Doe/\n1 SEX F\n1 BIRT\n2 DATE 1 JAN 1900\n{famc}"
MARRIAGE = "1 MARR\n2 DATE 1899\n2 PLAC Reno, NV\n"
DIVORCE = "1 DIV\n2 DATE 1910\n"
CENSUS_SOURCE = "0 @S1@ SOUR\n1 TITL Example Register\n"

SOURCE_GED = (
    HEADER
    + DAD.format(fams="1 FAMS @F1@\n")
    + MOM.format(fams="1 FAMS @F1@\n")
    + ANN.format(famc="1 FAMC @F1@\n")
    + "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n1 CHIL @I3@\n"
    + MARRIAGE
    + DIVORCE
    + TRLR
)


def tree(*parts: str) -> str:
    """Return a GEDCOM file made of these records."""
    return HEADER + "".join(parts) + TRLR


def linked(events: str = "", children: str = "1 CHIL @I3@\n") -> str:
    """Dad, Mom and Ann with a family in the tree."""
    return tree(
        DAD.format(fams="1 FAMS @F1@\n"),
        MOM.format(fams="1 FAMS @F1@\n"),
        ANN.format(famc="1 FAMC @F1@\n" if children else ""),
        "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n" + children + events,
    )


# ------------------------------------------------------------
#
# GWizardFamilyCompareTest
#
# ------------------------------------------------------------
class GWizardFamilyCompareTest(unittest.TestCase):
    """Families of paired people are compared and merged."""

    def setUp(self) -> None:
        """Prepare the fixtures for each test."""
        self._paths: list[str] = []
        self.db: Any = None
        self.gwizard: GedGWizard

    def tearDown(self) -> None:
        """Close the databases and delete the temporary files."""
        gwizard = getattr(self, "gwizard", None)
        if gwizard is not None:
            source_db = gwizard.context.get("source_db")
            if source_db is not None:
                source_db.close()
        if self.db is not None:
            self.db.close()
        for path in self._paths:
            if os.path.exists(path):
                os.remove(path)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _write(self, text: str) -> str:
        """Write GEDCOM text to a temporary file and return its path."""
        with tempfile.NamedTemporaryFile(
            suffix=".ged", mode="w", encoding="utf-8", delete=False
        ) as handle:
            handle.write(text)
        self._paths.append(handle.name)
        return handle.name

    def _open(self, target_ged: str, source_ged: str = SOURCE_GED) -> None:
        """Load the target tree and the incoming file into a fresh wizard."""
        self.db = import_as_dict(self._write(target_ged), User())
        self.gwizard = GedGWizard(self.db)
        self.assertTrue(
            self.gwizard.run_step("connect", gedcom_path=self._write(source_ged))
        )
        self.gwizard.run_step("load")

    def _first(self, db: Any, first: str) -> Any:
        """Return the person in ``db`` with this first name."""
        for person in db.iter_people():
            if person.get_primary_name().first_name == first:
                return person
        raise AssertionError("no person named %s" % first)

    def _entries(self) -> list[dict[str, Any]]:
        """Return the family comparison for the two Dads."""
        return self.gwizard.family_compare(
            self._first(self.gwizard.context["source_db"], "Dad").handle,
            self._first(self.db, "Dad").handle,
        )

    def _rows(self) -> list[Any]:
        """Return the compare rows for the incoming Dad."""
        rows = self.gwizard.run_step(
            "compare",
            source_person_handle=self._first(
                self.gwizard.context["source_db"], "Dad"
            ).handle,
            target_person_handle=self._first(self.db, "Dad").handle,
        )
        return [row for row in rows if row.field_type == "family"]

    def _merge_family(self, link_all: bool = False) -> None:
        """Merge Dad's family, one by one or with "link all families"."""
        (entry,) = self._entries()
        key = "link_families" if link_all else "family:" + entry["sf_handle"]
        self.assertTrue(
            self.gwizard.run_step(
                "apply",
                source_person_handle=self._first(
                    self.gwizard.context["source_db"], "Dad"
                ).handle,
                target_person_handle=self._first(self.db, "Dad").handle,
                resolutions={key: "source"},
            )
        )

    def _tree_family(self) -> Any:
        """Return the tree's only family."""
        (family,) = list(self.db.iter_families())
        return family

    def _event_types(self, family: Any) -> list[str]:
        """Return the sorted event types of a family."""
        return sorted(
            str(self.db.get_event_from_handle(ref.ref).get_type())
            for ref in family.get_event_ref_list()
        )

    # ------------------------------------------------------------------
    # what differs
    # ------------------------------------------------------------------
    def test_missing_events_and_relationship_are_differences(self) -> None:
        """A tree family without the marriage and divorce is flagged."""
        self._open(linked())

        (entry,) = self._entries()

        self.assertEqual(sorted(entry["differences"]), ["events", "relationship"])
        self.assertEqual(len(entry["event_handles"]), 2)
        self.assertIn("1899", entry["source_text"])
        self.assertIn("Marriage", entry["source_text"])
        (row,) = self._rows()
        self.assertEqual(row.status, "differ")

    def test_matching_family_has_no_differences(self) -> None:
        """A family with the same events and members is not listed."""
        self._open(linked(events=MARRIAGE + DIVORCE))

        (entry,) = self._entries()

        self.assertEqual(entry["differences"], [])
        self.assertEqual(self._rows(), [])

    def test_empty_events_are_ignored_and_events_listed_in_date_order(
        self,
    ) -> None:
        """
        Empty family events on either side are not shown or offered, and
        the summaries list events by date whatever their stored order.
        """
        empty = "1 MARR\n"
        source_ged = SOURCE_GED.replace(MARRIAGE, empty + MARRIAGE)
        self._open(linked(events=DIVORCE + MARRIAGE + empty), source_ged)

        (entry,) = self._entries()

        self.assertEqual(entry["differences"], [])
        self.assertEqual(entry["event_handles"], [])
        self.assertEqual(entry["source_text"], entry["target_text"])
        self.assertEqual(entry["source_text"].count("Marriage"), 1)
        self.assertLess(
            entry["source_text"].index("Marriage"),
            entry["source_text"].index("Divorce"),
        )

    def test_family_missing_from_the_tree_is_listed(self) -> None:
        """Dad and Mom are in the tree but not linked: the family is missing."""
        self._open(
            tree(
                DAD.format(fams=""),
                MOM.format(fams=""),
                ANN.format(famc=""),
                ZED,
            )
        )

        (entry,) = self._entries()

        self.assertIsNone(entry["tf_handle"])
        self.assertTrue(entry["actionable"])
        self.assertEqual(entry["differences"], ["family"])
        (row,) = self._rows()
        self.assertEqual(row.status, "source_only")

    def test_family_with_partner_not_in_tree_is_not_actionable(self) -> None:
        """With only Dad in the tree there is nothing to merge yet."""
        self._open(tree(DAD.format(fams=""), ZED))

        (entry,) = self._entries()

        self.assertFalse(entry["actionable"])
        self.assertEqual(entry["differences"], [])
        self.assertEqual(self._rows(), [])

    def test_child_missing_from_the_family_is_a_member_difference(self) -> None:
        """Ann is in the tree but not in the family."""
        self._open(linked(events=MARRIAGE + DIVORCE, children=""))

        (entry,) = self._entries()

        self.assertEqual(entry["differences"], ["members"])

    def test_events_already_in_the_tree_are_not_offered_again(self) -> None:
        """Only the divorce is missing when the marriage is already there."""
        self._open(linked(events=MARRIAGE))

        (entry,) = self._entries()

        self.assertEqual(len(entry["event_handles"]), 1)

    # ------------------------------------------------------------------
    # merging
    # ------------------------------------------------------------------
    def test_merge_copies_events_once_and_sets_relationship(self) -> None:
        """Merging twice leaves one marriage, one divorce and the type."""
        self._open(linked())

        self._merge_family()
        self._merge_family()

        family = self._tree_family()
        self.assertEqual(self._event_types(family), ["Divorce", "Marriage"])
        self.assertEqual(family.get_relationship(), FamilyRelType.MARRIED)
        self.assertEqual(self._entries()[0]["differences"], [])
        self.assertEqual(self._rows(), [])

    def test_merge_creates_the_missing_family(self) -> None:
        """A family the tree lacks is created with all three people."""
        self._open(
            tree(
                DAD.format(fams=""),
                MOM.format(fams=""),
                ANN.format(famc=""),
                ZED,
            )
        )

        self._merge_family()

        family = self._tree_family()
        dad = self._first(self.db, "Dad")
        mom = self._first(self.db, "Mom")
        ann = self._first(self.db, "Ann")
        self.assertEqual(family.get_father_handle(), dad.handle)
        self.assertEqual(family.get_mother_handle(), mom.handle)
        self.assertEqual([r.ref for r in family.get_child_ref_list()], [ann.handle])
        self.assertEqual(dad.get_family_handle_list(), [family.handle])
        self.assertEqual(ann.get_parent_family_handle_list(), [family.handle])
        self.assertEqual(self._event_types(family), ["Divorce", "Marriage"])

    def test_merge_adds_the_missing_child(self) -> None:
        """Merging a family whose child is not in it adds the child."""
        self._open(linked(events=MARRIAGE + DIVORCE, children=""))

        self._merge_family()

        family = self._tree_family()
        ann = self._first(self.db, "Ann")
        self.assertEqual([r.ref for r in family.get_child_ref_list()], [ann.handle])
        self.assertEqual(ann.get_parent_family_handle_list(), [family.handle])

    def test_relationship_changes_only_when_the_family_is_chosen(self) -> None:
        """Linking everything keeps a known type; choosing the family replaces it."""
        self._open(linked())
        family = self._tree_family()
        family.set_relationship(FamilyRelType.UNMARRIED)
        with DbTxn("set type", self.db) as trans:
            self.db.commit_family(family, trans)

        self._merge_family(link_all=True)
        self.assertEqual(
            self._tree_family().get_relationship(), FamilyRelType.UNMARRIED
        )

        self._merge_family()
        self.assertEqual(self._tree_family().get_relationship(), FamilyRelType.MARRIED)

    def test_family_that_cannot_be_merged_yet_changes_nothing(self) -> None:
        """Choosing a family with Mom missing from the tree does nothing."""
        self._open(tree(DAD.format(fams=""), ZED))

        self._merge_family()

        self.assertEqual(self.db.get_number_of_families(), 0)
        self.assertEqual(self.db.get_number_of_events(), 0)

    # ------------------------------------------------------------------
    # the same event in more or less detail
    # ------------------------------------------------------------------
    def _merged_marriages(self, tree_events: str, incoming: str) -> list[str]:
        """
        Merge a family that differs only in its events, twice, and return
        the dates of the tree's marriages.
        """
        source_ged = SOURCE_GED.replace(MARRIAGE + DIVORCE, incoming)
        source_ged = source_ged.replace(TRLR, CENSUS_SOURCE + TRLR)
        target_ged = linked(events=tree_events).replace(TRLR, CENSUS_SOURCE + TRLR)
        self._open(target_ged, source_ged)
        self._merge_family()
        self.assertNotIn("events", self._entries()[0]["differences"])
        self._merge_family()
        return [
            str(event.get_date_object())
            for event in self._tree_events(EventType.MARRIAGE)
        ]

    def _tree_events(self, event_type: int) -> list[Any]:
        """Return the tree family's events of this type."""
        events = [
            self.db.get_event_from_handle(ref.ref)
            for ref in self._tree_family().get_event_ref_list()
        ]
        return [event for event in events if event.get_type() == event_type]

    def test_a_fuller_date_updates_the_marriage(self) -> None:
        """ "24 May 1899" replaces "May 1899" and brings its source."""
        dates = self._merged_marriages(
            "1 MARR\n2 DATE MAY 1899\n2 PLAC Reno, NV\n",
            "1 MARR\n2 DATE 24 MAY 1899\n2 PLAC Reno, NV\n2 SOUR @S1@\n3 PAGE Page 4\n",
        )

        self.assertEqual(dates, ["1899-05-24"])
        (marriage,) = self._tree_events(EventType.MARRIAGE)
        self.assertEqual(len(marriage.get_citation_list()), 1)

    def test_a_marriage_without_details_is_filled_in(self) -> None:
        """A tree marriage with no date takes the incoming one's."""
        dates = self._merged_marriages("1 MARR Y\n", "1 MARR\n2 DATE ABT 1899\n")

        self.assertEqual(len(dates), 1)
        self.assertIn("1899", dates[0])

    def test_a_less_exact_date_leaves_the_marriage(self) -> None:
        """ "1899" does not replace or add to "24 May 1899"."""
        dates = self._merged_marriages(
            "1 MARR\n2 DATE 24 MAY 1899\n", "1 MARR\n2 DATE 1899\n"
        )

        self.assertEqual(dates, ["1899-05-24"])

    def test_the_same_marriage_gets_the_new_source(self) -> None:
        """A marriage that reads the same still brings a new source, once."""
        dates = self._merged_marriages(
            "1 MARR\n2 DATE 1899\n",
            "1 MARR\n2 DATE 1899\n2 SOUR @S1@\n3 PAGE Page 4\n",
        )

        self.assertEqual(dates, ["1899-00-00"])
        (marriage,) = self._tree_events(EventType.MARRIAGE)
        self.assertEqual(len(marriage.get_citation_list()), 1)

    def test_another_day_is_another_marriage(self) -> None:
        """3 May and 24 May are two marriages."""
        dates = self._merged_marriages(
            "1 MARR\n2 DATE 3 MAY 1899\n", "1 MARR\n2 DATE 24 MAY 1899\n"
        )

        self.assertEqual(dates, ["1899-05-03", "1899-05-24"])

    def test_one_record_is_one_marriage(self) -> None:
        """
        A marriage whose date was corrected in the tree does not come back
        with the wrong one from a file that cites the same page.
        """
        cited = "1 MARR\n2 DATE %s\n2 SOUR @S1@\n3 PAGE %s\n"
        page = "The Example Times; 28 Feb 1920; Springfield, Ohio; image 280492"
        for tree_page, count in ((page, 1), (page.replace("280492", "77"), 2)):
            with self.subTest(count=count):
                self._open(
                    linked(events=cited % ("ABT FEB 1920", tree_page)).replace(
                        TRLR, CENSUS_SOURCE + TRLR
                    ),
                    linked(events=cited % ("DEC 1920", page)).replace(
                        TRLR, CENSUS_SOURCE + TRLR
                    ),
                )
                (entry,) = self._entries()
                self.assertEqual("events" in entry["differences"], count == 2)
                self._merge_family(link_all=True)
                dates = [
                    self.db.get_event_from_handle(ref.ref).get_date_object()
                    for ref in self._tree_family().get_event_ref_list()
                ]
                self.assertEqual(len(dates), count)
                self.assertEqual(dates[0].get_month(), 2)

    def test_another_town_is_another_marriage(self) -> None:
        """A marriage in Salem does not change the one in Reno."""
        dates = self._merged_marriages(
            "1 MARR\n2 DATE 1899\n2 PLAC Reno, Nevada\n",
            "1 MARR\n2 DATE MAY 1899\n2 PLAC Salem, Oregon\n",
        )

        self.assertEqual(dates, ["1899-00-00", "1899-05-00"])

    def test_a_date_before_a_year_is_left_alone(self) -> None:
        """ "Before 1899" is not replaced by "1899"."""
        self._merged_marriages("1 MARR\n2 DATE BEF 1899\n", "1 MARR\n2 DATE 1899\n")

        first = self._tree_events(EventType.MARRIAGE)[0]
        self.assertEqual(first.get_date_object().get_modifier(), Date.MOD_BEFORE)

    def test_a_marriage_listed_twice_comes_once(self) -> None:
        """A file with one marriage twice adds no second one to the tree."""
        place = "2 PLAC Reno, Washoe, Nevada, "
        twice = (
            "1 MARR\n2 DATE 2 JUL 1899\n" + place + "USA\n"
            "1 MARR\n2 DATE 2 JUL 1899\n" + place + "United States\n"
            "2 SOUR @S1@\n3 PAGE Page 4\n"
        )

        dates = self._merged_marriages(
            "1 MARR\n2 DATE 2 JUL 1899\n" + place + "USA\n", twice
        )

        self.assertEqual(dates, ["1899-07-02"])
        (marriage,) = self._tree_events(EventType.MARRIAGE)
        self.assertEqual(len(marriage.get_citation_list()), 1)

    def test_a_new_marriage_listed_twice_comes_once(self) -> None:
        """The same when the tree has no marriage; the exact date is kept."""
        incoming = (
            "1 MARR\n2 DATE ABT APR 1899\n"
            "1 MARR\n2 DATE 19 APR 1899\n1 MARR\n2 DATE 1 JAN 1905\n"
        )
        self._open(linked(events=""), SOURCE_GED.replace(MARRIAGE + DIVORCE, incoming))
        self.assertEqual(self._entries()[0]["changes"].count("adds event: Marriage"), 2)

        dates = self._merged_marriages("", incoming)

        self.assertEqual(sorted(dates), ["1899-04-19", "1905-01-01"])

    def test_repeated_events_are_not_taken_for_one(self) -> None:
        """A census can come again, so only an equal one is the same."""
        self._open(
            linked(events="1 CENS\n2 DATE 1900\n"),
            SOURCE_GED.replace(
                MARRIAGE + DIVORCE, "1 CENS\n2 DATE JUN 1900\n1 CENS\n2 DATE 1910\n"
            ),
        )

        self._merge_family()

        self.assertEqual(len(self._tree_events(EventType.CENSUS)), 3)

    # ------------------------------------------------------------------
    # what merging would do, in words
    # ------------------------------------------------------------------
    def test_the_child_to_be_linked_is_named(self) -> None:
        """The family says that merging it links Ann."""
        self._open(linked(events=MARRIAGE + DIVORCE, children=""))

        (entry,) = self._entries()

        self.assertIn("links as child: Doe, Ann", entry["changes"])

    def test_a_child_with_other_parents_is_named_as_left_out(self) -> None:
        """Ann has other parents in the tree, so she is not linked."""
        self._open(
            tree(
                DAD.format(fams="1 FAMS @F1@\n"),
                MOM.format(fams="1 FAMS @F1@\n"),
                ANN.format(famc="1 FAMC @F2@\n"),
                "0 @I9@ INDI\n1 NAME Zed /Zoe/\n1 SEX M\n1 FAMS @F2@\n",
                "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n",
                "0 @F2@ FAM\n1 HUSB @I9@\n1 CHIL @I3@\n",
            )
        )

        (entry,) = self._entries()

        self.assertIn(
            "does not link Doe, Ann, who has other parents in your tree",
            entry["changes"],
        )

    def test_relatives_not_in_the_tree_are_named(self) -> None:
        """With only Dad in the tree, Mom and Ann are named as missing."""
        self._open(tree(DAD.format(fams=""), ZED))

        (entry,) = self._entries()

        self.assertEqual(entry["changes"], ["not in your tree: Roe, Mom; Doe, Ann"])

    def test_a_child_of_another_gender_is_not_called_missing(self) -> None:
        """Ann is male in the tree: she is refused, not missing."""
        self._open(
            linked(events=MARRIAGE + DIVORCE).replace(
                "1 NAME Ann /Doe/\n1 SEX F", "1 NAME Ann /Doe/\n1 SEX M"
            )
        )

        (entry,) = self._entries()

        self.assertEqual(entry["changes"], [])

    def test_a_family_with_nothing_to_merge_has_no_changes(self) -> None:
        """A family the tree already has says nothing."""
        self._open(
            linked(events=MARRIAGE + DIVORCE),
        )

        (entry,) = self._entries()

        self.assertEqual(entry["changes"], [])


if __name__ == "__main__":
    unittest.main()
