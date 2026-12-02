"""Tests of the Linux sensors: the parsers with fake outputs, and the libraries replaced.

Nothing here runs lm-sensors, dmidecode, NVML or reads /proc: the command outputs are
samples in the form those tools print, and psutil and the libraries are fakes. The
behaviour on a real Linux machine is not tested here (see sensors_linux.py).
"""

import ctypes
import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from usb_dashboard.sensors import linux as sensors_linux

CPUINFO = """processor\t: 0
vendor_id\t: AuthenticAMD
model name\t: AMD Ryzen 5 5600X 6-Core Processor
cpu MHz\t\t: 3700.000
"""

# A sample of `sensors -j`: two processor-side chips, a graphics chip and a board chip.
SENSORS = {
    "k10temp-pci-00c3": {"Adapter": "PCI adapter",
                         "Tctl": {"temp1_input": 52.0, "temp1_max": 70.0},
                         "Tccd1": {"temp3_input": 48.0}},
    "amdgpu-pci-0300": {"Adapter": "PCI adapter",
                        "edge": {"temp1_input": 45.0},
                        "fan1": {"fan1_input": 800.0}},
    "nct6798-isa-0290": {"Adapter": "ISA adapter",
                         "fan2": {"fan2_input": 1100.0}},
}


def completed(stdout="", returncode=0):
    """What subprocess.run returns, faked."""
    return SimpleNamespace(stdout=stdout, returncode=returncode)


class CpuNameTest(unittest.TestCase):
    """The processor name, from the model name line of /proc/cpuinfo."""

    def test_the_model_name_is_shortened(self):
        """The AMD name becomes the short one, as on Windows."""
        self.assertEqual(sensors_linux.parse_cpu_name(CPUINFO), "Ryzen 5 5600X")

    def test_an_intel_name_loses_its_frequency(self):
        """The "@ 3.60GHz" part and the marketing words go."""
        text = "model name\t: Intel(R) Core(TM) i7-9700K CPU @ 3.60GHz\n"
        self.assertEqual(sensors_linux.parse_cpu_name(text), "i7-9700K")

    def test_no_model_name_gives_a_generic_name(self):
        """No such line, or an empty value: "CPU"."""
        self.assertEqual(sensors_linux.parse_cpu_name("cpu MHz : 3700\n"), "CPU")
        self.assertEqual(sensors_linux.parse_cpu_name("model name :   \n"), "CPU")

    def test_cpu_name_reads_proc_cpuinfo(self):
        """The file is read; an unreadable file gives the generic name."""
        with mock.patch("builtins.open", mock.mock_open(read_data=CPUINFO)) as opened:
            self.assertEqual(sensors_linux.cpu_name(), "Ryzen 5 5600X")
        opened.assert_called_once_with("/proc/cpuinfo", encoding="utf-8", errors="replace")
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertEqual(sensors_linux.cpu_name(), "CPU")


class PerfCountersTest(unittest.TestCase):
    """CPU usage and performance, through psutil (faked)."""

    def test_usage_and_performance_percentages(self):
        """The usage is psutil's; the performance is current over maximum frequency."""
        fake = mock.MagicMock()
        fake.cpu_percent.return_value = 12.5
        fake.cpu_freq.return_value = SimpleNamespace(current=2400.0, max=4800.0)
        with mock.patch.object(sensors_linux, "psutil", fake):
            counters = sensors_linux.PerfCounters("ignored", "ignored too")
            self.assertEqual(counters.read(), [12.5, 50.0])
        # The first sample is taken at start-up, so the first read compares with it.
        self.assertEqual(fake.cpu_percent.call_count, 2)

    def test_no_frequency_gives_no_performance(self):
        """A system without frequency information: performance None, usage still given."""
        fake = mock.MagicMock()
        fake.cpu_percent.return_value = 3.0
        fake.cpu_freq.return_value = None
        with mock.patch.object(sensors_linux, "psutil", fake):
            self.assertEqual(sensors_linux.PerfCounters().read(), [3.0, None])

    def test_no_counter_paths_on_linux(self):
        """Linux has no Windows counter paths to ask for."""
        self.assertEqual(sensors_linux.PERF_COUNTERS, ())


class SensorsTest(unittest.TestCase):
    """lm-sensors: the JSON document turned into named readings."""

    def test_the_readings_have_the_afterburner_names(self):
        """CPU temperature from the processor sensor; GPU temperature and fan; board fan."""
        readings = sensors_linux.parse_sensors(SENSORS)
        self.assertEqual(readings, {"CPU temperature": 52.0,
                                    "GPU temperature": 45.0,
                                    "GPU fan tach": 800.0,
                                    "nct6798 fan tach": 1100.0})

    def test_the_processor_sensor_wins_over_the_first_one(self):
        """A chip whose first temperature is a core, then the package: the package is kept."""
        document = {"coretemp-isa-0000": {"Core 0": {"temp2_input": 40.0},
                                          "Package id 0": {"temp1_input": 55.0}}}
        self.assertEqual(sensors_linux.parse_sensors(document)["CPU temperature"], 55.0)

    def test_without_a_named_sensor_the_first_temperature_is_used(self):
        """A processor chip that names no sensor of the usual kind: its first temperature."""
        document = {"zenpower-pci-00c3": {"SVI2": {"temp1_input": 41.0}}}
        self.assertEqual(sensors_linux.parse_sensors(document)["CPU temperature"], 41.0)

    def test_the_fastest_fan_of_a_device_is_kept(self):
        """Several fans of one device give one reading: the fastest."""
        document = {"amdgpu-pci-0300": {"fan1": {"fan1_input": 700.0},
                                        "fan2": {"fan2_input": 900.0}}}
        self.assertEqual(sensors_linux.parse_sensors(document)["GPU fan tach"], 900.0)

    def test_strings_and_empty_sections_are_ignored(self):
        """Descriptive fields and non-numeric values give no reading."""
        document = {"k10temp-pci-00c3": {"Adapter": "PCI adapter",
                                         "Tctl": {"temp1_input": "n/a"}},
                    "junk": "not a chip"}
        self.assertEqual(sensors_linux.parse_sensors(document), {})

    def test_read_monitoring_runs_sensors_as_json(self):
        """The command is `sensors -j`; its document becomes the readings."""
        runner = mock.Mock(return_value=completed(json.dumps(SENSORS)))
        readings = sensors_linux.read_monitoring(runner)
        runner.assert_called_once()
        self.assertEqual(runner.call_args[0][0], ["sensors", "-j"])
        self.assertEqual(readings["CPU temperature"], 52.0)

    def test_no_lm_sensors_gives_no_readings(self):
        """Not installed, failing, or printing something that is not JSON: {}."""
        missing = mock.Mock(side_effect=FileNotFoundError("sensors"))
        self.assertEqual(sensors_linux.read_monitoring(missing), {})
        failing = mock.Mock(return_value=completed("", returncode=1))
        self.assertEqual(sensors_linux.read_monitoring(failing), {})
        garbled = mock.Mock(return_value=completed("not json"))
        self.assertEqual(sensors_linux.read_monitoring(garbled), {})

    def test_afterburner_and_rivatuner_do_not_exist_here(self):
        """Their readers give nothing on Linux."""
        self.assertEqual(sensors_linux.read_afterburner(), {})
        self.assertIsNone(sensors_linux.read_rtss_fps())


class RamSpeedTest(unittest.TestCase):
    """The RAM speed from dmidecode, which needs root (not asked for here)."""

    def test_both_wordings_of_the_speed_are_read(self):
        """Newer dmidecode says "Memory Speed", older "Clock Speed"."""
        self.assertEqual(sensors_linux.parse_memory_speed(
            "\tConfigured Memory Speed: 3200 MT/s\n"), 3200)
        self.assertEqual(sensors_linux.parse_memory_speed(
            "\tConfigured Clock Speed: 2933 MT/s\n"), 2933)

    def test_an_empty_slot_or_no_text_gives_none(self):
        """"Unknown" (an empty slot) and an empty output: None."""
        self.assertIsNone(sensors_linux.parse_memory_speed(
            "\tConfigured Memory Speed: Unknown\n"))
        self.assertIsNone(sensors_linux.parse_memory_speed(""))

    def test_the_command_is_dmidecode_memory(self):
        """The first memory module's speed is what is returned."""
        runner = mock.Mock(return_value=completed("Configured Memory Speed: 3600 MT/s\n"))
        self.assertEqual(sensors_linux.ram_speed(runner), 3600)
        self.assertEqual(runner.call_args[0][0], ["dmidecode", "-t", "memory"])

    def test_without_root_or_dmidecode_the_speed_is_unknown(self):
        """dmidecode refuses without root (non-zero status), or is missing: None."""
        refused = mock.Mock(return_value=completed("", returncode=1))
        self.assertIsNone(sensors_linux.ram_speed(refused))
        missing = mock.Mock(side_effect=FileNotFoundError("dmidecode"))
        self.assertIsNone(sensors_linux.ram_speed(missing))
        timed_out = mock.Mock(side_effect=subprocess.TimeoutExpired("dmidecode", 15))
        self.assertIsNone(sensors_linux.ram_speed(timed_out))


class NvidiaTest(unittest.TestCase):
    """The NVIDIA card through NVML, with the library faked."""

    def test_no_library_is_an_os_error(self):
        """Without the driver's library, the caller falls back on the other readings."""
        with self.assertRaises(OSError):
            sensors_linux.NvidiaGpu("libusb-dashboard-does-not-exist.so")

    def test_nvml_refusing_to_start_is_an_os_error(self):
        """The library is there but NVML does not start: OSError as well."""
        library = mock.MagicMock()
        library.nvmlInit_v2.return_value = 1
        with mock.patch.object(sensors_linux.ctypes, "CDLL", return_value=library):
            with self.assertRaises(OSError):
                sensors_linux.NvidiaGpu()

    def test_failed_calls_give_none_each(self):
        """A reading the driver refuses is None alone; the others are not affected."""
        library = mock.MagicMock()
        library.nvmlInit_v2.return_value = 0
        library.nvmlDeviceGetUtilizationRates.return_value = 0
        library.nvmlDeviceGetClockInfo.return_value = 1
        library.nvmlDeviceGetTemperature.return_value = 1
        with mock.patch.object(sensors_linux.ctypes, "CDLL", return_value=library):
            gpu = sensors_linux.NvidiaGpu()
        usage, clock, temperature = gpu.read()
        self.assertEqual(usage, 0)  # the call succeeded; the value it wrote is zero
        self.assertIsNone(clock)
        self.assertIsNone(temperature)

    def test_a_driver_without_fan_support_gives_no_fan(self):
        """An old driver lacks the fan function (AttributeError): no fan figure."""
        library = mock.MagicMock()
        library.nvmlInit_v2.return_value = 0
        library.nvmlDeviceGetNumFans.side_effect = AttributeError
        with mock.patch.object(sensors_linux.ctypes, "CDLL", return_value=library):
            self.assertIsNone(sensors_linux.NvidiaGpu().fan_rpm())

    def test_a_card_with_no_fan_gives_no_fan(self):
        """The driver refuses the fan count: None."""
        library = mock.MagicMock()
        library.nvmlInit_v2.return_value = 0
        library.nvmlDeviceGetNumFans.return_value = 1
        with mock.patch.object(sensors_linux.ctypes, "CDLL", return_value=library):
            self.assertIsNone(sensors_linux.NvidiaGpu().fan_rpm())

    def test_the_structures_match_the_nvml_layout(self):
        """Two unsigned ints for utilisation; version, index and speed for a fan."""
        self.assertEqual(ctypes.sizeof(sensors_linux._NvmlUtilization), 8)
        self.assertEqual(ctypes.sizeof(sensors_linux._NvmlFanSpeedInfo), 12)


class DriveAndMainTest(unittest.TestCase):
    """The disk usage of a mount point, and the diagnostics."""

    def test_drive_usage_is_the_percent_of_the_mount_point(self):
        """The mount point is used as it is named (no drive letter on Linux)."""
        fake = mock.MagicMock()
        fake.disk_usage.return_value = SimpleNamespace(percent=40.0)
        with mock.patch.object(sensors_linux, "psutil", fake):
            self.assertEqual(sensors_linux.drive_usage("/"), 40.0)
        fake.disk_usage.assert_called_once_with("/")

    def test_main_prints_what_it_can_read(self):
        """The diagnostics run with every source missing, and say so."""
        with mock.patch.object(sensors_linux, "cpu_name", return_value="Ryzen"), \
                mock.patch.object(sensors_linux, "read_monitoring", return_value={}), \
                mock.patch.object(sensors_linux, "NvidiaGpu", side_effect=OSError), \
                mock.patch.object(sensors_linux, "ram_speed", return_value=None), \
                mock.patch("sys.stdout") as stdout:
            sensors_linux.main()
        written = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn("Processor: Ryzen", written)
        self.assertIn("NVIDIA driver (NVML): not available", written)
        self.assertIn("RAM speed: unknown", written)


if __name__ == "__main__":
    unittest.main()
