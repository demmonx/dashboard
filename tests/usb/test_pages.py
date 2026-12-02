"""Tests of the page switcher."""

import threading
import unittest

from dashboard.usb.pages import PageSwitcher


class SwitcherTest(unittest.TestCase):
    """The page number and the ways of changing it."""

    def test_starts_on_the_given_page(self):
        """The start page is the one asked for."""
        self.assertEqual(PageSwitcher(3, start=2).index, 2)

    def test_start_wraps_around(self):
        """A start page past the end must not crash the daemon."""
        # A --page number larger than the page count must not crash.
        self.assertEqual(PageSwitcher(3, start=4).index, 1)

    def test_needs_at_least_one_page(self):
        """Zero pages is a programming error, caught early."""
        with self.assertRaises(ValueError):
            PageSwitcher(0)

    def test_next_wraps_around_after_the_last_page(self):
        """Going forward from the last page returns to the first."""
        switcher = PageSwitcher(3, start=2)
        switcher.next()
        self.assertEqual(switcher.index, 0)

    def test_previous_wraps_around_before_the_first_page(self):
        """Going back from the first page reaches the last."""
        switcher = PageSwitcher(3)
        switcher.previous()
        self.assertEqual(switcher.index, 2)

    def test_go_to_a_page(self):
        """A shortcut can jump straight to a page."""
        switcher = PageSwitcher(3)
        switcher.go(2)
        self.assertEqual(switcher.index, 2)

    def test_go_out_of_range_is_ignored(self):
        """A shortcut for a page that no longer exists does nothing."""
        switcher = PageSwitcher(3)
        for index in (-1, 3, 99):
            switcher.go(index)
        self.assertEqual(switcher.index, 0)

    def test_a_single_page_never_changes(self):
        """With one page, flipping pages is a no-op and wakes nobody."""
        switcher = PageSwitcher(1)
        switcher.next()
        switcher.previous()
        self.assertEqual(switcher.index, 0)
        self.assertFalse(switcher.wait(0))


class WaitTest(unittest.TestCase):
    """wait(): sleeping between refreshes without missing a page change."""

    def test_times_out_when_nothing_changes(self):
        """Without a page change the wait lasts the full timeout."""
        self.assertFalse(PageSwitcher(2).wait(0.01))

    def test_a_change_before_the_wait_is_not_lost(self):
        """A key pressed just before the wait still ends it at once."""
        switcher = PageSwitcher(2)
        switcher.next()
        self.assertTrue(switcher.wait(0))
        # The signal is consumed: the next wait times out.
        self.assertFalse(switcher.wait(0))

    def test_going_to_the_current_page_does_not_wake_anyone(self):
        """No change, no redraw."""
        switcher = PageSwitcher(2)
        switcher.go(0)
        self.assertFalse(switcher.wait(0))

    def test_a_change_from_another_thread_ends_the_wait_early(self):
        """The real case: the shortcut thread wakes the sleeping main thread."""
        # This is the real situation: the shortcut thread flips the page while the
        # main thread sleeps between two refreshes.
        switcher = PageSwitcher(2)
        timer = threading.Timer(0.05, switcher.next)
        timer.start()
        self.assertTrue(switcher.wait(5))
        timer.join()
        self.assertEqual(switcher.index, 1)


if __name__ == "__main__":
    unittest.main()
