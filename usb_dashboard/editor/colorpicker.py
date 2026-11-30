"""Colour picker dialog: saturation/brightness square, hue bar, RGB and hex fields.

Tk only offers the operating system's colour dialog, which is awkward (no live
preview, hard to nudge one channel). This one is the usual design: pick the hue
on the vertical bar, then the saturation and brightness in the square.

The colour is kept internally as hue, saturation and value (HSV), because that is
what the two pickers edit; red, green, blue and the hex code are derived from it
for the text fields. See ColorPicker.set_rgb for the one subtle point (grey).
"""

from __future__ import annotations

import colorsys
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageColor, ImageOps, ImageTk

SIZE = 220  # side of the square, and length of the hue bar
BAR = 22  # width of the hue bar


def _square(hue: float) -> Image.Image:
    """Saturation (left to right) and brightness (bottom to top) for one hue.

    Built with Pillow's HSV mode from two gradients instead of looping over
    220 x 220 pixels in Python, which would make dragging the hue bar laggy: the
    square is redrawn at every mouse movement.
    """
    gradient = Image.linear_gradient("L")  # black at the top, white at the bottom
    saturation = gradient.rotate(90)  # black on the left, white on the right
    value = ImageOps.invert(gradient)  # white at the top: brightest at the top
    hue_layer = Image.new("L", gradient.size, round(hue * 255))
    image = Image.merge("HSV", (hue_layer, saturation, value)).convert("RGB")
    return image.resize((SIZE, SIZE))


def _hue_bar() -> Image.Image:
    """The vertical rainbow: every hue at full saturation and brightness."""
    gradient = Image.linear_gradient("L").resize((BAR, SIZE))  # 0 at the top
    full = Image.new("L", gradient.size, 255)
    return Image.merge("HSV", (gradient, full, full)).convert("RGB")


def to_hex(red: int, green: int, blue: int) -> str:
    """Format a colour as #rrggbb."""
    return f"#{red:02x}{green:02x}{blue:02x}"


class ColorPicker(tk.Toplevel):
    """The dialog window. Use ask_color() rather than creating it directly.

    Data flow, to keep the several views of the colour consistent: the mouse (square
    and bar) and the text fields all end in a change of self.hue, self.saturation or
    self.value, and then refresh() redraws every view from those three numbers. No
    view ever updates another directly, so they cannot disagree.
    """

    def __init__(self, parent: tk.Misc, initial: str, title: str) -> None:
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        # Stay on top of the editor and close with it.
        self.transient(parent.winfo_toplevel())
        # None until OK is pressed: a cancelled dialog returns None.
        self.result: str | None = None
        # [:3] drops the alpha channel that getrgb returns for some colour names.
        self.initial = ImageColor.getrgb(initial)[:3]
        self.hue, self.saturation, self.value = colorsys.rgb_to_hsv(
            *(channel / 255 for channel in self.initial))
        # True while refresh() writes the fields, so that this does not trigger
        # from_channels() and loop back into refresh().
        self.updating = False

        # Layout: a grid of three columns (square, hue bar, side panel) and two
        # rows (the content, then the buttons under the side panel).
        body = ttk.Frame(self, padding=10)
        body.pack()
        # --- The saturation/brightness square, with a two-ring marker (white and
        # black) so that it is visible on any colour.
        self.canvas = tk.Canvas(body, width=SIZE, height=SIZE, highlightthickness=1,
                                highlightbackground="gray", cursor="crosshair")
        self.canvas.grid(row=0, column=0, rowspan=2)
        # --- The hue bar. Its image never changes, so it is made once.
        self.bar = tk.Canvas(body, width=BAR, height=SIZE, highlightthickness=1,
                             highlightbackground="gray", cursor="sb_v_double_arrow")
        self.bar.grid(row=0, column=1, rowspan=2, padx=10)
        # Tk shows an image only while Python holds a reference to it, hence the
        # attributes rather than local variables.
        self.bar_image = ImageTk.PhotoImage(_hue_bar())
        self.bar.create_image(0, 0, anchor="nw", image=self.bar_image)
        self.bar_marker = self.bar.create_rectangle(0, 0, BAR, 3, outline="white",
                                                    fill="black")
        self.square_image = None  # created by refresh(), for the current hue
        self.square_item = self.canvas.create_image(0, 0, anchor="nw")
        self.marker = self.canvas.create_oval(0, 0, 0, 0, outline="white", width=2)
        self.marker_inner = self.canvas.create_oval(0, 0, 0, 0, outline="black")

        # --- Right-hand side: old and new colour, RGB fields, hex field.
        side = ttk.Frame(body)
        side.grid(row=0, column=2, sticky="n")
        # Two swatches side by side, the original colour then the new one, so the
        # user can compare before accepting.
        previews = ttk.Frame(side)
        previews.pack(fill="x")
        self.old = tk.Label(previews, width=9, height=2, relief="solid", bd=1,
                            bg=to_hex(*self.initial))
        self.old.pack(side="left")
        self.new = tk.Label(previews, width=9, height=2, relief="solid", bd=1)
        self.new.pack(side="left")
        names = ttk.Frame(side)
        names.pack(fill="x")
        ttk.Label(names, text="current", width=11).pack(side="left")
        ttk.Label(names, text="new").pack(side="left")

        fields = ttk.Frame(side)
        fields.pack(pady=12)
        self.channels = [tk.IntVar() for _ in range(3)]
        for row, (name, variable) in enumerate(zip("RGB", self.channels)):
            ttk.Label(fields, text=name).grid(row=row, column=0, sticky="w", pady=2)
            # "command" fires on the arrows, <KeyRelease> on typing: both are needed.
            spin = ttk.Spinbox(fields, from_=0, to=255, width=5, textvariable=variable,
                               command=self.from_channels)
            spin.grid(row=row, column=1, padx=6)
            spin.bind("<KeyRelease>", lambda _e: self.from_channels())
        ttk.Label(fields, text="Hex").grid(row=3, column=0, sticky="w", pady=2)
        self.hex = tk.StringVar()
        entry = ttk.Entry(fields, textvariable=self.hex, width=9)
        entry.grid(row=3, column=1, padx=6)
        # A hex code is only valid once complete, so wait for Enter or focus loss.
        entry.bind("<Return>", lambda _e: self.from_hex())
        entry.bind("<FocusOut>", lambda _e: self.from_hex())

        # The buttons are at the bottom right: OK is the rightmost, as usual, and
        # Enter / Escape do the same from the keyboard (bound below).
        buttons = ttk.Frame(body)
        buttons.grid(row=1, column=2, sticky="se")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="OK", command=self.accept).pack(side="right", padx=6)

        # Click and drag do the same thing: follow the pointer.
        for widget, handler in ((self.canvas, self.on_square), (self.bar, self.on_bar)):
            widget.bind("<Button-1>", handler)
            widget.bind("<B1-Motion>", handler)
        self.bind("<Return>", lambda _e: self.accept())
        self.bind("<Escape>", lambda _e: self.destroy())

        self.refresh(redraw_square=True)
        # The size must be known before the window is placed, and it is placed
        # near its parent so that it does not open at the screen's corner.
        self.update_idletasks()
        self.geometry(f"+{parent.winfo_rootx() + 40}+{parent.winfo_rooty() + 40}")
        # Modal: the editor behind ignores clicks until this window closes.
        self.grab_set()
        self.focus_set()

    def rgb(self) -> tuple[int, int, int]:
        """The current colour as red, green, blue (0 to 255)."""
        red, green, blue = colorsys.hsv_to_rgb(self.hue, self.saturation, self.value)
        return round(red * 255), round(green * 255), round(blue * 255)

    def refresh(self, redraw_square: bool = False) -> None:
        """Show the current hue, saturation and value everywhere.

        The square is only rebuilt when the hue changed (redraw_square): moving the
        marker inside it does not change its pixels.
        """
        if redraw_square:
            self.square_image = ImageTk.PhotoImage(_square(self.hue))
            self.canvas.itemconfigure(self.square_item, image=self.square_image)
        x, y = self.saturation * (SIZE - 1), (1 - self.value) * (SIZE - 1)
        self.canvas.coords(self.marker, x - 6, y - 6, x + 6, y + 6)
        self.canvas.coords(self.marker_inner, x - 7, y - 7, x + 7, y + 7)
        hue_y = self.hue * (SIZE - 4)
        self.bar.coords(self.bar_marker, 0, hue_y, BAR, hue_y + 4)
        rgb = self.rgb()
        # Writing the spin boxes would call from_channels(), which would call
        # refresh() again: block that while we write.
        self.updating = True
        for variable, channel in zip(self.channels, rgb):
            variable.set(channel)
        self.hex.set(to_hex(*rgb))
        self.updating = False
        self.new.configure(bg=to_hex(*rgb))

    def on_square(self, event: tk.Event) -> None:
        """Pick saturation (x) and brightness (y) under the pointer."""
        # The pointer can leave the canvas while dragging: clamp to 0..1.
        self.saturation = min(max(event.x / (SIZE - 1), 0.0), 1.0)
        self.value = 1 - min(max(event.y / (SIZE - 1), 0.0), 1.0)
        self.refresh()

    def on_bar(self, event: tk.Event) -> None:
        """Pick the hue under the pointer; the square must be redrawn for it."""
        self.hue = min(max(event.y / (SIZE - 4), 0.0), 1.0)
        self.refresh(redraw_square=True)

    def set_rgb(self, rgb: tuple[int, int, int]) -> None:
        """Take a colour given as red, green, blue (from the fields)."""
        hue, self.saturation, self.value = colorsys.rgb_to_hsv(
            *(channel / 255 for channel in rgb))
        # Grey and black have no hue (the conversion returns 0, i.e. red). Keep the
        # previous one, otherwise picking a grey would throw the hue bar to the top.
        if self.saturation > 0 and self.value > 0:
            self.hue = hue
        self.refresh(redraw_square=True)

    def from_channels(self) -> None:
        """The R, G or B field changed."""
        if self.updating:
            return
        try:
            # Clamp, so that typing 300 gives 255 instead of an error.
            rgb = tuple(min(max(variable.get(), 0), 255) for variable in self.channels)
        except tk.TclError:  # field being edited
            return
        self.set_rgb(rgb)

    def from_hex(self) -> None:
        """The hex field was validated."""
        try:
            rgb = ImageColor.getrgb(self.hex.get().strip())[:3]
        except ValueError:
            self.refresh()  # restore the last valid value
            return
        self.set_rgb(rgb)

    def accept(self) -> None:
        """OK: remember the colour and close."""
        self.result = to_hex(*self.rgb())
        self.destroy()


def ask_color(parent: tk.Misc, initial: str, title: str = "Colour") -> str | None:
    """Show the dialog; return the chosen colour as #rrggbb, or None if cancelled."""
    dialog = ColorPicker(parent, initial, title)
    # Blocks until the dialog is closed, whichever way.
    dialog.wait_window()
    return dialog.result
