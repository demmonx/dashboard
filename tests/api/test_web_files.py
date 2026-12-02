"""Tests of the interface's files: what the API serves, and what it never serves.

The directory of the test is a temporary folder, never the real interface, so these
tests do not depend on whether the interface has been built.
"""

import tempfile
import unittest
from pathlib import Path

from usb_dashboard.api import web_files


class ResolveTest(unittest.TestCase):
    """resolve(): a URL path to a file of the interface folder, or nothing."""

    def setUp(self):
        """An interface folder with a page and a script in it, and a secret outside it."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.folder = root / "web_ui"
        (self.folder / "assets").mkdir(parents=True)
        (self.folder / "index.html").write_text("<!doctype html>", encoding="utf-8")
        (self.folder / "assets" / "app.js").write_text("1", encoding="utf-8")
        (root / "secret.txt").write_text("private", encoding="utf-8")

    def test_the_root_is_the_index_page(self):
        """The address of the site is its page."""
        self.assertEqual(web_files.resolve("/", self.folder), self.folder / "index.html")

    def test_a_file_of_the_folder_is_served(self):
        """Assets are found below the folder."""
        self.assertEqual(web_files.resolve("/assets/app.js", self.folder),
                         self.folder / "assets" / "app.js")

    def test_a_missing_file_is_nothing(self):
        """Not found, so the API answers 404."""
        self.assertIsNone(web_files.resolve("/assets/missing.js", self.folder))

    def test_a_path_that_leaves_the_folder_is_refused(self):
        """Nothing outside the interface folder can be read through the API."""
        for url in ("/../secret.txt", "/assets/../../secret.txt", "/..%2fsecret.txt"):
            with self.subTest(url=url):
                self.assertIsNone(web_files.resolve(url, self.folder))

    def test_a_folder_is_not_a_file(self):
        """A directory is nothing to send."""
        self.assertIsNone(web_files.resolve("/assets", self.folder))


class ContentTypeTest(unittest.TestCase):
    """content_type(): what the browser is told about each file."""

    def test_the_usual_kinds(self):
        """Pages, scripts, styles and images have their own types."""
        self.assertEqual(web_files.content_type(Path("a.js")), "text/javascript; charset=utf-8")
        self.assertEqual(web_files.content_type(Path("a.css")), "text/css; charset=utf-8")
        self.assertEqual(web_files.content_type(Path("a.html")), "text/html; charset=utf-8")

    def test_an_unknown_kind_is_binary(self):
        """Nothing is guessed: an unknown file is sent as a download."""
        self.assertEqual(web_files.content_type(Path("a.bin")), "application/octet-stream")


if __name__ == "__main__":
    unittest.main()
