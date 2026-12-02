"""Weather forecast: the next hours, or the next days, of a city (Open-Meteo).

The forecast comes from the API, which keeps the answer for ten minutes: update()
is cheap, and draw() shows the last answer it got. Each column shows a time (an hour
or a day), the temperature and the chance of rain.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from usb_dashboard import metrics_client
from usb_dashboard.drawing import fmt, get_font
from usb_dashboard.palette import CYAN, LINE, MUTED, TEXT

from .base import Widget

# Why every third hour: six columns of consecutive hours would only show the next
# six hours, and a forecast is most useful for "tonight" or "tomorrow morning".
# Three hours apart, six columns reach eighteen hours ahead at the same width.
HOUR_STEP = 3  # hours between two columns of the hourly forecast
DAY_NAMES = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def local_now(answer: dict, now_utc: datetime | None = None) -> datetime:
    """The current time in the city, from the offset the service gives with its answer.

    Naive (no time zone attached), like the times in the answer, so they compare.
    """
    # The service answers in the city's own time zone ("timezone=auto"), but the
    # computer's clock is in another one: the offset it also gives is what links
    # the two. Without it, "the current hour" would be wrong for a faraway city.
    now_utc = now_utc or datetime.now(timezone.utc)
    offset = timedelta(seconds=answer.get("utc_offset_seconds", 0))
    return (now_utc + offset).replace(tzinfo=None)


def hourly_columns(answer: dict, now: datetime, count: int) -> list[tuple[str, float, float | None]]:
    """(label, temperature, rain %) for `count` columns from the current hour on."""
    # The answer is a set of parallel lists: the same index in "time", in
    # "temperature_2m" and in "precipitation_probability" is the same hour.
    hourly = answer["hourly"]
    times = [datetime.fromisoformat(text) for text in hourly["time"]]
    current = now.replace(minute=0, second=0, microsecond=0)
    # The first hour that is not in the past; the answer starts at midnight.
    start = next((index for index, moment in enumerate(times) if moment >= current), len(times))
    # Walk forward in steps of HOUR_STEP, and stop as soon as there are enough
    # columns: the answer holds two days, more than any column count needs.
    columns = []
    for index in range(start, len(times), HOUR_STEP):
        rain = hourly["precipitation_probability"][index]
        columns.append((f"{times[index].hour:02d}h", hourly["temperature_2m"][index], rain))
        if len(columns) == count:
            break
    return columns


def daily_columns(answer: dict, count: int) -> list[tuple[str, float, float, float | None]]:
    """(label, maximum, minimum, rain %) for `count` days, today first."""
    # Same parallel-lists layout as the hourly answer, one entry per day.
    daily = answer["daily"]
    columns = []
    for index, text in enumerate(daily["time"][:count]):
        # The service gives plain dates ("2026-12-01"); the weekday is worked out here
        # so that the names do not depend on any language setting.
        day = datetime.fromisoformat(text)
        label = "TODAY" if index == 0 else DAY_NAMES[day.weekday()]
        columns.append((label, daily["temperature_2m_max"][index],
                        daily["temperature_2m_min"][index],
                        daily["precipitation_probability_max"][index]))
    return columns


class Forecast(Widget):
    """A row of columns: the time, the temperature, the chance of rain."""

    type = "forecast"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.city = str(options["city"]).strip()
        self.latitude = self._number(options["latitude"])
        self.longitude = self._number(options["longitude"])
        self.daily = options["mode"] == "daily"
        self.count = int(options["count"])
        # The last answer of the service, kept as received: the columns are worked out
        # at draw time, because "the current hour" moves while the answer stays the same.
        self.answer: dict | None = None

    @staticmethod
    def _number(text) -> float | None:
        """Read a coordinate (decimal point or comma); None if it is empty."""
        text = str(text).strip().replace(",", ".")
        return float(text) if text else None

    def update(self) -> None:
        """Ask the API for the forecast; keep the last answer when it gives none."""
        kind = "daily" if self.daily else "hourly"
        if self.latitude is not None and self.longitude is not None:
            answer = metrics_client.default().forecast(kind, latitude=self.latitude,
                                                       longitude=self.longitude)
        else:
            answer = metrics_client.default().forecast(kind, city=self.city)
        if answer is not None:
            self.answer = answer

    def columns(self) -> list[tuple]:
        """The columns to draw, from the last answer (empty before the first one)."""
        if self.answer is None:
            return []
        # The answer comes from outside: a missing list, a null or a malformed date
        # must produce an empty forecast, not an exception in the drawing thread.
        try:
            if self.daily:
                return daily_columns(self.answer, self.count)
            return hourly_columns(self.answer, local_now(self.answer), self.count)
        except (KeyError, IndexError, TypeError, ValueError):
            return []  # an answer of an unexpected shape: nothing rather than a crash

    def draw(self, draw) -> None:
        """Draw the city's name on the left, then one column per hour or day."""
        width, height = self.size
        draw.rectangle((0, 0, width - 1, height - 1), outline=LINE)
        draw.text((8, 6), self.city.upper(), font=get_font(13), fill=MUTED)
        columns = self.columns()
        if not columns:
            draw.text((width // 2, height // 2), "forecast unavailable",
                      font=get_font(13, "SemiCondensed"), fill=MUTED, anchor="mm")
            return
        # The city's name takes the left 90 pixels (it is cut by the card's width for
        # long names); the columns share the rest equally, each centred on its slot.
        left = 90
        step = (width - left - 8) / len(columns)
        label_font, temp_font, small = get_font(12, "SemiCondensed"), get_font(18), get_font(11)
        # A day has a high and a low, so its rows are packed tighter than an hour's:
        # (time, temperature, [low], rain) at these heights.
        rows = (11, 28, 44, 58) if self.daily else (12, 34, None, 54)
        for index, column in enumerate(columns):
            x = round(left + step * (index + 0.5))
            draw.text((x, rows[0]), column[0], font=label_font, fill=MUTED, anchor="mm")
            if self.daily:
                _, high, low, rain = column
                draw.text((x, rows[1]), f"{fmt(high)}°", font=temp_font, fill=CYAN, anchor="mm")
                draw.text((x, rows[2]), f"{fmt(low)}°", font=small, fill=TEXT, anchor="mm")
            else:
                _, temperature, rain = column
                draw.text((x, rows[1]), f"{fmt(temperature)}°", font=temp_font, fill=CYAN,
                          anchor="mm")
            # The chance of rain, dimmed when it is low: it is only news when high.
            if rain is not None:
                draw.text((x, rows[3]), f"{rain:.0f}%", font=small,
                          fill=TEXT if rain >= 50 else MUTED, anchor="mm")
