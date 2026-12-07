"""The migrations match the declarations, the catalog is complete, and the schema doc is current."""

from __future__ import annotations

from pathlib import Path

import duckdb

from slurmsnap_common.store import SCHEMA_VERSION, store_version
from slurmsnap_ingest.columns import Column, Table, provenance_columns
from slurmsnap_ingest.store.ddl import (
    catalog_sql,
    create_table_sql,
    declared_tables,
    missing_tables,
    sql_literal,
)
from slurmsnap_ingest.store.migrate import apply_migrations, load_migrations
from slurmsnap_ingest.store.schema_doc import render_issues_doc, render_schema_doc
from slurmsnap_ingest.store.store_contents_doc import (
    EXAMPLE_STORE_JSON_NAME,
    PARTS_DIR_NAME,
    render_store_contents,
)
from slurmsnap_ingest.store.views import declared_views, missing_views

ROOT = Path(__file__).resolve().parents[2]


def migrated() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    return connection


def test_the_migrations_create_exactly_the_declared_columns():
    connection = migrated()
    assert missing_tables(connection, declared_tables()) == [], "a declared table has no migration"
    for table in declared_tables():
        schema, name = table.name.split(".", 1)
        actual = connection.execute(
            "SELECT column_name, data_type, is_nullable FROM duckdb_columns() "
            "WHERE schema_name = ? AND table_name = ? ORDER BY column_index",
            [schema, name],
        ).fetchall()
        assert [(r[0], r[1], bool(r[2])) for r in actual] == [
            (c.name, c.type, c.nullable) for c in table.columns
        ], table.name


def test_the_last_migration_sets_the_code_version():
    last = load_migrations()[-1]
    assert (last.major, last.minor) == SCHEMA_VERSION
    assert store_version(migrated()) == SCHEMA_VERSION


def test_every_core_column_and_table_has_a_catalog_row():
    connection = migrated()
    for table in declared_tables():
        (table_rows,) = connection.execute(
            "SELECT count(*) FROM meta.table_catalog WHERE table_name = ?", [table.name]
        ).fetchone() or (0,)
        assert table_rows == 1, table.name
        catalogued = connection.execute(
            "SELECT column_name, data_type, is_nullable FROM meta.column_catalog "
            "WHERE table_name = ? ORDER BY column_no",
            [table.name],
        ).fetchall()
        assert catalogued == [(c.name, c.type, c.nullable) for c in table.columns], table.name
    kinds = connection.execute(
        "SELECT enum_values FROM meta.column_catalog "
        "WHERE table_name = 'core.scontrol_reservation_access' AND column_name = 'kind'"
    ).fetchall()
    assert kinds == [(["user", "account", "group"],)]


def test_the_schema_document_is_current():
    tables = declared_tables()
    assert (ROOT / "docs" / "schema.md").read_text(encoding="utf-8") == render_schema_doc(
        tables, declared_views(tables)
    ), "run: uv run python -m slurmsnap_ingest.store.ddl --schema-doc docs/schema.md"


def test_the_issues_document_is_current():
    assert (ROOT / "docs" / "issues.md").read_text(encoding="utf-8") == render_issues_doc(), (
        "run: uv run python -m slurmsnap_ingest.store.ddl --issues-doc docs/issues.md"
    )


def test_the_store_contents_document_is_current():
    tables = declared_tables()
    parts = ROOT / "docs" / PARTS_DIR_NAME
    assert (ROOT / "docs" / "STORE_CONTENTS.md").read_text(
        encoding="utf-8"
    ) == render_store_contents(
        parts, parts / EXAMPLE_STORE_JSON_NAME, tables, declared_views(tables)
    ), "run: uv run python -m slurmsnap_ingest.store.ddl --store-contents docs/STORE_CONTENTS.md"


def test_every_view_exists_with_a_catalog_row_and_its_tables_columns():
    connection = migrated()
    views = declared_views(declared_tables())
    assert len(views) == len(declared_tables()) + 2
    assert missing_views(connection, views) == [], "a declared view has no migration"
    for view in views:
        schema, name = view.name.split(".", 1)
        view_columns = [
            r[0]
            for r in connection.execute(
                "SELECT column_name FROM duckdb_columns() WHERE schema_name = ? "
                "AND table_name = ? ORDER BY column_index",
                [schema, name],
            ).fetchall()
        ]
        assert view_columns == [c.name for c in view.base.columns], view.name
        assert connection.execute(
            "SELECT is_view, source, key_columns, parent_table FROM meta.table_catalog "
            "WHERE table_name = ?",
            [view.name],
        ).fetchall() == [(True, view.base.source, list(view.key), view.base.name)], view.name


def test_create_table_and_catalog_sql_for_a_small_table():
    table = Table(
        name="core.demo",
        source="squeue",
        grain="one per thing",
        key=("thing",),
        position_column="record_no",
        description="A demo.",
        columns=provenance_columns("record_no")
        + (
            Column(
                "thing",
                "VARCHAR",
                "The thing's name; it's quoted.",
                source="Thing",
                nullable=False,
                enum_values=("a", "b"),
            ),
        ),
    )
    ddl = create_table_sql(table)
    assert ddl.startswith("CREATE TABLE core.demo (")
    assert '"thing" VARCHAR NOT NULL' in ddl
    assert 'PRIMARY KEY ("file_id", "thing")' in ddl
    catalog = catalog_sql(table, "0009_demo")
    assert "INSERT INTO meta.table_catalog VALUES ('core.demo', FALSE, 'squeue'" in catalog
    assert "'The thing''s name; it''s quoted.'" in catalog
    assert "['a', 'b']" in catalog
    assert sql_literal(None) == "NULL" and sql_literal(True) == "TRUE" and sql_literal(3) == "3"
