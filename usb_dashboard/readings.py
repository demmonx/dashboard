"""Finding a figure by name among the readings of a monitoring program.

MSI Afterburner (and similar programs) publish their readings as a dictionary of
names and values, and the names differ between machines and versions: "CPU
temperature" on one, "CPU1 temperature" or "CPU package temperature" on another. A
widget that asked for one exact name would show a dash on every machine that spells
it differently, so widgets ask for "a reading whose name has these words" instead.

This is pure text matching, kept apart from the code that reads the monitoring
programs so that it can be tested on any machine.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping


def find_reading(values: Mapping[str, float], words: Iterable[str],
                 exclude: Iterable[str] = ()) -> float | None:
    """The value of the first reading whose name contains every word, or None.

    Matching ignores case. A name that contains any of the `exclude` words is
    skipped ("gpu", when looking for a CPU figure that a graphics card could also
    have). When several readings match, the one whose name is shortest wins: it is
    the plainest, so "CPU temperature" is preferred to "CPU temperature (max)".
    """
    wanted = [word.lower() for word in words]
    unwanted = [word.lower() for word in exclude]
    best: tuple[int, float] | None = None
    for name, value in values.items():
        lowered = name.lower()
        if all(word in lowered for word in wanted) and not any(word in lowered for word in unwanted):
            if best is None or len(name) < best[0]:
                best = (len(name), value)
    return best[1] if best else None


def cpu_temperature(values: Mapping[str, float]) -> float | None:
    """The processor's temperature, from whatever the program calls it."""
    return find_reading(values, ["cpu", "temp"], exclude=["gpu"])
