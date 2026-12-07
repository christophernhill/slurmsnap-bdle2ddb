"""Parsers for JSON values as Slurm's data parser writes them.

Most numbers come in a wrapper: ``{"set": …, "infinite": …, "number": …}`` (AGENTS.md §4.6).
``set: false`` means NULL. ``infinite: true`` means NULL plus the "unlimited" flag. The wrapper's
``number`` is a placeholder in both cases, and is never stored.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from slurmsnap_common.values.numbers import NULL, UNLIMITED, ValueOrUnlimited
from slurmsnap_common.values.sentinels import ValueProfile


def json_number(wrapper: Mapping[str, Any], placeholders: Collection[int] = ()) -> ValueOrUnlimited:
    """Read a ``{set, infinite, number}`` wrapper.

    The function checks ``infinite`` before ``set``. Slurm writes ``set: false, infinite: true`` for
    an unlimited value, and that value must count as unlimited, not as NULL.

    Args:
        wrapper: the wrapper object.
        placeholders: NO_VAL-style numbers that mean "not set" even when ``set`` is true.

    Returns:
        The number, or None, with the unlimited flag.

    Examples:
        ``json_number({"set": true, "infinite": false, "number": 5})`` → 5
        ``json_number({"set": false, "infinite": true, "number": 0})`` → (None, unlimited)
        ``json_number({"set": false, "infinite": false, "number": 0})`` → None

    Raises:
        ValueError: the object is not a wrapper, or its number is not a number.
    """
    if not isinstance(wrapper, Mapping) or set(wrapper) != {"set", "infinite", "number"}:
        raise ValueError(f"{wrapper!r} is not a {{set, infinite, number}} wrapper")
    if wrapper["infinite"]:
        return UNLIMITED
    if not wrapper["set"]:
        return NULL
    number = wrapper["number"]
    if isinstance(number, bool) or not isinstance(number, int | float):
        raise ValueError(f"wrapper number {number!r} is not a number")
    return NULL if number in placeholders else ValueOrUnlimited(number, False)


def json_value(value: Any, placeholders: Collection[int] = ()) -> Any:
    """Read an unwrapped JSON scalar.

    Args:
        value: the scalar: a string, a number, a boolean, a list or None.
        placeholders: NO_VAL-style numbers that mean "not set" (``THREAD_SPEC_NONE``).

    Returns:
        The value, or None.

    Examples:
        ``json_value("")`` → None
        ``json_value(None)`` → None
        ``json_value(32766, THREAD_SPEC_NONE)`` → None: a placeholder
        ``json_value(["RUNNING"])`` → ``["RUNNING"]``
    """
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool) and value in placeholders:
        return None
    return value


def json_word_list(value: Any, profile: ValueProfile) -> list[str] | None:
    """Read a JSON list of words into a ``VARCHAR[]`` value, dropping the profile's null words.

    scontrol-job prints ``profile: ["NOT_SET"]`` for no profile. The null word goes, and an
    empty list stays an empty list (README §7).

    Args:
        value: the JSON list, or None.
        profile: which words mean NULL (``TEXT``).

    Returns:
        The words that are not null words. None for a missing list.

    Examples:
        ``json_word_list(["RUNNING"], TEXT)`` → ``["RUNNING"]``
        ``json_word_list(["NOT_SET"], TEXT)`` → ``[]``
        ``json_word_list([], TEXT)`` → ``[]``
        ``json_word_list(None, TEXT)`` → None

    Raises:
        ValueError: the value is not a list of strings.
    """
    if value is None:
        return None
    if not isinstance(value, list) or not all(isinstance(word, str) for word in value):
        raise ValueError(f"{value!r} is not a list of words")
    return [word for word in value if not profile.is_null(word)]
