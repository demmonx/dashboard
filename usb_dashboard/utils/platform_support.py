"""Which operating system the program runs on, and which module implements each part there.

Callers never test sys.platform themselves: they ask backend(name) for the module
of their part (the sensors, the audio, the notice window, the shortcuts, the
start-up entry), and that module is the implementation for the running system.

Each part has one implementation per system, in its own module, and the registry
BACKENDS names them. Only the module of the detected system is imported, and only
when it is first needed, so that a Windows-only module (winreg, pycaw, the Win32
calls) is never imported on Linux, and a Linux-only one (python-xlib, pactl) is
never imported on Windows.
"""

from __future__ import annotations

import importlib
import sys
from types import ModuleType

WINDOWS = "windows"
LINUX = "linux"
OTHER = "other"  # any other system: no implementation is provided

# One entry per part that differs between systems: the module path for each system.
# The Windows modules that already existed keep their place; the Linux ones are new.
BACKENDS: dict[str, dict[str, str]] = {
    "sensors": {WINDOWS: "usb_dashboard.sensors.windows",
                LINUX: "usb_dashboard.sensors.linux"},
    "audio": {WINDOWS: "usb_dashboard.widgets.audio",
              LINUX: "usb_dashboard.sensors.audio_linux"},
    "popup": {WINDOWS: "usb_dashboard.popup",
              LINUX: "usb_dashboard.popup_linux"},
    "hotkeys": {WINDOWS: "usb_dashboard.hotkey_listener",
                LINUX: "usb_dashboard.hotkey_listener_linux"},
    "autostart": {WINDOWS: "usb_dashboard.autostart",
                  LINUX: "usb_dashboard.autostart_linux"},
}

# The detected system, kept once it is known: the system does not change while the
# program runs, so it is looked up once (at daemon start) and not at every refresh.
_detected: str | None = None


def detect(platform: str) -> str:
    """The system name for a sys.platform value: WINDOWS, LINUX or OTHER."""
    # "linux" is the value on every Linux; the prefix also covers older spellings.
    if platform == "win32":
        return WINDOWS
    if platform.startswith("linux"):
        return LINUX
    return OTHER


def current_os() -> str:
    """The system the program runs on, detected once and then remembered."""
    global _detected
    if _detected is None:
        _detected = detect(sys.platform)
    return _detected


def forget() -> None:
    """Forget the detected system, so that the next current_os() looks again (tests only)."""
    global _detected
    _detected = None


def backend(name: str) -> ModuleType:
    """The module that implements the part `name` on the running system.

    The module is imported here, on the first call, and only this one. Raises
    NotImplementedError when the part has no implementation on this system (for
    example on macOS), with a message that says so.
    """
    registry = BACKENDS[name]
    system = current_os()
    if system not in registry:
        raise NotImplementedError(f"{name} is not available on this operating system "
                                  f"({sys.platform})")
    return importlib.import_module(registry[system])
