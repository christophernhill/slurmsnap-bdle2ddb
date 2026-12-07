"""Parsers for numbers as Slurm prints them: integers, decimals, booleans and exit codes.

Each numeric parser returns a ``ValueOrUnlimited``. It holds the value, or None, and a flag that
says whether the printed word meant "unlimited" (D-015, D-026). A column whose profile has no
unlimited words ignores the flag.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import NamedTuple

from slurmsnap_common.values.sentinels import ValueProfile

INTEGER_PATTERN = re.compile(r"-?\d+")
REAL_PATTERN = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
EXIT_CODE_PATTERN = re.compile(r"(\d+):(\d+)")


class ValueOrUnlimited(NamedTuple):
    """A parsed number, or NULL, with the "unlimited" flag that becomes the paired column.

    Attributes:
        value: the number, or None when the printed word meant NULL or unlimited.
        unlimited: True when the printed word meant "unlimited" (``UNLIMITED``, ``INFINITE``).
    """

    value: int | float | None
    unlimited: bool


class ExitCode(NamedTuple):
    """An exit code as Slurm prints it, ``code:signal``.

    Attributes:
        code: the exit status.
        signal: the signal that ended the process, 0 when none.
    """

    code: int
    signal: int


NULL = ValueOrUnlimited(None, False)
UNLIMITED = ValueOrUnlimited(None, True)


def integer(
    value: str, profile: ValueProfile, placeholders: Collection[int] = ()
) -> ValueOrUnlimited:
    """Parse a printed integer.

    Args:
        value: the value as printed.
        profile: which words mean NULL or unlimited.
        placeholders: NO_VAL-style numbers that mean "not set" (``sentinels.NO_VAL``).

    Returns:
        The integer, or None, with the unlimited flag.

    Examples:
        ``integer("42", NUMBER)`` → 42
        ``integer("-5", NUMBER)`` → -5
        ``integer("4294967294", NUMBER, NO_VAL)`` → None: a placeholder
        ``integer("*", NUMBER)`` → None: squeue's "any"
        ``integer("UNLIMITED", LIMIT)`` → (None, unlimited)

    Raises:
        ValueError: the value is neither an integer nor a word of the profile (``"1.5"``).
    """
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    if not INTEGER_PATTERN.fullmatch(value):
        raise ValueError(f"{value!r} is not an integer")
    number = int(value)
    return NULL if number in placeholders else ValueOrUnlimited(number, False)


def real(value: str, profile: ValueProfile) -> ValueOrUnlimited:
    """Parse a printed decimal.

    Args:
        value: the value as printed.
        profile: which words mean NULL or unlimited. Sshare ``LevelFS`` prints ``inf``, which its
            column adds with ``NUMBER.with_unlimited("inf")``.

    Returns:
        The decimal, or None, with the unlimited flag.

    Examples:
        ``real("0.0500000", NUMBER)`` → 0.05
        ``real("2.3e-10", NUMBER)`` → 2.3e-10
        ``real("inf", NUMBER.with_unlimited("inf"))`` → (None, unlimited)

    Raises:
        ValueError: the value is neither a decimal nor a word of the profile.
    """
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    if not REAL_PATTERN.fullmatch(value):
        raise ValueError(f"{value!r} is not a decimal")
    return ValueOrUnlimited(float(value), False)


def boolean(value: str, true_words: Collection[str], false_words: Collection[str]) -> bool | None:
    """Parse a yes/no word.

    Args:
        value: the value as printed.
        true_words: the words that mean true, exactly (``{"YES", "Yes", "yes"}``, ``{"1"}``).
        false_words: the words that mean false, exactly.

    Returns:
        True, False, or None for the empty string. ``"1"`` with ``{"1"}``/``{"0"}`` → True.

    Raises:
        ValueError: the value is none of the words (``"maybe"``).
    """
    if value == "":
        return None
    if value in true_words:
        return True
    if value in false_words:
        return False
    raise ValueError(f"{value!r} is neither of {sorted(true_words)} nor of {sorted(false_words)}")


def exit_code(value: str) -> ExitCode | None:
    """Parse an exit code printed as ``code:signal``.

    When the signal has two digits, the value looks like a duration: ``0:15``. It is never a
    duration. This parser is the only one that reads these fields.

    Args:
        value: the value as printed, or the empty string.

    Returns:
        The code and the signal, or None for the empty string.

    Examples:
        ``exit_code("0:0")`` → (0, 0)
        ``exit_code("0:15")`` → (0, 15): a signal, not fifteen seconds
        ``exit_code("1:0")`` → (1, 0)
        ``exit_code("")`` → None

    Raises:
        ValueError: the value is not two integers joined by ``:``.
    """
    if value == "":
        return None
    match = EXIT_CODE_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError(f"{value!r} is not an exit code of the form code:signal")
    return ExitCode(int(match.group(1)), int(match.group(2)))
