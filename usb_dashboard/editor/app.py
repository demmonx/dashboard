"""Graphical editor of the dashboard's configuration file.

    python -m usb_dashboard.editor   # --config other.xml

Edits the same file as daemon.py (config.xml by default): the widgets shown (add,
remove, options), their positions (drag and drop) and the colours. Restart
daemon.py after saving to apply the changes.

The bar above the tabs chooses the page being edited (a dashboard can have several,
each a full screen of widgets) and names it. The window has four tabs:

- Widgets: the list of widgets of the page and the options of the selected one;
- Layout: drag and drop on a model of the screen (layout_editor.py);
- Colours: one colour picker per colour of the palette (colorpicker.py);
- Shortcuts: every keyboard shortcut, in two groups: the pages (next, previous and one
  to jump straight to each page) and the timer (start/pause, pause, resume, reset,
  more and fewer minutes).

"Open..." (bottom row) switches to another configuration file without restarting, and a
file that breaks the rules still opens (it just cannot be saved until it is valid).
The editor never writes anything until "Save" is pressed, and the whole
configuration is validated (config.Config.check) before it is written, so the
file on disk is always one that the daemon accepts.
"""

from __future__ import annotations

import argparse
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from zoneinfo import available_timezones

from PIL import ImageColor

from usb_dashboard import catalog
from usb_dashboard import config
from usb_dashboard.editor.colorpicker import ask_color
from usb_dashboard.config import (
    DEFAULT_COLORS, HOTKEY_ACTIONS, HOTKEY_GROUPS, HOTKEY_LABELS, Config, Page, WidgetConfig)
from usb_dashboard.editor.layout_editor import LayoutEditor

# What the user sees for each colour of the palette. The keys are the names used
# in the configuration file (config.DEFAULT_COLORS), which must not change.
COLOR_LABELS = {
    "bg": "Background", "card": "Cards", "line": "Lines and empty bars", "text": "Text",
    "muted": "Secondary text", "accent": "Accent", "cyan": "Secondary information",
    "success": "Success", "warning": "Warning", "error": "Error",
}


class ColorRow:
    """A colour: a swatch that opens the picker, and an editable hex code.

    The row keeps the colour as a normalised "#rrggbb" string, whatever the user
    typed, so that what is read back with get() is always valid.
    """

    def __init__(self, parent: ttk.Frame, row: int, label: str, value: str) -> None:
        self.label = label
        # The last valid colour: what an invalid hex code is replaced with.
        self.current = "#000000"
        self.hex = tk.StringVar()
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
        # A plain tk.Button, because ttk buttons ignore the background colour on
        # Windows and the swatch would stay grey.
        self.swatch = tk.Button(parent, width=6, relief="solid", command=self.pick)
        self.swatch.grid(row=row, column=1, padx=12)
        entry = ttk.Entry(parent, textvariable=self.hex, width=10)
        entry.grid(row=row, column=2)
        # Validate when the user presses Enter or leaves the field, not at each key
        # (a half-typed code like "#ff" is not a colour yet).
        entry.bind("<Return>", lambda _e: self.set(self.hex.get()))
        entry.bind("<FocusOut>", lambda _e: self.set(self.hex.get()))
        self.set(value)

    def set(self, value: str) -> None:
        """Show a colour (#rrggbb or a name); an invalid text restores the last one."""
        try:
            red, green, blue = ImageColor.getrgb(value.strip())[:3]
        except ValueError:
            value = self.current
        else:
            # Normalise names like "navy" to the hex form, which is what is saved.
            value = f"#{red:02x}{green:02x}{blue:02x}"
        self.current = value
        self.hex.set(value)
        self.swatch.configure(bg=value, activebackground=value)

    def pick(self) -> None:
        """Open the colour picker on the current colour.

        The picker is modal: this call returns once the dialog is closed.
        """
        color = ask_color(self.swatch, self.current, self.label)
        if color:  # None when the dialog was cancelled
            self.set(color)

    def get(self) -> str:
        """The colour, as #rrggbb."""
        return self.current


@dataclass
class PageData:
    """The editor's working copy of one page, kept as Tk variables and plain data."""

    name: tk.StringVar
    hotkey: tk.StringVar
    kinds: dict[str, str] = field(default_factory=dict)  # widget id -> kind, in order
    variables: dict[str, dict[str, tk.Variable]] = field(default_factory=dict)
    # Widget id -> (x, y). Only up to date while the page is not the one being
    # edited: the live positions are in the layout editor, which is the only place
    # that changes them, and stash_positions() copies them back when the page is left.
    positions: dict[str, tuple[int, int]] = field(default_factory=dict)


class Editor(ttk.Frame):
    """The editor's main frame: page bar, tabs, buttons, and the state of the form.

    The widgets of the current page live in three places that must stay in step:
    `kinds` (which widgets exist), `variables` (their option values, as Tk
    variables) and the layout editor (their positions). add_widget, remove_widget
    and load_current_page are the only methods that change the set of widgets shown,
    and they update all three. `kinds` and `variables` are views on the current
    page's PageData, so that the widget list code does not need to know about pages.
    """

    def __init__(self, root: tk.Tk, path: Path) -> None:
        super().__init__(root, padding=10)
        self.path = path
        self.pack(fill="both", expand=True)

        # The pages being edited and the index of the one shown in the tabs. Each
        # page's `kinds` is an ordinary dict, which keeps insertion order: that order
        # is the order of the list on screen and of the widgets in the saved file.
        self.pages: list[PageData] = []
        self.current = 0
        self.colors: dict[str, ColorRow] = {}
        # The global shortcuts, by action (see config.HOTKEY_ACTIONS).
        self.hotkey_vars = {action: tk.StringVar() for action in HOTKEY_ACTIONS}

        # The tabs are built one method each. The layout tab is built before the
        # colours one although it comes second on screen: it only reads the colours
        # later, through a callback, so the order does not matter.
        self.build_page_bar()
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True)
        self.build_widgets()
        self.build_layout()
        self.build_colors()
        self.build_shortcuts()
        # The model follows the colours chosen in the Colours tab.
        self.tabs.bind("<<NotebookTabChanged>>", lambda _e: self.layout_editor.refresh())

        # The bottom row: the file being edited on the left, the actions on the right.
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        # Kept in an attribute: "Open..." changes the file, so the label must follow.
        self.path_label = ttk.Label(buttons, text=str(path))
        self.path_label.pack(side="left")
        # Packed from the right, so the first one created ends up rightmost.
        ttk.Button(buttons, text="Close", command=root.destroy).pack(side="right")
        ttk.Button(buttons, text="Open...", command=self.open_file).pack(side="right",
                                                                         padx=(0, 6))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right", padx=6)
        ttk.Button(buttons, text="Defaults",
                   command=self.use_defaults).pack(side="right")
        ttk.Button(buttons, text="Reload",
                   command=self.reload).pack(side="right", padx=6)

        # Fill the form from the file. Done last, once every control exists.
        self.reload()

    # --- Pages ---------------------------------------------------------------
    #
    # The widgets tabs show one page at a time. Switching page copies the live
    # positions into the old page's PageData, then loads the new page everywhere.

    @property
    def kinds(self) -> dict[str, str]:
        """The widgets of the current page: id -> kind."""
        return self.pages[self.current].kinds

    @property
    def variables(self) -> dict[str, dict[str, tk.Variable]]:
        """The option variables of the current page's widgets."""
        return self.pages[self.current].variables

    def build_page_bar(self) -> None:
        """Build the bar above the tabs: choose, name and add or delete pages."""
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Page:").pack(side="left")
        # Read-only: the page is chosen from the list; its name is edited below.
        self.page_box = ttk.Combobox(bar, state="readonly", width=18)
        self.page_box.pack(side="left", padx=(4, 12))
        self.page_box.bind("<<ComboboxSelected>>",
                           lambda _e: self.switch_page(self.page_box.current()))
        ttk.Label(bar, text="Name:").pack(side="left")
        # This entry is re-bound to the current page's name each time the page changes
        # (see load_current_page). The page's shortcut is not here: every shortcut is
        # in the Shortcuts tab, so that there is one place to look for them.
        self.name_entry = ttk.Entry(bar, width=16)
        self.name_entry.pack(side="left", padx=(4, 12))
        ttk.Button(bar, text="Delete page", command=self.delete_page).pack(side="right")
        ttk.Button(bar, text="Add page", command=self.add_page).pack(side="right", padx=6)

    def build_shortcuts(self) -> None:
        """Build the Shortcuts tab: one group of fields per kind of action."""
        page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(page, text="Shortcuts")
        # One framed group per entry of config.HOTKEY_GROUPS, each with a row (a label and
        # an entry) per action. The list is not written out here: a new action only
        # needs to be added to the configuration for a field to appear.
        for number, (title, actions) in enumerate(HOTKEY_GROUPS.items()):
            group = ttk.LabelFrame(page, text=title, padding=8)
            group.grid(row=number, column=0, sticky="ew", pady=(0, 10))
            for row, action in enumerate(actions):
                ttk.Label(group, text=HOTKEY_LABELS[action]).grid(
                    row=row, column=0, sticky="w", pady=3)
                ttk.Entry(group, textvariable=self.hotkey_vars[action], width=24
                          ).grid(row=row, column=1, sticky="w", padx=10)
            if title == "Pages":
                # The shortcuts that jump straight to a page: one row per page, which
                # follows the pages as they are added, renamed and deleted.
                self.page_shortcuts = ttk.Frame(group)
                self.page_shortcuts.grid(row=len(actions), column=0, columnspan=2, sticky="w")
        # The format is the one thing the user cannot guess, so spell it out.
        ttk.Label(page, foreground="gray", wraplength=480, text=(
            "A shortcut is modifiers and a key joined by +, for example ctrl+alt+right "
            "or ctrl+shift+f5 (modifiers: ctrl, alt, shift, win). It works whichever "
            "program has the focus, so pick a combination no other program uses. "
            "Leave a field empty for no shortcut. The timer shortcuts act on every "
            "timer; \"more\" and \"fewer minutes\" change the length of a countdown by "
            "one minute, until the daemon is restarted.")
        ).grid(row=len(HOTKEY_GROUPS), column=0, sticky="w", pady=(2, 0))
        self.refresh_page_shortcuts()

    def refresh_page_shortcuts(self) -> None:
        """Rebuild the "go to page" rows of the Shortcuts tab, one per page."""
        # Not built yet (the page bar refreshes before the tabs exist), or no pages.
        if not hasattr(self, "page_shortcuts"):
            return
        # Rebuilt from scratch rather than updated row by row: the number of pages
        # changes (add, delete) as well as their names, and a rebuild handles both with
        # no bookkeeping. The pages' Tk variables are untouched, so nothing typed is lost.
        for child in self.page_shortcuts.winfo_children():
            child.destroy()
        for row, data in enumerate(self.pages):
            # The entry edits the page's own variable, so the shortcut follows the page
            # and is collected with it (see collect). The label shows the page's name as
            # it is being typed, because the name's variable is traced.
            ttk.Label(self.page_shortcuts, text=f"Go to page: {data.name.get()}",
                      width=28).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Entry(self.page_shortcuts, textvariable=data.hotkey, width=24
                      ).grid(row=row, column=1, sticky="w", padx=10)

    def new_page_data(self, name: str, hotkey: str = "") -> PageData:
        """A PageData with fresh variables; renaming it refreshes the page list."""
        # The trace keeps the drop-down in step while the user types a new name, so
        # that the list always shows the names as they are being edited.
        data = PageData(tk.StringVar(value=name), tk.StringVar(value=hotkey))
        data.name.trace_add("write", lambda *_: self.refresh_page_bar())
        return data

    def refresh_page_bar(self) -> None:
        """Show the pages' names in the drop-down, with the current one selected."""
        if not self.pages:
            return
        self.page_box.configure(values=[page.name.get() for page in self.pages])
        self.page_box.current(self.current)
        # The Shortcuts tab lists the pages by name too.
        self.refresh_page_shortcuts()

    def stash_positions(self) -> None:
        """Copy the live positions from the layout editor into the current page."""
        if self.pages:
            self.pages[self.current].positions = self.layout_editor.get_positions()

    def load_current_page(self) -> None:
        """Show the current page everywhere: bar, model and widget list."""
        page = self.pages[self.current]
        # Re-bind the bar's entry to this page's name: an entry edits whichever
        # variable it is bound to, so this is what makes it follow the page.
        self.name_entry.configure(textvariable=page.name)
        self.layout_editor.set_widgets(
            [(name, kind, *page.positions[name]) for name, kind in page.kinds.items()])
        self.refresh_page_bar()
        self.fill_list()

    def switch_page(self, index: int) -> None:
        """Edit another page, keeping what was done on the current one."""
        if index == self.current or not 0 <= index < len(self.pages):
            return
        self.stash_positions()
        self.current = index
        self.load_current_page()

    def add_page(self) -> None:
        """Add an empty page after the last one and switch to it."""
        # Leave the current page in a consistent state first: from now on the layout
        # editor will show the new page, and its live positions would be lost.
        self.stash_positions()
        names = {page.name.get() for page in self.pages}
        number = len(self.pages) + 1
        while f"Page {number}" in names:  # never reuse a name that exists
            number += 1
        self.pages.append(self.new_page_data(f"Page {number}"))
        self.current = len(self.pages) - 1
        self.load_current_page()

    def delete_page(self) -> None:
        """Delete the current page, after confirmation (never the last one)."""
        if len(self.pages) == 1:
            messagebox.showwarning("Cannot delete", "A dashboard needs at least one page.")
            return
        name = self.pages[self.current].name.get()
        if not messagebox.askyesno("Delete page", f"Delete the page {name!r} and its widgets?"):
            return
        del self.pages[self.current]
        # Show the page that took the deleted one's place, or the last page if the
        # deleted one was the last: never an index past the end.
        self.current = min(self.current, len(self.pages) - 1)
        self.load_current_page()

    # --- Tabs ---------------------------------------------------------------

    def build_widgets(self) -> None:
        """Build the Widgets tab: the list on the left, the options form on the right.

        Only the static parts are built here. The form on the right is empty until
        a widget is selected (see show_options).
        """
        page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(page, text="Widgets")

        # Left: the list of widgets, with the add and remove controls under it.
        # Right: the options of the selected widget (self.form, below).
        left = ttk.Frame(page)
        left.pack(side="left", fill="y")
        # exportselection=False keeps the selection when another field (a combobox,
        # for instance) takes the focus; otherwise the list would deselect itself.
        self.listbox = tk.Listbox(left, width=28, height=14, exportselection=False)
        self.listbox.pack(fill="y", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self.on_list_select())
        # The row to add a widget: a drop-down of kinds and the Add button. The
        # drop-down is read-only: only kinds that exist can be added.
        adding = ttk.Frame(left)
        adding.pack(fill="x", pady=(8, 0))
        self.new_kind = tk.StringVar(value=catalog.TYPES["clock"].label)
        ttk.Combobox(adding, textvariable=self.new_kind, state="readonly", width=18,
                     values=[kind.label for kind in catalog.TYPES.values()]
                     ).pack(side="left")
        ttk.Button(adding, text="Add", command=self.add_widget).pack(side="left", padx=4)
        ttk.Button(left, text="Remove widget", command=self.remove_widget
                   ).pack(fill="x", pady=(6, 0))

        # Filled by show_options() each time the selection changes.
        self.form = ttk.LabelFrame(page, text="Options", padding=12)
        self.form.pack(side="left", fill="both", expand=True, padx=(14, 0))

    def build_layout(self) -> None:
        """Build the Layout tab."""
        self.layout_editor = LayoutEditor(
            self.tabs,
            # The model is drawn with the palette being edited, not the saved one.
            # DEFAULT_COLORS fills the gaps while the Colours tab is not built yet.
            colors=lambda: {**DEFAULT_COLORS,
                            **{name: row.get() for name, row in self.colors.items()}},
            on_select=self.select_widget)
        self.tabs.add(self.layout_editor, text="Layout")

    def build_colors(self) -> None:
        """Build the Colours tab: one row per colour of the palette."""
        # One row per colour of the palette, in the palette's order: a label, a
        # swatch that opens the picker, and the code for those who prefer typing.
        page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(page, text="Colours")
        for row, name in enumerate(DEFAULT_COLORS):
            self.colors[name] = ColorRow(page, row, COLOR_LABELS[name], DEFAULT_COLORS[name])

    # --- Widgets tab ----------------------------------------------------------

    def list_text(self, name: str) -> str:
        """How a widget appears in the list: its kind, plus its id if it differs."""
        label = catalog.TYPES[self.kinds[name]].label
        return label if name == self.kinds[name] else f"{label} ({name})"

    def fill_list(self, selected: str | None = None) -> None:
        """Rebuild the list, select a widget and show its options."""
        self.listbox.delete(0, "end")
        for name in self.kinds:
            self.listbox.insert("end", self.list_text(name))
        if selected in self.kinds:
            index = list(self.kinds).index(selected)
            self.listbox.selection_set(index)
            self.listbox.see(index)
        self.show_options(selected if selected in self.kinds else None)

    # --- Selection helpers: the list shows widgets in the order of self.kinds, so
    # an index in the list and a position in the dictionary are the same thing.

    def selected_widget(self) -> str | None:
        """The id of the selected widget, or None."""
        selection = self.listbox.curselection()
        # The list is filled in the order of self.kinds, so an index is enough.
        return list(self.kinds)[selection[0]] if selection else None

    # The selection exists in two places: the list here and the highlighted
    # rectangle on the layout model. These two methods keep them in step: a click
    # in either one is repeated in the other.
    def on_list_select(self) -> None:
        """The user picked a widget in the list: show its options, mark it on the model."""
        name = self.selected_widget()
        self.show_options(name)
        self.layout_editor.select(name)

    def select_widget(self, name: str) -> None:
        """A widget was clicked in the Layout tab."""
        self.fill_list(name)

    def make_variables(self, kind: str,
                       values: dict[str, bool | str]) -> dict[str, tk.Variable]:
        """Create the Tk variables that hold the options of a widget.

        The variables outlive the form: show_options() builds fresh controls bound
        to them each time, so what the user typed is kept when they select another
        widget and come back.
        """
        variables: dict[str, tk.Variable] = {}
        for option in catalog.TYPES[kind].options:
            value = values.get(option.name, option.default)
            variables[option.name] = (tk.BooleanVar(value=bool(value)) if option.kind == "bool"
                                      else tk.StringVar(value=str(value)))
        return variables

    def show_options(self, name: str | None) -> None:
        """Fill the options form for a widget (or with a hint when none is selected)."""
        # Controls cannot be re-bound to other variables, so start from scratch.
        for child in self.form.winfo_children():
            child.destroy()
        if name is None:
            # Nothing selected (for instance right after a page change): drop the
            # previous widget's name from the frame's title, or it would still say
            # "Options: Clock" above the hint.
            self.form.configure(text="Options")
            ttk.Label(self.form, foreground="gray",
                      text="Select a widget, or add one.").pack(anchor="w")
            return
        # What to show comes from the catalog, not from the widget classes: the
        # editor builds the form for any kind, including future ones, without code.
        kind = catalog.TYPES[self.kinds[name]]
        self.form.configure(text=f"Options: {self.list_text(name)}")
        if not kind.options:
            ttk.Label(self.form, foreground="gray",
                      text="This widget has no options.").pack(anchor="w")
        for row, option in enumerate(kind.options):
            variable = self.variables[name][option.name]
            # The control depends on the kind of option, as declared in the catalog.
            # A check box carries its own label, so it spans both columns; the other
            # controls have the label in column 0 and the field in column 1.
            if option.kind == "bool":
                ttk.Checkbutton(self.form, text=option.label, variable=variable
                                ).grid(row=row, column=0, columnspan=2, sticky="w", pady=3)
                continue
            ttk.Label(self.form, text=option.label).grid(row=row, column=0, sticky="w", pady=4)
            if option.kind == "timezone":
                # Not read-only: typing is the fast way to find one among ~600 names.
                ttk.Combobox(self.form, textvariable=variable, width=30,
                             values=sorted(available_timezones())
                             ).grid(row=row, column=1, sticky="w", padx=8)
            elif option.kind == "choice":
                # Read-only: only the values the catalog allows can be picked.
                ttk.Combobox(self.form, textvariable=variable, width=30, state="readonly",
                             values=list(option.choices)
                             ).grid(row=row, column=1, sticky="w", padx=8)
            # Both kinds below store a string in a StringVar, like the text fields: the
            # configuration converts and range-checks them when saving, so a half-typed
            # number never raises an error while the user is still typing.
            elif option.kind == "int":
                # A spin box keeps the number inside the catalog's range.
                ttk.Spinbox(self.form, textvariable=variable, width=8, from_=option.minimum,
                            to=option.maximum).grid(row=row, column=1, sticky="w", padx=8)
            else:
                # Plain text: a city name, a coordinate, a drive letter. What is
                # valid is decided when saving (config.Config.check), not while
                # typing, so that the user can pass through invalid states.
                ttk.Entry(self.form, textvariable=variable, width=32
                          ).grid(row=row, column=1, sticky="w", padx=8)
        if kind.name == "weather":
            # Not obvious from the empty fields alone, so say it.
            ttk.Label(self.form, foreground="gray", wraplength=330, text=(
                "Empty latitude and longitude: the city is looked up by name."
            )).grid(row=len(kind.options), column=0, columnspan=2, sticky="w", pady=(8, 0))

    def new_id(self, kind: str) -> str:
        """The kind's name, or that name followed by a number if it is taken."""
        name, number = kind, 1
        while name in self.kinds:
            number += 1  # the second clock is "clock2", not "clock1"
            name = f"{kind}{number}"
        return name

    def add_widget(self) -> None:
        """Add a widget of the kind chosen in the combo box, where it fits."""
        # The combo box shows labels; go back to the kind's name.
        kind = next(t.name for t in catalog.TYPES.values() if t.label == self.new_kind.get())
        name = self.new_id(kind)
        # The layout editor finds the free spot, so it decides whether there is room.
        # Order matters here: the model is asked first, and only when it accepts
        # are the other two places (kinds and variables) updated, so that a refusal
        # leaves everything as it was.
        if not self.layout_editor.add(name, kind):
            messagebox.showwarning(
                "No room", "The screen has no free room left for this widget.\n"
                "Remove or move a widget, then try again.")
            return
        self.kinds[name] = kind
        self.variables[name] = self.make_variables(kind, {})
        # The layout editor already knows the position; keep the page's copy in
        # step, since collect() reads positions from there for the current page too.
        self.stash_positions()
        self.fill_list(name)

    def remove_widget(self) -> None:
        """Remove the selected widget (nothing happens when none is selected)."""
        name = self.selected_widget()
        if name is None:
            return
        del self.kinds[name], self.variables[name]
        self.layout_editor.remove(name)
        self.fill_list()

    # --- Data ---------------------------------------------------------------

    def show(self, settings: Config) -> None:
        """Replace everything in the form with a configuration."""
        # Rebuild all the places from the configuration (see the class docstring).
        self.pages = []
        for page in settings.pages:
            data = self.new_page_data(page.name, page.hotkey)
            for widget in page.widgets:
                data.kinds[widget.id] = widget.type
                data.variables[widget.id] = self.make_variables(widget.type, widget.options)
                data.positions[widget.id] = (widget.x, widget.y)
            self.pages.append(data)
        self.current = 0
        for action, variable in self.hotkey_vars.items():
            variable.set(settings.hotkeys.get(action, ""))
        for name, row in self.colors.items():
            row.set(settings.colors[name])
        self.load_current_page()

    def reload(self) -> None:
        """Read the file again, discarding the changes made in the form."""
        settings = Config()  # a new file starts from the defaults
        # Set when the file could not be read at all: saving the defaults shown instead
        # would silently destroy it, so save() refuses until the user decides otherwise.
        self.unreadable = False
        if self.path.exists():
            try:
                # Not validated: a file that only breaks the rules (widgets overlapping,
                # a shortcut used twice) must still open, or it could not be fixed here.
                settings = config.load(self.path, validate=False)
            except config.ConfigError as error:
                self.unreadable = True
                messagebox.showerror("Unreadable configuration",
                                     f"{error}\n\nThe defaults are shown. Saving is "
                                     "disabled until you press Defaults or open "
                                     "another file.")
            else:
                try:
                    settings.check()
                except ValueError as error:
                    # The form is filled; collect() repeats this check, so the file
                    # cannot be saved before the problem is fixed.
                    messagebox.showwarning("Invalid configuration",
                                           f"{error}\n\nYou can edit the file, but it "
                                           "cannot be saved until this is fixed.")
        self.show(settings)

    def use_defaults(self) -> None:
        """Replace the form with the defaults; the user chose them, so saving is allowed."""
        self.unreadable = False
        self.show(Config())

    def open_file(self) -> None:
        """Let the user pick another configuration file and edit it instead."""
        # Opening replaces the whole form, so unsaved changes would be lost: ask first,
        # as the user cannot get them back.
        if not messagebox.askokcancel("Open a file",
                                      "Unsaved changes will be discarded. Continue?"):
            return
        # Start in the current file's folder: configuration files usually sit together.
        chosen = filedialog.askopenfilename(
            title="Open a configuration file",
            initialdir=str(self.path.resolve().parent),
            filetypes=[("XML files", "*.xml"), ("All files", "*.*")])
        # An empty result means the dialog was cancelled.
        if not chosen:
            return
        self.path = Path(chosen)
        self.path_label.configure(text=str(self.path))
        # Fill the form from the new file (an invalid one is reported by reload).
        self.reload()

    def collect(self) -> Config:
        """Build a Config from the form; raises ValueError with a message."""
        # Positions come from the layout editor (for the page being shown) or from
        # the pages' own copies, options from the Tk variables and colours from the
        # colour rows: collect() is where the pieces meet again.
        self.stash_positions()
        pages = []
        for data in self.pages:
            widgets = []
            for name, kind in data.kinds.items():
                # Strip text fields: a stray space would make "51.5074 " an invalid number.
                options = {key: (variable.get() if isinstance(variable, tk.BooleanVar)
                                 else variable.get().strip())
                           for key, variable in data.variables[name].items()}
                widgets.append(WidgetConfig(name, kind, *data.positions[name], options))
            pages.append(Page(data.name.get().strip(), widgets, data.hotkey.get().strip()))
        settings = Config(colors={name: row.get() for name, row in self.colors.items()},
                          pages=pages,
                          hotkeys={action: variable.get().strip()
                                   for action, variable in self.hotkey_vars.items()})
        # The same checks as when the daemon loads the file: overlaps, ranges,
        # shortcuts used twice...
        settings.check()
        return settings

    def save(self) -> None:
        """Validate the form and write it to the file, telling the user what happened.

        Validation errors (ValueError) and file errors (OSError) get different
        titles, because the user must act differently: fix a value, or fix the
        file's location or permissions.
        """
        if self.unreadable:
            messagebox.showerror("Cannot save", "The file could not be read, so the form "
                                 "shows the defaults. Saving would destroy the file.")
            return
        try:
            settings = self.collect()
            config.save(settings, self.path)
        except ValueError as error:
            messagebox.showerror("Invalid value", str(error))
        except OSError as error:
            messagebox.showerror("Cannot save", str(error))
        else:
            messagebox.showinfo("Saved",
                                "Configuration saved.\nRestart the daemon to "
                                "apply it.")


def main() -> None:
    """Open the editor on the file given with --config (config.xml by default)."""
    parser = argparse.ArgumentParser(description="Editor of the dashboard's configuration.")
    parser.add_argument("--config", metavar="XML", default=config.default_path(),
                        help="configuration file (default: config.xml)")
    args = parser.parse_args()

    root = tk.Tk()
    root.title("Dashboard configuration")
    Editor(root, Path(args.config))
    root.mainloop()


if __name__ == "__main__":
    main()
