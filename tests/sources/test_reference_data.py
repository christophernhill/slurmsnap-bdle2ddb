"""Every reference case gives the expected core rows and raises exactly the expected issues."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from slurmsnap_ingest.store.ddl import create_table_sql, declared_tables, missing_tables
from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.writer import Writer
from tests.make_snapshot import (
    json_body,
    make_bundle,
    make_snapshot,
    records_body,
    snapshot_name,
    text_body,
)

ROOT = Path(__file__).resolve().parents[1] / "reference_data"
CASES = sorted(p for p in ROOT.rglob("*.json"))

#: Issue codes every case may raise without listing them: they come from the test data's shape.
ALWAYS_ALLOWED = {"unknown_header_key"}


def build_body(case_input: dict[str, Any]) -> bytes:
    if "lines" in case_input:
        return text_body(case_input["lines"])
    if "records" in case_input:
        fields = case_input.get("fields") or list(
            dict.fromkeys(k for record in case_input["records"] for k in record)
        )
        return records_body(fields, case_input["records"])
    return json_body(
        case_input["collection"],
        case_input["items"],
        data_parser=case_input.get("data_parser", "data_parser/v0.0.45"),
    )


def expected_value(value: Any) -> Any:
    if isinstance(value, str) and value.endswith("Z") and "T" in value:
        try:
            return (
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                .astimezone(UTC)
                .replace(tzinfo=None)
            )
        except ValueError:
            return value
    return value


@pytest.mark.parametrize("case_path", CASES, ids=[f"{p.parent.name}/{p.stem}" for p in CASES])
def test_reference_case(case_path: Path, tmp_path: Path):
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case_input, expect = case["input"], case["expect"]
    header = case_input.get("header", {})
    content = make_snapshot(
        case_input["source"],
        case_input["format"],
        build_body(case_input),
        captured=header.get("captured", "2027-01-15T08:00:00Z"),
        cluster=header.get("cluster", "demo"),
        # the source-specific lines, such as sprio's names and blanked, in the case's order
        extra_header=[(k, v) for k, v in header.items() if k not in ("captured", "cluster")],
    )
    bundle = make_bundle(
        tmp_path / "case",
        {
            snapshot_name(
                case_input["source"], header.get("captured", "2027-01-15T08:00:00Z")
            ): content
        },
    )
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    # A declared table whose migration is not generated yet is created here, so that a source
    # module can be tested while it is written. tests/store/test_ddl.py fails until the
    # migration exists.
    for table in missing_tables(connection, declared_tables()):
        connection.execute(create_table_sql(table))
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[])
    writer.start_run()
    report = writer.ingest_bundle(bundle)
    writer.finish_run()
    (file_report,) = report.files
    assert file_report.status in ("ok", "partial"), dict(file_report.issues)

    for table, rows in expect.items():
        if table == "issues":
            continue
        # rowid is the insertion order: the order the source module yields rows, which is the
        # order the case files list them in
        actual = connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
        names = [d[0] for d in connection.description or []]
        actual_rows = [dict(zip(names, row, strict=True)) for row in actual]
        assert len(actual_rows) == len(rows), (
            f"{table}: {len(actual_rows)} rows, expected {len(rows)}"
        )
        for expected, got in zip(rows, actual_rows, strict=True):
            for column, value in expected.items():
                assert got[column] == expected_value(value), f"{table}.{column}"

    expected_issues = sorted(expect.get("issues", []))
    actual_issues = sorted(
        code
        for (code,) in connection.execute(
            "SELECT code FROM meta.parse_issue WHERE file_id = ?", [file_report.file_id]
        ).fetchall()
        if code not in ALWAYS_ALLOWED
    )
    assert actual_issues == expected_issues
