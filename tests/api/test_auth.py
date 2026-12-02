"""Tests of the access rules: pairing codes, sessions and their expiry.

Every test uses a temporary sessions file and a clock the test moves by hand, so the
project's own api_sessions.json is never read or written, and nothing waits for real time.
"""

import json
import tempfile
import unittest
from pathlib import Path

from usb_dashboard.api import auth


class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


class SessionsTest(unittest.TestCase):
    """Sessions: created by a successful pairing, checked, listed and revoked."""

    def setUp(self):
        """Sessions in a temporary file, on a clock the test moves."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "api_sessions.json"
        self.clock = FakeClock()
        self.sessions = auth.Sessions(self.path, clock=self.clock)

    def test_a_new_session_is_valid(self):
        """The token a device receives opens the API."""
        self.assertTrue(self.sessions.check(self.sessions.create("phone")))

    def test_an_unknown_or_missing_token_is_refused(self):
        """Nothing that was not given out is a session."""
        self.sessions.create("phone")
        self.assertFalse(self.sessions.check("guessed"))
        self.assertFalse(self.sessions.check(None))
        self.assertFalse(self.sessions.check(""))

    def test_a_session_lasts_thirty_days(self):
        """Still valid one day before the end, and not after it."""
        token = self.sessions.create("phone")
        self.clock.now += auth.SESSION_SECONDS - 86_400
        self.assertTrue(self.sessions.check(token))
        self.clock.now += 86_400 + 1
        self.assertFalse(self.sessions.check(token))

    def test_only_a_hash_is_written_to_the_file(self):
        """The token itself is never stored: the file gives no way in."""
        token = self.sessions.create("phone")
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn(token, text)
        self.assertIn("hash", json.loads(text)[next(iter(json.loads(text)))])

    def test_sessions_survive_a_restart(self):
        """A new object reading the same file still knows the device."""
        token = self.sessions.create("tablet")
        self.assertTrue(auth.Sessions(self.path, clock=self.clock).check(token))

    def test_listing_gives_labels_and_dates_but_no_secrets(self):
        """What the computer's Settings page shows."""
        self.sessions.create("phone")
        listing = self.sessions.listing()
        self.assertEqual(listing[0]["label"], "phone")
        self.assertEqual(set(listing[0]), {"id", "label", "created", "expires"})

    def test_revoking_a_session_ends_it(self):
        """A device that is revoked no longer gets in."""
        token = self.sessions.create("phone")
        ident = self.sessions.listing()[0]["id"]
        self.assertTrue(self.sessions.revoke(ident))
        self.assertFalse(self.sessions.check(token))
        self.assertFalse(self.sessions.revoke(ident))

    def test_a_long_label_is_cut(self):
        """The label is shown on the computer: it is kept short."""
        self.sessions.create("x" * 200)
        self.assertLessEqual(len(self.sessions.listing()[0]["label"]), 60)

    def test_an_unreadable_file_means_no_sessions(self):
        """A broken file does not stop the service: the devices pair again."""
        self.path.write_text("{ broken", encoding="utf-8")
        self.assertEqual(auth.Sessions(self.path, clock=self.clock).listing(), [])


class PairingTest(unittest.TestCase):
    """A pairing request: a device asks, the code waits two minutes, one use."""

    def setUp(self):
        """A pairing on a clock the test moves by hand."""
        self.clock = FakeClock()
        self.pairing = auth.Pairing(clock=self.clock)

    def test_a_request_makes_a_six_digit_code_wait(self):
        """The computer shows it: six digits, two minutes, and the device's name."""
        self.assertTrue(self.pairing.request("phone"))
        code, seconds, label = self.pairing.pending()
        self.assertRegex(code, r"^\d{6}$")
        self.assertEqual((seconds, label), (auth.REQUEST_SECONDS, "phone"))

    def test_only_one_request_waits_at_a_time(self):
        """A second device cannot flood the computer while one request waits."""
        self.assertTrue(self.pairing.request("phone"))
        self.assertFalse(self.pairing.request("tablet"))
        self.assertEqual(self.pairing.pending()[2], "phone")

    def test_nothing_waits_without_a_request(self):
        """No request, no code."""
        self.assertIsNone(self.pairing.pending())

    def test_the_right_code_is_accepted_once_and_ends_the_request(self):
        """The device gets its session, and the notice can go."""
        self.pairing.request("phone")
        code = self.pairing.pending()[0]
        self.assertEqual(self.pairing.redeem(code), "phone")
        self.assertIsNone(self.pairing.redeem(code))
        self.assertIsNone(self.pairing.pending())

    def test_spaces_in_the_code_are_ignored(self):
        """"123 456" is the same code, as it is shown on the computer."""
        self.pairing.request("phone")
        code = self.pairing.pending()[0]
        self.assertEqual(self.pairing.redeem(f"{code[:3]} {code[3:]}"), "phone")

    def test_the_code_expires_after_two_minutes(self):
        """After two minutes the notice goes, and a new request is possible."""
        self.pairing.request("phone")
        code = self.pairing.pending()[0]
        self.clock.now += auth.REQUEST_SECONDS + 1
        self.assertIsNone(self.pairing.pending())
        self.assertIsNone(self.pairing.redeem(code))
        self.assertTrue(self.pairing.request("tablet"))

    def test_too_many_wrong_codes_cancel_the_request(self):
        """A guesser loses the request after a few tries, even with the right code after."""
        self.pairing.request("phone")
        code = self.pairing.pending()[0]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(auth.MAX_WRONG_TRIES):
            self.assertIsNone(self.pairing.redeem(wrong))
        self.assertIsNone(self.pairing.redeem(code))

    def test_the_seconds_left_count_down(self):
        """The notice's time is the request's time."""
        self.pairing.request("phone")
        self.clock.now += 50
        self.assertEqual(self.pairing.pending()[1], auth.REQUEST_SECONDS - 50)

    def test_a_long_or_missing_name_is_kept_short(self):
        """The name is shown in the notice: it is cut, or replaced by "device"."""
        self.pairing.request("x" * 200)
        self.assertLessEqual(len(self.pairing.pending()[2]), 40)
        self.clock.now += auth.REQUEST_SECONDS + 1  # the first request has ended
        self.pairing.request("   ")
        self.assertEqual(self.pairing.pending()[2], "device")


class HeaderTest(unittest.TestCase):
    """bearer(): the session in an Authorization header, for scripts."""

    def test_the_bearer_token_is_extracted(self):
        """"Bearer <token>" gives the token."""
        self.assertEqual(auth.bearer("Bearer abc123"), "abc123")

    def test_anything_else_gives_none(self):
        """Other schemes, empty values and a missing header carry no session."""
        for header in (None, "", "Basic abc", "Bearer ", "Bearer    ", "abc123"):
            with self.subTest(header=header):
                self.assertIsNone(auth.bearer(header))


if __name__ == "__main__":
    unittest.main()
