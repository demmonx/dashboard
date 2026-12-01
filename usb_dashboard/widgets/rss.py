"""News feed: the latest headlines of an RSS or Atom feed.

The feed is downloaded by a background thread, every few minutes, and draw() shows
the last headlines received, so the screen never waits for the network.

A feed comes from the internet, so it is treated as untrusted: it is limited in
size (see usb_dashboard.web), it may not declare entities (the classic "billion
laughs" attack, which makes a small XML file expand to gigabytes), and only the
titles are used, as plain text.
"""

from __future__ import annotations

import html
import re
import threading
import time
import xml.etree.ElementTree as ET

from usb_dashboard.drawing import card, fit, get_font
from usb_dashboard.layout import headline_metrics
from usb_dashboard.palette import MUTED, TEXT
from usb_dashboard.web import get_bytes

from .base import Widget

RETRY_SECONDS = 60  # after a failure, before any headline has ever arrived
ATOM = "{http://www.w3.org/2005/Atom}"
TAGS = re.compile(r"<[^>]+>")  # HTML tags that some feeds put in their titles


def clean(text: str | None) -> str:
    """A title as plain text: no tags, entities decoded, white space squeezed."""
    return " ".join(html.unescape(TAGS.sub(" ", text or "")).split())


def title_of(parent: ET.Element, tag: str) -> str:
    """The text of a child element, as plain text; empty if there is none.

    All the text inside is taken, including the text of tags nested in the title
    (some feeds put markup there unescaped): findtext() would stop at the first tag
    and cut the title short.
    """
    element = parent.find(tag)
    return clean("".join(element.itertext())) if element is not None else ""


def parse_feed(data: bytes) -> tuple[str, list[str]]:
    """The (feed title, headlines) of an RSS 2.0 or Atom document, newest first.

    Raises ValueError if the document is not a feed, or if it declares entities.
    """
    # A DOCTYPE is where entities are declared. Real feeds do not need one, so any
    # document with one is refused rather than parsed.
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("feeds with a DOCTYPE or entities are refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"not a valid feed: {error}") from error
    if root.tag == "rss":  # RSS 2.0: <rss><channel><title/><item><title/></item>...
        channel = root.find("channel")
        if channel is None:
            raise ValueError("an RSS feed without a channel")
        title = title_of(channel, "title")
        # Items come newest first by convention in RSS, so the first ones are shown.
        headlines = [title_of(item, "title") for item in channel.findall("item")]
    elif root.tag == ATOM + "feed":  # Atom: <feed><title/><entry><title/></entry>...
        # Atom elements live in a namespace, so every tag name carries its prefix.
        title = title_of(root, ATOM + "title")
        headlines = [title_of(entry, ATOM + "title") for entry in root.findall(ATOM + "entry")]
    else:
        raise ValueError(f"not an RSS or Atom feed (root element {root.tag!r})")
    # Some feeds have items without a title (an image, an ad): drop the empty ones
    # so that they do not take a line on the screen.
    return title, [headline for headline in headlines if headline]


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
        threading.Thread(target=self._refresh_loop, daemon=True).start()

    def _refresh_loop(self) -> None:
        """Download the feed again and again, in the background thread."""
        while True:
            delay = self.refresh
            try:
                self.fetch()
            except (OSError, ValueError):
                # Keep the old headlines; but with none yet, look again soon.
                if not self.headlines:
                    delay = RETRY_SECONDS
            time.sleep(delay)

    def fetch(self) -> None:
        """Download and parse the feed, keeping its title and headlines."""
        self.feed_title, self.headlines = parse_feed(get_bytes(self.url))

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
