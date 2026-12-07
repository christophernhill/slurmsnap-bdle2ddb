"""The handover document is assembled from parts and generated blocks, each placed exactly once."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from slurmsnap_ingest.store.ddl import declared_tables
from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.store_contents_doc import (
    generated_blocks,
    render_store_contents,
    replace_markers,
)
from slurmsnap_ingest.store.views import declared_views

EXAMPLE_JSON = {
    "schema_version": "1.7",
    "clusters": ["demo"],
    "slurm_versions": ["slurm 26.05.4"],
    "bundles": [
        {
            "name": "demo",
            "origin": "/home/someone/demo",
            "status": "ok",
            "first_captured_at": "2027-01-15T08:00:00Z",
            "last_captured_at": "2027-01-15T08:00:05Z",
            "files": 2,
        }
    ],
    "files": [
        {
            "source": "squeue",
            "files": 2,
            "first_captured_at": "2027-01-15T08:00:00Z",
            "last_captured_at": "2027-01-15T08:00:05Z",
            "statuses": {"ok": 2},
        }
    ],
    "issues": {},
    "rows": {"core.squeue_job": 3, "raw.squeue": 3},
}


def example_json(tmp_path: Path) -> Path:
    path = tmp_path / "example_store.json"
    path.write_text(json.dumps(EXAMPLE_JSON), encoding="utf-8")
    return path


def all_markers(example: Path) -> str:
    tables = declared_tables()
    names = generated_blocks(tables, declared_views(tables), example).keys()
    return "\n".join(f"<!-- generated: {name} -->" for name in names)


def test_every_block_is_placed_once_and_repo_only_comments_are_not_shipped(tmp_path: Path):
    parts = tmp_path / "parts"
    parts.mkdir()
    example = example_json(tmp_path)
    (parts / "00_all.md").write_text(
        "<!-- a note for the repository's reader -->\n# Title\n\n" + all_markers(example) + "\n",
        encoding="utf-8",
    )
    tables = declared_tables()
    text = render_store_contents(parts, example, tables, declared_views(tables))
    assert text.startswith("# Title\n")
    assert "<!--" not in text
    assert "/home/someone" not in text, "the origin path is local and must not ship"
    assert "`core.squeue_job` | 3" in text
    assert "schema version **" in text


def test_an_unknown_marker_is_an_error():
    with pytest.raises(ValueError, match="no generated block named 'nope'"):
        replace_markers("<!-- generated: nope -->", {"ok": ["x"]}, set())


def test_a_block_placed_twice_or_never_is_an_error(tmp_path: Path):
    used: set[str] = set()
    replace_markers("<!-- generated: ok -->", {"ok": ["x"]}, used)
    with pytest.raises(ValueError, match="placed twice"):
        replace_markers("<!-- generated: ok -->", {"ok": ["x"]}, used)
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "00_short.md").write_text("# Only a title\n", encoding="utf-8")
    tables = declared_tables()
    with pytest.raises(ValueError, match="placed by no part"):
        render_store_contents(parts, example_json(tmp_path), tables, declared_views(tables))


def test_every_fixed_meta_and_raw_column_has_a_comment():
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    missing = connection.execute(
        "SELECT schema_name || '.' || table_name || '.' || column_name FROM duckdb_columns() "
        "WHERE schema_name IN ('meta', 'raw') AND comment IS NULL ORDER BY 1"
    ).fetchall()
    assert missing == [], "add a COMMENT ON COLUMN in a migration"
    assert connection.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE schema_name IN ('meta', 'raw') "
        "AND comment IS NULL"
    ).fetchall() == [(0,)]
