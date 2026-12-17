# GWizard File Merge: feature description

GWizard File Merge compares another genealogy file with the open Family Tree and lets you merge it in one person at a time, choosing each detail yourself. Gramps' own import adds everything in a file at once, which leaves duplicates to clean up when the file covers people you already have. This tool is for that case: a relative's GEDCOM, or an older or edited export of your own tree.

It is in **Tools > Family Tree Processing > GWizard File Merge**. It reads GEDCOM, Gramps XML and any other format an installed Gramps importer handles. The incoming file is loaded into a temporary database and is never changed.

## How it works

1. **Choose a file.** The tool loads it and matches every person in it against the tree.
2. **Compare.** The left panel lists everyone in the incoming file. The right panel lists only the people in the tree who resemble the selected person, closest first, with a match percentage. Details of both people appear below. Previous and Next step through the people who differ or have no match.
3. **Decide for each person:**
   - **Merge...** opens the two people side by side, field by field.
   - **Not a Match** rejects the suggested person, so you can pick another or add the incoming person as new.
   - **Add as New...** copies the incoming person into the tree.

## Matching

The match percentage is based on given name, surname and birth date, each worth about a third. People recorded with different sexes (male and female) are never matched. A settings bar controls who is listed:

| Setting | Default |
|---|---|
| Minimum match | 25% |
| Birth years within | 10 years (unknown birth years are always allowed) |
| Look in | Similar-sounding surname; can be narrowed by first initial or widened to everyone |
| Show up to | 25 people |
| Pair each tree person only once | On |

Changed settings stay in effect until Gramps is closed. Matches you pick or reject by hand are kept while the compare window is open.

## Merging two people

Differing rows are highlighted. Clicking **=>** takes the incoming value, and clicking again takes the choice back. Rows you leave alone do not change. The rows cover:

- **Individual details:** names, surname prefix, nickname, call name, suffix, title, gender, birth, death, FamilySearch ID, and the sources for the name and person
- **Relatives:** father, mother, spouses and children
- **Events and other records**
- **Other details:** alternate names, attributes, addresses, notes, web links, media and LDS ordinances
- **Families:** relationship type, family events and members

Birth and death have a third choice, **+ALT**, which adds the incoming event as an alternate and leaves the tree's event alone. The window also marks which side has the more detailed date or place.

### What protects the tree

- **Empty values never overwrite.** A blank incoming field leaves the tree's value in place.
- **Names keep their detail.** A shorter form of a name does not replace a fuller one. A name that is replaced is kept as an "Also Known As" name.
- **Birth and death are combined.** The more specific date and place win, and the incoming citations, notes and media are added. If the dates conflict, the incoming event is added separately.
- **You are warned first.** The tool asks before replacing a nickname, call name, suffix or title that the tree already has, and before importing the notes, media, citations, sources and repositories that the chosen details need.
- **Existing records are reused.** Matching sources, citations, repositories, places, notes and media are shared instead of duplicated.
- **Each merge is one transaction.** If the merge fails with an error, nothing is changed.

## Adding a new person

The new person arrives with their events, names, notes, media and citations. **Link family relationships**, on by default, connects them to relatives already in the tree, and a preview shows who will be linked. A second option, off by default, also adds parents, spouses and children who are not in the tree.

Relatives are not linked when the birth years make it implausible, such as a parent under 12 or over 80 at a child's birth. After an add, the tool lists any relationships it could not link.

## Limits

- Merging is person by person; there is no "merge all".
- A father or mother can be linked only if the tree person has no one in that place, and a child only if they have no parents in the tree. Links that would make someone their own ancestor, or marry a parent to a child, are refused. The tool says when it leaves someone out.
- The compare window closes when its tree is closed or another one is opened.
- Media records are merged, but picture files are not copied or moved. That is GWizard Media Fix's job.
- A note, source or other attached record that cannot be copied is skipped and written to the log.
- "Everyone" matching is slow on large trees.
- The tool needs the Gramps window; it does not run from the command line.

## What else is in the branch

`gwizard_filemerge` is the base of the other GWizard branches, so it also holds code they share:

- **Multi-Archive Record Scan** checks people in the tree against online archives and scores the likely matches.
- **Multi-Archive Citation Scan** lists citations by how much work they need, looks for better records, and fetches missing images for review before anything is attached.
- **Shared helpers** cover record scoring, media lookup and naming, tool start-up, CSV export and error messages that can be copied.

The two scans have no menu entry in this branch. The archive branches (WikiTree, NARA, FamilySearch and others) register them, because the scans need at least one archive to search.

The branch also changes two core files: `gramps/gui/dialog.py`, so error text can be selected, and `gramps/gui/viewmanager.py`, which keeps the GWizard tools together in the menu.

## Where the code is

| Part | Location |
|---|---|
| Merge engine | `gramps/gen/gwizard/gwizardgedcom.py` |
| Match scoring and shared base classes | `gramps/gen/gwizard/gwizard_base.py` |
| Match settings and ranking | `gramps/gen/gwizard/gwizard_filemerge_match.py` |
| Compare window | `gramps/gui/gwizard/gwizard_filemerge_compare.py`, built on `gwizardcompare.py` |
| Merge and Add as New dialogs | `gramps/gui/gwizard/gwizardmergedialog.py` |
| Menu tool | `gramps/plugins/tool/gwizardmerge.py` |
| Addon packaging | `addon_package_filemerge.toml` |

The tool is registered as stable, for everyone. The addon package targets Gramps 5.2 to 6.2.
