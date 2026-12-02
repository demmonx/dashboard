"""Time and date in a time zone.

Several clocks can be shown, each with its own time zone (home, a colleague's
city...). The names of the days and months are kept here, rather than taken from
the locale, because the locale of the machine is not necessarily the language of
the screen.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from usb_dashboard.utils.drawing import get_font
from usb_dashboard.palette import ACCENT, MUTED, TEXT

from .base import Widget

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


class Clock(Widget):
    """The time in large digits, and optionally the weekday and date next to it."""

    type = "clock"

    # Read at every refresh: the time is free to read, and a stale clock or a countdown
    # that ends late would be seen at once.
    update_seconds = 0.0

    def __init__(self, options) -> None:
        super().__init__(options)
        # The time zone was validated when the configuration was loaded.
        self.timezone = ZoneInfo(str(options["timezone"]))
        self.now = datetime.now(self.timezone)

    def update(self) -> None:
        """Read the time in the widget's time zone.

        datetime.now(tz) converts from UTC with the zone's rules, so daylight
        saving changes are handled without any code here.
        """
        self.now = datetime.now(self.timezone)

    def draw(self, draw) -> None:
        """Draw the time, then the date if enabled, then the underline."""
        now = self.now
        # No seconds: the screen is only refreshed every few seconds.
        draw.text((8, 24), now.strftime("%H:%M"), font=get_font(42), fill=TEXT,
                  anchor="lm")
        if self.options["show_date"]:
            # The date goes right after the time, so measure the time's width
            # rather than assume it (digits are not all the same width).
            date_x = 18 + draw.textlength(now.strftime("%H:%M"), font=get_font(42))
            date_font = get_font(13, "SemiCondensed")
            # The weekday in the accent colour, the date in the muted one.
            draw.text((date_x, 9), DAYS[now.weekday()].upper(), font=date_font,
                      fill=ACCENT)
            draw.text((date_x, 25), f"{now.day} {MONTHS[now.month - 1]}".upper(),
                      font=date_font, fill=MUTED)
        draw.rectangle((0, 46, self.size[0], 47), fill=ACCENT)  # underline
