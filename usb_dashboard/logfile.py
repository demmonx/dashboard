"""Removing an old log file when the daemon starts.

The daemon started at logon writes its messages to a log file (see
autostart.default_log_path), and nothing else trims it. So when the daemon starts, a log
file created more than a week ago is deleted: the daemon then starts a new one.

Only the start-up is looked at, so the file is never removed while the daemon writes to it.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# A week: a log older than this is removed when the daemon starts.
MAX_AGE_SECONDS = 7 * 24 * 3600


def creation_time(path: Path) -> float:
    """When the file was created, in seconds since the epoch.

    The project runs on Windows, where os.stat gives the creation time in st_ctime (on
    other systems st_ctime is the last change of the inode, which is only a fallback).
    """
    return os.stat(path).st_ctime


def prune(path: Path, now: float | None = None, max_age: float = MAX_AGE_SECONDS) -> bool:
    """Delete the file if it was created more than `max_age` seconds ago.

    Returns True when the file was deleted. A missing file, or one that cannot be read or
    removed, is left alone and gives False: a problem with the log must never stop the
    dashboard from starting.
    """
    current = time.time() if now is None else now
    try:
        if current - creation_time(path) <= max_age:
            return False
        path.unlink()
    except OSError:
        return False
    return True
