"""Tests of the pairing notice: shown while a request waits, updated, and hidden after.

A fake window records what it is asked to show, and a fake clock ends the requests.
"""

import unittest

from usb_dashboard.api import auth, pairing_notice


class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeWindow:
    """Records what the notice shows and hides."""

    def __init__(self):
        self.calls = []

    def show(self, text):
        self.calls.append(("show", text))

    def hide(self):
        self.calls.append(("hide",))


class PairingNoticeTest(unittest.TestCase):
    """PairingNotice.tick(): the window follows the request."""

    def setUp(self):
        """A pairing with a fake clock, and a fake window."""
        self.clock = FakeClock()
        self.pairing = auth.Pairing(clock=self.clock)
        self.window = FakeWindow()
        self.notice = pairing_notice.PairingNotice(self.pairing, self.window.show, self.window.hide)

    def test_nothing_is_shown_without_a_request(self):
        """No request, no window."""
        self.notice.tick()
        self.assertEqual(self.window.calls, [])

    def test_the_code_is_shown_while_the_request_waits(self):
        """The notice gives the code, with a space in the middle, and the device's name."""
        self.pairing.request("phone")
        self.notice.tick()
        code = self.pairing.pending()[0]
        self.assertEqual(self.window.calls, [("show", f"Pairing code for a phone: {code[:3]} {code[3:]}")])

    def test_the_window_is_not_redrawn_at_each_check(self):
        """Checking every second changes nothing until the request changes."""
        self.pairing.request("phone")
        for _ in range(5):
            self.notice.tick()
        self.assertEqual(len(self.window.calls), 1)

    def test_the_notice_goes_when_the_code_is_accepted(self):
        """A success ends the request, so the notice is hidden."""
        self.pairing.request("phone")
        self.notice.tick()
        self.pairing.redeem(self.pairing.pending()[0])
        self.notice.tick()
        self.assertEqual(self.window.calls[-1], ("hide",))

    def test_the_notice_goes_after_two_minutes(self):
        """Nobody answered: the notice goes with the code."""
        self.pairing.request("phone")
        self.notice.tick()
        self.clock.now += auth.REQUEST_SECONDS + 1
        self.notice.tick()
        self.assertEqual(self.window.calls[-1], ("hide",))

    def test_a_new_request_shows_a_new_code(self):
        """After a request ends, the next one is shown in its own right."""
        self.pairing.request("phone")
        self.notice.tick()
        self.clock.now += auth.REQUEST_SECONDS + 1
        self.notice.tick()
        self.pairing.request("tablet")
        self.notice.tick()
        self.assertEqual([call[0] for call in self.window.calls], ["show", "hide", "show"])


if __name__ == "__main__":
    unittest.main()
