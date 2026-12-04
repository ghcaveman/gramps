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
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""
Count Library of Congress (Chronicling America) API requests made by this computer.

While the Library of Congress API is open to the public without requiring an
API key, automated clients are expected to query politely and respect rate
limits to prevent service degradation.

Requests and their response statuses are tracked in a shared JSON file in the
Gramps user folder, recording usage per calendar month in UTC.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import datetime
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

# Recommended polite limit of requests per month.
LOC_MONTHLY_LIMIT = 10000
# loc.gov allows 20 JSON requests a minute and blocks a client that goes
# over for an hour (https://www.loc.gov/apis/json-and-yaml/working-within-limits/).
LOC_REQUESTS_PER_MINUTE = 20
LOC_BLOCK_SECONDS = 3600

# Request types.
KIND_SEARCH = "search"  # catalog / newspaper search
KIND_PAGE = "page"  # page resource metadata or OCR text
KIND_IMAGE = "image"  # IIIF / image tile download

_FILE_VERSION = 1
_MONTHS_KEPT = 24
_HEADER_WORDS = ("ratelimit", "rate-limit", "retry-after", "quota", "usage")


def _utc_now() -> datetime.datetime:
    """Return the current time in UTC."""
    return datetime.datetime.now(datetime.timezone.utc)


def month_key(when: datetime.datetime) -> str:
    """Return the "YYYY-MM" key of a timestamp's month."""
    return f"{when.year:04d}-{when.month:02d}"


def next_reset(when: datetime.datetime) -> datetime.date:
    """Return the first day of the next calendar month."""
    if when.month == 12:
        return datetime.date(when.year + 1, 1, 1)
    return datetime.date(when.year, when.month + 1, 1)


def default_usage_path() -> str:
    """Return the usage file path in the Gramps user folder."""
    from gramps.gen.const import USER_DATA

    return os.path.join(USER_DATA, "gwizard", "loc", "usage.json")


def limit_headers(headers: Mapping[str, Any] | None) -> dict[str, str]:
    """Extract rate-limiting or quota headers from an HTTP response."""
    found: dict[str, str] = {}
    for name, value in dict(headers or {}).items():
        low = str(name).casefold()
        if any(word in low for word in _HEADER_WORDS):
            found[str(name)] = str(value)
    return found


# ------------------------------------------------------------
#
# LocUsage
#
# ------------------------------------------------------------
class LocUsage:
    """
    Monthly count of Library of Congress API requests, stored in a JSON file.

    Thread-safe and multi-process friendly with retries on file locking.
    """

    def __init__(
        self,
        path: str | None = None,
        limit: int = LOC_MONTHLY_LIMIT,
        clock: Callable[[], datetime.datetime] = _utc_now,
    ) -> None:
        """
        :param path: The usage file path; None keeps the count in memory only.
        :param limit: Monthly target limit for display.
        :param clock: Callable returning the current time (customizable in tests).
        """
        self.path = path
        self.limit = int(limit)
        self._clock = clock
        self._lock = threading.Lock()
        self._memory: dict[str, Any] = {}

    def _read(self) -> dict[str, Any]:
        """Return the stored counts dict, or empty dict if missing."""
        if not self.path:
            return self._memory
        try:
            with open(self.path, encoding="utf-8") as handle:
                raw = json.load(handle)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as err:
            LOG.warning("Ignoring unreadable LOC usage file %s: %s", self.path, err)
            return {}
        if not isinstance(raw, dict) or raw.get("version") != _FILE_VERSION:
            return {}
        return raw

    def _write(self, data: dict[str, Any]) -> None:
        """Store the counts with retry logic on Windows file locks."""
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
        LOG.warning("Could not save the LOC usage file %s: %s", self.path, last_err)

    def record(
        self,
        kind: str,
        status: int | None = None,
        headers: Mapping[str, Any] | None = None,
    ) -> int:
        """
        Record one answered API request and return this month's total.

        :param kind: KIND_SEARCH, KIND_PAGE, or KIND_IMAGE.
        :param status: HTTP status code of the response.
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
            month["last_request"] = now.isoformat(timespec="seconds")
            kept = limit_headers(headers)
            if kept:
                data["last_limit_headers"] = kept
            for old in sorted(months)[:-_MONTHS_KEPT]:
                months.pop(old, None)
            self._write(data)
            return month["total"]

    def used(self) -> int:
        """Return the number of requests made this month."""
        with self._lock:
            month = self._read().get("months", {}).get(month_key(self._clock()), {})
        return int(month.get("total") or 0)

    def remaining(self) -> int:
        """Return the estimated requests remaining under the limit."""
        return max(0, self.limit - self.used())

    def blocked(self) -> bool:
        """
        Return True while loc.gov's block for going over its rate limit is
        likely still on: within LOC_BLOCK_SECONDS of the last HTTP 429.
        """
        return self.blocked_until() is not None

    def blocked_until(self) -> datetime.datetime | None:
        """Return when the current loc.gov block ends, or None if not blocked."""
        now = self._clock()
        with self._lock:
            month = self._read().get("months", {}).get(month_key(now), {})
        stamp = month.get("blocked_at")
        if not stamp:
            return None
        try:
            when = datetime.datetime.fromisoformat(str(stamp))
        except ValueError:
            return None
        if when.tzinfo is None and now.tzinfo is not None:
            when = when.replace(tzinfo=now.tzinfo)
        until = when + datetime.timedelta(seconds=LOC_BLOCK_SECONDS)
        return until if until > now else None

    def month_detail(self) -> dict[str, Any]:
        """Return this month's breakdown dict."""
        with self._lock:
            month = self._read().get("months", {}).get(month_key(self._clock()), {})
        return dict(month)

    def summary_text(self) -> str:
        """Return a formatted summary string."""
        now = self._clock()
        used = self.used()
        reset = next_reset(now)
        text = _(
            "Library of Congress: %(used)s of %(limit)s queries used this month; resets %(reset)s"
        ) % {
            "used": f"{used:,}",
            "limit": f"{self.limit:,}",
            "reset": reset.strftime("%b %d").replace(" 0", " "),
        }
        until = self.blocked_until()
        if until is not None:
            text += " " + _(
                "(Library of Congress rate limit reached; paused until %s)"
            ) % until.astimezone().strftime("%H:%M")
        return text


_SHARED: LocUsage | None = None
_SHARED_LOCK = threading.Lock()


def shared_usage() -> LocUsage:
    """Return the singleton LocUsage instance for the current user."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            try:
                path: str | None = default_usage_path()
            except Exception:
                LOG.warning("No Gramps user folder; LOC usage kept in memory")
                path = None
            _SHARED = LocUsage(path)
        return _SHARED
