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
  (`usb_dashboard/sensors/dispatcher.py`, `usb_dashboard/hotkey_listener.py`) and the
  desktop notice window (`usb_dashboard/popup.py`). Keep their
  logic thin and move anything testable into a module that is counted (as
  `usb_dashboard/utils/layout.py` does for the editor's geometry, and
  `usb_dashboard/utils/hotkeys.py` for the shortcut parser).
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

Every action button of the web interface uses the classes of `web/src/actions.css`. Do not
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

## Project layout (short)

No Python file lives at the root: the application is the `usb_dashboard/`
package (run with `python -m usb_dashboard.daemon` and
`python -m usb_dashboard.api.metrics_api`), with `tests/` and `tools/` beside it and the
configuration in `config.json`. Imports are absolute (`from usb_dashboard.utils.layout
import Box`). `widgets/` draws each kind of widget, `catalog.py` describes the
kinds, `config.py` reads and writes `config.json`, `layout.py` does the geometry,
the browser editor lives in `web/` (its USB screen view), `usb_screen.py` talks to the screen,
`pages.py`, `hotkeys.py` and `hotkey_listener.py` handle pages and their keyboard
shortcuts. See `README.md`.