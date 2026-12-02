"""What the API fetches from the internet for the browser: news feeds, weather, forecasts.

Each answer is cached for a while, so that several clients (the browser, several
devices) share one download, and a slow or missing network never reaches the client
without a cached value. Errors are not cached: a failed download is asked again at
the next request.

The downloads go through usb_dashboard.api.web (http and https only, size limit, timeout),
and the feeds through usb_dashboard.api.feeds. The functions that download are parameters,
so that the tests give them fake answers.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from usb_dashboard.api import feeds, web

FEED_SECONDS = 300  # headlines change every few minutes at most
WEATHER_SECONDS = 600  # weather changes slowly: the same answer for ten minutes

# Open-Meteo (no key). "timezone=auto": the times are local to the place.
CURRENT_URL = ("https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
               "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m"
               "&timezone=auto")
HOURLY_URL = ("https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
              "&hourly=temperature_2m,precipitation_probability&forecast_days=2&timezone=auto")
DAILY_URL = ("https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
             "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
             "&forecast_days=8&timezone=auto")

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


class UnknownPlace(LookupError):
    """The city name matches no place (the API answers 404)."""


def check_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    """Return the coordinates if they are on the Earth; ValueError otherwise."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("latitude or longitude out of range")
    return latitude, longitude


class Sources:
    """Fetches and caches the feeds, the weather and the forecasts."""

    def __init__(self, get_json: Callable[[str], dict] = web.get_json,
                 get_feed: Callable[[str], tuple[str, list[str]]] = feeds.fetch_feed,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._get_json, self._get_feed, self._clock = get_json, get_feed, clock
        self._lock = threading.Lock()
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._places: dict[str, tuple[float, float]] = {}

    def _cached(self, key: tuple, seconds: float, fetch: Callable[[], object]):
        """The cached value for `key` if it is young enough, else a fresh one."""
        now = self._clock()
        with self._lock:
            hit = self._cache.get(key)
        if hit is not None and now - hit[0] < seconds:
            return hit[1]
        value = fetch()  # outside the lock: a slow download must not block the others
        with self._lock:
            self._cache[key] = (now, value)
        return value

    def feed(self, url: str) -> dict:
        """The title and the headlines of a news feed (OSError or ValueError on trouble)."""
        title, headlines = self._cached(("feed", url), FEED_SECONDS,
                                        lambda: self._get_feed(url))
        return {"title": title, "headlines": headlines}

    def locate(self, city: str) -> tuple[float, float]:
        """The coordinates of a city, found by its name (UnknownPlace if there is none)."""
        key = city.strip().lower()
        if not key:
            raise UnknownPlace("the city name is empty")
        with self._lock:
            hit = self._places.get(key)
        if hit is not None:
            return hit
        try:
            place = web.locate_city(city.strip(), fetch=self._get_json)
        except (KeyError, IndexError) as error:
            raise UnknownPlace(f"unknown city: {city!r}") from error
        with self._lock:
            self._places[key] = place
        return place

    def weather(self, latitude: float, longitude: float) -> dict:
        """The current temperature, humidity, wind and sky of a place."""
        latitude, longitude = check_coordinates(latitude, longitude)

        def fetch():
            current = self._get_json(CURRENT_URL.format(latitude=latitude, longitude=longitude))["current"]
            return {"temperature": current.get("temperature_2m"),
                    "humidity": current.get("relative_humidity_2m"),
                    "wind": current.get("wind_speed_10m"),
                    "label": WEATHER_LABELS.get(current.get("weather_code"), "—")}
        return self._cached(("weather", latitude, longitude), WEATHER_SECONDS, fetch)

    def forecast(self, latitude: float, longitude: float, kind: str) -> dict:
        """The Open-Meteo answer for the next hours ("hourly") or days ("daily")."""
        latitude, longitude = check_coordinates(latitude, longitude)
        template = {"hourly": HOURLY_URL, "daily": DAILY_URL}[kind]
        return self._cached(("forecast", latitude, longitude, kind), WEATHER_SECONDS,
                            lambda: self._get_json(template.format(latitude=latitude,
                                                                   longitude=longitude)))
