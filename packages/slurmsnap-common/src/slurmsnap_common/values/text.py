"""The simplest parser. It keeps a string, or turns a sentinel word into NULL."""

from __future__ import annotations

from slurmsnap_common.values.sentinels import ValueProfile


def text(value: str, profile: ValueProfile) -> str | None:
    """Keep a printed string, or turn a sentinel word into NULL.

    Args:
        value: the value as printed.
        profile: which words mean NULL.

    Returns:
        The string, or None for a null word.

    Examples:
        ``text("abc", TEXT)`` → ``"abc"``
        ``text("(null)", TEXT)`` → None
        ``text("", NAME)`` → None
        ``text("unlimited", NAME)`` → ``"unlimited"``: under NAME no word is a sentinel
    """
    return None if profile.is_null(value) else value
