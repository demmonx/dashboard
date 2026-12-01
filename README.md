# usb-dashboard

PC dashboard for a 3.5" USB screen (Turing Smart Screen, USB ID 1A86:5722).
Windows only.

    pip install -r requirements.txt
    python -m usb_dashboard.daemon    # --wait, --page 2, --preview out.png, --config x.xml, --help
    python -m usb_dashboard.editor    # graphical editor of the configuration

## Widgets

The dashboard is a set of widgets. Each one is an instance of a kind, with its
own position and options, and you can add or remove as many as fit on the
480 x 320 screen, including several of the same kind (two clocks in different
time zones, the weather of two cities, two drives...).

| Kind | Shows | Options |
|---|---|---|
| `clock` | time and date | time zone, date |
| `weather` | weather of a city (Open-Meteo) | city, latitude, longitude, humidity and wind |
| `cpu` | usage, frequency, temperature, threads | which lines |
| `gpu` | usage, frequency, temperature, fan speed, FPS | which lines |
| `ram` | memory used | |
| `disk` | usage of a drive, read/write rates | drive letter |
| `network` | download and upload rates | |
| `audio` | default output and input devices | output, input |
| `graph` | a curve of the last minutes of CPU, GPU, RAM or network traffic | value, minutes (1-60) |
| `processes` | the programs using the most CPU or memory | sort by, rows (1-5) |
| `timer` | a countdown or a stopwatch, driven by shortcuts | label, mode, minutes, beep, beep_count, beep_seconds |
| `forecast` | the next hours or days of a city (Open-Meteo) | city, latitude, longitude, hourly/daily, columns |
| `rss` | the latest headlines of an RSS or Atom feed | feed address, title, up to 10 headlines, refresh |

Without latitude and longitude, the city of the weather and forecast widgets is looked
up by name. The last five kinds (graph to rss) are not in the default layout: add them from
the editor, which finds them room.

Details worth knowing:

- **GPU fan**: read from the NVIDIA driver, with nothing else to install. 0 RPM is
  normal at idle: most cards stop their fans at low load and temperature.
  `python -m usb_dashboard.sensors` lists every reading the machine offers, to
  find out why a figure is missing (the CPU temperature needs MSI Afterburner to
  be running, for instance).
- **History graph**: the figures are recorded all the time by a background thread
  (one value every 5 seconds, the last hour is kept), so the curve has no holes when
  its page is not on screen. The thread only runs if the configuration has a graph.
  The GPU needs an NVIDIA driver.
- **Top processes**: programs are grouped by name (a browser's dozens of processes are
  one line); the CPU share is of the whole machine, like Task Manager.
- **Timer**: driven by global shortcuts, set in the editor's Shortcuts tab (empty by
  default, so that they cannot clash with your programs): start/pause (one key that
  does both), pause, resume, reset, and more / fewer minutes (one minute at a time,
  within 1 and 600, for a countdown; a stopwatch ignores them, and the change lasts
  until the daemon restarts, the file keeps the length a new countdown starts with).
  They act on every timer. While a timer runs, its page is refreshed at least every second
  (even with a longer `--interval`), while the other widgets still read their sensors
  at most every 2 seconds; in countdown mode it beeps at zero (3 beeps of 2 seconds by default;
  the number and length are options).
- **News feed**: only `http` and `https` addresses are accepted, the download is
  limited to 1 MB, and feeds that declare XML entities are refused (a protection
  against a classic denial-of-service trick). Only the titles are shown.

## Pages

The dashboard can have several pages, each a full 480 x 320 screen of widgets
(a main page, a games page with the FPS, a page with clocks of other cities...).
One page is shown at a time. Keyboard shortcuts switch the page:

- `ctrl+alt+right` / `ctrl+alt+left`: next / previous page (they wrap around);
- an optional shortcut per page that jumps straight to it (the Shortcuts tab has one
  field per page, named after it).

The shortcuts are global: they work whatever program has the focus (Windows
only, through `RegisterHotKey`, no administrator rights needed). A shortcut is
modifiers and a key joined by `+`, such as `ctrl+alt+right` or `alt+shift+f9`
(modifiers `ctrl`, `alt`, `shift`, `win`; at least one is required). If another
program already uses a combination, the daemon says so on startup and skips it.
Only the page on screen reads its sensors; the others sleep.

## Reliability

The daemon is meant to run for weeks and never gives up by itself:

- **The screen goes away** (unplugged, busy, asleep, a USB glitch): it releases the
  port, logs `screen unavailable: ...` once, and tries again every 5 seconds until
  the screen is back, then logs `screen connected on COMx` and redraws everything.
  The port number may change after a replug: the screen is found again by its USB
  identifiers, unless you forced `--port`.
  While the screen cannot be reached, a red notice ("Connection lost with the USB
  display") stays in the top-right corner of the Windows desktop, on top of the other
  programs, and disappears as soon as the screen answers again. `--no-popup` turns it off.
- **A widget fails** (a sensor that raises, a library that misbehaves): its area stays
  empty, the other widgets keep working, and the error is logged once.
- **A bug elsewhere**: the traceback is logged and the daemon restarts its connection.

Only Ctrl+C stops it, or a configuration error at start-up. Run it with `--log
file.log` to keep these messages (the start-up task already does), and with
`--no-retry` to stop at the first error instead, which is handy to debug. `--wait` is
still accepted but does nothing: retrying is now the default.

## Start with Windows

    python -m usb_dashboard.autostart install      # start the dashboard at each logon
    python -m usb_dashboard.autostart status       # state, last and next run
    python -m usb_dashboard.autostart uninstall

`install` registers a scheduled task for your account (no administrator rights):
it runs `pythonw -m usb_dashboard.daemon --wait` from the project folder, without a
console window, 15 seconds after logon, and restarts the daemon if it crashes.
Extra options go after `install`, for example `install --brightness 80`. With no
console, messages and errors are written to `%LOCALAPPDATA%\usb-dashboard\daemon.log`
(the daemon's `--log` option). Run `install` again after moving the project folder.

To control the daemon once it is installed, use the PowerShell script (no administrator
rights needed):

    .\tools\usb_dashboard.ps1 status              # task, process, screen state, last log lines
    .\tools\usb_dashboard.ps1 restart             # after changing the configuration
    .\tools\usb_dashboard.ps1 stop                # stop it (also a copy started by hand)
    .\tools\usb_dashboard.ps1 start
    .\tools\usb_dashboard.ps1 logs -Follow        # watch the log (-Lines 50 for more)
    .\tools\usb_dashboard.ps1 install             # same as: python -m usb_dashboard.autostart install
    .\tools\usb_dashboard.ps1 uninstall
    .\tools\usb_dashboard.ps1 editor              # open the graphical editor
    .\tools\usb_dashboard.ps1 editor -Config my.xml   # ... on a given configuration file
    .\tools\usb_dashboard.ps1 help

Only one program can use the screen and the shortcuts: stop a daemon started by hand
before the task starts, and close UsbMonitor (35inchENG), which may also start with
Windows.

## Configuration

There are two configuration files next to each other, and the program uses the
first one that exists:

1. `config.local.xml`: your own settings (your city, time zone, layout...). It is
   ignored by git, so it is never published. Create it by copying `config.xml`, or
   just save from the editor after creating an empty one.
2. `config.xml`: the shared settings, committed with the code (neutral: UTC, London).

`--config other.xml` names a file explicitly and wins over both. The daemon, the
editor and the start-up task all follow the same rule.

Everything is in the file (`config.xml` or your local one): the
`<pages>` (each with its `<widget id="..." type="..." x=".." y="..">` and their
`<option>`s), the `<hotkeys>` and the `<colors>`. Everything is optional, and a missing file gives the default
widgets. Files of the previous formats (a top-level `<widgets>`, or `<city>`,
`<timezone>`, `<fields>`, `<layout>`) are still read, as a single page.

`python -m usb_dashboard.editor` edits it without touching the XML:

- **The bar above the tabs**: choose the page to edit, name it, add a page or delete
  it. The other tabs then show that page.
- **Widgets**: the list of widgets of the page, to add (choose a kind) or remove,
  and the options of the selected one.
- **Layout**: move the widgets by drag and drop. The others stay put while
  you drag; dashed outlines show what dropping would do, and it happens on
  release. With "Magnet" on, the widgets in the way move aside, and dropping a
  widget on one of the same size swaps them; if there is no room, it goes back
  where it was. "Snap to edges" sticks edges within 4 px (blue lines; hold Ctrl to
  place freely). Arrow keys move by one pixel.
- **Colours**: a colour picker for each colour.
- **Shortcuts**: all the keyboard shortcuts, in two groups. Pages: next, previous
  and one per page to jump straight to it. Timer: start/pause, pause, resume, reset,
  more and fewer minutes. Conflicts and invalid shortcuts are refused when saving.

Restart the daemon afterwards. Saving from the editor drops the file's comments.

## Files

```
config.xml              the configuration (widgets, colours)
usb_dashboard/          the application (run it with python -m usb_dashboard.<module>)
    daemon.py           entry point: refresh loop, reconnection (--wait)
    usb_screen.py       screen interface (serial protocol, image sending)
    widgets/            what is shown: one module per kind of widget
    editor/             graphical editor (app, layout_editor, colorpicker)
    catalog.py          the kinds of widgets, their sizes and options
    config.py           reads, validates and writes config.xml
    layout.py           rectangles, overlap checks, pushing, free room
    autostart.py        start-up task: install, status, uninstall
    pages.py            the current page, changeable from any thread
    hotkeys.py          parsing of keyboard shortcuts ("ctrl+alt+right")
    hotkey_listener.py  global shortcuts on Windows (RegisterHotKey)
    connection_alert.py when to warn that the screen was lost (shown until it is back)
    popup.py            the notice window in the top-right corner of the desktop (tkinter)
    sensors.py          Windows readers (performance counters, NVML, Afterburner, RTSS)
    drawing.py          shared drawing helpers (fonts, cards, bars, number formats)
    palette.py          colours
tests/                  unit tests (python -m unittest discover -s tests -t .)
                        (test_popup_functional.py opens the real notice window: it runs
                        only with USB_DASHBOARD_GUI_TESTS=1, on a Windows desktop)
tools/                  rule checks, UML generator, usb_dashboard.ps1 (control the start-up daemon)
docs/uml/               generated UML diagrams (Mermaid)
```

A widget has a `type`, an `update()` that reads its data and a `draw()` in its
own image, with (0, 0) at its corner. To add a kind, create a `Widget` subclass
in `usb_dashboard/widgets/`, list it in `widgets/__init__.py` and describe it
(size, options) in `catalog.py`.

## Development rules

The rules are in `CLAUDE.md` (English only, unit tests with at least 80 %
coverage, at least 30 % comments in the production code, UML diagrams up to date before each commit)
and are checked by one command:

    pip install -r requirements-dev.txt
    python tools/check_rules.py                 # or: comments, language, uml, tests
    python tools/generate_uml.py                # rewrites docs/uml/ (Mermaid)
    git config core.hooksPath .githooks         # run both before every commit

Close UsbMonitor (35inchENG) first: only one program can open the port.
