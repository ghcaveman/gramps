# GWizard Citation Fix User Manual

## Overview
GWizard Citation Fix is a wizard-style tool for cleaning up repositories, sources, citations, and notes in your Gramps Family Tree. It identifies common issues such as mixed source titles, duplicate repositories, citations missing pinpoint details, and notes needing cleanup, then presents review steps where you can accept or modify suggestions before applying changes. The tool guides you through eight sequential steps: Unpack Conflated Source, Repository Consolidate, Fix Repositories, Fix Sources, Unpack Conflated Citation, Citation Attributes, Link Citation Media, and Fix Notes. Each step shows the current values, suggested fixes with hints, and allows you to accept or change each suggestion. All changes are fully undoable via Edit > Undo, with each step counting as one transaction.

## Usage
From the Gramps menu bar, select **Tools > Family Tree Processing > GWizard Citation Fix** to open the GWizard Citation Fix window. The window appears as a modal dialog titled "GWizard Citation Fix" containing a vertical column of action buttons and an "Accept all hints" action-area button positioned to the left of the Close button.

The main window contains the following action buttons (in the order they appear on screen, from top to bottom). Note that the Close button is excluded per the specification, but the **Accept all hints** button is included as it is an action-area button.

1. **Generate report** — Opens a file chooser to save the citation fix report.
2. **Unpack Conflated Source** — Reviews and separates mixed source titles.
3. **Repository Consolidate** — Merges duplicate repositories and cleans address lines.
4. **Fix Repositories** — Links sources to repositories and creates missing entries.
5. **Fix Sources** — Merges near-duplicate sources and quarantines non-sources.
6. **Unpack Conflated Citation** — Extracts dates and URLs from mixed citation fields.
7. **Citation Attributes** — Assigns Genealogical Proof Standard (GPS) quality attributes and confidence ratings.
8. **Link Citation Media** — Links documentary media to citations from galleries and sources.
9. **Fix Notes** — Removes import debris, empty notes, and trims whitespace.
10. **Accept all hints** — Applies all eight automated steps in sequence without review, after confirmation.

### Generate report
1. Click the **Generate report** button.
2. A "Save Citation Fix Report" file chooser dialog opens, prompting for a location and filename. The default filename is `CitationFixReport.txt`.
3. The dialog presents **Cancel** and **Save** buttons.
4. Clicking **Save** saves the generated report to the chosen location and records the folder for future use.
5. After saving, the report view dialog opens automatically, displaying the full citation analysis.
6. The report window is titled "GWizard Citation Fix report" and contains a scrolled text view with the analysis; click **Close** to dismiss it.

![Save Citation Fix Report dialog](images/gwizard_citationfix-generate-report-save.png)

### Unpack Conflated Source
1. Click the **Unpack Conflated Source** button.
2. The Unpack Sources dialog opens, titled "Unpack Conflated Source", showing source titles that need review.
3. The dialog contains an **Apply** button to accept the suggested unpacking and a **Close** button to dismiss the dialog.
4. Review each source title and modify suggestions as needed, or click **Apply** to accept all suggested changes.

![Unpack Sources dialog](images/gwizard_citationfix-unpack-conflated-source.png)

### Repository Consolidate
1. Click the **Repository Consolidate** button.
2. The Repository Consolidate dialog opens, titled "Repository Consolidate", showing repositories that can be merged.
3. The dialog contains an **Apply** button to merge selected repositories and a **Close** button to dismiss the dialog.
4. Review the suggested merges and click **Apply** to consolidate duplicate repositories into gold-standard names.

![Repository Consolidate dialog](images/gwizard_citationfix-repository-consolidate.png)

### Fix Repositories
1. Click the **Fix Repositories** button.
2. The Repository Merge dialog opens, titled "Fix Repositories", showing sources that need repository assignments.
3. The dialog contains **Apply** and **Close** buttons.
4. Review each source and assign or create repositories as suggested, then click **Apply** to save the changes.

![Fix Repositories dialog](images/gwizard_citationfix-fix-repositories.png)

### Fix Sources
1. Click the **Fix Sources** button.
2. The Source Fix dialog opens, titled "Fix Sources", showing sources that need review for duplicates or non-sources.
3. The dialog contains **Apply** and **Close** buttons (appearing in two groups within the dialog).
4. Review each source, mark duplicates, quarantine non-sources, and click **Apply** to save the changes.

![Fix Sources dialog](images/gwizard_citationfix-fix-sources.png)

### Unpack Conflated Citation
1. Click the **Unpack Conflated Citation** button.
2. The Unpack Citations dialog opens, titled "Unpack Conflated Citation", showing citations with mixed volume/page/date fields.
3. The dialog contains an **Apply** button to accept the suggested unpacking and a **Close** button to dismiss the dialog.
4. Review each citation and click **Apply** to extract dates and URLs into the appropriate fields.

![Unpack Citations dialog](images/gwizard_citationfix-unpack-conflated-citation.png)

### Citation Attributes
1. Click the **Citation Attributes** button.
2. The Citation Attributes dialog opens, titled "Citation Attributes", showing citations that need GPS quality attributes assigned.
3. The dialog contains an **Apply** button to assign the suggested attributes and a **Close** button to dismiss the dialog.
4. Review each citation's suggested Source Type, Information Type, Evidence Type, and QUAY confidence rating, then click **Apply** to assign the attributes.

![Citation Attributes dialog](images/gwizard_citationfix-citation-attributes.png)

### Link Citation Media
1. Click the **Link Citation Media** button.
2. The Link Citation Media dialog opens, titled "Link Citation Media", showing candidate media links that can be associated with citations.
3. The dialog contains **Apply**, **Inspect**, and **Close** buttons.
4. Review the candidate links; safe matches are pre-selected. Use **Inspect** to examine a selected link in detail, then click **Apply** to link the selected media to the corresponding citations.

![Link Citation Media dialog](images/gwizard_citationfix-link-citation-media.png)

### Fix Notes
1. Click the **Fix Notes** button.
2. The Fix Notes dialog opens, titled "Fix Notes", showing notes that need cleanup (removal of import logs, empty notes, whitespace trimming).
3. The dialog contains an **Apply** button to apply the suggested note fixes and a **Close** button to dismiss the dialog.
4. Review the suggested changes and click **Apply** to trim whitespace, merge identical notes, and remove import logs.

![Fix Notes dialog](images/gwizard_citationfix-fix-notes.png)

### Accept all hints
1. Click the **Accept all hints** button.
2. A confirmation dialog opens, titled "Accept all hints", asking you to confirm that you want to apply all eight automated steps without review. ![Accept all hints confirmation dialog](images/gwizard_citationfix-accept-all-hints.png)
3. The dialog presents **Accept all** and **Cancel** buttons.
4. Clicking **Accept all** runs all eight steps in sequence (Unpack Conflated Source, Repository Consolidate, Fix Repositories, Fix Sources, Unpack Conflated Citation, Citation Attributes, Link Citation Media, Fix Notes). Each step is one transaction, so Edit > Undo can reverse up to eight steps.
5. After all steps complete, a dialog titled "Accept All Hints Complete" opens, showing a summary of changes, before/after counts, and what still needs a person to decide.
6. The "Accept All Hints Complete" dialog contains a scrolled report and a **Close** button to dismiss it. ![Accept All Hints Complete dialog](images/gwizard_citationfix-accept-all-hints-complete.png)

## Configure Options
The tool provides the following GUI controls and options, matching the buttons and dialogs in the order they appear on the main window:

- **Generate report** — Opens the report save file chooser.
- **Unpack Conflated Source** — Opens the Unpack Sources review dialog.
- **Repository Consolidate** — Opens the Repository Consolidate review dialog.
- **Fix Repositories** — Opens the Repository Merge review dialog.
- **Fix Sources** — Opens the Source Fix review dialog.
- **Unpack Conflated Citation** — Opens the Unpack Citations review dialog.
- **Citation Attributes** — Opens the Citation Attributes review dialog.
- **Link Citation Media** — Opens the Link Citation Media review dialog.
- **Fix Notes** — Opens the Fix Notes review dialog.
- **Accept all hints** — Runs all eight automated steps in sequence after confirmation.

Additionally, each fix layer dialog provides its own controls:

- **Apply** — Accepts the suggested changes for the current step.
- **Close** — Dismisses the current dialog without applying changes.
- **Accept all** / **Cancel** — Presented in the "Accept all hints" confirmation dialog.
- **Inspect** — Available in the Link Citation Media dialog for examining individual links.

## Features

- Wizard-style cleanup of repositories, sources, citations, and notes in the open Family Tree.
- Eight sequential fix steps that can be run individually or all at once via **Accept all hints**.
- Each step is fully undoable; applying a step counts as one Edit > Undo transaction.
- Repository consolidation uses a gold-standard list of 35 well-known repository names (e.g., FamilySearch, Ancestry.com, Find a Grave, National Archives).
- Citation attributes are inferred from keywords in source titles, Volume/Page fields, and notes (e.g., online family trees are flagged as Authored, Secondary and Indirect with Low confidence).
- Media linking scores images out of 100 based on document type, year, surname, given name, sheet or page number, and shared words; a score of 70 or more is Safe.
- Generated report (`CitationFixReport.txt`) covers problems in repositories, sources, citations, and notes; people and vital events that have no citation; media problems; and an overall health score out of 100.
- If you have opened a step other than Repository Consolidate, or run Accept all hints, since opening the window, the report also compares the tree with how it was before.
- Attributes are keyword guesses, not a reading of the record; citations with no recognised keyword get no suggestion.
- The wording rules are for English titles, mainly as Ancestry and FamilySearch write them.
- Images are offered for linking only if they follow the Media Fix rules: a base media path is set, the path is relative and inside it, the file can be read, and no other media record uses the same file.
- The tool needs the Gramps window; it does not run from the command line.
- Depends on GWizard Media Fix for base media path setup and Media Fix rules for image linking.
