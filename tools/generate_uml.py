"""Generate the UML diagrams of the project from its source code.

    python tools/generate_uml.py            # rewrite docs/uml/*.mmd
    python tools/generate_uml.py --check    # exit 1 if the diagrams are out of date

Two Mermaid diagrams are produced (they render on GitHub and in most IDEs):

- docs/uml/classes.mmd: a class diagram (attributes, methods, inheritance);
- docs/uml/modules.mmd: the dependencies between the project's modules.

They are derived from the code with the ast module, so they can never drift
from it as long as they are regenerated before each commit (the pre-commit
hook in .githooks does it).
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "docs" / "uml"

# Directories that are not part of the application: no diagram for them.
EXCLUDED_DIRS = {"tests", "tools", "docs", ".git", ".idea", "__pycache__", ".claude"}


# Both diagrams are text files in Mermaid syntax, written with a fixed order and
# fixed line endings, so that regenerating them without a change in the code gives
# byte-identical files and version control shows only real differences.


def source_files(root: Path = ROOT) -> list[Path]:
    """The Python files of the application, in a stable order."""
    return sorted(
        path for path in root.rglob("*.py")
        if not EXCLUDED_DIRS.intersection(path.relative_to(root).parts)
    )


def module_name(path: Path, root: Path = ROOT) -> str:
    """Dotted module name of a file, e.g. widgets/clock.py -> widgets.clock."""
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) or "__init__"


# --- Class diagram ----------------------------------------------------------


def _base_name(node: ast.expr) -> str:
    """Name of a base class expression (the last part of a dotted name)."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ast.unparse(node)


# UML marks members "+" (public) or "-" (private); Python has no access control,
# so the usual convention applies: a leading underscore means private.
def _visibility(name: str) -> str:
    return "-" if name.startswith("_") else "+"


def _self_attributes(function: ast.FunctionDef) -> set[str]:
    """Names assigned as self.<name> in a method."""
    names = set()
    for node in ast.walk(function):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        for target in targets:
            if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                    and target.value.id == "self"):
                names.add(target.attr)
    return names


# What counts as an attribute: class-level assignments (including annotated ones,
# which is how dataclass fields are declared) and the `self.x = ...` assignments of
# __init__. Attributes created in other methods are left out on purpose: showing
# them would make the diagram depend on the order of the code in the methods.
def describe_class(node: ast.ClassDef) -> tuple[list[str], list[str]]:
    """The attributes and the methods of a class, as Mermaid member lines."""
    attributes: dict[str, None] = {}
    methods: dict[str, str] = {}
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            attributes[item.target.id] = None  # dataclass field or annotated attribute
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    attributes[target.id] = None
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if item.name == "__init__":
                for name in sorted(_self_attributes(item)):
                    attributes[name] = None
            elif not (item.name.startswith("__") and item.name.endswith("__")):
                params = ", ".join(arg.arg for arg in item.args.args if arg.arg != "self")
                methods[item.name] = f"{_visibility(item.name)}{item.name}({params})"
    return ([f"{_visibility(name)}{name}" for name in attributes], list(methods.values()))


def class_diagram(files: list[Path], root: Path = ROOT) -> str:
    """The Mermaid class diagram of the given files."""
    # Mermaid wants all the classes first, then the relationships between them.
    lines = ["classDiagram"]
    inheritance = []
    classes: dict[str, list[str]] = {}
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                attributes, methods = describe_class(node)
                classes[node.name] = attributes + methods
                for base in node.bases:
                    inheritance.append((_base_name(base), node.name))
    known = set(classes)
    for name in sorted(classes):
        lines.append(f"    class {name} {{")
        lines.extend(f"        {member}" for member in classes[name])
        lines.append("    }")
    # Only draw inheritance between the project's own classes.
    for base, child in sorted(inheritance):
        if base in known:
            lines.append(f"    {base} <|-- {child}")
    return "\n".join(lines) + "\n"


# --- Module dependencies ------------------------------------------------------


def imported_modules(path: Path, modules: set[str], root: Path = ROOT) -> set[str]:
    """The project's modules imported by a file."""
    # Relative imports (`from .base import X`) are resolved against the package of
    # the importing file, so that they become full module names like the others.
    own = module_name(path, root)
    package = own if path.name == "__init__.py" else own.rpartition(".")[0]
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            candidates = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:  # relative import: resolve it against the package
                prefix = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                base = f"{prefix}.{base}".strip(".")
            # "from pkg import mod" depends on pkg.mod, not on pkg itself; only
            # "from module import name" depends on the module.
            candidates = [f"{base}.{alias.name}" if f"{base}.{alias.name}" in modules else base
                          for alias in node.names]
        for candidate in candidates:
            if candidate in modules and candidate != own:
                found.add(candidate)
    return found


def module_diagram(files: list[Path], root: Path = ROOT) -> str:
    """The Mermaid dependency diagram: an arrow from a module to what it imports."""
    modules = {module_name(path, root) for path in files}
    lines = ["flowchart LR"]
    edges = []
    # One arrow per (importing module, imported module) pair; both ends are named
    # `id[label]` so that dots in module names do not break Mermaid's syntax.
    for path in files:
        source = module_name(path, root)
        for target in sorted(imported_modules(path, modules, root)):
            edges.append(f"    {source.replace('.', '_')}[{source}] --> "
                         f"{target.replace('.', '_')}[{target}]")
    return "\n".join(lines + edges) + "\n"


# --- Command line -------------------------------------------------------------


def generate(root: Path = ROOT) -> dict[Path, str]:
    """The expected content of each diagram file."""
    files = source_files(root)
    return {
        root / "docs" / "uml" / "classes.mmd": class_diagram(files, root),
        root / "docs" / "uml" / "modules.mmd": module_diagram(files, root),
    }


def stale_diagrams(root: Path = ROOT) -> list[Path]:
    """The diagram files that are missing or differ from what the code gives."""
    return [path for path, content in generate(root).items()
            if not path.exists() or path.read_text(encoding="utf-8") != content]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="do not write anything; fail if the diagrams are out of date")
    args = parser.parse_args()
    if args.check:
        stale = stale_diagrams()
        for path in stale:
            print(f"out of date: {path.relative_to(ROOT)}  (run: python tools/generate_uml.py)")
        return 1 if stale else 0
    for path, content in generate().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"written: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
