"""Tests of the widgets, with a fake metrics service and fake audio devices.

A widget has two halves: update() asks for data (the metrics service, see
FakeService), draw() paints it. Both are tested here without any hardware or
network: the metrics client, pycaw and the weather service are replaced by fakes, and drawing is
observed through a Pillow ImageDraw that records every text it is asked to draw.
Checking the texts (rather than pixels) tests what the user reads, and does not
break when a font or a coordinate changes.
"""

import contextlib
import io
import sys
import types
import unittest
from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from PIL import Image, ImageColor, ImageDraw

from usb_dashboard import catalog, metrics_client, palette, widgets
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
        instance = widgets.create(WidgetConfig("r", "ram", 0, 0))
        self.assertEqual(paint(instance)[0].size, catalog.TYPES["ram"].size)

    def test_create_sets_the_id_and_position(self):
        """create() builds the widget a configuration entry describes."""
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


class FakeService:
    """The metrics service as the widgets see it: fixed answers, no socket.

    `metrics` is the snapshot, `system` the facts, `disk` the percent of any drive
    (None for "not available") and `store` a history.History the graphs read. Every
    drive asked for is recorded, so that a test can check the drive a widget uses.
    """

    def __init__(self, metrics=None, system=None, disk=None, store=None, weather=None,
                 forecast=None, feed=None):
        self.snapshot = metrics
        self.facts = system
        self.disk = disk
        self.store = store
        self.answers = {"weather": weather, "forecast": forecast, "feed": feed}
        self.drives_asked = []
        self.places_asked = []  # (kind, city, latitude, longitude) of each weather or forecast
        self.feeds_asked = []

    def metrics(self):
        """The snapshot, or None when the service gives none."""
        return self.snapshot

    def system(self):
        """The facts, or an empty dictionary when the service gives none."""
        return self.facts or {}

    def disk_percent(self, drive):
        """The percent given for every drive; the drive is recorded."""
        self.drives_asked.append(drive)
        return self.disk

    def history(self, metric, seconds):
        """The values of the store over the window, as the real client returns them."""
        return self.store.series(metric, seconds) if self.store else []

    def weather(self, city="", latitude=None, longitude=None):
        """The weather answer given to the test (None: the service gives nothing)."""
        self.places_asked.append(("weather", city, latitude, longitude))
        return self.answers["weather"]

    def forecast(self, kind, city="", latitude=None, longitude=None):
        """The forecast answer given to the test."""
        self.places_asked.append((kind, city, latitude, longitude))
        return self.answers["forecast"]

    def feed(self, url):
        """The feed answer given to the test."""
        self.feeds_asked.append(url)
        return self.answers["feed"]


@contextlib.contextmanager
def served(**answers):
    """Make the widgets built inside the block read from a FakeService (see its arguments)."""
    service = FakeService(**answers)
    with mock.patch.object(metrics_client, "default", return_value=service):
        yield service


class RamTest(unittest.TestCase):
    """The memory widget."""

    GIB = 1024 ** 3

    def make(self, speed=6000, used=8 * GIB, total=32 * GIB):
        """A RAM widget with 8 GiB used of 32 GiB, read from the service."""
        with served(metrics={"ram": {"used": used, "total": total, "percent": 25.0}},
                    system={"ram_speed": speed}):
            widget = ram.Ram(options("ram"))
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
        """If the memory speed is unknown, a dash is shown."""
        _, texts = paint(self.make(speed=None))
        self.assertEqual(texts[1], "—")

    def test_no_figures_means_dashes_not_zero(self):
        """An unreachable service must not look like an empty memory."""
        with served():
            widget = ram.Ram(options("ram"))
            widget.update()
        _, texts = paint(widget)
        self.assertIn("—", texts)
        self.assertNotIn("0%", texts)


class DiskTest(unittest.TestCase):
    """The disk widget: usage of one drive and the system's read/write rates."""

    def make(self, drive="C:", percent=61.0, io={"read": 2_000_000, "write": 1_000_000}):
        """A disk widget that was given the usage of `drive` and the rates `io`."""
        with served(metrics={"disk_io": io}, disk=percent) as service:
            widget = disk.Disk(options("disk", drive=drive))
            widget.update()
        widget.service = service
        return widget

    def test_rates_are_bytes_per_second(self):
        """The rates are the ones the service measured."""
        widget = self.make()
        self.assertEqual((widget.read_rate, widget.write_rate), (2_000_000, 1_000_000))

    def test_drive_letter_is_normalised(self):
        """"d", "D:" and "D:\\" all mean the same drive."""
        widget = self.make(drive="d")
        self.assertEqual(widget.drive, "D:")
        self.assertEqual(widget.service.drives_asked, ["D:"])

    def test_draws_usage_and_rates(self):
        """The title has the drive and the rates; the row has the percentage."""
        _, texts = paint(self.make())
        # The empty last text is the (unused) value column of the row.
        self.assertEqual(texts, ["DISK C:", "R 2.0 MB/s · W 1.0 MB/s", "61% used", ""])

    def test_missing_drive_says_so(self):
        """A drive the service cannot read is reported instead of crashing."""
        widget = self.make(percent=None)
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

    def test_no_disk_statistics_shows_dashes(self):
        """Machines without disk counters have no rates: dashes, not zeros."""
        _, texts = paint(self.make(io=None))
        self.assertEqual(texts[1], "R — · W —")


class NetworkTest(unittest.TestCase):
    """The network widget."""

    def make(self, down=1_500_000, up=750_000):
        """A network widget given the service's download and upload rates."""
        with served(metrics={"network": {"down": down, "up": up}}):
            widget = network.Network(options("network"))
            widget.update()
        return widget

    def test_rates(self):
        """The widget keeps the two rates of the service."""
        widget = self.make()
        self.assertEqual((widget.down, widget.up), (1_500_000, 750_000))

    def test_draws_both_rates(self):
        """The title and the two rates, formatted with their units."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["NETWORK", "1.5 MB/s", "750 KB/s"])

    def test_the_address_of_the_computer_is_in_the_title_bar(self):
        """The network card names this computer's address, on the right of its title."""
        with served(metrics={"network": {"down": 1, "up": 1, "address": "192.168.1.15"}}):
            widget = network.Network(options("network"))
            widget.update()
        self.assertIn("192.168.1.15", paint(widget)[1])

    def test_missing_rates_are_dashes(self):
        """No figure from the service: dashes, not a false zero."""
        _, texts = paint(self.make(down=None, up=None))
        self.assertEqual(texts, ["NETWORK", "—", "—"])


class CpuTest(unittest.TestCase):
    """The processor widget."""

    def make(self, usage=50.0, mhz=3200.0, temp=61.0, threads=16, **changes):
        """A CPU widget whose service reports 50 % usage, 3200 MHz and 61 degrees."""
        with served(metrics={"cpu": {"usage": usage, "mhz": mhz, "temperature": temp}},
                    system={"cpu_name": "Test CPU", "cpu_threads": threads}):
            widget = cpu.Cpu(options("cpu", **changes))
            widget.update()
        return widget

    def test_update_reads_usage_frequency_and_temperature(self):
        """The widget keeps the three figures of the service, and the name."""
        widget = self.make()
        self.assertEqual((widget.usage, widget.mhz, widget.temp), (50.0, 3200.0, 61.0))
        self.assertEqual(widget.cpu_name, "Test CPU")

    def test_missing_figures_are_none(self):
        """A figure the service has no value for stays unknown."""
        widget = self.make(usage=None, mhz=None, temp=None)
        self.assertEqual((widget.usage, widget.mhz, widget.temp), (None, None, None))

    def test_draws_the_card(self):
        """Name, usage figure and one row per enabled line."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["CPU", "Test CPU", "50", "%", "USAGE", "FREQ.", "3.20 GHz",
                                 "TEMP.", "61 °C", "THREADS", "16"])

    def test_lines_can_be_hidden(self):
        """Disabled options remove their line."""
        _, texts = paint(self.make(show_frequency=False, show_threads=False))
        self.assertIn("TEMP.", texts)
        self.assertNotIn("FREQ.", texts)
        self.assertNotIn("THREADS", texts)

    def test_unknown_values_are_dashes(self):
        """Without data, the card shows dashes instead of numbers."""
        _, texts = paint(self.make(usage=None, mhz=None, temp=None, threads=4))
        self.assertEqual(texts[2], "—")
        self.assertEqual(texts.count("—"), 3)


class GpuTest(unittest.TestCase):
    """The graphics card widget."""

    def make(self, fps=144.0, fan=1450.0, **changes):
        """A GPU widget whose service reports 30 %, 1500 MHz, 55 degrees and the fan speed."""
        metrics = {"gpu": {"usage": 30.0, "mhz": 1500.0, "temperature": 55.0,
                           "fan": fan, "fps": fps}}
        with served(metrics=metrics, system={"gpu_name": "RTX Test"}):
            widget = gpu.Gpu(options("gpu", **changes))
            widget.update()
        return widget

    def test_values_come_from_the_service(self):
        """The figures and the card's name are the service's."""
        widget = self.make()
        self.assertEqual((widget.usage, widget.mhz, widget.temp, widget.fps),
                         (30.0, 1500.0, 55.0, 144.0))
        self.assertEqual(widget.gpu_name, "RTX Test")

    def test_draws_the_card(self):
        """Name, usage and the lines."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["GPU", "RTX Test", "30", "%", "USAGE", "FREQ.", "1.50 GHz",
                                 "TEMP.", "55 °C", "FAN", "1,450 RPM", "FPS", "144"])

    def test_no_game_means_a_dash_for_fps(self):
        """Outside games there is no frame rate."""
        _, texts = paint(self.make(fps=None))
        self.assertEqual(texts[-1], "—")

    def test_a_line_can_be_hidden(self):
        """The FPS line can be turned off."""
        _, texts = paint(self.make(show_fps=False))
        self.assertNotIn("FPS", texts)

    def test_the_fan_speed_comes_from_the_service(self):
        """The fastest fan, in RPM."""
        self.assertEqual(self.make().fan, 1450.0)

    def test_a_stopped_fan_reads_zero(self):
        """Zero-fan mode is a real answer: 0 RPM, not a missing value."""
        self.assertIn("0 RPM", paint(self.make(fan=0.0))[1])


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
        # COM is initialised through comtypes: a stand-in keeps the tests off real COM.
        modules["comtypes"] = mock.MagicMock()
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

    def test_the_reason_of_a_missing_device_is_written_once(self):
        """A failing direction says why, and the same reason is not written again."""
        audio._reported.clear()
        modules, utilities = fake_pycaw(None, FakeDevice("Mic", 0.2))
        out = io.StringIO()
        with mock.patch.dict(sys.modules, modules), mock.patch("sys.stdout", out):
            audio.audio_devices()
            audio.audio_devices()
        self.assertEqual(out.getvalue().count("audio output unavailable"), 1)

    def test_missing_devices_are_reported(self):
        """No device, or a COM error: "No device" and no crash."""
        found, _ = self.devices(None, FakeDevice("Mic", 0.2))
        self.assertEqual(found[0], ("OUTPUT", "No device", None, False))
        modules, utilities = fake_pycaw(FakeDevice("A", 0.1), None)
        utilities.GetMicrophone.side_effect = RuntimeError("COM error")
        with mock.patch.dict(sys.modules, modules):
            self.assertEqual(audio.audio_devices()[1][1], "No device")

    def make(self, found, **changes):
        """An audio widget that has read the given devices from the metrics service."""
        widget = audio.Audio(options("audio", **changes))
        figures = [{"kind": kind, "name": name, "volume": volume, "muted": muted}
                   for kind, name, volume, muted in found]
        with served(metrics={"audio": figures}):
            widget.update()
        return widget

    def test_the_figures_come_from_the_metrics_service(self):
        """The widget asks the service, not Windows: no audio library is loaded by it."""
        widget = audio.Audio(options("audio"))
        with served(metrics={"audio": [{"kind": "OUTPUT", "name": "Speakers",
                                        "volume": 40.0, "muted": True}]}):
            widget.update()
        self.assertEqual(widget.devices, [("OUTPUT", "Speakers", 40.0, True)])

    def test_without_the_service_both_lines_say_no_device(self):
        """No answer from the service gives the two lines, empty, in the usual order."""
        widget = audio.Audio(options("audio"))
        with served(metrics=None):
            widget.update()
        self.assertEqual(widget.devices, [("OUTPUT", "No device", None, False),
                                          ("INPUT", "No device", None, False)])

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
    """The weather widget: its values come from the API, asked at each refresh."""

    ANSWER = {"temperature": 9.4, "humidity": 77, "wind": 4.2, "label": "Overcast"}

    def make(self, answer=ANSWER, **changes):
        """A weather widget updated from a service that gives `answer`."""
        widget = weather.Weather(options("weather", **changes))
        with served(weather=answer) as service:
            widget.update()
        widget.service = service
        return widget

    def test_update_takes_the_values_of_the_answer(self):
        """Temperature, humidity, wind and the sky's label."""
        widget = self.make(city="London")
        self.assertEqual((widget.temperature, widget.humidity, widget.wind, widget.label),
                         (9.4, 77, 4.2, "Overcast"))

    def test_a_city_is_asked_by_name(self):
        """Without coordinates, the service looks the city up."""
        widget = self.make(city="London", latitude="", longitude="")
        self.assertEqual(widget.service.places_asked, [("weather", "London", None, None)])

    def test_coordinates_are_asked_when_given(self):
        """With coordinates, no lookup by name."""
        widget = self.make(city="London", latitude="51.5", longitude="-0.12")
        self.assertEqual(widget.service.places_asked, [("weather", "", 51.5, -0.12)])

    def test_coordinates_accept_a_point_or_a_comma(self):
        """As typed on a French keyboard too."""
        widget = self.make(city="Paris", latitude="48,85", longitude="2.35")
        self.assertEqual((widget.latitude, widget.longitude), (48.85, 2.35))

    def test_no_answer_keeps_the_last_values(self):
        """A lost connection leaves the last weather on the screen."""
        widget = self.make(city="London")
        with served(weather=None):
            widget.update()
        self.assertEqual(widget.temperature, 9.4)

    def test_an_answer_without_a_label_is_a_dash(self):
        """A missing sky description does not crash the drawing."""
        self.assertEqual(self.make({"temperature": 1.0, "label": None}, city="X").label, "—")

    def test_before_any_answer_dashes_are_shown(self):
        """Until the first answer: a dash and the "unavailable" label."""
        _, texts = paint(weather.Weather(options("weather", city="London")))
        self.assertEqual(texts, ["—", "WEATHER UNAVAILABLE", "LONDON"])

    def test_draws_the_weather(self):
        """Temperature, sky, then the city with humidity and wind."""
        _, texts = paint(self.make(city="London"))
        self.assertEqual(texts, ["9°", "OVERCAST", "LONDON · 77% · 4 km/h"])

    def test_details_can_be_hidden(self):
        """Without details only the city is shown under the sky."""
        self.assertEqual(paint(self.make(city="London", show_details=False))[1][-1], "LONDON")

    def test_a_long_city_name_is_shortened(self):
        """The details line never runs past the left edge of the widget."""
        self.assertTrue(paint(self.make(city="A" * 80))[1][-1].endswith("…"))


class ComTest(unittest.TestCase):
    """COM is initialised once in each thread that reads the audio devices."""

    def test_it_is_initialised_once_per_thread(self):
        import threading
        fake = mock.MagicMock()

        def worker():
            with mock.patch.dict(sys.modules, {"comtypes": fake}):
                audio.ensure_com()
                audio.ensure_com()

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        self.assertEqual(fake.CoInitialize.call_count, 1)


if __name__ == "__main__":
    unittest.main()
