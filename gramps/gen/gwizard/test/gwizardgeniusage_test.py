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

"""Unit tests for Geni API request usage counter."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import datetime
import os
import tempfile
import unittest

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.gwizard.gwizardgeniusage import (
    KIND_FAMILY,
    KIND_PROFILE,
    KIND_SEARCH,
    GeniUsage,
    limit_headers,
    month_key,
    next_reset,
    retry_after_seconds,
)


# ------------------------------------------------------------
#
# TestGwGeniUsage
#
# ------------------------------------------------------------
class TestGwGeniUsage(unittest.TestCase):
    """Test suite for GeniUsage class."""

    def setUp(self) -> None:
        """Create a temporary directory for tests."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.usage_file = os.path.join(self.temp_dir.name, "geni_usage.json")

    def tearDown(self) -> None:
        """Clean up temporary test directory."""
        self.temp_dir.cleanup()

    def test_month_key_and_reset(self) -> None:
        """Test formatting of month key and next reset date."""
        dt = datetime.datetime(2026, 11, 15, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(month_key(dt), "2026-11")
        self.assertEqual(next_reset(dt), datetime.date(2026, 12, 1))

    def test_limit_headers(self) -> None:
        """Test extraction of rate-limit headers."""
        headers = {
            "Content-Type": "application/json",
            "X-RateLimit-Remaining": "500",
            "Retry-After": "60",
        }
        res = limit_headers(headers)
        self.assertIn("X-RateLimit-Remaining", res)
        self.assertIn("Retry-After", res)

    def test_in_memory_usage(self) -> None:
        """Test usage tracking in memory."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = GeniUsage(path=None, clock=lambda: fixed_time)

        self.assertEqual(usage.used(), 0)

        usage.record(KIND_SEARCH, status=200)
        usage.record(KIND_PROFILE, status=200)
        usage.record(KIND_FAMILY, status=200)

        self.assertEqual(usage.used(), 3)
        self.assertFalse(usage.blocked())

    def test_file_persistence(self) -> None:
        """Test persistence to disk."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage1 = GeniUsage(path=self.usage_file, clock=lambda: fixed_time)
        usage1.record(KIND_SEARCH, status=200)
        self.assertEqual(usage1.used(), 1)

        usage2 = GeniUsage(path=self.usage_file, clock=lambda: fixed_time)
        self.assertEqual(usage2.used(), 1)
        usage2.record(KIND_PROFILE, status=200)
        self.assertEqual(usage2.used(), 2)

    def test_429_pauses_for_a_minute(self) -> None:
        """A 429 without Retry-After pauses requests for a minute, not the month."""
        now = [datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)]
        usage = GeniUsage(path=None, clock=lambda: now[0])
        usage.record(KIND_SEARCH, status=429)
        self.assertTrue(usage.blocked())
        self.assertIn("paused until", usage.summary_text())
        now[0] += datetime.timedelta(seconds=61)
        self.assertFalse(usage.blocked())
        self.assertIsNone(usage.blocked_until())
        self.assertNotIn("paused", usage.summary_text())

    def test_retry_after_sets_the_pause(self) -> None:
        """A Retry-After header, in seconds or as a date, sets the pause."""
        now = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(retry_after_seconds({"Retry-After": "120"}, now), 120.0)
        self.assertEqual(
            retry_after_seconds({"retry-after": "Tue, 01 Dec 2026 10:05:00 GMT"}, now),
            300.0,
        )
        self.assertIsNone(retry_after_seconds({}, now))
        usage = GeniUsage(path=None, clock=lambda: now)
        usage.record(KIND_SEARCH, status=429, headers={"Retry-After": "120"})
        until = usage.blocked_until()
        self.assertEqual(until, now + datetime.timedelta(seconds=120))

    def test_summary_has_no_monthly_limit(self) -> None:
        """Geni sets no monthly quota, so the summary shows only the count."""
        now = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = GeniUsage(path=None, clock=lambda: now)
        usage.record(KIND_SEARCH, status=200)
        self.assertEqual(usage.summary_text(), "Geni queries this month: 1")

    def test_empty_rate_window_pauses_until_it_ends(self) -> None:
        """No requests left in Geni's rate window pauses until the window ends."""
        now = [datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)]
        usage = GeniUsage(path=None, clock=lambda: now[0])
        usage.record(
            KIND_SEARCH,
            status=200,
            headers={"X-API-Rate-Remaining": "5", "X-API-Rate-Window": "10"},
        )
        self.assertFalse(usage.blocked())
        usage.record(
            KIND_SEARCH,
            status=200,
            headers={"X-API-Rate-Remaining": "0", "X-API-Rate-Window": "10"},
        )
        self.assertTrue(usage.blocked())
        now[0] += datetime.timedelta(seconds=11)
        self.assertFalse(usage.blocked())

    def test_rate_headers_are_kept(self) -> None:
        """Geni's X-API-Rate headers are saved with the count."""
        self.assertEqual(
            sorted(
                limit_headers({"X-API-Rate-Limit": "40", "X-API-Rate-Window": "10"})
            ),
            ["X-API-Rate-Limit", "X-API-Rate-Window"],
        )


if __name__ == "__main__":
    unittest.main()
