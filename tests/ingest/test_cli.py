"""The command-line tool reports one line per file and exits as the plan says."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import duckdb

from slurmsnap_ingest import cli
from slurmsnap_ingest.store.writer import FileReport
from tests.make_snapshot import make_bundle, make_snapshot, records_body, snapshot_name


def demo_bundle(tmp_path: Path, broken: bool = False) -> Path:
    # `demo` is a source no module maps: these tests are about the tool, not about a source.
    files = {snapshot_name("demo"): make_snapshot("demo", "records", records_body(["A"], [["1"]]))}
    if broken:
        files[snapshot_name("sshare")] = b"nope"
    return make_bundle(tmp_path / "demo", files)


def test_check_writes_nothing_and_exits_zero_on_a_clean_bundle(tmp_path: Path, capsys):
    status = cli.main(["check", str(demo_bundle(tmp_path))])
    assert status == cli.EXIT_OK
    assert (
        capsys.readouterr().out
        == "ok demo-20270115T080000Z.txt.gz rows=1 issues=unknown_source:1\n"
    )
    assert not list(tmp_path.glob("*.duckdb"))


def test_ingest_creates_the_store_and_a_failed_file_gives_exit_one(tmp_path: Path, capsys):
    store = tmp_path / "s.duckdb"
    status = cli.main(["ingest", "--store", str(store), str(demo_bundle(tmp_path, broken=True))])
    assert status == cli.EXIT_ERRORS
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "ok demo-20270115T080000Z.txt.gz rows=1 issues=unknown_source:1",
        "failed sshare-20270115T080000Z.txt.gz rows=0 issues=ingest_failed:1",
    ]
    connection = duckdb.connect(str(store), read_only=True)
    assert connection.execute(
        "SELECT subcommand, arguments, outcome FROM meta.ingest_run"
    ).fetchall() == [("ingest", f"--store {store} {tmp_path / 'demo'}", "errors")]


def test_json_output_is_one_object_per_file(tmp_path: Path, capsys):
    cli.main(["check", "--json", str(demo_bundle(tmp_path))])
    (line,) = capsys.readouterr().out.splitlines()
    assert json.loads(line) == {
        "bundle": "demo",
        "file": "demo-20270115T080000Z.txt.gz",
        "status": "ok",
        "file_id": 1,
        "rows": {"raw.demo": 1},
        "issues": {"unknown_source": 1},
    }


def test_a_usage_error_exits_two(tmp_path: Path, capsys):
    assert cli.main(["ingest", str(tmp_path)]) == cli.EXIT_USAGE
    two = ["ingest", "--store", "x.duckdb", str(tmp_path), str(tmp_path)]
    assert cli.main(two) == cli.EXIT_USAGE, "ingest takes one bundle"
    assert cli.main(["check", str(tmp_path / "missing")]) == cli.EXIT_USAGE
    assert "no bundle at" in capsys.readouterr().err
    assert cli.main(["check", "--bundle-name", "x", str(tmp_path), str(tmp_path)]) == cli.EXIT_USAGE


def test_a_store_at_another_major_version_exits_three(tmp_path: Path, capsys):
    store = tmp_path / "old.duckdb"
    connection = duckdb.connect(str(store))
    connection.execute("CREATE SCHEMA meta")
    connection.execute(
        "CREATE TABLE meta.schema_version (major BIGINT, minor BIGINT, migration VARCHAR, "
        "applied_at TIMESTAMP, note VARCHAR)"
    )
    connection.execute(
        "INSERT INTO meta.schema_version VALUES (99, 0, '0001_x', now()::TIMESTAMP, NULL)"
    )
    connection.close()
    assert (
        cli.main(["ingest", "--store", str(store), str(demo_bundle(tmp_path))])
        == cli.EXIT_VERSION_MISMATCH
    )


def test_file_as_text_sorts_issue_codes():
    report = FileReport("f", "partial", 1, {"raw.x": 2}, Counter({"b": 1, "a": 2}))
    assert cli.file_as_text(report) == "partial f rows=2 issues=a:2,b:1"


def test_a_store_that_holds_another_bundle_is_a_usage_error(tmp_path: Path, capsys):
    store = tmp_path / "s.duckdb"
    first = demo_bundle(tmp_path)
    second = make_bundle(
        tmp_path / "other",
        {snapshot_name("demo"): make_snapshot("demo", "records", records_body(["A"], [["2"]]))},
    )
    assert cli.main(["ingest", "--store", str(store), str(first)]) == cli.EXIT_OK
    assert cli.main(["ingest", "--store", str(store), str(second)]) == cli.EXIT_USAGE
    assert "holds bundle 'demo'" in capsys.readouterr().err
    again = cli.main(["ingest", "--store", str(store), str(first)])
    assert again == cli.EXIT_OK, "the same bundle again is fine"


def test_describe_reports_the_version_the_bundle_the_files_and_the_rows(tmp_path: Path, capsys):
    store = tmp_path / "s.duckdb"
    cli.main(["ingest", "--store", str(store), str(demo_bundle(tmp_path))])
    capsys.readouterr()
    status = cli.main(["describe", "--store", str(store)])
    assert status == cli.EXIT_OK
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("schema version ")
    assert lines[1] == "clusters demo"
    assert lines[2] == "slurm versions slurm 26.05.4"
    assert lines[3].startswith("bundle demo ok files=1 captured=2027-01-15T08:00:00Z..")
    assert lines[4] == (
        "source demo files=1 captured=2027-01-15T08:00:00Z..2027-01-15T08:00:00Z ok:1"
    )
    assert lines[5] == "issues unknown_source:1"
    assert "rows raw.demo 1" in lines
    status = cli.main(["describe", "--store", str(store), "--json"])
    info = json.loads(capsys.readouterr().out)
    assert status == cli.EXIT_OK
    assert set(info) == {
        "schema_version",
        "clusters",
        "slurm_versions",
        "bundles",
        "files",
        "issues",
        "rows",
    }
    assert info["clusters"] == ["demo"]
    assert info["rows"]["raw.demo"] == 1
    # the store is still readable by another connection: describe held no write lock
    duckdb.connect(str(store), read_only=True).close()


def test_describe_without_a_store_is_a_usage_error(tmp_path: Path, capsys):
    assert cli.main(["describe", "--store", str(tmp_path / "none.duckdb")]) == cli.EXIT_USAGE
    assert "no store at" in capsys.readouterr().err


def test_rebuild_rewrites_core_and_records_its_run(tmp_path: Path, capsys):
    store = tmp_path / "s.duckdb"
    cli.main(["ingest", "--store", str(store), str(demo_bundle(tmp_path))])
    capsys.readouterr()
    status = cli.main(["rebuild", "--store", str(store)])
    assert status == cli.EXIT_OK
    assert capsys.readouterr().out == "ok demo-20270115T080000Z.txt.gz rows=0 issues=-\n"
    connection = duckdb.connect(str(store), read_only=True)
    assert connection.execute(
        "SELECT subcommand, outcome FROM meta.ingest_run ORDER BY run_id"
    ).fetchall() == [("ingest", "ok"), ("rebuild", "ok")]
    assert (
        connection.execute(
            "SELECT count(*) FROM duckdb_views() WHERE schema_name = 'core'"
        ).fetchall()[0][0]
        > 40
    )
    assert cli.main(["rebuild", "--store", str(tmp_path / "none.duckdb")]) == cli.EXIT_USAGE
