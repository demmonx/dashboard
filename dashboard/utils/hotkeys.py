"""Keyboard shortcuts: parsing the text written in the configuration.

A shortcut is written as modifiers and one key joined by "+", for example
"ctrl+alt+right" or "ctrl+shift+f5" (case does not matter). It is turned into the
two numbers Windows wants when registering a global hotkey: a bit mask of
modifiers and a virtual-key code.

This module is pure parsing, with no Windows calls, so that the configuration can
validate shortcuts (and the tests can check them) on any machine. The code that
actually listens for the keys is in hotkey_listener.py.
"""

from __future__ import annotations

# Modifier bits, as defined by the Windows RegisterHotKey function.
MOD_ALT = 0x1
MOD_CONTROL = 0x2
MOD_SHIFT = 0x4
MOD_WIN = 0x8

# The names accepted for the modifiers ("control" is an alias of "ctrl").
MODIFIERS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
             "shift": MOD_SHIFT, "win": MOD_WIN}

# Virtual-key codes of the named keys. Letters, digits and function keys are added
# below, since they follow a pattern.
KEYS = {
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
    "insert": 0x2D, "delete": 0x2E, "space": 0x20, "tab": 0x09,
}
# Letters and digits: the virtual-key code is the ASCII code of the *capital* letter
# (0x41 for A), even though the key is written in lower case in the configuration.
KEYS.update({chr(code).lower(): code for code in range(ord("A"), ord("Z") + 1)})
KEYS.update({chr(code): code for code in range(ord("0"), ord("9") + 1)})
# F1 to F24 are consecutive, starting at 0x70.
KEYS.update({f"f{number}": 0x70 + number - 1 for number in range(1, 25)})


def _split(text: str) -> tuple[int, str]:
    """Split a shortcut into (modifier mask, key name), checking both.

    Raises ValueError, with a message fit for the user, if the text is not a valid
    shortcut. At least one modifier is required: a global shortcut made of a bare
    key (just "a") would steal that key from every program.
    """
    parts = [part.strip().lower() for part in text.split("+")]
    if not text.strip() or "" in parts:
        raise ValueError(f"invalid shortcut {text!r}: expected something like ctrl+alt+right")
    # The last part is the key; everything before it must be a modifier.
    *modifier_names, key_name = parts
    modifiers = 0
    for name in modifier_names:
        if name not in MODIFIERS:
            raise ValueError(f"invalid shortcut {text!r}: unknown modifier {name!r} "
                             f"(use {', '.join(sorted(set(MODIFIERS) - {'control'}))})")
        modifiers |= MODIFIERS[name]
    if not modifiers:
        raise ValueError(f"invalid shortcut {text!r}: add a modifier such as ctrl or alt")
    if key_name not in KEYS:
        raise ValueError(f"invalid shortcut {text!r}: unknown key {key_name!r}")
    return modifiers, key_name


def parse_hotkey(text: str) -> tuple[int, int]:
    """Turn "ctrl+alt+right" into (modifier mask, virtual-key code).

    Raises ValueError if the text is not a valid shortcut (see _split).
    """
    modifiers, key_name = _split(text)
    return modifiers, KEYS[key_name]


def normalize(text: str) -> str:
    """The canonical spelling of a shortcut, used to spot two identical shortcuts.

    "Ctrl + Alt + Right" and "alt+control+right" are the same shortcut: both give
    "alt+ctrl+right" (modifiers in a fixed order, then the key).
    """
    modifiers, key_name = _split(text)
    names = [name for name, bit in (("alt", MOD_ALT), ("ctrl", MOD_CONTROL),
                                    ("shift", MOD_SHIFT), ("win", MOD_WIN)) if modifiers & bit]
    return "+".join(names + [key_name])
