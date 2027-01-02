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
## Overview

GWizard File Merge is a Family Tree Processing tool that compares an external genealogy file — GEDCOM, Gramps XML, or any other format an installed Gramps importer handles — side-by-side with the open Family Tree. It displays every person from the incoming file on the left panel and shows only the similar people from your Family Tree on the right panel, ranked by similarity score. You can review each incoming person against matched tree people and merge selected differences person by person, or add an incoming person as a brand-new record. Matches are suggested automatically based on name, surname and birth date, with parents, spouses and children telling namesakes apart. Names in other languages and short forms count as the same given name, such as Giuseppe, Joseph and Joe. Differing fields are offered one by one for review and merge.

The tool never changes the incoming file; it only reads it and operates on the open Family Tree database. Changed match settings stay in effect until Gramps is closed. Your choices of matches are saved in the Gramps user folder, not in the tree. All merges are applied in a single database transaction that is rolled back if anything fails.

## Usage

With your Family Tree open, choose **Tools > Family Tree Processing > GWizard File Merge** from the menu bar. The following steps walk through the complete flow:

1. The **Select File to Compare** file chooser dialog opens. Browse to the external genealogy file you want to compare against your tree. The dialog offers **All supported files** filters (based on installed Gramps importers) and **All files**. Click **OK**.

2. While the file is read, a **Loading Data Merge** progress meter appears ("Reading the selected file...", then "Building the comparison window..."). If the file cannot be read, a **Load Failed** error is shown and nothing changes.

3. The **GWizard Compare** window opens, showing:
   - **Left panel**: every person in the incoming GEDCOM file
   - **Right panel**: similar people from your Family Tree, closest first, with match percentages
   - A **settings bar** at the top with match tolerances
   - A **toolbar** with navigation and action buttons below the settings bar

4. Use the **Minimum match:** spin box to set the lowest match score percentage (default 25%) for a person to appear on the right panel.

5. Toggle **Birth years within ±** and set the spin box to allow a birth year difference (default 10 years). People with no known birth year are always considered.

6. Select **Look in:** to choose which tree people are considered:
   - **Similar-sounding surname** — matches people with names that sound similar (standard behavior). Alternate names count, such as a maiden name, and so does a husband's surname for his wife
   - **Similar surname and same first initial** — narrows the search to people with the same first initial
   - **Everyone (slow on large trees)** — considers all people in the tree

7. Set **Show up to:** the maximum number of similar people to list for one incoming person (default 25).

8. Toggle **Pair each tree person only once** to ensure each tree person is matched with at most one incoming person.

9. Click **Apply** to re-run the matching with your current settings.

10. To navigate through people with differences, click **Previous** to move to the previous person that has differences (wraps to the last).
11. To navigate through people with differences, click **Next** to move to the next person that has differences (wraps to the first).

12. To select an incoming person and see their similar tree matches, click on their row in the left panel. The right panel updates to show the closest matches.

13. Click **Merge...** to open the field-by-field merge dialog for the currently selected matched person pair. (The button is greyed out when the incoming person has no match.)

14. If the suggested tree person is the wrong one, click **Not a Match**. That person is dropped from the list, and you can pick another similar person or add the incoming person as new.

15. When the incoming person has no match, the same button reads **Add as New...**. Click it to open the **Add as New Person** dialog. (See the "Add as New..." subsection below for details.)

16. When finished, click **Close** to close the comparison window.

### Add as New...

![Add as New Person dialog](images/gwizard_filemerge-add-as-new.png)

In the compare window, select an incoming person that has no match in your Family Tree. (If a wrong person is suggested, click **Not a Match** first.) Click **Add as New...**. The **Add as New Person** dialog opens, showing the incoming person's name and a preview of relatives already in your tree, with the name and birth year of the person each one matches.

The **Link family relationships** checkbox is checked by default. Leave it checked to link the new person's relatives (father, mother, spouse, children) to matching people already in your tree; relatives with no match are linked when they are added. Uncheck this box if you do not want to link any family relationships. A relative whose closest match has a different first name, such as James for John, is neither linked nor added until you decide: select that relative in the compare window, then merge the two or click **Not a Match**.

If the **Link family relationships** box is checked and there are relatives who are not in your tree, the **Also add relatives who are not in your tree as new people** checkbox becomes available. Check this box to also add parents, spouses and children who are not already in your tree as new people (unchecked by default).

Click **Add**. The incoming person, with their birth and death events and places, is copied into your Family Tree (a place you already have is used again, even when the file writes it another way, such as "PA" for "Pennsylvania") and the compare window refreshes. If some relationships could not be linked, a **Some relationships were not linked** warning lists them after the add completes. If a record, such as a place or a picture, could not be copied, a **Some details were not copied** warning names it; the same is shown after a merge.

### Merge...

![GWizard Merge dialog](images/gwizard_filemerge-merge.png)

In the compare window, select a matched person pair (a person found in both the incoming file and your Family Tree). Click **Merge...**. The **GWizard Merge** dialog opens, showing each field of the incoming person on the left against the same field of your tree person on the right.

Fields are grouped under **Individual Details** (names, surname prefix, nickname, call name, suffix, title, gender, birth, death, FamilySearch ID, and the sources for the name and person), **Family Relations** (Father, Mother, Spouse), **Children**, and **Events & Other Records**. For any field where you want the incoming value, click the **=>** arrow button next to that row; it changes to **✓**. Click it again to undo the choice. Fields you leave alone keep your tree's current value.

A relative who is already in your tree has no arrow, since there is no one to add. When the incoming file knows more about that relative, the row says **incoming has more detail** and has a **Compare...** button, which opens the relative's own merge window. What you apply there is saved right away; your choices in the first window are kept.

A relative with the same name who is male in one record and female in the other is not matched, and is not added as a second person either. The row puts the two side by side, says which is which, and has a **Compare...** button. If the incoming gender is right, take it there and click **Apply**; if your tree's is right, leave the gender alone and take anything else you want. If they really are two people, select the incoming one in the compare window and click **Add as New**.

When both people have a birth (or death) and they differ, the button has three choices, and each click moves to the next:

- **=>** keeps your tree's event.
- **✓** merges the two events: the more detailed date and place are kept and the incoming citations are added. If the dates or places disagree, your tree's event stays as it is and the incoming one is added as an alternate event; the row says so beforehand.
- **✓ Sources** appears in place of **✓** when your tree's event already has the same or more detail: its date and place stay as they are, and only what is new, such as sources, is added to it.
- **+ALT** keeps your tree's event as it is and adds the incoming one as an alternate event.

To choose everything at once, click **Select All** at the bottom of the window. It leaves choices you have already made as they are, and skips rows with a ⚠ warning and **Citations Without a Page**, which are yours to choose one by one. **Select None** takes every choice back. While a relative in the window still has a **Compare...** button you have not used, **Select All** stays greyed out and says how many are left. Open each one and click **Apply** or **Cancel** there; the button then shows a ✓, and a relative seen once is not asked for again in other windows.

Click **Apply**. Before anything is written, the dialog checks for references (notes, media, citations, sources, repositories) that exist in the incoming file but not in your tree. If any are missing, a **Confirm Importing Missing References** warning asks whether to import them — answer **Yes** to import them along with the merge, or **No** to cancel and change your selection. The merge runs in a single transaction, so either all accepted changes are written or none are. On success the dialog closes and the compare window refreshes; on failure a **Merge failed** error is shown and no changes are made.

## Configure Options

The following GUI controls are available in the comparison window:

- **Minimum match:** spin box (0–100, default 25%) — sets the lowest match score percentage for a person to appear on the right panel
- **Birth years within ±:** checkbox with spin box (0–100, default 10 years) — when active, excludes tree people born further apart than the specified years; people with no known birth year are always considered
- **Look in:** combo box — selects which tree people are considered for matching
  - Similar-sounding surname (default)
  - Similar surname and same first initial
  - Everyone (slow on large trees)
- **Show up to:** spin box (1–500, default 25) — most similar people to list for one incoming person
- **Pair each tree person only once:** checkbox — when chosen, each tree person is matched with at most one incoming person
- **Apply** button — re-runs the matching with the current settings
- **Previous** button — moves to the previous person that has differences (wraps to the last)
- **Next** button — moves to the next person that has differences (wraps to the first)
- **Merge...** button — opens the field-by-field merge dialog for the selected matched person pair
- **Not a Match** button — shown when the selected incoming person has a match; rejects that tree person so you can pick another or add the incoming person as new
- **Add as New...** button — replaces **Not a Match** when the selected incoming person has no match; opens the Add as New Person dialog
- **Saved Choices** button — shows how many people you picked, rejected or merged a match for; click it to forget this for one person or for everyone in the file
- **File filters** — in the **Select File to Compare** chooser, **All supported files** (based on installed importers) or **All files**

No separate tool options dialog appears — the tool's options class defines no configurable options, so the tool launches directly from the menu with its default settings.

## Features

- Compare an external genealogy file (GEDCOM, Gramps XML, ...) side by side with the open Family Tree
- Merge differences person by person, field by field: given name, surname, surname prefix, nickname, call name, gender, birth, death, FamilySearch ID, sources, and relationships
- Add an incoming person as a new record in your tree, duplicating their events and places
- Link family relationships (father, mother, spouse, children) when adding a new person
- Accept only chosen differences with per-field arrow buttons; everything else stays as-is in your tree
- Automatic detection of dangling references (notes, media, citations, sources, repositories) with an option to import them before merging, preventing broken links
- All changes are applied in one database transaction that is rolled back if anything fails
- Progress meter while loading, and error handling for files that cannot be read
- Configurable match tolerances (minimum match percentage, birth year window, scope, maximum shown)
- Pairing control: each tree person can be matched with at most one incoming person
- The matches you picked, "Not a Match" and finished merges are kept for the next time you open the same file, or a newer export of it, with the same tree
- Match settings persist until Gramps is closed
