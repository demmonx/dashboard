"""Current weather of a city, read from the API (which asks Open-Meteo, no API key).

The API keeps the answers for ten minutes, so update() is cheap even though the
dashboard asks at every refresh. A lost connection just leaves the last known weather
on the screen.
"""

from __future__ import annotations

from usb_dashboard import metrics_client
from usb_dashboard.drawing import fit, fmt, get_font, maybe
from usb_dashboard.palette import ACCENT, CYAN, MUTED, TEXT

from .base import Widget


class Weather(Widget):
    """Temperature, sky, humidity and wind of one city."""

    type = "weather"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.city = str(options["city"]).strip()
        # Empty coordinates: the API looks the city up by its name.
        self.latitude = self._number(options["latitude"])
        self.longitude = self._number(options["longitude"])
        # None until the first answer: draw() shows dashes meanwhile.
        self.temperature: float | None = None
        self.humidity: float | None = None
        self.wind: float | None = None
        # The text shown until data arrives, or for ever if the service is down.
        self.label = "Weather unavailable"

    @staticmethod
    def _number(text) -> float | None:
        """Read a coordinate (decimal point or comma); None if it is empty."""
        text = str(text).strip().replace(",", ".")
        return float(text) if text else None

    def update(self) -> None:
        """Ask the API for the weather; keep the last values when it gives none."""
        if self.latitude is not None and self.longitude is not None:
            answer = metrics_client.default().weather(latitude=self.latitude,
                                                      longitude=self.longitude)
        else:
            answer = metrics_client.default().weather(city=self.city)
        if answer is None:
            return  # the service is down, or the city is unknown: keep what is shown
        self.temperature = answer.get("temperature")
        self.humidity = answer.get("humidity")
        self.wind = answer.get("wind")
        self.label = answer.get("label") or "—"

    def draw(self, draw) -> None:
        """Draw the last weather received (dashes until the first answer)."""
        width = self.size[0]
        # Layout, right to left: the big temperature at the right edge, then the
        # sky and the details, both right-aligned against the temperature.
        temp_text = maybe(self.temperature, lambda v: f"{fmt(v)}°")
        draw.text((width - 8, 24), temp_text, font=get_font(36), fill=CYAN, anchor="rm")
        text_right = width - 16 - draw.textlength(temp_text, font=get_font(36))
        draw.text((text_right, 9), self.label.upper(), font=get_font(13), fill=TEXT,
                  anchor="ra")
        # Second line: the city, and optionally humidity and wind after it. Small
        # capitals keep it compact; the separator is a middle dot.
        details = self.city.upper()
        if (self.options["show_details"]
                and self.humidity is not None and self.wind is not None):
            details += f" · {self.humidity:.0f}% · {fmt(self.wind)} km/h"
        font = get_font(13, "SemiCondensed")
        # A long city name must not run past the widget's left edge.
        draw.text((text_right, 25), fit(draw, details, font, int(text_right) - 4),
                  font=font, fill=MUTED, anchor="ra")
        draw.rectangle((0, 46, width, 47), fill=ACCENT)  # underline
