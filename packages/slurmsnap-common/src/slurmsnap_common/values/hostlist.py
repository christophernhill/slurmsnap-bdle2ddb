"""Parser for hostlists, the compact node lists that Slurm prints.

A hostlist is a comma-separated list of names. A name may hold ranges in brackets. For example,
``n[001-003,7],m4`` means ``n001``, ``n002``, ``n003``, ``n7``, ``m4``.

Zero padding is kept: ``n[001-002]`` gives ``n001`` and ``n002``, never ``n1``. A name with
several bracket groups expands as a cartesian product: ``r[1-2]n[1-2]`` gives four names. The
order of the output is the order of the hostlist.
"""

from __future__ import annotations

import re
from itertools import product

RANGE = re.compile(r"(\d+)(?:-(\d+))?")


def hostlist(value: str) -> list[str]:
    """Expand a hostlist into node names.

    Args:
        value: the hostlist as printed. The empty string gives no names.

    Returns:
        The node names, in the hostlist's order. The empty string gives no names.

    Examples:
        ``hostlist("n[001-003,7],m4")`` → ``["n001", "n002", "n003", "n7", "m4"]``
        ``hostlist("a[1-2]-x")`` → ``["a1-x", "a2-x"]``
        ``hostlist("r[1-2]n[3-4]")`` → ``["r1n3", "r1n4", "r2n3", "r2n4"]``
        ``hostlist("")`` → ``[]``

    Raises:
        ValueError: a bracket is unbalanced, or a range is not ``a-b`` with ``a`` ≤ ``b``.
    """
    names: list[str] = []
    for element in _split_top_level(value):
        names.extend(_expand(element))
    return names


def _split_top_level(value: str) -> list[str]:
    """Split a hostlist on the commas outside brackets.

    Args:
        value: the hostlist as printed.

    Returns:
        The elements. None for the empty string.

    Raises:
        ValueError: a bracket is unbalanced.
    """
    if not value:
        return []
    elements, depth, start = [], 0, 0
    for index, char in enumerate(value):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth < 0:
                raise ValueError(f"hostlist {value!r} closes a bracket it never opened")
        elif char == "," and depth == 0:
            elements.append(value[start:index])
            start = index + 1
    if depth != 0:
        raise ValueError(f"hostlist {value!r} has an unclosed bracket")
    elements.append(value[start:])
    return elements


def _expand(element: str) -> list[str]:
    """Expand one element's bracket groups.

    Args:
        element: a name such as ``n[001-003,7]`` or ``r[1-2]n[3-4]`` or plain ``m4``.

    Returns:
        The names, in range order, as a cartesian product of the groups.

    Raises:
        ValueError: a range is malformed or descending.
    """
    parts: list[list[str]] = []
    rest = element
    while "[" in rest:
        before, _, after = rest.partition("[")
        inside, _, rest = after.partition("]")
        parts.append([before])
        parts.append(_range_values(inside, element))
    parts.append([rest])
    return ["".join(pieces) for pieces in product(*parts)]


def _range_values(inside: str, element: str) -> list[str]:
    """Expand the content of one bracket group.

    Args:
        inside: ``001-003,7``.
        element: the whole element, for the error message.

    Returns:
        The numbers as strings, padded to the width of the range's first number.

    Raises:
        ValueError: a part is not a number or a range, or the range descends.
    """
    values: list[str] = []
    for part in inside.split(","):
        match = RANGE.fullmatch(part)
        if match is None:
            raise ValueError(f"hostlist element {element!r} has a bad range {part!r}")
        first, last = match.group(1), match.group(2) or match.group(1)
        if int(last) < int(first):
            raise ValueError(f"hostlist element {element!r} has a descending range {part!r}")
        width = len(first)
        values.extend(str(number).zfill(width) for number in range(int(first), int(last) + 1))
    return values
