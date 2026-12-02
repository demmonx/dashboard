"""Tests for connection_alert: when the lost-screen notice is shown and hidden."""

import inspect
import unittest

from dashboard.usb import connection_alert
from dashboard.usb.connection_alert import ConnectionAlert


# ConnectionAlert is called by the daemon at every failed attempt (every 5 seconds,
# for as long as the screen is gone), so most of what it must get right is what it
# does NOT do: redraw the window for a repeat, or hide a window that is not there.
# A fake popup that records its calls is enough to check all of that; the real
# window (popup.py) needs a desktop and has its own tests with a fake Windows API.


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

    def test_the_first_failure_shows_the_message(self):
        """The notice says that the screen cannot be reached, and nothing else."""
        self.alert.lost()
        self.assertEqual(self.popup.events, [("show", connection_alert.LOST_TEXT)])

    def test_the_message_is_short_and_has_no_technical_detail(self):
        """No exception text on the desktop: one line, in plain words."""
        self.assertEqual(connection_alert.LOST_TEXT, "Cannot connect to the USB display")
        self.assertNotIn("\n", connection_alert.LOST_TEXT)

    def test_the_exception_cannot_reach_the_notice(self):
        """lost() takes no error message, so that none can end up on the desktop."""
        self.assertEqual(list(inspect.signature(self.alert.lost).parameters), [])

    def test_repeated_failures_do_not_redraw_the_notice(self):
        """The daemon fails every 5 seconds: the window must not flicker."""
        for _ in range(5):
            self.alert.lost()
        self.assertEqual(len(self.popup.events), 1)

    def test_the_notice_is_hidden_once_the_screen_is_back(self):
        """restored() removes the notice, and only once."""
        self.alert.lost()
        self.alert.restored()
        self.alert.restored()
        self.assertEqual([action for action, _ in self.popup.events], ["show", "hide"])

    def test_a_second_loss_shows_the_notice_again(self):
        """After a recovery, the next failure is news again."""
        self.alert.lost()
        self.alert.restored()
        self.alert.lost()
        self.assertEqual([action for action, _ in self.popup.events], ["show", "hide", "show"])


if __name__ == "__main__":
    unittest.main()
