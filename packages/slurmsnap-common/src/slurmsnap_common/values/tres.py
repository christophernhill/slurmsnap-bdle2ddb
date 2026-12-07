"""Parsers for TRES items. TRES means trackable resources: CPUs, memory, GPUs, and so on.

Slurm prints TRES in three forms:

- a list, ``cpu=2,mem=4G,gres/gpu:l40s=1``;
- a request spec, ``gres/gpu:l40s:1``, or ``gpu:4(S:0-1)`` on a node;
- a JSON item, ``{type, name, id, count}``.

All three become the same ``TresItem``. Its ``unit`` says what ``value`` counts. The unit rule
is in ``plans/tables/shapes/tres_table.md``: ``bytes`` for memory, ``seconds`` for CPU time in
sacct's usage fields, ``tres_minutes`` for accumulated limits (D-010), ``weight`` for billing
weights, ``joules`` for energy, and ``count`` for everything else (D-008).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Literal, NamedTuple

from slurmsnap_common.values.numbers import NULL
from slurmsnap_common.values.sentinels import DURATION, SIZE
from slurmsnap_common.values.sizes import size_bytes
from slurmsnap_common.values.times import duration_s

#: What the list is: amounts (the default), sacct usage, accumulated minutes, text-valued sacct
#: ``…Node``/``…Task`` fields, or partition billing weights.
Context = Literal["alloc", "usage", "minutes", "text", "billing_weight"]

#: The TRES types the unit rule knows; anything else gets ``unit = 'unknown'``.
MEMORY_TYPES = frozenset({"mem", "vmem", "fs"})
ENERGY_TYPE = "energy"
KNOWN_TYPES = MEMORY_TYPES | {
    ENERGY_TYPE,
    "cpu",
    "node",
    "billing",
    "gres",
    "license",
    "pages",
    "bb",
    "ic",
}

#: Node ``Gres`` items carry a socket or index part in parentheses: ``gpu:4(S:0-1)``.
PARENTHESES = re.compile(r"\([^)]*\)")
ITEM_PATTERN = re.compile(r"([A-Za-z]+)(?:/([^=]+))?=(.*)")
BYTES_PER_GIB = 1024**3


class TresItem(NamedTuple):
    """One TRES item, as the TRES child tables store it.

    Attributes:
        tres_type: ``cpu``, ``mem``, ``gres``, …, in lower case.
        tres_name: the part after ``/`` (``gpu``, ``gpu:l40s``, ``disk``), or None.
        tres_id: Slurm's TRES id, from JSON items only.
        value: the amount converted to ``unit``. None when the printed value is not a number.
        unit: ``count``, ``bytes``, ``seconds``, ``joules``, ``tres_minutes``, ``weight`` or
            ``unknown``.
        printed: the item as printed, or ``type[/name]=count`` for a JSON item.
        raw_value: the value part as printed.
    """

    tres_type: str
    tres_name: str | None
    tres_id: int | None
    value: float | None
    unit: str
    printed: str
    raw_value: str


def tres_list(value: str, context: Context = "alloc") -> list[TresItem]:
    """Parse a ``type[/name]=value,…`` list.

    Args:
        value: the list as printed. The empty string gives no items.
        context: what the values are. ``alloc``: amounts (memory with a suffix, or bare MiB).
            ``usage``: sacct ``TRESUsage*``: ``cpu`` is a duration or bare seconds, memory is
            bare bytes under ``--noconvert``. ``minutes``: every value is TRES-minutes,
            unconverted. ``text``: values are kept as text (sacct ``…Node``/``…Task``).
            ``billing_weight``: partition weights, types folded to lower case, ``mem`` per GiB.

    Returns:
        The items, in order. The empty string gives no items.

    Examples:
        ``tres_list("cpu=2,mem=4G,node=1,billing=2,gres/gpu:l40s=1")`` → five items. ``mem`` is
            4294967296 ``bytes``. ``gres``/``gpu:l40s`` is 1 ``count``.
        ``tres_list("fs/disk=0")`` → one item, ``fs``/``disk``
        ``tres_list("cpu=00:01:02", context="usage")`` → ``cpu`` 62 ``seconds``
        ``tres_list("cpu=100000", context="minutes")`` → ``cpu`` 100000 ``tres_minutes``
        ``tres_list("CPU=1.0,Mem=0.25G", context="billing_weight")`` → ``cpu`` 1.0 and ``mem`` 0.25
            ``weight``

    Raises:
        ValueError: an item is not ``type[/name]=value``.
    """
    items: list[TresItem] = []
    for ord_, printed in enumerate(_split_items(value)):
        match = ITEM_PATTERN.fullmatch(printed)
        if match is None:
            raise ValueError(f"TRES item {ord_} {printed!r} is not type[/name]=value")
        tres_type, tres_name, raw = match.groups()
        if context == "billing_weight":  # partitions print CPU=…,Mem=…,GRES/gpu=…
            tres_type = tres_type.lower()
            tres_name = tres_name.lower() if tres_name else tres_name
        amount, unit = _convert(tres_type, raw, context)
        items.append(TresItem(tres_type, tres_name or None, None, amount, unit, printed, raw))
    return items


def tres_spec(value: str, context: Context = "alloc") -> list[TresItem]:
    """Parse a request spec: ``gres/gpu:l40s:1``, ``gres/gpu:8``, node ``Gres`` ``gpu:4(S:0-1)``.

    Args:
        value: the spec as printed. The empty string gives no items.
        context: as for ``tres_list``. Specs are counts, so only ``alloc`` is meaningful.

    Returns:
        The items, in order. The empty string gives no items.

    Examples:
        ``tres_spec("gres/gpu:l40s:1")`` → ``gres``/``gpu:l40s`` 1
        ``tres_spec("gres/gpu:8")`` → ``gres``/``gpu`` 8
        ``tres_spec("gpu:l40s:4(S:0-1)")`` → ``gres``/``gpu:l40s`` 4. The printed form keeps the
            socket part.
        ``tres_spec("gres/gpu")`` → count 1, Slurm's default

    Raises:
        ValueError: an item has no name.
    """
    items: list[TresItem] = []
    for ord_, printed in enumerate(_split_items(value)):
        spec = PARENTHESES.sub("", printed)
        head, *rest = spec.split(":")
        if "/" in head:
            tres_type, first_name = head.split("/", 1)
        else:
            tres_type, first_name = "gres", head
        if not first_name:
            raise ValueError(f"TRES spec {ord_} {printed!r} names no resource")
        count = "1"
        if rest and re.fullmatch(r"\d+", rest[-1]):
            count = rest.pop()
        name = ":".join([first_name, *rest])
        amount, unit = _convert(tres_type, count, context)
        items.append(TresItem(tres_type, name, None, amount, unit, printed, count))
    return items


def json_tres(items: list[Mapping[str, Any]], context: Context = "alloc") -> list[TresItem]:
    """Parse JSON TRES items, ``{type, name, id, count}``.

    Args:
        items: the list from the document.
        context: ``alloc`` for amounts (``mem`` counts are MiB), ``minutes`` for TRES-minutes.

    Returns:
        The items, in order.

    Examples:
        ``json_tres([{"type": "mem", "name": "", "id": 2, "count": 262144}])`` → ``mem``, name None,
            id 2, 274877906944 ``bytes``, printed ``mem=262144``

    Raises:
        ValueError: an item lacks ``type`` or ``count``, or ``count`` is not an integer.
    """
    result: list[TresItem] = []
    for ord_, item in enumerate(items):
        tres_type = item.get("type")
        count = item.get("count")
        if not isinstance(tres_type, str) or not isinstance(count, int) or isinstance(count, bool):
            raise ValueError(f"TRES item {ord_} lacks a type or an integer count: {item!r}")
        name = item.get("name") or None
        tres_id = item.get("id") if isinstance(item.get("id"), int) else None
        printed = f"{tres_type}/{name}={count}" if name else f"{tres_type}={count}"
        amount, unit = _convert(tres_type, str(count), context, bare="MiB")
        result.append(TresItem(tres_type, name, tres_id, amount, unit, printed, str(count)))
    return result


def _split_items(value: str) -> list[str]:
    """Split a printed TRES list on the commas outside parentheses.

    Args:
        value: the list as printed.

    Returns:
        The items. None for the empty string.
    """
    if not value:
        return []
    items, depth, start = [], 0, 0
    for index, char in enumerate(value):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            items.append(value[start:index])
            start = index + 1
    items.append(value[start:])
    return items


def _convert(
    tres_type: str, raw: str, context: Context, bare: Literal["B", "MiB"] | None = None
) -> tuple[float | None, str]:
    """Apply the unit rule to one value, and give the amount as a float.

    The TRES child tables store ``value`` as ``DOUBLE`` (D-008). The amount is made a float
    here, because a memory limit such as 99,999 TiB in bytes is an integer that a double cannot
    hold exactly, and pyarrow refuses to put such an integer into a double column; a Python
    float rounds it instead.

    Args:
        tres_type: the TRES type.
        raw: the value as printed.
        context: what the list is.
        bare: the unit of a bare memory number. By default MiB, or bytes in ``usage``.

    Returns:
        The converted value (None when the value is text) and the unit word.
    """
    amount, unit = _convert_exact(tres_type, raw, context, bare)
    return (float(amount) if amount is not None else None), unit


def _convert_exact(
    tres_type: str, raw: str, context: Context, bare: Literal["B", "MiB"] | None = None
) -> tuple[float | None, str]:
    """Apply the unit rule to one value, keeping an integer amount an integer.

    Args:
        tres_type: the TRES type.
        raw: the value as printed.
        context: what the list is.
        bare: the unit of a bare memory number. By default MiB, or bytes in ``usage``.

    Returns:
        The converted value (None when the value is text) and the unit word.
    """
    if context == "text":
        return None, "count" if tres_type not in MEMORY_TYPES else "bytes"
    if context == "minutes":
        return _number(raw), "tres_minutes"
    if context == "billing_weight":
        if tres_type in MEMORY_TYPES:
            parsed = size_bytes(raw, SIZE, "B") if re.search(r"[KMGTPE]$", raw) else NULL
            weight = parsed.value / BYTES_PER_GIB if parsed.value is not None else _number(raw)
            return weight, "weight"
        return _number(raw), "weight"
    if tres_type in MEMORY_TYPES:
        unit = bare or ("B" if context == "usage" else "MiB")
        return size_bytes(raw, SIZE, unit).value, "bytes"
    if tres_type == ENERGY_TYPE:
        return _number(raw), "joules"
    if tres_type == "cpu" and context == "usage":
        if ":" in raw:
            return duration_s(raw, DURATION).value, "seconds"
        return _number(raw), "seconds"
    if tres_type not in KNOWN_TYPES:
        return _number(raw), "unknown"
    return _number(raw), "count"


def _number(raw: str) -> float | None:
    """Read a printed number.

    Args:
        raw: the value as printed.

    Returns:
        The number, or None for the empty string.

    Raises:
        ValueError: the value is not a number.
    """
    if raw == "":
        return None
    if not re.fullmatch(r"-?\d+(\.\d+)?", raw):
        raise ValueError(f"{raw!r} is not a number")
    return float(raw)
