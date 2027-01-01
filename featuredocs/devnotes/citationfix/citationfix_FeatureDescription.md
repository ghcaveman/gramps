# GWizard Citation Fix: feature description

GWizard Citation Fix cleans up the repositories, sources, citations and notes in the open Family Tree. Trees imported from another program often arrive with these mixed together: a source title that also holds the website and page number, the same repository under three names, web addresses in the Volume/Page field, or import logs saved as notes. The tool finds these problems, suggests a fix for each, and lets you review the suggestions one step at a time.

It is in **Tools > Family Tree Processing > GWizard Citation Fix**. It needs GWizard Media Fix, which should be run first.

## How it works

The window has a button for each step, in the order they should be run. Each step opens a grid with the current values, boxes or drop-downs for the new ones, and a hint.

1. **Review the hints.** Nothing is filled in until you ask, except in Link Citation Media, where safe matches are already set to link.
2. **Accept hints** fills in the suggestions. You can change any of them, or make your own choices instead.
3. **Apply** saves the changes. Rows you leave alone stay as they are, with two exceptions: Repository Consolidate still tidies repeated address lines, and Unpack Conflated Citation still removes repeated links.

**Accept all hints** runs all ten steps in order without review, after a confirmation. It uses the same hints and the same code as the individual steps. At the end it shows what changed, counts before and after, and what still needs a person to decide.

## The steps

| Step | What it does |
|---|---|
| 1. Unpack Conflated Source | Splits a mixed source title into a repository, a clean title and publication information |
| 2. Repository Consolidate | Merges duplicate repositories and removes address lines that only repeat the repository's name |
| 3. Fix Repositories | Links each source to a repository, creating the repository if needed |
| 4. Fix Sources | Merges duplicate sources, trims stray spaces, and quarantines sources with no repository or no citations. Its **Split mixed sources** button undoes a wrong merge |
| 5. Unpack Conflated Citation | Moves web addresses out of Volume/Page into a note and access dates into the citation date, and fills an empty Volume/Page from the citation's notes or the source's publication information |
| 6. Citation Attributes | Adds the Genealogical Proof Standard attributes (Source Type, Information Type, Evidence Type) and lowers the confidence where it is too high |
| 7. Record IDs and Links | Gives each online record ID its link, and each link its ID |
| 8. Check Shared Images | Detaches an image from people it is not of, where citations without details, or several deaths, share it |
| 9. Link Citation Media | Links document images to the citations they support |
| 10. Fix Notes | Deletes import logs and empty notes, and trims stray spaces |

Some clean-up happens along the way:

- Steps 4, 5 and 10 merge citations that are identical in every field.
- Steps 5 and 10 remove repeated links, where one record lists the same citation or note more than once.
- Step 4 reconnects a citation that has lost its source, if its notes or attributes name exactly one source in the tree.

## How suggestions are made

**Repositories** are compared with a built-in list of 35 well-known ones, such as FamilySearch, Ancestry.com, Find a Grave and the National Archives. Repositories on the list also get their type and web address filled in. Accept hints merges repositories only when they are clearly the same. Names that are merely similar are marked "check before merging" and left to you.

**A source's repository** is worked out from its current repository's name, then from other sources with the same title, then from the wording of its own title.

**Duplicate sources** are found by title, ignoring small differences such as "U.S.". The event and place have to agree, so a birth index and a death index are never suggested as duplicates. If both sources are in the same repository, "index" and "collection" are ignored too. The copy that is kept is the one with a repository, then the one with the newer "U.S." title, then the one with more citations.

**Years** keep similar collections apart. Any four-digit number starting with 1 or 20 is read as a year, and titles match only if their years are within 4 of each other, so the 1900 and 1910 censuses are never merged. A range ending in "Current" or "Present" also matches recent years.

**Citation attributes** come from keywords in the source title, Volume/Page and notes. For example, an online family tree is Authored, Secondary and Indirect with Low confidence, and an index is Derivative, Secondary and Direct.

**Record IDs and links** are matched by site: FamilySearch, Ancestry.com, Find a Grave, BillionGraves and every site the GWizard archive merges use. A person's link goes on the Internet tab. A citation's link goes in a citation note, because Gramps leaves most citation attributes out of a GEDCOM export. When an ID and a link disagree, or a record has several different IDs for one site, the step lists it for you to correct and changes nothing. An Ancestry `_AMTID` event, which a RootsMagic file brings in, counts as the person's Ancestry ID.

**Shared images** are found by place. Ancestry leaves the details of some citations blank, so two people's citations of one collection look the same though their images differ, and a program that merges duplicates keeps one image for both. The step compares where each person's residence and census events put them. If another citation of the image has details, they say what the image shows, and people elsewhere are suggested. If none has, everyone sharing the image is listed once two of them were in different places, and you look at the image to decide. The image of a death record that is on deaths of different years is listed too, but never suggested, because only reading the record tells whose it is. Detaching keeps the citation, the image and its file.

**Mixed sources** have at least two citations whose Volume/Page or image names another kind of record than the source's title, such as death records under "Marriage Records". **Split mixed sources** in Fix Sources lists them. The ones you tick move to a source with the title you give, which is made with the old one's author, publication information and repository if there is none yet. A note that names only the other kind of record moves too. Accept all hints never splits a source.

**Media links** are scored out of 100 on document type, year, surname, given name, sheet or page number, and shared words. The step looks at images in person and event galleries, images attached to sources, and images not used anywhere. A score of 70 or more is Safe. Lower scores that are still plausible are marked Review and start on Skip. A pair with any conflict, such as a different year or surname, is not offered. The report lists attached images that conflict with their citation, by the same rules. A range such as "1822-1995" or a film number such as "M1951" is not read as a year, a birth, death or marriage date is used only for a record of that kind, and a place in the source title is not read as a surname.

## What protects the tree

- **Each step can be undone.** Applying a step is one transaction, so **Edit > Undo** reverses it. Accept all hints takes up to ten undos.
- **An error cancels the step.** If a step fails while saving, its changes are dropped. Accept all hints reports the failure and goes on to the next step.
- **Merged sources keep their text.** Where the author, publication information or abbreviation differs, the discarded wording is saved in a note on the source that stays.
- **Quarantine deletes nothing.** It links the source to a repository named "Quarantine" so you can find it later. Any repository it already had stays linked.
- **Existing values are respected.** A citation's date is never replaced. Hints never replace an attribute you have already set or raise a confidence level.
- **Only known import logs are deleted.** Notes are removed if they are empty or contain one of two known import messages.
- **Images stay where they are.** Linking an image leaves it in its gallery or source too, unless you choose **Link & Detach from Owner**.

## The report

**Generate report** writes a text file, `CitationFixReport.txt` by default, and opens it. It does not change the tree. It covers:

- problems in repositories, sources, citations and notes, with examples
- people and vital events that have no citation
- media problems, including images that seem to be on the wrong citation, with the person and the IDs to look up
- sources that mix kinds of record, such as death records under "Marriage Records"
- a death record image attached to deaths of different years
- an overall health score out of 100
- a suggested order of fixes

If you have opened a step other than Repository Consolidate, or run Accept all hints, since opening the window, the report also compares the tree with how it was before.

## Limits

- Record links are built from the ID. The step does not go online, so it does not check that a page still opens.
- Attributes are keyword guesses, not a reading of the record. Citations with no recognised keyword get no suggestion.
- The wording rules are for English titles, mainly as Ancestry and FamilySearch write them.
- Images are offered for linking only if they follow the Media Fix rules: a base media path is set, the path is relative and inside it, the file can be read, and no other media record uses the same file. The step lists the images it left out and why.
- After a merge, one citation without details can serve many people. Link Citation Media then gives the image's owner a copy of the citation with the image, and leaves the others' citation as it is. If it cannot tell whose image it is, the row starts on Skip.
- The tool needs the Gramps window; it does not run from the command line.

## What else is in the branch

`gwizard_citationfix` is built on `gwizard_mediafix`, which is built on `gwizard_filemerge`, so it also contains both of those features. Changes to their files belong in their own branches. The CitationFix addon depends on the MediaFix and GWizardFileMerge addons and does not include their code.

## Where the code is

Everything is in `gramps/plugins/tool/` unless shown otherwise.

| Part | Location |
|---|---|
| Menu tool, main window and Accept all hints | `gwizardcitationfix.py` |
| Database changes | `gwizardcitationrepairengine.py` |
| Shared text, title and year rules | `gwizardcitationshared.py` |
| Well-known repository list | `gw_goldstandardrepos.py` |
| Media matching and scoring | `gwizardcitationmediaengine.py` |
| Report | `gwizardcitationreport.py` |
| Step 1 | `gw_unpacksourcesdialog.py` |
| Step 2 | `gw_repoconsolidatedialog.py` |
| Step 3 | `gw_repomergedialog.py` |
| Step 4 | `gw_sourcesfixdialog.py`; splitting: `gw_splitsourcedialog.py`, `gwizardcitationsplitsource.py` |
| Step 5 | `gw_unpackcitationsdialog.py` |
| Step 6 | `gw_citationattributesdialog.py` |
| Step 7 | `gw_recordidsdialog.py`, `gwizardcitationrecordids.py`; the ID reader is `gramps/gen/gwizard/gwizard_filemerge_citeids.py`, from `gwizard_filemerge` |
| Step 8 | `gw_sharedmediadialog.py`, `gwizardcitationsharedmedia.py` |
| Step 9 | `gw_linkcitationmediadialog.py` |
| Step 10 | `gw_notesfixdialog.py` |
| Tests | `test/gw_*_test.py` |
| Addon packaging | `addon_package_citationfix.toml` in the repo root |

The tool is registered as stable. The addon package targets Gramps 5.2 to 6.2.
