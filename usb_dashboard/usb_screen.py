"""Driver for the 3.5" USB screen (Turing Smart Screen).

This module only sends images to the screen; the widgets (widgets/) decide what to draw.

The screen is the one sold with the "35inchENG" / UsbMonitor software. It
appears as a serial port (USB ID 1A86:5722) and uses the protocol called
"revision A" by the turing-smart-screen-python project. UsbMonitor must be
closed first, since only one program can open the port at a time.

The protocol is tiny: a command is 6 bytes (a 10-bit-per-coordinate rectangle,
then a command code), and a picture is the command "display bitmap" followed by
the raw pixels of that rectangle in RGB565, line by line.

Third-party packages: pip install pyserial pillow
"""

from __future__ import annotations

import serial
from PIL import Image, ImageChops
from serial.tools import list_ports

WIDTH, HEIGHT = 480, 320  # landscape

# USB IDs of the screen's serial chip. Used to find the right port among the
# computer's serial ports, so that the user never has to know it is COM3.
USB_VID, USB_PID = 0x1A86, 0x5722

# Revision A commands.
CMD_SET_BRIGHTNESS = 110
CMD_SET_ORIENTATION = 121
CMD_DISPLAY_BITMAP = 197
ORIENTATION_LANDSCAPE = 2

# Raised by Screen's methods when the connection is lost, e.g. when the screen
# is unplugged. Available here so that callers do not depend on pyserial.
SerialException = serial.SerialException


# --- Serial protocol ------------------------------------------------------
#
# Nothing below needs the screen to be plugged in: the functions that build bytes
# are pure, which is what lets the unit tests check the protocol exactly, and
# Screen can be given a fake serial port.


def command_bytes(cmd: int, x: int = 0, y: int = 0, ex: int = 0, ey: int = 0) -> bytes:
    """Pack a revision A command: four 10-bit coordinates, then the command.

    Four coordinates of 10 bits make 40 bits, i.e. 5 bytes, which is why the
    bytes below mix the bits of neighbouring coordinates; the 6th byte is the
    command code. (x, y) is the top-left corner and (ex, ey) the bottom-right
    one, both included.
    """
    return bytes((
        x >> 2,
        ((x & 3) << 6) + (y >> 4),
        ((y & 15) << 4) + (ex >> 6),
        ((ex & 63) << 2) + (ey >> 8),
        ey & 255,
        cmd,
    ))


def to_rgb565(image: Image.Image) -> bytes:
    """Convert an image to RGB565 pixels, little-endian, as the screen expects.

    RGB565 keeps 5 bits of red, 6 of green and 5 of blue in 16 bits (the screen
    cannot show more, and it halves the data to send).
    """
    data = image.convert("RGB").tobytes()
    out = bytearray(len(data) // 3 * 2)
    for i in range(0, len(data), 3):
        # Drop the low bits of each channel and pack: rrrrrggg gggbbbbb.
        value = (data[i] >> 3) << 11 | (data[i + 1] >> 2) << 5 | data[i + 2] >> 3
        j = i // 3 * 2
        out[j] = value & 255  # low byte first
        out[j + 1] = value >> 8
    return bytes(out)


class ScreenError(SystemExit):
    """The screen is missing or its port is busy.

    A SystemExit, so that scripts stop with the message when it is not caught.
    """


def find_port() -> str:
    """Return the screen's serial port, e.g. "COM3"."""
    for port in list_ports.comports():
        if (port.vid, port.pid) == (USB_VID, USB_PID):
            return port.device
    raise ScreenError("Screen not found: check that it is plugged in.")


class Screen:
    """Connection to the screen.

    Owns the serial port: create one per connection and close it when done (the
    daemon creates a new one after each reconnection). All sending goes through
    show(); the other methods set up the display and are called once.
    """

    def __init__(self, port: str) -> None:
        try:
            # rtscts: hardware flow control, which the screen relies on to tell the
            # computer to wait while it is writing a picture. Without it, pictures
            # come out garbled. write_timeout makes a screen that stopped
            # answering raise an error instead of blocking the daemon forever.
            self.serial = serial.Serial(
                port, 115200, timeout=1, write_timeout=5, rtscts=True
            )
        except serial.SerialException as error:
            # The usual cause on Windows is that another program has the port
            # open, hence the hint.
            raise ScreenError(
                f"Cannot open {port}: {error}\n"
                "Close UsbMonitor (35inchENG) if it is running."
            ) from error
        try:
            self.set_orientation()
        except BaseException:
            # The port is open at this point, and the caller never gets a Screen to
            # close (the constructor failed). Without this, the handle would stay
            # open until garbage collection, and every retry would be refused with
            # "access denied" by our own leftover connection.
            self.close()
            raise

    def set_orientation(self) -> None:
        """Use the screen in landscape, 480 x 320.

        Sent each time the port is opened, since the screen forgets its settings
        when it is unplugged, and it may have been left in portrait by another program.
        """
        # The orientation command is longer than the others: a 16-byte frame with
        # the orientation (offset by 100) and the screen size, big-endian.
        buffer = bytearray(16)
        buffer[:6] = command_bytes(CMD_SET_ORIENTATION)
        buffer[6] = ORIENTATION_LANDSCAPE + 100
        buffer[7:11] = bytes((WIDTH >> 8, WIDTH & 255, HEIGHT >> 8, HEIGHT & 255))
        self.serial.write(buffer)

    def set_brightness(self, percent: int) -> None:
        """Set the backlight; on this screen, 0 is the brightest value."""
        # Inverted scale: 100 % brightness is level 0. The percentage is clamped
        # so that a typo on the command line cannot send an invalid byte.
        level = 255 - round(max(0, min(100, percent)) * 255 / 100)
        self.serial.write(command_bytes(CMD_SET_BRIGHTNESS, x=level))

    def show(self, image: Image.Image, x: int = 0, y: int = 0) -> None:
        """Display an image with its top-left corner at (x, y).

        A full-screen image takes about 2.5 s to send, so callers updating
        often should only send the parts that changed (see changed_boxes).
        """
        width, height = image.size
        self.serial.write(command_bytes(
            CMD_DISPLAY_BITMAP, x, y, x + width - 1, y + height - 1
        ))
        pixels = to_rgb565(image)
        # Write in chunks of 8 lines rather than all at once: a single huge write
        # can hit the write timeout on a slow link, and smaller ones let the
        # flow control pace the transfer.
        chunk = width * 8 * 2  # 8 lines at a time
        for start in range(0, len(pixels), chunk):
            self.serial.write(pixels[start:start + chunk])
        self.serial.flush()

    def close(self) -> None:
        """Release the port so that another program (or a new Screen) can use it.

        Never raises: closing the port of a screen that was just unplugged can fail,
        and that failure must not hide the error that made us close it, nor stop
        the daemon from trying again.
        """
        try:
            self.serial.close()
        except (OSError, serial.SerialException):
            pass  # already gone: the goal (a released port) is reached anyway


# --- Image helpers --------------------------------------------------------
#
# Why only the changed lines are sent: the link is slow (about 2.5 s for a whole
# screen) but most of the picture never changes between two refreshes: the clock
# changes once a minute, a usage figure now and then. Comparing images costs a few
# milliseconds and saves seconds of transfer.


# Two changed areas closer than this many lines are sent as one box. Every box costs a
# command and a flush, while an unchanged line costs about a fiftieth of a second to
# send again: below a few lines, sending the gap is cheaper than a second box.
MERGE_GAP = 4


def changed_boxes(
    old: Image.Image, new: Image.Image, merge_gap: int = MERGE_GAP
) -> list[tuple[int, int, int, int]]:
    """Return the full-width boxes that cover every changed line, and nothing else.

    A line is changed when any of its pixels differs. Consecutive changed lines make
    one box; changed lines separated by more than `merge_gap` unchanged ones make
    separate boxes, so that a change at the top of the screen and another at the bottom
    do not send everything in between.

    The screen garbles small rectangles, but full-width updates are reliable,
    like full-screen ones: that is why the boxes are whole lines and not just the
    changed pixels.
    """
    # The difference image is black where nothing changed; its bounding box is
    # the smallest rectangle containing every change (None if there is none).
    difference = ImageChops.difference(old, new)
    area = difference.getbbox()
    if area is None:
        return []
    width = difference.width
    boxes: list[list[int]] = []  # [top, bottom] of each run of changed lines
    # Only the lines between the first and the last change can differ.
    for line in range(area[1], area[3]):
        if not difference.crop((0, line, width, line + 1)).getbbox():
            continue  # this line is unchanged
        if boxes and line - boxes[-1][1] <= merge_gap:
            boxes[-1][1] = line + 1  # close enough: extend the box over the gap
        else:
            boxes.append([line, line + 1])
    return [(0, top, width, bottom) for top, bottom in boxes]
