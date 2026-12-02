"""Tests of the number formats, the drawing helpers and the screen protocol."""

import unittest
from unittest import mock

from PIL import Image, ImageDraw

from usb_dashboard.utils import drawing
from usb_dashboard import usb_screen
class FormatTest(unittest.TestCase):
    """Number and rate formats."""

    def test_decimal_point_and_fixed_decimals(self):
        """Numbers use a decimal point and the requested number of decimals."""
        self.assertEqual(drawing.fmt(3.14159, 2), "3.14")
        self.assertEqual(drawing.fmt(7), "7")

    def test_transfer_rates(self):
        """Rates pick the unit that keeps the number short, from B/s to GB/s."""
        self.assertEqual(drawing.format_rate(12), "12 B/s")
        self.assertEqual(drawing.format_rate(1_500), "1.5 KB/s")
        self.assertEqual(drawing.format_rate(2_500_000), "2.5 MB/s")
        self.assertEqual(drawing.format_rate(150_000_000), "150 MB/s")
        self.assertEqual(drawing.format_rate(3e9), "3.0 GB/s")

    def test_missing_value_is_a_dash(self):
        """A sensor with no value shows a dash, and a value is formatted by the given function."""
        self.assertEqual(drawing.maybe(None, str), "—")
        self.assertEqual(drawing.maybe(4, lambda v: f"{v}!"), "4!")

    def test_temperature_colors(self):
        """Grey when unknown, then white, orange from 75 degrees and red from 85."""
        self.assertEqual(drawing.temp_color(None), drawing.MUTED)
        self.assertEqual(drawing.temp_color(50), drawing.TEXT)
        self.assertEqual(drawing.temp_color(80), drawing.WARNING)
        self.assertEqual(drawing.temp_color(90), drawing.ERROR)


class DrawingTest(unittest.TestCase):
    """The drawing helpers, on a small image."""

    def setUp(self):
        self.image = Image.new("RGB", (200, 100), "black")
        self.draw = ImageDraw.Draw(self.image)

    def test_fit_keeps_short_text(self):
        """Text that already fits is returned unchanged."""
        font = drawing.get_font(12)
        self.assertEqual(drawing.fit(self.draw, "abc", font, 500), "abc")

    def test_fit_shortens_long_text_with_an_ellipsis(self):
        """Long text is cut and ends with an ellipsis, within the given width."""
        font = drawing.get_font(12)
        shortened = drawing.fit(self.draw, "a very long text indeed", font, 40)
        self.assertTrue(shortened.endswith("…"))
        self.assertLessEqual(self.draw.textlength(shortened, font=font), 40)

    def test_bar_fills_proportionally(self):
        """A bar at 50 percent is filled on its left half only."""
        drawing.bar(self.draw, 0, 0, 100, 50, color="#ff0000")
        self.assertEqual(self.image.getpixel((10, 2)), (255, 0, 0))
        self.assertNotEqual(self.image.getpixel((90, 2)), (255, 0, 0))

    def test_bar_ignores_missing_percent(self):
        """A bar with no value is an empty track."""
        drawing.bar(self.draw, 0, 0, 100, None, color="#ff0000")
        self.assertNotEqual(self.image.getpixel((10, 2)), (255, 0, 0))

    def test_a_fourth_row_stays_inside_the_card(self):
        """Four rows are packed closer, so the last one does not run past the card's edge."""
        baselines = []

        class Recorder(ImageDraw.ImageDraw):
            """An ImageDraw that remembers where each text is put."""

            def text(self, xy, text, *args, **kwargs):
                baselines.append((text, xy[1]))
                return super().text(xy, text, *args, **kwargs)

        items = [(f"L{i}", f"V{i}", "#ffffff") for i in range(4)]
        drawing.processor_card(Recorder(self.image), (0, 0, 199, 96), "GPU", "name", 50, items)
        last = dict(baselines)["V3"]
        self.assertLess(last, 96)  # inside the 97-pixel card
        three = dict(baselines)["V2"]
        self.assertLess(three, last)  # the rows are in order

    def test_three_rows_keep_their_usual_spacing(self):
        """With three rows the spacing is the usual 19 pixels."""
        baselines = {}

        class Recorder(ImageDraw.ImageDraw):
            """An ImageDraw that remembers where each text is put."""

            def text(self, xy, text, *args, **kwargs):
                baselines[text] = xy[1]
                return super().text(xy, text, *args, **kwargs)

        items = [(f"L{i}", f"V{i}", "#ffffff") for i in range(3)]
        drawing.processor_card(Recorder(self.image), (0, 0, 199, 96), "CPU", "name", 50, items)
        self.assertEqual(baselines["V1"] - baselines["V0"], 19)

    def test_card_rows_and_arrows_draw_something(self):
        """The card, rows, arrows and processor card all paint pixels without error."""
        drawing.card(self.draw, (0, 0, 199, 99), "TITLE", "subtitle")
        drawing.rows(self.draw, 5, 40, 150, (("label", "value", "#ffffff"),))
        drawing.arrow(self.draw, 100, 60, True, "#00ff00")
        drawing.arrow(self.draw, 120, 60, False, "#00ff00")
        drawing.processor_card(self.draw, (0, 0, 199, 99), "CPU", "name", 42,
                               (("A", "1", "#ffffff"),))
        self.assertIsNotNone(self.image.getbbox())


# The values below were worked out by hand from the screen's protocol, so that these
# tests check the code against the specification, not against itself: a mistake in
# a shift or a mask would make them fail instead of being repeated in the expectation.


class ProtocolTest(unittest.TestCase):
    """The screen's byte protocol, which needs no hardware."""

    def test_command_packs_four_10_bit_coordinates(self):
        """The largest coordinates fill every bit of the five coordinate bytes."""
        packed = usb_screen.command_bytes(197, 1023, 1023, 1023, 1023)
        self.assertEqual(packed, bytes((255, 255, 255, 255, 255, 197)))

    def test_command_with_no_coordinates(self):
        """A command without a rectangle is five zero bytes then the command code."""
        self.assertEqual(usb_screen.command_bytes(110), bytes((0, 0, 0, 0, 0, 110)))

    def test_rgb565_primary_colors_little_endian(self):
        """Red, green and blue become 16-bit values, low byte first."""
        red = usb_screen.to_rgb565(Image.new("RGB", (1, 1), (255, 0, 0)))
        green = usb_screen.to_rgb565(Image.new("RGB", (1, 1), (0, 255, 0)))
        blue = usb_screen.to_rgb565(Image.new("RGB", (1, 1), (0, 0, 255)))
        self.assertEqual((red, green, blue), (b"\x00\xf8", b"\xe0\x07", b"\x1f\x00"))

    def blank(self):
        """A black picture of the screen's size."""
        return Image.new("RGB", (usb_screen.WIDTH, usb_screen.HEIGHT), "black")

    def test_changed_boxes_reports_the_changed_line_at_full_width(self):
        """One changed pixel gives a box of its own line, across the full width."""
        old, new = self.blank(), self.blank()
        new.putpixel((10, 25), (255, 255, 255))
        self.assertEqual(usb_screen.changed_boxes(old, new), [(0, 25, usb_screen.WIDTH, 26)])

    def test_changed_boxes_is_empty_when_nothing_changed(self):
        """Identical pictures need nothing sent."""
        image = self.blank()
        self.assertEqual(usb_screen.changed_boxes(image, image.copy()), [])

    def test_distant_changes_make_separate_boxes(self):
        """The unchanged lines between two changes are not sent."""
        old, new = self.blank(), self.blank()
        new.putpixel((0, 5), (255, 0, 0))
        new.putpixel((0, 200), (255, 0, 0))
        self.assertEqual(usb_screen.changed_boxes(old, new),
                         [(0, 5, usb_screen.WIDTH, 6), (0, 200, usb_screen.WIDTH, 201)])

    def test_close_changes_are_sent_together(self):
        """A small gap is cheaper to send than a second box."""
        old, new = self.blank(), self.blank()
        new.putpixel((0, 5), (255, 0, 0))
        new.putpixel((0, 5 + usb_screen.MERGE_GAP + 1), (255, 0, 0))  # gap == MERGE_GAP
        self.assertEqual(usb_screen.changed_boxes(old, new),
                         [(0, 5, usb_screen.WIDTH, 5 + usb_screen.MERGE_GAP + 2)])

    def test_a_gap_just_above_the_limit_splits_the_boxes(self):
        """One more unchanged line than MERGE_GAP makes two boxes."""
        old, new = self.blank(), self.blank()
        new.putpixel((0, 5), (255, 0, 0))
        new.putpixel((0, 5 + usb_screen.MERGE_GAP + 2), (255, 0, 0))
        self.assertEqual(len(usb_screen.changed_boxes(old, new)), 2)


class ScreenTest(unittest.TestCase):
    """The Screen class, with a fake serial port instead of the real screen."""

    def make_screen(self):
        with mock.patch.object(usb_screen.serial, "Serial") as serial_class:
            screen = usb_screen.Screen("COM9")
        return screen, serial_class.return_value

    def test_opening_sets_the_orientation(self):
        """The first thing sent after opening is the landscape command."""
        _, port = self.make_screen()
        sent = port.write.call_args[0][0]
        self.assertEqual(sent[5], usb_screen.CMD_SET_ORIENTATION)

    def test_brightness_zero_is_the_brightest_level(self):
        """The screen's scale is inverted: 100 percent is level 0."""
        screen, port = self.make_screen()
        screen.set_brightness(100)
        self.assertEqual(port.write.call_args[0][0][0], 0)  # level 0: brightest
        screen.set_brightness(0)
        self.assertEqual(port.write.call_args[0][0][0], 255 >> 2)

    def test_show_sends_the_command_then_all_the_pixels(self):
        """A picture is one command followed by two bytes per pixel."""
        screen, port = self.make_screen()
        port.write.reset_mock()
        screen.show(Image.new("RGB", (4, 3), "white"), 10, 20)
        writes = [call[0][0] for call in port.write.call_args_list]
        self.assertEqual(writes[0][5], usb_screen.CMD_DISPLAY_BITMAP)
        self.assertEqual(sum(len(chunk) for chunk in writes[1:]), 4 * 3 * 2)  # RGB565
        port.flush.assert_called_once()

    def test_close_closes_the_port(self):
        """Closing the screen releases the serial port."""
        screen, port = self.make_screen()
        screen.close()
        port.close.assert_called_once()

    def test_the_port_is_released_when_the_first_command_fails(self):
        """A port opened by a constructor that then fails must not stay open.

        Otherwise every retry is refused by our own leftover connection.
        """
        port = mock.Mock()
        port.write.side_effect = usb_screen.serial.SerialException("unplugged")
        with mock.patch.object(usb_screen.serial, "Serial", return_value=port):
            with self.assertRaises(usb_screen.serial.SerialException):
                usb_screen.Screen("COM9")
        port.close.assert_called_once()

    def test_closing_a_dead_port_does_not_raise(self):
        """Closing the port of an unplugged screen can fail: that must stay silent."""
        screen, port = self.make_screen()
        for error in (OSError("gone"), usb_screen.serial.SerialException("gone")):
            port.close.side_effect = error
            screen.close()  # does not raise

    def test_busy_port_raises_a_screen_error(self):
        """A port that cannot be opened is reported as a ScreenError with a hint."""
        with mock.patch.object(usb_screen.serial, "Serial",
                               side_effect=usb_screen.serial.SerialException("busy")):
            with self.assertRaises(usb_screen.ScreenError):
                usb_screen.Screen("COM9")

    def test_find_port_returns_the_screen_port(self):
        """The screen is found among the serial ports by its USB identifiers."""
        screen_port = mock.Mock(vid=usb_screen.USB_VID, pid=usb_screen.USB_PID, device="COM7")
        other = mock.Mock(vid=1, pid=2, device="COM1")
        with mock.patch.object(usb_screen.list_ports, "comports", return_value=[other, screen_port]):
            self.assertEqual(usb_screen.find_port(), "COM7")

    def test_find_port_without_the_screen(self):
        """No matching port means the screen is not plugged in."""
        with mock.patch.object(usb_screen.list_ports, "comports", return_value=[]):
            with self.assertRaises(usb_screen.ScreenError):
                usb_screen.find_port()


if __name__ == "__main__":
    unittest.main()
