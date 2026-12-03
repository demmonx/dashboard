"""Tests of the rule checks and of the UML generator in tools/."""

import ast
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
import check_rules  # noqa: E402
import generate_uml  # noqa: E402

SAMPLE = '''"""Module docstring."""

# A comment on its own line.
import os


class Base:
    """A base class."""

    kind = "base"

    def __init__(self):
        self.value = 1  # a trailing comment does not count
        self._hidden = 2

    def run(self, speed, power):
        """Run."""
        return os.getcwd()


class Child(Base):
    pass
'''


class CommentCountTest(unittest.TestCase):
    """Counting comment and code lines."""

    def test_counts_comment_lines_docstrings_and_code(self):
        """Comment lines and docstring lines count as comments; a trailing comment does not."""
        comments, code = check_rules.count_lines(SAMPLE)
        # Docstrings: 1 (module) + 1 (class) + 1 (method); comments: 1.
        self.assertEqual(comments, 4)
        self.assertEqual(code, 10)

    def test_blank_lines_are_ignored(self):
        """Blank lines are neither code nor comments."""
        self.assertEqual(check_rules.count_lines("\n\n\nx = 1\n\n"), (0, 1))

    def test_multi_line_docstring(self):
        """Every line of a docstring counts."""
        self.assertEqual(check_rules.count_lines('"""one\ntwo\nthree"""\nx = 1\n'), (3, 1))


class ProjectCheckTest(unittest.TestCase):
    """The rule checks, on a temporary project."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        # The checks print a summary line; keep the test output clean.
        patcher = mock.patch('sys.stdout', new_callable=io.StringIO)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.directory.cleanup()

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_comment_ratio_passes_when_commented_enough(self):
        """A project above the minimum ratio passes."""
        self.write("a.py", '"""Doc."""\n# one\n# two\nx = 1\n')
        self.assertEqual(check_rules.check_comments(self.root), [])

    def test_comment_ratio_fails_when_under_the_minimum(self):
        """A project below the minimum ratio fails."""
        self.write("a.py", "x = 1\ny = 2\nz = 3\n")
        self.assertEqual(len(check_rules.check_comments(self.root)), 1)

    def test_tests_are_not_counted_in_the_comment_ratio(self):
        """Uncommented tests do not make a well commented project fail."""
        self.write("a.py", '"""Doc."""\n# one\n# two\nx = 1\n')
        self.write("tests/test_a.py", "x = 1\ny = 2\nz = 3\nw = 4\n")
        self.assertEqual(check_rules.check_comments(self.root), [])

    def test_production_code_is_still_counted(self):
        """The ratio still applies outside the tests folder, tools included."""
        self.write("tools/t.py", "x = 1\ny = 2\nz = 3\n")
        # Well commented tests must not rescue badly commented production code.
        self.write("tests/test_a.py", '"""Doc."""\n# one\n# two\n# three\nx = 1\n')
        self.assertEqual(len(check_rules.check_comments(self.root)), 1)

    def test_a_project_with_only_tests_has_nothing_to_measure(self):
        """No production code: the ratio is vacuously met."""
        self.write("tests/test_a.py", "x = 1\n")
        self.assertEqual(check_rules.check_comments(self.root), [])

    def test_is_test_file_looks_at_every_level(self):
        """A file anywhere under a folder named tests is a test file."""
        self.assertTrue(check_rules.is_test_file(self.root / "tests" / "sub" / "x.py", self.root))
        self.assertFalse(check_rules.is_test_file(self.root / "pkg" / "x.py", self.root))

    def test_language_flags_accented_letters(self):
        """A line with an accented letter is reported with its position."""
        self.write("a.py", "# caf\u00e9\nx = 1\n")
        errors = check_rules.check_language(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("a.py:1", errors[0])

    def test_language_accepts_english_and_symbols(self):
        """Plain English and symbols such as dashes and degrees pass."""
        self.write("a.py", "# plain English — with a dash and a degree °\n")
        self.assertEqual(check_rules.check_language(self.root), [])

    def test_skipped_directories_are_ignored(self):
        """Generated folders such as docs are not checked."""
        self.write("docs/note.md", "caf\u00e9\n")
        self.assertEqual(check_rules.check_language(self.root), [])

    def test_android_build_output_is_ignored(self):
        """Gradle's build output and cache hold generated XML, not project text."""
        self.write("android/app/build/merged/values-fr/strings.xml", "<string>Oui \u00e0</string>\n")
        self.write("android/.gradle/cache.xml", "<x>\u00e9</x>\n")
        self.assertEqual(check_rules.check_language(self.root), [])

    def test_android_sources_are_still_checked(self):
        """The Android project's own XML resources are checked like any other."""
        self.write("android/app/src/main/res/values/strings.xml", "<string>caf\u00e9</string>\n")
        self.assertEqual(len(check_rules.check_language(self.root)), 1)

    def test_uml_check_needs_the_diagrams(self):
        """Missing diagrams fail the check; fresh ones pass; stale ones fail again."""
        self.write("a.py", SAMPLE)
        self.assertEqual(len(check_rules.check_uml(self.root)), 2)  # both missing
        for path, content in generate_uml.generate(self.root).items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self.assertEqual(check_rules.check_uml(self.root), [])
        self.write("a.py", SAMPLE + "\n\nclass New:\n    pass\n")  # the code moves on
        self.assertEqual(len(check_rules.check_uml(self.root)), 2 - 1)  # only classes change


class UmlTest(unittest.TestCase):
    """The UML generator, on a small temporary project."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "__init__.py").write_text("from .inner import Thing\n")
        (self.root / "pkg" / "inner.py").write_text(
            "import top\n\nclass Thing(top.Base):\n    size: int = 3\n\n"
            "    def go(self, a):\n        self.done = True\n")
        (self.root / "top.py").write_text(
            "from pkg import inner\n\nclass Base:\n    def __init__(self):\n"
            "        self.x = 1\n        self._y = 2\n\n    def _private(self):\n        pass\n")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_top.py").write_text("class Hidden:\n    pass\n")

    def tearDown(self):
        self.directory.cleanup()

    def test_source_files_exclude_tests(self):
        """The diagrams describe the application, not the tests."""
        names = [path.name for path in generate_uml.source_files(self.root)]
        self.assertEqual(names, ["__init__.py", "inner.py", "top.py"])

    def test_module_names(self):
        """A file's module name is its dotted path; a package is its folder."""
        self.assertEqual(generate_uml.module_name(self.root / "pkg" / "inner.py", self.root),
                         "pkg.inner")
        self.assertEqual(generate_uml.module_name(self.root / "pkg" / "__init__.py", self.root),
                         "pkg")

    def test_class_diagram_has_members_and_inheritance(self):
        """The class diagram lists attributes, methods and inheritance."""
        diagram = generate_uml.class_diagram(generate_uml.source_files(self.root), self.root)
        self.assertIn("class Base {", diagram)
        self.assertIn("+x", diagram)
        self.assertIn("-_y", diagram)  # private attribute
        self.assertIn("-_private()", diagram)  # private method
        self.assertIn("+size", diagram)  # annotated class attribute
        self.assertIn("+go(a)", diagram)
        self.assertNotIn("+done", diagram)  # only attributes set in __init__ are listed
        self.assertIn("Base <|-- Thing", diagram)
        self.assertNotIn("Hidden", diagram)

    def test_module_diagram_has_the_imports(self):
        """The module diagram has an arrow per import, relative ones included."""
        diagram = generate_uml.module_diagram(generate_uml.source_files(self.root), self.root)
        self.assertIn("pkg_inner[pkg.inner] --> top[top]", diagram)
        self.assertIn("top[top] --> pkg_inner[pkg.inner]", diagram)
        self.assertIn("pkg[pkg] --> pkg_inner[pkg.inner]", diagram)  # relative import

    def test_generate_is_deterministic(self):
        """Generating twice gives the same text, so that a diff means a real change."""
        self.assertEqual(generate_uml.generate(self.root), generate_uml.generate(self.root))




# The checks run other programs (the test runner, coverage). Those are replaced by
# fakes that return a chosen exit status: running them for real from inside a test
# would start the whole test suite again, for ever.


class CheckTestsStepTest(unittest.TestCase):
    """check_tests(): runs the unit tests under coverage, then checks the threshold."""

    def completed(self, *codes):
        """A fake subprocess.run that returns the given exit codes in turn."""
        return mock.patch.object(check_rules.subprocess, "run",
                                 side_effect=[mock.Mock(returncode=code) for code in codes])

    def test_passes_when_the_tests_pass_and_the_coverage_is_enough(self):
        """Both commands succeed: no error."""
        with self.completed(0, 0):
            self.assertEqual(check_rules.check_tests(), [])

    def test_fails_when_a_test_fails(self):
        """A failing test stops there: the coverage report is not even asked for."""
        with self.completed(1) as run:
            errors = check_rules.check_tests()
        self.assertEqual(len(errors), 1)
        self.assertEqual(run.call_count, 1)

    def test_fails_when_the_coverage_is_too_low(self):
        """Tests pass but the report command reports a low total."""
        with self.completed(0, 2):
            errors = check_rules.check_tests()
        self.assertIn(str(check_rules.MIN_COVERAGE), errors[0])


# main() is tested with fake checks, so what is verified is its own job: running the
# selected ones, printing every problem, cutting very long lists, and the exit status
# that the pre-commit hook relies on to block a commit.


class RulesMainTest(unittest.TestCase):
    """main(): run the chosen checks, print the problems and set the exit status."""

    def run_main(self, results, *names):
        """Run main() with fake checks that return the given lists of errors."""
        fakes = {name: (lambda errors=errors: errors) for name, errors in results.items()}
        output = io.StringIO()
        with mock.patch.dict(check_rules.CHECKS, fakes), \
                mock.patch.object(sys, "argv", ["check_rules", *names]), \
                mock.patch("sys.stdout", output):
            status = check_rules.main()
        return status, output.getvalue()

    def test_every_check_runs_by_default(self):
        """With no argument all four checks run, and all passing gives status 0."""
        status, output = self.run_main({name: [] for name in check_rules.CHECKS})
        self.assertEqual(status, 0)
        self.assertIn("rules: OK", output)

    def test_a_problem_gives_a_failing_status_and_is_printed(self):
        """Each problem is printed with the name of its check."""
        status, output = self.run_main({**{n: [] for n in check_rules.CHECKS},
                                        "language": ["bad word"]})
        self.assertEqual(status, 1)
        self.assertIn("[language] bad word", output)

    def test_only_the_named_checks_run(self):
        """Naming a check runs it alone."""
        calls = []
        fakes = {name: (lambda name=name: calls.append(name) or [])
                 for name in check_rules.CHECKS}
        with mock.patch.dict(check_rules.CHECKS, fakes), \
                mock.patch.object(sys, "argv", ["check_rules", "uml"]), \
                mock.patch("sys.stdout", io.StringIO()):
            check_rules.main()
        self.assertEqual(calls, ["uml"])

    def test_a_long_list_of_problems_is_cut(self):
        """Only the first 40 problems are shown, with a count of the others."""
        status, output = self.run_main({**{n: [] for n in check_rules.CHECKS},
                                        "language": [f"line {i}" for i in range(45)]})
        self.assertIn("and 5 more", output)
        self.assertNotIn("line 44", output)


class UmlCommandTest(unittest.TestCase):
    """The command line of the UML generator."""

    def setUp(self):
        """A temporary project root, and no output on the console."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.diagram = self.root / "docs" / "uml" / "classes.mmd"
        for patcher in (mock.patch.object(generate_uml, "ROOT", self.root),
                        mock.patch.object(generate_uml, "generate",
                                          return_value={self.diagram: "classDiagram\n"}),
                        mock.patch("sys.stdout", io.StringIO())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, *arguments):
        """Run main() with the given arguments; return its exit status."""
        with mock.patch.object(sys, "argv", ["generate_uml", *arguments]):
            return generate_uml.main()

    def test_writes_the_diagrams(self):
        """Without --check the files are written (and their folder created)."""
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.diagram.read_text(encoding="utf-8"), "classDiagram\n")

    def test_check_fails_for_missing_diagrams_and_writes_nothing(self):
        """--check only reports: it fails if a diagram is missing and creates nothing."""
        with mock.patch.object(generate_uml, "stale_diagrams", return_value=[self.diagram]):
            self.assertEqual(self.run_main("--check"), 1)
        self.assertFalse(self.diagram.exists())

    def test_check_passes_when_everything_is_up_to_date(self):
        """--check succeeds once the diagrams match the code."""
        self.run_main()
        with mock.patch.object(generate_uml, "stale_diagrams", return_value=[]):
            self.assertEqual(self.run_main("--check"), 0)

    def test_stale_diagrams_compares_content(self):
        """A diagram that differs from the generated text is out of date."""
        self.diagram.parent.mkdir(parents=True)
        self.diagram.write_text("old", encoding="utf-8")
        self.assertEqual(generate_uml.stale_diagrams(self.root), [self.diagram])

    def test_unparsable_base_classes_are_shown_as_written(self):
        """A base class that is not a plain name (a call, a subscript) is printed as source."""
        self.assertEqual(generate_uml._base_name(ast.parse("Generic[int]").body[0].value),
                         "Generic[int]")

    def test_nested_attribute_bases_use_the_last_name(self):
        """module.Base is drawn as Base."""
        self.assertEqual(generate_uml._base_name(ast.parse("pkg.mod.Base").body[0].value), "Base")


if __name__ == "__main__":
    unittest.main()
