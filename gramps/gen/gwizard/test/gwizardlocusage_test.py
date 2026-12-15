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

"""Unit tests for Library of Congress request usage tracking."""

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
from gramps.gen.gwizard.gwizardlocusage import (
    KIND_IMAGE,
    KIND_PAGE,
    KIND_SEARCH,
    LocUsage,
    limit_headers,
    month_key,
    next_reset,
)


# ------------------------------------------------------------
#
# TestGwLocUsage
#
# ------------------------------------------------------------
class TestGwLocUsage(unittest.TestCase):
    """Test suite for LocUsage class and helper functions."""

    def setUp(self) -> None:
        """Create a temporary file for usage tests."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.usage_file = os.path.join(self.temp_dir.name, "loc_usage.json")

    def tearDown(self) -> None:
        """Clean up temporary test files."""
        self.temp_dir.cleanup()

    def test_month_key_and_reset(self) -> None:
        """Test formatting of month key and next reset date."""
        dt = datetime.datetime(2026, 11, 15, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(month_key(dt), "2026-11")
        self.assertEqual(next_reset(dt), datetime.date(2026, 12, 1))

        dec_dt = datetime.datetime(2026, 12, 5, 8, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(next_reset(dec_dt), datetime.date(2027, 1, 1))

    def test_limit_headers_extraction(self) -> None:
        """Test parsing of rate-limiting headers."""
        headers = {
            "Content-Type": "application/json",
            "X-RateLimit-Remaining": "4950",
            "Retry-After": "30",
        }
        extracted = limit_headers(headers)
        self.assertIn("X-RateLimit-Remaining", extracted)
        self.assertIn("Retry-After", extracted)
        self.assertNotIn("Content-Type", extracted)

    def test_summary_has_no_monthly_limit(self) -> None:
        """loc.gov sets no monthly quota, so the summary shows only the count."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = LocUsage(path=None, clock=lambda: fixed_time)
        usage.record(KIND_SEARCH, status=200)
        self.assertEqual(
            usage.summary_text(), "Library of Congress queries this month: 1"
        )

    def test_in_memory_usage(self) -> None:
        """Test usage tracking with in-memory storage."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = LocUsage(path=None, clock=lambda: fixed_time)

        self.assertEqual(usage.used(), 0)

        usage.record(KIND_SEARCH, status=200)
        usage.record(KIND_PAGE, status=200)
        usage.record(KIND_IMAGE, status=200)

        self.assertEqual(usage.used(), 3)
        self.assertFalse(usage.blocked())

        detail = usage.month_detail()
        self.assertEqual(detail["search"], 1)
        self.assertEqual(detail["page"], 1)
        self.assertEqual(detail["image"], 1)

    def test_file_persistence_and_retry(self) -> None:
        """Test writing and reloading counts from file."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage1 = LocUsage(path=self.usage_file, clock=lambda: fixed_time)

        usage1.record(KIND_SEARCH, status=200)
        usage1.record(KIND_SEARCH, status=200)
        self.assertEqual(usage1.used(), 2)

        # Reload with new instance pointing to same file
        usage2 = LocUsage(path=self.usage_file, clock=lambda: fixed_time)
        self.assertEqual(usage2.used(), 2)
        usage2.record(KIND_PAGE, status=200)
        self.assertEqual(usage2.used(), 3)

    def test_blocked_on_429(self) -> None:
        """Test detection of HTTP 429 rate limit."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = LocUsage(path=None, clock=lambda: fixed_time)

        self.assertFalse(usage.blocked())
        usage.record(KIND_SEARCH, status=429)
        self.assertTrue(usage.blocked())
        self.assertIn("paused until", usage.summary_text())

    def test_block_lasts_one_hour(self) -> None:
        """loc.gov's block lasts an hour, not the rest of the month."""
        now = [datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)]
        usage = LocUsage(path=None, clock=lambda: now[0])
        usage.record(KIND_SEARCH, status=429)
        now[0] += datetime.timedelta(minutes=59)
        self.assertTrue(usage.blocked())
        now[0] += datetime.timedelta(minutes=2)
        self.assertFalse(usage.blocked())
        self.assertIsNone(usage.blocked_until())
        self.assertNotIn("paused", usage.summary_text())


if __name__ == "__main__":
    unittest.main()
