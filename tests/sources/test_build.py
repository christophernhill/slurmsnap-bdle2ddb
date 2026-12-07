"""The row builder parses, chains, derives, checks raw-only fields and builds children."""

from __future__ import annotations

from datetime import UTC, datetime

from slurmsnap_common.values import (
    NAME,
    NUMBER,
    TEXT,
    TIME,
    epoch,
    integer,
    json_number,
    json_value,
    json_word_list,
    text,
)
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    RawOnly,
    Table,
    node_list_table,
    provenance_columns,
)
from slurmsnap_ingest.header import Header
from slurmsnap_ingest.sources.build import flatten_json, rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext

T0 = datetime(2027, 1, 15, 8, 0, tzinfo=UTC)


def context() -> FileContext:
    header = Header((), T0, "h", "demo", "slurm 26.05.4", "", "json", 0)
    return FileContext(1, T0, "demo", header, b"")


def small_parent(*extra: Column, raw_only: tuple[RawOnly, ...] = ()) -> Table:
    return Table(
        name="core.demo",
        source="scontrol-job",
        grain="one per job",
        key=("job_id",),
        position_column="item_no",
        description="A demo.",
        raw_only=raw_only,
        columns=provenance_columns("item_no")
        + (
            Column(
                "job_id",
                "BIGINT",
                "The key.",
                source="job_id",
                source_kind="json_path",
                parse=json_value,
                nullable=False,
            ),
            *extra,
        ),
    )


def test_flatten_json_keeps_wrappers_and_lists_as_values():
    item = {
        "a": {"b": 1, "w": {"set": True, "infinite": False, "number": 5}},
        "c": [1, 2],
        "d": [{"x": 1}],
        "e": {},
    }
    assert flatten_json(item) == {
        "a.b": 1,
        "a.w": {"set": True, "infinite": False, "number": 5},
        "c": [1, 2],
        "d": [{"x": 1}],
        "e": {},
    }
    assert flatten_json({"x": 1}, "list[].") == {"list[].x": 1}


def test_a_then_parser_runs_on_the_first_parsers_value_and_keeps_the_unlimited_flag():
    table = small_parent(
        Column(
            "start_at",
            "TIMESTAMP",
            "x",
            source="start_time",
            source_kind="json_path",
            parse=json_number,
            then=epoch,
            then_profile=TIME,
            then_options={"zero_is_null": True},
            unit="UTC",
        ),
        Column(
            "limit",
            "BIGINT",
            "x",
            source="limit",
            source_kind="json_path",
            parse=json_number,
            unlimited_column="limit_unlimited",
        ),
        Column("limit_unlimited", "BOOLEAN", "x", source_kind="derived", paired_with="limit"),
    )
    ctx = context()
    rows = list(
        rows_from_mappings(
            (table,),
            enumerate(
                [
                    flatten_json(
                        {
                            "job_id": 7,
                            "start_time": {"set": True, "infinite": False, "number": 1800000000},
                            "limit": {"set": False, "infinite": True, "number": 0},
                        }
                    )
                ],
                1,
            ),
            ctx,
        )
    )
    ((_, row),) = rows
    assert row["start_at"] == datetime(2027, 1, 15, 8, 0), "naive UTC, not local time"
    assert (row["limit"], row["limit_unlimited"]) == (None, True)
    assert ctx.issues == []


def test_a_derived_column_sees_the_parsed_row_and_the_values():
    table = small_parent(
        Column(
            "array_job_id",
            "BIGINT",
            "x",
            source="array_job_id",
            source_kind="json_path",
            parse=json_value,
            derive=lambda row, values: (
                None if values.get("array_task_id") is None else row["array_job_id"]
            ),
        ),
    )
    ctx = context()
    rows = list(
        rows_from_mappings(
            (table,),
            enumerate(
                [
                    {"job_id": 1, "array_job_id": 1},
                    {"job_id": 2, "array_job_id": 2, "array_task_id": 3},
                ],
                1,
            ),
            ctx,
        )
    )
    assert [row["array_job_id"] for _, row in rows] == [None, 2]
    assert [i.code for i in ctx.issues] == ["unmapped_field"], "array_task_id is not declared"


def test_raw_only_checks_raise_the_mismatch_issue_for_their_reason():
    table = small_parent(
        Column("cpu_count", "BIGINT", "x", source="CPUsPerTask", parse=integer, profile=NUMBER),
        raw_only=(
            RawOnly(
                "cpus-per-task",
                "duplicate",
                "same thing",
                check=lambda v, r: v["cpus-per-task"] == v["CPUsPerTask"],
            ),
            RawOnly(
                "Cluster",
                "provenance",
                "same thing",
                check=lambda v, r: v["Cluster"] == r["cluster"],
            ),
        ),
    )
    ctx = context()
    list(
        rows_from_mappings(
            (table,),
            enumerate(
                [
                    {"job_id": 1, "CPUsPerTask": "2", "cpus-per-task": "2", "Cluster": "demo"},
                    {"job_id": 2, "CPUsPerTask": "2", "cpus-per-task": "3", "Cluster": "other"},
                ],
                1,
            ),
            ctx,
        )
    )
    assert sorted((i.code, i.position) for i in ctx.issues) == [
        ("duplicate_mismatch", 2),
        ("provenance_mismatch", 2),
    ]


def test_an_object_list_child_builds_a_row_per_item_and_reports_unknown_item_paths():
    parent = small_parent()
    child = Table(
        name="core.demo_priority",
        source="scontrol-job",
        grain="one per partition",
        key=("job_id", "partition"),
        position_column="item_no",
        description="x",
        parent=parent,
        lists={None: ListSource("priority_by_partition")},
        columns=provenance_columns("item_no")
        + (
            Column("job_id", "BIGINT", "parent key", source_kind="derived", nullable=False),
            Column("ord", "BIGINT", "x", source_kind="position", nullable=False),
            Column(
                "partition",
                "VARCHAR",
                "x",
                source="priority_by_partition[].partition",
                source_kind="json_path",
                parse=text,
                profile=NAME,
                nullable=False,
            ),
            Column(
                "priority",
                "BIGINT",
                "x",
                source="priority_by_partition[].priority",
                source_kind="json_path",
                parse=json_value,
            ),
        ),
    )
    ctx = context()
    rows = list(
        rows_from_mappings(
            (parent, child),
            enumerate(
                [
                    flatten_json(
                        {
                            "job_id": 9,
                            "priority_by_partition": [
                                {"partition": "cpu", "priority": 10, "extra": 1},
                                {"partition": "gpu", "priority": 20},
                            ],
                        }
                    )
                ],
                1,
            ),
            ctx,
        )
    )
    assert [
        (name, row.get("partition"), row.get("priority"), row.get("ord")) for name, row in rows
    ] == [
        ("core.demo", None, None, None),
        ("core.demo_priority", "cpu", 10, 0),
        ("core.demo_priority", "gpu", 20, 1),
    ]
    assert [(i.code, i.field) for i in ctx.issues] == [
        ("unmapped_field", "priority_by_partition[].extra")
    ]


def test_a_node_list_skips_the_null_words_of_its_profile():
    parent = small_parent(
        Column("nodes_printed", "VARCHAR", "x", source="NodeList", parse=text, profile=TEXT)
    )
    child = node_list_table(parent, {None: "NodeList"}, profile=TEXT.with_nulls("None assigned"))
    ctx = context()
    rows = list(
        rows_from_mappings(
            (parent, child),
            enumerate(
                [
                    {"job_id": 1, "NodeList": "None assigned"},
                    {"job_id": 2, "NodeList": "n[001-002]"},
                ],
                1,
            ),
            ctx,
        )
    )
    assert [row.get("node_name") for name, row in rows if name == child.name] == ["n001", "n002"]
    assert ctx.issues == []


def test_json_word_list_drops_null_words_and_keeps_empty_lists():
    assert json_word_list(["RUNNING", "REQUEUED"], TEXT) == ["RUNNING", "REQUEUED"]
    assert json_word_list(["NOT_SET"], TEXT) == []
    assert json_word_list([], TEXT) == [] and json_word_list(None, TEXT) is None


def test_a_row_with_a_null_key_stays_out_of_core_and_a_repeated_key_too():
    table = small_parent()
    ctx = context()
    rows = list(
        rows_from_mappings(
            (table,),
            enumerate([{"job_id": 1}, {}, {"job_id": 1}, {"job_id": 2}], 1),
            ctx,
        )
    )
    assert [row["job_id"] for _, row in rows] == [1, 2]
    assert sorted((i.code, i.position) for i in ctx.issues) == [
        ("key_conflict", 3),
        ("missing_field", 2),
        ("missing_key", 2),
    ]
