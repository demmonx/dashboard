# Developer guide

This guide is for people who change usb-dashboard: the Python daemon and metrics
service, the React web interface, and the tests. For using the program, see
[USER_GUIDE.md](USER_GUIDE.md). For the project's overview and the list of modules, see
the README.

---

## 1. Principles

These rules apply to every change, whoever makes it. `CLAUDE.md` is the authoritative
copy, and `tools/check_rules.py` enforces most of them before each commit.

1. **English only.** Identifiers, comments, docstrings, commit messages, documentation,
   and everything drawn on screen (labels, messages, help text). The check flags accented
   letters in `.py`, `.md`, `.xml` and `.txt` files; it cannot see unaccented French, so
   review by eye too.
2. **Tests with every change.** New behaviour comes with unit tests in `tests/`, written
   in the same change. A bug fix starts with a test that fails without the fix. Line
   coverage of the testable code must stay at **80 % or more**. Never lower the threshold.
3. **At least 30 % comments.** At least 30 % of the non-blank lines of production Python
   are comments or docstrings. Write comments that explain *why*, the constraints and
   the non-obvious choices, not what the next line does. Every module, class and public
   function has a docstring.
4. **UML diagrams up to date.** `docs/uml/` is generated from the code, never edited by
   hand. Run `python tools/generate_uml.py` after changing classes or imports, and commit
   the result with the code.
5. **One colour and one size for each action button.** Every action button of the web
   interface uses the classes of `web/src/actions.css`: edit is yellow (`action action-edit`),
   remove is red (`action action-remove`), add is green (`action action-add`), cancel is
   yellow (`action-cancel`), apply is orange (`action-apply`). An icon-only action button is
   30 by 30 pixels. Do not write colours or sizes for an action button in another
   stylesheet, and do not copy the rule of another screen.

Further principles that the code follows:

- **Widgets never read the hardware.** They ask the metrics service through its API. Only the
  reader modules (`sensors_windows.py`, `sensors_linux.py`) touch the system.
- **Keep the hardware code thin.** Logic that can be tested goes into a module that is counted
  for coverage (for example `layout.py`, `hotkeys.py`, `diagnosis.py`), and the reader only
  gathers the raw values.
- **Tests never need the screen, the network or a GPU.** Fake them. The one exception is
  `tests/test_popup_functional.py`, which opens the real notice window; it is skipped unless
  `USB_DASHBOARD_GUI_TESTS=1` is set.
- **Pure logic in the web interface.** The document operations (adding a widget, moving a
  page, validating a layout) are pure functions in `web/src/*.js`, tested with vitest. The
  React components only draw them.
- **The configuration is validated on both sides.** The server checks every saved document
  (`web_settings.py`, `config.py`), and the web interface checks what it can before sending it.
  A check added on one side needs its counterpart on the other.

---

## 2. Setting up a development machine

You need:

- **Python 3** (the project is developed with Python 3.15). Packages from `requirements-dev.txt`:
  ```powershell
  pip install -r requirements-dev.txt
  ```
  This installs `requirements.txt` (pyserial, pillow, psutil, pycaw, tzdata; python-xlib on
  Linux) and `coverage`.
- **Node.js** (current LTS) and npm, only if you change the web interface.
- **Git**, with the project's hooks enabled once:
  ```powershell
  git config core.hooksPath .githooks
  ```
  The pre-commit hook regenerates the UML diagrams, stages them, and runs the rule checks.
  Never bypass it (`--no-verify`); fix the cause.

For the web interface:

```powershell
cd web
npm install
```

Versions are pinned in `web/package.json` (React 19, Vite, react-grid-layout 1.5.4, vitest).

---

## 3. The commands you will use

### Python

```powershell
python -m usb_dashboard.daemon --help          # every option, see USER_GUIDE.md
python -m usb_dashboard.api.metrics_api            # the REST API on port 9000
python -m unittest discover -s tests -t .      # the unit tests
python -m coverage run -m unittest discover -s tests -t .
python -m coverage report                      # the coverage figures
python tools/generate_uml.py                   # regenerate docs/uml/
python tools/check_rules.py                    # comments, language, UML, tests, coverage
```

`check_rules.py` runs the tests and the coverage itself, and fails when a rule is broken.
Run it before every commit (the hook does it for you).

To run one test module:

```powershell
python -m unittest tests.test_widgets -v
```

To check the real popup window on a Windows desktop:

```powershell
$env:USB_DASHBOARD_GUI_TESTS = "1"; python -m unittest tests.test_popup_functional -v
```

### Web interface

```powershell
cd web
npm run dev        # Vite's development server; the API must run on 127.0.0.1:9000
npm test           # vitest, the tests in web/tests/
npm run build      # writes usb_dashboard/api/web_ui/, which is committed
```

`npm run dev` proxies the API paths (`/settings`, `/metrics`, `/usb`, `/auth`, ...) to
`http://127.0.0.1:9000`, so start `python -m usb_dashboard.api.metrics_api` first.

**The build output is committed.** After a change to `web/src`, run `npm run build` and commit
`usb_dashboard/api/web_ui/` with it, so that the dashboard runs without Node.js.

---

## 4. Project layout

The README has the full list of modules. The main ones:

| Path | What it is |
|---|---|
| `usb_dashboard/daemon.py` | the program that drives the USB screen and the notices |
| `usb_dashboard/api/metrics.py` | the collector: samples the readers, keeps the history, reports problems |
| `usb_dashboard/api/metrics_api.py` | the REST API and the static interface |
| `usb_dashboard/catalog.py` | the kinds of widgets, their sizes and options (pure data) |
| `usb_dashboard/config.py` | reads and validates the configuration file |
| `usb_dashboard/api/web_settings.py` | validates the documents the web interface saves |
| `usb_dashboard/widgets/` | one module per kind of widget |
| `usb_dashboard/sensors*.py` | the hardware readers (Windows, Linux, and the dispatcher) |
| `usb_dashboard/utils/platform_support.py` | chooses the module of each system at start-up |
| `usb_dashboard/sensors/diagnosis.py` | the messages shown when a source gives no reading |
| `web/src/` | the React interface (`App.jsx`, `components/`, the pure logic in `*.js`) |
| `web/tests/` | the vitest tests of the interface |
| `tests/` | the unittest tests of the Python code, one `test_<module>.py` per module |
| `tools/` | `check_rules.py`, `generate_uml.py`, `usb_dashboard.ps1` |

---

## 5. Adding a kind of widget (USB screen)

A widget of the USB screen is an instance of a kind. Adding a kind takes four steps.

**Step 1: the drawing class.** Create `usb_dashboard/widgets/<name>.py` with a subclass of
`Widget` (from `widgets/base.py`). Give it a `type` attribute (the name written in the
configuration), a `size`, and the methods `update()` and `draw()`:

```python
"""Uptime: how long the computer has been running."""

from __future__ import annotations

from usb_dashboard.utils.drawing import card, get_font
from usb_dashboard.palette import TEXT

from .base import Widget


class Uptime(Widget):
    """The uptime of the computer, drawn in one card."""

    type = "uptime"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.label = str(options["label"]).strip()

    def update(self) -> None:
        # Read the figure from the metrics service, never from the hardware.
        ...

    def draw(self, draw) -> None:
        card(draw, (0, 0) + self.size, self.label)  # the frame every card shares: box, title
```

`Widget.__init__` receives the options as a dictionary, already checked against the catalogue.

**Step 2: register the class.** Add it to the tuple of `CLASSES` in
`usb_dashboard/widgets/__init__.py`.

**Step 3: describe it.** Add a `WidgetType` to `usb_dashboard/catalog.py`, with its size and
its `Option` entries. An option is `bool`, `text`, `timezone`, `choice` or `int`, and every
value is kept as a string in the file. The configuration checks the values against these
rules before anything is drawn or saved, and the editor builds its form from them.

**Step 4: test it.** Add cases to `tests/test_widgets.py` (the `BaseWidgetTest` helpers
give a fake drawing surface). Check the options it accepts and refuses, and what `draw()`
puts on the surface. Then run `python tools/check_rules.py`.

Add a line to the widgets table of the README and the user guide.

---

## 6. Adding a kind of display (web dashboard)

A display of the web dashboard is a different thing from a USB widget: it has a shape
(`metric`, `feed`, `weather`, `forecast`, `processor`, `graphics`, `memory`, `drive`,
`network`, `audio`, `processes`) and its own card component. To add a kind:

1. **The server.** Add the kind to `KIND_NAMES` in `usb_dashboard/api/web_settings.py`, and a branch
   in `_check_display` that checks its options and keeps only the valid ones. Test it in
   `tests/test_web_settings.py`.
2. **The interface data.** Add it to `KINDS` and `KIND_LABELS` in `web/src/displays.js`, and
   to the editable kinds in `web/src/displayFields.js` if it has options (`OTHER_EDITABLE`, or
   `FLAG_OPTIONS` for the on/off options).
3. **The card.** Draw it in a component under `web/src/components/` and add a branch in
   `renderDisplay` in `web/src/components/Dashboard.jsx`.
4. **The default size.** Add its size to `defaultSize` in `web/src/layouts.js`.
5. **The tests.** Pure functions get vitest cases in `web/tests/`; the server side gets
   unittest cases.

`npm run build` and commit `usb_dashboard/api/web_ui/` with the change.

---

## 7. Adding a hardware reading

A reading is a value the metrics service samples (a temperature, a frame rate, a figure of
a device). Each system has its own readers:

1. Write the reader in `usb_dashboard/sensors/windows.py` or `sensors_linux.py`. Keep it small:
   it gathers the raw value and returns `None` when the source is missing.
2. Give the collector the new source in `usb_dashboard/api/metrics.py` (the `Readers` fields and
   the figures function), and wire it through `platform_support.py` if the system needs a
   different module.
3. If the reading can be missing for a known reason (a program that is not running), add a
   message for it in `usb_dashboard/sensors/diagnosis.py`, so that the notice explains what to start.
4. Test the logic with fake outputs or fake values, in the module that is counted for coverage.
   Never call the hardware from a test.

---

## 8. The REST API

The API is served by `usb_dashboard/api/metrics_api.py` (or inside the daemon). All answers are JSON.
Errors are JSON too: `{"error": "..."}`.

**Access.** Without `--lan` the API listens on this computer only, and nothing else needs a
session. With `--lan`, the requests from the computer itself are trusted; every other request
needs a paired session (held in an HttpOnly cookie for 30 days), except `/health` and the
pairing endpoints. The sessions are listed and revoked from the computer only.

### Endpoints

| Method and path | Parameters | Answers |
|---|---|---|
| `GET /health` | | `{"status": "ok"}` |
| `GET /system` | | the facts that do not change: `cpu_name`, `cpu_threads`, `cpu_base_mhz`, `gpu_name`, `ram_speed` |
| `GET /metrics` | | the latest snapshot: `cpu`, `gpu`, `ram`, `network`, `disk_io`, `processes`. 503 before the first sample. |
| `GET /history` | `metric` (`cpu`, `gpu`, `ram`, `net_down`, `net_up`), `seconds` (1 to the maximum) | `{"metric", "seconds", "values"}`, oldest first. 400 for a bad value. |
| `GET /disk` | `drive`, for example `C:` | the percentage used, or `null` when the drive cannot be read |
| `GET /feeds` | `url` (`http` or `https`) | the title and headlines of a feed, kept five minutes. 502 when the source does not answer. |
| `GET /weather` | `city` | the current weather of a city, kept ten minutes. 404 for an unknown city. |
| `GET /forecast` | `city`, `kind` (`hourly` or `daily`) | the forecast of a city, kept ten minutes |
| `GET /usb/catalog` | | the kinds of USB widgets, with their sizes and options (the editor's data) |
| `GET /settings` | | the whole configuration document |
| `PUT /settings` | the document as JSON body (at most 1 MB) | the saved document. A refused document returns 400 with the reason. |
| `GET /auth/status` | | `{"local", "session"}`: whether the request is from the computer, and whether it has a session |
| `POST /auth/request` | `{"label"}` | `202`: a six-digit code is shown on the computer for two minutes. `429` when one is already waiting. |
| `POST /auth/pair` | `{"code"}` | `200` and the session cookie, or `401` for a wrong or expired code |
| `GET /auth/sessions` | | the paired devices. Computer only (403 otherwise). |
| `POST /auth/sessions/revoke` | `{"id"}` | `200`, or `404` for an unknown session. Computer only. |

Other methods on a path return `405`. An unknown path returns `404`.

### Examples

```powershell
curl http://127.0.0.1:9000/health
curl "http://127.0.0.1:9000/history?metric=cpu&seconds=600"
curl "http://127.0.0.1:9000/weather?city=Paris"
curl http://127.0.0.1:9000/settings
```

### Adding an endpoint

Add the path to `GET_PATHS` (or to `AUTH_PATHS` for pairing) in `metrics_api.py`, route it in
`_route`, and write the handler as a method that returns `(status, dict)`. Add the path to the
development proxy in `web/vite.config.js` if the interface calls it, and test the handler with
the fake sources the API tests already use.

---

## 9. Tests

- **Python**: unittest, one `tests/test_<module>.py` per module. Use fakes for the hardware,
  the network and the screen. `check_rules.py` requires at least 80 % line coverage of the
  counted code; the readers and the popup are excluded by `.coveragerc`, and their logic
  belongs in a counted module.
- **Web**: vitest, in `web/tests/`. Pure functions are tested directly. Components are tested
  by rendering them to static markup (see `web/tests/usbScreen.test.js`).

A bug fix starts with a test that fails without the fix. Confirm that it fails before you
change the code.

---

## 10. Commits and pull requests

- The pre-commit hook must pass. Do not bypass it.
- Commit the generated files with the code they come from: `docs/uml/` for Python changes,
  `usb_dashboard/api/web_ui/` for web changes.
- Write commit messages in English, describing the change and why.
- Keep the user guide and this guide up to date when you change what a user or a developer sees.
