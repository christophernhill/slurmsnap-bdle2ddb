"""Parser for job identities as Slurm prints them.

The forms are ``N``, ``N_k``, ``N_[spec]``, ``N_*`` and ``N+M``, each with an optional ``.step``.
The rules are in ``plans/tables/README.md`` §5 and in decision D-020.

``job_ref`` is the printed identity without the step. A collapsed array record such as
``N_[4-11%2]`` gets ``job_ref`` ``N``, the same as its ``job_id``. The task expression is kept
in its own columns.
"""

from __future__ import annotations

import re
from typing import NamedTuple

JOB_PATTERN = re.compile(r"(\d+)(?:_(\d+|\*|\[[^\]]*\]))?(?:\+(\d+))?(?:\.(.+))?")
THROTTLE = re.compile(r"%(\d+)$")


class JobRef(NamedTuple):
    """A job identity, split into the store's columns.

    Attributes:
        job_ref: the printed identity without a step: ``N``, ``N_k`` or ``N+M``.
        job_id: the numeric id of the record: ``N`` for a job, a task not yet split off or a
            collapsed array record; ``N + M`` for a heterogeneous component.
        array_job_id: the array's id for an array task or a collapsed record. None otherwise.
        array_task_id: the task index, or None.
        array_task_range: a collapsed record's expression without its throttle (``4-11``).
        array_task_throttle: the ``%N`` throttle, or None.
        array_all_tasks: True for ``N_*``, which dependencies print for "every task".
        het_job_id: the heterogeneous job's leader id, or None.
        het_job_offset: the component offset, or None.
        step_name: the text after the ``.`` (``batch``, ``extern``, ``0``), or None.
        step_id: the step number, for numbered steps only (D-013).
        printed: the value as printed.
    """

    job_ref: str
    job_id: int
    array_job_id: int | None
    array_task_id: int | None
    array_task_range: str | None
    array_task_throttle: int | None
    array_all_tasks: bool
    het_job_id: int | None
    het_job_offset: int | None
    step_name: str | None
    step_id: int | None
    printed: str


class ArraySpec(NamedTuple):
    """A collapsed array's task expression.

    Attributes:
        task_range: the expression without its throttle: ``4-11``, ``1,3,7``, ``0-99:3``.
        throttle: the ``%N`` throttle, or None.
    """

    task_range: str
    throttle: int | None


def job_ref(value: str) -> JobRef:
    """Parse a printed job identity.

    Args:
        value: ``N``, ``N_k``, ``N_[spec]``, ``N_*`` or ``N+M``, each optionally with ``.step``.

    Returns:
        The identity, split into the store's columns.

    Examples:
        ``job_ref("1001")`` → job_ref ``1001``, job_id 1001
        ``job_ref("1002_3")`` → job_ref ``1002_3``, array_job_id 1002, array_task_id 3
        ``job_ref("1002_[4-11%2]")`` → job_ref ``1002`` (D-020), array_task_range ``4-11``, throttle
            2
        ``job_ref("1002_*")`` → array_all_tasks True
        ``job_ref("1001.batch")`` → step_name ``batch``, step_id None
        ``job_ref("1001.0")`` → step_name ``0``, step_id 0
        ``job_ref("1003+1")`` → het_job_id 1003, het_job_offset 1, job_id 1004

    Raises:
        ValueError: the value is none of these shapes.
    """
    match = JOB_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError(f"{value!r} is not a job id")
    base, task, offset, step = match.groups()
    job_id = int(base)
    array_job_id = array_task_id = array_task_throttle = None
    array_task_range = None
    all_tasks = False
    ref = base
    if task is not None:
        array_job_id = job_id
        if task == "*":
            all_tasks = True
            ref = f"{base}_*"
        elif task.startswith("["):
            spec = array_spec(task[1:-1])
            array_task_range, array_task_throttle = spec
        else:
            array_task_id = int(task)
            ref = f"{base}_{task}"
    het_job_id = het_job_offset = None
    if offset is not None:
        het_job_id, het_job_offset = job_id, int(offset)
        job_id = het_job_id + het_job_offset
        ref = f"{base}+{offset}"
    step_id = int(step) if step is not None and step.isdigit() else None
    return JobRef(
        ref,
        job_id,
        array_job_id,
        array_task_id,
        array_task_range,
        array_task_throttle,
        all_tasks,
        het_job_id,
        het_job_offset,
        step,
        step_id,
        value,
    )


def array_spec(value: str) -> ArraySpec:
    """Parse a collapsed array's task expression.

    Args:
        value: ``a-b[:s]`` or ``a,b,c``, optionally followed by ``%t``.

    Returns:
        The expression without its throttle, and the throttle.

    Examples:
        ``array_spec("4-11%2")`` → (``4-11``, 2)
        ``array_spec("1,3,7")`` → (``1,3,7``, None)
        ``array_spec("0-99:3")`` → (``0-99:3``, None)

    Raises:
        ValueError: the expression is not made of numbers, ``-``, ``,``, ``:`` and ``%``.
    """
    throttle = None
    match = THROTTLE.search(value)
    if match:
        throttle = int(match.group(1))
        value = value[: match.start()]
    if not re.fullmatch(r"\d+(?:[-:,]\d+)*", value):
        raise ValueError(f"{value!r} is not an array task expression")
    return ArraySpec(value, throttle)
