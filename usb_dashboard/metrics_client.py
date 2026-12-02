"""Client of the metrics API: how the widgets get the figures.

A widget never reads the hardware: it asks this client, which asks the API (see
metrics_api.py). Every method returns None (or an empty value) when the service
does not answer, and the widget then shows a dash, like a missing sensor: one
unreachable service must never crash the screen.

Two protections keep the screen responsive:

- a short timeout: a dead or stalled service must not hold up a refresh for long;
- a short cache: the widgets of one refresh all ask for the same snapshot, so they
  share one request instead of making six.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections.abc import Callable

# Where the service listens when the daemon is not told otherwise (see metrics_api).
DEFAULT_URL = "http://127.0.0.1:9000"
# The longest a refresh waits for the service. Loopback answers in milliseconds; a
# longer wait means the service is stuck, and the screen must not wait with it.
TIMEOUT_SECONDS = 1.0
# How long an answer is reused: the widgets of one refresh (a few milliseconds
# apart) share it, while the next refresh (seconds later) asks again.
CACHE_SECONDS = 1.0
# The most an answer may weigh. The API's answers are a few kilobytes.
MAX_BYTES = 1_000_000
# After a failure, no request is made for this long. On Windows a closed port can take
# the whole timeout to fail, and a refresh asks for several figures: without this pause
# a dead service would stall every refresh by a timeout per request.
RETRY_SECONDS = 5.0


class MetricsClient:
    """Asks the metrics API for the figures, with a short cache and a timeout."""

    def __init__(self, base_url: str, clock: Callable[[], float] = time.monotonic,
                 report: Callable[[str], None] | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._clock = clock
        # Called when the service goes away or comes back, so that the daemon can log
        # it once (and not at every refresh).
        self._report = report
        self._cache: dict[tuple, tuple[float, dict]] = {}
        self._reachable: bool | None = None  # unknown until the first request
        self._retry_at: float | None = None  # no request before this time, after a failure

    def get(self, path: str, **params) -> dict | None:
        """The JSON answer of a GET request, or None if the service did not give one."""
        key = (path, tuple(sorted(params.items())))
        now = self._clock()
        cached = self._cache.get(key)
        if cached is not None and now - cached[0] < CACHE_SECONDS:
            return cached[1]
        # After a failure, the service is not asked again for a while, whatever the path:
        # one refresh then costs at most one timeout, not one per figure.
        if self._retry_at is not None and now < self._retry_at:
            return None
        query = urllib.parse.urlencode(params)
        url = self.base_url + path + (f"?{query}" if query else "")
        # The daemon runs on the same computer as the service: no session is needed.
        request = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                # One byte more than the limit, so that an oversized answer is seen.
                body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError("the answer is larger than the limit")
            answer = json.loads(body)
        except (OSError, ValueError) as error:  # URLError and HTTPError are OSErrors
            self._retry_at = now + RETRY_SECONDS
            self._set_reachable(False, f"{type(error).__name__}: {error}")
            return None
        self._retry_at = None
        self._set_reachable(True)
        self._cache[key] = (now, answer)
        return answer

    def _set_reachable(self, reachable: bool, detail: str = "") -> None:
        """Remember whether the service answers, and report only the changes."""
        if reachable == self._reachable:
            return
        self._reachable = reachable
        if self._report:
            self._report("metrics service reachable" if reachable else
                         f"metrics service unreachable ({detail}): figures show dashes")

    def metrics(self) -> dict | None:
        """The latest snapshot of every figure (see metrics.Collector.sample_once)."""
        return self.get("/metrics")

    def system(self) -> dict:
        """The facts that do not change (names, base frequency, RAM speed); empty if unknown."""
        return self.get("/system") or {}

    def history(self, metric: str, seconds: int) -> list[float]:
        """The recorded values of a metric over the last `seconds`, oldest first."""
        answer = self.get("/history", metric=metric, seconds=int(seconds))
        return list(answer["values"]) if answer else []

    def disk_percent(self, drive: str) -> float | None:
        """The percent used of a drive ("C:"), or None if it cannot be read."""
        answer = self.get("/disk", drive=drive)
        return answer.get("percent") if answer else None

    def feed(self, url: str) -> dict | None:
        """The title and headlines of a news feed, or None if the service cannot give them."""
        return self.get("/feeds", url=url)

    def weather(self, city: str = "", latitude: float | None = None,
                longitude: float | None = None) -> dict | None:
        """The current weather of a place, by its name or its coordinates; None if unknown."""
        return self.get("/weather", **_place(city, latitude, longitude))

    def forecast(self, kind: str, city: str = "", latitude: float | None = None,
                 longitude: float | None = None) -> dict | None:
        """The forecast ("hourly" or "daily") of a place; None if it cannot be given."""
        return self.get("/forecast", kind=kind, **_place(city, latitude, longitude))


def _place(city: str, latitude: float | None, longitude: float | None) -> dict[str, str]:
    """The query parameters of a place: its name, or its coordinates as text."""
    if city:
        return {"city": city}
    return {"latitude": str(latitude), "longitude": str(longitude)}


# The client the widgets use. The daemon sets it once at start-up (see configure);
# until then the default address is used.
_client: MetricsClient | None = None


def configure(base_url: str, report: Callable[[str], None] | None = None) -> MetricsClient:
    """Point the widgets at a service; returns the new client."""
    global _client
    _client = MetricsClient(base_url, report=report)
    return _client


def default() -> MetricsClient:
    """The client the widgets use."""
    return _client if _client is not None else configure(DEFAULT_URL)
