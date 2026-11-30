"""Widget to place the dashboard's widgets on a model of the screen by dragging them.

While a widget is dragged, the others do not move: what would happen when it is
dropped is shown instead (dashed outlines), and applied only on release. If
there is no room, the widget goes back where it was.

Design notes:

- The model is redrawn from scratch at every mouse movement (refresh): with at
  most a dozen rectangles this is instant, and it removes any risk of the
  drawing getting out of step with the data.
- `boxes` always holds the committed layout. During a drag it is not touched;
  the Drag object holds the candidate, so cancelling is just discarding it.
- The geometry (overlaps, pushing, free room) is in usb_dashboard.layout, where
  it is unit tested; this file only turns mouse events into calls to it.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass, field
from tkinter import ttk

from usb_dashboard import catalog
from usb_dashboard import layout
from usb_dashboard.layout import Box

SCALE = 1.3  # pixels of the model per pixel of the screen
SNAP = 4  # screen pixels: distance below which a widget sticks to an edge
CONTROL = 0x4  # state bit of the Ctrl key
# Colours of the editor's own marks. They are not part of the dashboard's palette:
# they must stay visible whatever colours the user picks for the dashboard.
OVERLAP_COLOR = "#ff3030"
GUIDE_COLOR = "#00c8ff"


@dataclass
class Drag:
    """A drag in progress: where the widget is, and what dropping it now would do."""

    name: str
    box: Box  # where the widget is drawn, under the pointer
    result: dict[str, Box] | None = None  # boxes after the drop; None: no room
    swapped: str | None = None  # widget swapped with the dragged one
    guides: list[tuple[str, int]] = field(default_factory=list)  # ("x" | "y", screen px)


class LayoutEditor(ttk.Frame):
    """Draggable widgets on a 480 x 320 screen.

    ``colors()`` returns the dashboard's colours (bg, card, text, accent...); it
    is read at each redraw, so that the model follows the Colours tab.
    ``on_select(id)`` is called when a widget is clicked.
    """

    def __init__(self, parent: tk.Misc, colors: Callable[[], dict[str, str]],
                 on_select: Callable[[str], None] | None = None) -> None:
        super().__init__(parent, padding=12)
        self.colors, self.on_select = colors, on_select
        self.kinds: dict[str, str] = {}  # widget id -> kind
        self.boxes: dict[str, Box] = {}  # widget id -> committed position and size
        self.selected: str | None = None
        # Where the pointer grabbed the widget, relative to its corner, so that the
        # widget does not jump to put its corner under the pointer.
        self.grab_offset = (0.0, 0.0)
        self.drag: Drag | None = None
        self.message = ""  # shown in the status line instead of the selection's details
        self.magnet = tk.BooleanVar(value=True)
        self.snapping = tk.BooleanVar(value=True)

        self.canvas = tk.Canvas(self, width=round(catalog.WIDTH * SCALE),
                                height=round(catalog.HEIGHT * SCALE), highlightthickness=1,
                                highlightbackground="gray", takefocus=True)
        self.canvas.pack()
        # Bound to the canvas, not to the items: the model is redrawn at each move,
        # which would end a drag started on an item.
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        # Arrow keys nudge by one pixel; "d=delta" binds the current value, since a
        # plain closure would see only the last one of the loop.
        for key, delta in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)),
                           ("Down", (0, 1))):
            self.canvas.bind(f"<{key}>", lambda _e, d=delta: self.nudge(*d))

        # Under the model: a status line (what is selected, or what a drop would
        # do), the two switches, and the help text.
        footer = ttk.Frame(self)
        footer.pack(fill="x", pady=(8, 0))
        self.status = tk.StringVar()
        ttk.Label(footer, textvariable=self.status, foreground="gray").pack(side="left")
        ttk.Checkbutton(footer, text="Magnet", variable=self.magnet).pack(side="right")
        ttk.Checkbutton(footer, text="Snap to edges",
                        variable=self.snapping).pack(side="right", padx=12)
        ttk.Label(self, foreground="gray", wraplength=560, text=(
            "Drag a widget: the others do not move while you drag, but what will happen "
            "when you let go is shown with dashed outlines. "
            "Magnet: widgets in the way move aside, and dropping the widget on another of "
            "the same size swaps them; without room, it goes back where it was. "
            "Snapping: edges align within 4 px (blue lines); hold Ctrl to turn it off. "
            "Arrow keys: move by one pixel.")).pack(
            anchor="w", pady=(8, 0))
        self.refresh()

    # --- Data ---------------------------------------------------------------
    #
    # The editor owns copies of the widgets' kinds and boxes. Nothing here writes
    # to the configuration: the Editor reads the result back with get_positions()
    # when the user saves.

    def set_widgets(self, widgets: list[tuple[str, str, int, int]]) -> None:
        """Show widgets given as (id, kind, x, y)."""
        self.kinds = {name: kind for name, kind, _, _ in widgets}
        self.boxes = {name: Box(x, y, *catalog.TYPES[kind].size)
                      for name, kind, x, y in widgets}
        self.selected, self.drag, self.message = None, None, ""
        self.refresh()

    def get_positions(self) -> dict[str, tuple[int, int]]:
        """The position of each widget, to be saved in the configuration."""
        return {name: (box.x, box.y) for name, box in self.boxes.items()}

    def add(self, name: str, kind: str) -> bool:
        """Add a widget where it fits; False if there is no room left."""
        width, height = catalog.TYPES[kind].size
        spot = layout.free_spot(self.boxes, width, height)
        if spot is None:
            return False
        self.kinds[name] = kind
        self.boxes[name] = Box(*spot, width, height)
        self.selected = name  # so that the user sees where it landed
        self.refresh()
        return True

    def remove(self, name: str) -> None:
        """Remove a widget (no error if it is unknown)."""
        self.kinds.pop(name, None)
        self.boxes.pop(name, None)
        if self.selected == name:
            self.selected = None
        self.refresh()

    def select(self, name: str | None) -> None:
        """Mark a widget as selected (the selection made in the Widgets tab)."""
        self.selected = name
        self.refresh()

    # --- Drawing ------------------------------------------------------------
    #
    # Everything is drawn in screen pixels multiplied by SCALE. The model is only
    # a picture: the real positions are always the boxes, in screen pixels.

    def refresh(self) -> None:
        """Redraw the whole model."""
        colors = self.colors()
        drag = self.drag
        self.canvas.delete("all")
        self.canvas.configure(bg=colors["bg"])
        # What is on screen right now: the committed boxes, except that the dragged
        # widget is under the pointer rather than at its committed place.
        shown = dict(self.boxes)
        if drag:
            shown[drag.name] = drag.box
        # With the magnet on, overlaps during a drag are resolved on release.
        clashing = set() if drag and self.magnet.get() else {
            name for pair in layout.overlaps(shown) for name in pair}
        # The dragged widget is drawn last, on top of the others.
        for name, box in shown.items():
            if not drag or name != drag.name:
                self.draw_block(name, box, colors, name in clashing, ghost=bool(drag))
        if drag:
            # Preview: dashed outlines where the drop would put the widgets that
            # would move (the pushed ones, and the dragged one after a swap).
            for name, box in (drag.result or {}).items():
                if box != (drag.box if name == drag.name else self.boxes[name]):
                    color = GUIDE_COLOR if name != drag.name else colors["accent"]
                    self.draw_outline(box, color, dash=(5, 3))
                    left, top, right, bottom = self.rect(box)
                    self.canvas.create_text((left + right) // 2, (top + bottom) // 2,
                                            text=f"→ {name}", fill=color)
            # The swap target gets a thick outline: the user must see which of
            # several same-sized widgets is about to change places.
            if drag.swapped:
                self.draw_outline(self.boxes[drag.swapped], GUIDE_COLOR, width=3)
            self.draw_block(drag.name, drag.box, colors,
                            drag.result is None or drag.name in clashing, ghost=False,
                            dragged=True)
            # Alignment guides: one line across the screen per snapped axis.
            for axis, value in drag.guides:
                if axis == "x":
                    self.canvas.create_line(value * SCALE, 0, value * SCALE,
                                            catalog.HEIGHT * SCALE, fill=GUIDE_COLOR)
                else:
                    self.canvas.create_line(0, value * SCALE, catalog.WIDTH * SCALE,
                                            value * SCALE, fill=GUIDE_COLOR)
        self.show_status()

    # Small drawing helpers. `rect` is the only place that converts screen pixels
    # to canvas pixels; the other two methods build on it.
    def rect(self, box: Box) -> tuple[int, int, int, int]:
        """The canvas coordinates (left, top, right, bottom) of a box of the screen."""
        return tuple(round(v * SCALE) for v in (box.x, box.y, box.right, box.bottom))

    def draw_outline(self, box: Box, color: str, dash: tuple = (), width: int = 2) -> None:
        """Draw only the border of a box (the previews: they must not hide what is below)."""
        self.canvas.create_rectangle(*self.rect(box), outline=color, dash=dash, width=width)

    def draw_block(self, name: str, box: Box, colors: dict[str, str], clashing: bool,
                   ghost: bool, dragged: bool = False) -> None:
        """Draw a widget as a labelled rectangle.

        `ghost` dims it (a drag is in progress and it is not the dragged one);
        `clashing` outlines it in red.
        """
        left, top, right, bottom = self.rect(box)
        outline = OVERLAP_COLOR if clashing else colors["accent"]
        self.canvas.create_rectangle(
            left, top, right, bottom, fill=colors["card"], outline=outline,
            # A stipple lets the background show through: a cheap "dimmed" look.
            stipple="gray50" if ghost and not clashing else "",
            width=3 if clashing or dragged or name == self.selected else 1)
        label = catalog.TYPES[self.kinds[name]].label
        if name != self.kinds[name]:
            label += f" ({name})"  # tell two widgets of the same kind apart
        self.canvas.create_text((left + right) // 2, (top + bottom) // 2,
                                text=f"{label}\n{box.x}, {box.y}", justify="center",
                                fill=colors["text"], width=right - left - 8)

    def show_status(self) -> None:
        """Update the status line: a message if there is one, else the selection's details."""
        if self.message:
            self.status.set(self.message)
        elif self.selected in self.boxes:
            box = self.boxes[self.selected]
            self.status.set(f"{self.selected}: x={box.x}, y={box.y}, "
                            f"size {box.width} × {box.height}")
        else:
            self.status.set("")

    # --- Interaction --------------------------------------------------------
    #
    # One drag is: on_press (select, start), many on_drag (candidate position and
    # preview), on_release (commit or go back). Arrow keys are a one-step drag.

    def block_at(self, x: float, y: float) -> str | None:
        """The widget under a point of the screen."""
        # Reversed: the widget drawn last is on top, so it must be found first.
        for name, box in reversed(self.boxes.items()):
            if box.x <= x < box.right and box.y <= y < box.bottom:
                return name
        return None

    def on_press(self, event: tk.Event) -> None:
        """Mouse button down: select the widget under the pointer and start a drag."""
        self.canvas.focus_set()  # so that the arrow keys go to the model
        name = self.block_at(event.x / SCALE, event.y / SCALE)
        if name is None:
            return
        self.selected, self.message = name, ""
        box = self.boxes[name]
        self.grab_offset = (event.x / SCALE - box.x, event.y / SCALE - box.y)
        # The initial result is "nothing moves": a click without movement is a
        # selection, not a drag.
        self.drag = Drag(name, box, dict(self.boxes))
        self.refresh()
        if self.on_select:
            self.on_select(name)

    def on_drag(self, event: tk.Event) -> None:
        """Mouse moved with the button down: move the dragged widget.

        Tk reports the pointer in canvas pixels; they are converted to screen
        pixels first, so that everything after this works in screen pixels.
        """
        if self.drag is None:
            return
        pointer = (event.x / SCALE, event.y / SCALE)
        x, y = pointer[0] - self.grab_offset[0], pointer[1] - self.grab_offset[1]
        # Ctrl disables snapping for this move only, for placing a widget freely.
        self.drag_to(x, y, snap=self.snapping.get() and not event.state & CONTROL)

    def on_release(self, _event: tk.Event) -> None:
        """Mouse button up: commit what the preview showed, or go back."""
        drag, self.drag = self.drag, None
        if drag is None:
            return
        if drag.result is None:
            # The widget was never committed anywhere else, so doing nothing
            # puts it back; only the user needs to be told.
            self.message = "No room here: the widget went back where it was."
        else:
            self.boxes = drag.result
            self.message = ""
        self.refresh()

    def nudge(self, dx: int, dy: int) -> None:
        """Move the selected widget by a few pixels (arrow keys)."""
        if self.selected not in self.boxes:
            return
        box = self.boxes[self.selected]
        # A nudge is a one-step drag: same rules (magnet, no room), no snapping,
        # since snapping would cancel a one-pixel move.
        self.drag = Drag(self.selected, box, dict(self.boxes))
        self.drag_to(box.x + dx, box.y + dy, snap=False)
        self.on_release(None)

    def drag_to(self, x: float, y: float, snap: bool) -> None:
        """Move the dragged widget (the others stay put) and work out the drop."""
        drag = self.drag
        # Always compute from the committed position (`start`), never from the
        # previous candidate, so that moving back to the start restores everything.
        start = self.boxes[drag.name]
        guides: list[tuple[str, int]] = []
        if snap:
            x, gx = self.snap_axis(x, start.width, self.edges(drag.name, "x"))
            y, gy = self.snap_axis(y, start.height, self.edges(drag.name, "y"))
            guides = ([("x", gx)] if gx is not None else []) + \
                     ([("y", gy)] if gy is not None else [])
        # Keep the widget inside the screen, whatever the pointer does.
        box = start.at(min(max(round(x), 0), catalog.WIDTH - start.width),
                       min(max(round(y), 0), catalog.HEIGHT - start.height))
        # Reset what the previous movement worked out; the branches below set it
        # again for this one.
        drag.box, drag.guides, drag.swapped = box, guides, None
        # The layout as it would be if only the dragged widget moved. The magnet
        # then decides what else has to change.
        moved = dict(self.boxes)
        moved[drag.name] = box
        if not self.magnet.get():
            # No magnet: the widget goes exactly where it is dropped, overlaps
            # included (they are shown in red and refused when saving).
            drag.result = moved
            self.message = ""
        else:
            target = self.swap_target(drag.name, box)
            if target:
                # Exchange the two places; both widgets have the same size, so
                # neither can overlap anything new.
                drag.swapped = target
                drag.result = dict(self.boxes)
                drag.result[drag.name] = start.at(self.boxes[target].x, self.boxes[target].y)
                drag.result[target] = self.boxes[target].at(start.x, start.y)
            else:
                # None when there is no room for everybody.
                drag.result = layout.push(moved, drag.name)
            self.message = self.describe(drag)
        self.refresh()

    # The messages below are shown while dragging, so that the user knows what will
    # happen before letting go. They are built from the same Drag object that
    # on_release() applies, so what is announced is exactly what is done.
    def describe(self, drag: Drag) -> str:
        """What dropping now would do, in words."""
        # No result means layout.push() found no room for everybody.
        if drag.result is None:
            return "No room here: the widget will go back where it was."
        if drag.swapped:
            return f"Release to swap with \"{drag.swapped}\"."
        pushed = [name for name, box in drag.result.items()
                  if name != drag.name and box != self.boxes[name]]
        return f"Release to push aside: {', '.join(pushed)}." if pushed else ""

    def swap_target(self, name: str, box: Box) -> str | None:
        """The widget of the same size under the centre of the dragged one, if any."""
        centre_x, centre_y = box.x + box.width / 2, box.y + box.height / 2
        for other, other_box in self.boxes.items():
            # other_box[2:] is (width, height): only equal sizes can be swapped.
            if (other != name and other_box[2:] == box[2:]
                    and other_box.x <= centre_x < other_box.right
                    and other_box.y <= centre_y < other_box.bottom):
                return other
        return None

    def edges(self, name: str, axis: str) -> list[int]:
        """Positions on an axis where the dragged widget can stick: the screen's edges
        and those of the other widgets."""
        # The widget's own edges are left out: it would stick to itself and could
        # never leave its place.
        others = [box for key, box in self.boxes.items() if key != name]
        if axis == "x":
            return [0, catalog.WIDTH] + [edge for box in others for edge in (box.x, box.right)]
        return [0, catalog.HEIGHT] + [edge for box in others for edge in (box.y, box.bottom)]

    @staticmethod
    def snap_axis(start: float, length: int, edges: list[int]) -> tuple[float, int | None]:
        """Stick the start or the end of a widget to the nearest edge, if close enough.

        Returns the new start and the edge it stuck to (None if it did not).
        """
        # `distance` starts just above the threshold, so that only an edge within
        # SNAP pixels can win; the closest one wins.
        best, guide, distance = start, None, SNAP + 1
        for edge in edges:
            # Either side of the widget can meet the edge: its start (aligned on
            # or right of the edge) or its end (left of the edge).
            for candidate in (edge, edge - length):
                if abs(candidate - start) < distance:
                    best, guide, distance = candidate, edge, abs(candidate - start)
        return (best, guide) if distance <= SNAP else (start, None)
