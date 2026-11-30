"""Small, careful helpers to fetch things from the internet.

Several widgets read the network (weather, forecast, news feeds). They all go
through this module, so that the precautions are written once:

- only http and https addresses are opened: urllib would happily read a local
  file from a "file://" address, and a feed address comes from the configuration;
- the answer is limited in size, so that a huge or endless response cannot eat the
  memory of a program that is meant to run for weeks;
- every request has a timeout and a polite user agent.

Everything here raises OSError (or ValueError for a refused address) on trouble,
which callers treat as "no data this time".
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable

# Identify ourselves politely: public APIs ask for it, and some block the default
# Python user agent.
USER_AGENT = "usb-dashboard/1.0"
# The most we agree to download in one answer. A weather answer or a news feed is a
# few tens of kilobytes; one megabyte leaves a wide margin.
MAX_BYTES = 1_000_000
TIMEOUT_SECONDS = 15
GEOCODING_URL = ("https://geocoding-api.open-meteo.com/v1/search"
                 "?name={name}&count=1&language=en")


def check_url(url: str) -> str:
    """Return the address if it is an http(s) one; raise ValueError otherwise."""
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"only http and https addresses are allowed, not {url!r}")
    return url


def get_bytes(url: str, max_bytes: int = MAX_BYTES) -> bytes:
    """Download an address and return its body (at most `max_bytes` of it).

    Raises ValueError for a forbidden address or an answer that is too big, and
    OSError for network trouble (no connection, timeout, HTTP error).
    """
    # The address is checked before anything is sent: a refused one must not even
    # trigger a connection.
    request = urllib.request.Request(check_url(url), headers={"User-Agent": USER_AGENT})
    # A timeout: a stalled connection would keep a background thread (never the
    # screen) waiting for ever.
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        # Read one byte more than the limit: if it is there, the answer is too big,
        # and we know it without having downloaded the rest.
        body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError(f"the answer from {url!r} is larger than {max_bytes} bytes")
    return body


def get_json(url: str) -> dict:
    """Fetch an address and decode its JSON answer."""
    return json.loads(get_bytes(url))


def locate_city(name: str, fetch: Callable[[str], dict] = get_json) -> tuple[float, float]:
    """The (latitude, longitude) of a city, found by name with Open-Meteo's geocoding.

    `fetch` is the function used to download; it is a parameter so that a caller (or
    a test) can use its own. Raises KeyError or IndexError if the city is unknown.
    """
    place = fetch(GEOCODING_URL.format(name=urllib.parse.quote(name)))["results"][0]
    return place["latitude"], place["longitude"]
