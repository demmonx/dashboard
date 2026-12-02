"""Tests of the pure parts of the hardware readers (sensors.py).

The readers themselves need the real hardware, so sensors.py is left out of the
coverage. Only the text handling that can be checked without it is tested here.
"""

import unittest
from unittest import mock

from usb_dashboard import sensors


class CpuNameTest(unittest.TestCase):
    """sensors.cpu_name(): the processor's name, shortened for a card's title."""

    def test_name_is_shortened(self):
        """The registry's long name becomes a short one."""
        key = mock.MagicMock()
        key.__enter__.return_value = key
        with mock.patch("winreg.OpenKey", return_value=key), \
                mock.patch("winreg.QueryValueEx",
                           return_value=("AMD Ryzen 5 5600X 6-Core Processor", 1)):
            self.assertEqual(sensors.cpu_name(), "Ryzen 5 5600X")

    def test_name_falls_back_when_the_registry_cannot_be_read(self):
        """No registry entry: a generic name."""
        with mock.patch("winreg.OpenKey", side_effect=OSError):
            self.assertEqual(sensors.cpu_name(), "CPU")


class DefaultReadersTest(unittest.TestCase):
    """sensors.default_readers(): the audio reader is wired to the audio widget's function."""

    def build(self):
        """The readers, with the hardware classes replaced: no PDH, no NVML, no COM."""
        with mock.patch.object(sensors, "PerfCounters"),                 mock.patch.object(sensors, "NvidiaGpu", side_effect=OSError("no driver")):
            return sensors.default_readers()

    def test_the_audio_reader_returns_the_widgets_devices(self):
        """Calling the audio reader gives what audio_devices() returns, unchanged."""
        found = [("OUTPUT", "Speakers", 20.0, False), ("INPUT", "No device", None, False)]
        with mock.patch("usb_dashboard.widgets.audio.audio_devices", return_value=found) as devices:
            self.assertEqual(self.build().audio(), found)
        devices.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
