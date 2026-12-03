# User guide

This guide explains how to use the three parts of dashboard:

1. the **USB screen**, the 3.5-inch display on your desk, driven by the daemon;
2. the **web dashboard**, a page in your browser that shows the same figures and
   lets you arrange them (and the USB screen's pages) without touching a file;
3. the **Python programs** that run everything: the daemon, the metrics service
   (the REST API), and a few helpers.

The README describes the project and its installation in detail. This guide is about
using it day to day.

---

## Prerequisites

The dashboard reads the figures from the computer's own sources. Some of them come from
third-party programs, which must be installed and running for those figures to appear. A
figure that has no source is shown as missing, and the rest keeps working.

Developed and tested with Python 3.15. Use a recent Python 3.

### Windows

**Always needed**

- Python 3, and the libraries of `requirements.txt` (`pip install -r requirements.txt`):
  pyserial (the USB screen), pillow (drawing), psutil (processor and memory),
  pycaw (the default audio devices), tzdata (time zones).
- The USB screen, connected to a USB port. It appears as a serial port (COM).
- No administrator rights are needed, not even for the start at logon.

**For the graphics card**

- **NVIDIA**: the NVIDIA driver, which ships the NVML library the dashboard reads for usage,
  clock, temperature and fan speed. Nothing else to install.
- **Another brand (AMD, Intel)**: MSI Afterburner, with its hardware monitoring running.

**For the processor temperature and the other Afterburner readings**

- **MSI Afterburner** must be running, with hardware monitoring enabled. It provides the CPU
  temperature, the CPU clock and power, and the GPU readings of a card that is not NVIDIA.

**For the frame rate (FPS)**

- **RivaTuner Statistics Server (RTSS)**, which is installed with Afterburner, must be
  running. It measures the frame rate of a game while the game is on screen. Outside a game
  there is no frame rate to show.

### Linux

**Always needed**

- An **X11** session (GNOME or KDE). **Wayland is not supported**: the global shortcuts
  need X11.
- PulseAudio or PipeWire, for the default audio devices (the `pactl` command).
- The system packages, once:

  ```bash
  sudo apt install lm-sensors dmidecode libnotify-bin pulseaudio-utils libglib2.0-bin
  ```

  (`dmidecode` reads the RAM speed, `libnotify-bin` shows the notices, `libglib2.0-bin`
  provides `gdbus`.)
- The Python libraries of `requirements.txt`, which on Linux also install python-xlib
  (the global shortcuts).
- The USB screen is a serial device. Add your user to the `dialout` group and log in again,
  or install the udev rule given in the README.

**For the temperatures and the fan speeds**

- **lm-sensors**, configured for your hardware (`sudo sensors-detect`, once). The
  processor, motherboard and fan figures come from it.

**For the graphics card**

- The NVIDIA driver (NVML), as on Windows.

Linux support is written and tested with fake command outputs, but it has not yet been run
on a real Linux machine. Please report anything that does not work.

### What does not work where

| Feature | Windows | Linux |
|---|---|---|
| Processor, memory, drive, network, audio | yes | yes (audio through `pactl`) |
| NVIDIA graphics card | yes (NVML) | yes (NVML) |
| Graphics card of another brand | only with MSI Afterburner | no |
| Processor temperature | with MSI Afterburner | with lm-sensors |
| Frame rate (FPS) | with RivaTuner, while a game is on screen | no |
| Afterburner readings (clock, power, fans) | yes, while Afterburner runs | no |
| RAM speed | yes | yes, only with root rights (`dmidecode`) |
| Global keyboard shortcuts | yes | yes on X11; not on Wayland |
| Notices (red and blue) | a window on the desktop | the desktop's notifications: the words tell the two apart, the colour is not set |
| Start at logon | a scheduled task (no administrator rights) | an XDG autostart entry |

### Limitations to know about

- **Figures are missing, not wrong.** When a source is not running, its figure is shown as
  missing. `python -m dashboard.sensors.dispatcher` lists the readings the computer offers, which
  helps find the one that is missing.
- **The GPU fan reads 0 RPM at idle.** Most cards stop their fans at low load: this is normal.
- **The frame rate is only measured in a game.** RivaTuner measures the game on screen.
- **Shortcuts belong to the computer.** A shortcut that another program already uses is
  skipped, and the daemon names it in its log.
- **Only one program can use the USB screen.** Stop a daemon started by hand before the
  start-up task starts, and close UsbMonitor if it runs.

---

## 1. Getting started

Install the dependencies once, from the project folder:

```powershell
pip install -r requirements.txt
```

Start the daemon, which drives the USB screen:

```powershell
python -m dashboard.usb.daemon
```

Then open the web dashboard. The API and the daemon are two separate programs: start the API
first, then the daemon, which reads the figures from it:

```powershell
python -m dashboard.api.metrics_api
python -m dashboard.usb.daemon --metrics-url http://127.0.0.1:9000
```

Open <http://127.0.0.1:9000/> in a browser on this computer. The page is the web dashboard.

---

## 2. The web dashboard

### 2.1 The header

From left to right:

- **The title** (the computer's name). Clicking it returns to the dashboard.
- **The clock**, with the date beneath it.
- **Locked / Unlocked**: the layout lock. It is locked by default, so nothing moves by
  accident. Click it to unlock the layout for editing. The choice is kept by this browser.
- **Live**: the figures arrive. Other states are *Waiting for the service* (the metrics
  service is not reachable) and *Pairing needed* (this device must be paired, see 2.8).
- **The Options menu** (the gear icon), with three entries, in this order:
  **Theme**, **USB screen** and **Settings**. The USB screen entry only appears when the
  USB screen editor is turned on in Settings.

### 2.2 The dashboard, locked

The dashboard shows the displays on a grid. Each page is one grid. Displays cannot be
moved, resized or removed while the layout is locked.

### 2.3 The dashboard, unlocked

When you click **Unlocked**, the dashboard shows editing tools:

| What you want | What you do |
|---|---|
| Add a display | Click **Add widget** (see 2.4). |
| Move a display | Press on the display and drag it. The others move aside to make room. |
| Resize a display | Drag its bottom-right corner. |
| Change its options | Click the **pencil** button in its corner (only on displays that have options), change the values, click **Save**. See 2.5. |
| Remove a display | Drag it up to the red zone at the top of the screen, and confirm with **Remove**. Cancel keeps it. |
| Move a display to another page | Hold it against the **left or right edge** of the screen. The page turns after about a third of a second, and the display goes with it. Release it where you want it on that page. |
| Create a page | Carry a display past the **right edge** while on the last page. A new page is made and the display goes there. There can be up to five pages. |

The small **information mark** beside **Add widget** repeats these instructions as a tooltip.

Releasing a display always saves its new place. The layout is saved as you go, so there
is no Save button for positions.

### 2.4 Adding a display

Click **Add widget**. If there is room on the page you are looking at, a processor display
is added at the bottom of it, and you can then change it with the pencil. If there is no
room, the view moves to the next page (a new page is created first if you are on the last
one and there is room for another). The **Add a widget** panel opens for that page, where
you choose the kind of display and its options, then click **Add**.

The kinds of display are listed in section 3.

### 2.5 Changing a display's options

Click the **pencil** of a display. The **Edit** panel opens with its current options.
Change them and click **Save**; **Cancel** closes the panel without changing anything. An
option that is not valid is refused with a message, and the panel stays open.

### 2.6 Moving between pages

On a computer or a tablet:

- the **arrows** on the sides turn to the previous or next page;
- the **dots** under the grid jump to a page;
- a **swipe** sideways on an empty part of the page turns it. A touch that starts on a
  display moves that display instead when the layout is unlocked.

On a phone the displays are stacked in their order, one page at a time. They cannot be
moved or resized on a phone, so the editing tools do not appear there.

### 2.7 The Theme page

Open **Options > Theme** to change the colours shared by the web dashboard and the USB
screen. Click a colour swatch to open the colour ring: a circle of hues, and a row of
whites, greys and blacks. Each change is saved a moment after you make it.

**Reset colours** puts the default colours back, after a confirmation.

### 2.8 The USB screen editor

Open **Options > USB screen** to edit the pages that the USB screen shows. The entry is
hidden until the editor is turned on in **Settings** (see 2.9).

The editor has two sub-menus, **Pages** and **Shortcuts**.

**Pages**

- The page list shows the pages in their order. Drag a page to reorder it; the page you
  drag stays selected.
- **Add** opens a popup for the name of the new page. **Edit** (pencil) renames the selected
  page. **Remove** deletes it after a confirmation. Their **Save** and **Cancel** buttons
  work like the dashboard's.
- The widgets of the selected page are shown on a preview of the screen. Drag a widget to
  move it. **Add widget** opens a popup: choose the kind, set its options, click **Add**.
- Select a widget in the list, then use the **pencil** to change its options in a popup
  (**Save** applies them, **Cancel** closes). **Remove** deletes the selected widget.
- **Arrange automatically** places every widget of the page in a tidy layout.
- **Use defaults** puts the pages and shortcuts back to the defaults, after a confirmation.
  It is greyed out while the document already is the default one.
- **Apply** sends the change to the USB screen after a confirmation. Nothing reaches the
  USB screen before you click Apply. Adding, removing and moving widgets need Apply; the
  shortcuts and the options of a widget are saved as soon as they are valid.

**Shortcuts**

- The keyboard shortcuts of the screen: next and previous page, one shortcut per page,
  and the timer's keys. A shortcut is saved as soon as it is valid. A shortcut that is
  already used, or is not valid, is refused and shown in its field.

### 2.9 Settings

Open **Options > Settings**. The page is made of cards:

- **Paired devices**: the phones and tablets that paired with this computer. Remove one to
  sign it out; it must pair again.
- **Time zone of this device**: the zone used by the clocks that do not set their own.
- **Refresh**: how often the figures are read, from 1 to 60 seconds (2 seconds by default).
- **News feeds**: the RSS or Atom feeds the feed displays can show. Give each a name and an
  `https://` address. Removing a feed or a place asks for a confirmation first.
- **Places**: the cities of the weather and forecast displays, by name.
- **USB screen editor**: **On** shows the USB screen entry in the Options menu; **Off** hides it.
  The default is **Off**.

Each change is checked by the server and saved at once. A change the server refuses is
not kept, and the page shows why.

### 2.10 Pairing a phone or a tablet

This computer is trusted and needs no code. Another device must pair once:

1. Start the API so that it listens on the local network:
   `python -m dashboard.api.metrics_api --lan`.
2. On the phone, open `http://<the computer's address>:9000/`. The page asks for a pairing
   code.
3. On the computer, a notice appears on the desktop with a six-digit code, valid for two
   minutes. Type it on the phone.
4. The phone then keeps a session for 30 days. Remove it from **Settings > Paired devices**
   at any time.

Phones and tablets see the same dashboard. Because the list of processes is part of the
figures, every device except this computer must be paired.

**The Android app.** The app in `android/` is a shortcut to the same page for a tablet:

1. Install it (see `android/README.md`, "Build").
2. Enter the computer's IP address and the port (9000 by default), or tap **Scan the network**
   to pick the computer from a list. The API must have been started with `--lan`.
3. Pair as above. The app then keeps the page open with the screen on.

---

## 3. The kinds of display

| Kind | Shows | Options |
|---|---|---|
| Metric | a figure (processor, graphics card, memory, drive space, network, disks) as a bar, a percentage, a half gauge or a graph | the figure and the style |
| News feed | the latest headlines of a feed | the feed |
| Current weather | the weather of a place | the place |
| Forecast | the forecast by hours or by days | the place, hourly or daily |
| Processor | load, frequency, temperature, threads | which lines |
| Graphics card | load, frequency, temperature, fan, frames per second | which lines |
| Memory (RAM) | memory used | |
| Drive | usage of a drive and its read and write rates | the drive |
| Network | download and upload rates, and the computer's address on the local network | |
| Audio | the default output and input devices | |
| Top processes | the programs that use the most processor or memory | the sort and the number of rows |

Only some kinds have options to edit. The pencil appears on those.

The USB screen has its own catalogue of widgets, which also includes the clock, the history
graph and the timer (see the Widgets section of the README). The web dashboard offers the kinds
above.

---

## 4. The Python programs

All commands are run from the project folder.

### 4.1 The daemon

```powershell
python -m dashboard.usb.daemon
```

It reads the configuration, drives the USB screen, and shows the pages. Its options:

| Option | Meaning |
|---|---|
| `--port COM3` | serial port of the screen. Detected automatically when omitted. |
| `--brightness 60` | screen brightness, 0 to 100 (default 60). |
| `--interval 5` | seconds between two updates of the screen (default 5). |
| `--full` | send the whole screen each time (slower, for debugging). |
| `--wait` | kept for compatibility: waiting for the screen and reconnecting is the default. |
| `--no-retry` | stop at the first error instead of reconnecting (for debugging). |
| `--no-popup` | do not show a notice on the desktop while the screen is unreachable. |
| `--preview out.png` | save an image of the page instead of sending it to the screen. |
| `--page 2` | page shown at start, or saved by `--preview` (default 1). |
| `--log FILE` | append messages and errors to a file (useful when started with no console). |
| `--config FILE.json` | configuration file to use (see section 5). |
| `--metrics-url URL` | the API the figures come from (default `http://127.0.0.1:9000`). |

To see the image of a page without a screen:

```powershell
python -m dashboard.usb.daemon --preview page1.png --page 1
```

### 4.2 The metrics service (REST API)

```powershell
python -m dashboard.api.metrics_api
```

It serves the figures, the internet data and the settings as JSON, and the web dashboard
itself. Its options:

| Option | Meaning |
|---|---|
| `--port 9000` | port to listen on (default 9000). |
| `--host 127.0.0.1` | address to listen on (default: this computer only). |
| `--lan` | listen on every address, for phones and tablets. |
| `--config FILE.json` | configuration file the settings use. |
| `--no-popup` | print the pairing codes in the console instead of a notice window. |

Some endpoints you can try in a browser or with `curl`:

- `http://127.0.0.1:9000/health`: is the service alive?
- `http://127.0.0.1:9000/metrics`: the latest figures.
- `http://127.0.0.1:9000/history?metric=cpu&seconds=600`: the last ten minutes of processor load.
- `http://127.0.0.1:9000/settings`: the configuration document.

Errors are answered as JSON: 400 for a bad value, 401 when a paired session is needed,
404 for an unknown path, 502 when an internet source does not answer, 503 before the first
figures are read.

### 4.3 Listing the sensors

```powershell
python -m dashboard.sensors.dispatcher
```

Lists every reading the computer offers, which helps when a figure is missing. The
processor temperature, for example, needs MSI Afterburner to be running.

### 4.4 Starting with Windows

```powershell
python -m dashboard.usb.autostart install
python -m dashboard.usb.autostart status
python -m dashboard.usb.autostart uninstall
```

`install` starts the daemon at each logon, without a console window and without
administrator rights. Options given after `install` are passed to the daemon, for example
`install --brightness 80`. Run `install` again if you move the project folder.

### 4.5 The PowerShell helper

`tools\dashboard.ps1` controls the installed daemon:

```powershell
.\tools\dashboard.ps1 status
.\tools\dashboard.ps1 restart
.\tools\dashboard.ps1 stop
.\tools\dashboard.ps1 start
.\tools\dashboard.ps1 logs -Follow
.\tools\dashboard.ps1 editor
```

`-Service api` picks the web API instead of the USB screen, for any action.

On Linux, `tools/dashboard.sh` does the same (`-s api` for the API):

```bash
tools/dashboard.sh status
tools/dashboard.sh -s api restart
tools/dashboard.sh logs -n 50 -f
```

Only one program can use the USB screen. Stop a daemon started by hand before the start-up
task starts.

### 4.6 Linux

The Linux backends are described in the README, in the Linux section.

---

## 5. The configuration file

Everything is kept in one JSON file: the pages and their displays, the positions, the
shortcuts and the colours. Two files can exist, and the first one that exists is used:

1. `config.local.json`: your own settings. It is ignored by git.
2. `config.json`: the shared defaults.

`--config other.json` names a file explicitly. Changes made in the web dashboard are saved
to the file in use.

The daemon checks the file about every 30 seconds and applies a change. A file that is not
valid is reported in a notice on the desktop.

Converting an older `config.xml` once:

```powershell
python -m dashboard.usb.config migrate
```

---

## 6. When something is not right

| What you see | What to check |
|---|---|
| The dashboard says *Waiting for the service* | The service is not running. Start `python -m dashboard.api.metrics_api`, or the daemon. |
| The dashboard says *Pairing needed* | This device is not paired yet. Follow 2.10. |
| The USB screen stays dark | Another program may use the screen (UsbMonitor, a daemon started by hand). Check the log with `tools\dashboard.ps1 logs`. |
| A figure is missing or always empty | Run `python -m dashboard.sensors.dispatcher`. Some readings need a driver or a program (see 3). |
| A shortcut does nothing | Another program may already use it. The daemon names it in its log and skips it. |
| A message starting with *Not saved:* | The server refused the change. The message says why. |
| *No room left on the last page* | There are five pages, the maximum. Remove a display or a page first. |
