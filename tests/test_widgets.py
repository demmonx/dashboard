"""Tests of the widgets, with fake sensors, a fake network and fake audio devices.

A widget has two halves: update() reads data from the machine, draw() paints it.
Both are tested here without any hardware: the readers in usb_dashboard.sensors,
psutil, pycaw and the weather service are replaced by fakes, and drawing is
observed through a Pillow ImageDraw that records every text it is asked to draw.
Checking the texts (rather than pixels) tests what the user reads, and does not
break when a font or a coordinate changes.
"""

import sys
import types
import unittest
from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from PIL import Image, ImageColor, ImageDraw

from usb_dashboard import catalog, palette, widgets
from usb_dashboard.config import WidgetConfig
from usb_dashboard.widgets import audio, clock, cpu, disk, gpu, network, ram, weather
from usb_dashboard.widgets.base import Widget


# Why record texts instead of comparing pictures: a picture changes with the font,
# the operating system's rendering and every pixel of layout, so such a test breaks
# for reasons unrelated to what it checks. The list of texts is stable, and it is
# what the user actually reads on the screen.


class RecordingDraw(ImageDraw.ImageDraw):
    """An ImageDraw that remembers the texts it draws, in order."""

    def __init__(self, image):
        super().__init__(image)
        self.texts = []

    def text(self, xy, text, *args, **kwargs):
        self.texts.append(text)
        return super().text(xy, text, *args, **kwargs)


def paint(widget):
    """Draw a widget on a blank image of its size; return (image, texts drawn)."""
    image = Image.new("RGB", widget.size, "black")
    draw = RecordingDraw(image)
    widget.draw(draw)
    return image, draw.texts


def options(kind, **changes):
    """The default options of a kind of widget, with some values changed."""
    return {**catalog.default_options(kind), **changes}


def pixel(color):
    """A palette colour as the (r, g, b) tuple that Pillow returns for a pixel."""
    return ImageColor.getrgb(color)[:3]


# The widgets that compute rates (disk, network) call time.monotonic() twice, once
# when built and once per update. Replacing the module they use with this fake makes
# the elapsed time exactly what the test says, so the rates can be compared exactly.


class FakeClock:
    """A stand-in for the time module: monotonic() returns the given values in turn."""

    def __init__(self, *values):
        self.values = list(values)

    def monotonic(self):
        return self.values.pop(0)


class BaseWidgetTest(unittest.TestCase):
    """The Widget base class and the widgets package."""

    def test_update_does_nothing_by_default(self):
        """A widget with no data to read needs no update()."""
        Widget.type = "ram"
        self.assertIsNone(Widget({}).update())

    def test_draw_must_be_written_by_each_kind(self):
        """The base class cannot draw: subclasses must."""
        Widget.type = "ram"
        with self.assertRaises(NotImplementedError):
            Widget({}).draw(None)

    def test_only_the_clock_and_the_timer_read_at_every_refresh(self):
        """Sensors are read every UPDATE_SECONDS; the cheap, time-driven widgets always."""
        always = {kind for kind, cls in widgets.CLASSES.items()
                  if cls.update_seconds == 0}
        self.assertEqual(always, {"clock", "timer"})
        self.assertEqual(Widget.update_seconds, 2.0)

    def test_size_comes_from_the_catalog(self):
        """Every instance of a kind has the size the catalog gives for it."""
        self.assertEqual(clock.Clock(options("clock")).size, catalog.TYPES["clock"].size)

    def test_every_kind_has_a_class_and_the_other_way_round(self):
        """The catalog and the classes must describe the same kinds."""
        self.assertEqual(set(widgets.CLASSES), set(catalog.TYPES))

    def test_every_widget_fits_in_its_catalog_size(self):
        """A widget must draw inside its rectangle: the daemon pastes it there."""
        with mock.patch.object(ram, "ram_speed", return_value=None):
            instance = widgets.create(WidgetConfig("r", "ram", 0, 0))
        self.assertEqual(paint(instance)[0].size, catalog.TYPES["ram"].size)

    def test_create_sets_the_id_and_position(self):
        """create() builds the widget a configuration entry describes."""
        with mock.patch.object(ram, "ram_speed", return_value=None):
            instance = widgets.create(WidgetConfig("memory", "ram", 7, 9))
        self.assertIsInstance(instance, ram.Ram)
        self.assertEqual((instance.id, instance.position), ("memory", (7, 9)))

    def test_create_copies_the_options(self):
        """Two widgets must never share (and change) one options dictionary."""
        entry = WidgetConfig("c", "clock", 0, 0)
        first, second = widgets.create(entry), widgets.create(entry)
        first.options["show_date"] = False
        self.assertTrue(second.options["show_date"])
        self.assertTrue(entry.options["show_date"])


class ClockTest(unittest.TestCase):
    """The clock widget."""

    def make(self, **changes):
        """A clock in UTC, set to Tuesday 5 March 2024, 14:07."""
        widget = clock.Clock(options("clock", timezone="UTC", **changes))
        widget.now = datetime(2024, 3, 5, 14, 7, tzinfo=timezone.utc)
        return widget

    def test_draws_the_time_and_the_date(self):
        """The time, then the weekday and the date in capitals."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["14:07", "TUESDAY", "5 MARCH"])

    def test_the_date_can_be_hidden(self):
        """With show_date off, only the time is drawn."""
        _, texts = paint(self.make(show_date=False))
        self.assertEqual(texts, ["14:07"])

    def test_update_reads_the_time_in_the_widgets_zone(self):
        """update() asks for the time in the widget's own time zone."""
        widget = clock.Clock(options("clock", timezone="Asia/Tokyo"))
        fixed = datetime(2024, 1, 1, tzinfo=timezone.utc)
        with mock.patch.object(clock, "datetime") as fake:
            fake.now.return_value = fixed
            widget.update()
        fake.now.assert_called_once_with(ZoneInfo("Asia/Tokyo"))
        self.assertEqual(widget.now, fixed)

    def test_underline_is_drawn(self):
        """The orange underline closes the header."""
        image, _ = paint(self.make())
        self.assertEqual(image.getpixel((100, 46)), pixel(palette.ACCENT))


class RamTest(unittest.TestCase):
    """The memory widget."""

    GIB = 1024 ** 3

    def make(self, speed=6000):
        """A RAM widget with 8 GiB used of 32 GiB."""
        with mock.patch.object(ram, "ram_speed", return_value=speed):
            widget = ram.Ram(options("ram"))
        memory = types.SimpleNamespace(used=8 * self.GIB, total=32 * self.GIB)
        with mock.patch.object(ram.psutil, "virtual_memory", return_value=memory):
            widget.update()
        return widget

    def test_update_reads_used_and_total(self):
        """update() keeps the bytes in use and the total."""
        widget = self.make()
        self.assertEqual((widget.used, widget.total), (8 * self.GIB, 32 * self.GIB))

    def test_draws_percentage_and_amounts(self):
        """The title bar has the speed; the row has the percentage and the GB."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["RAM", "6000 MT/s", "25%", "8.0 / 32 GB"])

    def test_unknown_speed_is_a_dash(self):
        """If the memory speed cannot be read, a dash is shown."""
        _, texts = paint(self.make(speed=None))
        self.assertEqual(texts[1], "—")

    def test_before_the_first_update_nothing_is_divided_by_zero(self):
        """A freshly built widget can already be drawn."""
        with mock.patch.object(ram, "ram_speed", return_value=None):
            widget = ram.Ram(options("ram"))
        self.assertEqual(paint(widget)[1][2], "0%")


class DiskTest(unittest.TestCase):
    """The disk widget: usage of one drive and the read/write rates."""

    def io(self, read, write):
        """Fake psutil disk counters."""
        return types.SimpleNamespace(read_bytes=read, write_bytes=write)

    def make(self, drive="C:", percent=61.0, usage_error=None):
        """A disk widget updated after 2 seconds, having read 4 MB and written 2 MB."""
        patches = mock.patch.multiple(
            disk.psutil, disk_io_counters=mock.Mock(side_effect=[self.io(0, 0)]))
        with patches, mock.patch.object(disk, "time", FakeClock(10.0)):
            widget = disk.Disk(options("disk", drive=drive))
        usage = mock.Mock(return_value=types.SimpleNamespace(percent=percent),
                          side_effect=usage_error)
        with mock.patch.object(disk.psutil, "disk_io_counters",
                               return_value=self.io(4_000_000, 2_000_000)), \
                mock.patch.object(disk.psutil, "disk_usage", usage), \
                mock.patch.object(disk, "time", FakeClock(12.0)):
            widget.update()
        widget.usage_call = usage
        return widget

    def test_rates_are_bytes_per_second(self):
        """The rates are the difference between two readings over the elapsed time."""
        widget = self.make()
        self.assertEqual((widget.read_rate, widget.write_rate), (2_000_000, 1_000_000))

    def test_drive_letter_is_normalised(self):
        """"d", "D:" and "D:\\" all mean the same drive."""
        widget = self.make(drive="d")
        self.assertEqual(widget.drive, "D:")
        widget.usage_call.assert_called_once_with("D:\\")

    def test_draws_usage_and_rates(self):
        """The title has the drive and the rates; the row has the percentage."""
        _, texts = paint(self.make())
        # The empty last text is the (unused) value column of the row.
        self.assertEqual(texts, ["DISK C:", "R 2.0 MB/s · W 1.0 MB/s", "61% used", ""])

    def test_missing_drive_says_so(self):
        """An unplugged drive is reported instead of crashing."""
        widget = self.make(usage_error=OSError)
        self.assertIsNone(widget.percent)
        self.assertIn("Drive unavailable", paint(widget)[1])

    def test_bar_turns_red_when_nearly_full(self):
        """Above 90 % the bar uses the error colour."""
        image, _ = paint(self.make(percent=95.0))
        self.assertEqual(image.getpixel((10, 42)), pixel(palette.ERROR))

    def test_bar_is_accent_colour_otherwise(self):
        """Below 90 % the bar uses the accent colour."""
        image, _ = paint(self.make(percent=50.0))
        self.assertEqual(image.getpixel((10, 42)), pixel(palette.ACCENT))

    def test_no_disk_statistics(self):
        """Machines without disk counters keep the rates at zero."""
        with mock.patch.object(disk.psutil, "disk_io_counters", return_value=None), \
                mock.patch.object(disk.psutil, "disk_usage",
                                  return_value=types.SimpleNamespace(percent=1.0)):
            widget = disk.Disk(options("disk"))
            widget.update()
        self.assertEqual((widget.read_rate, widget.write_rate), (0.0, 0.0))


class NetworkTest(unittest.TestCase):
    """The network widget."""

    def counters(self, received, sent):
        """Fake psutil network counters."""
        return types.SimpleNamespace(bytes_recv=received, bytes_sent=sent)

    def make(self):
        """A network widget that saw 3 MB down and 1.5 MB up in 2 seconds."""
        with mock.patch.object(network.psutil, "net_io_counters",
                               return_value=self.counters(0, 0)), \
                mock.patch.object(network, "time", FakeClock(5.0)):
            widget = network.Network(options("network"))
        with mock.patch.object(network.psutil, "net_io_counters",
                               return_value=self.counters(3_000_000, 1_500_000)), \
                mock.patch.object(network, "time", FakeClock(7.0)):
            widget.update()
        return widget

    def test_rates(self):
        """The rates are the byte difference over the elapsed time."""
        widget = self.make()
        self.assertEqual((widget.down, widget.up), (1_500_000, 750_000))

    def test_draws_both_rates(self):
        """The title and the two rates, formatted with their units."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["NETWORK", "1.5 MB/s", "750 KB/s"])


class CpuTest(unittest.TestCase):
    """The processor widget."""

    def make(self, counters=(50.0, 80.0), temp=61.0, **changes):
        """A CPU widget with fake counters: 50 % usage, 80 % of a 4000 MHz base."""
        fake_counters = mock.Mock()
        fake_counters.read.return_value = list(counters)
        with mock.patch.object(cpu, "PerfCounters", return_value=fake_counters), \
                mock.patch.object(cpu.psutil, "cpu_freq",
                                  return_value=types.SimpleNamespace(max=4000)), \
                mock.patch.object(cpu, "cpu_name", return_value="Test CPU"):
            widget = cpu.Cpu(options("cpu", **changes))
        afterburner = {"CPU temperature": temp} if temp is not None else {}
        with mock.patch.object(cpu, "read_afterburner", return_value=afterburner):
            widget.update()
        return widget

    def test_update_computes_usage_frequency_and_temperature(self):
        """The frequency is the base one scaled by the performance counter."""
        widget = self.make()
        self.assertEqual((widget.usage, widget.mhz, widget.temp), (50.0, 3200.0, 61.0))

    def test_usage_is_capped_at_100(self):
        """Boosting CPUs can report more than 100 %: show 100 at most."""
        self.assertEqual(self.make(counters=(130.0, 80.0)).usage, 100.0)

    def test_counters_that_fail_give_none(self):
        """A counter with no value leaves the figure unknown."""
        widget = self.make(counters=(None, None), temp=None)
        self.assertEqual((widget.usage, widget.mhz, widget.temp), (None, None, None))

    def test_no_base_frequency_means_no_frequency(self):
        """Without a base frequency the performance percentage means nothing."""
        with mock.patch.object(cpu, "PerfCounters"), \
                mock.patch.object(cpu.psutil, "cpu_freq", return_value=None), \
                mock.patch.object(cpu, "cpu_name", return_value="x"):
            widget = cpu.Cpu(options("cpu"))
        widget.counters.read.return_value = [10.0, 90.0]
        with mock.patch.object(cpu, "read_afterburner", return_value={}):
            widget.update()
        self.assertIsNone(widget.mhz)

    def test_draws_the_card(self):
        """Name, usage figure and one row per enabled line."""
        with mock.patch.object(cpu.psutil, "cpu_count", return_value=16):
            _, texts = paint(self.make())
        self.assertEqual(texts, ["CPU", "Test CPU", "50", "%", "USAGE", "FREQ.", "3.20 GHz",
                                 "TEMP.", "61 °C", "THREADS", "16"])

    def test_lines_can_be_hidden(self):
        """Disabled options remove their line."""
        with mock.patch.object(cpu.psutil, "cpu_count", return_value=16):
            _, texts = paint(self.make(show_frequency=False, show_threads=False))
        self.assertIn("TEMP.", texts)
        self.assertNotIn("FREQ.", texts)
        self.assertNotIn("THREADS", texts)

    def test_unknown_values_are_dashes(self):
        """Without data, the card shows dashes instead of numbers."""
        with mock.patch.object(cpu.psutil, "cpu_count", return_value=4):
            _, texts = paint(self.make(counters=(None, None), temp=None))
        self.assertEqual(texts[2], "—")
        self.assertEqual(texts.count("—"), 3)

    def test_name_is_shortened(self):
        """The registry's long name becomes a short one."""
        key = mock.MagicMock()
        key.__enter__.return_value = key
        with mock.patch.object(cpu.winreg if hasattr(cpu, "winreg") else __import__("winreg"),
                               "OpenKey", return_value=key), \
                mock.patch("winreg.QueryValueEx",
                           return_value=("AMD Ryzen 5 5600X 6-Core Processor", 1)):
            self.assertEqual(cpu.cpu_name(), "Ryzen 5 5600X")

    def test_name_falls_back_when_the_registry_cannot_be_read(self):
        """No registry entry: a generic name."""
        with mock.patch("winreg.OpenKey", side_effect=OSError):
            self.assertEqual(cpu.cpu_name(), "CPU")


class GpuTest(unittest.TestCase):
    """The graphics card widget."""

    def make(self, nvidia=True, rtss=144.0, afterburner=None, **changes):
        """A GPU widget on a fake NVIDIA card (30 %, 1500 MHz, 55 degrees)."""
        card = mock.Mock()
        card.name = "RTX Test"
        card.read.return_value = (30.0, 1500.0, 55.0)
        card.fan_rpm.return_value = 1450.0
        build = mock.Mock(return_value=card) if nvidia else mock.Mock(side_effect=OSError)
        with mock.patch.object(gpu, "NvidiaGpu", build):
            widget = gpu.Gpu(options("gpu", **changes))
        with mock.patch.object(gpu, "read_afterburner", return_value=afterburner or {}), \
                mock.patch.object(gpu, "read_rtss_fps", return_value=rtss):
            widget.update()
        return widget

    def test_values_come_from_nvml(self):
        """With an NVIDIA card, the figures come from its driver."""
        widget = self.make()
        self.assertEqual((widget.usage, widget.mhz, widget.temp, widget.fps),
                         (30.0, 1500.0, 55.0, 144.0))
        self.assertEqual(widget.gpu_name, "RTX Test")

    def test_without_nvidia_afterburner_is_used(self):
        """Other cards fall back on MSI Afterburner's readings."""
        widget = self.make(nvidia=False, rtss=None, afterburner={
            "GPU usage": 20.0, "Core clock": 1000.0, "GPU temperature": 44.0,
            "Framerate": 60.0})
        self.assertEqual((widget.usage, widget.mhz, widget.temp, widget.fps),
                         (20.0, 1000.0, 44.0, 60.0))
        self.assertEqual(widget.gpu_name, "GPU")

    def test_rtss_has_priority_for_the_frame_rate(self):
        """RTSS knows which game is in the foreground."""
        widget = self.make(rtss=90.0, afterburner={"Framerate": 60.0})
        self.assertEqual(widget.fps, 90.0)

    def test_draws_the_card(self):
        """Name, usage and the three lines."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["GPU", "RTX Test", "30", "%", "USAGE", "FREQ.", "1.50 GHz",
                                 "TEMP.", "55 °C", "FAN", "1,450 RPM", "FPS", "144"])

    def test_no_game_means_a_dash_for_fps(self):
        """Outside games there is no frame rate."""
        _, texts = paint(self.make(rtss=None))
        self.assertEqual(texts[-1], "—")

    def test_a_line_can_be_hidden(self):
        """The FPS line can be turned off."""
        _, texts = paint(self.make(show_fps=False))
        self.assertNotIn("FPS", texts)

    def test_the_fan_speed_comes_from_the_driver(self):
        """The card's fans are read from the NVIDIA driver, with nothing else to install."""
        self.assertEqual(self.make().fan, 1450.0)

    def test_a_stopped_fan_reads_zero(self):
        """Zero-fan mode is a real answer: 0 RPM, not a missing value."""
        widget = self.make()
        widget.nvidia.fan_rpm.return_value = 0.0
        with mock.patch.object(gpu, "read_afterburner", return_value={}), \
                mock.patch.object(gpu, "read_rtss_fps", return_value=None):
            widget.update()
        self.assertEqual(widget.fan, 0.0)
        self.assertIn("0 RPM", paint(widget)[1])

    def test_without_nvidia_afterburners_tachometer_is_used(self):
        """Other cards fall back on Afterburner's tachometer (RPM), not its percentage."""
        widget = self.make(nvidia=False, afterburner={"Fan tachometer": 900.0, "Fan speed": 40.0})
        self.assertEqual(widget.fan, 900.0)

    def test_the_fan_is_a_dash_when_unknown(self):
        """No driver fan reading and no tachometer: a dash."""
        widget = self.make(nvidia=False)
        self.assertIsNone(widget.fan)
        self.assertIn("—", paint(widget)[1])

    def test_the_fan_line_can_be_hidden(self):
        """The fan line can be turned off, which gives the card its three lines back."""
        texts = paint(self.make(show_fan=False))[1]
        self.assertNotIn("FAN", texts)


class FakeDevice:
    """A Windows audio device as pycaw presents it."""

    def __init__(self, name, volume, muted=False):
        self.FriendlyName = name
        self.EndpointVolume = mock.Mock()
        self.EndpointVolume.GetMasterVolumeLevelScalar.return_value = volume
        self.EndpointVolume.GetMute.return_value = muted


def fake_pycaw(speakers, microphone):
    """A fake pycaw module whose default devices are the given objects."""
    utilities = mock.Mock()
    utilities.GetSpeakers.return_value = speakers
    utilities.GetMicrophone.return_value = microphone
    package = types.ModuleType("pycaw")
    module = types.ModuleType("pycaw.pycaw")
    module.AudioUtilities = utilities
    return {"pycaw": package, "pycaw.pycaw": module}, utilities


class AudioTest(unittest.TestCase):
    """The audio widget."""

    def devices(self, speakers, microphone):
        """What audio_devices() returns with the given fake devices."""
        modules, utilities = fake_pycaw(speakers, microphone)
        with mock.patch.dict(sys.modules, modules):
            return audio.audio_devices(), utilities

    def test_reads_volume_and_mute(self):
        """Each device gives its name, its volume in percent and its mute state."""
        found, _ = self.devices(FakeDevice("Speakers", 0.5), FakeDevice("Mic", 0.8, True))
        self.assertEqual(found, [("OUTPUT", "Speakers", 50.0, False),
                                 ("INPUT", "Mic", 80.0, True)])

    def test_raw_devices_are_wrapped(self):
        """Some pycaw versions return the raw COM object, which has no name."""
        raw = object()
        wrapped = FakeDevice("Wrapped", 0.1)
        modules, utilities = fake_pycaw(raw, FakeDevice("Mic", 0.2))
        utilities.CreateDevice.return_value = wrapped
        with mock.patch.dict(sys.modules, modules):
            found = audio.audio_devices()
        utilities.CreateDevice.assert_called_once_with(raw)
        self.assertEqual(found[0][1], "Wrapped")

    def test_missing_devices_are_reported(self):
        """No device, or a COM error: "No device" and no crash."""
        found, _ = self.devices(None, FakeDevice("Mic", 0.2))
        self.assertEqual(found[0], ("OUTPUT", "No device", None, False))
        modules, utilities = fake_pycaw(FakeDevice("A", 0.1), None)
        utilities.GetMicrophone.side_effect = RuntimeError("COM error")
        with mock.patch.dict(sys.modules, modules):
            self.assertEqual(audio.audio_devices()[1][1], "No device")

    def make(self, found, **changes):
        """An audio widget that has read the given devices."""
        widget = audio.Audio(options("audio", **changes))
        with mock.patch.object(audio, "audio_devices", return_value=found):
            widget.update()
        return widget

    def test_draws_one_line_per_device(self):
        """Kind, name and volume of each device."""
        widget = self.make([("OUTPUT", "Speakers", 50.0, False), ("INPUT", "Mic", 80.0, False)])
        self.assertEqual(paint(widget)[1],
                         ["AUDIO", "OUTPUT", "Speakers", "50%", "INPUT", "Mic", "80%"])

    def test_muted_device_says_so(self):
        """A muted device shows MUTED instead of the volume."""
        widget = self.make([("OUTPUT", "Speakers", 50.0, True), ("INPUT", "Mic", 80.0, False)])
        self.assertIn("MUTED", paint(widget)[1])
        self.assertNotIn("50%", paint(widget)[1])

    def test_unknown_volume_is_a_dash(self):
        """A device with no volume (missing) shows a dash."""
        widget = self.make([("OUTPUT", "No device", None, False), ("INPUT", "Mic", 1.0, False)])
        self.assertIn("—", paint(widget)[1])

    def test_a_direction_can_be_hidden(self):
        """With the input off, only the output line is drawn."""
        widget = self.make([("OUTPUT", "Speakers", 50.0, False), ("INPUT", "Mic", 80.0, False)],
                           show_input=False)
        self.assertNotIn("INPUT", paint(widget)[1])
        self.assertIn("OUTPUT", paint(widget)[1])

    def test_long_names_are_shortened(self):
        """A very long device name is cut so that it cannot overlap the volume."""
        name = "A very long sound card name " * 5
        texts = paint(self.make([("OUTPUT", name, 10.0, False)]))[1]
        self.assertTrue(texts[2].endswith("…"))


class StopLoop(Exception):
    """Raised by a fake sleep to leave the weather thread's endless loop."""


class WeatherTest(unittest.TestCase):
    """The weather widget, without network and without its background thread."""

    def make(self, **changes):
        """A weather widget whose thread is not started."""
        with mock.patch.object(weather.threading, "Thread") as thread:
            widget = weather.Weather(options("weather", **changes))
        widget.thread = thread
        return widget

    CURRENT = {"current": {"temperature_2m": 9.4, "relative_humidity_2m": 77,
                           "wind_speed_10m": 4.2, "weather_code": 3}}

    def test_the_thread_is_started(self):
        """The data is fetched in the background, so the dashboard never waits."""
        widget = self.make()
        widget.thread.return_value.start.assert_called_once()

    def test_coordinates_are_read_with_a_point_or_a_comma(self):
        """The coordinates may be typed with a decimal comma."""
        widget = self.make(latitude="43,6", longitude="1.4")
        self.assertEqual((widget.latitude, widget.longitude), (43.6, 1.4))

    def test_empty_coordinates_mean_look_the_city_up(self):
        """Without coordinates the widget searches the city by name."""
        widget = self.make(latitude="", longitude="")
        self.assertEqual((widget.latitude, widget.longitude), (None, None))

    def test_locate_finds_the_city(self):
        """The geocoding service gives the city's coordinates."""
        widget = self.make(city="Lyon", latitude="", longitude="")
        answer = {"results": [{"latitude": 45.7, "longitude": 4.8}]}
        with mock.patch.object(weather, "_get_json", return_value=answer) as fetch:
            widget._locate()
        self.assertIn("name=Lyon", fetch.call_args[0][0])
        self.assertEqual((widget.latitude, widget.longitude), (45.7, 4.8))

    def test_fetch_stores_the_weather(self):
        """The forecast service gives temperature, humidity, wind and the sky."""
        widget = self.make()
        with mock.patch.object(weather, "_get_json", return_value=self.CURRENT):
            widget._fetch()
        self.assertEqual((widget.temperature, widget.humidity, widget.wind, widget.label),
                         (9.4, 77, 4.2, "Overcast"))

    def test_an_unknown_weather_code_is_a_dash(self):
        """A code that is not in the table does not crash."""
        widget = self.make()
        answer = {"current": {**self.CURRENT["current"], "weather_code": 1234}}
        with mock.patch.object(weather, "_get_json", return_value=answer):
            widget._fetch()
        self.assertEqual(widget.label, "—")

    def run_loop(self, widget, **patches):
        """Run one turn of the refresh loop; return the delay it chose to sleep."""
        with mock.patch.object(weather.time, "sleep", side_effect=StopLoop) as sleep, \
                mock.patch.multiple(widget, **patches):
            with self.assertRaises(StopLoop):
                widget._refresh_loop()
        return sleep.call_args[0][0]

    def test_loop_waits_ten_minutes_after_success(self):
        """After a good answer the next request is far away."""
        widget = self.make()
        delay = self.run_loop(widget, _fetch=mock.Mock())
        self.assertEqual(delay, weather.WEATHER_SECONDS)

    def test_loop_locates_the_city_first_when_needed(self):
        """Without coordinates the loop looks the city up before asking the weather."""
        widget = self.make(latitude="", longitude="")
        locate, fetch = mock.Mock(), mock.Mock()
        self.run_loop(widget, _locate=locate, _fetch=fetch)
        locate.assert_called_once()
        fetch.assert_called_once()

    def test_loop_retries_soon_when_nothing_arrived_yet(self):
        """A failure before any data means: try again in a minute."""
        widget = self.make()
        delay = self.run_loop(widget, _fetch=mock.Mock(side_effect=OSError))
        self.assertEqual(delay, weather.RETRY_SECONDS)

    def test_loop_keeps_the_old_data_after_a_failure(self):
        """Once there is something to show, a failure does not speed up the requests."""
        widget = self.make()
        widget.temperature = 12.0
        delay = self.run_loop(widget, _fetch=mock.Mock(side_effect=OSError))
        self.assertEqual(delay, weather.WEATHER_SECONDS)
        self.assertEqual(widget.temperature, 12.0)

    def test_draws_the_weather(self):
        """Temperature, sky, then the city with humidity and wind."""
        widget = self.make(city="London")
        widget.temperature, widget.humidity, widget.wind, widget.label = 9.4, 77, 4.2, "Overcast"
        _, texts = paint(widget)
        self.assertEqual(texts, ["9°", "OVERCAST", "LONDON · 77% · 4 km/h"])

    def test_details_can_be_hidden(self):
        """Without details only the city is shown under the sky."""
        widget = self.make(city="London", show_details=False)
        widget.temperature, widget.humidity, widget.wind = 9.4, 77, 4.2
        self.assertEqual(paint(widget)[1][-1], "LONDON")

    def test_before_any_answer_dashes_are_shown(self):
        """Until the first answer: a dash and the "unavailable" label."""
        _, texts = paint(self.make(city="London"))
        self.assertEqual(texts, ["—", "WEATHER UNAVAILABLE", "LONDON"])

    def test_a_long_city_name_is_shortened(self):
        """The details line never runs past the left edge of the widget."""
        widget = self.make(city="A" * 80)
        self.assertTrue(paint(widget)[1][-1].endswith("…"))


if __name__ == "__main__":
    unittest.main()
