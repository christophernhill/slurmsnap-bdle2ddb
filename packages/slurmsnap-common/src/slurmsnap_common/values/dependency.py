"""Parsers for job dependency expressions.

An example: ``afterok:1001(unfulfilled),after:1002+10(unfulfilled)``. Items are joined by ``,``
when all must be satisfied, or by ``?`` when any one is enough. An item is
``type:target[+delay](state)``, or the word ``singleton``. The target is a job identity, parsed
by ``jobref``. ``N_*`` means every task of an array. The delay is in minutes.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from slurmsnap_common.values.jobref import job_ref
from slurmsnap_common.values.sentinels import ValueProfile
from slurmsnap_common.values.times import SECONDS_PER_MINUTE

ITEM = re.compile(r"([a-z]+)(?::([^+(]+))?(?:\+(\d+))?(?:\(([a-z]+)\))?")


class DependencyItem(NamedTuple):
    """One dependency.

    Attributes:
        dep_type: ``after``, ``afterany``, ``afterburstbuffer``, ``aftercorr``, ``afternotok``,
            ``afterok`` or ``singleton``.
        target_job_ref: the target's printed identity without state or delay. None for singleton.
        target_job_id: the target's numeric id, or None.
        target_array_task_id: the target's task index, when one is given.
        target_all_tasks: True for ``N_*``.
        delay_s: the ``+minutes`` delay of ``after``, in seconds, or None.
        dep_state: the word in parentheses (``unfulfilled``, ``fulfilled``, ``failed``), or None.
        printed: the item as printed.
    """

    dep_type: str
    target_job_ref: str | None
    target_job_id: int | None
    target_array_task_id: int | None
    target_all_tasks: bool
    delay_s: int | None
    dep_state: str | None
    printed: str


class Dependencies(NamedTuple):
    """A parsed dependency expression.

    Attributes:
        items: the dependencies, in order.
        is_any: True when the items are joined by ``?``. False for ``,`` or a single item.
            None when there is no expression at all.
    """

    items: list[DependencyItem]
    is_any: bool | None


def dependency(value: str, profile: ValueProfile | None = None) -> Dependencies:
    """Parse a dependency expression.

    Args:
        value: the expression as printed. The empty string gives no items.
        profile: which printed words mean "no dependency" (squeue prints ``(null)``). None
            when the caller has already handled them.

    Returns:
        The items and the ``is_any`` flag. The empty string gives no items.

    Examples:
        ``dependency("afterok:1001(unfulfilled)")`` → one item, ``is_any`` False
        ``dependency("afterany:1001(unfulfilled),afterok:1002_*(unfulfilled)")`` → two items. The
            second is for all tasks of array 1002.
        ``dependency("after:1001+10(unfulfilled)")`` → delay_s 600
        ``dependency("singleton")`` → one item with no target
        ``dependency("afterok:1001?afterok:1002")`` → two items, ``is_any`` True

    Raises:
        ValueError: the expression mixes ``,`` and ``?``, or an item is malformed.
    """
    if not value or (profile is not None and profile.is_null(value)):
        return Dependencies([], None)
    if "," in value and "?" in value:
        raise ValueError(f"dependency {value!r} mixes ',' (all) and '?' (any)")
    is_any = "?" in value
    items: list[DependencyItem] = []
    for printed in re.split(r"[,?]", value):
        match = ITEM.fullmatch(printed)
        if match is None:
            raise ValueError(f"dependency item {printed!r} is not type:target[+delay](state)")
        dep_type, target, delay, dep_state = match.groups()
        if target is None:
            items.append(
                DependencyItem(dep_type, None, None, None, False, None, dep_state, printed)
            )
            continue
        ref = job_ref(target)
        delay_s = int(delay) * SECONDS_PER_MINUTE if delay is not None else None
        items.append(
            DependencyItem(
                dep_type,
                ref.job_ref,
                ref.job_id,
                ref.array_task_id,
                ref.array_all_tasks,
                delay_s,
                dep_state,
                printed,
            )
        )
    return Dependencies(items, is_any)
