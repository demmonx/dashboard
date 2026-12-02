"""Tests of the Linux notice: the notify-send and gdbus commands, with a fake runner.

The desktop's notification service is not contacted: each command the notice would
run is recorded, and the replies that notify-send prints (its id) are faked.
"""

import io
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from dashboard.usb import popup_linux


class FakeRunner:
    """Records each command; notify-send answers with an id, gdbus with nothing."""

    def __init__(self, notification_id="42", returncode=0):
        """The id notify-send prints, and its exit status."""
        self.calls = []
        self.notification_id = notification_id
        self.returncode = returncode

    def __call__(self, command, **options):
        """Run one command: record it and return what the real command would print."""
        self.calls.append(command)
        if command[0] == "notify-send":
            return SimpleNamespace(returncode=self.returncode, stdout=f"{self.notification_id}\n")
        return SimpleNamespace(returncode=0, stdout="()\n")


class ShowTest(unittest.TestCase):
    """show(): the notice is sent with the options that keep it on screen."""

    def test_the_first_notice_is_sent_critical_and_persistent(self):
        """Critical urgency, expire time 0 (never), printed id, and the text."""
        runner = FakeRunner()
        popup = popup_linux.CornerPopup(run=runner)
        popup.show("Screen unplugged")
        command = runner.calls[0]
        self.assertEqual(command[0], "notify-send")
        self.assertIn("--print-id", command)
        self.assertIn("--urgency=critical", command)
        self.assertIn("--expire-time=0", command)
        self.assertEqual(command[-2:], [popup_linux.TITLE, "Screen unplugged"])
        self.assertFalse(any(part.startswith("--replace-id") for part in command))

    def test_the_next_text_replaces_the_same_notice(self):
        """Once the id is known, the next show replaces that notice."""
        runner = FakeRunner(notification_id="42")
        popup = popup_linux.CornerPopup(run=runner)
        popup.show("first")
        popup.show("second")
        self.assertIn("--replace-id=42", runner.calls[1])
        self.assertEqual(runner.calls[1][-1], "second")

    def test_the_colour_is_not_sent(self):
        """The background argument is ignored: the notification has no colour setting."""
        runner = FakeRunner()
        popup_linux.CornerPopup(run=runner).show("code", popup_linux.PAIRING_BACKGROUND)
        self.assertNotIn(popup_linux.PAIRING_BACKGROUND, runner.calls[0])

    def test_a_refused_notice_keeps_no_id(self):
        """A failed notify-send gives no id, so the next show starts a new notice."""
        runner = FakeRunner(returncode=1)
        popup = popup_linux.CornerPopup(run=runner)
        popup.show("first")
        popup.show("second")
        self.assertFalse(any(part.startswith("--replace-id") for part in runner.calls[1]))

    def test_a_missing_notify_send_is_reported_once(self):
        """No notify-send: a warning on stderr, once, and no exception."""
        run = mock.Mock(side_effect=FileNotFoundError("notify-send"))
        popup = popup_linux.CornerPopup(run=run)
        with mock.patch("sys.stderr", new=io.StringIO()) as errors:
            popup.show("first")
            popup.show("second")
        self.assertEqual(errors.getvalue().count("warning:"), 1)
        self.assertIn("notify-send", errors.getvalue())

    def test_start_has_nothing_to_do(self):
        """start() exists for the same interface as the Windows window, and runs nothing."""
        runner = FakeRunner()
        popup_linux.CornerPopup(run=runner).start()
        self.assertEqual(runner.calls, [])


class HideTest(unittest.TestCase):
    """hide(): the notice on screen is closed through the notification service."""

    def test_the_notice_is_closed_by_its_id(self):
        """gdbus calls CloseNotification with the id that was shown."""
        runner = FakeRunner(notification_id="42")
        popup = popup_linux.CornerPopup(run=runner)
        popup.show("text")
        popup.hide()
        command = runner.calls[-1]
        self.assertEqual(command[0], "gdbus")
        self.assertIn(f"{popup_linux.SERVICE}.CloseNotification", command)
        self.assertEqual(command[-1], "42")

    def test_hiding_twice_or_without_a_notice_does_nothing(self):
        """Nothing is on screen: no command is run."""
        runner = FakeRunner()
        popup = popup_linux.CornerPopup(run=runner)
        popup.hide()
        popup.show("text")
        popup.hide()
        popup.hide()
        self.assertEqual([command[0] for command in runner.calls], ["notify-send", "gdbus"])

    def test_a_failed_close_still_forgets_the_notice(self):
        """Even when gdbus fails, the next show starts a fresh notice (no stale id)."""
        runner = FakeRunner(notification_id="42")
        popup = popup_linux.CornerPopup(run=runner)
        popup.show("text")
        broken = mock.Mock(side_effect=subprocess.SubprocessError("bus gone"))
        popup._run = broken
        with mock.patch("sys.stderr", new=io.StringIO()):
            popup.hide()
        popup._run = runner
        popup.show("again")
        self.assertFalse(any(part.startswith("--replace-id") for part in runner.calls[-1]))


if __name__ == "__main__":
    unittest.main()
