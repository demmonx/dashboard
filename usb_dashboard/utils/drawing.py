"""Drawing helpers shared by the widgets: fonts, cards, bars, number formats.

Everything takes a Pillow ImageDraw and coordinates local to the widget's own
image, so the helpers work wherever the widget is placed on the screen.

The look is deliberately small and plain: the screen is 480 x 320 pixels, read
from a distance, so there are few font sizes, high-contrast colours (from
palette.py) and thin bars instead of charts.
"""

from __future__ import annotations

from PIL import ImageDraw, ImageFont

from usb_dashboard.palette import ACCENT, CARD, ERROR, LINE, MUTED, TEXT, WARNING


def get_font(size: int, style: str = "SemiBold Condensed") -> ImageFont.ImageFont:
    """Bahnschrift, like the window, or Pillow's default font if it is missing.

    Bahnschrift is a variable font shipped with Windows: one file, several
    weights and widths, picked by name. A condensed style is used because it
    fits more text on the small screen.
    """
    try:
        font = ImageFont.truetype("bahnschrift.ttf", size)
        try:
            font.set_variation_by_name(style)
        except (OSError, ValueError):
            pass  # no such style: the font's default look is fine
        return font
    except OSError:
        # Not Windows, or a stripped-down install: draw anyway, with a plain font.
        return ImageFont.load_default(size)


# --- Formatting -----------------------------------------------------------
#
# Numbers are formatted by hand rather than with the locale module: the locale is
# a process-wide setting that would change how the whole program formats numbers,
# and the dashboard should look the same on every machine.


def fmt(number: float, decimals: int = 0) -> str:
    """A number with a fixed count of decimals, e.g. fmt(3.14159, 2) == "3.14"."""
    return f"{number:.{decimals}f}"


def format_rate(bytes_per_second: float) -> str:
    """Format a transfer rate, e.g. "1.2 MB/s"."""
    for unit, size in (("GB/s", 1e9), ("MB/s", 1e6), ("KB/s", 1e3)):
        if bytes_per_second >= size:
            value = bytes_per_second / size
            # One decimal for small values ("1,2"), none from 100 up ("150"): the
            # text stays short and the digits that matter stay readable.
            return f"{fmt(value, 1 if value < 100 else 0)} {unit}"
    return f"{bytes_per_second:.0f} B/s"


def format_size(size: float) -> str:
    """Format an amount of memory, e.g. "1.2 GB" (powers of 1024, like Windows)."""
    for unit, scale in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if size >= scale:
            value = size / scale
            # Same rule as the rates: a decimal only while it adds information.
            return f"{fmt(value, 1 if value < 100 else 0)} {unit}"
    return f"{size:.0f} B"


# Used everywhere a figure can be missing: `text` is a function that formats the
# value, called only when there is one.
def maybe(value: float | None, text) -> str:
    """Return text(value), or a dash when the value is missing.

    Sensors often have no value (no Afterburner, no game running): showing a dash
    is better than a misleading 0 or a crash.
    """
    return "—" if value is None else text(value)


# The thresholds (75 and 85 degrees) are where most CPUs and GPUs start to be
# worth watching and then to throttle.
def temp_color(temp: float | None) -> str:
    """The colour of a temperature: grey if unknown, then white, orange, red."""
    if temp is None:
        return MUTED
    return ERROR if temp >= 85 else WARNING if temp >= 75 else TEXT


# --- Drawing --------------------------------------------------------------
#
# Coordinates follow Pillow's convention: (0, 0) is the top-left pixel and a
# rectangle's two corners are both included, which is why widgets pass
# `width - 1` and `height - 1` for the right and bottom edges.


def fit(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    """Shorten text with an ellipsis so it fits in width pixels.

    Used for names we do not control (a sound card's long name, a city), so that
    they never run over the neighbouring text.
    """
    if draw.textlength(text, font=font) <= width:
        return text
    # Trim one character at a time, counting the ellipsis that will be added.
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def bar(draw, x: int, y: int, width: int, percent: float | None, color=ACCENT,
        height: int = 5) -> None:
    """A horizontal progress bar: an empty track with a filled part, 0 to 100 %."""
    draw.rectangle((x, y, x + width, y + height), fill=LINE)
    # A missing or null percentage leaves the empty track; the clamp keeps a
    # reading slightly over 100 (it happens) inside the track.
    if percent:
        filled = round(width * max(0.0, min(percent, 100.0)) / 100)
        draw.rectangle((x, y, x + filled, y + height), fill=color)


def card(draw, box: tuple[int, int, int, int], title: str, subtitle: str = "") -> None:
    """The frame common to all widgets: a background, a title and a small subtitle.

    ``box`` is (left, top, right, bottom), both ends included.
    """
    x0, y0, x1, _ = box
    draw.rectangle(box, fill=CARD, outline=LINE)
    draw.text((x0 + 8, y0 + 5), title, font=get_font(13), fill=ACCENT)
    if subtitle:
        font = get_font(12, "SemiCondensed")
        # Right-aligned, and cut so that it cannot reach the title on its left
        # (60 pixels are kept for it).
        draw.text((x1 - 8, y0 + 6), fit(draw, subtitle, font, x1 - x0 - 60),
                  font=font, fill=MUTED, anchor="ra")


def rows(draw, x: int, y: int, width: int, items, step: int = 19) -> None:
    """Draw (label, value, colour) rows with right-aligned values."""
    label_font, value_font = get_font(12, "SemiCondensed"), get_font(17)
    for index, (label, value, color) in enumerate(items):
        base = y + index * step
        # Both texts share a baseline ("ls" / "rs" anchors: left or right, baseline)
        # so a small label and a large value look aligned.
        draw.text((x, base), label, font=label_font, fill=MUTED, anchor="ls")
        draw.text((x + width, base), value, font=value_font, fill=color, anchor="rs")


def processor_card(draw, box, title, name, usage, items) -> None:
    """CPU or GPU card: large usage on the left, details on the right."""
    x0, y0, x1, y1 = box
    card(draw, box, title, name)
    # The big usage figure, with a smaller "%" placed right after it: the width
    # of the figure is measured so that the sign follows it whatever the digits.
    draw.text((x0 + 8, y0 + 62), maybe(usage, lambda v: f"{v:.0f}"),
              font=get_font(40), fill=TEXT, anchor="ls")
    usage_width = draw.textlength(maybe(usage, lambda v: f"{v:.0f}"), font=get_font(40))
    draw.text((x0 + 10 + usage_width, y0 + 62), "%", font=get_font(18), fill=MUTED,
              anchor="ls")
    draw.text((x0 + 8, y0 + 66), "USAGE", font=get_font(11, "SemiCondensed"),
              fill=MUTED)
    # The bar takes the left half, under the figure; the detail rows the right half.
    bar(draw, x0 + 8, y1 - 10, (x1 - x0) // 2 - 16, usage)
    # Three rows fit at the usual 19-pixel step. A fourth would run past the bottom
    # edge of the card, so then the rows are packed closer (15 pixels) and start a
    # little higher: the last one still ends well inside the card.
    first, step = (y0 + 36, 15) if len(items) > 3 else (y0 + 42, 19)
    rows(draw, x0 + (x1 - x0) // 2, first, (x1 - x0) // 2 - 10, items, step)


def arrow(draw, x: int, y: int, up: bool, color: str) -> None:
    """Small triangle: up or down."""
    # A polygon, because the font's arrow characters are missing or too thin in
    # some sizes. The box is 10 pixels wide and 9 high; (x, y) is its top-left.
    if up:
        draw.polygon(((x, y + 9), (x + 10, y + 9), (x + 5, y)), fill=color)
    else:
        draw.polygon(((x, y), (x + 10, y), (x + 5, y + 9)), fill=color)
