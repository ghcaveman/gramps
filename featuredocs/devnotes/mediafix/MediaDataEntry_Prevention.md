# Preventing Media Fix issues at data entry

GWizard Media Fix repairs media records after the fact. This branch (`mediafix_dataentry`) applies the same rules while a record is being entered. This note maps each Media Fix finding to where it came from, what the forms now do, and what is still open.

## Where media is entered

| Entry point | Code |
| :--- | :--- |
| "Select a media object" dialog | `gramps/gui/editors/addmedia.py`, `gramps/gui/glade/addmedia.glade` |
| Media editor (Media view, *Add*) | `gramps/gui/editors/editmedia.py` |
| Media reference editor (Gallery tab, *Add*) | `gramps/gui/editors/editmediaref.py` |
| Files dropped on a gallery | `gramps/gui/editors/displaytabs/gallerytab.py` |
| Files dropped on the Media view | `gramps/plugins/view/mediaview.py` |

All five use two new modules: `gramps/gen/gwizard/gwizard_mediafix_entry.py` (the rules, no GUI) and `gramps/gui/editors/gwizard_mediafix_entrycheck.py` (the questions). Every gallery goes through the Gallery tab, so people, families, events, citations, sources and places are covered without changes to their own editors.

## Findings and their prevention

| Media Fix finding | How entry caused it | Now |
| :--- | :--- | :--- |
| Absolute file paths | "Convert to a relative path" was off by default | On by default. |
| Files outside default path | Files were recorded wherever they were; with the option on they became `../../Downloads/x.jpg` | New option "Keep in the media folder, with a standard file name", on by default. If it is off, the full path is kept, never `../`. |
| Non-standard filenames | Nothing named the file | The copy gets the name Media Fix would give it, and a file already in the media folder is renamed, in the folder it is in. The owner comes from the open editor windows (citation, event, person). |
| Duplicate file references | Nothing checked for an existing record | The select dialog shows "Already in the family tree"; on saving, the form offers *Use existing* / *Add anyway*. Dropped files reuse the existing record. |
| Missing files | The media reference editor saved any typed path | Refused, as in the media editor. |
| Records without a file | The media reference editor saved an empty path; a dropped folder became a record | Refused; folders are skipped. |
| Permission denied files | Not checked | Refused with an explanation. |
| Wrong checksum | A path typed by hand kept the old checksum | It is set again whenever the path changes. |
| Name mismatches | Not checked | A probable misspelling in a "Surname, Given - ..." title is offered for correction. Alternate names count as right. |

Two smaller fixes: an unusable file in a multiple drop no longer stops the files after it, and quotes around a pasted path (Windows "Copy as path") are removed.

## Limits

* Only a new record, or one whose path was changed, has its file renamed. Editing the title of an existing record does not rename its file.
* A file that another record also uses keeps its name.
* The name is also kept when the owner is not certain: media added from the Media view, media of a place, and a person, family or citation that has no Gramps ID yet because it was never saved.
* No copy is made when the tree has no base media path; the dialog says so.
* If the person, family or event editor is cancelled after a picture was added, the media record (and the copied file) stays, as before. Media Fix lists it as unreferenced.
* These are changes to Gramps' own editors, so they cannot ship in the MediaFix addon; they need this branch, `goatgramps/core` or upstream.

## Naming settings

The filename template is one saved setting for all family trees, used by Media Fix, the archive-merge tools and the media forms. It can be changed in two places:

* **Preferences > Family Tree > Media file names** (`gramps/gui/gwizard/gwizard_mediafix_naming.py`, added to the tab in `gramps/gui/configure.py`): the "Keep in the media folder" check box, the template with Media Fix's presets, an example name, and a list of what the name parts mean. A template with an unknown name part or unmatched braces is not saved.
* Media Fix's *Consolidate media location* dialog, as before.

*Naming settings...* opens that section of Preferences on top of the dialog it is pressed in:

* "Select a media object", which also shows the name the file will have ("Will be saved as: ..."), or why it keeps its own.
* *Consolidate media location*. That button is in the `gwizard_mediafix` branch. It looks for `gwizard_mediafix_naming.py` and is left out where that does not exist, as in the MediaFix addon on an ordinary Gramps.

## Renames and undo

A rename at entry is a run of its own in Media Fix's move log (`GWizardMediaFix-moves.csv` in the base media path), written with Media Fix's own `MoveLog`, so *Undo last file moves* reverses it like any other run.

* The record is saved and the file renamed in one transaction. If it fails, the file gets its old name back.
* If the file cannot be renamed (open in another program, say) or the log cannot be written, the record is saved with the file's present name and the user is told.
* *Undo last file moves* reverses one run at a time, newest first. Pictures entered after a *Consolidate* run are therefore undone before it.
* As with Media Fix, Edit > Undo reverts only the database. After undoing the *adding* of a record that way, the file keeps its new name, because the log has no record left to repoint.
* Copies into the media folder are not logged: the original is still where it was.

## Suggested next steps

1. Ask for the base media path (`ensure_base_media_path`) when the first media object is added.
2. Offer to repoint an existing record when the chosen file has the checksum of one whose file is missing.
3. Remove the media record when the editor it was added from is cancelled.
4. Media Manager's *Add images not included in database* stores absolute paths and no checksums; make it use the entry rules.
5. The FamilySearch source import (`gramps/gui/fs/person/mixins/source_import.py`) stores no checksum and does not look for an existing record. This belongs in the FamilySearch branch.
6. Move the person and name rules that `gwizard_mediafix_entry.py` repeats out of `gwizardmediafix.py`, so there is one copy. Until then, `gwizard_mediafix_entry_test.py` checks that both give the same file name.
