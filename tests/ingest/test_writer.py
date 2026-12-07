"""The writer puts a bundle into meta and raw, one file per transaction, nothing silent."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.writer import BundleMismatchError, Writer, raw_column_name
from tests.make_snapshot import (
    json_body,
    make_bundle,
    make_snapshot,
    records_body,
    snapshot_name,
    text_body,
)


def open_store(path: Path) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(str(path))
    apply_migrations(connection)
    return connection


def run(connection: duckdb.DuckDBPyConnection, bundle: Path, name: str | None = None):
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[str(bundle)])
    writer.start_run()
    report = writer.ingest_bundle(bundle, name)
    return report, writer.finish_run()


def rows(connection: duckdb.DuckDBPyConnection, sql: str) -> list[tuple]:
    return connection.execute(sql).fetchall()


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    files = {
        snapshot_name("squeue"): make_snapshot(
            "squeue",
            "records",
            records_body(
                ["JobArrayId", "State", "Comment", "Cluster"],
                [
                    {
                        "JobArrayId": "1001",
                        "State": "RUNNING",
                        "Comment": "two\nlines",
                        "Cluster": "demo",
                    }
                ],
            ),
        ),
        snapshot_name("sprio", "2027-01-15T08:00:05Z"): make_snapshot(
            "sprio",
            "records",
            # %r is sprio's partition, part of the core key; a record without it has no key
            records_body(["%A", "%a", "%i", "%r"], [["10", "0.5", "1001", "cpu"]]),
            captured="2027-01-15T08:00:05Z",
            extra_header=[("names", "%A=AGE %a=AGE %i=JOBID %r=PARTITION")],
            cluster=None,
        ),
        snapshot_name("scontrol-node"): make_snapshot(
            "scontrol-node",
            "text",
            text_body(
                ["NodeName=n001 Arch=x86_64 ", "   OS=Linux 5 x", "", "NodeName=n002 Arch=x86_64"]
            ),
        ),
        snapshot_name("scontrol-reservation"): make_snapshot(
            "scontrol-reservation", "text", text_body(["No reservations in the system"])
        ),
        snapshot_name("scontrol-config"): make_snapshot(
            "scontrol-config",
            "text",
            text_body(
                [
                    "Configuration data as of 1800000000",
                    "ClusterName = demo",
                    "Cgroup Support Configuration:",
                    "ConstrainCores = yes",
                    "",
                    "Slurmctld(primary) at ctl is UP",
                ]
            ),
        ),
        snapshot_name("sacctmgr-qos"): make_snapshot(
            "sacctmgr-qos",
            "json",
            json_body(
                "qos", [{"id": 1, "name": "normal", "limits": {"max": {"tres": {"total": []}}}}]
            ),
            cluster=None,
        ),
    }
    return make_bundle(tmp_path / "demo", files)


def test_a_bundle_lands_in_meta_and_raw_with_the_right_counts(tmp_path: Path, bundle: Path):
    connection = open_store(tmp_path / "s.duckdb")
    report, outcome = run(connection, bundle)
    assert outcome == "ok"
    assert [f.status for f in report.files] == ["ok"] * 6
    assert rows(
        connection, "SELECT file_name, item_count, ingest_status FROM meta.source_file ORDER BY 1"
    ) == [
        ("sacctmgr-qos-20270115T080000Z.txt.gz", 1, "ok"),
        ("scontrol-config-20270115T080000Z.txt.gz", 1, "ok"),
        ("scontrol-node-20270115T080000Z.txt.gz", 2, "ok"),
        ("scontrol-reservation-20270115T080000Z.txt.gz", 0, "ok"),
        ("sprio-20270115T080005Z.txt.gz", 1, "ok"),
        ("squeue-20270115T080000Z.txt.gz", 1, "ok"),
    ]
    assert rows(
        connection, "SELECT name, status, first_captured_at, last_captured_at FROM meta.bundle"
    )[0][:2] == ("demo", "ok")
    assert rows(connection, 'SELECT "JobArrayId", "Comment" FROM raw.squeue') == [
        ("1001", "two\nlines")
    ]
    assert rows(connection, "SELECT count(*) FROM raw.text_line")[0][0] == 4 + 1 + 6
    assert rows(
        connection,
        "SELECT object_kind, section, key, value FROM raw.text_kv "
        "WHERE section IS NOT NULL ORDER BY line_no",
    ) == [
        ("config", "main", "ClusterName", "demo"),
        ("config", "Cgroup Support Configuration", "ConstrainCores", "yes"),
    ]
    assert rows(connection, "SELECT collection, item->>'name' FROM raw.json_item") == [
        ("qos", "normal")
    ]
    assert rows(connection, "SELECT count(*) FROM meta.header_line") == [(6 * 8 + 1,)]


def test_the_cluster_falls_back_to_the_json_meta_then_the_cluster_field_then_null(
    tmp_path: Path, bundle: Path
):
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, bundle)
    cluster = dict(rows(connection, "SELECT source, cluster FROM meta.source_file"))
    assert cluster["sacctmgr-qos"] == "demo", "from meta.slurm.cluster: the header was empty"
    assert cluster["squeue"] == "demo"
    assert cluster["sprio"] is None
    assert rows(connection, "SELECT code FROM meta.parse_issue WHERE code = 'missing_cluster'") == [
        ("missing_cluster",)
    ]


def test_sprio_columns_follow_d024_and_source_field_keeps_the_exact_names_and_titles(
    tmp_path: Path, bundle: Path
):
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, bundle)
    assert [r[0] for r in rows(connection, "DESCRIBE raw.sprio")] == [
        "file_id",
        "record_no",
        "%A_upper",
        "%a_lower",
        "%i_lower",
        "%r_lower",
    ]
    assert rows(
        connection,
        "SELECT name, position, title FROM meta.source_field "
        "WHERE title IS NOT NULL ORDER BY position",
    ) == [
        ("%A", 1, "AGE"),
        ("%a", 2, "AGE"),
        ("%i", 3, "JOBID"),
        ("%r", 4, "PARTITION"),
    ]
    assert raw_column_name("cpus-per-task") == "cpus-per-task"
    assert rows(
        connection, "SELECT field_kind, count(*) FROM meta.source_field GROUP BY 1 ORDER BY 1"
    ) == [
        ("field", 8),
        ("json_path", 3),
        ("text_key", 5),
    ]


def test_ingesting_twice_writes_nothing_new_and_records_a_duplicate_per_file(
    tmp_path: Path, bundle: Path
):
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, bundle)
    before = rows(connection, "SELECT count(*) FROM raw.squeue")
    report, outcome = run(connection, bundle)
    assert outcome == "ok" and [f.status for f in report.files] == ["duplicate"] * 6
    assert rows(connection, "SELECT count(*) FROM raw.squeue") == before
    assert rows(connection, "SELECT count(*) FROM meta.source_file") == [(6,)]
    assert rows(
        connection, "SELECT count(*) FROM meta.parse_issue WHERE code = 'duplicate_file'"
    ) == [(6,)]
    assert rows(connection, "SELECT count(*) FROM meta.ingest_run") == [(2,)]


def test_a_store_holds_one_bundle_and_refuses_another(tmp_path: Path):
    # `demo` is a source no module maps: from here on the tests are about the writer alone.
    content = make_snapshot("demo", "records", records_body(["A"], [["1"]]))
    first = make_bundle(tmp_path / "one", {snapshot_name("demo"): content})
    second = make_bundle(tmp_path / "two", {snapshot_name("demo"): content})
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, first)
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[])
    writer.start_run()
    with pytest.raises(BundleMismatchError, match="holds bundle 'one'"):
        writer.ingest_bundle(second)
    assert rows(connection, "SELECT count(*) FROM meta.bundle") == [(1,)]
    assert rows(connection, "SELECT count(*) FROM meta.source_file") == [(1,)]


def test_an_unknown_format_is_unsupported_and_an_unknown_source_is_recorded(tmp_path: Path):
    bundle = make_bundle(
        tmp_path / "odd",
        {
            snapshot_name("mystery"): make_snapshot("mystery", "yaml", b"a: 1\n"),
            snapshot_name("newcmd"): make_snapshot(
                "newcmd", "records", records_body(["A"], [["1"]])
            ),
        },
    )
    connection = open_store(tmp_path / "s.duckdb")
    report, outcome = run(connection, bundle)
    assert outcome == "errors"
    statuses = {f.name.split("-")[0]: f.status for f in report.files}
    assert statuses == {"mystery": "unsupported", "newcmd": "ok"}
    assert rows(connection, "SELECT count(*) FROM raw.newcmd") == [(1,)], (
        "an unknown source still reaches raw"
    )
    codes = sorted(r[0] for r in rows(connection, "SELECT code FROM meta.parse_issue"))
    assert codes == ["unknown_source", "unknown_source", "unsupported_format"]


def test_a_corrupt_file_fails_alone_is_recorded_and_the_same_bytes_are_retried(tmp_path: Path):
    good = make_snapshot("demo", "records", records_body(["A"], [["1"]]))
    files = {snapshot_name("demo"): good, snapshot_name("sshare"): b"not gzip"}
    bundle = make_bundle(tmp_path / "mixed", files)
    connection = open_store(tmp_path / "s.duckdb")
    report, outcome = run(connection, bundle)
    assert outcome == "errors"
    assert {f.name.split("-")[0]: f.status for f in report.files} == {
        "demo": "ok",
        "sshare": "failed",
    }
    failed = rows(
        connection,
        "SELECT file_id, captured_at, ingest_status FROM meta.source_file WHERE source = 'sshare'",
    )
    assert failed[0][1] is None and failed[0][2] == "failed"
    assert rows(
        connection,
        "SELECT code, severity FROM meta.parse_issue WHERE file_id = ?".replace(
            "?", str(failed[0][0])
        ),
    ) == [("ingest_failed", "error")]
    assert rows(connection, "SELECT status FROM meta.bundle") == [("partial",)]

    # the same bytes again: retried under the same file_id, failing again, one row
    report, outcome = run(connection, bundle)
    assert {f.name.split("-")[0]: f.status for f in report.files} == {
        "demo": "duplicate",
        "sshare": "failed",
    }
    assert rows(connection, "SELECT file_id FROM meta.source_file WHERE source = 'sshare'") == [
        (failed[0][0],)
    ]
    assert rows(
        connection, "SELECT count(*) FROM meta.parse_issue WHERE code = 'ingest_failed'"
    ) == [(1,)], "the failed attempt's issue is replaced, not accumulated"

    # a corrected file has new bytes: a new file; the failed row stays as the record
    fixed = make_snapshot("sshare", "records", records_body(["ID"], [["7"]]))
    (bundle / snapshot_name("sshare")).write_bytes(fixed)
    report, outcome = run(connection, bundle)
    assert outcome == "ok"
    assert rows(
        connection,
        "SELECT ingest_status FROM meta.source_file WHERE source = 'sshare' ORDER BY file_id",
    ) == [("failed",), ("ok",)]


def test_a_stamp_that_disagrees_with_captured_is_reported_and_captured_wins(tmp_path: Path):
    content = make_snapshot(
        "demo", "records", records_body(["A"], [["1"]]), captured="2027-01-15T08:00:09Z"
    )
    bundle = make_bundle(tmp_path / "b", {"demo-20270115T080000Z.txt.gz": content})
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, bundle)
    assert rows(connection, "SELECT code FROM meta.parse_issue ORDER BY code") == [
        ("stamp_mismatch",),
        ("unknown_source",),
    ]
    assert (
        str(rows(connection, "SELECT captured_at FROM meta.source_file")[0][0])
        == "2027-01-15 08:00:09"
    )


def test_a_later_file_with_a_new_field_widens_the_raw_table(tmp_path: Path):
    # A directory filled by a timer holds several captures of one source: one bundle, two files.
    files = {
        snapshot_name("demo"): make_snapshot("demo", "records", records_body(["A"], [["1"]])),
        snapshot_name("demo", "2027-01-15T08:05:00Z"): make_snapshot(
            "demo",
            "records",
            records_body(["B", "A"], [["2", "3"]]),
            captured="2027-01-15T08:05:00Z",
        ),
    }
    connection = open_store(tmp_path / "s.duckdb")
    run(connection, make_bundle(tmp_path / "timer", files))
    assert rows(connection, 'SELECT "A", "B" FROM raw.demo ORDER BY file_id') == [
        ("1", None),
        ("3", "2"),
    ]
