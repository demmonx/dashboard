"""Colours used when drawing on the screen, from the configuration (colors).

The values are read from the configuration once, when this module is imported,
and exposed as constants (BG, TEXT...) so that drawing code can simply write
``from usb_dashboard.palette import TEXT``. The consequence is that this module,
and anything that imports it (the widgets, the drawing helpers), must be imported
after config.load() has read the user's file; otherwise the defaults of the
default file are used. daemon.main() takes care of that order.

Changing the colours while the daemon runs goes through apply(). The price of
the names imported at import time is that every module holds its own copy of
each value, so apply() cannot just reassign these constants: it also rebinds, in
every module already loaded, each global that still holds an old colour. That
is what makes drawing code use the new colour without a restart.

Two limits follow from that design, and they are the reason it is not simpler:
a colour copied into a function's default argument or into a closure is not
rebound, and a module that holds a colour string only by coincidence (an unrelated
string with the same text) is rebound as well. Both are rare in this project, and
the daemon's reload also rebuilds the widgets, which covers the drawing code.
"""

import sys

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

# The configuration key of each colour (the keys of config.DEFAULT_COLORS) and the
# constant that holds it here. Kept as a table so that apply() can walk the names.
_CONSTANTS = {"bg": "BG", "card": "CARD", "line": "LINE", "text": "TEXT", "muted": "MUTED",
              "accent": "ACCENT", "cyan": "CYAN", "success": "SUCCESS", "warning": "WARNING",
              "error": "ERROR"}


def apply(colors: dict[str, str]) -> None:
    """Make `colors` the palette: update the constants, then the modules that imported them.

    `colors` is a complete palette, by configuration key (as Config.colors is). A
    colour that did not change is left alone. For each one that did, its old value is
    replaced by the new one in every already-loaded usb_dashboard module, wherever a
    module-level name holds exactly that old value: the names imported with
    ``from usb_dashboard.palette import TEXT`` are then the new colour. If two colour
    names had the same old value, the later one in _CONSTANTS wins for the modules.
    """
    # The module's own dictionary: the constants are updated through it, so that the
    # rebinding below sees the names as they are now.
    namespace = globals()
    renamed: dict[str, str] = {}  # old colour text -> new colour text
    for key, name in _CONSTANTS.items():
        old = namespace[name]
        new = colors[key]
        if new != old:
            namespace[name] = new
            renamed[old] = new
    if not renamed:
        return
    own = sys.modules[__name__]
    for module_name, module in list(sys.modules.items()):
        # Only this project's modules hold colours from the palette, and this module
        # has just been updated above: it must not be rebound a second time.
        if module is own or not (module_name == "usb_dashboard"
                                 or module_name.startswith("usb_dashboard.")):
            continue
        # A copy of the items: rebinding a name while iterating the module's dictionary
        # would change its size under the loop.
        for attribute, value in list(vars(module).items()):
            if isinstance(value, str) and value in renamed:
                setattr(module, attribute, renamed[value])
