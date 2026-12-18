Title: Add GWizard Media Fix, a tool to find, merge and organize media files

## Summary

Adds **GWizard Media Fix** to Tools > Family Tree Processing. It helps repair the media of a Family Tree, for example after an import from another program or after media files were moved or renamed.

- **Generate report**: lists missing, misplaced, duplicated and unused media files, and records without a file.
- **Find missing media**: finds missing files by content (checksum) or by file name, and can search a folder the user picks.
- **Fix media references**: merges media records that share a file, removes unused records, and corrects probable misspellings of names in descriptions.
- **Consolidate media location**: moves or copies files into the base media path and gives them standard names.
- **Undo last file moves**: puts files back and repoints their records.
- **Accept all hints**: runs the steps in order after showing a preview.

## Safety

- Changes are listed for review before they are made.
- A moved file never overwrites another file, and no file is deleted.
- A file is not matched by name alone when another record already uses it.
- If an error stops a move part way, the files are put back to match the rolled-back database.

## Relation to #2630

The first commit adds two small modules that GWizard File Merge (#2630) also contains, with the same content: file naming and a selectable label. This pull request does not need #2630. Whichever is merged second needs a small rebase, because both add entries to `tools.gpr.py`, `POTFILES.in` and `POTFILES.skip`.

## Testing

- 322 new unit tests.
- Black and mypy pass.

Resolves #14416
