"""The shape functions build the child tables the shape files describe."""

from __future__ import annotations

import pytest

from slurmsnap_common.values import TEXT, tres_list
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    Table,
    dependency_table,
    name_list_table,
    node_list_table,
    partition_list_table,
    provenance_columns,
    tres_table,
    unlimited_column,
)

PARENT = Table(
    name="core.demo",
    source="squeue",
    grain="one per job",
    key=("job_ref",),
    position_column="record_no",
    description="A demo parent.",
    columns=provenance_columns("record_no")
    + (Column("job_ref", "VARCHAR", "The key.", source="JobArrayId", nullable=False),),
)


def names(table: Table) -> list[str]:
    return [c.name for c in table.columns]


def test_children_start_with_the_parent_provenance_and_key_then_kind_and_ord():
    child = node_list_table(PARENT, {"alloc": "NodeList", "req": "ReqNodes"})
    assert names(child) == [
        "file_id",
        "captured_at",
        "cluster",
        "record_no",
        "job_ref",
        "kind",
        "ord",
        "node_name",
    ]
    assert child.key == ("job_ref", "kind", "ord") and child.shape == "node_list"
    assert child.column("kind").enum_values == ("alloc", "req")
    one_list = node_list_table(PARENT, {None: "Nodes"})
    assert "kind" not in names(one_list) and one_list.key == ("job_ref", "ord")
    assert not one_list.has_kind and child.has_kind


def test_tres_tables_have_the_shape_columns_and_the_limit_variant_has_limit_name():
    tres = tres_table(PARENT, {"alloc": ListSource("tres-alloc", tres_list)})
    assert names(tres)[5:] == [
        "kind",
        "ord",
        "tres_type",
        "tres_name",
        "tres_id",
        "value",
        "unit",
        "printed",
    ]
    assert tres.name == "core.demo_tres"
    limit = tres_table(PARENT, {None: ListSource("limits", tres_list)}, limit_variant=True)
    assert names(limit)[5:7] == ["limit_name", "json_path"] and limit.name == "core.demo_tres_limit"
    assert limit.key == ("job_ref", "limit_name", "ord")


def test_name_lists_are_named_for_what_they_hold():
    access = name_list_table(PARENT, "name", {"user": "Users"}, profile=TEXT, negation="-")
    assert access.name == "core.demo_access" and names(access)[-2:] == ["name", "negated"]
    qos = name_list_table(PARENT, "qos", {None: "qos[]"}, profile=TEXT, all_word=None)
    assert qos.name == "core.demo_qos" and names(qos)[-2:] == ["qos", "negated"]
    assert qos.lists[None].parse_options == {"profile": TEXT, "all_word": None, "negation": None}


def test_partition_and_dependency_children():
    assert names(partition_list_table(PARENT, "Partition"))[-2:] == ["ord", "partition"]
    dependency = dependency_table(PARENT, "Dependency")
    assert dependency.column("delay_s").unit == "seconds" and dependency.key == ("job_ref", "ord")


def test_an_unlimited_column_is_named_after_its_value_column_without_the_suffix():
    assert unlimited_column("time_limit_s", "x").name == "time_limit_unlimited"
    assert unlimited_column("min_memory_bytes", "x").name == "min_memory_unlimited"
    assert unlimited_column("max_nodes", "x").paired_with == "max_nodes"


def test_a_column_rejects_an_unknown_type_or_source_kind():
    with pytest.raises(ValueError, match="type"):
        Column("x", "INTEGER", "nope")
    with pytest.raises(ValueError, match="source kind"):
        Column("x", "BIGINT", "nope", source_kind="magic")


def test_a_null_phrase_outside_the_table_is_rejected():
    Column("x", "VARCHAR", "Fine.", null_means="not set or unlimited")
    with pytest.raises(ValueError, match="null_means phrase"):
        Column("x", "VARCHAR", "Wrong.", null_means="not set, or unlimited")


def test_a_shared_column_name_with_another_type_is_rejected():
    with pytest.raises(ValueError, match="shared column"):
        Table(
            name="core.demo2",
            source="squeue",
            grain="one per job",
            key=("job_ref",),
            position_column="record_no",
            description="A demo parent.",
            columns=provenance_columns("record_no")
            + (
                Column("job_ref", "VARCHAR", "The key.", source="JobArrayId", nullable=False),
                Column("job_id", "VARCHAR", "Wrong type.", source="JobId"),
            ),
        )


def test_a_suffixed_column_with_the_wrong_type_is_rejected():
    Column("time_limit_s", "DOUBLE", "Fine: a fraction.")
    with pytest.raises(ValueError, match="_bytes column is BIGINT"):
        Column("memory_bytes", "VARCHAR", "Wrong.")
    with pytest.raises(ValueError, match="_at column is TIMESTAMP"):
        Column("start_at", "BIGINT", "Wrong.")
