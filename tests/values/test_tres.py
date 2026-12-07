"""TRES items in their three forms, with the unit rule of the TRES shape."""

from __future__ import annotations

import pytest

from slurmsnap_common.values import TresItem, json_tres, tres_list, tres_spec


def brief(items: list[TresItem]) -> list[tuple]:
    return [(i.tres_type, i.tres_name, i.value, i.unit) for i in items]


def test_an_allocation_list_converts_memory_and_counts_the_rest():
    items = tres_list("cpu=2,mem=4G,node=1,billing=2,gres/gpu:l40s=1")
    assert brief(items) == [
        ("cpu", None, 2, "count"),
        ("mem", None, 4294967296, "bytes"),
        ("node", None, 1, "count"),
        ("billing", None, 2, "count"),
        ("gres", "gpu:l40s", 1, "count"),
    ]
    assert items[1].printed == "mem=4G" and items[1].raw_value == "4G"
    assert brief(tres_list("fs/disk=0")) == [("fs", "disk", 0, "bytes")]
    assert tres_list("") == []


def test_a_bare_memory_number_is_mib_in_allocations_and_bytes_in_usage():
    assert tres_list("mem=248000")[0].value == 260046848000
    assert tres_list("mem=1048576", context="usage")[0].value == 1048576


def test_usage_cpu_is_a_duration_or_bare_seconds_and_energy_is_joules():
    assert brief(tres_list("cpu=00:01:02,energy=7", context="usage")) == [
        ("cpu", None, 62, "seconds"),
        ("energy", None, 7, "joules"),
    ]
    assert tres_list("cpu=62", context="usage")[0].unit == "seconds"


def test_minutes_lists_stay_tres_minutes_and_text_lists_keep_no_value():
    assert brief(tres_list("cpu=100000,mem=262144", context="minutes")) == [
        ("cpu", None, 100000, "tres_minutes"),
        ("mem", None, 262144, "tres_minutes"),
    ]
    text_items = tres_list("cpu=n001,mem=n002", context="text")
    assert [i.value for i in text_items] == [None, None]
    assert [i.raw_value for i in text_items] == ["n001", "n002"]


def test_billing_weights_fold_case_and_normalize_memory_per_gib():
    items = tres_list("CPU=1.0,Mem=0.25G,GRES/gpu=4.0", context="billing_weight")
    assert brief(items) == [
        ("cpu", None, 1.0, "weight"),
        ("mem", None, 0.25, "weight"),
        ("gres", "gpu", 4.0, "weight"),
    ]
    assert tres_list("Mem=256M", context="billing_weight")[0].value == 0.25
    assert items[0].printed == "CPU=1.0", "the printed form keeps Slurm's case"


def test_an_unknown_type_gets_the_unknown_unit_and_a_bad_item_raises():
    assert tres_list("widget=3")[0].unit == "unknown"
    with pytest.raises(ValueError, match="not type"):
        tres_list("cpu")


def test_request_specs_in_their_three_shapes():
    assert brief(tres_spec("gres/gpu:l40s:1")) == [("gres", "gpu:l40s", 1, "count")]
    assert brief(tres_spec("gres/gpu:8")) == [("gres", "gpu", 8, "count")]
    node = tres_spec("gpu:l40s:4(S:0-1),gpu:a1:2(S:0)")
    assert brief(node) == [("gres", "gpu:l40s", 4, "count"), ("gres", "gpu:a1", 2, "count")]
    assert node[0].printed == "gpu:l40s:4(S:0-1)"
    assert brief(tres_spec("gres/gpu")) == [("gres", "gpu", 1, "count")]
    with pytest.raises(ValueError):
        tres_spec("gres/")


def test_json_items_convert_memory_from_mib_and_keep_the_tres_id():
    items = json_tres(
        [
            {"type": "mem", "name": "", "id": 2, "count": 262144},
            {"type": "gres", "name": "gpu", "id": 1001, "count": 4},
        ]
    )
    assert [(i.tres_type, i.tres_name, i.tres_id, i.value, i.unit, i.printed) for i in items] == [
        ("mem", None, 2, 274877906944, "bytes", "mem=262144"),
        ("gres", "gpu", 1001, 4, "count", "gres/gpu=4"),
    ]
    assert (
        json_tres([{"type": "cpu", "name": "", "id": 1, "count": 100000}], context="minutes")[
            0
        ].unit
        == "tres_minutes"
    )
    with pytest.raises(ValueError):
        json_tres([{"type": "cpu", "count": "many"}])
