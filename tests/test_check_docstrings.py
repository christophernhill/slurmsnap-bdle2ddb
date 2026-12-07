"""The docstring audit catches each kind of omission the standards forbid, and nothing else."""

from __future__ import annotations

import ast
import importlib.util
import textwrap
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "check_docstrings", Path(__file__).resolve().parents[1] / "tools" / "check_docstrings.py"
)
assert SPEC is not None and SPEC.loader is not None
check_docstrings = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_docstrings)


def problems(source: str) -> list[str]:
    tree = ast.parse(textwrap.dedent(source))
    (node,) = check_docstrings.top_level_functions(tree)
    return check_docstrings.audit_function(node)


def test_a_conforming_docstring_has_no_problems():
    assert (
        problems('''
        def f(a: int, *, b: str = "") -> int:
            """Add.

            Args:
                a: one.
                b: two.

            Returns:
                The sum.

            Raises:
                ValueError: when b is odd.
            """
            if b:
                raise ValueError("odd")
            return a
    ''')
        == []
    )


def test_a_missing_docstring_is_one_problem():
    assert problems("def f(a):\n    return a\n") == ["no docstring"]


def test_parameters_without_an_args_section_are_reported_and_a_partial_list_too():
    assert problems('''
        def f(a, b) -> None:
            """Do it."""
    ''') == ["no Args section for parameters a, b"]
    assert problems('''
        def f(a, b) -> None:
            """Do it.

            Args:
                a: one.
            """
    ''') == ["Args does not list b"]


def test_self_and_cls_need_no_entry_but_star_parameters_do():
    assert (
        problems('''
        def f(self, *items, **options) -> None:
            """Do it.

            Args:
                *items: the items.
                **options: the options.
            """
    ''')
        == []
    )


def test_a_returned_value_needs_a_returns_or_yields_section():
    assert problems('''
        def f() -> int:
            """Give one."""
            return 1
    ''') == ["returns a value but has no Returns section"]
    assert (
        problems('''
        def f():
            """Give them.

            Yields:
                Each one.
            """
            yield 1
    ''')
        == []
    )


def test_a_returns_section_on_a_function_returning_nothing_is_reported():
    assert problems('''
        def f() -> None:
            """Do it.

            Returns:
                Nothing, really.
            """
    ''') == ["a Returns section, but the function returns nothing"]


def test_an_explicit_raise_needs_a_raises_entry_but_a_bare_reraise_does_not():
    assert problems('''
        def f() -> None:
            """Do it."""
            raise errors.StoreLockedError("x")
    ''') == ["raises StoreLockedError but has no Raises section"]
    assert (
        problems('''
        def f() -> None:
            """Do it."""
            try:
                pass
            except OSError:
                raise
    ''')
        == []
    )


def test_raises_inside_a_nested_function_belong_to_that_function():
    assert (
        problems('''
        def f() -> None:
            """Do it."""
            def inner():
                raise ValueError("inner's problem")
            inner()
    ''')
        == []
    )


def test_the_summary_must_be_one_line_followed_by_a_blank_line():
    assert problems('''
        def f() -> None:
            """Do it,
            at length."""
    ''') == ["the summary is not one line followed by a blank line"]
