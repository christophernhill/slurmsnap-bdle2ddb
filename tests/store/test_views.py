"""The views pick each cluster's newest usable file, and one row per job across sacct windows."""

from __future__ import annotations

from pathlib import Path

import duckdb

from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.writer import Writer
from tests.make_snapshot import make_bundle, make_snapshot, records_body, snapshot_name

SQUEUE_FIELDS = ["JobArrayId", "Partition", "State"]
SACCT_FIELDS = ["JobID", "Submit", "State"]


def squeue_file(captured: str, cluster: str, records: list[list[str]], exit_status: int = 0):
    return make_snapshot(
        "squeue",
        "records",
        records_body(SQUEUE_FIELDS, records),
        captured=captured,
        cluster=cluster,
        exit_status=exit_status,
    )


def sacct_file(captured: str, records: list[list[str]]):
    return make_snapshot("sacct", "records", records_body(SACCT_FIELDS, records), captured=captured)


def ingested_store(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    # plans/tables/views.md §9: four squeue files, three sacct files
    files = {
        snapshot_name("squeue", "2027-01-15T08:00:00Z"): squeue_file(
            "2027-01-15T08:00:00Z", "demo", [["1001", "cpu", "RUNNING"]]
        ),
        snapshot_name("squeue", "2027-01-15T08:05:00Z"): squeue_file(
            "2027-01-15T08:05:00Z",
            "demo",
            [["1001", "cpu", "RUNNING"], ["1003", "gpu", "PENDING"]],
        ),
        # exit 1: ingested, but no view shows it
        snapshot_name("squeue", "2027-01-15T08:10:00Z"): squeue_file(
            "2027-01-15T08:10:00Z", "demo", [["1001", "cpu", "COMPLETED"]], exit_status=1
        ),
        # another cluster; a record without its key makes the file partial, which is usable
        snapshot_name("squeue", "2027-01-15T08:00:01Z"): squeue_file(
            "2027-01-15T08:00:01Z", "other", [["2001", "cpu", "RUNNING"], ["", "cpu", "PENDING"]]
        ),
        snapshot_name("sacct", "2027-01-15T08:00:00Z"): sacct_file(
            "2027-01-15T08:00:00Z",
            [
                ["1001", "1800000000", "RUNNING"],
                ["1001.batch", "1800000000", "RUNNING"],
                ["1001.0", "1800000000", "RUNNING"],
            ],
        ),
        snapshot_name("sacct", "2027-01-15T08:05:00Z"): sacct_file(
            "2027-01-15T08:05:00Z",
            [
                ["1001", "1800000000", "COMPLETED"],
                ["1001.batch", "1800000000", "COMPLETED"],
                ["1001.0", "1800000000", "COMPLETED"],
                ["1002", "1800000300", "PENDING"],
            ],
        ),
        snapshot_name("sacct", "2027-01-15T08:10:00Z"): sacct_file(
            "2027-01-15T08:10:00Z",
            [["1002", "1800000300", "RUNNING"], ["1002.extern", "1800000300", "RUNNING"]],
        ),
    }
    bundle = make_bundle(tmp_path / "windows", files)
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[])
    writer.start_run()
    writer.ingest_bundle(bundle)
    writer.finish_run()
    return connection


def test_latest_views_take_every_row_of_each_clusters_newest_usable_file(tmp_path: Path):
    store = ingested_store(tmp_path)
    chosen = store.execute(
        "SELECT DISTINCT f.cluster, f.captured_at::VARCHAR, f.ingest_status "
        "FROM core.latest_squeue_job v JOIN meta.source_file f USING (file_id) ORDER BY 1"
    ).fetchall()
    assert chosen == [
        ("demo", "2027-01-15 08:05:00", "ok"),
        ("other", "2027-01-15 08:00:01", "partial"),
    ]
    assert store.execute(
        "SELECT cluster, job_ref, state FROM core.latest_squeue_job ORDER BY 1, 2"
    ).fetchall() == [
        ("demo", "1001", "RUNNING"),
        ("demo", "1003", "PENDING"),
        ("other", "2001", "RUNNING"),
    ]
    # a child's view picks the same files as its parent's
    assert (
        store.execute(
            "SELECT list_sort(list(DISTINCT file_id)) FROM core.latest_squeue_job_partition"
        ).fetchall()
        == store.execute(
            "SELECT list_sort(list(DISTINCT file_id)) FROM core.latest_squeue_job"
        ).fetchall()
    )
    assert store.execute(
        "SELECT (SELECT count(*) FROM core.latest_squeue_job) < (SELECT count(*) FROM "
        "core.squeue_job)"
    ).fetchall() == [(True,)]


def test_dedup_views_keep_the_newest_row_per_job_and_step_across_windows(tmp_path: Path):
    store = ingested_store(tmp_path)
    jobs = store.execute(
        "SELECT v.job_ref, v.state, f.captured_at::VARCHAR FROM core.sacct_job_dedup v "
        "JOIN meta.source_file f USING (file_id) ORDER BY 1"
    ).fetchall()
    assert jobs == [
        ("1001", "COMPLETED", "2027-01-15 08:05:00"),
        ("1002", "RUNNING", "2027-01-15 08:10:00"),
    ]
    steps = store.execute(
        "SELECT v.job_ref, v.step_name, f.captured_at::VARCHAR FROM core.sacct_step_dedup v "
        "JOIN meta.source_file f USING (file_id) ORDER BY 1, 2"
    ).fetchall()
    assert steps == [
        ("1001", "0", "2027-01-15 08:05:00"),
        ("1001", "batch", "2027-01-15 08:05:00"),
        ("1002", "extern", "2027-01-15 08:10:00"),
    ]
    # latest_ shows only the newest file's jobs; dedup keeps a job that left the window
    assert store.execute("SELECT job_ref FROM core.latest_sacct_job").fetchall() == [("1002",)]
    assert store.execute(
        "SELECT count(*) FROM core.sacct_job_dedup v WHERE NOT EXISTS (SELECT 1 FROM "
        "core.sacct_job j "
        "WHERE j.file_id = v.file_id AND j.job_ref = v.job_ref)"
    ).fetchall() == [(0,)]
