"""Tests of the lookup of a figure by the words of its name."""

import unittest
from unittest import mock

from usb_dashboard import readings
from usb_dashboard.widgets import cpu

from tests.test_widgets import options, paint


class FindReadingTest(unittest.TestCase):
    """find_reading(): a figure found by the words of its name."""

    VALUES = {"GPU temperature": 40.0, "CPU temperature": 61.0, "CPU temperature (max)": 90.0,
              "Fan speed": 30.0}

    def test_every_word_must_be_in_the_name(self):
        """All the words are required, in any order."""
        self.assertEqual(readings.find_reading(self.VALUES, ["temperature", "gpu"]), 40.0)

    def test_case_is_ignored(self):
        """The programs spell their names differently."""
        self.assertEqual(readings.find_reading({"Cpu TEMP": 7.0}, ["CPU", "temp"]), 7.0)

    def test_excluded_words_skip_a_name(self):
        """A "gpu" reading is not the CPU one."""
        values = {"GPU temperature": 40.0}
        self.assertIsNone(readings.find_reading(values, ["temperature"], exclude=["gpu"]))

    def test_the_plainest_name_wins(self):
        """"CPU temperature" is preferred to "CPU temperature (max)"."""
        self.assertEqual(readings.find_reading(self.VALUES, ["cpu", "temperature"]), 61.0)

    def test_nothing_found_gives_none(self):
        """No match, or no readings at all."""
        self.assertIsNone(readings.find_reading(self.VALUES, ["toaster"]))
        self.assertIsNone(readings.find_reading({}, ["cpu"]))

    def test_a_value_of_zero_is_a_value(self):
        """A reading of 0 is not "missing" (a stopped fan reads 0)."""
        self.assertEqual(readings.find_reading({"Fan": 0.0}, ["fan"]), 0.0)


class CpuTemperatureTest(unittest.TestCase):
    """cpu_temperature(): whatever the program calls it."""

    def test_the_usual_name(self):
        """The common spelling is found."""
        self.assertEqual(readings.cpu_temperature({"CPU temperature": 55.0}), 55.0)

    def test_other_spellings(self):
        """Machines with a numbered or described sensor are found too."""
        self.assertEqual(readings.cpu_temperature({"CPU1 temperature": 50.0}), 50.0)
        self.assertEqual(readings.cpu_temperature({"CPU package temp": 70.0}), 70.0)

    def test_the_graphics_card_is_not_the_cpu(self):
        """Only a GPU reading is present: the CPU temperature is unknown."""
        self.assertIsNone(readings.cpu_temperature({"GPU temperature": 40.0}))


class CpuWidgetTemperatureTest(unittest.TestCase):
    """The processor card finds the temperature whatever it is called."""

    def test_a_numbered_sensor_is_used(self):
        """"CPU1 temperature" gives the temperature (it used to give a dash)."""
        with mock.patch.object(cpu, "PerfCounters"), \
                mock.patch.object(cpu.psutil, "cpu_freq", return_value=None), \
                mock.patch.object(cpu, "cpu_name", return_value="x"):
            widget = cpu.Cpu(options("cpu"))
        widget.counters.read.return_value = [1.0, 1.0]
        with mock.patch.object(cpu, "read_afterburner", return_value={"CPU1 temperature": 58.0}):
            widget.update()
        self.assertEqual(widget.temp, 58.0)


if __name__ == "__main__":
    unittest.main()
