"""Tests of the removal of an old log file at start-up (usb_dashboard.utils.logfile)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from usb_dashboard.utils import logfile

DAY = 24 * 3600
NOW = 1_000_000_000.0


class PruneTest(unittest.TestCase):
    """A log older than a week goes; a newer one, a missing one or a locked one stays."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "daemon.log"
        self.path.write_text("old messages\n", encoding="utf-8")

    def tearDown(self):
        self.directory.cleanup()

    def created(self, days_ago):
        """Pretend the file was created this many days before NOW."""
        return mock.patch.object(logfile, "creation_time", return_value=NOW - days_ago * DAY)

    def test_a_log_older_than_a_week_is_deleted(self):
        with self.created(8):
            self.assertTrue(logfile.prune(self.path, now=NOW))
        self.assertFalse(self.path.exists())

    def test_a_log_of_a_week_or_less_is_kept(self):
        with self.created(7):
            self.assertFalse(logfile.prune(self.path, now=NOW))
        with self.created(1):
            self.assertFalse(logfile.prune(self.path, now=NOW))
        self.assertTrue(self.path.exists())

    def test_the_limit_can_be_given(self):
        with self.created(2):
            self.assertTrue(logfile.prune(self.path, now=NOW, max_age=DAY))
        self.assertFalse(self.path.exists())

    def test_a_missing_log_is_not_an_error(self):
        self.path.unlink()
        self.assertFalse(logfile.prune(self.path, now=NOW))

    def test_a_log_that_cannot_be_removed_is_kept_without_error(self):
        with self.created(30), mock.patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertFalse(logfile.prune(self.path, now=NOW))
        self.assertTrue(self.path.exists())

    def test_the_default_limit_is_one_week(self):
        self.assertEqual(logfile.MAX_AGE_SECONDS, 7 * DAY)


if __name__ == "__main__":
    unittest.main()
