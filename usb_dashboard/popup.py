"""A small always-on-top notice in the top-right corner of the Windows desktop.

This is the window behind connection_alert.py. It stays above the other programs,
never takes the keyboard focus (the user may be typing or playing) and does not
appear in the taskbar.

It must not disturb the program in use, even a full-screen one: a full-screen
program that loses the foreground is often minimised by Windows. The window is
therefore a plain Windows window, created through ctypes (like in
hotkey_listener.py) with the "no activation" style from the very first moment.
tkinter was tried first, and it could not do this: it creates its windows and
activates them on its own before the style can be changed, which took the focus
from the game for an instant. Only windows drawn by the desktop compositor can be
covered: a game in exclusive full-screen mode (not "borderless" or "windowed
full-screen") draws over everything.

A window belongs to the thread that created it, and that thread must read its
messages, so the window has a thread of its own. Other threads only put requests
in a queue; the window thread reads them on a short timer. This module needs a
desktop, so it is left out of the coverage measurement (see .coveragerc); the
logic is tested with a fake Windows API (tests/test_popup.py) and the real window
by an optional functional test (tests/test_popup_functional.py).
"""

from __future__ import annotations

import ctypes
import queue
import threading
from ctypes import wintypes
from types import SimpleNamespace

# How often the window thread looks at its queue, in milliseconds. Short enough
# that the notice appears at once, long enough not to use the processor. The same
# timer keeps the notice above the other windows.
POLL_MS = 200
MARGIN = 16  # pixels between the notice and the screen's edges
PADDING_X, PADDING_Y = 28, 14  # pixels between the text and the notice's edges
# The notice is never narrower than MIN_WIDTH, so that a short message does not give
# a small box that is easy to miss in a corner of a large screen, and never wider
# than MAX_WIDTH: a longer text goes on the next line instead of running across the
# screen, so that the whole message can always be read.
MIN_WIDTH = 460
MAX_WIDTH = 700
# How opaque the notice is, from 0 (invisible) to 1: 0.45 is 55 % transparent. Not
# fully opaque, so that what is under it (a game's score, a window's buttons) can
# still be made out.
OPACITY = 0.45
ALPHA = round(255 * OPACITY)  # the same, in the 0-255 scale that Windows uses
POINT_SIZE = 11  # of the text
BACKGROUND = "#b3261e"  # a red, so that it is not mistaken for another program
# The pairing code's notice: a blue, so that it is never mistaken for a connection
# problem (the red one) and reads as an invitation to act.
PAIRING_BACKGROUND = "#1f5fa8"
FOREGROUND = "#ffffff"
WINDOW_TITLE = "USB Dashboard - connection lost"  # never drawn: names the window for tools and tests
CLASS_NAME = "UsbDashboardNotice"

# Windows constants (winuser.h, wingdi.h).
GWL_EXSTYLE = -20
WS_POPUP = 0x80000000  # no title bar, no border; not visible until shown
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080  # not listed in the taskbar or in Alt+Tab
WS_EX_LAYERED = 0x00080000  # can be semi-transparent (see SetLayeredWindowAttributes)
WS_EX_NOACTIVATE = 0x08000000  # never becomes the active window
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010  # change the window without activating it
SWP_SHOWWINDOW = 0x0040
LWA_ALPHA = 0x00000002  # SetLayeredWindowAttributes: use the alpha value (not a colour key)
SW_HIDE = 0
SM_CXSCREEN = 0  # GetSystemMetrics: width of the primary screen
# Messages that Windows sends to the window (WM_...), by number.
WM_DESTROY = 0x0002  # the window is being removed: end the message loop
WM_PAINT = 0x000F  # part of the window must be drawn again
WM_MOUSEACTIVATE = 0x0021  # a click is about to activate the window: say no
WM_TIMER = 0x0113  # the timer set in run() ticked: look at the queue
MA_NOACTIVATE = 3  # answer to WM_MOUSEACTIVATE: a click does not activate the window
TIMER_ID = 1
# DrawText options: left-aligned, no "&" shortcut underlining (an error message may
# contain one), measure the text instead of drawing it, and go on the next line
# at the edge of the rectangle instead of running past it.
DT_LEFT, DT_NOPREFIX, DT_CALCRECT, DT_WORDBREAK = 0x0000, 0x0800, 0x0400, 0x0010
TRANSPARENT = 1  # text background mode: draw the letters over the colour already there
FW_BOLD = 700
LOGPIXELSY = 90  # GetDeviceCaps: dots per inch of the screen
DEFAULT_CHARSET = 1  # the font's character set: let Windows choose the usual one

LRESULT = ctypes.c_ssize_t
# The type of a window procedure, the function Windows calls with the window's messages.
# WINFUNCTYPE only exists on Windows; the fallback keeps this module importable
# elsewhere, so that its logic can be tested with a fake Windows API.
WNDPROC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    """What Windows needs to know to create windows of one kind.

    Only the window procedure, the program and the class name are filled in here;
    the other fields keep their zero value, which means "nothing special".
    """

    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class PAINTSTRUCT(ctypes.Structure):
    """What BeginPaint fills in when a window must be redrawn."""

    _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
                ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL),
                ("rgbReserved", ctypes.c_byte * 32)]


def colorref(color: str) -> int:
    """Windows' colour number for "#rrggbb": blue, green, red bytes, the other way round."""
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return red | green << 8 | blue << 16


def notice_position(screen_width: int, width: int) -> int:
    """The x of a notice `width` wide that touches the screen's right edge, margin kept."""
    return screen_width - width - MARGIN


def windows_api() -> SimpleNamespace:
    """The Windows libraries used here, with the types of their functions declared.

    Without the declarations, ctypes treats window handles as 32-bit integers and
    can cut a 64-bit handle in half, which makes the calls fail silently.
    """
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    hwnd, uint, int_ = wintypes.HWND, wintypes.UINT, ctypes.c_int
    # One line per function: (library, function, argument types, result type). The
    # types are copied from the Windows documentation; a wrong one does not fail
    # loudly, it makes a call silently do nothing, so they are kept in one table.
    declarations = [
        # The program's own handle: a window class belongs to a program.
        (kernel32, "GetModuleHandleW", (wintypes.LPCWSTR,), wintypes.HMODULE),
        # Creating the window and answering its messages.
        (user32, "RegisterClassW", (ctypes.POINTER(WNDCLASSW),), wintypes.ATOM),
        (user32, "CreateWindowExW",
         (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, int_, int_, int_,
          int_, hwnd, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID), hwnd),
        (user32, "DefWindowProcW", (hwnd, uint, wintypes.WPARAM, wintypes.LPARAM), LRESULT),
        # Showing, placing and hiding. SetWindowPos is the one that can be told not
        # to activate the window (SWP_NOACTIVATE), which ShowWindow cannot do.
        (user32, "SetWindowPos", (hwnd, hwnd, int_, int_, int_, int_, uint), wintypes.BOOL),
        (user32, "ShowWindow", (hwnd, int_), wintypes.BOOL),
        (user32, "SetLayeredWindowAttributes",
         (hwnd, wintypes.COLORREF, ctypes.c_ubyte, wintypes.DWORD), wintypes.BOOL),
        (user32, "SetTimer", (hwnd, ctypes.c_size_t, uint, wintypes.LPVOID), ctypes.c_size_t),
        # The message loop: wait for a message, then hand it to the window procedure.
        (user32, "GetMessageW", (ctypes.POINTER(wintypes.MSG), hwnd, uint, uint), wintypes.BOOL),
        (user32, "TranslateMessage", (ctypes.POINTER(wintypes.MSG),), wintypes.BOOL),
        (user32, "DispatchMessageW", (ctypes.POINTER(wintypes.MSG),), LRESULT),
        (user32, "PostQuitMessage", (int_,), None),
        # Drawing: the device context (hdc) is the surface that text and colours go to.
        (user32, "InvalidateRect", (hwnd, wintypes.LPVOID, wintypes.BOOL), wintypes.BOOL),
        (user32, "GetDC", (hwnd,), wintypes.HDC),
        (user32, "ReleaseDC", (hwnd, wintypes.HDC), int_),
        (user32, "BeginPaint", (hwnd, ctypes.POINTER(PAINTSTRUCT)), wintypes.HDC),
        (user32, "EndPaint", (hwnd, ctypes.POINTER(PAINTSTRUCT)), wintypes.BOOL),
        (user32, "GetClientRect", (hwnd, ctypes.POINTER(wintypes.RECT)), wintypes.BOOL),
        (user32, "FillRect", (wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH), int_),
        (user32, "DrawTextW", (wintypes.HDC, wintypes.LPCWSTR, int_, ctypes.POINTER(wintypes.RECT),
                               uint), int_),
        # The screen's width, to stick the notice to the right edge.
        (user32, "GetSystemMetrics", (int_,), int_),
        # Colours and fonts are objects that must be created, selected into the
        # device context before drawing, and deleted when no longer needed.
        (gdi32, "CreateSolidBrush", (wintypes.COLORREF,), wintypes.HBRUSH),
        (gdi32, "CreateFontW", (int_, int_, int_, int_, int_, wintypes.DWORD, wintypes.DWORD,
                                wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR), wintypes.HFONT),
        (gdi32, "SelectObject", (wintypes.HDC, wintypes.HANDLE), wintypes.HANDLE),
        (gdi32, "SetBkMode", (wintypes.HDC, int_), int_),
        (gdi32, "SetTextColor", (wintypes.HDC, wintypes.COLORREF), wintypes.COLORREF),
        (gdi32, "GetDeviceCaps", (wintypes.HDC, int_), int_),
        (gdi32, "DeleteObject", (wintypes.HANDLE,), wintypes.BOOL),
    ]
    for library, name, argtypes, restype in declarations:
        function = getattr(library, name)
        function.argtypes, function.restype = argtypes, restype
    return SimpleNamespace(user32=user32, gdi32=gdi32, kernel32=kernel32)


class CornerPopup(threading.Thread):
    """The notice window. Call show() and hide() from any thread.

    `api` is the Windows API (see windows_api); tests give a fake one.
    """

    def __init__(self, api: SimpleNamespace | None = None) -> None:
        # A daemon thread: it must never keep the program alive after Ctrl+C.
        super().__init__(name="popup", daemon=True)
        self.api = api
        # Each request is (text, background) for a notice, or None to hide it: the
        # colour travels with the text, so that two kinds of notice never mix.
        self.requests: queue.Queue[tuple[str, str] | None] = queue.Queue()
        # Set by the window thread only: the window's handle, what it says, its
        # background colour and whether it is on screen.
        self.hwnd = None
        self.text = ""
        self.background = BACKGROUND
        self.visible = False
        self.brush = self.font = None

    def show(self, text: str, background: str | None = None) -> None:
        """Display the notice, or change its text if it is already there.

        `background` is the notice's colour ("#rrggbb"); the red of connection
        problems when not given.
        """
        self.requests.put((text, background or BACKGROUND))

    def hide(self) -> None:
        """Remove the notice (None is the queue's way of saying "hide")."""
        self.requests.put(None)

    # -- everything below runs in the window's thread --------------------------

    def run(self) -> None:
        """Create the window (hidden), then handle its messages until the program ends."""
        api = self.api = self.api or windows_api()
        user32, gdi32 = api.user32, api.gdi32
        self.use_background(BACKGROUND)
        # Windows measures fonts in pixels; the text size is in points (1/72 inch),
        # and the number of pixels per inch depends on the screen's scaling.
        screen = user32.GetDC(None)
        height = -round(POINT_SIZE * gdi32.GetDeviceCaps(screen, LOGPIXELSY) / 72)
        user32.ReleaseDC(None, screen)
        self.font = gdi32.CreateFontW(height, 0, 0, 0, FW_BOLD, 0, 0, 0, DEFAULT_CHARSET,
                                      0, 0, 0, 0, "Segoe UI")
        # Kept in an attribute: Windows only holds a pointer to the callback, and
        # Python would free it (and crash at the next message) if nothing else did.
        self.procedure = WNDPROC(self.window_procedure)
        window_class = WNDCLASSW()
        window_class.lpfnWndProc = self.procedure
        window_class.hInstance = api.kernel32.GetModuleHandleW(None)
        window_class.lpszClassName = CLASS_NAME
        user32.RegisterClassW(ctypes.byref(window_class))
        # The styles are given when the window is created, not changed afterwards:
        # that is the whole point of not using tkinter. Without WS_VISIBLE the window
        # starts hidden, so there is no moment when it could take the focus.
        self.hwnd = user32.CreateWindowExW(
            WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED,
            CLASS_NAME, WINDOW_TITLE,
            WS_POPUP, 0, 0, 0, 0, None, None, window_class.hInstance, None)
        # A layered window has no transparency until it is given an opacity: without
        # this call it would not be drawn at all.
        user32.SetLayeredWindowAttributes(self.hwnd, 0, ALPHA, LWA_ALPHA)
        user32.SetTimer(self.hwnd, TIMER_ID, POLL_MS, None)
        self.serve()  # requests made before the window existed
        message = wintypes.MSG()
        # GetMessageW blocks until a message arrives and returns 0 on WM_QUIT and
        # -1 on error; only positive values are real messages.
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        gdi32.DeleteObject(self.brush)
        gdi32.DeleteObject(self.font)

    def window_procedure(self, hwnd, message, wparam, lparam) -> int:
        """Windows calls this with each message for the window."""
        user32 = self.api.user32
        if message == WM_TIMER:
            self.serve()
            return 0
        if message == WM_PAINT:
            self.paint(hwnd)
            return 0
        if message == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE  # a click on the notice must not activate it either
        if message == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def use_background(self, color: str) -> None:
        """Paint the notice in this colour from now on (its brush is remade only on change)."""
        gdi32 = self.api.gdi32
        if self.brush is not None and color == self.background:
            return
        if self.brush is not None:
            gdi32.DeleteObject(self.brush)  # the old colour's brush is no longer used
        self.background = color
        self.brush = gdi32.CreateSolidBrush(colorref(color))

    def serve(self) -> None:
        """Apply the pending requests, then keep a visible notice above the other windows."""
        try:
            while True:
                request = self.requests.get_nowait()
                if request is None:
                    self.api.user32.ShowWindow(self.hwnd, SW_HIDE)
                    self.visible = False
                else:
                    text, background = request
                    self.use_background(background)
                    self.place(text)
        except queue.Empty:
            pass
        if self.visible:
            # A full-screen program started afterwards can end up above the notice:
            # claim the top again at every look, which costs nothing.
            self.api.user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                         SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def place(self, text: str) -> None:
        """Size the window for this text and show it in the corner, without activating it."""
        user32 = self.api.user32
        self.text = text
        width, height = self.measure(text)
        x = notice_position(user32.GetSystemMetrics(SM_CXSCREEN), width)
        # Position, size and topmost in one call, shown without activation: the
        # program in use keeps the foreground.
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, MARGIN, width, height,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW)
        user32.InvalidateRect(self.hwnd, None, True)  # draw the (new) text
        self.visible = True

    def measure(self, text: str) -> tuple[int, int]:
        """The size of the notice for this text: the text's own size plus the padding."""
        user32, gdi32 = self.api.user32, self.api.gdi32
        context = user32.GetDC(self.hwnd)
        previous = gdi32.SelectObject(context, self.font)
        # DT_CALCRECT draws nothing: it only works out the size the text would take.
        # The rectangle given is the widest the text may be: a longer text is wrapped
        # to it, and the height grows with the number of lines.
        rect = wintypes.RECT(0, 0, MAX_WIDTH - 2 * PADDING_X, 0)
        user32.DrawTextW(context, text, -1, ctypes.byref(rect),
                         DT_LEFT | DT_NOPREFIX | DT_WORDBREAK | DT_CALCRECT)
        gdi32.SelectObject(context, previous)
        user32.ReleaseDC(self.hwnd, context)
        width = max(MIN_WIDTH, rect.right - rect.left + 2 * PADDING_X)
        return width, rect.bottom - rect.top + 2 * PADDING_Y

    def paint(self, hwnd) -> None:
        """Draw the background and the text (the window's answer to WM_PAINT)."""
        user32, gdi32 = self.api.user32, self.api.gdi32
        paint = PAINTSTRUCT()
        context = user32.BeginPaint(hwnd, ctypes.byref(paint))
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        user32.FillRect(context, ctypes.byref(rect), self.brush)
        gdi32.SetBkMode(context, TRANSPARENT)
        gdi32.SetTextColor(context, colorref(FOREGROUND))
        previous = gdi32.SelectObject(context, self.font)
        # Move the text away from the edges on all four sides: this is the padding.
        # The right edge matters as much as the others: the text must wrap at the
        # same place as when it was measured, or its last words would be cut off.
        rect.left, rect.top = rect.left + PADDING_X, rect.top + PADDING_Y
        rect.right, rect.bottom = rect.right - PADDING_X, rect.bottom - PADDING_Y
        user32.DrawTextW(context, self.text, -1, ctypes.byref(rect),
                         DT_LEFT | DT_NOPREFIX | DT_WORDBREAK)
        gdi32.SelectObject(context, previous)
        user32.EndPaint(hwnd, ctypes.byref(paint))
