# dashboard

Essentially a dashboard for the computer: it shows its figures (processor, graphics card, memory,
drives, network, audio), the weather and the news. It runs on Windows, and on Linux with an X11
session (see "Linux" below).

## The two parts

### The web dashboard

The page served by the API, at `http://127.0.0.1:9000/` (or on the local network with `--lan`),
on a computer, a tablet or a phone. Its displays sit on a grid that is moved and resized with the
mouse or a finger, and the layout is saved in the configuration. See
[docs/USER_GUIDE.md](docs/USER_GUIDE.md), section 2.

### The dashboard on the small screen

The 3.5-inch USB screen (Turing Smart Screen, USB ID 1A86:5722), driven by the daemon: pages of
widgets, switched with keyboard shortcuts. Its pages are edited in the web dashboard, under
Options > USB screen.

## Start

    pip install -r requirements.txt
    python -m dashboard.usb.daemon    # --wait, --page 2, --preview out.png, --config x.xml, --metrics-url URL, --help
    python -m dashboard.api.metrics_api   # optional: the figures over a REST API (see "Metrics API")

For a step-by-step guide to the web dashboard, the USB screen editor and the Python
programs, see [docs/USER_GUIDE.md](docs/USER_GUIDE.md). To change the code, the principles, the
tests, how to add a widget and the REST API reference are in [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md).

## Widgets

The dashboard is a set of widgets. Each one is an instance of a kind, with its
own position and options, and you can add or remove as many as fit on the
480 x 320 screen, including several of the same kind (two clocks in different
time zones, the weather of two cities, two drives...).

| Kind | Shows | Options |
|---|---|---|
| `clock` | time and date | time zone, date |
| `weather` | weather of a city (Open-Meteo) | city, humidity and wind |
| `cpu` | usage, frequency, temperature, threads | which lines |
| `gpu` | usage, frequency, temperature, fan speed, FPS | which lines |
| `ram` | memory used | |
| `disk` | usage of a drive, read/write rates | drive letter |
| `network` | download and upload rates, and the computer's address on the local network | |
| `audio` | default output and input devices | output, input |
| `graph` | a curve of the last minutes of CPU, GPU, RAM or network traffic | value, minutes (1-60) |
| `processes` | the programs using the most CPU or memory | sort by, rows (1-5) |
| `timer` | a countdown or a stopwatch, driven by shortcuts | label, mode, minutes, beep, beep_count, beep_seconds |
| `forecast` | the next hours or days of a city (Open-Meteo) | city, hourly/daily, columns |
| `rss` | the latest headlines of an RSS or Atom feed | feed address, title, up to 10 headlines, refresh |

The city of the weather and forecast widgets is looked up by name. The last five kinds (graph to rss) are not in the default layout: add them from
the editor, which finds them room.

Details worth knowing:

- **GPU fan**: read from the NVIDIA driver, with nothing else to install. 0 RPM is
  normal at idle: most cards stop their fans at low load and temperature.
  `python -m dashboard.sensors.dispatcher` lists every reading the machine offers, to
  find out why a figure is missing (the CPU temperature needs MSI Afterburner to
  be running, for instance).
- **History graph**: the figures are recorded all the time by the metrics service
  (one value every 2 seconds, the last hour is kept), so the curve has no holes when
  its page is not on screen. The GPU needs an NVIDIA driver.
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
Only the page on screen is refreshed; the figures themselves are sampled by the
metrics service, whichever page is shown.

## REST API

The figures, the internet data (news, weather, forecasts) and the settings are served
as JSON by one API (`dashboard/api/metrics_api.py`). The dashboard and the browser
interface are both clients of it:

- **Two services**: the API (`python -m dashboard.api.metrics_api`, port 9000 by default,
  `--port`, `--host`, `--lan`) and the USB screen daemon (`python -m dashboard.usb.daemon`), which
  reads the figures from the API at `--metrics-url` (default `http://127.0.0.1:9000`). Each one
  has its own start-up task (see "Start with Windows").

| Endpoint | Answers |
|---|---|
| `/health` | `{"status": "ok"}` |
| `/system` | the facts that do not change: `cpu_name`, `cpu_threads`, `cpu_base_mhz`, `gpu_name`, `ram_speed` |
| `/metrics` | the latest snapshot: `cpu`, `gpu`, `ram`, `network`, `disk_io`, `processes` |
| `/history?metric=cpu&seconds=600` | recorded values, oldest first (`cpu`, `gpu`, `ram`, `net_down`, `net_up`) |
| `/disk?drive=C:` | percent used of a drive (`null` if Windows cannot read it) |
| `/feeds?url=https://…` | title and headlines of a news feed (kept five minutes) |
| `/weather?city=` | current weather of a city (kept ten minutes) |
| `/forecast?kind=hourly` or `daily`, and a place | the forecast (kept ten minutes) |
| `GET /settings`, `PUT /settings` | the whole configuration document (see "Configuration") |

Errors are JSON too: 400 for a bad value, 401 without a paired session, 404 for an unknown
path or city, 502 when an internet source does not answer, 503 before the first sample.
Example: `curl http://127.0.0.1:9000/metrics`.

**Access.** This computer is trusted: the figures, the internet data and the settings need
nothing. Any other device must pair once. From its page it asks for a code; a notice then
appears on the computer's desktop, with a six-digit code valid for two minutes (only one
request waits at a time). The device types the code and receives a session, kept in a
cookie for 30 days. The sessions are listed and removed on the computer's Settings page.
Nothing sensitive is written in clear: a session is stored as a hash, in `api_sessions.json`
at the root of the project (ignored by git).

**The local network.** `--lan` on the API makes it reachable from phones and tablets, on the
default port 9000 (`--port` to choose another). The Android app in `android/` uses this same
address: it connects to the IP and port typed by the user, or lists the PCs that answer on the
port in the device's /24 subnet (see `android/README.md`).
Then every endpoint except `/health` and the pairing needs a paired session, because the
figures include the process list. Without the daemon (the standalone API), the codes are
printed in the console instead of the notice.

The audio widget is not part of the API: it reads Windows' sound devices itself.

## Web interface

The interface is a page served by the API, at the same address (for example
`http://192.168.1.20:9000/` with `--lan`). It shows the displays on a grid that is moved
and resized with the mouse or the finger, and it is saved in the configuration.

- **Displays**: a metric (processor, graphics card, memory, drive space, network, disks)
  as a percentage, a progress bar, a graph of the last minutes, a drive, or its rates; a
  news feed; the current weather of a place; a forecast by hours or days.
- **Layouts**: one for the computer and one for the tablet. A phone shows the displays
  stacked in their order, without moving them.
- **Settings**: the paired devices (listed and removable), the news feeds (name and `https://`
  address) and the places (a city name).

The page is built from `web/` (React, Vite, react-grid-layout, uPlot) into
`dashboard/api/web_ui/`, which is committed, so the dashboard needs no Node.js. To change
the interface, install Node.js, then:

```powershell
cd web
npm install
npm test
npm run build
```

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
- **The API does not answer** (it is not running, or `--metrics-url` names the wrong address): the figures show dashes, and `metrics service unreachable` is logged once,
  with `metrics service reachable` when it is back. A failing sample is logged once too,
  and sampling goes on.
- **A bug elsewhere**: the traceback is logged and the daemon restarts its connection.

Only Ctrl+C stops it, or a configuration error at start-up. Run it with `--log
file.log` to keep these messages (the start-up task already does), and with
`--no-retry` to stop at the first error instead, which is handy to debug. `--wait` is
still accepted but does nothing: retrying is now the default.

## Start with Windows

The two services start at each logon, as two scheduled tasks of your account (no administrator
rights). Install the API first, then the USB screen:

    python -m dashboard.api.autostart install --lan   # the API: "Dashboard API" (--lan: phones)
    python -m dashboard.usb.autostart install         # the USB screen: "USB Dashboard"
    python -m dashboard.usb.autostart status          # state, last and next run (either one)
    python -m dashboard.usb.autostart uninstall       # remove a task (the API has its own)

Each task runs `pythonw -m <module>` from the project folder, without a console window, 15
seconds after logon, and restarts its program if it crashes. Extra options go after `install`
(for example `install --brightness 80` for the USB screen, `install --lan` for the API). With no
console, messages and errors are written to `%LOCALAPPDATA%\dashboard\daemon.log` (the USB screen)
and `%LOCALAPPDATA%\dashboard\api.log` (the API). Run `install` again after moving the project folder.

    .\tools\dashboard.ps1 status              # task, process, screen state, last log lines
    .\tools\dashboard.ps1 restart             # after changing the configuration
    .\tools\dashboard.ps1 stop                # stop it (also a copy started by hand)
    .\tools\dashboard.ps1 start
    .\tools\dashboard.ps1 logs -Follow        # watch the log (-Lines 50 for more)
    .\tools\dashboard.ps1 install             # same as: python -m dashboard.usb.autostart install
    .\tools\dashboard.ps1 uninstall
    .\tools\dashboard.ps1 editor              # open the graphical editor
    .\tools\dashboard.ps1 editor -Config my.xml   # ... on a given configuration file
    .\tools\dashboard.ps1 help
    .\tools\dashboard.ps1 -Service api status   # the API instead of the USB screen (any action)

Only one program can use the screen and the shortcuts: stop a daemon started by hand
before the task starts, and close UsbMonitor (35inchENG), which may also start with
Windows.

## Linux

Runs on an X11 session (GNOME or KDE, not Wayland) with PulseAudio or PipeWire.
Each part that differs between systems has one module per system, chosen at start-up
(`platform_support.py`); the Windows code is unchanged.

    pip install -r requirements.txt               # python-xlib is installed on Linux only
    sudo apt install lm-sensors dmidecode libnotify-bin pulseaudio-utils libglib2.0-bin   # gdbus
    python -m dashboard.api.metrics_api           # the same options as on Windows
    python -m dashboard.usb.daemon                # the USB screen, reading the API
    python -m dashboard.usb.autostart install     # start at login (~/.config/autostart)
    python -m dashboard.api.autostart install     # the API starts at login too

What works: the CPU name, usage and frequency, the temperatures and fan speeds (lm-sensors),
the NVIDIA card (the driver's NVML library), the RAM speed (dmidecode, needs root: without
it the figure shows as unknown), the default audio devices and their volume (pactl), the
red and blue notices (through the desktop's notification service, so the colour is not
set: the words tell the two apart), the global shortcuts (X11 grabs), the start at login
and the log file (`~/.local/state/dashboard/daemon.log`).

What does not: MSI Afterburner and RivaTuner are Windows programs, so there is no frame
rate and no Afterburner readings. Global shortcuts do not work on Wayland. The notice is
placed by the desktop, not in the top-right corner.

The screen is a serial device: add your user to the `dialout` group (then log in again),
or install a udev rule for the USB ID 1A86:5722, for example in
`/etc/udev/rules.d/99-usb-dashboard.rules`:

    SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="5722", MODE="0660", GROUP="dialout"

Linux support has been written and unit-tested with fake command outputs, but not run
on a real Linux machine yet: the X11 grabs, the notifications and the lm-sensors and
pactl parsing need a first check on one.

## Configuration

The configuration is one JSON file. Two files can exist, and the program uses the
first one that exists:

1. `config.local.json`: your own settings (your city, time zone, layout...). It is
   ignored by git, so it is never published.
2. `config.json`: the shared settings, committed with the code (neutral: UTC, London).

`--config other.json` names a file explicitly and wins over both. The daemon, the
editor and the start-up task all follow the same rule.

Files of the previous format (`config.xml`, `config.local.xml`) are still read while
no JSON file is beside them. Convert them once, then the JSON file takes over and the
XML is ignored:

    python -m dashboard.usb.config migrate                 # config.local.xml, else config.xml
    python -m dashboard.usb.config migrate config.xml      # or a named file

The conversion never overwrites a JSON file, and keeps the XML as a backup.

Everything is in the file: the `pages` (each with its `widgets`, a position and
`options`), the `hotkeys` and the `colors`. Everything is optional, and a missing file
gives the default widgets. The format is documented in `dashboard/usb/config.py`.

The USB screen's pages are edited in the browser, on the page's **USB screen** tab
(see "Web interface"), so the JSON never has to be touched by hand:

- **The bar above the tabs**: choose the page to edit, name it, add a page, delete it
  or move it up and down. The other tabs then show that page.
- **Widgets**: the list of widgets of the page, to add (choose a kind) or remove,
  and the options of the selected one.
- **Layout**: move the widgets by drag and drop on a model of the screen. With
  "Magnet" on, the widgets in the way move aside, and dropping a widget on one of the
  same size swaps them; if there is no room, it goes back where it was. "Snap to
  edges" sticks edges within 4 px (hold Ctrl to place freely). Arrow keys move by one
  pixel.
- **Colours**: the palette, one colour per line, as `#rrggbb`.
- **Shortcuts**: all the keyboard shortcuts, in two groups. Pages: next, previous
  and one per page to jump straight to it. Timer: start/pause, pause, resume, reset,
  more and fewer minutes. Conflicts and invalid shortcuts are refused when saving.

Restart the daemon afterwards.

## Files

```
config.json             the configuration (widgets, colours)
dashboard/              the package: the parts below, plus the package itself
    usb/                the USB screen part: run it with python -m dashboard.usb.daemon
        daemon.py       entry point: refresh loop, reconnection (--wait)
        usb_screen.py   screen interface (serial protocol, image sending)
        drawing.py      drawing helpers for the widgets (fonts, cards, bars, number formats)
        layout.py       rectangles, overlap checks, pushing, free room
        widgets/        what is shown: one module per kind of widget (they ask the API)
        catalog.py      the kinds of USB widgets, their sizes and options
        usb_catalog.py  the same, as data for the browser editor of the USB screen
        config.py       reads, validates and writes config.json (migrates config.xml)
        palette.py      colours
        pages.py        the current page, changeable from any thread
        reload.py       notices an edit of config.json and applies it
        connection_alert.py when to warn that the screen was lost (shown until it is back)
        hotkey_listener.py  global shortcuts on Windows (RegisterHotKey)
        hotkey_listener_linux.py global shortcuts on X11 (python-xlib)
        popup.py        the notice window in the top-right corner of the desktop (Windows API)
        popup_linux.py  the notice through the desktop's notifications (notify-send)
        autostart.py    the USB screen as a start-up task (python -m dashboard.usb.autostart)
    api/                the web API: run it with python -m dashboard.api.metrics_api
        metrics_api.py  the REST API: routes, pairing, settings
        metrics.py      the collector: samples every figure, computes rates and rankings
        history.py      recorded values for the graphs, and the rate arithmetic
        metrics_client.py what the widgets use to read the API (short timeout and cache)
        sources.py      internet data (feeds, weather, forecasts), cached
        feeds.py        RSS and Atom reading, shared by the API and the news widget
        web.py          downloads from the internet, with their precautions
        auth.py         pairing codes and sessions (api_sessions.json)
        pairing_notice.py the notice that shows a pairing code on the computer
        web_settings.py the browser's part of the configuration, checked
        web_files.py    the files of the browser interface, never outside their folder
        autostart.py    the API as a start-up task (python -m dashboard.api.autostart)
        web_ui/         the built browser interface, served by the API (committed)
    sensors/            the hardware
        dispatcher.py   the readers of the running system (picks Windows or Linux)
        windows.py      Windows readers (performance counters, NVML, Afterburner, RTSS)
        linux.py        Linux readers (/proc, lm-sensors, NVML, dmidecode)
        audio_linux.py  default audio devices on Linux (pactl)
        readings.py     finding a figure among the readings of a monitoring program
        diagnosis.py    the message for each source that gives nothing
    utils/              shared helpers that depend on nothing else in the project
        logfile.py      trims the log file at start
        hotkeys.py      parsing of keyboard shortcuts ("ctrl+alt+right")
        platform_support.py which module of each part is used on this system
        service.py      the two services (the USB screen and the API): names, modules, logs
        autostart.py    start-up tasks on Windows, one per service
        autostart_linux.py start-up entries on Linux (XDG autostart), one per service
web/                    the browser interface's sources (React, Vite): npm test, npm run build
android/                the Android client: a WebView onto the browser interface (Kotlin,
                        Gradle); its own project, see android/README.md
tests/                  unit tests, in groups that mirror the packages: usb/, api/, sensors/,
                        utils/, tools/ (python -m unittest discover -s tests -t .)
                        (test_popup_functional.py opens the real notice window: it runs
                        only with USB_DASHBOARD_GUI_TESTS=1, on a Windows desktop)
tools/                  rule checks, UML generator, dashboard.ps1 (control the start-up daemon)
docs/uml/               generated UML diagrams (Mermaid)
```

A widget has a `type`, an `update()` that asks the metrics client for its data (never
the hardware directly) and a `draw()` in its own image, with (0, 0) at its corner. To add a kind, create a `Widget` subclass
in `dashboard/usb/widgets/`, list it in `widgets/__init__.py` and describe it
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

## License

MIT. See [LICENSE](LICENSE).
