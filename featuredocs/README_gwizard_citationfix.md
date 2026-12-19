## Overview

The **GWizard Citation Fix** tool provides a wizard-style interface for cleaning up repositories, sources, citations, and notes in the open Family Tree. It guides the user through eight sequential cleanup layers, each applying automated fixes or presenting a review dialog where the user can accept or modify suggestions before proceeding. The layers are:

1. **Unpack Conflated Source** – Parse mixed text headers, extract repository entries, and separate publication info from source titles.
2. **Repository Consolidate** – Merge duplicate repositories into gold-standard ones and clean repeated address lines.
3. **Fix Repositories** – Link sources to best-guess repositories and create missing repository entries.
4. **Fix Sources** – Merge near-duplicate sources, trim whitespace, quarantine non-sources, and flag titles that are file names for review.
5. **Unpack Conflated Citation** – Extract dates and URLs mixed into volume/page fields or notes, unpack citation fields, and remove repeated links to the same citation.
6. **Citation Attributes** – Assign Genealogical Proof Standard (GPS) quality attributes (Source Type, Information Type, Evidence Type) and QUAY confidence ratings to citations, lowering online-tree citations to Low confidence.
7. **Link Citation Media** – Discover and link documentary media from galleries, sources, or orphan files to citations, following Media Fix rules.
8. **Fix Notes** – Remove import debris and empty notes, list each note only once per record, trim whitespace, and merge citations that this makes identical.

Each layer is one undo step (Edit > Undo), and the full "Accept all hints" run applies all eight layers in sequence, each as a single transaction.

## Usage

The tool is launched from the **Tools** menu in Gramps: **Tools** → **GWizard Citation Fix**. The main window titled **"GWizard Citation Fix"** opens with the following buttons, in the order they appear on screen. Note that **Close/Cancel** are not listed; only the action-area buttons are included:

1. **Generate report** – Prompts for a save location and writes a CitationFixReport.txt file containing the analysis of the family tree, including statistics, remediation summaries, and before/after comparisons. The report filename is `CitationFixReport.txt`.
2. **Unpack Conflated Source** – Opens the *Unpack Conflated Source* dialog, which displays source titles that contain mixed text (repository name, title, publication info). The user can press **Accept hints** to populate suggested repository, title, and publication-info fields, then **Apply** to commit the changes to the database.
3. **Repository Consolidate** – Opens the *Repository Consolidate* grid dialog, showing problem repositories with their associated sources. Each row has a dropdown to select a golden-standard target repository. **Accept hints** sets each dropdown to its suggested target; **Apply** merges and consolidates according to the chosen targets.
4. **Fix Repositories** – Opens the *Fix Repositories* merge dialog, distinct from Repository Consolidate; focuses on repointing sources to repositories.
5. **Fix Sources** – Opens the *Fix Sources* grid dialog, showing problem sources (near-duplicates, whitespace issues, orphan sources). Each row has a dropdown with options to merge into a keeper source, trim whitespace, or quarantine the source. **Accept hints** sets dropdowns to suggested targets; **Apply** merges, trims, or quarantines as chosen.
6. **Unpack Conflated Citation** – Opens the *Unpack Conflated Citation* dialog, showing citations with conflated page/date/URL text or repeated links. The user can press **Accept hints** to populate suggested volume/page, date, and notes fields, then **Apply** to commit the changes.
7. **Citation Attributes** – Opens the *Citation Attributes* grid dialog, showing citations without complete Genealogical Proof Standard (GPS) attributes. Each row has entry boxes for Source Type, Information Type, Evidence Type, and QUAY confidence. **Accept hints** populates suggestions based on keyword matching; **Apply** writes the attributes to the citations.
8. **Link Citation Media** – Opens the *Link Citation Media* dialog, showing candidate media-to-citation links with status indicators (🟢 Safe, 🟡 Review). Each row has a choice dropdown (**Link to Citation**, **Skip / Ignore**, and **Link & Detach from Owner** when applicable). **Accept safe hints** sets safe rows to **Link**; **Apply** links the chosen media to their citations.
9. **Accept all hints** – Runs all eight cleanup layers automatically, using the same code as each dialog's **Accept hints** and **Apply**, inside one transaction per layer. A confirmation dialog appears before starting; the result window shows a summary of changes, remediation before/after counts, and post-processing comparison. Each step is one undo step (up to 8 undos).
### Button subsections

### Generate report
Prompts for a save location and writes the CitationFixReport.txt.
![Report save file chooser](images/gwizard_citationfix-generate-report-save.png)
![Report generated](images/gwizard_citationfix-generate-report.png)

### Unpack Conflated Source
Opens the *Unpack Conflated Source* dialog.
![Unpack conflated source dialog](images/gwizard_citationfix-unpack-conflated-source.png)

### Repository Consolidate
Opens the *Repository Consolidate* dialog.
![Repository consolidate dialog](images/gwizard_citationfix-repository-consolidate.png)

### Fix Repositories
Opens the *Fix Repositories* merge dialog (distinct from Repository Consolidate; focuses on repointing sources to repositories).
_No existing screenshot; this dialog reuses the repository-consolidate visual pattern but is a separate dialog_.

### Fix Sources
Opens the *Fix Sources* dialog.
![Fix sources dialog](images/gwizard_citationfix-fix-sources.png)

### Unpack Conflated Citation
Opens the *Unpack Conflated Citation* dialog.
![Unpack conflated citation dialog](images/gwizard_citationfix-unpack-conflated-citation.png)

### Citation Attributes
Opens the *Citation Attributes* dialog.
![Citation attributes dialog](images/gwizard_citationfix-citation-attributes.png)

### Link Citation Media
Opens the *Link Citation Media* dialog.
![Link citation media dialog](images/gwizard_citationfix-link-citation-media.png)

### Fix Notes
Opens the *Fix Notes* dialog.
![Fix notes dialog](images/gwizard_citationfix-fix-notes.png)

### Accept all hints
Runs all eight cleanup layers automatically. After completion, shows the *Accept All Hints Complete* window.
![Accept all hints complete](images/gwizard_citationfix-accept-all-hints-complete.png)
![Accept all hints](images/gwizard_citationfix-accept-all-hints.png)

## Configure Options

The GWizard Citation Fix tool has no user-configurable options dialog; all behavior is controlled by the wizard layers. The options class `GWizardCitationFixOptions` is minimal:

- The options dictionary is initialized empty (`self.options_dict = {}`)
- The options help dictionary is initialized empty (`self.options_help = {}`)
- No preference settings or configurable controls are exposed to the user

The tool's behavior is determined by the eight fix layers (`AUTO_STEP_LAYERS`) that run in sequence when **Accept all hints** is pressed. Each layer uses its own headless auto-fix function (e.g., `auto_fix_sources`, `auto_consolidate_repositories`) that applies the same logic as the dialog's **Accept hints** and **Apply** buttons.

## Features

- **Eight-step wizard** – Guides the user through a logical cleanup sequence: sources → repositories → citations → media → notes.
- **Accept all hints** – Runs all eight layers automatically, each as a single Edit > Undo step, with a complete report at the end.
- **Review before commit** – Every layer presents a dialog where the user can accept suggestions or modify values before applying.
- **Gold-standard repository matching** – Automatically matches repository names against a catalog of gold-standard genealogy repositories (FamilySearch, Ancestry.com, etc.) for type and URL assignment.
- **GPS attribute assignment** – Infers and assigns Source Type, Information Type, Evidence Type, and QUAY confidence based on keyword matching in citation text.
- **Media linking** – Detects and links documentary media (photos, vital records scans, etc.) from person/event galleries, source-level attachments, or orphan files to citations, with compatibility scoring and conflict detection.
- **Conflated text unpacking** – Separates mixed source titles and citation field text into their proper repository, title, page, date, and note components.
- **Note deduplication and cleanup** – Removes import debris, purging empty notes, listing each note only once per record, and merging citations that become identical after note fixes.
- **Comprehensive reporting** – Generates a CitationFixReport.txt with statistics, remediation summaries (before/after counts for citations missing source, page, GPS attributes, etc.), and post-processing comparisons.
- **No configuration required** – The tool has no user-configurable options; it operates on the open family tree database with built-in gold-standard mappings.