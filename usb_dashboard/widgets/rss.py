"""News feed: the latest headlines of an RSS or Atom feed.

The feed is read through the API, which downloads it, checks it and keeps it for five
minutes (see feeds.py for the checks). update() asks for it and draw() shows the last
headlines received, so the screen never waits for the network.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.utils.drawing import card, fit, get_font
# The parsing lives in feeds.py (shared with the metrics API); the names are
# imported here too, so that this module keeps its public names.
from usb_dashboard.api.feeds import ATOM, TAGS, clean, parse_feed, title_of  # noqa: F401
from usb_dashboard.utils.layout import headline_metrics
from usb_dashboard.palette import MUTED, TEXT

from .base import Widget


class Rss(Widget):
    """A title bar and one headline per line."""

    type = "rss"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.url = str(options["url"]).strip()
        self.title_option = str(options["title"]).strip()
        self.count = int(options["count"])
        self.refresh = int(options["refresh_minutes"]) * 60
        # What the last good download gave. They are replaced as a pair, and kept when
        # a later download fails: stale news is better than a blank card.
        self.feed_title = ""
        self.headlines: list[str] = []

    def update(self) -> None:
        """Ask the API for the feed; keep the last headlines when it gives none."""
        feed = metrics_client.default().feed(self.url)
        if feed is not None:
            self.feed_title, self.headlines = feed["title"], list(feed["headlines"])

    def draw(self, draw) -> None:
        """Draw the title bar and the first headlines."""
        width, height = self.size
        # The option wins over the feed's own name, so the user can shorten it.
        title = self.title_option or self.feed_title or "NEWS"
        card(draw, (0, 0, width - 1, height - 1), fit(draw, title.upper(), get_font(13), 300))
        # The text scales with the number of headlines asked for (see layout.py).
        size, spacing = headline_metrics(self.count, height)
        font = get_font(size, "SemiCondensed")
        if not self.headlines:
            draw.text((8, 40), "waiting for the feed…", font=font, fill=MUTED, anchor="ls")
            return
        for index, headline in enumerate(self.headlines[:self.count]):
            y = 38 + index * spacing
            # A bullet, then the headline cut to fit: they are long, the screen is not.
            draw.text((8, y), "•", font=font, fill=MUTED, anchor="ls")
            draw.text((20, y), fit(draw, headline, font, width - 30),
                      font=font, fill=TEXT, anchor="ls")
