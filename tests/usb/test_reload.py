"""Tests of reload.py: the checksum, the watch's timing and the reload decision."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dashboard.usb import reload


class FakeClock:
    """A time source that only moves when the test says so."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class ChecksumTest(unittest.TestCase):
    """checksum(): a digest of the bytes, None for a file that cannot be read."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"

    def test_the_checksum_changes_when_the_bytes_change(self):
        """Any edit changes the digest, even one that keeps the same length."""
        self.file.write_bytes(b'{"a": 1}')
        first = reload.checksum(self.file)
        self.file.write_bytes(b'{"a": 2}')
        self.assertNotEqual(first, reload.checksum(self.file))

    def test_the_same_bytes_give_the_same_checksum(self):
        """Rewriting identical content is not a change."""
        self.file.write_bytes(b"same")
        first = reload.checksum(self.file)
        self.file.write_bytes(b"same")
        self.assertEqual(first, reload.checksum(self.file))

    def test_the_checksum_is_sha256_hex(self):
        """The digest is the SHA-256 of the file's bytes, as 64 hexadecimal digits."""
        self.file.write_bytes(b"abc")
        self.assertEqual(reload.checksum(self.file),
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_a_missing_file_has_no_checksum(self):
        """No file gives None, not an exception: nothing to apply yet."""
        self.assertIsNone(reload.checksum(self.file))


class ConfigWatchTest(unittest.TestCase):
    """ConfigWatch: change detection against the remembered checksum, and the timing."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"
        self.file.write_bytes(b"one")
        self.clock = FakeClock()
        self.watch = reload.ConfigWatch(self.file, self.clock)
        self.watch.remember(reload.checksum(self.file))

    def test_nothing_changed_when_the_file_is_as_remembered(self):
        """Right after remembering, the file is unchanged."""
        self.assertFalse(self.watch.changed())

    def test_a_change_is_detected_until_remembered(self):
        """A different file counts as changed, and stays so until its checksum is kept."""
        self.file.write_bytes(b"two")
        self.assertTrue(self.watch.changed())
        self.assertTrue(self.watch.changed())
        self.watch.remember(self.watch.current)
        self.assertFalse(self.watch.changed())

    def test_the_first_check_is_due_after_the_interval(self):
        """Nothing is read before CHECK_SECONDS have passed; then once per interval."""
        self.assertFalse(self.watch.due())
        self.clock.now += reload.CHECK_SECONDS
        self.assertTrue(self.watch.due())
        self.assertFalse(self.watch.due())
        self.clock.now += reload.CHECK_SECONDS
        self.assertTrue(self.watch.due())

    def test_seconds_until_due_counts_down_and_never_goes_negative(self):
        """The loop sleeps until the next check, not longer."""
        self.assertEqual(self.watch.seconds_until_due(), reload.CHECK_SECONDS)
        self.clock.now += 0.5
        self.assertAlmostEqual(self.watch.seconds_until_due(), reload.CHECK_SECONDS - 0.5)
        self.clock.now += reload.CHECK_SECONDS + 10
        self.assertEqual(self.watch.seconds_until_due(), 0.0)

    def test_the_check_interval_is_thirty_seconds(self):
        """The file is looked at every 30 seconds, as the owner asked."""
        self.assertEqual(reload.CHECK_SECONDS, 30.0)


class DecideTest(unittest.TestCase):
    """decide(): unchanged, reloaded or refused, and what is kept in each case."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"
        self.file.write_bytes(b"old")
        self.watch = reload.ConfigWatch(self.file, FakeClock())
        self.watch.remember(reload.checksum(self.file))
        self.loaded = []

    def load_ok(self):
        """A loader that accepts the file and returns a marker for the new configuration."""
        def load():
            self.loaded.append(self.file.read_bytes())
            return "new-config"
        return load

    def load_refuses(self, message="line 3: unknown option"):
        """A loader that rejects the file as config.load does (SystemExit with a message)."""
        def load():
            self.loaded.append(self.file.read_bytes())
            raise SystemExit(f"{self.file}: {message}")
        return load

    def test_an_unchanged_file_is_not_read_again(self):
        """Nothing to do: the loader is not called."""
        outcome = reload.decide(self.watch, self.load_ok())
        self.assertEqual(outcome.status, reload.UNCHANGED)
        self.assertEqual(self.loaded, [])

    def test_a_valid_new_file_is_reloaded_and_its_checksum_returned(self):
        """A valid edit gives "reloaded", the new configuration and its checksum to keep."""
        self.file.write_bytes(b"new")
        outcome = reload.decide(self.watch, self.load_ok())
        self.assertEqual(outcome.status, reload.RELOADED)
        self.assertEqual(outcome.config, "new-config")
        self.assertEqual(outcome.checksum, reload.checksum(self.file))
        self.assertEqual(outcome.message, "configuration reloaded")

    def test_an_invalid_new_file_is_refused_with_its_reason(self):
        """A broken edit gives "refused", a single-line reason, and no configuration."""
        self.file.write_bytes(b"broken")
        outcome = reload.decide(self.watch, self.load_refuses())
        self.assertEqual(outcome.status, reload.REFUSED)
        self.assertIsNone(outcome.config)
        self.assertIn("unknown option", outcome.message)
        self.assertNotIn("\n", outcome.message)

    def test_a_refused_file_is_remembered_so_it_is_not_reported_every_check(self):
        """The caller keeps the refused checksum: the same broken file is not read again."""
        self.file.write_bytes(b"broken")
        outcome = reload.decide(self.watch, self.load_refuses())
        self.watch.remember(outcome.checksum)
        again = reload.decide(self.watch, self.load_refuses())
        self.assertEqual(again.status, reload.UNCHANGED)
        self.assertEqual(len(self.loaded), 1)

    def test_a_fix_after_a_refusal_is_applied(self):
        """Once the owner corrects the file, its new checksum is noticed and applied."""
        self.file.write_bytes(b"broken")
        self.watch.remember(reload.decide(self.watch, self.load_refuses()).checksum)
        self.file.write_bytes(b"fixed")
        outcome = reload.decide(self.watch, self.load_ok())
        self.assertEqual(outcome.status, reload.RELOADED)

    def test_an_error_that_is_not_a_system_exit_also_refuses(self):
        """Any failure of the loader keeps the old configuration; the daemon must not stop."""
        self.file.write_bytes(b"new")

        def load():
            raise ValueError("bad value\non two lines")

        outcome = reload.decide(self.watch, load)
        self.assertEqual(outcome.status, reload.REFUSED)
        self.assertEqual(outcome.message,
                         "configuration not reloaded, keeping the previous one: "
                         "bad value on two lines")

    def test_a_missing_file_is_refused_without_loading(self):
        """A file that disappeared keeps the old configuration, with a clear message."""
        self.file.unlink()
        outcome = reload.decide(self.watch, self.load_ok())
        self.assertEqual(outcome.status, reload.REFUSED)
        self.assertIsNone(outcome.checksum)
        self.assertIn("not found", outcome.message)
        self.assertEqual(self.loaded, [])

    def test_a_file_that_appears_later_is_loaded(self):
        """A watch started with no file (defaults in use) reloads once the file is created."""
        self.file.unlink()
        self.watch.remember(None)
        self.file.write_bytes(b"created")
        outcome = reload.decide(self.watch, self.load_ok())
        self.assertEqual(outcome.status, reload.RELOADED)


if __name__ == "__main__":
    unittest.main()


class ConfigNoticeTest(unittest.TestCase):
    """An invalid configuration file is shown in the red notice until a valid one is loaded."""

    def setUp(self):
        from dashboard.usb import daemon
        self.daemon = daemon
        self.clock = FakeClock()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.local.json"
        self.file.write_text("{}", encoding="utf-8")
        self.watch = reload.ConfigWatch(self.file, self.clock)
        self.watch.remember(reload.checksum(self.file))
        # The log goes nowhere: the tests check the notice, not the console.
        output = mock.patch("sys.stdout", io.StringIO())
        output.start()
        self.addCleanup(output.stop)

    def test_an_invalid_file_is_shown_in_the_notice_once(self):
        """The text starts with the reason; a second check of the same file does not redraw it."""
        popup = mock.MagicMock()
        reloader = self.daemon.ConfigReloader(self.watch, mock.MagicMock(), None, popup=popup)
        self.clock.now += reload.CHECK_SECONDS + 1
        self.file.write_text("{ not json", encoding="utf-8")
        reloader.poll()
        self.clock.now += reload.CHECK_SECONDS + 1
        reloader.poll()
        popup.show.assert_called_once()
        self.assertTrue(popup.show.call_args[0][0].startswith("Configuration invalid"))

    def test_the_notice_is_removed_once_the_file_is_valid_again(self):
        """Clearing hides the window, and only when a notice was shown."""
        popup = mock.MagicMock()
        reloader = self.daemon.ConfigReloader(self.watch, mock.MagicMock(), None, popup=popup)
        reloader.clear_notice()
        popup.hide.assert_not_called()
        reloader.show_notice("Configuration invalid: x")
        reloader.clear_notice()
        popup.hide.assert_called_once()
