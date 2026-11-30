"""Colours used when drawing on the screen, from the configuration (colors).

The values are read from the configuration once, when this module is imported,
and exposed as constants (BG, TEXT...) so that drawing code can simply write
``from usb_dashboard.palette import TEXT``. The consequence is that this module,
and anything that imports it (the widgets, the drawing helpers), must be imported
after config.load() has read the user's file; otherwise the defaults of the
default file are used. daemon.main() takes care of that order.

Changing a colour therefore needs a restart of the daemon, which is acceptable
for a setting that is changed rarely, and avoids passing a palette object through
every drawing function.
"""

from usb_dashboard.config import current

# The palette as configured: a dictionary of "#rrggbb" strings (or names that
# Pillow understands), by colour name.
_colors = current().colors

BG = _colors["bg"]  # the screen's background
CARD = _colors["card"]  # the background of each widget's card
LINE = _colors["line"]  # card outlines and the empty part of progress bars
TEXT = _colors["text"]  # main text and figures
MUTED = _colors["muted"]  # labels and secondary text
ACCENT = _colors["accent"]  # titles, filled bars, underlines
CYAN = _colors["cyan"]  # secondary information
SUCCESS = _colors["success"]  # good news: download arrow, game running
WARNING = _colors["warning"]  # a temperature getting high
ERROR = _colors["error"]  # a problem: muted device, very high temperature
