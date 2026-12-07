"""Parsers for the values of ``scontrol show config`` that get typed columns.

A config value is a string. Many carry a unit or a word: ``0 sec``, ``30 min``, ``yes``, a bare
number of MiB, an epoch, ``UNLIMITED``. This module parses each printed form.

Which key uses which parser is not decided here. The config source module holds that
dictionary, ``TYPED_KEYS`` (implementation-plan.md §7.8). It maps a key to one of these
functions.
"""

from __future__ import annotations

import re

from slurmsnap_common.values.numbers import NULL, UNLIMITED, ValueOrUnlimited, boolean
from slurmsnap_common.values.sentinels import DURATION, ValueProfile
from slurmsnap_common.values.times import SECONDS_PER_MINUTE, duration_s

#: ``N sec`` and ``N min``; the sub-second and percent units stay untyped (core.scontrol_config.md).
SECONDS_WITH_UNIT = re.compile(r"(\d+) (sec|min)")
TRUE_WORDS = frozenset({"YES", "Yes", "yes", "1", "true", "TRUE"})
FALSE_WORDS = frozenset({"NO", "No", "no", "0", "false", "FALSE"})


def config_seconds(value: str, profile: ValueProfile = DURATION) -> ValueOrUnlimited:
    """Parse a config duration: ``N sec``, ``N min``, a bare number of seconds, or ``[D-]HH:MM:SS``.

    Args:
        value: the value as printed.
        profile: which words mean NULL or unlimited (``DURATION``: ``NONE``, ``UNLIMITED``).

    Returns:
        The seconds, or None, with the unlimited flag.

    Examples:
        ``config_seconds("0 sec")`` → 0
        ``config_seconds("30 min")`` → 1800
        ``config_seconds("7-00:00:00")`` → 604800
        ``config_seconds("300")`` → 300
        ``config_seconds("UNLIMITED")`` → (None, unlimited)
        ``config_seconds("NONE")`` → None

    Raises:
        ValueError: the value is none of these forms.
    """
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    match = SECONDS_WITH_UNIT.fullmatch(value)
    if match:
        number, unit = match.groups()
        return ValueOrUnlimited(int(number) * (SECONDS_PER_MINUTE if unit == "min" else 1), False)
    if re.fullmatch(r"\d+", value):
        return ValueOrUnlimited(int(value), False)
    return duration_s(value, profile)


def config_boolean(value: str) -> bool | None:
    """Parse a config yes/no word, in any of the spellings Slurm uses.

    Args:
        value: ``yes``, ``no``, ``YES``, ``NO``, ``1``, ``0``, ``true``, ``false``.

    Returns:
        True or False. None for the empty string.

    Examples:
        ``config_boolean("yes")`` → True
        ``config_boolean("NO")`` → False

    Raises:
        ValueError: the value is none of the words.
    """
    return boolean(value, TRUE_WORDS, FALSE_WORDS)
