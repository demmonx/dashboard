"""Tests for popup: the notice window must never take the focus.

The real window needs a desktop, so the Windows API is replaced by a fake that
records every call. What is checked is the contract that keeps a full-screen
program in front: the window is created hidden and already marked "no activation",
and it is shown and raised only with SWP_NOACTIVATE. The real window is checked
by tests/test_popup_functional.py (optional, it opens a window on the desktop).
"""

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from usb_dashboard import popup

HWND = 200  # what the fake CreateWindowExW() returns
WS_VISIBLE = 0x10000000  # the style flag that would show a window as soon as it exists


# Why a fake and not the real Windows: a real window would appear on the desktop of
# whoever runs the tests (and could take the focus from them, which is the very thing
# these tests guard against). MagicMock records every call, in order, which is all
# that is needed to check how the window is created, shown, raised and hidden.


class PopupTest(unittest.TestCase):
    """CornerPopup with a fake Windows API."""

    def setUp(self):
        """A fake API whose window has a fixed size, on a 1920-pixel-wide screen."""
        self.api = SimpleNamespace(user32=mock.MagicMock(), gdi32=mock.MagicMock(),
                                   kernel32=mock.MagicMock())
        user32 = self.api.user32
        user32.CreateWindowExW.return_value = HWND
        user32.GetMessageW.return_value = 0  # WM_QUIT at once: the message loop ends
        user32.GetSystemMetrics.return_value = 1920
        self.api.gdi32.GetDeviceCaps.return_value = 96
        # The program's handle goes into a C structure, which only takes a real number.
        self.api.kernel32.GetModuleHandleW.return_value = 4096
        # The text size comes from the screen's fonts: fix it, to check the placement.
        patcher = mock.patch.object(popup.CornerPopup, "measure", return_value=(300, 80))
        patcher.start()
        self.addCleanup(patcher.stop)

    # run() is the body of the window thread. The tests call it directly in the test's
    # own thread: with the fake API its message loop ends at once, so nothing blocks
    # and nothing needs real threads or sleeping.

    def start(self, *requests):
        """Queue the requests ("text" to show in red, None to hide), then run the window's body."""
        window = popup.CornerPopup(self.api)
        for request in requests:
            if isinstance(request, str):
                request = (request, popup.BACKGROUND)
            window.requests.put(request)
        window.run()
        return window

    # SetWindowPos is the only call that places or shows the window, so its call list
    # tells the whole story of what the user would see on the desktop.

    def position_calls(self):
        """The calls to SetWindowPos: every change of the window's place or visibility."""
        return self.api.user32.SetWindowPos.call_args_list

    # -- the public interface --------------------------------------------------

    def test_show_and_hide_only_queue_a_request(self):
        """Other threads never touch the window: they leave a message in the queue."""
        window = popup.CornerPopup(self.api)
        window.show("lost")
        window.hide()
        self.assertEqual([window.requests.get_nowait(), window.requests.get_nowait()],
                         [("lost", popup.BACKGROUND), None])

    def test_the_thread_does_not_keep_the_program_alive(self):
        """A daemon thread: Ctrl+C must not wait for the window."""
        self.assertTrue(popup.CornerPopup(self.api).daemon)

    # -- no activation, ever ---------------------------------------------------

    def test_the_window_is_created_with_the_no_activation_style(self):
        """The style is given at creation: there is no moment when it could be activated."""
        self.start()
        extended, _, _, style = self.api.user32.CreateWindowExW.call_args[0][:4]
        self.assertTrue(extended & popup.WS_EX_NOACTIVATE)
        self.assertTrue(extended & popup.WS_EX_TOOLWINDOW)  # not in the taskbar
        self.assertTrue(extended & popup.WS_EX_TOPMOST)
        self.assertTrue(extended & popup.WS_EX_LAYERED)  # can be semi-transparent
        self.assertFalse(style & WS_VISIBLE)  # created hidden

    def test_the_window_is_semi_transparent(self):
        """Without this call a layered window would not be drawn at all."""
        self.start()
        self.api.user32.SetLayeredWindowAttributes.assert_called_once_with(
            HWND, 0, popup.ALPHA, popup.LWA_ALPHA)
        # Readable (not too faint) and see-through (not fully opaque).
        self.assertTrue(100 < popup.ALPHA < 255)

    def test_the_window_has_a_title_for_tools(self):
        """The title is never drawn, but names the window (the functional test uses it)."""
        self.start()
        self.assertEqual(self.api.user32.CreateWindowExW.call_args[0][2], popup.WINDOW_TITLE)

    def test_nothing_is_shown_at_start_up(self):
        """With no request, Windows is never asked to show the window."""
        self.start()
        self.assertEqual(self.position_calls(), [])
        self.api.user32.ShowWindow.assert_not_called()

    def test_the_only_ShowWindow_call_ever_made_hides(self):
        """ShowWindow with anything but SW_HIDE could activate the window."""
        self.start("lost", None, "lost again", None)
        for call in self.api.user32.ShowWindow.call_args_list:
            self.assertEqual(call[0], (HWND, popup.SW_HIDE))

    def test_every_call_that_shows_or_moves_the_window_avoids_activation(self):
        """SWP_NOACTIVATE in every SetWindowPos: the one that matters for full-screen programs."""
        window = self.start("lost", "another text")
        window.serve()  # the periodic "stay on top" call
        self.assertGreaterEqual(len(self.position_calls()), 3)
        for call in self.position_calls():
            self.assertTrue(call[0][6] & popup.SWP_NOACTIVATE)

    def test_a_click_does_not_activate_the_window(self):
        """WM_MOUSEACTIVATE is answered "do not activate"."""
        window = self.start()
        self.assertEqual(window.window_procedure(HWND, popup.WM_MOUSEACTIVATE, 0, 0),
                         popup.MA_NOACTIVATE)

    # -- showing, updating, hiding ---------------------------------------------

    def test_showing_places_the_window_in_the_top_right_corner(self):
        """Right edge minus the margin, top margin, at its own size, topmost."""
        self.start("lost")
        self.assertEqual(self.position_calls()[0], mock.call(
            HWND, popup.HWND_TOPMOST, 1920 - 300 - popup.MARGIN, popup.MARGIN, 300, 80,
            popup.SWP_NOACTIVATE | popup.SWP_SHOWWINDOW))

    def test_showing_asks_for_a_redraw_with_the_new_text(self):
        """The text is kept for WM_PAINT, and the window is invalidated so that it is drawn."""
        window = self.start("first")
        self.assertEqual(window.text, "first")
        self.api.user32.InvalidateRect.assert_called_with(HWND, None, True)
        window.show("second")
        window.serve()
        self.assertEqual(window.text, "second")

    def test_the_window_claims_the_top_again_while_it_is_shown(self):
        """A full-screen program started later could cover it: each look raises it again."""
        self.start("lost")
        last = self.position_calls()[-1][0]
        self.assertEqual(last[1], popup.HWND_TOPMOST)
        self.assertEqual(last[6], popup.SWP_NOMOVE | popup.SWP_NOSIZE | popup.SWP_NOACTIVATE)

    def test_hiding_removes_the_window_and_it_is_no_longer_raised(self):
        """ShowWindow(SW_HIDE); afterwards a look at the queue leaves the window alone."""
        window = self.start("lost", None)
        self.api.user32.ShowWindow.assert_called_once_with(HWND, popup.SW_HIDE)
        self.assertFalse(window.visible)
        before = len(self.position_calls())
        window.serve()
        self.assertEqual(len(self.position_calls()), before)

    def test_the_timer_serves_requests_made_after_start_up(self):
        """A request arriving later is handled on the next WM_TIMER."""
        window = self.start()
        window.show("late")
        self.assertEqual(self.position_calls(), [])
        window.window_procedure(HWND, popup.WM_TIMER, popup.TIMER_ID, 0)
        self.assertTrue(window.visible)
        self.assertEqual(len(self.position_calls()), 2)  # placed, then raised

    # -- the window's messages -------------------------------------------------

    def test_painting_fills_the_background_then_draws_the_text(self):
        """WM_PAINT: background colour, text in the foreground colour, painting ended."""
        window = self.start("lost")
        window.window_procedure(HWND, popup.WM_PAINT, 0, 0)
        self.api.user32.FillRect.assert_called_once()
        self.api.gdi32.SetTextColor.assert_called_once_with(
            self.api.user32.BeginPaint.return_value, popup.colorref(popup.FOREGROUND))
        self.assertEqual(self.api.user32.DrawTextW.call_args[0][1], "lost")
        self.api.user32.EndPaint.assert_called_once()

    def test_destroying_the_window_ends_the_message_loop(self):
        """WM_DESTROY posts the quit message that makes GetMessageW return 0."""
        window = self.start()
        window.window_procedure(HWND, popup.WM_DESTROY, 0, 0)
        self.api.user32.PostQuitMessage.assert_called_once_with(0)

    def test_other_messages_get_windows_default_handling(self):
        """Anything not handled here goes to DefWindowProcW, and its answer is returned."""
        window = self.start()
        self.api.user32.DefWindowProcW.return_value = 42
        self.assertEqual(window.window_procedure(HWND, 0x9999, 1, 2), 42)
        self.api.user32.DefWindowProcW.assert_called_once_with(HWND, 0x9999, 1, 2)


# The functions below need neither a window nor the fake API's recorded calls: they
# are plain arithmetic, but a wrong colour byte order or a wrong margin would only
# show on the user's desktop, so they are pinned down here.

    # -- colours ---------------------------------------------------------------

    def brushes(self):
        """The colours the window's brushes were made with, in order."""
        return [call[0][0] for call in self.api.gdi32.CreateSolidBrush.call_args_list]

    def test_a_notice_is_red_unless_told_otherwise(self):
        """Connection problems keep the red: show() without a colour paints it red."""
        window = popup.CornerPopup(self.api)
        window.show("lost")
        self.assertEqual(window.requests.get_nowait(), ("lost", popup.BACKGROUND))

    def test_the_pairing_notice_is_blue(self):
        """A pairing code is painted with the blue of PAIRING_BACKGROUND, not the red."""
        self.assertNotEqual(popup.PAIRING_BACKGROUND, popup.BACKGROUND)
        self.start(("Pairing code for a phone: 123 456", popup.PAIRING_BACKGROUND))
        # The window starts red, then the pairing request makes the blue brush the one in use.
        self.assertEqual(self.brushes()[-1], popup.colorref(popup.PAIRING_BACKGROUND))

    def test_a_blue_blue_colour_is_a_real_blue(self):
        """The blue has more blue than red or green: it reads as blue, not as grey."""
        red, green, blue = (int(popup.PAIRING_BACKGROUND[i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(blue > red and blue > green)

    def test_the_colour_of_a_notice_is_painted_when_it_is_shown(self):
        """A red notice then a blue one: each is painted in its own colour, in order."""
        window = self.start(("lost", popup.BACKGROUND),
                            ("code", popup.PAIRING_BACKGROUND))
        self.assertEqual(self.brushes(), [popup.colorref(popup.BACKGROUND),
                                          popup.colorref(popup.PAIRING_BACKGROUND)])
        self.assertEqual(window.background, popup.PAIRING_BACKGROUND)

    def test_the_old_brush_is_deleted_when_the_colour_changes(self):
        """No brush is leaked: the replaced one goes, the one in use stays."""
        # Distinct handles, so that the test can tell the brushes apart.
        self.api.gdi32.CreateSolidBrush.side_effect = [101, 102]
        self.start(("lost", popup.BACKGROUND), ("code", popup.PAIRING_BACKGROUND))
        deleted = [call[0][0] for call in self.api.gdi32.DeleteObject.call_args_list]
        # The red brush goes as soon as the blue notice replaces it; the blue one is
        # deleted when the window thread ends.
        self.assertEqual(deleted[0], 101)
        self.assertIn(102, deleted)

    def test_the_same_colour_is_not_remade(self):
        """Two notices in the same colour share one brush (no work per request)."""
        self.start("first", "second")
        self.assertEqual(self.brushes(), [popup.colorref(popup.BACKGROUND)])


class HelpersTest(unittest.TestCase):
    """The small functions that need no window."""

    def test_colorref_puts_blue_in_the_high_byte(self):
        """Windows colours are 0x00BBGGRR, not the usual RRGGBB."""
        self.assertEqual(popup.colorref("#b3261e"), 0x1E26B3)
        self.assertEqual(popup.colorref("#ffffff"), 0xFFFFFF)
        self.assertEqual(popup.colorref("#000000"), 0)

    def test_the_notice_touches_the_right_edge_minus_the_margin(self):
        """x = screen width - notice width - margin."""
        self.assertEqual(popup.notice_position(1920, 300), 1920 - 300 - popup.MARGIN)

    def test_measuring_gives_back_the_device_context(self):
        """The device context taken to measure the text is always released."""
        api = SimpleNamespace(user32=mock.MagicMock(), gdi32=mock.MagicMock(),
                              kernel32=mock.MagicMock())
        window = popup.CornerPopup(api)
        window.hwnd = HWND
        window.measure("lost")
        api.user32.ReleaseDC.assert_called_once_with(HWND, api.user32.GetDC.return_value)

    def test_the_transparency_is_at_least_half(self):
        """The notice is see-through: at most 50 % opaque, yet not (almost) invisible."""
        self.assertLessEqual(popup.OPACITY, 0.5)
        self.assertGreaterEqual(popup.OPACITY, 0.2)
        self.assertEqual(popup.ALPHA, round(255 * popup.OPACITY))


class MeasureTest(unittest.TestCase):
    """measure() with a text of a given width."""

    def measured(self, text_width):
        """The notice's size for a text `text_width` pixels wide and 40 high."""
        api = SimpleNamespace(user32=mock.MagicMock(), gdi32=mock.MagicMock(),
                              kernel32=mock.MagicMock())

        def draw_text(context, text, count, rect, options):
            """The fake DrawTextW fills in the size, as DT_CALCRECT does."""
            rect._obj.right, rect._obj.bottom = text_width, 40
            return 40

        api.user32.DrawTextW.side_effect = draw_text
        window = popup.CornerPopup(api)
        window.hwnd = HWND
        return window.measure("text")

    def test_the_text_is_measured_wrapped_to_the_maximum_width(self):
        """A long message goes on the next line, so that it can be read in full."""
        api = SimpleNamespace(user32=mock.MagicMock(), gdi32=mock.MagicMock(),
                              kernel32=mock.MagicMock())
        seen = []

        def draw_text(context, text, count, rect, options):
            """Remember the rectangle and options as they were when the call was made."""
            seen.append((rect._obj.right, options))
            return 0

        api.user32.DrawTextW.side_effect = draw_text
        window = popup.CornerPopup(api)
        window.hwnd = HWND
        window.measure("a long message")
        right, options = seen[0]
        self.assertEqual(right, popup.MAX_WIDTH - 2 * popup.PADDING_X)
        self.assertTrue(options & popup.DT_WORDBREAK)
        self.assertTrue(options & popup.DT_CALCRECT)

    def test_the_notice_never_gets_wider_than_the_maximum(self):
        """Windows wraps at the rectangle given, so the window stays within MAX_WIDTH."""
        # A text that fills the whole rectangle given (what wrapping produces).
        full = popup.MAX_WIDTH - 2 * popup.PADDING_X
        self.assertEqual(self.measured(full)[0], popup.MAX_WIDTH)

    def test_painting_wraps_at_the_same_place_as_measuring(self):
        """Padding on the right too: otherwise the last words of a line would be cut off."""
        api = SimpleNamespace(user32=mock.MagicMock(), gdi32=mock.MagicMock(),
                              kernel32=mock.MagicMock())
        seen = []

        def client_rect(hwnd, rect):
            """The window is 500 x 100 inside."""
            rect._obj.right, rect._obj.bottom = 500, 100
            return True

        def draw_text(context, text, count, rect, options):
            """Remember the rectangle the text is drawn in, and the options."""
            seen.append((rect._obj.left, rect._obj.top, rect._obj.right, rect._obj.bottom, options))
            return 0

        api.user32.GetClientRect.side_effect = client_rect
        api.user32.DrawTextW.side_effect = draw_text
        window = popup.CornerPopup(api)
        window.text = "some text"
        window.paint(HWND)
        left, top, right, bottom, options = seen[0]
        self.assertEqual((left, top, right, bottom),
                         (popup.PADDING_X, popup.PADDING_Y,
                          500 - popup.PADDING_X, 100 - popup.PADDING_Y))
        self.assertTrue(options & popup.DT_WORDBREAK)

    def test_a_long_text_makes_a_wider_notice_than_the_minimum(self):
        """The minimum width only helps short messages."""
        width, height = self.measured(600)
        self.assertEqual(width, 600 + 2 * popup.PADDING_X)
        self.assertEqual(height, 40 + 2 * popup.PADDING_Y)

    def test_a_short_text_is_widened_to_the_minimum(self):
        """A narrow text still gets a notice of the minimum width."""
        self.assertEqual(self.measured(50)[0], popup.MIN_WIDTH)


@unittest.skipUnless(sys.platform == "win32", "needs the Windows libraries")
class WindowsApiTest(unittest.TestCase):
    """windows_api(): the real libraries, with the types the 64-bit handles need."""

    def test_the_functions_are_declared(self):
        """Without declared types, a 64-bit window handle is cut to 32 bits."""
        api = popup.windows_api()
        for library, name in ((api.user32, "CreateWindowExW"), (api.user32, "SetWindowPos"),
                              (api.user32, "DefWindowProcW"), (api.gdi32, "SelectObject"),
                              (api.kernel32, "GetModuleHandleW")):
            self.assertIsNotNone(getattr(library, name).argtypes, name)


if __name__ == "__main__":
    unittest.main()
