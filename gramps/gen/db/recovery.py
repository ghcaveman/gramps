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
Recovery of Family Trees whose records cannot be loaded.

A Family Tree can be sound as a database file and still be unusable, because
some records cannot be turned back into Gramps objects. The usual cause is
version skew: a newer Gramps, a development build, or an addon stored an
object type that the running Gramps does not know. Every tool that loads
whole records (export, backup, Check and Repair) then fails on that record.

:func:`scan_database` checks an open database through the database API, and
is used by Check and Repair. :func:`scan_tree` and :func:`repair_tree` work
directly on the SQLite file of a closed Family Tree, so a tree that will not
load can still be repaired; the Family Trees manager's Repair button uses
them.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Callable

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen import lib
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db.exceptions import DbException
from gramps.gen.errors import HandleError
from gramps.gen.lib.json_utils import data_to_object, object_to_dict
from gramps.gen.types import AnyGrampsID, AnyHandle

_ = glocale.translation.gettext
LOG = logging.getLogger(__name__)

# Table name in the SQLite file -> Gramps class name of its records.
TABLE_CLASSES = {
    "person": "Person",
    "family": "Family",
    "event": "Event",
    "place": "Place",
    "source": "Source",
    "citation": "Citation",
    "repository": "Repository",
    "media": "Media",
    "note": "Note",
    "tag": "Tag",
    "dnatest": "DNATest",
    "dnamatch": "DNAMatch",
}

SQLITE_FILE = "sqlite.db"
LOCK_FILE = "lock"

# Errors that mean stored data cannot be turned into a Gramps object.
LOAD_ERRORS = (KeyError, TypeError, AttributeError, ValueError, IndexError)

ProgressCallback = Callable[[], Any] | None

_REMOVE = object()  # marker: drop this value from its container


# -------------------------------------------------------------------------
#
# RecordProblem
#
# -------------------------------------------------------------------------
@dataclass
class RecordProblem:
    """
    A record that contains unknown object types or cannot be loaded.

    :ivar error: why the record cannot be loaded, or ``None`` if it can be
                 once its unknown objects are set aside
    """

    table: str
    handle: AnyHandle
    gramps_id: AnyGrampsID | None = None
    unknown_classes: list[str] = field(default_factory=list)
    error: str | None = None


# -------------------------------------------------------------------------
#
# ScanResult
#
# -------------------------------------------------------------------------
@dataclass
class ScanResult:
    """
    The result of scanning a Family Tree.

    :ivar integrity: ``"ok"``, or the SQLite integrity check's complaint
    :ivar unknown: records that load once their unknown objects are removed
    :ivar unreadable: records that cannot be loaded at all
    :ivar fatal: a problem that stopped the scan, or ``None``
    """

    integrity: str = "ok"
    records_checked: int = 0
    unknown: list[RecordProblem] = field(default_factory=list)
    unreadable: list[RecordProblem] = field(default_factory=list)
    fatal: str | None = None

    def unknown_class_counts(self) -> dict[str, int]:
        """
        Return how many objects of each unknown type were found.
        """
        counts: dict[str, int] = {}
        for problem in self.unknown + self.unreadable:
            for name in problem.unknown_classes:
                counts[name] = counts.get(name, 0) + 1
        return counts

    @property
    def has_problems(self) -> bool:
        """
        Return True if anything needs repairing.
        """
        return bool(
            self.integrity != "ok" or self.unknown or self.unreadable or self.fatal
        )


# -------------------------------------------------------------------------
#
# RepairResult
#
# -------------------------------------------------------------------------
@dataclass
class RepairResult:
    """
    The result of repairing a Family Tree.

    :ivar backup_file: copy of the database taken before any change
    :ivar report_file: report including the original data of everything
                       that was changed or removed
    :ivar remaining: problems still present after the repair
    """

    backup_file: str = ""
    report_file: str = ""
    reindexed: bool = False
    records_fixed: int = 0
    records_removed: int = 0
    records_kept: int = 0
    remaining: ScanResult = field(default_factory=ScanResult)


# -------------------------------------------------------------------------
#
# Inspecting record data
#
# -------------------------------------------------------------------------
def _lib_class(name: str | None) -> type | None:
    """
    Return the Gramps class with the given name, or None if unknown.
    """
    cls = lib.__dict__.get(name) if name else None
    return cls if isinstance(cls, type) else None


def find_unknown_classes(data: Any) -> list[str]:
    """
    Return the names of the object types in raw record data that this version
    of Gramps does not know, one entry per object found.
    """
    found: list[str] = []
    _collect_unknown_classes(data, found)
    return found


def _collect_unknown_classes(value: Any, found: list[str]) -> None:
    """
    Add the unknown object types in a value to ``found``.
    """
    if isinstance(value, dict):
        if "_class" in value and _lib_class(value["_class"]) is None:
            found.append(value["_class"])
        for key, item in value.items():
            if key != "_object":
                _collect_unknown_classes(item, found)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_unknown_classes(item, found)


_DEFAULTS: dict[tuple[str, str], Any] = {}


def _default_value(class_name: str | None, key: str) -> Any:
    """
    Return the stored form of attribute ``key`` of a new object of a known
    class, or ``_REMOVE`` if the class has no such attribute.
    """
    cache_key = (class_name or "", key)
    if cache_key not in _DEFAULTS:
        value: Any = _REMOVE
        cls = _lib_class(class_name)
        if cls is not None:
            try:
                state = cls().get_object_state()
            except LOAD_ERRORS:
                LOG.debug("No default for %s.%s", class_name, key, exc_info=True)
            else:
                if key in state:
                    value = object_to_dict(state[key])
                    if find_unknown_classes(value):
                        value = _REMOVE
        _DEFAULTS[cache_key] = value
    return _DEFAULTS[cache_key]


def strip_unknown_objects(data: Any) -> tuple[Any, list[tuple[str, Any]]]:
    """
    Return a copy of raw record data with every object of an unknown type
    removed, and the list of (class name, original data) that was removed.

    An unknown object in a list is dropped from the list. An unknown object
    held in an attribute is replaced by that attribute's default value when
    the owning class has such an attribute, and the attribute is removed when
    it does not (data written by a newer Gramps). A record that is itself of
    an unknown type becomes ``None``.
    """
    removed: list[tuple[str, Any]] = []
    new_data = _strip(data, removed)
    return (None if new_data is _REMOVE else new_data), removed


def _strip(value: Any, removed: list[tuple[str, Any]]) -> Any:
    """
    Return a value with its unknown objects removed, or ``_REMOVE`` if the
    value itself is an unknown object.
    """
    if isinstance(value, dict):
        class_name = value.get("_class")
        if "_class" in value and _lib_class(class_name) is None:
            removed.append((class_name or "", value))
            return _REMOVE
        result = {}
        for key, item in value.items():
            new = _strip(item, removed)
            if new is _REMOVE:
                new = _default_value(class_name, key)
                if new is _REMOVE:
                    continue
            result[key] = new
        return result
    if isinstance(value, (list, tuple)):
        items = [_strip(item, removed) for item in value]
        return [item for item in items if item is not _REMOVE]
    return value


def _without_cached_objects(data: Any) -> Any:
    """
    Return plain dict/list data, without objects cached in it by DataDict.
    """
    if isinstance(data, dict):
        return {
            key: _without_cached_objects(value)
            for key, value in data.items()
            if key != "_object"
        }
    if isinstance(data, (list, tuple)):
        return [_without_cached_objects(value) for value in data]
    return data


def check_record(data: Any) -> tuple[list[str], str | None]:
    """
    Check raw record data.

    :returns: the unknown class names found, and an error message if the
              record cannot be loaded even with its unknown objects removed
    """
    unknown = find_unknown_classes(data)
    candidate = strip_unknown_objects(data)[0] if unknown else data
    if not isinstance(candidate, dict):
        return unknown, _("The record is not a Gramps object.")
    try:
        data_to_object(_without_cached_objects(candidate))
    except LOAD_ERRORS as err:
        return unknown, f"{type(err).__name__}: {err}"
    return unknown, None


def _add_problem(result: ScanResult, problem: RecordProblem) -> None:
    """
    Record a problem record in a scan result.
    """
    if problem.error:
        result.unreadable.append(problem)
    else:
        result.unknown.append(problem)


def _make_problem(
    table: str, handle: AnyHandle, data: Any, unknown: list[str], error: str | None
) -> RecordProblem:
    """
    Describe a record that has unknown data or cannot be loaded.
    """
    gramps_id = data.get("gramps_id") if isinstance(data, dict) else None
    return RecordProblem(table, handle, gramps_id, unknown, error)


def _to_json(data: Any) -> str:
    """
    Return data as compact JSON text, as Gramps stores it.
    """
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


# -------------------------------------------------------------------------
#
# Scanning an open database
#
# -------------------------------------------------------------------------
def scan_database(db: Any, callback: ProgressCallback = None) -> ScanResult:
    """
    Check every record of an open database.

    :param db: an open Gramps database
    :param callback: called after each record, for progress display
    """
    result = ScanResult()
    for table in TABLE_CLASSES:
        get_handles = getattr(db, f"get_{table}_handles", None)
        get_raw = getattr(db, f"get_raw_{table}_data", None)
        if get_handles is None or get_raw is None:
            continue
        for handle in get_handles():
            result.records_checked += 1
            data = None
            unknown: list[str]
            error: str | None
            try:
                data = get_raw(handle)
            except (HandleError, *LOAD_ERRORS) as err:
                unknown, error = [], f"{type(err).__name__}: {err}"
            else:
                unknown, error = check_record(data)
            if unknown or error:
                _add_problem(result, _make_problem(table, handle, data, unknown, error))
            if callback:
                callback()
    return result


# -------------------------------------------------------------------------
#
# Working on a closed SQLite Family Tree
#
# -------------------------------------------------------------------------
def tree_database_file(dirpath: str) -> str:
    """
    Return the path of the SQLite file of a Family Tree directory.
    """
    return os.path.join(dirpath, SQLITE_FILE)


def is_tree_locked(dirpath: str) -> bool:
    """
    Return True if a Family Tree is open or locked by a Gramps session.
    """
    return os.path.isfile(os.path.join(dirpath, LOCK_FILE))


def _connect(dbfile: str, readonly: bool) -> sqlite3.Connection:
    """
    Open an SQLite file, optionally read-only.
    """
    if readonly:
        uri = "file:" + dbfile.replace("\\", "/") + "?mode=ro"
        return sqlite3.connect(uri, uri=True)
    return sqlite3.connect(dbfile)


def _integrity(conn: sqlite3.Connection) -> str:
    """
    Return ``"ok"`` or the first problems found by SQLite's integrity check.
    """
    messages = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    return "ok" if messages == ["ok"] else "\n".join(messages[:20])


def _has_json_tables(conn: sqlite3.Connection) -> bool:
    """
    Return True if the tree's tables store records as JSON.
    """
    for table in TABLE_CLASSES:
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
        if columns and "json_data" not in columns:
            return False
    return True


def _old_format_message() -> str:
    """
    Explain that a tree must be upgraded before it can be repaired.
    """
    return _(
        "This Family Tree uses an older storage format. Open it in Gramps "
        "once so that it is upgraded, then repair it."
    )


def _scan_tables(
    conn: sqlite3.Connection, result: ScanResult, callback: ProgressCallback
) -> None:
    """
    Check every record in the tables of an SQLite file.
    """
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    for table in TABLE_CLASSES:
        if table not in tables:
            continue
        for handle, json_data in conn.execute(f"SELECT handle, json_data FROM {table}"):
            result.records_checked += 1
            data = None
            unknown: list[str]
            error: str | None
            try:
                data = json.loads(json_data)
            except (json.JSONDecodeError, TypeError) as err:
                unknown, error = [], _("Invalid JSON: %s") % err
            else:
                unknown, error = check_record(data)
            if unknown or error:
                _add_problem(result, _make_problem(table, handle, data, unknown, error))
            if callback:
                callback()


def scan_tree(dirpath: str, callback: ProgressCallback = None) -> ScanResult:
    """
    Check a closed SQLite Family Tree without changing it.

    :param dirpath: the Family Tree's directory
    :param callback: called after each record, for progress display
    """
    result = ScanResult()
    dbfile = tree_database_file(dirpath)
    if not os.path.isfile(dbfile):
        result.fatal = _("No SQLite database file found in %s") % dirpath
        return result
    try:
        conn = _connect(dbfile, readonly=True)
    except sqlite3.Error as err:
        result.fatal = _("Cannot open the database file: %s") % err
        return result
    try:
        try:
            result.integrity = _integrity(conn)
        except sqlite3.Error as err:
            result.integrity = str(err)
        try:
            if _has_json_tables(conn):
                _scan_tables(conn, result, callback)
            else:
                result.fatal = _old_format_message()
        except sqlite3.Error as err:
            result.fatal = _("Cannot read the database file: %s") % err
    finally:
        conn.close()
    return result


def repair_tree(
    dirpath: str,
    remove_unreadable: bool = False,
    callback: ProgressCallback = None,
    timestamp: str | None = None,
) -> RepairResult:
    """
    Repair a closed SQLite Family Tree.

    The database is first copied to a backup next to it. If SQLite reports
    damage, its indexes are rebuilt. Objects of unknown types are removed
    from records, keeping the rest of each record. Records that still cannot
    be loaded are deleted only if ``remove_unreadable`` is True. A report
    with the original data of everything changed is written to the tree's
    directory.

    :param dirpath: the Family Tree's directory; the tree must not be open
    :param timestamp: text used in the backup and report file names
    :raises DbException: if the tree is locked or cannot be repaired
    """
    if is_tree_locked(dirpath):
        raise DbException(
            _(
                "The Family Tree is open or locked. Close it, or break the "
                "lock if no one is using it, before repairing."
            )
        )
    dbfile = tree_database_file(dirpath)
    if not os.path.isfile(dbfile):
        raise DbException(_("No SQLite database file found in %s") % dirpath)

    stamp = timestamp or time.strftime("%Y%m%d-%H%M%S")
    result = RepairResult(
        backup_file=os.path.join(dirpath, f"{SQLITE_FILE}.before-repair-{stamp}"),
        report_file=os.path.join(dirpath, f"repair-report-{stamp}.txt"),
    )
    _backup(dbfile, result.backup_file)
    report = [
        _("Gramps Family Tree repair report"),
        _("Family Tree directory: %s") % dirpath,
        _("Backup of the database before repair: %s") % result.backup_file,
        "",
    ]

    conn = _connect(dbfile, readonly=False)
    try:
        _repair_file(conn, result, report, remove_unreadable, callback)
    finally:
        conn.close()

    result.remaining = scan_tree(dirpath)
    report += [
        "",
        _(
            "Summary: %(fixed)d record(s) fixed, %(removed)d removed, "
            "%(kept)d unreadable left; %(left)d problem record(s) remaining."
        )
        % {
            "fixed": result.records_fixed,
            "removed": result.records_removed,
            "kept": result.records_kept,
            "left": len(result.remaining.unknown) + len(result.remaining.unreadable),
        },
    ]
    with open(result.report_file, "w", encoding="utf8") as report_file:
        report_file.write("\n".join(report) + "\n")
    return result


def _repair_file(
    conn: sqlite3.Connection,
    result: RepairResult,
    report: list[str],
    remove_unreadable: bool,
    callback: ProgressCallback,
) -> None:
    """
    Check and repair an open SQLite connection; see :func:`repair_tree`.
    """
    integrity = _integrity(conn)
    report.append(_("SQLite integrity check: %s") % integrity)
    if integrity != "ok":
        conn.execute("REINDEX")
        conn.commit()
        result.reindexed = True
        integrity = _integrity(conn)
        report.append(_("After rebuilding indexes: %s") % integrity)
        if integrity != "ok":
            raise DbException(
                _(
                    "The database file is damaged beyond what Repair can "
                    "fix:\n%(problem)s\nThe backup %(backup)s is unchanged."
                )
                % {"problem": integrity, "backup": result.backup_file}
            )
    if not _has_json_tables(conn):
        raise DbException(_old_format_message())

    scan = ScanResult()
    _scan_tables(conn, scan, callback)
    report += [_("Records checked: %d") % scan.records_checked, ""]

    with conn:  # one transaction for all record changes
        for problem in scan.unknown:
            _fix_record(conn, problem, report)
            result.records_fixed += 1
        for problem in scan.unreadable:
            if problem.unknown_classes:
                _fix_record(conn, problem, report)
            if remove_unreadable:
                _remove_record(conn, problem, report)
                result.records_removed += 1
            else:
                report.append(
                    _("Left unreadable %(table)s %(handle)s (%(id)s): %(error)s")
                    % _problem_fields(problem)
                )
                result.records_kept += 1


def _problem_fields(problem: RecordProblem) -> dict[str, Any]:
    """
    Return a problem's fields for use in report messages.
    """
    return {
        "table": problem.table,
        "handle": problem.handle,
        "id": problem.gramps_id or "",
        "error": problem.error,
    }


def _backup(dbfile: str, backup_file: str) -> None:
    """
    Copy the database with SQLite's backup API, which also captures changes
    still held in a write-ahead log. Fall back to copying the file.
    """
    try:
        src = _connect(dbfile, readonly=True)
        try:
            dst = sqlite3.connect(backup_file)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
    except sqlite3.Error:
        LOG.warning("SQLite backup failed; copying the file instead", exc_info=True)
        shutil.copy2(dbfile, backup_file)


def _fix_record(
    conn: sqlite3.Connection, problem: RecordProblem, report: list[str]
) -> None:
    """
    Remove the unknown objects from one record, reporting what was removed.
    """
    (json_data,) = conn.execute(
        f"SELECT json_data FROM {problem.table} WHERE handle = ?", [problem.handle]
    ).fetchone()
    new_data, removed = strip_unknown_objects(json.loads(json_data))
    if new_data is None:
        return
    conn.execute(
        f"UPDATE {problem.table} SET json_data = ? WHERE handle = ?",
        [_to_json(new_data), problem.handle],
    )
    for class_name, original in removed:
        fields = _problem_fields(problem)
        fields["class"] = class_name
        fields["data"] = _to_json(original)
        report.append(
            _(
                "Removed %(class)r object from %(table)s %(handle)s (%(id)s); "
                "original data: %(data)s"
            )
            % fields
        )


def _remove_record(
    conn: sqlite3.Connection, problem: RecordProblem, report: list[str]
) -> None:
    """
    Delete an unreadable record and its references, reporting its data.
    """
    row = conn.execute(
        f"SELECT json_data FROM {problem.table} WHERE handle = ?", [problem.handle]
    ).fetchone()
    fields = _problem_fields(problem)
    fields["data"] = row[0] if row else ""
    report.append(
        _(
            "Removed unreadable %(table)s %(handle)s (%(id)s): %(error)s; "
            "original data: %(data)s"
        )
        % fields
    )
    conn.execute(f"DELETE FROM {problem.table} WHERE handle = ?", [problem.handle])
    conn.execute(
        "DELETE FROM reference WHERE obj_handle = ? OR ref_handle = ?",
        [problem.handle, problem.handle],
    )
