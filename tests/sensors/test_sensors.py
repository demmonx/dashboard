"""Tests of the pure parts of the hardware readers (sensors.py).

The readers themselves need the real hardware, so sensors.py is left out of the
coverage. Only the text handling that can be checked without it is tested here.
"""

import sys
import unittest
from unittest import mock

from usb_dashboard.sensors import dispatcher as sensors, linux as sensors_linux
from usb_dashboard.utils import platform_support

CPUINFO_LINUX = "model name\t: AMD Ryzen 5 5600X 6-Core Processor\n"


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


class LinuxDispatchTest(unittest.TestCase):
    """On Linux, the dispatcher forwards each reading to the Linux module (sys.platform patched)."""

    def setUp(self):
        """Detect Linux, and forget it afterwards so that other tests see their own system."""
        platform_support.forget()
        self.addCleanup(platform_support.forget)
        patcher = mock.patch.object(sys, "platform", "linux")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_processor_name_comes_from_proc_cpuinfo(self):
        """sensors.cpu_name() reads the Linux file, not the Windows registry."""
        with mock.patch("builtins.open", mock.mock_open(read_data=CPUINFO_LINUX)):
            self.assertEqual(sensors.cpu_name(), "Ryzen 5 5600X")

    def test_the_windows_only_readings_are_empty(self):
        """Afterburner gives {} and RivaTuner None on Linux."""
        self.assertEqual(sensors.read_afterburner(), {})
        self.assertIsNone(sensors.read_rtss_fps())

    def test_the_monitoring_readings_are_the_lm_sensors_ones(self):
        """The monitoring slot of the readers is lm-sensors on Linux."""
        with mock.patch.object(sensors_linux, "read_monitoring", return_value={"CPU temperature": 50.0}):
            self.assertEqual(sensors.read_monitoring(), {"CPU temperature": 50.0})

    def test_default_readers_use_the_linux_audio_and_no_nvidia_card(self):
        """The audio reader is the pactl one; without NVML the card is None, and the CPU counters are psutil's."""
        found = [("OUTPUT", "Speakers", 20.0, False), ("INPUT", "No device", None, False)]
        with mock.patch.object(sensors, "NvidiaGpu", side_effect=OSError("no driver")),                 mock.patch.object(sensors, "PerfCounters") as perf,                 mock.patch("usb_dashboard.sensors.audio_linux.audio_devices", return_value=found):
            readers = sensors.default_readers()
            self.assertEqual(readers.audio(), found)
        perf.assert_called_once_with()  # no Windows counter paths on Linux
        self.assertIsNone(readers.nvidia())

    def test_the_linux_module_is_the_one_loaded(self):
        """sensors.cpu_name() on Linux resolves to sensors_linux, not sensors_windows."""
        with mock.patch.dict(sys.modules):
            sys.modules.pop("usb_dashboard.sensors.windows", None)
            self.assertIs(platform_support.backend("sensors"), sensors_linux)
            self.assertNotIn("usb_dashboard.sensors.windows", sys.modules)


if __name__ == "__main__":
    unittest.main()
