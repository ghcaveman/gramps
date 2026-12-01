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

"""Unit tests for Europeana request usage counter."""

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
from gramps.gen.gwizard.gwizardeuropeanausage import (
    KIND_DOWNLOAD,
    KIND_RECORD,
    KIND_SEARCH,
    EuropeanaUsage,
    limit_headers,
    month_key,
    next_reset,
)


class TestGwEuropeanaUsage(unittest.TestCase):
    """Test suite for EuropeanaUsage class."""

    def setUp(self) -> None:
        """Create a temporary directory for tests."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.usage_file = os.path.join(self.temp_dir.name, "europeana_usage.json")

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
        usage = EuropeanaUsage(path=None, limit=2000, clock=lambda: fixed_time)

        self.assertEqual(usage.used(), 0)
        self.assertEqual(usage.remaining(), 2000)

        usage.record(KIND_SEARCH, status=200)
        usage.record(KIND_RECORD, status=200)
        usage.record(KIND_DOWNLOAD, status=200)

        self.assertEqual(usage.used(), 3)
        self.assertEqual(usage.remaining(), 1997)
        self.assertFalse(usage.blocked())

    def test_file_persistence(self) -> None:
        """Test persistence to disk."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage1 = EuropeanaUsage(
            path=self.usage_file, limit=5000, clock=lambda: fixed_time
        )
        usage1.record(KIND_SEARCH, status=200)
        self.assertEqual(usage1.used(), 1)

        usage2 = EuropeanaUsage(
            path=self.usage_file, limit=5000, clock=lambda: fixed_time
        )
        self.assertEqual(usage2.used(), 1)
        usage2.record(KIND_RECORD, status=200)
        self.assertEqual(usage2.used(), 2)

    def test_blocked_on_429(self) -> None:
        """Test detection of rate limit 429."""
        fixed_time = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        usage = EuropeanaUsage(path=None, limit=1000, clock=lambda: fixed_time)
        usage.record(KIND_SEARCH, status=429)
        self.assertTrue(usage.blocked())
        self.assertIn("rate limit 429", usage.summary_text())


if __name__ == "__main__":
    unittest.main()
