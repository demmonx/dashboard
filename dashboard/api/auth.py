"""Who may use the API: pairing codes and sessions, instead of a secret written in a file.

How a phone or a tablet gets access:

1. The device asks for a code (a button). The computer shows a six-digit code in a
   notice, for two minutes, and only while the request waits.
2. The device sends that code once. The server then gives it a session, kept in an
   HttpOnly cookie for 30 days. Sessions are listed and revoked from the computer.
3. The computer itself (a loopback address) needs no code: it could read the files anyway.

Nothing sensitive is kept in clear: a session is stored as a SHA-256 hash, in
api_sessions.json at the root of the project (ignored by git). A pairing code lives in
memory only: it exists only while a request waits.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

SESSIONS_PATH = Path(__file__).resolve().parent.parent.parent / "api_sessions.json"
REQUEST_SECONDS = 120  # a pairing code waits for two minutes
SESSION_SECONDS = 30 * 24 * 3600  # a session lasts thirty days
MAX_WRONG_TRIES = 5  # after this many wrong codes, the request is cancelled
COOKIE_NAME = "dashboard_session"


def _hash(token: str) -> str:
    """The stored form of a session token: never the token itself."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Sessions:
    """The sessions that paired devices hold, kept in a file so that they survive a restart."""

    def __init__(self, path: Path = SESSIONS_PATH, clock: Callable[[], float] = time.time) -> None:
        self._path, self._clock = path, clock
        self._lock = threading.Lock()
        # identifier -> {"hash", "label", "created", "expires"}
        self._items: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        """The saved sessions; none when the file is missing or unreadable."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self) -> None:
        """Write the sessions; the file holds hashes only."""
        self._path.write_text(json.dumps(self._items, indent=2), encoding="utf-8")

    def create(self, label: str) -> str:
        """A new session for a device; returns the token to give it (once, never stored)."""
        token = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._forget_expired(now)
            self._items[secrets.token_hex(4)] = {
                "hash": _hash(token), "label": label[:60] or "device",
                "created": now, "expires": now + SESSION_SECONDS,
            }
            self._save()
        return token

    def _forget_expired(self, now: float) -> None:
        """Drop the sessions that have run out (called under the lock)."""
        expired = [ident for ident, item in self._items.items() if item["expires"] <= now]
        for ident in expired:
            del self._items[ident]

    def check(self, token: str | None) -> bool:
        """Whether the token belongs to a session that has not run out."""
        if not token:
            return False
        digest = _hash(token)
        now = self._clock()
        with self._lock:
            return any(hmac.compare_digest(item["hash"], digest) and item["expires"] > now
                       for item in self._items.values())

    def listing(self) -> list[dict]:
        """The sessions, for the computer's Settings page: no hashes, no tokens."""
        with self._lock:
            return [{"id": ident, "label": item["label"], "created": item["created"],
                     "expires": item["expires"]}
                    for ident, item in sorted(self._items.items(), key=lambda pair: pair[1]["created"])]

    def revoke(self, ident: str) -> bool:
        """End a session; False if there is no such session."""
        with self._lock:
            if ident not in self._items:
                return False
            del self._items[ident]
            self._save()
            return True


class Pairing:
    """A pairing request: a device asks, and the computer shows a code for two minutes.

    Only one request can wait at a time, so that a device on the network cannot flood
    the computer with requests. The code exists only while a request waits: it is
    cleared after a success, after its time, or after too many wrong tries.
    """

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._code = ""
        self._label = ""
        self._expires = 0.0
        self._wrong = 0

    def _clear(self) -> None:
        """Forget the request (called under the lock)."""
        self._code, self._label, self._expires, self._wrong = "", "", 0.0, 0

    def request(self, label: str) -> bool:
        """Start a request from a device; False if another one is still waiting."""
        now = self._clock()
        with self._lock:
            if self._code and self._expires > now:
                return False
            self._code = f"{secrets.randbelow(1_000_000):06d}"
            self._label = label.strip()[:40] or "device"
            self._expires = now + REQUEST_SECONDS
            self._wrong = 0
            return True

    def pending(self) -> tuple[str, int, str] | None:
        """The waiting code, its seconds left, and the device's name; None if nothing waits."""
        now = self._clock()
        with self._lock:
            if not self._code or self._expires <= now:
                self._clear()
                return None
            return self._code, int(self._expires - now), self._label

    def redeem(self, text: str) -> str | None:
        """The device's name if the code is the waiting one, which ends the request; else None."""
        now = self._clock()
        typed = "".join(ch for ch in (text or "") if ch.isdigit())
        with self._lock:
            if not self._code or self._expires <= now:
                self._clear()
                return None
            if hmac.compare_digest(typed, self._code):
                label = self._label
                self._clear()
                return label
            self._wrong += 1
            if self._wrong >= MAX_WRONG_TRIES:
                self._clear()
            return None


def bearer(header: str | None) -> str | None:
    """The token of an Authorization header ("Bearer <token>"), or None if there is none."""
    if not header or not header.startswith("Bearer "):
        return None
    return header[len("Bearer "):].strip() or None
