"""Checks that every function's docstring has the sections the standards require.

The rule is docs/engineering-standards.md §5. Every function and method uses one form, in the
packages and in tools/. A docstring has a one-line summary. It has ``Args:`` when the function
has parameters, and lists every one. It has ``Returns:`` or ``Yields:`` when the function
returns a value. It has ``Raises:`` with every exception the body raises on purpose.

The linter checks that a docstring exists and is well formed. This tool checks that no section
is missing.

Usage, from the project root:
    python3 -I tools/check_docstrings.py            # the default roots: packages/ and tools/
    python3 -I tools/check_docstrings.py FILE...    # named files or directories

Tests are exempt. Their names say the behaviour. ``tests/test_docstrings.py`` runs this tool,
so ``uv run pytest`` fails on a lazy docstring.

Exit status: 0 when every function conforms, 1 otherwise.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROOTS = (ROOT / "packages", ROOT / "tools")

#: The Google-style section headings this tool understands, as they appear on their own line.
SECTION_HEADINGS = (
    "Args",
    "Returns",
    "Yields",
    "Raises",
    "Attributes",
    "Example",
    "Examples",
    "Note",
)

#: Parameters that need no entry in ``Args:``.
IMPLICIT_PARAMETERS = {"self", "cls"}


def main(argv: list[str]) -> int:
    """Audit the files or directories named on the command line, or the default roots.

    Args:
        argv: paths to check. Empty means ``packages/`` and ``tools/``.

    Returns:
        The exit status: 0 when every function conforms, 1 otherwise.
    """
    roots = [Path(arg) for arg in argv] or list(DEFAULT_ROOTS)
    findings: list[str] = []
    for path in python_files(roots):
        findings.extend(audit_file(path))
    for line in findings:
        print(line)
    print(f"{len(findings)} docstring finding(s)")
    return 1 if findings else 0


def python_files(roots: list[Path]) -> list[Path]:
    """List the Python files under the given paths.

    Args:
        roots: files, or directories to walk.

    Returns:
        The ``.py`` files, sorted, each once.
    """
    files: set[Path] = set()
    for root in roots:
        if root.is_file():
            files.add(root)
        else:
            files.update(root.rglob("*.py"))
    return sorted(files)


def audit_file(path: Path) -> list[str]:
    """Audit every function and method in one file.

    Args:
        path: the Python file.

    Returns:
        One line per finding: ``path:line: function: what is missing``.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    findings: list[str] = []
    for node in top_level_functions(tree):
        for problem in audit_function(node):
            findings.append(f"{relative(path)}:{node.lineno}: {node.name}: {problem}")
    return findings


def top_level_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Collect the functions and methods of a module, leaving out functions nested in functions.

    Args:
        tree: the parsed module.

    Returns:
        Module-level functions and the methods of module-level classes, in file order.
    """
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found.append(node)
        elif isinstance(node, ast.ClassDef):
            found.extend(
                child
                for child in node.body
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
            )
    return found


def audit_function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Compare one function's docstring with its signature and body.

    Args:
        node: the function.

    Returns:
        What is missing, one problem per item. Empty when the docstring conforms.
    """
    doc = ast.get_docstring(node, clean=True)
    if doc is None:
        return ["no docstring"]
    problems: list[str] = []
    sections = docstring_sections(doc)
    summary = doc.split("\n", 1)[0].strip()
    if not summary or (len(doc.split("\n")) > 1 and doc.split("\n")[1].strip()):
        problems.append("the summary is not one line followed by a blank line")

    parameters = parameter_names(node)
    if parameters:
        if "Args" not in sections:
            problems.append(f"no Args section for parameters {', '.join(parameters)}")
        else:
            missing = [
                name for name in parameters if name not in documented_names(sections["Args"])
            ]
            if missing:
                problems.append(f"Args does not list {', '.join(missing)}")
    elif "Args" in sections:
        problems.append("an Args section, but no parameters")

    if returns_value(node) and not ({"Returns", "Yields"} & set(sections)):
        problems.append("returns a value but has no Returns section")
    if not returns_value(node) and "Returns" in sections:
        problems.append("a Returns section, but the function returns nothing")

    raised = explicit_raises(node)
    if raised:
        if "Raises" not in sections:
            problems.append(f"raises {', '.join(sorted(raised))} but has no Raises section")
        else:
            missing = sorted(raised - documented_names(sections["Raises"]))
            if missing:
                problems.append(f"Raises does not list {', '.join(missing)}")
    return problems


def docstring_sections(doc: str) -> dict[str, str]:
    """Split a Google-style docstring into its sections.

    Args:
        doc: the docstring, as ``ast.get_docstring`` cleans it.

    Returns:
        Section heading → the section's text, for the headings in ``SECTION_HEADINGS``.
    """
    sections: dict[str, str] = {}
    current: str | None = None
    for line in doc.split("\n"):
        heading = line.strip().rstrip(":")
        if line.strip().endswith(":") and heading in SECTION_HEADINGS and not line.startswith(" "):
            current = heading
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
    return sections


def documented_names(section: str) -> set[str]:
    """Read the names an ``Args:`` or ``Raises:`` section documents.

    Args:
        section: the section's text.

    Returns:
        The names at the start of its entries: ``name:`` or ``name (type):``, with any
        ``*`` or ``**`` prefix removed.
    """
    names: set[str] = set()
    for line in section.split("\n"):
        match = re.match(r"^\s{0,4}\*{0,2}([A-Za-z_][\w.]*)(?: \([^)]*\))?:", line)
        if match:
            names.add(match.group(1))
    return names


def parameter_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """List the parameters a docstring must document.

    Args:
        node: the function.

    Returns:
        Every parameter name in signature order, ``self`` and ``cls`` left out.
    """
    args = node.args
    names = [a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]]
    if args.vararg:
        names.append(args.vararg.arg)
    if args.kwarg:
        names.append(args.kwarg.arg)
    return [name for name in names if name not in IMPLICIT_PARAMETERS]


def returns_value(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Tell whether a function returns or yields a value.

    Args:
        node: the function.

    Returns:
        True when the return annotation is present and is not ``None``. Without an annotation,
        true when the body has a ``return`` with a value or a ``yield``.
    """
    if node.returns is not None:
        return not (isinstance(node.returns, ast.Constant) and node.returns.value is None)
    for child in body_nodes(node):
        if isinstance(child, ast.Return) and child.value is not None:
            return True
        if isinstance(child, ast.Yield | ast.YieldFrom):
            return True
    return False


def explicit_raises(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Collect the exception classes that a function raises on purpose.

    A bare ``raise`` re-raises the current exception and does not count. A raise inside a nested
    function belongs to that function and does not count either.

    Args:
        node: the function.

    Returns:
        The class names, for example ``ValueError`` or ``StoreLockedError``.
    """
    raised: set[str] = set()
    for child in body_nodes(node):
        if isinstance(child, ast.Raise) and child.exc is not None:
            target = child.exc.func if isinstance(child.exc, ast.Call) else child.exc
            if isinstance(target, ast.Name):
                raised.add(target.id)
            elif isinstance(target, ast.Attribute):
                raised.add(target.attr)
    return raised


def body_nodes(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Walk a function's body without descending into nested functions, classes or lambdas.

    Args:
        node: the function.

    Returns:
        Every node of the body, in walk order.
    """
    found: list[ast.AST] = []
    pending: list[ast.AST] = list(node.body)
    while pending:
        current = pending.pop()
        found.append(current)
        if isinstance(current, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Lambda):
            continue
        pending.extend(ast.iter_child_nodes(current))
    return found


def relative(path: Path) -> str:
    """Show a path relative to the project root when it is under it.

    Args:
        path: the file.

    Returns:
        The relative path, or the path as given.
    """
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
