"""Current weather of a city (Open-Meteo, no API key).

The data comes from the network, which can be slow or down, so it is fetched by
a background thread and draw() only shows the last values received. The dashboard
therefore never waits for the network, and a lost connection just leaves the last
known weather on the screen.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request

from usb_dashboard.drawing import fit, fmt, get_font, maybe
from usb_dashboard.palette import ACCENT, CYAN, MUTED, TEXT

from .base import Widget

WEATHER_SECONDS = 600  # weather changes slowly: ask every ten minutes
RETRY_SECONDS = 60  # after a failure, before the data has ever arrived
# "timezone=auto" makes the service choose the time zone from the coordinates,
# so the widget needs no time zone option of its own.
FORECAST_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
    "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m"
    "&timezone=auto"
)
GEOCODING_URL = ("https://geocoding-api.open-meteo.com/v1/search"
                 "?name={name}&count=1&language=en")

# WMO weather codes used by Open-Meteo -> label.
WEATHER_LABELS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Showers", 81: "Showers", 82: "Heavy showers",
    85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}


def _get_json(url: str) -> dict:
    """Fetch a URL and decode its JSON answer; raises OSError on network trouble."""
    # Identify ourselves politely: public APIs ask for it, and some block the
    # default Python user agent.
    request = urllib.request.Request(url, headers={"User-Agent": "usb-dashboard/1.0"})
    # A timeout, or a stalled connection would keep the thread (not the screen)
    # waiting forever.
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read())


class Weather(Widget):
    """Temperature, sky, humidity and wind of one city."""

    type = "weather"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.city = str(options["city"]).strip()
        # Empty coordinates: the city is looked up by its name.
        self.latitude = self._number(options["latitude"])
        self.longitude = self._number(options["longitude"])
        # None until the first answer: draw() shows dashes meanwhile.
        self.temperature: float | None = None
        self.humidity: float | None = None
        self.wind: float | None = None
        # The text shown until data arrives, or for ever if the network is down.
        self.label = "Weather unavailable"
        # A daemon thread dies with the program, so Ctrl+C is not held up by it.
        threading.Thread(target=self._refresh_loop, daemon=True).start()

    @staticmethod
    def _number(text) -> float | None:
        """Read a coordinate (decimal point or comma); None if it is empty."""
        text = str(text).strip().replace(",", ".")
        return float(text) if text else None

    def _refresh_loop(self) -> None:
        """Fetch the weather again and again, in the background thread."""
        while True:
            delay = WEATHER_SECONDS
            try:
                if self.latitude is None or self.longitude is None:
                    self._locate()
                self._fetch()
            except (OSError, ValueError, KeyError, IndexError):
                # Network down, bad answer, unknown city: never kill the thread.
                if self.temperature is None:
                    # Nothing to show yet, so try again soon; once there is
                    # something, the next regular attempt is soon enough.
                    delay = RETRY_SECONDS
            time.sleep(delay)

    def _locate(self) -> None:
        """Find the city's coordinates from its name."""
        url = GEOCODING_URL.format(name=urllib.parse.quote(self.city))
        place = _get_json(url)["results"][0]  # KeyError if the city is unknown
        self.latitude, self.longitude = place["latitude"], place["longitude"]

    def _fetch(self) -> None:
        """Ask for the current weather at the city's coordinates."""
        url = FORECAST_URL.format(latitude=self.latitude, longitude=self.longitude)
        current_weather = _get_json(url)["current"]
        self.temperature = current_weather.get("temperature_2m")
        self.humidity = current_weather.get("relative_humidity_2m")
        self.wind = current_weather.get("wind_speed_10m")
        self.label = WEATHER_LABELS.get(current_weather.get("weather_code"), "—")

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
