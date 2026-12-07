"""Parsers for points in time and for durations.

Upstream sets ``SLURM_TIME_FORMAT=%s``, so Slurm prints a time as epoch seconds (AGENTS.md
§4.7). The parser returns a UTC ``datetime`` with a time zone. The store keeps it as a
``TIMESTAMP`` that holds UTC (D-016).

A duration is ``[D-]H:MM:SS`` or ``M:SS``. sacct's CPU times add a fraction: ``00:01.234``. The
parser returns seconds.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from slurmsnap_common.values.numbers import NULL, UNLIMITED, ValueOrUnlimited
from slurmsnap_common.values.sentinels import ValueProfile

#: ``[D-]H:MM:SS[.fff]`` or ``M:SS[.fff]``: days, then hours or minutes, then the rest.
DURATION_PATTERN = re.compile(r"(?:(\d+)-)?(\d+):(\d{2})(?::(\d{2}))?(\.\d+)?")
SECONDS_PER_DAY = 86_400
SECONDS_PER_HOUR = 3_600
SECONDS_PER_MINUTE = 60


def epoch(
    value: str,
    profile: ValueProfile,
    *,
    zero_is_null: bool = False,
    no_estimate_after: datetime | None = None,
) -> datetime | None:
    """Parse a time printed as epoch seconds.

    Args:
        value: the value as printed.
        profile: which words mean NULL (``TIME``).
        zero_is_null: treat ``0`` as "not set", as scontrol-job prints for some times.
        no_estimate_after: a time after this is a placeholder for an estimate Slurm does not
            have (``sentinels.NO_ESTIMATE_AFTER``) and gives None.

    Returns:
        The time in UTC, or None.

    Examples:
        ``epoch("1800000000", TIME)`` → 2027-01-15T08:00:00Z
        ``epoch("N/A", TIME)`` → None
        ``epoch("0", TIME, zero_is_null=True)`` → None
        ``epoch("6000000000", TIME, no_estimate_after=NO_ESTIMATE_AFTER)`` → None: a placeholder

    Raises:
        ValueError: the value is neither an integer nor a word of the profile.
    """
    if profile.is_null(value):
        return None
    if not re.fullmatch(r"-?\d+", value):
        raise ValueError(f"{value!r} is not epoch seconds")
    seconds = int(value)
    if zero_is_null and seconds == 0:
        return None
    moment = datetime.fromtimestamp(seconds, tz=UTC)
    if no_estimate_after is not None and moment > no_estimate_after:
        return None
    return moment


def duration_s(value: str, profile: ValueProfile) -> ValueOrUnlimited:
    """Parse a printed duration into seconds.

    Args:
        value: ``[D-]H:MM:SS`` or ``M:SS``, each optionally followed by ``.fff``.
        profile: which words mean NULL or unlimited (``DURATION``).

    Returns:
        The seconds, or None, with the unlimited flag. A fraction gives a float.

    Examples:
        ``duration_s("0:00", DURATION)`` → 0
        ``duration_s("5:00", DURATION)`` → 300
        ``duration_s("13:56:27", DURATION)`` → 50187
        ``duration_s("3-00:00:00", DURATION)`` → 259200
        ``duration_s("1-03:52:54", DURATION)`` → 100374
        ``duration_s("00:01.234", DURATION)`` → 1.234
        ``duration_s("UNLIMITED", DURATION)`` → (None, unlimited)
        ``duration_s("INVALID", DURATION)`` → None

    Raises:
        ValueError: the value is neither a duration nor a word of the profile.
    """
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    match = DURATION_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError(f"{value!r} is not a duration")
    days, first, second, third, fraction = match.groups()
    if third is not None:
        seconds = int(first) * SECONDS_PER_HOUR + int(second) * SECONDS_PER_MINUTE + int(third)
    else:
        seconds = int(first) * SECONDS_PER_MINUTE + int(second)
    seconds += int(days or 0) * SECONDS_PER_DAY
    if fraction:
        return ValueOrUnlimited(seconds + float(fraction), False)
    return ValueOrUnlimited(seconds, False)


def minutes_s(value: str | int, profile: ValueProfile) -> ValueOrUnlimited:
    """Convert a number of minutes (scontrol-job ``time_limit``, config ``N min``) to seconds.

    Args:
        value: the minutes, as an integer or as digits.
        profile: which words mean NULL or unlimited (``DURATION``).

    Returns:
        The seconds, or None, with the unlimited flag.

    Examples:
        ``minutes_s(2880, DURATION)`` → 172800
        ``minutes_s("UNLIMITED", DURATION)`` → (None, unlimited)

    Raises:
        ValueError: the value is neither an integer nor a word of the profile.
    """
    if isinstance(value, int):
        return ValueOrUnlimited(value * SECONDS_PER_MINUTE, False)
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    if not re.fullmatch(r"-?\d+", value):
        raise ValueError(f"{value!r} is not a number of minutes")
    return ValueOrUnlimited(int(value) * SECONDS_PER_MINUTE, False)
