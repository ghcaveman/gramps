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
Checks the media forms make before a media object is saved.

Used by the media editor, the media reference editor, the "Select a media
object" dialog, and files dropped on a gallery or on the Media view, so every
way to enter a media object by hand follows the same rules. The rules
themselves are in ``gramps/gen/gwizard/gwizard_mediafix_entry.py``.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import logging
import os
from html import escape
from typing import Any
from urllib.parse import urlparse
from urllib.request import url2pathname

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale, REMOTE_MIME
from gramps.gen.db import DbTxn
from gramps.gen.gwizard.gwizard_mediafix_entry import (
    KEEP_NO_ID,
    KEEP_NO_OWNER,
    STORE_KEY,
    can_store,
    clean_media_path,
    find_existing_media,
    in_media_folder,
    is_remote,
    recorded_path,
    rename_target,
    spelling_fix,
    standard_name,
    standard_name_why,
    store_file,
    store_target,
)
from gramps.gen.lib import Media
from gramps.gen.mime import get_type, is_valid_type
from gramps.gen.types import MediaHandle
from gramps.gen.utils.file import create_checksum, media_path, media_path_full
from ..dialog import ErrorDialog, QuestionDialog2, QuestionDialog3, WarningDialog

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)


def owner_objects(uistate: Any, track: list[int]) -> list[Any]:
    """
    Return the objects being edited in a window and its parents, innermost
    first, without media objects: adding a picture to an event opened from a
    person gives ``[event, person]``.

    :param track: The window's track (see GrampsWindowManager).
    """
    owners: list[Any] = []
    try:
        item = uistate.gwm.window_tree
        for index in track:
            item = item[index]
            # The first leaf of a branch is the window its others belong to.
            window = item
            while isinstance(window, list):
                window = window[0]
            obj = getattr(window, "obj", None) or getattr(window, "source", None)
            if (
                hasattr(obj, "get_gramps_id")
                and not isinstance(obj, Media)
                and not any(obj is known for known in owners)
            ):
                owners.insert(0, obj)
    except (AttributeError, IndexError, TypeError):
        LOG.debug("Could not find the owner of a media object", exc_info=True)
    return owners


def _owners_of(db: Any, uistate: Any, track: list[int], media: Any) -> list[Any]:
    """Return the owners from the open windows, else a record's only user."""
    owners = owner_objects(uistate, track)
    if owners or not media.get_handle():
        return owners
    links = list(db.find_backlink_handles(media.get_handle()))
    if len(links) != 1:
        return []
    cname, handle = links[0]
    return [getattr(db, "get_%s_from_handle" % cname.lower())(handle)]


def _path_error(path: str, full_path: str) -> tuple[str, str] | None:
    """Return the title and text of the error for an unusable path, or None."""
    if path in ("", "."):  # Gramps stores an empty path as "."
        return (
            _("No media file chosen"),
            _("Choose the file this media object is for, or cancel."),
        )
    if os.path.isdir(full_path):
        return (
            _("The media path is a folder"),
            _("'%s' is a folder. Choose a file in it.") % path,
        )
    if not os.path.isfile(full_path):
        return (
            _("There is no media matching the current path value!"),
            _(
                "You have attempted to use the path with "
                "value '%(path)s'. This path does not exist!"
                " Please enter a different path"
            )
            % {"path": path},
        )
    if not os.access(full_path, os.R_OK):
        return (
            _("The media file cannot be read"),
            _("You do not have permission to read '%s'.") % path,
        )
    return None


def _ask_duplicate(media: Any, existing: Any, parent: Any) -> int:
    """
    Ask what to do with a file that another record already holds.

    :returns: 1 to use that record, 0 to save this one, -1 to go back.
    """
    text = escape(
        _(
            "[%(id)s] %(title)s\n%(path)s\n\n"
            "Two records for one file have to be kept up to date separately."
        )
        % {
            "id": existing.get_gramps_id(),
            "title": existing.get_description(),
            "path": existing.get_path(),
        }
    )
    title = _("This file is already in the family tree")
    if media.get_handle():
        save = QuestionDialog2(
            title, text, _("_Save anyway"), _("_Go back"), parent=parent
        ).run()
        return 0 if save else -1
    text += "\n\n" + escape(
        _(
            "If you use the existing record, what you entered for the new "
            "media object itself (title, date, notes, ...) is not kept."
        )
    )
    return int(
        QuestionDialog3(
            title, text, _("_Use existing"), _("_Add anyway"), parent=parent
        ).run()
    )


def _store(db: Any, media: Any, owners: list[Any], full_path: str) -> str:
    """Copy a file from elsewhere into the media folder if that is wanted."""
    if not config.get(STORE_KEY) or not can_store(db) or in_media_folder(db, full_path):
        return full_path
    return store_file(db, full_path, standard_name(db, media, owners, full_path))


def _can_rename(db: Any, full_path: str) -> bool:
    """Return True for a file in the media folder, if standard names are on."""
    return bool(
        config.get(STORE_KEY) and can_store(db) and in_media_folder(db, full_path)
    )


def _rename(db: Any, media: Any, owners: list[Any], move_log: Any, trans: DbTxn) -> str:
    """
    Give a saved record's file its standard name, in the folder it is in.

    The rename is written to Media Fix's move log before it is used, so "Undo
    last file moves" can always reverse it. A file another record uses too
    keeps its name.

    :returns: Why the file could not be renamed, or "".
    """
    # Media Fix's windows are loaded with this, so not before it is needed.
    from gramps.plugins.tool.gwizard_mediafix_common import relocate_file

    old_path = media.get_path()
    old_full = media_path_full(db, old_path)
    if find_existing_media(db, old_full, skip=media.get_handle()):
        return ""
    new_full = rename_target(old_full, standard_name(db, media, owners, old_full))
    if new_full == old_full:
        return ""
    done, problem = relocate_file(old_full, new_full)
    if not done:
        return problem
    media.set_path(recorded_path(db, new_full, not os.path.isabs(old_path)))
    move_log.record("move", media, old_path, media.get_path(), old_full, new_full)
    problem = move_log.write()
    if problem and relocate_file(new_full, old_full)[0]:
        move_log.rows.clear()
        media.set_path(old_path)
        return problem
    db.commit_media(media, trans)
    return problem


def save_media(
    db: Any,
    uistate: Any,
    track: list[int],
    media: Any,
    title: str,
    rename: bool,
) -> str:
    """
    Add or update a media record, and rename its file if that is wanted.

    Both happen in one transaction. If it fails, the file gets its old name
    back, to match the database.

    :param title: The transaction's name in the Undo History.
    :param rename: From :func:`check_entry`.
    :returns: Why the file could not be renamed, or "". The record is saved
        either way.
    """
    # See _rename about importing here.
    from gramps.plugins.tool.gwizard_mediafix_common import MoveLog

    owners = _owners_of(db, uistate, track, media) if rename else []
    move_log = MoveLog(media_path(db), "Entry")
    problem = ""
    try:
        with DbTxn(title, db) as trans:
            if media.get_handle():
                db.commit_media(media, trans)
            else:
                db.add_media(media, trans)
            if rename:
                problem = _rename(db, media, owners, move_log, trans)
    except Exception:
        for message in move_log.roll_back():
            LOG.error("Could not undo the rename: %s", message)
        raise
    return problem


def name_preview(
    db: Any,
    uistate: Any,
    track: list[int],
    media: Any,
    full_path: str,
    title: str,
    store: bool,
) -> str:
    """
    Say what name a chosen file will have once its media object is saved,
    and why, when that is the name it has. Nothing is changed.

    :param media: The media object being edited.
    :param title: The title in the form.
    :param store: Whether the file is to be kept in the media folder.
    """
    if not can_store(db):
        return ""
    if not store:
        return _("The file is used where it is, with the name it has.")
    inside = in_media_folder(db, full_path)
    handle = media.get_handle()
    if handle and os.path.normcase(
        os.path.normpath(media_path_full(db, media.get_path()))
    ) == os.path.normcase(os.path.normpath(full_path)):
        return _("The file keeps its name: it is this media object's file already.")
    if inside and find_existing_media(db, full_path, skip=handle or None):
        return _("The file keeps its name: another media object uses it.")

    sample = Media()
    sample.set_description(title or os.path.splitext(os.path.basename(full_path))[0])
    sample.set_date_object(media.get_date_object())
    sample.set_gramps_id(media.get_gramps_id())
    # Looking up the next free ID uses it up; a preview must not.
    next_id = getattr(db, "omap_index", None)
    name, why = standard_name_why(
        db, sample, _owners_of(db, uistate, track, media), full_path
    )
    if next_id is not None:
        db.omap_index = next_id
    if inside:
        target = rename_target(full_path, name)
    else:
        target = store_target(db, full_path, name)
    name = os.path.basename(target)
    if not why:
        return _("Will be saved as: %s") % name
    reasons = {
        KEEP_NO_OWNER: _("it is not being added to a person, event or other record"),
        KEEP_NO_ID: _("the record it is added to has no ID until it is saved"),
    }
    return _("Will be saved as: %(name)s (its own name, because %(reason)s)") % {
        "name": name,
        "reason": reasons.get(why, _("it is not clear whose it is")),
    }


def warn_not_renamed(problem: str, parent: Any) -> None:
    """Tell the user that a file kept its name, if it did."""
    if problem:
        WarningDialog(
            _("The media file was not renamed"),
            _("The media object is saved with the file's present name.\n\n%s")
            % problem,
            parent=parent,
        )


def check_entry(
    db: Any, uistate: Any, track: list[int], media: Any, path: str, parent: Any
) -> tuple[Any, bool]:
    """
    Check a media object about to be saved, and set its path, type and
    checksum.

    A saved record whose path was not changed is left as it is, so a record
    whose file is missing can still be edited.

    :param path: The path in the form.
    :param parent: The form's window, for questions.
    :returns: The record to use (``media``, or the existing one the user
        chose instead; None to go back to the form), and whether
        :func:`save_media` should rename its file.
    """
    path = clean_media_path(path)
    handle = media.get_handle()
    if handle:
        stored = db.get_media_from_handle(handle)
        if path == stored.get_path():
            if media.get_path() != path:  # another file was chosen, then undone
                media.set_path(path)
                media.set_mime_type(stored.get_mime_type())
                media.set_checksum(stored.get_checksum())
            return media, False

    remote = is_remote(path)
    full_path = path if remote else media_path_full(db, path)
    error = None if remote else _path_error(path, full_path)
    if error:
        ErrorDialog(*error, parent=parent)
        return None, False

    uistate.set_busy_cursor(True)
    try:
        checksum = "" if remote else create_checksum(full_path)
        found = find_existing_media(db, full_path, checksum, handle or None)
    finally:
        uistate.set_busy_cursor(False)
    if found:
        existing = db.get_media_from_handle(found)
        answer = _ask_duplicate(media, existing, parent)
        if answer != 0:
            return (existing if answer == 1 else None), False

    if remote:
        media.set_path(path)
        media.set_mime_type(REMOTE_MIME)
        media.set_checksum("")
        return media, False

    owners = _owners_of(db, uistate, track, media)
    fixed = spelling_fix(db, owners, media.get_description())
    if (
        fixed
        and QuestionDialog2(
            _("Correct the name in the title?"),
            escape(
                _(
                    "The title does not spell the name as the person it is added "
                    "to:\n\n%(old)s\n%(new)s\n\nIf both spellings are right, keep "
                    "this one and add it to the person as an alternate name."
                )
                % {"old": media.get_description(), "new": fixed}
            ),
            _("_Correct"),
            _("_Keep"),
            parent=parent,
        ).run()
    ):
        media.set_description(fixed)

    chosen = full_path
    uistate.set_busy_cursor(True)
    try:
        full_path = _store(db, media, owners, full_path)
    except OSError as err:
        uistate.set_busy_cursor(False)
        ErrorDialog(
            _("The file could not be copied to the media folder"),
            str(err),
            parent=parent,
        )
        return None, False
    uistate.set_busy_cursor(False)
    relative = full_path != chosen or config.get("behavior.addmedia-relative-path")
    media.set_path(recorded_path(db, full_path, relative))
    media.set_mime_type(get_type(full_path))
    media.set_checksum(checksum)
    # A copy made just now already has its standard name.
    return media, full_path == chosen and _can_rename(db, full_path)


def add_dropped_files(
    db: Any, uistate: Any, track: list[int], uris: list[str]
) -> list[MediaHandle]:
    """
    Return the media records for files dropped on a gallery or the Media view.

    A file the tree already has gives its existing record; the others are
    added. Folders and files that cannot be read are skipped.

    :param track: The track of the window dropped on, [] for the main window.
    :param uris: The dropped ``file://`` addresses.
    """
    handles: list[MediaHandle] = []
    for uri in uris:
        parts = urlparse(uri)
        if parts.scheme != "file":
            continue
        full_path = url2pathname(parts.path)
        mime = get_type(full_path)
        if not is_valid_type(mime) or _path_error(full_path, full_path):
            LOG.warning("Dropped item %s is not a readable file", full_path)
            continue
        uistate.set_busy_cursor(True)
        try:
            checksum = create_checksum(full_path)
            handle = find_existing_media(db, full_path, checksum)
            if not handle:
                media = Media()
                media.set_description(os.path.splitext(os.path.basename(full_path))[0])
                chosen = full_path
                try:
                    full_path = _store(
                        db, media, owner_objects(uistate, track), full_path
                    )
                except OSError as err:
                    # The record still works from where the file is.
                    LOG.warning("Could not copy %s: %s", full_path, err)
                media.set_path(recorded_path(db, full_path))
                media.set_mime_type(mime)
                media.set_checksum(checksum)
                problem = save_media(
                    db,
                    uistate,
                    track,
                    media,
                    _("Drag Media Object"),
                    full_path == chosen and _can_rename(db, full_path),
                )
                if problem:
                    LOG.warning("Could not rename %s: %s", full_path, problem)
                handle = media.get_handle()
        finally:
            uistate.set_busy_cursor(False)
        if handle not in handles:
            handles.append(handle)
    return handles
