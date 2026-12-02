"""Audio on Linux: the default output and input, read through pactl (PulseAudio or PipeWire).

This is the Linux implementation of the "audio" part (see platform_support.py); the
Windows one is widgets/audio.py (pycaw). `pactl` is part of PulseAudio's tools, and
PipeWire provides the same command through its PulseAudio compatibility layer, so
one code path serves both.

The commands used:
- `pactl -f json info`: the names of the default sink (output) and source (input).
- `pactl -f json list sinks` and `... list sources`: each device with its volume (a
  percentage per channel) and its mute state.

Each direction is read on its own: if one command fails, the other direction still
shows its device. A missing device is reported as "No device", as on Windows.

Nothing here is verified on a real Linux machine by the tests: they feed the parser
with fake JSON in the form pactl prints, and replace the command runner.
"""

from __future__ import annotations

import json
import subprocess

NO_DEVICE = "No device"


def run_pactl(arguments: list[str]) -> str:
    """The output of `pactl -f json ...` as text; raises OSError or SubprocessError on failure."""
    result = subprocess.run(["pactl", "-f", "json", *arguments], capture_output=True,
                            text=True, timeout=5, check=True)
    return result.stdout


def volume_percent(volume: dict) -> float | None:
    """The average volume of the channels, in percent, from pactl's volume field.

    Each channel reads like {"value_percent": "45%"}; a volume with no channel gives None.
    """
    values = []
    for channel in volume.values() if isinstance(volume, dict) else []:
        text = str(channel.get("value_percent", "")).strip().rstrip("%")
        try:
            values.append(float(text))
        except ValueError:
            continue
    return sum(values) / len(values) if values else None


def find_device(listing: list, name: str | None) -> tuple[str, float | None, bool] | None:
    """(description, volume %, muted) of the device called `name` in a `list sinks` listing, or None.

    The description is the device's friendly name ("Built-in Audio Analog Stereo"),
    which is what the Windows card shows as well.
    """
    for device in listing:
        if isinstance(device, dict) and name and device.get("name") == name:
            description = str(device.get("description") or name)
            return description, volume_percent(device.get("volume", {})), bool(device.get("mute"))
    return None


def direction(kind: str, listing_arguments: list[str], default_key: str, info: dict,
              runner) -> tuple[str, str, float | None, bool]:
    """One entry of audio_devices(): (kind, name, volume %, muted), or "No device".

    `runner` is the function that runs pactl and returns its text (run_pactl in
    production; a fake in the tests).
    """
    try:
        listing = json.loads(runner(listing_arguments))
        found = find_device(listing, info.get(default_key))
    except (OSError, subprocess.SubprocessError, ValueError):
        # No pactl, no PulseAudio running, or unreadable output: that direction has no device.
        found = None
    if found is None:
        return kind, NO_DEVICE, None, False
    name, volume, muted = found
    return kind, name, volume, muted


def audio_devices(runner=run_pactl) -> list[tuple[str, str, float | None, bool]]:
    """The default output and input as (kind, name, volume %, muted), output first."""
    try:
        info = json.loads(runner(["info"]))
    except (OSError, subprocess.SubprocessError, ValueError):
        # Without the server's answer neither default is known: both say "No device".
        info = {}
    return [direction("OUTPUT", ["list", "sinks"], "default_sink_name", info, runner),
            direction("INPUT", ["list", "sources"], "default_source_name", info, runner)]
