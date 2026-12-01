"""Where the widgets are on the screen: rectangles, overlaps, pushing, free room.

A widget has a fixed size and is drawn in its own image; its position (top-left
corner) comes from the configuration and can be changed in the editor by
dragging it. Functions here work on dictionaries of Box, one per widget id.

This module is pure geometry, with no graphical or hardware code. That is on
purpose: the editor's drag and drop is hard to test, so all of its decisions
(can this widget go there? who must move aside?) are made here, where they can be
covered by unit tests, and the editor only turns mouse events into calls.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from usb_dashboard.catalog import HEIGHT, WIDTH


class Box(NamedTuple):
    """A rectangle on the screen: top-left corner and size.

    Edges are half-open: a box at x=0 of width 10 covers columns 0 to 9, and its
    `right` (10) is the first column after it. Two boxes that merely touch
    (one's right equals the other's x) do not overlap.
    """

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        """The first column after the box."""
        return self.x + self.width

    @property
    def bottom(self) -> int:
        """The first line after the box."""
        return self.y + self.height

    def intersects(self, other: Box) -> bool:
        """Whether the two boxes share at least one pixel."""
        return (self.x < other.right and other.x < self.right
                and self.y < other.bottom and other.y < self.bottom)

    def inside_screen(self) -> bool:
        """Whether the whole box is on the screen."""
        return self.x >= 0 and self.y >= 0 and self.right <= WIDTH and self.bottom <= HEIGHT

    def at(self, x: int, y: int) -> Box:
        """The same box (same size) with its corner at (x, y)."""
        return Box(x, y, self.width, self.height)


def overlaps(boxes: Mapping[str, Box]) -> list[tuple[str, str]]:
    """Pairs of widgets whose rectangles overlap.

    An empty list means the layout is valid. Used by the configuration to refuse
    a file, and by the editor to colour the clashing widgets red.
    """
    names = list(boxes)
    # Each pair once: only the names that come after `a` are paired with it.
    return [(a, b) for index, a in enumerate(names) for b in names[index + 1:]
            if boxes[a].intersects(boxes[b])]


def push(boxes: Mapping[str, Box], moved: str) -> dict[str, Box] | None:
    """Move the widgets that overlap `moved` out of its way.

    Each overlapped widget goes to the nearest free side (right, left, below or
    above) that stays on the screen, and pushes the widgets it now overlaps in
    turn. `moved` itself never moves. Returns the new boxes, or None when there
    is no room for everybody.
    """
    # Work on a copy: the caller's layout is only replaced if the push succeeds,
    # which is what lets the editor show a preview and then cancel it.
    result = dict(boxes)
    # Widgets whose neighbours have still to be checked: the moved one first, then
    # every widget that was pushed (it may now overlap yet another).
    pending = [moved]
    steps = 0
    while pending:
        steps += 1
        if steps > 100:  # a loop of widgets pushing each other
            return None
        pusher_name = pending.pop(0)
        pusher = result[pusher_name]
        for name, box in list(result.items()):
            # The moved widget is the one the user is placing: it is never pushed
            # away, whoever overlaps it.
            if name in (moved, pusher_name) or not pusher.intersects(box):
                continue
            # The four places just beside the pusher, keeping the other coordinate.
            options = [box.at(x, y) for x, y in (
                (pusher.right, box.y), (pusher.x - box.width, box.y),
                (box.x, pusher.bottom), (box.x, pusher.y - box.height))]
            options = [option for option in options if option.inside_screen()]
            if not options:
                return None
            # The smallest displacement, so that widgets move as little as possible.
            result[name] = min(options, key=lambda o: abs(o.x - box.x) + abs(o.y - box.y))
            pending.append(name)
    # Pushing one widget can land it on another that was not in the pusher's way:
    # a final check catches what the cascade could not resolve.
    return None if overlaps(result) else result


def free_spot(boxes: Mapping[str, Box], width: int, height: int) -> tuple[int, int] | None:
    """The first place (top to bottom, left to right) where a widget of this size fits."""
    # Two passes: first on a coarse grid, which gives tidy, aligned positions when
    # there is plenty of room, then pixel by pixel to find a tight fit.
    for step in (5, 1):
        for y in range(0, HEIGHT - height + 1, step):
            for x in range(0, WIDTH - width + 1, step):
                candidate = Box(x, y, width, height)
                if not any(candidate.intersects(box) for box in boxes.values()):
                    return x, y
    return None


def bands(boxes: Mapping[str, Box]) -> list[tuple[int, int]]:
    """Full-width horizontal bands (top, bottom) covering the widgets.

    Widgets that share some lines end up in the same band. The screen is
    updated band by band, since it only handles full-width updates reliably.
    """
    # Each band is a [top, bottom] pair, kept as a list so that it can be extended
    # in place while sweeping.
    merged: list[list[int]] = []
    # Sweep the vertical extents from top to bottom, merging those that overlap.
    for top, bottom in sorted((box.y, box.bottom) for box in boxes.values()):
        if merged and top < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], bottom)
        else:
            merged.append([top, bottom])
    return [(top, bottom) for top, bottom in merged]


# The news feed: the first baseline, the room kept under the last one, and the
# limits of the text. The font only grows by a couple of points over the original
# 14, because that size was already almost right.
HEADLINES_TOP = 38
HEADLINES_BOTTOM_MARGIN = 5
MAX_HEADLINE_FONT = 16
MIN_HEADLINE_FONT = 9
MAX_HEADLINE_SPACING = 22


def headline_metrics(count: int, height: int) -> tuple[int, int]:
    """The (font size, line spacing) that fit `count` headlines in a card `height` high.

    Few headlines get the largest font and generous spacing; many of them are
    squeezed together and the font shrinks with the spacing, so that the last
    baseline always stays inside the card.
    """
    room = height - HEADLINES_BOTTOM_MARGIN - HEADLINES_TOP
    # n lines have n - 1 gaps between their baselines; one line has none to limit.
    spacing = room // (count - 1) if count > 1 else MAX_HEADLINE_SPACING
    spacing = min(spacing, MAX_HEADLINE_SPACING)
    # A font one pixel smaller than the spacing leaves a hairline between lines.
    font = max(MIN_HEADLINE_FONT, min(MAX_HEADLINE_FONT, spacing - 1))
    return font, spacing
