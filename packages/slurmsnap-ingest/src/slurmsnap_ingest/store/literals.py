"""Writes Python values as SQL literals, for the generated migrations.

``store/ddl.py`` and ``store/views.py`` both write ``INSERT`` rows into a migration file. The one
function here is how they quote a value.
"""

from __future__ import annotations

from typing import Any


def sql_literal(value: Any) -> str:
    """Write a Python value as a SQL literal.

    Args:
        value: None, a bool, an int, a str, or a list of str.

    Returns:
        ``NULL``, ``TRUE``/``FALSE``, the number, a quoted string, or a list literal.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(sql_literal(v) for v in value) + "]"
    return "'" + str(value).replace("'", "''") + "'"
