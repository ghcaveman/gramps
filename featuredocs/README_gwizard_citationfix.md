## Overview

GWizard Citation Fix cleans up the repositories, sources, citations and notes in the open Family Tree. Trees imported from another program often have these mixed together: a source title that also holds the website and page number, the same repository under several names, web addresses in the Volume/Page field, or import logs saved as notes.

The tool works in eight steps. Each step lists the problems it found, suggests a fix for each one, and changes nothing until you press **Apply**.

Run **GWizard Media Fix** first. The Link Citation Media step only offers images that follow the Media Fix rules.

## Usage

Open a Family Tree, then choose **Tools > Family Tree Processing > GWizard Citation Fix**. The **GWizard Citation Fix** window opens with these buttons:

1. **Generate report** - Saves a report on the state of your citations and opens it. It does not change the tree.
2. **Unpack Conflated Source** - Splits a mixed source title into a repository, a clean title and publication information.
3. **Repository Consolidate** - Merges duplicate repositories.
4. **Fix Repositories** - Links each source to a repository, creating the repository if needed.
5. **Fix Sources** - Merges duplicate sources, trims stray spaces, and quarantines sources with no repository or no citations.
6. **Unpack Conflated Citation** - Moves web addresses and access dates out of the Volume/Page field.
7. **Citation Attributes** - Adds Genealogical Proof Standard (GPS) attributes and adjusts the confidence level.
8. **Link Citation Media** - Links document images to the citations they support.
9. **Fix Notes** - Removes import logs and empty notes, and trims stray spaces.
10. **Accept all hints** - Runs all eight steps in order, without review.

Run the steps in the order shown, because later steps build on earlier ones. Most step windows work the same way:

1. Read the **Hint** column, which says what the tool suggests.
2. Press **Accept hints** to fill in the suggestions. The number on the button is how many there are. This does not change the tree yet.
3. Change anything that looks wrong, or enter your own values.
4. Press **Apply** to save the changes to the tree.
5. Press **Close** when you are done.

To reverse a step, choose **Edit > Undo**.

### Generate report

1. Press **Generate report**. The **Save Citation Fix Report** window opens.
2. Choose a folder and file name. The default name is `CitationFixReport.txt`.
3. Press **Save**. The report is written and opens in the **GWizard Citation Fix report** window.
4. Press **Close** when you have finished reading.

Run the report before you start and again at the end to see what has improved.

![Choosing where to save the report](images/gwizard_citationfix-generate-report-save.png)

![The finished report](images/gwizard_citationfix-generate-report.png)

### Unpack Conflated Source

1. Press **Unpack Conflated Source**. The window lists each source whose title mixes in other details.
2. Press **Accept hints** to fill in the **Repository**, **Source Title** and **Publication Info** boxes, or type your own values.
3. Press **Apply**. Page numbers, memorial IDs and similar text taken out of a title are kept in the source's publication information.

![Unpack Conflated Source window](images/gwizard_citationfix-unpack-conflated-source.png)

### Repository Consolidate

1. Press **Repository Consolidate**. The window lists repositories that look like duplicates, with the sources that use them.
2. Press **Accept hints** to set the **Consolidate into (target)** drop-downs. Names that are only similar are marked "check before merging" and are left for you to decide.
3. Press **Apply**. The duplicates are merged and their sources now use the repository that was kept. Address lines that only repeat the repository's name are also removed.

![Repository Consolidate window](images/gwizard_citationfix-repository-consolidate.png)

### Fix Repositories

1. Press **Fix Repositories**. The window lists sources that have no repository, or whose repository is not one of the well-known names the tool recognises.
2. Press **Accept hints** to set the **Merge into (golden)** drop-downs, or choose a repository yourself. The hint gives the reason for each suggestion. Golden entries are well-known repositories, such as FamilySearch and Ancestry.com.
3. Press **Apply**. Each source is linked to the repository you chose, which is created if it is not in the tree yet.

![Fix Repositories window](images/gwizard_citationfix-fix-repositories.png)

### Fix Sources

1. Press **Fix Sources**. The window lists duplicate sources, titles with stray spaces, and sources with no repository or no citations.
2. Press **Accept hints** to set the **Fix into (target)** drop-downs. Check each suggested merge before you go on.
3. Press **Apply**.

When sources are merged, any different author or publication text is kept in a note on the source that remains. Quarantine deletes nothing: it links the source to a repository named "Quarantine" so you can find it later.

![Fix Sources window](images/gwizard_citationfix-fix-sources.png)

### Unpack Conflated Citation

1. Press **Unpack Conflated Citation**. The window lists citations with a web address or access date in the wrong place, missing page details that can be recovered, or repeated links.
2. Press **Accept hints** to fill in the **Volume/Page/URL**, **Date** and **Notes** boxes, or type your own values.
3. Press **Apply**. Repeated links to the same citation are removed too, even on rows you left blank.

![Unpack Conflated Citation window](images/gwizard_citationfix-unpack-conflated-citation.png)

### Citation Attributes

1. Press **Citation Attributes**. The window lists citations that need GPS attributes. The columns on the left show the current values.
2. Press **Accept hints** to fill in the **Source Type**, **Information Type**, **Evidence Type** and **Conf(Q)** boxes, or type your own values.
3. Press **Apply**.

The suggestions come from keywords in the source title, Volume/Page and notes, not from reading the record, so check them. Hints never replace an attribute you have already set and never raise the confidence level.

![Citation Attributes window](images/gwizard_citationfix-citation-attributes.png)

### Link Citation Media

1. Press **Link Citation Media**. The window lists images that seem to belong to a citation. Safe matches are already set to **Link to Citation**; matches marked Review are set to skip.
2. Press **Inspect** on a row to see the image, its score and the reasons for the match.
3. Change the **Choice** drop-down where needed. **Link & Detach from Owner**, offered on some rows, also removes the image from the gallery or source it came from.
4. Press **Apply**. The images are linked and the window closes.

**Accept safe hints** sets all the safe matches back to **Link to Citation**.

![Link Citation Media window](images/gwizard_citationfix-link-citation-media.png)

### Fix Notes

1. Press **Fix Notes**. The window lists import logs, empty notes, notes with stray spaces, and notes listed more than once on the same record.
2. Press **Accept hints** to fill in the **Action** and **Note** boxes. The actions are **Purge** (delete the note), **Trim** (remove stray spaces) and **Dedupe** (list the note only once per record).
3. Clear both boxes for any note you want to leave alone.
4. Press **Apply**. Citations that are now identical are merged.

![Fix Notes window](images/gwizard_citationfix-fix-notes.png)

### Accept all hints

1. Press **Accept all hints**. A window lists what each of the eight steps will do.
2. Press **Accept all** to go ahead, or **Cancel** to stop.
3. When it finishes, the **Accept All Hints Complete** window shows what changed, with counts from before and after.
4. Press **Close**.

This applies every suggestion without review, so make a backup of your tree first. Each step is a separate undo, so reversing everything can take up to eight uses of **Edit > Undo**.

![Accept all hints confirmation](images/gwizard_citationfix-accept-all-hints.png)

![Accept All Hints Complete window](images/gwizard_citationfix-accept-all-hints-complete.png)

## Configure Options

There are no settings to configure.

## Features

- Eight clean-up steps that you can run one at a time or all together.
- Suggestions you can review and change before anything is saved.
- Each step can be reversed with **Edit > Undo**.
- A built-in list of well-known repositories, used to correct names and fill in the repository type and web address.
- Years, events and places in source titles are compared, so different census years, or birth and death indexes, are not suggested as duplicates.
- Image matches are scored out of 100. A score of 70 or more is marked Safe.
- A report with an overall health score, examples of each problem and a suggested order of fixes.
