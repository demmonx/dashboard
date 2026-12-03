"""Check the project's rules (see CLAUDE.md): run before every commit.

    python tools/check_rules.py             # every check
    python tools/check_rules.py comments    # only some checks:
                                            # comments, language, uml, tests

- comments: at least 30 % of the lines of production code (everything but the
  tests) are comments or docstrings;
- language: no French in the code, the comments, the interface or the docs
  (looks for accented letters, which French has and English does not);
- uml:      the UML diagrams in docs/uml are up to date with the code;
- tests:    the unit tests pass and cover at least 80 % of the testable code.

The exit status is 0 when every selected check passes.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_uml  # noqa: E402  (sibling script, found through the line above)

MIN_COMMENT_RATIO = 0.30
MIN_COVERAGE = 80

# Not checked: generated files, tooling folders, the IDE's files.
# node_modules holds third-party packages (their licences and examples are not our text),
# and web_ui is the interface's build output, generated from the sources in web/src.
# build and .gradle are the Android project's Gradle output and cache (android/): git ignores
# them, but they hold generated XML with other languages' resource names.
SKIPPED_DIRS = {".git", ".idea", "__pycache__", ".claude", "docs", ".venv", "venv",
                "node_modules", "web_ui", "build", ".gradle"}

# Letters that French uses and English does not, as escapes so that this file does
# not trigger its own check: the accented vowels, c cedilla, the oe ligature.
FRENCH_LETTERS = re.compile(
    r"[\u00e0\u00e2\u00e7\u00e9\u00e8\u00ea\u00eb\u00ee\u00ef\u00f4\u00fb\u00f9\u00fc\u00ff"
    r"\u0153\u00c0\u00c2\u00c7\u00c9\u00c8\u00ca\u00cb\u00ce\u00cf\u00d4\u00db\u00d9\u00dc\u0152]")

def project_files(suffixes: tuple[str, ...], root: Path = ROOT) -> list[Path]:
    """The project's files with one of the suffixes, in a stable order."""
    return sorted(
        path for path in root.rglob("*")
        if path.is_file() and path.suffix in suffixes
        and not SKIPPED_DIRS.intersection(path.relative_to(root).parts)
    )


# --- Comments ---------------------------------------------------------------


# The comment measure is deliberately simple and hard to game: it counts physical
# lines, not words, and it ignores blank lines. A docstring is a comment because it
# documents the code; a trailing comment is not, because it is usually too short to
# explain anything that the line itself does not already say.
def count_lines(source: str) -> tuple[int, int]:
    """Return (comment lines, code lines) of a Python source.

    Blank lines are ignored. A comment line is a line with only a comment, or a
    line of a docstring; every other non-blank line is a line of code.
    """
    # First find the docstrings with the ast module: a string is only a docstring
    # when it is the first statement of a module, class or function, which tokens
    # alone cannot tell.
    docstring_lines: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstring_lines.update(range(first.lineno, first.end_lineno + 1))
    # Then the comment-only lines, with the tokenizer: it knows that a "#" inside a
    # string is not a comment.
    comment_only: set[int] = set()
    lines = source.splitlines()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and not lines[token.start[0] - 1][:token.start[1]].strip():
            comment_only.add(token.start[0])
    comments = code = 0
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        if number in docstring_lines or number in comment_only:
            comments += 1
        else:
            code += 1
    return comments, code


def is_test_file(path: Path, root: Path = ROOT) -> bool:
    """Is this file in the tests folder (at any depth)?"""
    return "tests" in path.relative_to(root).parts


def check_comments(root: Path = ROOT) -> list[str]:
    """Errors if comments are under MIN_COMMENT_RATIO of the lines of production code.

    The tests are left out: a test says what it checks in its name and its few
    lines, so holding it to the same ratio only invites padding, which is exactly
    what the rule says it is not for.
    """
    total_comments = total_code = 0
    per_file = []
    for path in project_files((".py",), root):
        if is_test_file(path, root):
            continue
        comments, code = count_lines(path.read_text(encoding="utf-8-sig"))
        total_comments += comments
        total_code += code
        if comments + code:
            per_file.append((comments / (comments + code), path.relative_to(root)))
    total = total_comments + total_code
    ratio = total_comments / total if total else 1.0
    print(f"comments: {ratio:.1%} of {total} lines of production code "
          f"(minimum {MIN_COMMENT_RATIO:.0%})")
    if ratio >= MIN_COMMENT_RATIO:
        return []
    worst = ", ".join(f"{name} {value:.0%}" for value, name in sorted(per_file)[:5])
    return [f"only {ratio:.1%} of the lines are comments; least commented: {worst}"]


# --- Language ---------------------------------------------------------------


# This only detects French through its accented letters, so it cannot see French
# written without accents ("Heure", "Disque"): the rule still applies to those, and
# they have to be caught in review. It is a safety net, not a proof.
def check_language(root: Path = ROOT) -> list[str]:
    """Errors for each line that contains French letters."""
    errors = []
    # The interface's sources (JavaScript, JSX, CSS, HTML) are checked too.
    for path in project_files((".py", ".md", ".xml", ".txt", ".js", ".jsx", ".css", ".html"), root):
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if FRENCH_LETTERS.search(line):
                errors.append(f"{path.relative_to(root)}:{number}: not English: {line.strip()[:70]}")
    print(f"language: {len(errors)} line(s) with French letters")
    return errors


# --- UML --------------------------------------------------------------------


def check_uml(root: Path = ROOT) -> list[str]:
    """Errors for each diagram that is missing or out of date."""
    stale = generate_uml.stale_diagrams(root)
    print(f"uml: {len(stale)} diagram(s) out of date")
    return [f"{path.relative_to(root)} is out of date: run python tools/generate_uml.py"
            for path in stale]


# --- Tests ------------------------------------------------------------------


def check_tests(root: Path = ROOT) -> list[str]:
    """Errors if the unit tests fail or cover less than MIN_COVERAGE %."""
    # Run the tests under coverage in a child process: coverage must see the whole
    # run from the start, and a failing test must not take this script down.
    run = subprocess.run([sys.executable, "-m", "coverage", "run", "-m", "unittest", "discover",
                          "-s", "tests", "-t", "."], cwd=root)
    if run.returncode:
        return ["unit tests failed (or coverage is not installed: pip install -r "
                "requirements-dev.txt)"]
    report = subprocess.run([sys.executable, "-m", "coverage", "report",
                             f"--fail-under={MIN_COVERAGE}"], cwd=root)
    return [] if report.returncode == 0 else [f"coverage is under {MIN_COVERAGE} %"]


CHECKS = {"comments": check_comments, "language": check_language,
          "uml": check_uml, "tests": check_tests}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checks", nargs="*", choices=list(CHECKS),
                        help="checks to run (all by default)")
    args = parser.parse_args()
    # Run every selected check even if an earlier one failed: seeing all the
    # problems at once is more useful than fixing them one run at a time.
    failures = []
    for name in args.checks or list(CHECKS):
        for error in CHECKS[name]():
            failures.append(f"[{name}] {error}")
    for failure in failures[:40]:
        print(failure)
    if len(failures) > 40:
        print(f"... and {len(failures) - 40} more")
    print("rules: OK" if not failures else f"rules: {len(failures)} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
