GoatGramps Changes
==================

This file lists the features in the `goatgramps/core` branch that are
**not** in Gramps `master`. It is maintained by hand and is the authoritative
answer to "what makes this fork different?".

The per-commit history is not useful for this purpose: the development
history contains work-in-progress commits (`Reverted last change`,
`Attempt 1 for pipeline fix`, `First trial, non-working`), so features are
grouped here by *what they do* rather than by commit.

Do **not** record these changes in `NEWS`. That file is generated from commit
messages by scripts and is overwritten by upstream on nearly every rebase
(upstream has modified it 166 times).


User-visible features
---------------------

* **Thumbnails in chart reports.** The Ancestor Tree and Descendant Tree
  reports can render a small portrait for each person. Portraits are scaled to
  fit a fixed box rather than being placed at their native size, and an
  optional mask (SVG) can be applied to give them a rounded or oval shape.
  See the *Thumbnails* section of the report options.

* **Age at death and marriage duration in tree charts.** The Ancestor Tree
  and Descendant Tree reports show `d. 1975 (age 75)` beside a deceased
  person, and how long each marriage lasted (`m. 1925  (50 yrs)`). The
  marriage span is shown for every union that has ended, including the
  second and later marriages of a remarried partner. The Pedigree view shows
  both too, and the Descendant view shows the age at death. Each has a
  *Display age/years* option, on by default: in the reports' options, and in
  Configure View for the two views, where a change takes effect immediately.

* **Descendant view.** A new live chart view, *Descendant* under Charts,
  that lays out the active person's descendants from left to right, each
  person shown with their spouse. Buttons beside each box jump to that
  person's parents or children, and clicking a box makes that person
  active. The right-click menu edits the person or family, adds parents,
  copies to the clipboard and navigates to siblings and children. The
  chart can be dragged to scroll. Configure View sets whether images,
  tags and age/years are shown, and the tree size.

* **No blank lines in chart boxes.** The person and family boxes in the
  Pedigree and Descendant views no longer show an empty line when a birth or
  death date, or a marriage date, name or place, is missing.

* **LDS-style GEDCOM extensions.** `libgedcom.py` parses a set of extra tags
  used by some third-party GEDCOM producers, including `_PREF`, `_PAREN`,
  `_ITALIC`, `_NAME`, `_PLAC_DEFN`, `_EVENT_DEFN` and the related definition
  record tags. Test data files exercising these tags are included.

* **GEDCOM import warnings.** Warnings for suppressed or unrecognised tags
  are reported once per distinct tag rather than once per occurrence, the
  message width has been adjusted, and all "ignored" flags are handled the
  same way. Several legacy import errors that previously aborted an import
  are now ignored, and the "Line ignored" message carries the line number.

* **FamilySearch fixes.** Persist FamilySearch ID links independently of the
  editor, avoid committing live editor edits, and fix the live-person Compare
  bug and the Open Person in FamilySearch button enable/disable state.
  *Merged from contributor dsblank (PR #2475).*

* **FamilySearch redirects stay signed in.** When FamilySearch redirected a
  request sent through the Gramps sign-in service (such as for a person
  merged into another), it was followed without the sign-in and the session
  ended up signed out. Redirects now go back through the service. Files:
  `gramps/gen/fs/session.py`.

* **GWizard Media Fix tool.** A media maintenance tool that works on both
  the media records and the files on disk. It reports on media health, finds
  missing files and suggests matches, fixes broken or duplicate media
  references, consolidates scattered files into the base media folder as
  relative paths, renames files from a template (surname, given name, year,
  document type and so on), removes stale GEDCOM import notes, and can undo
  the last set of file moves. Each step previews its changes before applying
  them, and **Accept all hints** runs every step in one pass. See
  `featuredocs/ToolComparison.md` for how it compares with the built-in
  Media Manager.
  * An image preview beside each row shows the file the row would use, with
    the region of each person or event attached to it outlined, so a match
    or merge can be checked before it is accepted.
  * MD5 checksums are filled in automatically after each step, as Media
    Verify does. Find missing media uses them to recognise a file that has
    been renamed or moved, and the report lists files whose content has
    changed and offers to update their checksums.
  * Media whose description names someone who is not attached to it (for
    example "Murrow" against "Morrow") are listed, marked as a probable
    spelling variant or a different person, and the description can be
    corrected to the attached person's name. Alternate names count as a
    match.
  * The base media path can be set from Find missing media with a folder
    button. Records whose files already resolve keep pointing at them when
    the path changes, and **Accept all hints** explains what it skipped if
    no base media path is set.

* **Media is entered the way Media Fix would leave it.** The media forms,
  and files dropped on a gallery or the Media view, prevent the problems
  Media Fix repairs. A file from elsewhere is copied into the base media
  folder under its standard name, one already there is renamed (Media Fix's
  **Undo last file moves** reverses it), and the file dialog shows the name
  it will get. A file already in the tree is pointed out so its record can
  be reused, missing files are refused, and a misspelled person's name in
  the title can be corrected. The naming template and the switch for this
  are in Preferences > Family Tree > Media file names, or behind the
  **Naming settings...** button. Needs a base media path for copying and
  renaming.

* **GWizard Citation Fix tool.** A set of review steps for cleaning up
  repositories, sources, citations and citation notes: unpacking source and
  citation text that has several fields run together, consolidating and
  linking repositories, merging near-duplicate sources, tidying citation
  pages, dates and confidence, adding citation quality attributes, and
  linking media to citations. It can also write a citation analysis report,
  and **Accept all hints** runs every step without stopping to review.
  Sources with no repository or no citations are flagged for review by
  linking them to a Quarantine repository, and a repository that becomes a
  duplicate of a gold-standard one (such as "The National Archives and
  Records Administration (NARA)") is merged into it. See
  `featuredocs/README_gwizard_citationfix.md`.

* **Link Citation Media checks the Media Fix rules.** Citation Fix relies on
  Media Fix. Before linking media to citations, it checks that each media
  item passes the Media Fix rules and lists any that do not, so they can be
  fixed in Media Fix first. This replaces the earlier media lock, which
  could never be set, and locking has been removed from both tools.

* **Citations are checked as they are entered.** The citation, source,
  repository and note editors run Citation Fix's rules when **OK** is
  pressed. If something is wrong, such as a web address in Volume/Page, a
  source that mixes title, repository and page, or a record the tree already
  has, a window offers to fix it, use the existing record, or save it as
  typed. Problems a record had before it was opened are not brought up.

* **GWizard File Merge tool.** Compare another genealogy file (GEDCOM,
  Gramps XML or any other supported import format) side by side with the
  open Family Tree and merge it person by person. Likely matches are
  suggested, and each differing field can be taken or left with its own
  arrow button. Names, nickname and call name, events, families, children,
  alternate names, attributes, addresses, notes, web links, media and
  sources can all be compared. **Add as New** copies an unmatched person in
  and links them to relatives already in the tree. Before anything is
  written, notes, media, citations, sources and repositories the merge
  would leave dangling are offered for import, and the whole merge is
  applied as one transaction. Match settings sit at the top of the
  compare window, and for each incoming person it lists only the most
  similar people in the tree, closest first. Media paths in the incoming file are read
  relative to where that file came from and recorded relative to the
  family tree's base media path, and a picture already in the tree under
  another path or name is recognised by its MD5 checksum, so it is not
  added twice. See `featuredocs/README_gwizard_filemerge.md`.

* **GWizard WikiTree Merge tool.** Search WikiTree for a person's profile
  and ancestors and merge the results into the Family Tree through the
  File Merge compare and merge windows. Merged data is given a shared
  WikiTree source and a dated citation, and the person keeps their
  WikiTree ID and profile link. It installs as an addon that depends on
  GWizard File Merge.
  * **Setup.** None: WikiTree needs no API key, account or sign-in. The
    tool identifies itself to WikiTree with a built-in app ID and works as
    soon as the addon is installed.

* **GWizard NARA Merge tool.** Search the U.S. National Archives (NARA)
  Catalog for records about a person, by name, married name, birth and
  death year and city, keywords or NAID, filtered by material type and
  online availability. Each result has a match score against the target
  person. **Merge...** opens the record in the File Merge window, next to
  what the person already has, to choose which citation and images to
  copy. Chosen images can be downloaded into a `NARA/<NAID>/` folder under
  the base media folder, and NARA's machine-read page text is kept as a
  Transcript note on each image. Needs a NARA API key in the
  `NARA_API_KEY` environment variable.
  * **Getting a key.** NARA issues keys free of charge by email. Send your
    name and the email address the key should be tied to to
    `Catalog_API@nara.gov` and ask for a read-only Catalog API v2 key
    (read-only is all this tool needs). Each key is limited to 10,000
    requests a month. Keep the key private: do not commit it to a
    repository, and if it is ever published, email the same address to
    have it replaced.
  * **Setting the key.** Gramps reads `NARA_API_KEY` from its environment
    when it starts, so set the variable and then restart Gramps.
    * Windows: run `setx NARA_API_KEY "your-key"` in a Command Prompt, or
      add it as a user variable under *System Properties > Environment
      Variables*. Programs started afterwards (including Gramps from the
      Start menu) see it. For one session from an MSYS2 or Git Bash shell,
      `export NARA_API_KEY="your-key"` and start Gramps from that shell.
    * Linux: add `export NARA_API_KEY="your-key"` to `~/.profile` (or your
      shell's start-up file) and log in again, or export it in a terminal
      and start Gramps from there.
    * macOS: export it in `~/.zprofile` for Gramps started from a terminal.
      For Gramps started from the Dock or Finder, run
      `launchctl setenv NARA_API_KEY "your-key"` (repeat after each
      restart of the Mac).
  * **Checking the key.** When the tool opens it makes one small catalog
    request to test the key. If the variable is missing it asks you to set
    it and restart Gramps; if NARA rejects the key it says so. The
    Multi-Archive Record Scan skips NARA while no key is set.

* **GWizard FamilySearch Merge tool.** Search the FamilySearch Family
  Tree for a person, by first, middle and last name, gender, birth and
  death year and place, or FamilySearch ID or profile URL, with a check box
  beside each search term to leave it out without clearing it. Results are
  listed best match first, and a profile looked up by its ID, or the one
  the person is already linked to, counts as a 100% match. **Compare /
  Merge...** loads the profile, with spouses, notes and sources, into the
  File Merge compare and merge window. Merged data is cited to a shared
  FamilySearch repository and "FamilySearch Family Tree" source, with one
  dated citation per profile, and the person keeps the FamilySearch ID
  (`_FSFTID` attribute) and a link to the profile; merging the same profile
  again adds nothing twice. It installs as an addon that depends on
  GWizard File Merge and GWizard Media Fix. Full setup details, including
  every environment variable, are in `featuredocs/README_gwizard_familysearch.md`.
  * **Turning it on.** FamilySearch is off in a new install. Choose
    *Edit > Preferences*, open the *Integrations* tab and tick *Enable
    FamilySearch integration*.
  * **Sign-in settings.** By default Gramps signs in through a FamilySearch
    middleware service, which needs its base URL and access code. Enter
    them on the same *Integrations* tab, or set
    `GRAMPS_FS_FOUNDATION_BASE_URL` and `GRAMPS_FS_FOUNDATION_ACCESS_CODE`
    the same way as `NARA_API_KEY` above and restart Gramps. Keep the
    access code private. Without both, Gramps cannot sign in.
  * **Signing in.** After starting Gramps, open a Family Tree and click
    the FamilySearch icon in the lower-left corner of the main window, in
    the status bar. (It only appears once the integration is enabled and a
    Family Tree is open.) Choose **Sign in** and log in to FamilySearch in
    the window or web browser that opens. The icon turns green once you
    are signed in; clicking it again opens the FamilySearch Tools window.
    *Family Trees > FamilySearch Sign in...* (Ctrl+L) does the same. If
    the sign-in settings are missing, clicking the icon opens the
    *Integrations* tab instead.
  * **Checking the setup.** `featuredocs/devnotes/familysearch/env_check.bash`
    lists the FamilySearch settings Gramps will see and reports any that
    are missing, without printing the access code.

* **GWizard DPLA Merge tool.** Search the Digital Public Library of
  America, which gathers items from U.S. libraries, archives and museums,
  by name, years, state, city and item type. Results are scored against
  the person, and a review window shows the item before anything is
  added: its image can be downloaded into the base media folder, and the
  repository, source, citation and events are created or linked. Needs a
  DPLA API key in the `DPLA_API_KEY` environment variable.
  * **Getting a key.** Keys are free. Request one at
    <https://pro.dp.la/developers/api-codex> with your email address; DPLA
    emails the key.
  * **Setting the key.** Set `DPLA_API_KEY` the same way as `NARA_API_KEY`
    above, then restart Gramps. There is no key box in the search window.
    Without a key, searches fail with a message naming the variable, and
    the Multi-Archive scans cannot use DPLA.

* **GWizard Europeana Merge tool.** Search Europeana, which gathers items
  from European archives, libraries and museums, by name, years, country
  and media type. Names are also tried surname first and in other
  languages (Luigi / Louis), results are listed best match first with the
  reason for each score, and the review window downloads the preview
  image and creates or links the repository, source, citation and events.
  The Multi-Archive scans only search Europeana for people with a place in
  Europe. Needs a Europeana API key in the `EUROPEANA_API_KEY` environment
  variable.
  * **Getting a key.** Keys are free from
    <https://pro.europeana.eu/page/get-api>.
  * **Setting the key.** Set `EUROPEANA_API_KEY` the same way as
    `NARA_API_KEY` above, then restart Gramps. There is no key box in the
    search window.

* **GWizard Geni Merge tool.** Search Geni's World Family Tree profiles by
  name, years and place. The review window shows the profile's vital
  events, can download its portrait into the base media folder, and
  creates or links the repository, source, citation and events. Needs a
  Geni access token in the `GENI_API_KEY` environment variable.
  * **Getting a token.** Register an app at
    <https://www.geni.com/platform/developer/apps> and use its access
    token. Searching Geni profiles also needs a Geni Pro subscription on
    the account; without one Geni refuses the search and the tool says so.
  * **Setting the token.** Set `GENI_API_KEY` the same way as
    `NARA_API_KEY` above, then restart Gramps. Access tokens expire: when
    Geni rejects the token, the tool says so; get a new one, set it again
    and restart Gramps.

* **GWizard Internet Archive Merge tool.** Search the Internet Archive's
  genealogy book collections (`allen_county`, `genealogy`, `americana`):
  vital record books, family genealogies and local histories, including
  the words inside the scanned pages. Search by given, middle, married and
  last name, years, keywords and collection. The review window lets you
  choose the event type, download the cover thumbnail or PDF, and creates
  or links the repository, source, citation and media.
  * **Setup.** None: the Internet Archive needs no key or sign-in. If it is
    busy and asks GWizard to slow down, requests pause and carry on.

* **GWizard Library of Congress Merge tool.** Search the Library of
  Congress's Chronicling America collection of digitized U.S. newspaper
  pages for a person by first, middle, last and married name, years,
  state, city and newspaper title. The review window lets you choose the
  event and which page images to download, and attaches the page to the
  person with a citation.
  * **Setup.** None: the Library of Congress needs no key or sign-in. It
    allows about 20 requests a minute, so GWizard spaces its requests out;
    if the site blocks requests anyway, GWizard waits an hour before
    asking again, and the Multi-Archive scans skip it until then.

* **GWizard Wikidata Merge tool.** Search Wikidata for a person by name, or
  look one up by Wikidata ID (such as `Q23`) or entity address, with a match
  score against the target person. The merge window brings in birth, death
  and burial with place coordinates, parents, spouses, children, the
  portrait and grave marker images, and IDs for other sites (WikiTree,
  FamilySearch, Find a Grave, BillionGraves, ...). Merged data is given a
  shared Wikidata source and a dated citation. Wikidata mostly covers
  notable people.
  * **Setup.** None: Wikidata needs no API key, account or sign-in.

* **GWizard Canadiana Merge tool.** Search the Canadiana / Héritage
  microfilm collections, which hold digitized Library and Archives Canada
  records, by name and parish or place. Results show the title, reel ID,
  number of images and a match score. Most results are whole reels rather
  than records of one person, so the search window's score only says
  whether the person's names are in the title (65% at most); check a match
  before merging it. **Merge** opens the record in the File Merge window,
  with its citation, `Canadiana ID` and link to the reel, to choose what to
  copy.
  * **Setup.** None: the search needs no API key, account or sign-in. The
    Multi-Archive scans wait ten seconds between searches, as the site asks.

* **GWizard Open Archives Merge tool.** Search Open Archives
  (openarchieven.nl), which indexes records from Dutch and Belgian
  archives, by given name, surname and partner's surname, in one archive or
  one type of record (such as church baptisms) if you choose. Birth and death
  years are used to score the results, and an event's date counts only for
  the person it happened to, not for a parent or witness on the record.
  **Merge** opens the record in the File Merge window, with its event,
  citation, `Open Archives ID` and link to the record, to choose what to
  copy.
  * **Setup.** None: Open Archives needs no API key, account or sign-in.

* **GWizard Portale Antenati Merge tool.** Add records from Portale
  Antenati, the Italian State Archives' civil registration records, to a
  person. The site can only be searched in a web browser: **Search in
  Browser** opens its name search with the person's surname, given name, year
  and record type filled in. Paste the link of the record you find (it has
  `ark:/12657/` in it) and choose **Add Record**, then **Merge** opens it in
  the File Merge window with its event, citation, `Antenati ARK` and link, to
  choose what to copy. The Multi-Archive scans do not search Antenati, but
  **Open Search...** opens this window, and citations of Antenati records are
  recognised.
  * **Setup.** None: Portale Antenati needs no API key, account or sign-in.

* **GWizard Genealogie Online Merge tool.** Find people in the family trees
  you have published on Genealogie Online (genealogieonline.nl) and merge
  them into the Family Tree. Choose one of your trees, search it by surname
  and given name, and **Merge** opens the best match in the File Merge
  window with its birth, death, citation, `Genealogie Online ID` and link, to
  choose what to copy. The site's API gives access only to your own trees:
  it does not search the ones other people have published. Needs an access
  token in the `GENEALOGIEONLINE_ACCESS_TOKEN` environment variable.
  * **Getting a token.** Genealogie Online gives access to approved
    applications only. Ask Coret Genealogie (<genealogie@coret.org>) to
    approve yours, then follow <https://api.genealogieonline.nl> to sign in
    and get a token. The default `basic` scope is enough. Keep the token and
    the client secret private.
  * **Setting the token.** Set `GENEALOGIEONLINE_ACCESS_TOKEN` the same way
    as `NARA_API_KEY` above, then restart Gramps. Tokens expire after an
    hour: when the site refuses one the tool says so; get a new one, set it
    and restart Gramps. The Multi-Archive scans skip Genealogie Online while
    no token is set.

* **GWizard VA Nationwide Gravesite Locator Merge tool.** Search the U.S.
  Department of Veterans Affairs' burial records: veterans, and the wives,
  husbands and children buried with them, in national, state and military
  cemeteries, and veterans in private ones whose grave has a government
  marker. Search by last name (several at once, such as a maiden and a married
  name), first name, birth and death year (two years either way) and state, or
  by decedent ID. **Merge** opens the record in the File Merge window with its
  birth, death, burial plot and cemetery, citation, `VA Decedent ID` and link,
  to choose what to copy. A family member's record names the veteran, whose
  service is shown in the results but is not given to the family member.
  * **Setup.** None: the VA's open data (data.va.gov) needs no API key, account
    or sign-in. A CSV or JSON copy downloaded from there can be searched
    instead of the site.

* **GWizard USGenWeb Cemetery Inscriptions Merge tool.** Search the cemetery
  transcriptions on a county's USGenWeb site by surname (several at once, such
  as a maiden and a married name) and given name. Fill
  in the state and county, and the tool opens the county's site, follows its
  cemetery links (or its archives or records page to them) and reads the burials from tables, lists and plain text. The
  first search of a county can take a few minutes, as the pages are read one
  at a time; **Stop** keeps what was found, and searching again goes on from
  there. Later searches of the same county are quick until the window is
  closed. **Compare / Merge** opens the selected burial in the File Merge
  window with its birth, death, burial, citation, `USGenWeb ID` and link, to
  choose what to copy. County sites are known for Illinois, Kansas,
  Minnesota, Missouri, Ohio, Pennsylvania and West Virginia; for others, paste
  the address of a cemetery page or list. The Multi-Archive Record Scan
  searches the counties in each person's places.
  * **Setup.** None: USGenWeb needs no API key, account or sign-in.

* **Multi-Archive Record Scan.** Lists every person in the Family Tree
  with a group of columns for each installed GWizard record source
  (WikiTree, NARA, FamilySearch, ...), and searches those sources for
  each person. Its menu entry appears once at least one record-source
  addon is installed. Record sources register themselves, so new archives
  can be added without changing the scan.
  * **Scanning.** A **Scan** button per source and **Scan All** search
    every person in scope, with a progress meter that can be cancelled.
    *People* chooses the scope: everyone, the active person only, or a
    person filter (the list always shows everyone). A source that cannot
    be used, such as NARA without an API key, has its button greyed out
    with the reason in its tooltip, and NARA shows how many of its monthly
    requests have been used.
  * **Match columns.** By default each source counts its likely matches at
    three match levels (given/middle/surname/birth, given/surname/birth,
    and given/surname); a record counts when it scores at least the *Match
    threshold* (70% unless changed), and changing the threshold rescores
    without searching again. A source can show its own columns instead:
    NARA shows a single Match column and sends one query per person. A
    *Linked* column shows the record a person is already linked to (for
    example their WikiTree or FamilySearch ID), which is looked up rather
    than searched, and a *Cited* column shows the records the person
    already cites (NARA NAIDs), which count as already found. Hovering
    over a cell shows its best matches, or why that level cannot be
    compared (no birth year, no middle name, ...).
  * **Check boxes.** *Reuse saved results* (on by default) skips people
    already scanned and unchanged since, so a scan does not spend requests
    again; uncheck it to search everyone again. Results are kept between
    sessions in the Gramps user folder, one file per Family Tree, and can
    be forgotten for one person and source from the right-click menu.
    *Show only people with matches* hides everyone else. *Show:* has one
    check box per record source, all on; unchecking one hides its columns
    and leaves it out of **Scan All**, the match filter, the summary, the
    merge choices and the CSV export, while keeping its saved results.
  * **Acting on a match.** Double-click a source's cell, or use **Open
    Merge...**, to open that source's merge window for the person; the
    right-click menu lists the matches to choose from. **Open Search...**
    opens the source's own search window for the person, and **Export
    CSV...** saves the list with its scores.

* **Multi-Archive Citation Scan.** The Multi-Archive Record Scan seen
  from the citations' side. Every citation in the Family Tree is checked
  for missing or poor data (no page, no date, no image or a missing image
  file, a page that is cut off or just repeats the source, a source title
  that is a web address or file name, a source with no repository or
  author, low confidence, ...), and the problems add up to a *Work* score
  from 0 to 100. Citations are listed worst first with the person they
  are about, the source, page, date, confidence, images and what each
  needs. Its menu entry appears once at least one record-source addon is
  installed, and record sources can add their own citation checks.
  * **Finding better records.** The **Scan** buttons and **Scan All**
    search the installed record sources for the people the worst
    citations are about, and each source's *Confidence* column shows how
    well the best record found fits the citation: the person's match
    score, moved up or down by how well the record's title and years fit
    the citation. A record the citation already cites is shown as
    *cited*. Searches share saved results with the Multi-Archive Record
    Scan, so a person searched in either window costs no second request.
  * **Options.** *Work at least* (20 unless changed) sets which citations
    count, and *Hide the rest* hides the others. *Confidence threshold*
    sets which records are offered. *Citations* chooses all citations or
    the active person's, and *Only with records found* hides citations
    with no record. *New people per scan* (25 unless changed, 0 for no
    limit) caps how many unsearched people one scan click searches, so it
    does not use up a monthly request allowance such as NARA's; people
    with saved results are always included. *Reuse saved results* and the
    per-source *Show:* check boxes work as in the Multi-Archive Record
    Scan.
  * **Acting on a citation.** **Edit Citation...** opens the citation
    editor, **Open Record...** opens a found record in that source's
    merge window or a cited record directly, **Open Search...** opens a
    source's search window for the citation's person, the right-click
    menu offers the same, and **Export CSV...** saves the list.
  * **Archives for one part of the world.** Open Archives is searched only
    when the citation, or a place in its person's life, is Dutch or Belgian,
    and Canadiana only when one is Canadian. Genealogie Online is searched
    only for family tree citations.

* **GWizard tools in a fixed menu order.** Under Tools > Family Tree
  Processing the GWizard tools are listed together, in the order they are
  meant to be used: GWizard File Merge, GWizard Media Fix, GWizard
  Citation Fix, GWizard WikiTree Merge, GWizard NARA Merge, GWizard
  FamilySearch Merge, GWizard Internet Archive Merge, GWizard Library of
  Congress Merge, GWizard DPLA Merge, GWizard Europeana Merge, GWizard Geni
  Merge, GWizard Wikidata Merge, GWizard Canadiana Merge, GWizard Open
  Archives Merge, GWizard Portale Antenati Merge, GWizard Genealogie Online
  Merge, GWizard VA Nationwide Gravesite Locator Merge, GWizard USGenWeb
  Cemetery Inscriptions Merge, Multi-Archive Record Scan, then Multi-Archive
  Citation Scan.

* **Extra columns in the main views.** New columns, which can be turned on
  in Configure View:
  * People: Confidence, Citation Count and Media Count.
  * Families: Number of Children, Event Count, Citation Count, Media Count
    and Confidence.
  * Events: Confidence, Citation Count and Media Count.
  * Sources: Repository.
  * Citations (list and tree): Media Count.

  Citation counts and Confidence include citations on names and events.
  Confidence is the highest level found among them. A new column starts
  hidden, next to the column that precedes it, even when a view's column
  layout was saved before the column existed. The column tab of Configure
  View also has a **Reset to Defaults** button, which restores the default
  columns, order and widths.

* **Platform button order in dialogs.** Glade and managed-window dialogs
  follow the GTK `gtk-alternative-button-order` setting, so buttons such as
  OK and Cancel appear in the order the platform expects. Assistants place
  Back and Next in the expected order too. Rows of buttons outside dialogs
  are left as they were.


Build and packaging
-------------------

* **Windows AIO build fixed.** The NSIS script now reserves its Unicode
  plugin DLLs from `Plugins\amd64-unicode` instead of `Plugins\unicode`.
  Recent NSIS releases stopped installing them to the old path, which caused
  the build to abort. This matches the fix on the upstream `aio-test` branch.

* **Windows upgrades remove old spelling library files.** The installer
  deletes old `.a` files from `lib/enchant-2` when upgrading, which `enchant`
  otherwise warns about at startup. This is a candidate for an upstream
  contribution. File: `aio/grampsaio64.nsi.template`.

* **AIO build README typos fixed.** `aio/README.md`, which explains how to
  build and run Gramps on Windows with MSYS2, had typos in its instructions.
  Its sample VS Code settings set `MSYSTEM` to `URCT64`, a name MSYS2 doesn't
  recognise; it is now `UCRT64`. The mypy step also named the `types-requests`
  package wrongly. This is an upstream file and the fix is a candidate for an
  upstream contribution.

* **Windows installer and programs are branded GoatGramps.** For SignPath
  code signing, the installer and the `.exe` files report GoatGramps as the
  product name and publisher, with a four-part version of
  `6.1.0.<GOATGRAMPS_RELEASE>`, and the About box shows `AIO64-6.1.0+gg.N`.
  The install folder, registry keys and uninstall entry deliberately stay
  the same as Gramps, because the two cannot be installed side by side.
  Files: `aio/grampsaio64.nsi.template`, `aio/setup.py`, `aio/build.sh`.

* **Release number comes from the tag.** The Windows, Mac and Linux
  workflows set `GOATGRAMPS_RELEASE` in `gramps/version.py` from the tag
  before building, so a build of `gg-6.1.0-7` reports itself as
  `6.1.0+gg.7`. The number in the file itself only matters for local builds.
  Files: `.github/workflows/windows-aio.yml`, `build_mac.yml`, `build_deb.yml`.

* **Release candidates.** A tag such as `gg-6.1.0-7-rc1` builds the same
  installers as a release, reporting `6.1.0+gg.7rc1`, and publishes them as a
  GitHub pre-release. The release job stops on any other `gg-` tag spelling.
  Files: the three build workflows, `deploy-releases.yml`,
  `gramps/version.py`, `aio/build.sh`, `aio/grampsaio64.nsi.template`.

* **SignPath code signing policy.** `CODE_SIGNING_POLICY.md`, a GoatGramps
  section at the top of `README.md`, and release notes from
  `deploy-releases.yml` that describe GoatGramps and link to the policy.

* **GoatGramps application icon.** The program, installer and desktop icons
  are a goat in place of the Gramps tree (`aio/`, `images/`, `mac/`).

* **Release checksums and provenance.** Each GitHub release includes a
  `SHA256SUMS.txt` for its installers, checked during the release job, and
  a GitHub build-provenance attestation that can be checked with
  `gh attestation verify`. This is offered in place of code signing.

* **`create_env.bash`** at the repository root sets up a development
  environment.


Tests and continuous integration
--------------------------------

* **Draw report tests.** A new `displayage_test.py` in
  `gramps/plugins/drawreport/test/` covers the age and marriage-span
  formatting. It builds a family tree in an in-memory SQLite database and
  renders both charts to disk, asserting on the resulting SVG.

  The accompanying `test/__init__.py` is required: without it
  `unittest discover` skips the directory entirely and the tests never run.

* **CI test artifacts.** The Gramps CI workflow uploads
  `test/data/tree_report_age_output/` as a `test-generated-data` artifact for
  14 days, so the generated charts can be downloaded and inspected after a
  run. The upload step uses `if: always()`, so the artifact is produced even
  when the suite fails.

* **Line-ending check.** Two Python files that had CRLF line endings are
  converted to LF, and `gitattributes_test.py` checks that files keep the
  line endings `.gitattributes` gives them.


Other fixes
-----------

* **XML export no longer leaks a file handle.** `GrampsXmlWriter.write()` and
  `write_handle()` closed their output file only on the success path, so an
  exception mid-write left the file open. On Windows this prevented the file
  from being deleted. Both now use `try/finally`. This is a latent upstream
  bug and is a candidate for an upstream contribution.

* **Check and Repair keeps media checksums.** Check and Repair no longer
  clears the MD5 checksum of a media item whose file is missing or
  unreadable, so Media Fix and Media Verify can still recognise the file by
  its content after it has been moved or renamed.

* **GEDCOM export skips missing citations.** If a person, family, event or
  other record cites a citation that no longer exists in the Family Tree,
  the GEDCOM export leaves that citation out and carries on, instead of
  stopping with an error. This is a latent upstream bug and is a candidate
  for an upstream contribution.

* **Merging no longer leaves broken links.** If a record lists the same
  citation or note more than once, merging that citation or note into another
  now updates every link. Before, only the first was updated and the others
  pointed at the one that had been deleted. This is a latent upstream bug and
  is a candidate for an upstream contribution.

* **GEDCOM import keeps estimated dates.** Dates written `Est 1844` or
  `Cal 1844`, as Legacy Family Tree does, are now imported as estimated or
  calculated dates. Before, only the capitals `EST` and `CAL` were recognized,
  so an estimate became a plain date and a calculated date became plain text.
  This is a latent upstream bug and is a candidate for an upstream
  contribution.


Tracking conventions
--------------------

* Each feature gets one bullet. Say what the user can now do, not which
  function changed.
* Add the bullet when the feature is merged, not while it is in progress.
* If a feature is reverted from this branch, delete its bullet.
* Commit messages on this branch must still follow the AGENTS.md format,
  because the CommitLog generation scripts parse them.
