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
Count Europeana REST API requests made by this computer.

Europeana limits the requests each API key may make but publishes no
numbers: personal keys have lower limits than project keys. When it answers
HTTP 429 (sometimes with a Retry-After header), GWizard pauses its requests
to Europeana for that long (a minute when no Retry-After is given).

Requests are counted per calendar month in UTC in a shared JSON file in the
Gramps user folder, for information only.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import datetime
import email.utils
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Mapping

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.sgettext
LOG = logging.getLogger(__name__)

# Pause after an HTTP 429 that gives no Retry-After, and the longest
# pause GWizard accepts from one.
EUROPEANA_PAUSE_SECONDS = 60
EUROPEANA_MAX_PAUSE_SECONDS = 3600

KIND_SEARCH = "search"
KIND_RECORD = "record"
KIND_DOWNLOAD = "download"

_FILE_VERSION = 1
_MONTHS_KEPT = 24
_HEADER_WORDS = ("ratelimit", "rate-limit", "retry-after", "quota", "usage")


def _utc_now() -> datetime.datetime:
    """Return the current time in UTC."""
    return datetime.datetime.now(datetime.timezone.utc)


def month_key(when: datetime.datetime) -> str:
    """Return the 'YYYY-MM' key for a timestamp."""
    return f"{when.year:04d}-{when.month:02d}"


def next_reset(when: datetime.datetime) -> datetime.date:
    """Return the first day of the next calendar month."""
    if when.month == 12:
        return datetime.date(when.year + 1, 1, 1)
    return datetime.date(when.year, when.month + 1, 1)


def default_usage_path() -> str:
    """Return usage file path in the Gramps user folder."""
    from gramps.gen.const import USER_DATA

    return os.path.join(USER_DATA, "gwizard", "europeana", "usage.json")


def limit_headers(headers: Mapping[str, Any] | None) -> dict[str, str]:
    """Extract rate-limiting headers from an HTTP response."""
    found: dict[str, str] = {}
    for name, value in dict(headers or {}).items():
        low = str(name).casefold()
        if any(word in low for word in _HEADER_WORDS):
            found[str(name)] = str(value)
    return found


def retry_after_seconds(
    headers: Mapping[str, Any] | None, now: datetime.datetime
) -> float | None:
    """
    Return the wait a Retry-After header asks for, in seconds, or None.

    :param headers: Response headers.
    :param now: Current UTC time, for a Retry-After given as a date.
    """
    for name, value in dict(headers or {}).items():
        if str(name).casefold() != "retry-after":
            continue
        text = str(value).strip()
        try:
            return max(0.0, float(text))
        except ValueError:
            pass
        try:
            when = email.utils.parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        return max(0.0, (when - now).total_seconds())
    return None


def pause_seconds(
    status: int | None, headers: Mapping[str, Any] | None, now: datetime.datetime
) -> float:
    """
    Return how long to pause Europeana requests after this answer (0 for
    none): after an HTTP 429, as long as Retry-After asks, else
    EUROPEANA_PAUSE_SECONDS.

    :param status: HTTP status code of the answer.
    :param headers: Response headers.
    :param now: Current UTC time.
    """
    if status != 429:
        return 0.0
    wait = retry_after_seconds(headers, now)
    if wait is None:
        wait = EUROPEANA_PAUSE_SECONDS
    return float(min(EUROPEANA_MAX_PAUSE_SECONDS, max(1.0, wait)))


# ------------------------------------------------------------
#
# EuropeanaUsage
#
# ------------------------------------------------------------
class EuropeanaUsage:
    """Monthly count of Europeana API requests, stored in a JSON file."""

    def __init__(
        self,
        path: str | None = None,
        clock: Callable[[], datetime.datetime] = _utc_now,
    ) -> None:
        """
        :param path: Usage file path; None keeps count in memory only.
        :param clock: Callable returning current UTC time.
        """
        self.path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._memory: dict[str, Any] = {}

    def _read(self) -> dict[str, Any]:
        """Return the stored counts dict."""
        if not self.path:
            return self._memory
        try:
            with open(self.path, encoding="utf-8") as handle:
                raw = json.load(handle)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as err:
            LOG.warning(
                "Ignoring unreadable Europeana usage file %s: %s", self.path, err
            )
            return {}
        if not isinstance(raw, dict) or raw.get("version") != _FILE_VERSION:
            return {}
        return raw

    def _write(self, data: dict[str, Any]) -> None:
        """Store the counts with retry logic for Windows file locking."""
        data["version"] = _FILE_VERSION
        if not self.path:
            self._memory = data
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        last_err: OSError | None = None
        for attempt in range(5):
            try:
                with open(tmp, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, indent=1, sort_keys=True)
                os.replace(tmp, self.path)
                return
            except OSError as err:
                last_err = err
                time.sleep(0.1 * (attempt + 1))
        LOG.warning(
            "Could not save the Europeana usage file %s: %s", self.path, last_err
        )

    def record(
        self,
        kind: str,
        status: int | None = None,
        headers: Mapping[str, Any] | None = None,
    ) -> int:
        """
        Record one answered API request and return this month's total.

        :param kind: KIND_SEARCH, KIND_RECORD, or KIND_DOWNLOAD.
        :param status: HTTP response status code.
        :param headers: Response headers.
        """
        now = self._clock()
        key = month_key(now)
        with self._lock:
            data = self._read()
            months = data.setdefault("months", {})
            month = months.setdefault(key, {"total": 0})
            month["total"] = int(month.get("total") or 0) + 1
            month[kind] = int(month.get(kind) or 0) + 1
            if status is not None and status != 200:
                failed = month.setdefault("failed", {})
                failed[str(status)] = int(failed.get(str(status)) or 0) + 1
            if status == 429:
                month["blocked_at"] = now.isoformat(timespec="seconds")
            pause = pause_seconds(status, headers, now)
            if pause:
                until = now + datetime.timedelta(seconds=pause)
                data["paused_until"] = until.isoformat(timespec="seconds")
            month["last_request"] = now.isoformat(timespec="seconds")
            kept = limit_headers(headers)
            if kept:
                data["last_limit_headers"] = kept
            for old in sorted(months)[:-_MONTHS_KEPT]:
                months.pop(old, None)
            self._write(data)
            return month["total"]

    def used(self) -> int:
        """Return the number of requests counted this month."""
        with self._lock:
            month = self._read().get("months", {}).get(month_key(self._clock()), {})
        return int(month.get("total") or 0)

    def blocked(self) -> bool:
        """
        Return True while Europeana has asked GWizard to slow down: until
        the pause set by its last rate-limit answer ends.
        """
        return self.blocked_until() is not None

    def blocked_until(self) -> datetime.datetime | None:
        """Return when the current pause ends, or None if not paused."""
        now = self._clock()
        with self._lock:
            stamp = self._read().get("paused_until")
        if not stamp:
            return None
        try:
            until = datetime.datetime.fromisoformat(str(stamp))
        except ValueError:
            return None
        if until.tzinfo is None and now.tzinfo is not None:
            until = until.replace(tzinfo=now.tzinfo)
        return until if until > now else None

    def month_detail(self) -> dict[str, Any]:
        """Return this month's breakdown dict."""
        with self._lock:
            month = self._read().get("months", {}).get(month_key(self._clock()), {})
        return dict(month)

    def summary_text(self) -> str:
        """Return formatted summary string."""
        text = _("Europeana queries this month: %s") % f"{self.used():,}"
        until = self.blocked_until()
        if until is not None:
            text += " " + _(
                "(Europeana asked GWizard to slow down; paused until %s)"
            ) % until.astimezone().strftime("%H:%M")
        return text


_SHARED: EuropeanaUsage | None = None
_SHARED_LOCK = threading.Lock()


def shared_usage() -> EuropeanaUsage:
    """Return the singleton EuropeanaUsage instance."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            try:
                path: str | None = default_usage_path()
            except Exception:
                LOG.warning("No Gramps user folder; Europeana usage kept in memory")
                path = None
            _SHARED = EuropeanaUsage(path)
        return _SHARED
