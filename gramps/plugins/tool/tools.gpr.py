#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2009 Benny Malengier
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
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#
from gramps.gen.plug._pluginreg import *
from gramps.gen.const import URL_MANUAL_PAGE, GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext
TOOLS_HELP = URL_MANUAL_PAGE + "_-_Navigation#Tools"

"""
GRAMPS registration file
"""

MODULE_VERSION = "6.1"

# ------------------------------------------------------------------------
#
# Fix Capitalization of Family Names
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="chname",
    name=_("Fix Capitalization of Family Names"),
    description=_(
        "Searches the entire database and attempts to "
        "fix capitalization of the names."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="changenames.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="ChangeNames",
    optionclass="ChangeNamesOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Rename Event Types
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="chtype",
    name=_("Rename Event Types"),
    description=_(
        "Allows all the events of a certain name " "to be renamed to a new name."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="changetypes.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="ChangeTypes",
    optionclass="ChangeTypesOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Check and Repair Database
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="check",
    name=_("Check and Repair Database"),
    description=_(
        "Checks the database for integrity problems, fixing the " "problems that it can"
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="check.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBFIX,
    toolclass="Check",
    optionclass="CheckOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Compare Individual Events
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="eventcmp",
    name=_("Compare Individual Events"),
    description=_(
        "Aids in the analysis of data by allowing the "
        "development of custom filters that can be applied "
        "to the database to find similar events"
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="eventcmp.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_ANAL,
    toolclass="EventComparison",
    optionclass="EventComparisonOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Extract Event Descriptions from Event Data
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="evname",
    name=_("Extract Event Description"),
    description=_("Extracts event descriptions from the event data"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="eventnames.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="EventNames",
    optionclass="EventNamesOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Find Possible Duplicate People
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="dupfind",
    name=_("Find Possible Duplicate People"),
    description=_(
        "Searches the entire database, looking for "
        "individual entries that may represent the same person."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="finddupes.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="DuplicatePeopleTool",
    optionclass="DuplicatePeopleToolOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Media Manager
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="mediaman",
    name=_("Media Manager"),
    description=_("Manages batch operations on media files"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="mediamanager.py",
    authors=["Alex Roitman"],
    authors_email=["shura@gramps-project.org"],
    category=TOOL_UTILS,
    toolclass="MediaMan",
    optionclass="MediaManOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Not Related
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="not_related",
    name=_("Not Related"),
    description=_(
        "Find people who are not in any way related to the " "selected person"
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="notrelated.py",
    authors=["Stephane Charette"],
    authors_email=["stephanecharette@gmail.com"],
    category=TOOL_UTILS,
    toolclass="NotRelated",
    optionclass="NotRelatedOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Edit Database Owner Information
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="editowner",
    name=_("Edit Database Owner Information"),
    description=_("Allow editing database owner information."),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="ownereditor.py",
    authors=["Zsolt Foldvari"],
    authors_email=["zfoldvar@users.sourceforge.net"],
    category=TOOL_DBPROC,
    toolclass="OwnerEditor",
    optionclass="OwnerEditorOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Extract Information from Names
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="patchnames",
    name=_("Extract Information from Names"),
    description=_(
        "Extract titles, prefixes and compound surnames from given name or family name."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="patchnames.py",
    authors=["Donald N. Allingham", "Benny Malengier"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="PatchNames",
    optionclass="PatchNamesOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Rebuild Secondary Indices
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="rebuild",
    name=_("Rebuild Secondary Indexes"),
    description=_("Rebuilds secondary indexes"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="rebuild.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBFIX,
    toolclass="Rebuild",
    optionclass="RebuildOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Rebuild Reference Maps
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="rebuild_refmap",
    name=_("Rebuild Reference Maps"),
    description=_("Rebuilds reference maps"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="rebuildrefmap.py",
    authors=["Alex Roitman"],
    authors_email=["shura@gramps-project.org"],
    category=TOOL_DBFIX,
    toolclass="RebuildRefMap",
    optionclass="RebuildRefMapOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Rebuild Gender Statistics
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="rebuild_genstats",
    name=_("Rebuild Gender Statistics"),
    description=_("Rebuilds gender statistics for name gender guessing..."),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="rebuildgenderstat.py",
    authors=["Benny Malengier"],
    authors_email=["benny.malengier@gramps-project.org"],
    category=TOOL_DBFIX,
    toolclass="RebuildGenderStat",
    optionclass="RebuildGenderStatOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Relationship Calculator
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="relcalc",
    name=_("Relationship Calculator"),
    description=_("Calculates the relationship between two people"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="relcalc.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_UTILS,
    toolclass="RelCalc",
    optionclass="RelCalcOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Remove Unused Objects
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="remove_unused",
    name=_("Remove Unused Objects"),
    description=_("Removes unused objects from the database"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="removeunused.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBFIX,
    toolclass="RemoveUnused",
    optionclass="CheckOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Reorder Gramps IDs
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="reorder_ids",
    name=_("Reorder Gramps IDs"),
    description=_("Reorders the Gramps IDs " "according to Gramps' default rules."),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="reorderids.py",
    authors=["Donald N. Allingham"],
    authors_email=["don@gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="ReorderIds",
    optionclass="ReorderIdsOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Sort events
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="sortevents",
    name=_("Sort events"),
    description=_("Sort events"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="sortevents.py",
    authors=["Gary Burton"],
    authors_email=["gary.burton@zen.co.uk"],
    category=TOOL_DBPROC,
    toolclass="SortEvents",
    optionclass="SortEventOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Verify the Data
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="verify",
    name=_("Verify the Data"),
    description=_("Verifies the data against user-defined tests"),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="verify.py",
    authors=["Alex Roitman"],
    authors_email=["shura@gramps-project.org"],
    category=TOOL_UTILS,
    toolclass="Verify",
    optionclass="VerifyOptions",
    tool_modes=[TOOL_MODE_GUI, TOOL_MODE_CLI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Merge citations
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="mergecitations",
    name=_("Merge Citations"),
    description=_(
        "Searches the entire database, looking for "
        "citations that have the same Volume/Page, Date and Confidence."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="mergecitations.py",
    authors=["Tim G L Lyons"],
    authors_email=["gramps-project.org"],
    category=TOOL_DBPROC,
    toolclass="MergeCitations",
    optionclass="MergeCitationsOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# GWizard Media Fix
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardmediafix",
    name=_("GWizard Media Fix"),
    description=_(
        "Find missing media files, consolidate media locations, and apply filename standards."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="gwizardmediafix.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardMediaFix",
    optionclass="GWizardMediaFixOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardMediaFix_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard File Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardmerge",
    name=_("GWizard File Merge"),
    description=_(
        "GWizard File Merge with match settings at the top, every incoming "
        "person on the left, and only the similar people in the Family Tree "
        "on the right, closest first."
    ),
    version="1.0.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    audience=EVERYONE,
    fname="gwizardmerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardFileMerge",
    optionclass="GWizardFileMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardFileMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Citation Fix
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardcitationfix",
    name=_("GWizard Citation Fix"),
    description=_(
        "Wizard-style cleanup of repositories, sources, citations and notes "
        "in the open Family Tree."
    ),
    version="1.0.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="gwizardcitationfix.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardCitationFix",
    optionclass="GWizardCitationFixOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardCitationFix_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard WikiTree Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardwikitree",
    name=_("GWizard WikiTree Merge"),
    description=_(
        "Family Tree Processing Tool to search WikiTree profiles and ancestors "
        "and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardwikitreemerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardWikiTreeMerge",
    optionclass="GWizardWikiTreeMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardWikiTreeMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard WikiTree record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardwikitreesource",
    name=_("GWizard WikiTree record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search WikiTree."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardwikitreesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard NARA Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardnara",
    name=_("GWizard NARA Merge"),
    description=_(
        "Family Tree Processing Tool to search the National Archives (NARA) "
        "catalog and compare/merge archival data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardnara.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardNaraMerge",
    optionclass="GWizardNaraMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardNaraMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard NARA record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardnarasource",
    name=_("GWizard NARA record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search the NARA catalog."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardnarasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard FamilySearch Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardfsmerge",
    name=_("GWizard FamilySearch Merge"),
    description=_(
        "Family Tree Processing Tool to search FamilySearch profiles and relatives "
        "and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardfsmerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardFamilySearchMerge",
    optionclass="GWizardFamilySearchMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardFamilySearchMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard FamilySearch record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardfssource",
    name=_("GWizard FamilySearch record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search FamilySearch."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardfssource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard DPLA Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizarddpla",
    name=_("GWizard DPLA Merge"),
    description=_(
        "Family Tree Processing Tool to search the Digital Public Library "
        "of America (DPLA) and compare/merge archival data side-by-side with "
        "the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizarddpla.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardDplaMerge",
    optionclass="GWizardDplaMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardDplaMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard DPLA record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizarddplasource",
    name=_("GWizard DPLA record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search DPLA."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizarddplasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Europeana Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardeuropeana",
    name=_("GWizard Europeana Merge"),
    description=_(
        "Family Tree Processing Tool to search Europeana cultural heritage "
        "records and compare/merge archival data side-by-side with "
        "the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardeuropeana.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardEuropeanaMerge",
    optionclass="GWizardEuropeanaMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardEuropeanaMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Europeana record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardeuropeanasource",
    name=_("GWizard Europeana record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search Europeana."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardeuropeanasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Geni Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardgeni",
    name=_("GWizard Geni Merge"),
    description=_(
        "Family Tree Processing Tool to search the Geni World Family Tree "
        "and compare/merge collaborative profile data side-by-side with the "
        "open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardgeni.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardGeniMerge",
    optionclass="GWizardGeniMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardGeniMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Geni record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardgenisource",
    name=_("GWizard Geni record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search Geni."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardgenisource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Internet Archive Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardia",
    name=_("GWizard Internet Archive Merge"),
    description=_(
        "Family Tree Processing Tool to search Internet Archive genealogy "
        "books, records, and manuscripts and compare/merge archival data "
        "side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardia.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardInternetArchiveMerge",
    optionclass="GWizardInternetArchiveMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardInternetArchiveMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Internet Archive record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardiasource",
    name=_("GWizard Internet Archive record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search Internet Archive."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardiasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Library of Congress Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardloc",
    name=_("GWizard Library of Congress Merge"),
    description=_(
        "Family Tree Processing Tool to search the Library of Congress "
        "Chronicling America historic newspapers and compare/merge archival "
        "data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardloc.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardLibraryOfCongressMerge",
    optionclass="GWizardLibraryOfCongressMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardLibraryOfCongressMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Library of Congress record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardlocsource",
    name=_("GWizard Library of Congress record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search Library of Congress Chronicling America."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardlocsource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Wikidata Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardwikidata",
    name=_("GWizard Wikidata Merge"),
    description=_(
        "Family Tree Processing Tool to search Wikidata entities and ancestors "
        "and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardwikidatamerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardWikidataMerge",
    optionclass="GWizardWikidataMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardWikidataMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Wikidata record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardwikidatasource",
    name=_("GWizard Wikidata record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search Wikidata."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardwikidatasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard US Census source (1940 and 1950, for the Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardnaracensusrecordsource",
    name=_("GWizard US Census record source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan fetch 1940 and 1950 US census pages."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardnaracensussource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

register(
    GENERAL,
    id="gwizardnaracensuscitesource",
    name=_("GWizard US Census citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan fetch 1940 and 1950 US census pages."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardnaracensussource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Canadiana Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardcanadiana",
    name=_("GWizard Canadiana Merge"),
    description=_(
        "Family Tree Processing Tool to search Canadiana and Héritage records "
        "and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardcanadiana.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardCanadianaMerge",
    optionclass="GWizardCanadianaMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardCanadianaMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Canadiana record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardcanadianasource",
    name=_("GWizard Canadiana record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search Canadiana."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardcanadianasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Portale Antenati Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardantenati",
    name=_("GWizard Portale Antenati Merge"),
    description=_(
        "Family Tree Processing Tool to search Portale Antenati Italian vital "
        "records and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardantenatimerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardAntenatiMerge",
    optionclass="GWizardAntenatiMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardPortaleAntenatiMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Portale Antenati record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardantenatisource",
    name=_("GWizard Portale Antenati record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search Portale Antenati."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardantenatisource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Genealogie Online Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardgenealogieonline",
    name=_("GWizard Genealogie Online Merge"),
    description=_(
        "Family Tree Processing Tool to sync and merge Genealogie Online "
        "user publications and compare data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardgenealogieonlinemerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardGenealogieOnlineMerge",
    optionclass="GWizardGenealogieOnlineMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardGenealogieOnlineMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Genealogie Online record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardgenealogieonlinesource",
    name=_("GWizard Genealogie Online record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search Genealogie Online."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardgenealogieonlinesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Open Archives Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardopenarchives",
    name=_("GWizard Open Archives Merge"),
    description=_(
        "Family Tree Processing Tool to search Open Archives "
        "and compare/merge data side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardopenarchivesmerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardOpenArchivesMerge",
    optionclass="GWizardOpenArchivesMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardOpenArchivesMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Open Archives record source (for the GWizard Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardopenarchivessource",
    name=_("GWizard Open Archives record source"),
    description=_("Lets the GWizard Multi-Archive Record Scan search Open Archives."),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardopenarchivessource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard VA Nationwide Gravesite Locator Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardvaopendata",
    name=_("GWizard VA Nationwide Gravesite Locator Merge"),
    description=_(
        "Family Tree Processing Tool to search VA Nationwide Gravesite Locator "
        "and compare/merge federal veteran burial records side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardvaopendatamerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardVAOpenDataMerge",
    optionclass="GWizardVAOpenDataMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardVAOpenDataMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard VA Nationwide Gravesite Locator record source (for Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardvaopendatasource",
    name=_("GWizard VA Nationwide Gravesite Locator record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search VA Nationwide Gravesite Locator records."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardvaopendatasource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard USGenWeb Cemetery Inscriptions Merge
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardusgenweb",
    name=_("GWizard USGenWeb Cemetery Inscriptions Merge"),
    description=_(
        "Family Tree Processing Tool to search county-level USGenWeb cemetery transcriptions "
        "and compare/merge burial records side-by-side with the open Family Tree."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizardusgenwebmerge.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardUSGenWebMerge",
    optionclass="GWizardUSGenWebMergeOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardUSGenWebMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard USGenWeb record source (for Record Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardusgenwebsource",
    name=_("GWizard USGenWeb record source"),
    description=_(
        "Lets the GWizard Multi-Archive Record Scan search USGenWeb cemetery records."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardusgenwebsource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardRecordSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Multi-Archive Record Scan
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardrecordscan",
    name=_("Multi-Archive Record Scan"),
    description=_(
        "Check every person in the Family Tree against the installed GWizard "
        "record sources (WikiTree, NARA, ...), count the likely matches at "
        "three match levels, and open a merge window for a match."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizard_filemerge_scan.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardRecordScan",
    optionclass="GWizardRecordScanOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardFileMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard Multi-Archive Citation Scan (code in gwizard_filemerge; the record-
# source branches register the menu entry, like the Multi-Archive Record Scan)
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="gwizardcitescan",
    name=_("Multi-Archive Citation Scan"),
    description=_(
        "List every citation in the Family Tree from the most work needed "
        "to the least (missing page, date, image, repository, ...), with "
        "the person it is about and the confidence of records the installed "
        "GWizard record sources (NARA, WikiTree, ...) found that could "
        "improve it."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    audience=EXPERT,
    fname="gwizard_filemerge_citescan.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category=TOOL_DBPROC,
    toolclass="GWizardCitationScan",
    optionclass="GWizardCitationScanOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url="https://gramps-project.org/wiki/index.php/Addon:GWizardFileMerge_Tool",
)

# ------------------------------------------------------------------------
#
# GWizard WikiTree citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardwikitreecitesource",
    name=_("GWizard WikiTree citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "WikiTree profiles and open a cited profile."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardwikitreecitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard NARA citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardnaracitesource",
    name=_("GWizard NARA citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read NARA citations "
        "(NAIDs) and judge NARA records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardnaracitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard FamilySearch citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardfscitesource",
    name=_("GWizard FamilySearch citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "FamilySearch Family Tree persons and historical records, and open "
        "a cited person."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardfscitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard DPLA citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizarddplacitesource",
    name=_("GWizard DPLA citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read DPLA "
        "citations (IDs/URLs) and judge historical records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizarddplacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Europeana citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardeuropeanacitesource",
    name=_("GWizard Europeana citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read Europeana "
        "citations (IDs/URLs) and judge historical records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardeuropeanacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Geni citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardgenicitesource",
    name=_("GWizard Geni citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read Geni "
        "citations (IDs/URLs) and judge profile records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardgenicitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Internet Archive citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardiacitesource",
    name=_("GWizard Internet Archive citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read Internet Archive "
        "citations (identifiers/URLs) and judge historical records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardiacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Library of Congress citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardloccitesource",
    name=_("GWizard Library of Congress citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read Library of Congress "
        "citations (LCCNs/URLs) and judge newspaper records for a citation."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardloccitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Wikidata citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardwikidatacitesource",
    name=_("GWizard Wikidata citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "Wikidata entities and open a cited entity."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardwikidatacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Canadiana citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardcanadianacitesource",
    name=_("GWizard Canadiana citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "Canadiana records and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardcanadianacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Portale Antenati citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardantenaticitesource",
    name=_("GWizard Portale Antenati citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "Portale Antenati records and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardantenaticitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Genealogie Online citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardgenealogieonlinecitesource",
    name=_("GWizard Genealogie Online citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "Genealogie Online publications and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardgenealogieonlinecitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard Open Archives citation source (for the GWizard Multi-Archive Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardopenarchivescitesource",
    name=_("GWizard Open Archives citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "Open Archives records and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardopenarchivescitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard VA Nationwide Gravesite Locator citation source (for Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardvaopendatacitesource",
    name=_("GWizard VA Nationwide Gravesite Locator citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "VA Nationwide Gravesite Locator records and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardvaopendatacitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# GWizard USGenWeb citation source (for Citation Scan)
#
# ------------------------------------------------------------------------

register(
    GENERAL,
    id="gwizardusgenwebcitesource",
    name=_("GWizard USGenWeb citation source"),
    description=_(
        "Lets the GWizard Multi-Archive Citation Scan read citations of "
        "USGenWeb records and open a cited record."
    ),
    version="0.0.1",
    gramps_target_version=MODULE_VERSION,
    status=EXPERIMENTAL,
    fname="gwizardusgenwebcitesource.py",
    authors=["Kevin White"],
    authors_email=["gocaveman@gmail.com"],
    category="GWizardCitationSource",
    load_on_reg=True,
)

# ------------------------------------------------------------------------
#
# Find database Loop
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="loop",
    name=_("Find database loop"),
    description=_("Searches the entire database, looking for " "a possible loop."),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="findloop.py",
    authors=["Serge Noiraud"],
    authors_email=["serge.noiraud@free.fr"],
    category=TOOL_UTILS,
    toolclass="FindLoop",
    optionclass="FindLoopOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)

# ------------------------------------------------------------------------
#
# Remove leading and trailing spaces for places name
# Remove leading and trailing spaces for surname and first names
#
# ------------------------------------------------------------------------

register(
    TOOL,
    id="removespaces",
    name=_("Clean input data"),
    description=_(
        "Searches the entire database, looking for "
        "trailing or leading spaces for places and people."
        " Search comma in coordinates fields in places."
    ),
    version="1.0",
    gramps_target_version=MODULE_VERSION,
    status=STABLE,
    fname="removespaces.py",
    authors=["Serge Noiraud"],
    authors_email=["serge.noiraud@free.fr"],
    category=TOOL_UTILS,
    toolclass="RemoveSpaces",
    optionclass="RemoveSpacesOptions",
    tool_modes=[TOOL_MODE_GUI],
    help_url=TOOLS_HELP,
)
