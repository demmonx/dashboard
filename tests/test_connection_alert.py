"""Tests for connection_alert: when the lost-screen notice is shown and hidden."""

import unittest

from usb_dashboard import connection_alert
from usb_dashboard.connection_alert import ConnectionAlert


# ConnectionAlert is called by the daemon at every failed attempt (every 5 seconds,
# for as long as the screen is gone), so most of what it must get right is what it
# does NOT do: redraw the window for a repeat, or hide a window that is not there.
# A fake popup that records its calls is enough to check all of that; the real
# window (popup.py) needs a desktop and has its own tests with a fake tkinter.


class FakePopup:
    """Records what it is asked to do instead of opening a window."""

    def __init__(self):
        self.events = []

    def show(self, text):
        self.events.append(("show", text))

    def hide(self):
        self.events.append(("hide", None))


class ConnectionAlertTest(unittest.TestCase):
    """The notice appears on the first failure and stays until the screen is back."""

    def setUp(self):
        # A fresh alert for each test: it remembers the text on display, so sharing
        # one between tests would make them depend on their order.
        self.popup = FakePopup()
        self.alert = ConnectionAlert(self.popup)

    def test_nothing_is_shown_while_all_is_well(self):
        """A screen that works never triggers the notice, not even on restored()."""
        self.alert.restored()
        self.assertEqual(self.popup.events, [])

    def test_the_first_failure_shows_the_notice(self):
        """The text says the connection was lost and carries the reason."""
        self.alert.lost("Write timeout")
        self.assertEqual(len(self.popup.events), 1)
        action, text = self.popup.events[0]
        self.assertEqual(action, "show")
        self.assertIn(connection_alert.LOST_TEXT, text)
        self.assertIn("Write timeout", text)

    def test_a_notice_without_a_reason_still_says_what_happened(self):
        """An empty reason leaves no blank line in the middle of the text."""
        self.alert.lost()
        self.assertEqual(self.popup.events[0][1],
                         f"{connection_alert.LOST_TEXT}\n{connection_alert.RETRY_TEXT}")

    def test_repeated_failures_do_not_redraw_the_notice(self):
        """The daemon fails every 5 seconds: the window must not flicker."""
        for _ in range(5):
            self.alert.lost("busy")
        self.assertEqual(len(self.popup.events), 1)

    def test_a_new_reason_updates_the_notice(self):
        """When the cause changes (busy, then not found) the text follows."""
        self.alert.lost("busy")
        self.alert.lost("not found")
        self.assertEqual([action for action, _ in self.popup.events], ["show", "show"])
        self.assertIn("not found", self.popup.events[1][1])

    def test_a_long_reason_is_cut(self):
        """Windows error messages are long; the notice must stay small."""
        # 500 characters: far longer than any limit, so that the test does not depend
        # on the exact value of MAX_REASON.
        self.alert.lost("x" * 500)
        text = self.popup.events[0][1]
        self.assertLessEqual(max(len(line) for line in text.splitlines()),
                             connection_alert.MAX_REASON)
        self.assertIn("...", text)

    def test_a_typical_windows_error_is_shown_in_full(self):
        """The message seen in practice (about 170 characters) must be readable to the end."""
        message = ("Cannot open COM3: Cannot configure port, something went wrong. Original "
                   "message: PermissionError(13, 'A device attached to the system is not "
                   "functioning.', None, 31)")
        self.assertGreater(len(message), 150)
        self.alert.lost(message)
        self.assertIn(message, self.popup.events[0][1])

    def test_the_notice_is_hidden_once_the_screen_is_back(self):
        """restored() removes the notice, and only once."""
        self.alert.lost("busy")
        self.alert.restored()
        self.alert.restored()
        self.assertEqual([action for action, _ in self.popup.events], ["show", "hide"])

    def test_a_second_loss_shows_the_notice_again(self):
        """After a recovery, the next failure is news again."""
        self.alert.lost("busy")
        self.alert.restored()
        self.alert.lost("busy")
        self.assertEqual([action for action, _ in self.popup.events], ["show", "hide", "show"])


if __name__ == "__main__":
    unittest.main()
