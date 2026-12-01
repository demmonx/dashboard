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
- Not counted (see `.coveragerc`): the tests themselves, the graphical editor
  (`usb_dashboard/editor/`) and the Windows hardware readers
  (`usb_dashboard/sensors.py`, `usb_dashboard/hotkey_listener.py`) and the
  desktop notice window (`usb_dashboard/popup.py`). Keep their
  logic thin and move anything testable into a module that is counted (as
  `usb_dashboard/layout.py` does for the editor's geometry, and
  `usb_dashboard/hotkeys.py` for the shortcut parser).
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
`python -m usb_dashboard.editor`), with `tests/` and `tools/` beside it and the
configuration in `config.xml`. Imports are absolute (`from usb_dashboard.layout
import Box`). `widgets/` draws each kind of widget, `catalog.py` describes the
kinds, `config.py` reads and writes `config.xml`, `layout.py` does the geometry,
`editor/` is the graphical editor, `usb_screen.py` talks to the screen,
`pages.py`, `hotkeys.py` and `hotkey_listener.py` handle pages and their keyboard
shortcuts. See `README.md`.