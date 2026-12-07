"""Job identities, array expressions, states, reasons and dependencies."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from slurmsnap_common.values import (
    TEXT,
    ArraySpec,
    Reason,
    State,
    array_spec,
    dependency,
    job_ref,
    reason,
    state,
)


def some_state(value: str | list[str]) -> State:
    parsed = state(value)
    assert parsed is not None
    return parsed


def some_reason(value: str, mode: str) -> Reason:
    parsed = reason(value, TEXT, mode)  # type: ignore[arg-type]
    assert parsed is not None
    return parsed


def test_job_ref_examples():
    plain = job_ref("1001")
    assert (plain.job_ref, plain.job_id, plain.array_job_id, plain.step_name) == (
        "1001",
        1001,
        None,
        None,
    )
    task = job_ref("1002_3")
    assert (task.job_ref, task.job_id, task.array_job_id, task.array_task_id) == (
        "1002_3",
        1002,
        1002,
        3,
    )
    collapsed = job_ref("1002_[4-11%2]")
    assert (collapsed.job_ref, collapsed.job_id, collapsed.array_job_id) == ("1002", 1002, 1002)
    assert (collapsed.array_task_id, collapsed.array_task_range, collapsed.array_task_throttle) == (
        None,
        "4-11",
        2,
    )
    every = job_ref("1002_*")
    assert (every.job_ref, every.array_all_tasks, every.array_task_id) == ("1002_*", True, None)
    batch = job_ref("1001.batch")
    assert (batch.job_ref, batch.step_name, batch.step_id) == ("1001", "batch", None)
    step0 = job_ref("1001.0")
    assert (step0.step_name, step0.step_id) == ("0", 0)
    task_step = job_ref("1002_3.extern")
    assert (task_step.job_ref, task_step.array_task_id, task_step.step_name) == (
        "1002_3",
        3,
        "extern",
    )
    het = job_ref("1003+1")
    assert (het.job_ref, het.job_id, het.het_job_id, het.het_job_offset) == (
        "1003+1",
        1004,
        1003,
        1,
    )
    assert job_ref("1001").printed == "1001"
    with pytest.raises(ValueError):
        job_ref("abc")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("4-11%2", ArraySpec("4-11", 2)),
        ("1,3,7", ArraySpec("1,3,7", None)),
        ("0-99:3", ArraySpec("0-99:3", None)),
    ],
)
def test_array_spec_examples(value, expected):
    assert array_spec(value) == expected


def test_state_examples():
    mixed = some_state("MIXED+DRAIN")
    assert (mixed.base, mixed.flags, mixed.cancelled_by_uid) == ("MIXED", ["DRAIN"], None)
    assert some_state("DOWN+DRAIN+NOT_RESPONDING").flags == ["DRAIN", "NOT_RESPONDING"]
    cancelled = some_state("CANCELLED by 1001")
    assert (cancelled.base, cancelled.cancelled_by_uid, cancelled.printed) == (
        "CANCELLED",
        1001,
        "CANCELLED by 1001",
    )
    listed = some_state(["PENDING", "REQUEUED"])
    assert (listed.base, listed.flags, listed.printed) == (
        "PENDING",
        ["REQUEUED"],
        "PENDING+REQUEUED",
    )
    assert state("") is None and state([]) is None
    with pytest.raises(ValueError):
        state("MIXED+DR AIN")


def test_reason_examples():
    job = some_reason("ReqNodeNotAvail, Reserved for maintenance", "job")
    assert (job.code, job.detail, job.text) == (
        "ReqNodeNotAvail",
        "Reserved for maintenance",
        job.printed,
    )
    assert some_reason("Priority", "job").detail is None
    assert reason("None", TEXT, "job") is None
    node = some_reason("Not responding [slurm@1800000000]", "node")
    assert (node.text, node.user, node.at, node.code) == (
        "Not responding",
        "slurm",
        datetime(2027, 1, 15, 8, 0, tzinfo=UTC),
        None,
    )
    bare = some_reason("Not responding", "node")
    assert (bare.text, bare.user, bare.at) == ("Not responding", None, None)


def test_dependency_examples():
    one = dependency("afterok:1001(unfulfilled)")
    assert one.is_any is False and len(one.items) == 1
    item = one.items[0]
    assert (item.dep_type, item.target_job_ref, item.target_job_id, item.dep_state) == (
        "afterok",
        "1001",
        1001,
        "unfulfilled",
    )
    two = dependency("afterany:1001(unfulfilled),afterok:1002_*(unfulfilled)")
    assert [i.target_all_tasks for i in two.items] == [False, True]
    assert dependency("after:1001+10(unfulfilled)").items[0].delay_s == 600
    assert dependency("singleton").items[0].target_job_ref is None
    assert dependency("afterok:1001?afterok:1002").is_any is True
    assert dependency("").items == []
    with pytest.raises(ValueError, match="mixes"):
        dependency("afterok:1001,afterok:1002?afterok:1003")
