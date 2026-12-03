# Project rules

These rules apply to every change, whoever makes it (a person or Claude). They
are checked by `python tools/check_rules.py`, which runs automatically before
each commit (see "Before a commit").

## 1. English only

Everything is written in English: identifiers, comments, docstrings, commit
messages, documentation, **and the user interface** (what is drawn on the
screen, the editor's labels and messages, command-line help, error messages).

- The check flags accented letters (which English does not use) in `.py`, `.md`,
  `.xml` and `.txt` files. It cannot see unaccented French, so review by eye too.
- The conversation with the user may be in another language; the project is not.

## 2. Enough unit tests

- New behaviour comes with unit tests in `tests/` (standard `unittest`, one
  `test_<module>.py` per module), written in the same change as the code.
- A bug fix starts with a test that fails without the fix.
- Line coverage of the testable code must stay **at least 80 %**
  (`python -m coverage run -m unittest discover -s tests -t .`, then
  `python -m coverage report`). Never lower the threshold to make a change pass.
- Not counted (see `.coveragerc`): the tests themselves and the Windows hardware readers
  (`dashboard/sensors/dispatcher.py`, `dashboard/usb/hotkey_listener.py`) and the
  desktop notice window (`dashboard/usb/popup.py`). Keep their
  logic thin and move anything testable into a module that is counted (as
  `dashboard/utils/layout.py` does for the editor's geometry, and
  `dashboard/utils/hotkeys.py` for the shortcut parser).
- Tests must not need the screen, the network or a GPU: fake them. The one
  exception is `tests/test_popup_functional.py`, which opens the real notice
  window; it is skipped unless `USB_DASHBOARD_GUI_TESTS=1` is set, so the normal
  run and the pre-commit hook never open a window.

## 3. At least 30 % comments

At least 30 % of the non-blank lines of production Python must be comments or
docstrings (comment-only lines and docstring lines count; a trailing comment on a
line of code does not). Production code is everything except `tests/`: the tests
are not counted, so they need no comments beyond what helps the reader.

- Write comments that explain **why**, constraints and non-obvious choices, not
  what the next line obviously does. Padding to hit the ratio is not the goal.
- Every module, class and public function has a docstring.
- The ratio is measured on the whole of the production code; a file below 30 % is
  fine as long as it stays above, but new code should not drag it down.

## 4. UML diagrams up to date before each commit

The diagrams in `docs/uml/` are generated from the code, never edited by hand:

- `classes.mmd`: classes, attributes, methods, inheritance;
- `modules.mmd`: which module imports which.

Run `python tools/generate_uml.py` after changing classes, signatures or imports
and commit the result with the code. The pre-commit hook does it automatically
and `python tools/check_rules.py uml` fails if a diagram is out of date.

## 5. Buttons: one colour and one size for each action

Every action button of the web interface uses the classes of `web/src/styles/actions.css`. Do not
write colours or sizes for an action button in another stylesheet, and do not copy the rule of
another screen.

- **Edit**: `action action-edit` (yellow, a tint of the warning colour).
- **Remove or delete**: `action action-remove` (red, a tint of the error colour).
- **Add**: `action action-add` (green, a tint of the success colour, like edit and remove).
- **Size**: an icon-only action button is 30 by 30 pixels (the size of the edit button). The
  class sets it; do not override it.
- **Cancel** (every dialog and popup): `action-cancel` (yellow, the same as edit).
- **Apply** (a text button that sends a change to the device): `action-apply` (orange, a tint of
  the accent colour). The confirm button of an add popup (Add) uses the same class.
- **Save of an edit popup or panel** (the pencil's dialogs: a widget's options, a page's name, a
  display's options): `action-apply`, the same look as Apply, labelled Save.
- **Other text buttons** (Confirm, Arrange automatically, Use defaults, Apply) keep the
  classes of their screen: `primary`, `ghost`, or the tinted text buttons of `usbScreen.css`.

When a new action button is added, it gets these classes from the start. Do not make a
separate pass to harmonise the buttons afterwards.

## Before a commit

1. `python tools/generate_uml.py` (regenerates `docs/uml/`).
2. `python tools/check_rules.py` (comments, language, UML, tests and coverage
   must all pass).
3. One-time setup of the hook that does both for you:
   `git config core.hooksPath .githooks`, and `pip install -r requirements-dev.txt`.

Do not bypass the hook (`--no-verify`) and do not weaken a check; fix the cause.

## Project layout

Python: the package `dashboard/` has four parts, and a new module goes in the part it belongs
to. No Python file lives at the root of the repository.

- `dashboard/usb/`: the USB screen part only. The daemon (`daemon.py`, run with
  `python -m dashboard.usb.daemon`), the screen, the widgets (`widgets/`), the pages, the palette,
  the configuration, the notices, and the start-up command of the USB screen (`autostart.py`).
- `dashboard/api/`: the web API (`python -m dashboard.api.metrics_api`), its client, the
  pairing, the internet data, the checks of the settings, and the built interface (`web_ui/`).
- `dashboard/sensors/`: the hardware. The dispatcher and the Windows and Linux readers, the
  readings of the monitoring programs, and the diagnosis of a missing source.
- `dashboard/utils/`: the shared helpers that depend on nothing else in the project (the log
  file, the keyboard shortcut parser, the choice of the system's backend), and the start-up of the
  two services: `service.py` names them, `autostart.py` and `autostart_linux.py` register them.

Dependencies go one way: `utils/` imports nothing from the project; `sensors/` imports `utils/`;
`api/` and `usb/` import the others. One known exception: `sensors/dispatcher.py` imports
`api/metrics.py` for the `Readers` structure it fills. Do not add another.

Imports are absolute (`from dashboard.utils.hotkeys import parse`).

Tests: `tests/` mirrors the packages, in `tests/usb/`, `tests/api/`, `tests/sensors/`,
`tests/utils/` and `tests/tools/`. The tests of a module `x.py` are in `test_x.py`, in its group.

Web: `web/src/` has the entry points `main.jsx` and `App.jsx`, and four folders:
`components/` by screen (`common/` for the shared pieces, `dashboard/`, `usb/`, `settings/`),
`lib/` for the logic without React (pure functions, no DOM), `hooks/` for the React hooks, and
`styles/` for the CSS. The tests are in `web/tests/lib/` (for `lib/`) and `web/tests/components/`
(for the components). The build goes to `dashboard/api/web_ui/`.

Android: `android/` is a separate Gradle project in Kotlin (not Python): the WebView client of
the API, with its unit tests under `android/app/src/test/` (JUnit, `gradlew :app:testDebugUnitTest`).
Its build output (`android/app/build/`) is ignored by git but not by `tools/check_rules.py`, which
reads it and reports French-looking XML there: delete `android/app/build/` and `android/build/`
before a commit.

Configuration: `config.json` at the root (the local copy, `config.local.json`, is not committed).
See `README.md`.
