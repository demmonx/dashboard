"""Tests of platform_support: the detected system and the module chosen for each part.

sys.platform is patched, so the same test run checks the Windows choice and the
Linux choice. The modules are imported for real, but only in a sandbox copy of
sys.modules: the test checks which module was imported, and that the other system's
module was not.
"""

import importlib.util
import sys
import unittest
from unittest import mock

from usb_dashboard.utils import platform_support

# Modules that exist only on one system: importing them on the other one would break
# (winreg, pycaw) or is pointless (the notice window's Win32 calls, python-xlib).
WINDOWS_ONLY = ("usb_dashboard.sensors.windows", "usb_dashboard.popup",
                "usb_dashboard.hotkey_listener", "usb_dashboard.widgets.audio")
LINUX_ONLY = ("usb_dashboard.sensors.linux", "usb_dashboard.sensors.audio_linux",
              "usb_dashboard.popup_linux", "usb_dashboard.hotkey_listener_linux",
              "usb_dashboard.autostart_linux")


class DetectTest(unittest.TestCase):
    """detect(): the name of the system for a sys.platform value."""

    def test_windows(self):
        """win32 is Windows."""
        self.assertEqual(platform_support.detect("win32"), platform_support.WINDOWS)

    def test_linux_and_its_older_spellings(self):
        """linux and linux2 are Linux."""
        self.assertEqual(platform_support.detect("linux"), platform_support.LINUX)
        self.assertEqual(platform_support.detect("linux2"), platform_support.LINUX)

    def test_anything_else_is_other(self):
        """macOS and the rest get no implementation."""
        self.assertEqual(platform_support.detect("darwin"), platform_support.OTHER)


class CurrentOsTest(unittest.TestCase):
    """current_os(): detected once, then remembered until forget()."""

    def setUp(self):
        """Start from a fresh detection every time."""
        platform_support.forget()
        self.addCleanup(platform_support.forget)

    def test_the_detection_is_kept(self):
        """A later change of sys.platform does not change the answer already given."""
        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(platform_support.current_os(), platform_support.WINDOWS)
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(platform_support.current_os(), platform_support.WINDOWS)

    def test_forget_makes_the_next_detection_look_again(self):
        """After forget(), the system is detected again."""
        with mock.patch.object(sys, "platform", "win32"):
            platform_support.current_os()
        platform_support.forget()
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(platform_support.current_os(), platform_support.LINUX)


class RegistryTest(unittest.TestCase):
    """The registry: every part has an implementation for each system it supports."""

    def test_every_part_names_windows_and_linux(self):
        """Each entry has both systems, and each module can be found."""
        for name, modules in platform_support.BACKENDS.items():
            with self.subTest(part=name):
                self.assertEqual(set(modules), {platform_support.WINDOWS,
                                                platform_support.LINUX})
                for path in modules.values():
                    self.assertIsNotNone(importlib.util.find_spec(path), path)


class SelectionTest(unittest.TestCase):
    """backend(): the module of the detected system, and only that one."""

    def setUp(self):
        """Each test starts with no detection and an empty set of loaded modules."""
        platform_support.forget()
        self.addCleanup(platform_support.forget)
        # patch.dict puts sys.modules back as it was, so the imports made here
        # do not leak into the other tests.
        patcher = mock.patch.dict(sys.modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in WINDOWS_ONLY + LINUX_ONLY:
            sys.modules.pop(name, None)

    def select(self, platform, part):
        """The module chosen for `part` when sys.platform is `platform`."""
        platform_support.forget()
        with mock.patch.object(sys, "platform", platform):
            return platform_support.backend(part)

    def test_windows_gets_the_windows_modules(self):
        """Each part on Windows is its Windows module."""
        expected = {"sensors": "usb_dashboard.sensors.windows",
                    "audio": "usb_dashboard.widgets.audio",
                    "popup": "usb_dashboard.popup",
                    "hotkeys": "usb_dashboard.hotkey_listener",
                    "autostart": "usb_dashboard.autostart"}
        for part, module in expected.items():
            with self.subTest(part=part):
                self.assertEqual(self.select("win32", part).__name__, module)

    def test_linux_gets_the_linux_modules(self):
        """Each part on Linux is its Linux module."""
        expected = {"sensors": "usb_dashboard.sensors.linux",
                    "audio": "usb_dashboard.sensors.audio_linux",
                    "popup": "usb_dashboard.popup_linux",
                    "hotkeys": "usb_dashboard.hotkey_listener_linux",
                    "autostart": "usb_dashboard.autostart_linux"}
        for part, module in expected.items():
            with self.subTest(part=part):
                self.assertEqual(self.select("linux", part).__name__, module)

    def test_linux_never_imports_the_windows_modules(self):
        """On Linux, no module of the Windows implementations is loaded."""
        for part in platform_support.BACKENDS:
            self.select("linux", part)
        for name in WINDOWS_ONLY:
            with self.subTest(module=name):
                self.assertNotIn(name, sys.modules)

    def test_windows_never_imports_the_linux_modules(self):
        """On Windows, no Linux module is loaded."""
        for part in platform_support.BACKENDS:
            self.select("win32", part)
        for name in LINUX_ONLY:
            with self.subTest(module=name):
                self.assertNotIn(name, sys.modules)

    def test_a_system_without_an_implementation_is_refused_plainly(self):
        """macOS: a clear error, not an import failure deep inside a module."""
        with self.assertRaises(NotImplementedError) as caught:
            self.select("darwin", "sensors")
        self.assertIn("not available", str(caught.exception))

    def test_the_module_is_imported_only_when_asked(self):
        """Choosing the system imports nothing by itself."""
        platform_support.forget()
        with mock.patch.object(sys, "platform", "linux"):
            platform_support.current_os()
        for name in LINUX_ONLY:
            self.assertNotIn(name, sys.modules)


if __name__ == "__main__":
    unittest.main()
