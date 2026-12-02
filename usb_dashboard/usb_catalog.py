"""What the browser editor of the USB screen needs to know, as plain data.

The browser editor cannot import the Python modules, so this module turns what the
former tkinter editor reads from catalog.py, layout.py and config.py into one JSON-ready
dictionary, served by the API (GET /usb/catalog). Nothing is copied here: every value
comes from the module that owns it, so the browser and the daemon never disagree
about the screen size, the widget kinds, the options or the shortcuts.

The shape of the dictionary is documented in describe(); the browser side reads it in
web/src/lib/usbScreen.js. It is a pure module: importing it draws nothing and opens no file
beyond the Python modules it reads from.
"""

from __future__ import annotations

from usb_dashboard import catalog, config
from usb_dashboard.utils import hotkeys
from usb_dashboard import layout

# What the browser editor calls each colour of the palette. The keys are the names used
# in the configuration file (config.DEFAULT_COLORS), which must not change. The labels
# live here, next to the other things the browser needs, because the former tkinter editor
# (which had its own copy) is going away.
COLOR_LABELS = {
    "bg": "Background", "card": "Cards", "line": "Lines and empty bars", "text": "Text",
    "muted": "Secondary text", "accent": "Accent", "cyan": "Secondary information",
    "success": "Success", "warning": "Warning", "error": "Error",
}


def describe() -> dict:
    """The screen, the widgets, the palette, the shortcuts and the defaults, as a dict.

    The keys of the result:

    - "screen": {"width", "height"}, the size of the screen in pixels (layout.WIDTH,
      layout.HEIGHT);
    - "id_pattern": the regular expression a widget identifier must match;
    - "widgets": one entry per kind of widget, in catalog order, each with "name",
      "label", "width", "height" (its fixed size) and "options";
    - "options": in each widget kind, the list of its settings, each with "name",
      "label", "kind" (bool, text, timezone, choice or int), "default", "choices"
      (empty unless a choice) and "minimum" and "maximum" (0 unless an int);
    - "palette": one entry per colour name, with "name", its "label" and its "default"
      colour;
    - "hotkeys": one entry per shortcut action, with "action", "label", "group" and
      "default" (the shortcut text, empty for none);
    - "keys": every key name a shortcut may end with (hotkeys.KEYS), sorted;
    - "modifiers": every modifier name a shortcut may start with (hotkeys.MODIFIERS,
      aliases included), sorted;
    - "default_pages": the pages a new configuration starts with, in the document's
      own format (what the browser editor's "Use defaults" puts back).

    The result holds only lists, dictionaries, strings and numbers, so it can be sent
    as JSON as it is. Callers may change it freely: it is built afresh at each call.
    """
    return {
        "screen": {"width": layout.WIDTH, "height": layout.HEIGHT},
        "id_pattern": config.ID_PATTERN.pattern,
        "widgets": [_widget(kind) for kind in catalog.TYPES.values()],
        "palette": [_colour(name, default) for name, default in config.DEFAULT_COLORS.items()],
        "hotkeys": [_hotkey(action, default)
                    for action, default in config.HOTKEY_ACTIONS.items()],
        # The key and modifier names come from hotkeys.py, the module that parses the
        # shortcuts, so the browser checks them exactly as the daemon does.
        "keys": sorted(hotkeys.KEYS),
        "modifiers": sorted(hotkeys.MODIFIERS),
        # The document's own page format: the browser needs no copy of the defaults.
        "default_pages": config.to_document(config.Config())["pages"],
    }


def _colour(name: str, default: str) -> dict:
    """One colour of the palette, with the label the editor shows for it."""
    return {"name": name, "label": COLOR_LABELS[name], "default": default}


def _widget(kind: catalog.WidgetType) -> dict:
    """One kind of widget, as the browser editor shows it."""
    return {
        "name": kind.name,
        "label": kind.label,
        "width": kind.size[0],
        "height": kind.size[1],
        "options": [_option(option) for option in kind.options],
    }


def _option(option: catalog.Option) -> dict:
    """One setting of a kind. Every key is always present, so the browser needs no missing-key tests."""
    return {
        "name": option.name,
        "label": option.label,
        "kind": option.kind,
        "default": option.default,
        "choices": list(option.choices),
        "minimum": option.minimum,
        "maximum": option.maximum,
    }


def _hotkey(action: str, default: str) -> dict:
    """One shortcut action, with the group the editor's Shortcuts tab files it under."""
    return {
        "action": action,
        "label": config.HOTKEY_LABELS[action],
        "group": _group_of(action),
        "default": default,
    }


def _group_of(action: str) -> str:
    """The name of the group that lists an action in the Shortcuts tab.

    Every action belongs to exactly one group (a test checks it); an action in no group
    would be an error in config.py, and is reported here as an empty name.
    """
    for group, actions in config.HOTKEY_GROUPS.items():
        if action in actions:
            return group
    return ""
