"""Base class of the widgets.

A widget is a small object with two jobs: read some data (update) and draw it
(draw). The daemon calls them in that order, once per refresh. Keeping the two
apart means a widget can be drawn without reading hardware (in tests, by giving
it fake values) and that slow reads never happen in the middle of drawing.
"""

from __future__ import annotations

from PIL import ImageDraw

from usb_dashboard import catalog


class Widget:
    """A part of the screen, with its own data.

    A widget draws itself in its own image of `size` pixels, with (0, 0) at its
    top-left corner; the daemon puts that image where the configuration says.
    Its kind, size and options are described in catalog.py.
    """

    #: Kind of widget: a key of catalog.TYPES.
    type: str

    def __init__(self, options: dict[str, bool | str]) -> None:
        # Complete: the configuration fills in every option of the kind, so
        # subclasses can index options directly without checking.
        self.options = options
        self.id = self.type  # set by widgets.create()
        self.position = (0, 0)  # also set by widgets.create()

    # A property rather than an attribute: the size belongs to the kind (catalog.py)
    # and is the same for every instance, so storing it per widget would only
    # duplicate it.
    @property
    def size(self) -> tuple[int, int]:
        """Width and height in pixels; fixed for a kind, see catalog.py."""
        return catalog.TYPES[self.type].size

    def refresh_seconds(self) -> float | None:
        """How often the widget needs redrawing, if more often than usual; None if not.

        The daemon refreshes every few seconds, which suits figures that change
        slowly. A running timer shows seconds: it asks for one refresh a second, and
        only while it runs, since every refresh costs time on the slow serial link.
        """
        return None

    def update(self) -> None:
        """Read fresh data. Called once per refresh, before draw()."""

    def draw(self, draw: ImageDraw.ImageDraw) -> None:
        """Draw the widget with the data read by update()."""
        raise NotImplementedError
