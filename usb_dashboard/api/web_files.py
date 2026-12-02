"""The browser interface's files: where they are, and which type each one has.

The interface is built with Vite (see web/) into usb_dashboard/api/web_ui/, and the API
serves those files from the same address, so that the browser needs no second server
and no cross-origin request. The files are public: the token is needed for the data,
not to open the page.
"""

from __future__ import annotations

from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent / "web_ui"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


def resolve(url_path: str, root: Path = WEB_DIR) -> Path | None:
    """The file that answers a URL path inside `root`, or None.

    Nothing outside `root` is ever returned: a path with ".." or an absolute name is
    resolved first, then refused if it leaves the folder.
    """
    relative = "index.html" if url_path in ("", "/") else url_path.lstrip("/")
    base = root.resolve()
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base) or not candidate.is_file():
        return None
    return candidate


def content_type(path: Path) -> str:
    """The type a browser needs for this file (binary if it is not a known kind)."""
    return CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
