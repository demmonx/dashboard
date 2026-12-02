"""Functional test of popup: opens the real notice window on the Windows desktop.

Unlike test_popup.py (which uses fakes), this one draws a real red notice in the top-right
corner for a few seconds and asks Windows what it did. It is skipped by default,
because project rule 2 says tests must not need the screen: run it by hand on a
Windows desktop with

    $env:USB_DASHBOARD_GUI_TESTS = "1"; python -m unittest tests.test_popup_functional -v

It is safe to run while another program is in use, even a full-screen one: the
notice is designed not to take the focus, and one of the checks is exactly that.
"""

import ctypes
import os
import sys
import time
import unittest
from ctypes import wintypes

from usb_dashboard import popup
from usb_dashboard.connection_alert import ConnectionAlert

ENABLED = sys.platform == "win32" and os.environ.get("USB_DASHBOARD_GUI_TESTS") == "1"
WS_EX_TOPMOST = 0x00000008
SM_CXSCREEN = 0  # GetSystemMetrics: width of the primary screen
TOLERANCE = 2  # pixels: Windows may round positions on scaled displays


def wait_for(condition, seconds=5.0):
    """Poll `condition()` until it is true or the time is up; return its last value.

    A window opens in another thread, so the test cannot look at it right after
    asking: it waits, but never longer than a few seconds, so that a broken popup
    fails the test instead of hanging it.
    """
    deadline = time.monotonic() + seconds
    while True:
        value = condition()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


@unittest.skipUnless(ENABLED, "set USB_DASHBOARD_GUI_TESTS=1 on a Windows desktop to run")
class RealPopupTest(unittest.TestCase):
    """The notice, really shown, checked with the Windows API."""

    @classmethod
    def setUpClass(cls):
        """Start one notice window for the whole class and find its Windows handle."""
        # One window for every check: a window lives for as long as the process, so
        # creating one per test would pile up hidden windows.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        # Handles are 64-bit pointers: declare the types so that ctypes does not
        # cut them to 32 bits (the same reason as in popup.windows_api).
        user32.GetLayeredWindowAttributes.argtypes = (
            wintypes.HWND, ctypes.POINTER(wintypes.COLORREF), ctypes.POINTER(ctypes.c_ubyte),
            ctypes.POINTER(wintypes.DWORD))
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        cls.user32 = user32
        cls.window = popup.CornerPopup()
        cls.window.start()
        cls.alert = ConnectionAlert(cls.window)
        # The window exists (hidden) as soon as its thread has set it up. Its handle
        # is taken from the popup object and not looked up by title: the real daemon,
        # if it is running, has a window with the same title.
        cls.hwnd = wait_for(lambda: cls.window.hwnd)

    def visible(self):
        """Is the notice on screen?"""
        return bool(self.user32.IsWindowVisible(self.hwnd))

    def rect(self):
        """The notice's rectangle on screen."""
        rect = wintypes.RECT()
        self.user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        return rect

    def test_the_window_exists_and_is_hidden_until_requested(self):
        """After start-up there is a window, but nothing is drawn on the desktop."""
        self.assertTrue(self.hwnd, "the popup window was not created")
        self.assertFalse(self.visible())

    def test_lifecycle_show_update_hide(self):
        """Lost: shown top-right without taking the focus. Restored: gone."""
        self.assertTrue(self.hwnd, "the popup window was not created")
        # Whatever happens below, never leave the notice on the user's desktop.
        self.addCleanup(self.alert.restored)

        # Lost: the notice appears.
        self.alert.lost()
        self.assertTrue(wait_for(self.visible), "the notice did not appear")

        # Asked of Windows itself (GetWindowRect), not of our own code: a test that
        # only read back what the code computed could not catch a wrong call.
        # It sits in the top-right corner of the primary screen, margin included.
        rect = self.rect()
        screen_width = self.user32.GetSystemMetrics(SM_CXSCREEN)
        self.assertLessEqual(abs(rect.right - (screen_width - popup.MARGIN)), TOLERANCE)
        self.assertLessEqual(abs(rect.top - popup.MARGIN), TOLERANCE)
        # Wide enough not to be missed, even for a short message.
        self.assertGreaterEqual(rect.right - rect.left, popup.MIN_WIDTH - TOLERANCE)

        # The extended style is read back from the real window, which proves that
        # the flags given at creation were accepted by Windows.
        # It stays above other windows, and is built not to be activated.
        style = self.user32.GetWindowLongPtrW(self.hwnd, popup.GWL_EXSTYLE)
        self.assertTrue(style & WS_EX_TOPMOST, "not topmost")
        self.assertTrue(style & popup.WS_EX_NOACTIVATE, "can be activated")
        self.assertTrue(style & popup.WS_EX_TOOLWINDOW, "would show in the taskbar")

        # It is semi-transparent: Windows reports the opacity that was set.
        self.assertTrue(style & popup.WS_EX_LAYERED, "not a layered window")
        alpha, flags = ctypes.c_ubyte(), wintypes.DWORD()
        self.assertTrue(self.user32.GetLayeredWindowAttributes(
            self.hwnd, None, ctypes.byref(alpha), ctypes.byref(flags)))
        self.assertEqual(alpha.value, popup.ALPHA)
        self.assertTrue(flags.value & popup.LWA_ALPHA)

        # Over a second (several polls, a changed text included) it never becomes
        # the active window: that is what would minimise a full-screen program. The
        # text is changed through the window itself, since the alert has one message.
        self.window.show("Another text")
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            self.assertNotEqual(self.user32.GetForegroundWindow(), self.hwnd,
                                "the notice took the focus")
            time.sleep(0.05)
        self.assertTrue(self.visible())  # still there while the screen is lost

        # A long text is wrapped, not cut or stretched across the screen: the window
        # stays within the maximum width and grows taller. The alert's own message is
        # short, but the window must cope with any text it is given.
        short_height = self.rect().bottom - self.rect().top
        self.window.show("Cannot open COM3: Cannot configure port, something went wrong. "
                         "Original message: PermissionError(13, 'A device attached to the "
                         "system is not functioning.', None, 31)")
        self.assertTrue(wait_for(lambda: self.rect().bottom - self.rect().top > short_height),
                        "the long message was not wrapped onto more lines")
        self.assertLessEqual(self.rect().right - self.rect().left, popup.MAX_WIDTH + TOLERANCE)

        # Hiding goes through the same queue as showing, so it is waited for too.
        # Restored: the notice goes away.
        self.alert.restored()
        self.assertTrue(wait_for(lambda: not self.visible()), "the notice did not disappear")


if __name__ == "__main__":
    unittest.main()
