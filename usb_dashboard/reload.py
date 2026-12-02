"""Noticing that the configuration file changed, and deciding whether to apply it.

The daemon loads config.json once at start-up. So that an edit takes effect without
a restart, it compares the file's checksum (SHA-256 of its bytes) with the checksum
of the text it last loaded, every CHECK_SECONDS. When they differ, the file is read
again with the same loader: a valid file is applied, an invalid one is refused and
the previous configuration stays in use.

The checksum is taken of the bytes, not of the parsed values, so that any edit
(even one that changes nothing visible) is seen, and a file that is rewritten with
the same content is not reloaded. Applying the new configuration is the daemon's
job (see daemon.ConfigReloader); this module only decides, so that it can be tested
without a screen or a clock.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# How often the file is looked at. Two seconds is short enough that an edit is noticed
# before the owner loses patience, and long enough that reading one small file is
# negligible next to the screen's serial link.
CHECK_SECONDS = 30.0

# The three answers of decide(). Constants rather than bare strings, so that a typo in
# the caller is an error at once and not a silent "else" branch.
UNCHANGED = "unchanged"
RELOADED = "reloaded"
REFUSED = "refused"


def checksum(path: str | Path) -> str | None:
    """The SHA-256 of the file's bytes as hex text; None if the file cannot be read.

    None covers a missing file as well as one that is locked for a moment while an
    editor saves it. Both are treated the same way: nothing to apply yet. Raising
    here would be wrong, because the daemon's supervisor reads an OSError as a lost
    screen and would start reconnecting for a configuration file.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()


class ConfigWatch:
    """Remembers the checksum of the configuration in use and tells when the file differs.

    `clock` is the time source (time.monotonic in the daemon, a fake in the tests);
    `due()` rations the checks to one every CHECK_SECONDS, so that the caller can ask
    on every turn of its loop without reading the file each time.
    """

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.monotonic,
                 seconds: float = CHECK_SECONDS) -> None:
        """Watch `path`; the first check is due `seconds` after the watch is created."""
        self.path = Path(path)
        self.clock = clock
        self.seconds = seconds
        # The checksum of the text the dashboard is running on. None until remember()
        # is called, which the daemon does before the first load.
        self.remembered: str | None = None
        # Read by changed(): the checksum of the file as it is now.
        self.current: str | None = None
        self._next_check = clock() + seconds

    def remember(self, value: str | None) -> None:
        """Keep `value` as the checksum of the configuration in use."""
        self.remembered = value

    def changed(self) -> bool:
        """True when the file's checksum differs from the remembered one.

        Reads the file and keeps the checksum it found in `current`, so that the caller
        can remember the same value it compared, without a second read.
        """
        self.current = checksum(self.path)
        return self.current != self.remembered

    def due(self) -> bool:
        """True once per CHECK_SECONDS: the caller should then look at the file."""
        now = self.clock()
        if now < self._next_check:
            return False
        self._next_check = now + self.seconds
        return True

    def seconds_until_due(self) -> float:
        """How long until due() will return True again (never negative)."""
        return max(0.0, self._next_check - self.clock())


@dataclass(frozen=True)
class Outcome:
    """What decide() found: the status, the checksum to keep and, if reloaded, the new config."""

    status: str  # UNCHANGED, RELOADED or REFUSED
    checksum: str | None  # to be remembered by the caller from now on
    config: Any = None  # the new configuration, only when RELOADED
    message: str = ""  # one line for the log, only when RELOADED or REFUSED


def decide(watch: ConfigWatch, load: Callable[[], Any]) -> Outcome:
    """Compare the file with what is in use and load it if it changed.

    `load` reads and validates the file, returning the configuration or raising
    (SystemExit, as config.load does for a bad file, or any other error). A refused
    file is still reported with its checksum: the same broken file is then logged once,
    not every two seconds, and a fix (a different checksum) is noticed at once.
    """
    if not watch.changed():
        return Outcome(UNCHANGED, watch.remembered)
    current = watch.current
    if current is None:
        return Outcome(REFUSED, None,
                       message=f"configuration file not found or unreadable: {watch.path}; "
                               "keeping the previous configuration")
    try:
        new_config = load()
    # SystemExit is what config.load raises for a bad file; Exception covers anything else
    # the loader could raise. Either way the dashboard must keep running on the old one.
    except (SystemExit, Exception) as error:
        # The message may span several lines (a traceback, a multi-line error): the
        # log takes one line, so the whitespace is collapsed.
        reason = " ".join(str(error).split()) or type(error).__name__
        return Outcome(REFUSED, current,
                       message=f"configuration not reloaded, keeping the previous one: {reason}")
    return Outcome(RELOADED, current, new_config, "configuration reloaded")
