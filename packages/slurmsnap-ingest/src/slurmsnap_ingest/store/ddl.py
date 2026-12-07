"""Generates SQL from the ``Table`` declarations: the DDL and the catalog rows.

The declarations in the source modules are the one home of the ``core`` schema (D-017). This
module turns them into ``CREATE TABLE`` statements and into the ``INSERT`` rows of
``meta.table_catalog`` and ``meta.column_catalog``. A developer runs it to write a new migration
file (implementation-plan.md §8.2):

    uv run python -m slurmsnap_ingest.store.ddl --new-migration <slug> --version 1.1 --note "..."

It compares the declared tables with a database built from the existing migrations, and
writes the tables that are missing. A declared table that exists with different columns needs a
hand-written ``ALTER`` migration; the command says so and stops.

A table that is missing brings its ``latest_`` view with it, and a dedup view that is missing is
written too (``store/views.py``), so one migration creates a table and its views together.

The same module writes the generated documents:

    uv run python -m slurmsnap_ingest.store.ddl --schema-doc docs/schema.md
    uv run python -m slurmsnap_ingest.store.ddl --issues-doc docs/issues.md
    uv run python -m slurmsnap_ingest.store.ddl --store-contents docs/STORE_CONTENTS.md

The last one assembles the handover document from the hand-written parts in
``docs/store_contents/`` and the generated blocks (``store/store_contents_doc.py``).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

import duckdb

from slurmsnap_ingest.columns import Table
from slurmsnap_ingest.sources import SOURCES
from slurmsnap_ingest.store.literals import sql_literal
from slurmsnap_ingest.store.migrate import apply_migrations, load_migrations, migration_path
from slurmsnap_ingest.store.schema_doc import render_issues_doc, render_schema_doc
from slurmsnap_ingest.store.store_contents_doc import (
    EXAMPLE_STORE_JSON_NAME,
    PARTS_DIR_NAME,
    render_store_contents,
)
from slurmsnap_ingest.store.views import declared_views, missing_views, view_catalog_sql, view_sql


def declared_tables() -> list[Table]:
    """List every ``core`` table the source modules declare.

    Returns:
        The tables, in the order of ``SOURCES`` and of each source's ``tables``.
    """
    return [table for source in SOURCES.values() for table in source.tables]


def create_table_sql(table: Table) -> str:
    """Write the ``CREATE TABLE`` statement of one declared table.

    Args:
        table: the table.

    Returns:
        The statement, with the columns in declaration order and the key as the primary key.
    """
    lines = []
    for column in table.columns:
        nullable = "" if column.nullable else " NOT NULL"
        lines.append(f'    "{column.name}" {column.type}{nullable}')
    key = ", ".join(f'"{name}"' for name in ("file_id", *table.key))
    lines.append(f"    PRIMARY KEY ({key})")
    return f"CREATE TABLE {table.name} (\n" + ",\n".join(lines) + "\n);"


def catalog_sql(table: Table, migration: str) -> str:
    """Write the catalog rows of one declared table.

    Args:
        table: the table.
        migration: the name of the migration that creates it.

    Returns:
        One ``INSERT`` into ``meta.table_catalog`` and one into ``meta.column_catalog``.
    """
    table_row = [
        table.name,
        False,
        table.source,
        table.grain,
        list(table.key),
        table.position_column,
        table.parent.name if table.parent else None,
        table.shape,
        table.description,
        migration,
    ]
    statements = [
        "INSERT INTO meta.table_catalog VALUES ("
        + ", ".join(sql_literal(v) for v in table_row)
        + ");"
    ]
    column_rows = []
    for number, column in enumerate(table.columns, 1):
        column_rows.append(
            "    ("
            + ", ".join(
                sql_literal(v)
                for v in (
                    table.name,
                    column.name,
                    number,
                    column.type,
                    column.nullable,
                    column.source_kind,
                    column.source,
                    column.unit,
                    column.null_means,
                    column.description,
                    column.multiline,
                    column.optional,
                    column.paired_with,
                    list(column.enum_values) if column.enum_values else None,
                    migration,
                )
            )
            + ")"
        )
    statements.append("INSERT INTO meta.column_catalog VALUES\n" + ",\n".join(column_rows) + ";")
    return "\n".join(statements)


def missing_tables(connection: duckdb.DuckDBPyConnection, tables: Sequence[Table]) -> list[Table]:
    """Find the declared tables that a store does not have yet.

    Args:
        connection: a connection to a store at the current migrations.
        tables: the declared tables.

    Returns:
        The tables with no row in ``duckdb_tables()``.

    Raises:
        ValueError: a declared table exists, but its columns differ from the declaration. That
            needs a hand-written migration.
    """
    missing: list[Table] = []
    for table in tables:
        schema, name = table.name.split(".", 1)
        rows = connection.execute(
            "SELECT column_name, data_type, is_nullable FROM duckdb_columns() "
            "WHERE schema_name = ? AND table_name = ? ORDER BY column_index",
            [schema, name],
        ).fetchall()
        if not rows:
            missing.append(table)
            continue
        declared = [(c.name, c.type, c.nullable) for c in table.columns]
        actual = [(r[0], r[1], bool(r[2])) for r in rows]
        if declared != actual:
            raise ValueError(
                f"{table.name} exists with different columns; write an ALTER migration by hand.\n"
                f"declared: {declared}\nactual:   {actual}"
            )
    return missing


def new_migration(slug: str, version: str, note: str) -> Path:
    """Write the next migration file for the declared tables and views a store does not have yet.

    Args:
        slug: the file's slug, snake_case.
        version: the schema version after the migration, ``major.minor``.
        note: one line on what the migration does.

    Returns:
        The path of the new file.

    Raises:
        ValueError: nothing is missing, so there is nothing to write.
    """
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    tables = declared_tables()
    missing = missing_tables(connection, tables)
    views = missing_views(connection, declared_views(tables))
    if not missing and not views:
        raise ValueError("every declared table and view exists already; nothing to write")
    number = len(load_migrations()) + 1
    name = f"{number:04d}_{slug}"
    parts = [
        f"-- version: {version}",
        f"-- note: {note}",
        "--",
        "-- Generated from the Table declarations by `python -m slurmsnap_ingest.store.ddl`.",
        "-- Do not edit: change the declarations and generate the next migration instead.",
        "",
    ]
    for table in missing:
        parts += [create_table_sql(table), catalog_sql(table, name), ""]
    for view in views:
        parts += [view_sql(view), view_catalog_sql(view, name), ""]
    path = migration_path(name)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def main(argv: Sequence[str] | None = None) -> int:
    """Run the developer commands.

    Args:
        argv: the command-line arguments; ``sys.argv[1:]`` by default.

    Returns:
        The exit status: 0 when done, 1 when nothing was missing or a table differs.
    """
    parser = argparse.ArgumentParser(prog="python -m slurmsnap_ingest.store.ddl")
    parser.add_argument("--new-migration", metavar="SLUG", help="write the next migration file")
    parser.add_argument("--version", help="the schema version after the migration, major.minor")
    parser.add_argument("--note", default="", help="one line on what the migration does")
    parser.add_argument("--schema-doc", metavar="PATH", type=Path, help="write docs/schema.md")
    parser.add_argument("--issues-doc", metavar="PATH", type=Path, help="write docs/issues.md")
    parser.add_argument(
        "--store-contents", metavar="PATH", type=Path, help="write docs/STORE_CONTENTS.md"
    )
    parser.add_argument(
        "--store-contents-parts",
        metavar="DIR",
        type=Path,
        help=f"the hand-written parts; <output dir>/{PARTS_DIR_NAME}/ by default",
    )
    parser.add_argument(
        "--example-store-json",
        metavar="PATH",
        type=Path,
        help=(
            "the describe --json output of the example store; "
            f"<parts dir>/{EXAMPLE_STORE_JSON_NAME} by default"
        ),
    )
    options = parser.parse_args(argv)
    if options.new_migration:
        if not options.version or not re.fullmatch(r"\d+\.\d+", options.version):
            parser.error("--new-migration needs --version major.minor")
        try:
            path = new_migration(options.new_migration, options.version, options.note)
        except ValueError as err:
            print(err, file=sys.stderr)
            return 1
        print(f"wrote {path}")
    if options.schema_doc:
        tables = declared_tables()
        options.schema_doc.write_text(
            render_schema_doc(tables, declared_views(tables)), encoding="utf-8"
        )
        print(f"wrote {options.schema_doc}")
    if options.issues_doc:
        options.issues_doc.write_text(render_issues_doc(), encoding="utf-8")
        print(f"wrote {options.issues_doc}")
    if options.store_contents:
        parts = options.store_contents_parts or options.store_contents.parent / PARTS_DIR_NAME
        example = options.example_store_json or parts / EXAMPLE_STORE_JSON_NAME
        tables = declared_tables()
        options.store_contents.write_text(
            render_store_contents(parts, example, tables, declared_views(tables)),
            encoding="utf-8",
        )
        print(f"wrote {options.store_contents}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
