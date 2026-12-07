"""Parser for states: a base word with ``+`` flags, or ``CANCELLED by <uid>``."""

from __future__ import annotations

import re
from typing import NamedTuple

CANCELLED_BY = re.compile(r"(\w+) by (\d+)")


class State(NamedTuple):
    """A parsed state.

    Attributes:
        base: the base state word, upper case: ``PENDING``, ``MIXED``, ``CANCELLED``.
        flags: the ``+`` parts after the base, upper case, in order.
        cancelled_by_uid: the uid of ``CANCELLED by <uid>``, or None.
        printed: the state as printed, or the JSON list joined with ``+``.
    """

    base: str
    flags: list[str]
    cancelled_by_uid: int | None
    printed: str


def state(value: str | list[str]) -> State | None:
    """Parse a printed state, or a JSON ``job_state`` list.

    Args:
        value: ``BASE[+FLAG…]``, ``BASE by UID``, or a list whose first word is the base.

    Returns:
        The state, or None for an empty value.

    Examples:
        ``state("MIXED+DRAIN")`` → base ``MIXED``, flags [``DRAIN``]
        ``state("CANCELLED by 1001")`` → base ``CANCELLED``, cancelled_by_uid 1001
        ``state(["PENDING", "REQUEUED"])`` → base ``PENDING``, flags [``REQUEUED``]
        ``state("")`` → None

    Raises:
        ValueError: the value holds no state word.
    """
    if isinstance(value, list):
        words = [str(word) for word in value]
        printed = "+".join(words)
    else:
        printed = value
        match = CANCELLED_BY.fullmatch(value)
        if match:
            return State(match.group(1).upper(), [], int(match.group(2)), printed)
        words = value.split("+") if value else []
    if not words or not all(re.fullmatch(r"[A-Za-z_]+", word) for word in words):
        if not words:
            return None
        raise ValueError(f"{printed!r} is not a state")
    return State(words[0].upper(), [word.upper() for word in words[1:]], None, printed)
