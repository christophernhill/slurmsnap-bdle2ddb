"""Parser for memory and disk amounts. The result is bytes (D-003).

Slurm's suffixes are 1024-based: ``M`` means MiB. A number without a suffix has a unit that
depends on the field (AGENTS.md §4.7). It is MiB in squeue and in the node and partition text.
It is bytes in sacct, because sacct runs with ``--noconvert``. The caller says which.
"""

from __future__ import annotations

import re
from typing import Literal

from slurmsnap_common.values.numbers import NULL, UNLIMITED, ValueOrUnlimited
from slurmsnap_common.values.sentinels import ValueProfile

SIZE_PATTERN = re.compile(r"(\d+(?:\.\d+)?)([KMGTPE]?)")

#: The unit of a bare number: bytes, or MiB.
BareUnit = Literal["B", "MiB"]

#: Bytes per suffix; the empty suffix is filled from the bare unit.
BYTES_PER_SUFFIX = {
    "K": 1024,
    "M": 1024**2,
    "G": 1024**3,
    "T": 1024**4,
    "P": 1024**5,
    "E": 1024**6,
}
BYTES_PER_BARE_UNIT: dict[BareUnit, int] = {"B": 1, "MiB": 1024**2}


def size_bytes(value: str, profile: ValueProfile, bare: BareUnit) -> ValueOrUnlimited:
    """Parse a printed size into bytes.

    Args:
        value: a number with an optional ``K``, ``M``, ``G``, ``T``, ``P`` or ``E`` suffix,
            possibly with a fraction (``64.50G``).
        profile: which words mean NULL or unlimited (``SIZE``).
        bare: the unit of a number without a suffix: ``"MiB"`` for squeue and the text sources,
            ``"B"`` for sacct under ``--noconvert``.

    Returns:
        The bytes, or None, with the unlimited flag.

    Examples:
        ``size_bytes("4G", SIZE, "MiB")`` → 4294967296
        ``size_bytes("500M", SIZE, "MiB")`` → 524288000
        ``size_bytes("64.50G", SIZE, "MiB")`` → 69256347648
        ``size_bytes("2T", SIZE, "MiB")`` → 2199023255552
        ``size_bytes("248000", SIZE, "MiB")`` → 260046848000: a bare number in MiB
        ``size_bytes("123456", SIZE, "B")`` → 123456: a bare number in bytes
        ``size_bytes("UNLIMITED", SIZE, "MiB")`` → (None, unlimited)

    Raises:
        ValueError: the value is neither a size nor a word of the profile.
    """
    if profile.is_null(value):
        return NULL
    if profile.is_unlimited(value):
        return UNLIMITED
    match = SIZE_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError(f"{value!r} is not a size")
    number, suffix = match.groups()
    multiplier = BYTES_PER_SUFFIX[suffix] if suffix else BYTES_PER_BARE_UNIT[bare]
    return ValueOrUnlimited(round(float(number) * multiplier), False)
