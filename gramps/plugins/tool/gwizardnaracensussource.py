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

"""
The 1940 and 1950 US census as a source for the GWizard Multi-Archive
Citation Scan (see gramps/gen/gwizard/gwizardnaracensus.py).

A citation that gives the state, the enumeration district and the page of
one of these censuses names its page, so there is nobody to search for: the
scan fetches the images of the district and works out which one it is. The
images come from the National Archives' open data, not its catalog, so no
API key is needed and no catalog queries are used.

Registered as a GENERAL plugin twice: in category "GWizardRecordSource" and
in category "GWizardCitationSource".
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
import shutil
import sys
import time
from typing import Any

# As a standalone addon the sibling modules live in the addon directory and
# the shared GWizard modules in the GWizard File Merge addon; Gramps removes
# the addon directory from sys.path after import.
_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
for _name in ("GWizardFileMerge", ""):
    _path = os.path.join(os.path.dirname(_ADDON_DIR), _name) if _name else _ADDON_DIR
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.gwizard.gwizard_base import RecordCandidate, RecordQuery
from gramps.gen.gwizard.gwizard_filemerge_citationscan import (
    PART_RECORD,
    RECORD_NO_MEDIA,
    CitationItem,
    CitationSource,
    Issue,
    make_issue,
)
from gramps.gen.gwizard.gwizard_filemerge_citeids import ROUTE_NO, ROUTE_YES
from gramps.gen.gwizard.gwizard_filemerge_recordscan import RecordSource, SourceMatch
from gramps.gen.gwizard.gwizardnaracensus import (
    CensusClient,
    CensusImages,
    CensusPage,
    read_census_page,
)
from gramps.gen.lib import Citation
from gramps.gen.types import MediaHandle

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

SOURCE_ID = "nara_census"
SOURCE_TITLE = _("US Census (NARA)")


# ------------------------------------------------------------
#
# CensusRecordSource
#
# ------------------------------------------------------------
class CensusRecordSource(RecordSource):
    """The National Archives' census images, which cannot be searched by name."""

    source_id = SOURCE_ID
    title = SOURCE_TITLE
    min_interval = 0.5
    citations_only = True

    def wants_search(self, query: RecordQuery) -> bool:
        """Never: the images are not indexed by name."""
        return False

    def search(self, query: RecordQuery) -> list[SourceMatch]:
        """Return nothing: the images are not indexed by name."""
        return []


# ------------------------------------------------------------
#
# CensusCitationSource
#
# ------------------------------------------------------------
class CensusCitationSource(CitationSource):
    """Finds the census page a citation names."""

    source_id = SOURCE_ID

    def __init__(self, client: CensusClient | None = None) -> None:
        """Read the images with ``client`` (one is made by default)."""
        self.client = client or CensusClient()

    def record_keys(self, db: Any, citation: Citation) -> list[str]:
        """Return the key of the census page the citation names, if any."""
        handle = citation.get_reference_handle()
        source = (
            db.get_source_from_handle(handle)
            if handle and db.has_source_handle(handle)
            else None
        )
        title = str(source.get_title() or "") if source is not None else ""
        page = read_census_page(title, str(citation.get_page() or ""))
        return [page.key] if page is not None else []

    def extra_issues(self, db: Any, citation: Citation, keys: list[str]) -> list[Issue]:
        """A census citation with no image: the archives have the page."""
        if keys and not citation.get_media_list():
            return [
                make_issue(
                    RECORD_NO_MEDIA,
                    PART_RECORD,
                    _(
                        "No image is attached; the National Archives have this "
                        "census page to download."
                    ),
                )
            ]
        return []

    def relevance(self, item: CitationItem, match: SourceMatch) -> float:
        """The page a citation names fits it completely."""
        return 1.0

    def route(self, item: CitationItem) -> str | None:
        """Only a citation that names a census page is worth asking about."""
        return ROUTE_YES if item.record_keys.get(SOURCE_ID) else ROUTE_NO

    def fetch_record(self, source: RecordSource, key: str) -> SourceMatch | None:
        """
        Return the census page with this key, its likely image first, or
        None when the archives have no such district.
        """
        page = CensusPage.from_key(key)
        images = self.client.find(page) if page is not None else None
        if page is None or images is None:
            return None
        url = images.urls[images.index]
        label = _("%(page)s [image %(number)d of %(count)d]") % {
            "page": page.title(),
            "number": images.index + 1,
            "count": len(images.urls),
        }
        return SourceMatch(
            key=key,
            label=label,
            candidate=RecordCandidate(),
            url=url,
            data={"image": True, "image_url": url, "download": "file"},
        )

    def open_for_citation(
        self,
        dbstate: Any,
        uistate: Any,
        item: CitationItem,
        key: str,
        parent: Any = None,
    ) -> bool:
        """
        Show the images of the page's district, opened at the likely one,
        and attach the one the user chooses to the citation.
        """
        from gramps.gui.dialog import ErrorDialog
        from gramps.gui.gwizard.gwizard_filemerge_imagepreview import (
            PREVIEW_CACHE,
            ImagePreviewDialog,
            PreviewImage,
        )

        page = CensusPage.from_key(key)
        images = self.client.find(page) if page is not None else None
        if page is None or images is None:
            ErrorDialog(
                SOURCE_TITLE,
                _("The National Archives have no images filed under %s.")
                % (page.title() if page is not None else key),
                parent=parent,
            )
            return False
        dialog = ImagePreviewDialog(
            [
                PreviewImage(url, url.rsplit("/", 1)[-1], size)
                for url, size in zip(images.urls, images.sizes)
            ],
            title=_(
                "%s\nThe images have no page numbers, so this one is worked out "
                "from its place in the district. Check it, and look at the "
                "images around it if it is another page."
            )
            % page.title(),
            parent=parent,
            uistate=uistate,
            choose_label=_("_Attach This Image"),
            choose_tooltip=_("Attach the image shown to the citation."),
        )
        dialog.show_index(images.index, delay=0)
        chosen = dialog.run_preview()
        path = PREVIEW_CACHE.get(images.urls[chosen]) if chosen is not None else ""
        if chosen is None or not path:
            return False
        attach_page(dbstate.db, item, images, chosen, path)
        return True


def missing_image(item: CitationItem, year: str) -> MediaHandle | None:
    """
    Return the citation's image to fill in: the one with a missing file
    that is of this census, or its only one. None means add a new image.
    """
    of_year = [
        media
        for media in item.missing_media
        if year in "%s %s" % (media.description, os.path.basename(media.path))
    ]
    wanted = of_year or item.missing_media
    return wanted[0].handle if len(wanted) == 1 else None


def attach_page(
    db: Any, item: CitationItem, images: CensusImages, chosen: int, path: str
) -> MediaHandle:
    """Attach the chosen image, already downloaded to ``path``, to a citation."""
    from gramps.gen.gwizard.gwizard_filemerge_imagefetch import (
        StagedImage,
        attach_image,
        staged_id,
        staging_dir,
    )

    url = images.urls[chosen]
    key = images.page.key
    staged = StagedImage(
        staged_id=staged_id(SOURCE_ID, item.handle, key, url),
        citation=item.handle,
        source_id=SOURCE_ID,
        source_title=SOURCE_TITLE,
        record_key=key,
        label=images.page.title(),
        url=url,
        image_url=url,
        confidence=100.0,
        retrieved_at=time.time(),
        person=item.person_handle,
    )
    # The preview's own copy goes when Gramps closes.
    folder = staging_dir(db)
    os.makedirs(folder, exist_ok=True)
    staged.path = os.path.join(folder, staged.staged_id + os.path.splitext(path)[1])
    shutil.copyfile(path, staged.path)
    return attach_image(db, staged, missing_image(item, images.page.year))


def load_on_reg(dbstate: Any, uistate: Any, plugin: Any) -> list[Any]:
    """Return the record source or the citation source, as registered."""
    if getattr(plugin, "category", "") == "GWizardCitationSource":
        return [CensusCitationSource()]
    return [CensusRecordSource()]
