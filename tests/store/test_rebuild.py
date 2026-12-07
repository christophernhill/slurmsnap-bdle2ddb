"""A rebuild puts every file back together from raw and meta and writes the same core rows."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import duckdb

from slurmsnap_ingest.store.migrate import apply_migrations, load_migrations
from slurmsnap_ingest.store.rebuild import rebuild_body, rebuild_core, rebuild_file
from slurmsnap_ingest.store.writer import SOURCE_MODULE_CODES, Writer
from tests.make_snapshot import make_bundle, make_snapshot, snapshot_name
from tests.sources.test_reference_data import ROOT as CASES
from tests.sources.test_reference_data import build_body

#: One reference case per body format; the rebuild must reproduce each body byte for byte.
CASE_FILES = (
    "scontrol-node/gpu_node_drained.json",
    "sprio/two_jobs_one_in_two_partitions.json",
    "sacctmgr-qos/high_with_limits_and_preempt_list.json",
)


def case_bundle(tmp_path: Path) -> tuple[Path, dict[str, bytes]]:
    files: dict[str, bytes] = {}
    for case_file in CASE_FILES:
        case_input = json.loads((CASES / case_file).read_text(encoding="utf-8"))["input"]
        header = case_input.get("header", {})
        content = make_snapshot(
            case_input["source"],
            case_input["format"],
            build_body(case_input),
            cluster=header.get("cluster", "demo"),
            extra_header=[(k, v) for k, v in header.items() if k not in ("captured", "cluster")],
        )
        files[snapshot_name(case_input["source"])] = content
    return make_bundle(tmp_path / "cases", files), files


def core_counts(connection: duckdb.DuckDBPyConnection) -> dict[str, int]:
    tables = connection.execute(
        "SELECT table_name FROM duckdb_tables() WHERE schema_name = 'core' ORDER BY 1"
    ).fetchall()
    return {
        name: connection.execute(f"SELECT count(*) FROM core.{name}").fetchall()[0][0]
        for (name,) in tables
    }


def test_rebuild_reproduces_every_body_and_every_core_row(tmp_path: Path):
    bundle, files = case_bundle(tmp_path)
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[])
    writer.start_run()
    report = writer.ingest_bundle(bundle)
    assert writer.finish_run() == "ok"
    before = core_counts(connection)
    assert sum(before.values()) > 0
    catalog_before = connection.execute("SELECT count(*) FROM meta.table_catalog").fetchall()

    for file in report.files:
        original = gzip.decompress(files[file.name])
        header, _, body = original.partition(b"# exit: 0\n")
        rebuilt = rebuild_file(connection, file.file_id)
        assert rebuilt.startswith(header + b"# exit: 0\n"), file.name
        if file.name.startswith("sacctmgr-qos"):
            # a JSON body is written again compactly; the document is the same
            assert json.loads(rebuild_body(connection, file.file_id)) == json.loads(body)
        else:
            assert rebuild_body(connection, file.file_id) == body, file.name

    rebuilder = Writer(connection, tool_version="test", subcommand="rebuild", arguments=[])
    rebuilder.start_run()
    reports = rebuild_core(rebuilder)
    assert rebuilder.finish_run() == "ok"
    assert [r.status for r in reports] == ["ok"] * 3
    assert core_counts(connection) == before
    assert (
        connection.execute("SELECT count(*) FROM meta.table_catalog").fetchall() == catalog_before
    )
    # every core migration was applied again, under the same names
    assert connection.execute("SELECT count(*) FROM meta.schema_version").fetchall() == [
        (len(load_migrations()),)
    ]
    # the source modules' issues now belong to the rebuild run; the reader's stay with the ingest
    runs = connection.execute(
        "SELECT DISTINCT run_id FROM meta.parse_issue WHERE code IN (SELECT unnest(?::VARCHAR[]))",
        [SOURCE_MODULE_CODES],
    ).fetchall()
    assert runs in ([], [(rebuilder.run_id,)])
    assert connection.execute("SELECT count(*) FROM core.latest_scontrol_node").fetchall() == [
        (before["scontrol_node"],)
    ]
