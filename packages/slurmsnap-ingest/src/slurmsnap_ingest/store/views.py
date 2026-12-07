"""The views of schema ``core``: ``latest_<table>`` for every table, and the two sacct dedup views.

The design is plans/tables/views.md. A view is a mechanical convenience (AGENTS.md §5.6): it
selects rows of exactly one ``core`` table, adds no column and computes nothing. The views are
generated here from the ``Table`` declarations, so a new ``core`` table gets its ``latest_`` view
in the same migration. ``store/ddl.py`` writes the DDL into the migration; nobody writes a view
by hand.

Both kinds pick "the newest usable file": ``ingest_status`` ``ok`` or ``partial`` and
``exit_status`` 0, ordered by ``captured_at`` then ``file_id``. ``latest_<table>`` applies the
rule once per cluster and takes every row of the file it picks. The dedup views apply it once
per job or step and take that one row (D-025).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import duckdb

from slurmsnap_common.store import (
    CORE,
    LATEST_VIEW_PREFIX,
    SACCT_JOB_DEDUP_VIEW,
    SACCT_STEP_DEDUP_VIEW,
)
from slurmsnap_ingest.columns import Table
from slurmsnap_ingest.store.literals import sql_literal

#: The ``meta.source_file`` rows the views read from (plans/tables/views.md).
USABLE_FILE_CONDITION = "ingest_status IN ('ok', 'partial') AND exit_status = 0"

#: The dedup views: name → (base table, the key they keep one row per).
DEDUP_KEYS: dict[str, tuple[str, tuple[str, ...]]] = {
    SACCT_JOB_DEDUP_VIEW: (f"{CORE}.sacct_job", ("cluster", "job_ref", "submit_at")),
    SACCT_STEP_DEDUP_VIEW: (
        f"{CORE}.sacct_step",
        ("cluster", "job_ref", "step_name", "submit_at"),
    ),
}


@dataclass(frozen=True)
class View:
    """One view of schema ``core``.

    Attributes:
        name: schema-qualified, for example ``core.latest_squeue_job``.
        base: the one table the view reads.
        kind: ``latest`` or ``dedup``.
        key: the columns that are unique in the view, for ``meta.table_catalog``.
        grain: what one row is.
        description: one or two sentences, for the catalog and the schema document.
    """

    name: str
    base: Table
    kind: str
    key: tuple[str, ...]
    grain: str
    description: str


def latest_view(table: Table) -> View:
    """Declare the ``latest_`` view of one table.

    Args:
        table: the table.

    Returns:
        The view: the table's rows from each cluster's newest usable file of its source.
    """
    short_name = table.name.split(".", 1)[1]
    return View(
        name=f"{CORE}.{LATEST_VIEW_PREFIX}{short_name}",
        base=table,
        kind="latest",
        key=(*table.key, "cluster"),
        grain=f"{table.grain}, from each cluster's newest usable file",
        description=(
            f"The rows of {table.name} that belong to each cluster's newest usable file of "
            f"source {table.source}: ingest_status ok or partial, exit_status 0, the greatest "
            "captured_at, then the greatest file_id. Every column of the table, unchanged."
        ),
    )


def dedup_view(name: str, base: Table, key: tuple[str, ...]) -> View:
    """Declare a dedup view: one row per key across the overlapping windows of a source.

    Args:
        name: the view's schema-qualified name.
        base: the table it reads.
        key: the columns the view keeps one row per.

    Returns:
        The view.
    """
    what = "job" if base.name.endswith("_job") else "step"
    return View(
        name=name,
        base=base,
        kind="dedup",
        key=key,
        grain=f"one per {what} across overlapping sacct windows",
        description=(
            f"For each ({', '.join(key)}), the {base.name} row from the newest usable file that "
            f"holds it (D-025). sacct windows overlap, so a {what} appears in several files; "
            "this view takes the newest row. Every column of the table, unchanged."
        ),
    )


def declared_views(tables: Sequence[Table]) -> list[View]:
    """List every view the declarations call for.

    Args:
        tables: the declared ``core`` tables.

    Returns:
        One ``latest_`` view per table, in table order, then the dedup views whose base table
        is among ``tables``.
    """
    views = [latest_view(table) for table in tables]
    by_name = {table.name: table for table in tables}
    for name, (base_name, key) in DEDUP_KEYS.items():
        if base_name in by_name:
            views.append(dedup_view(name, by_name[base_name], key))
    return views


def view_sql(view: View) -> str:
    """Write the ``CREATE VIEW`` statement of one view (plans/tables/views.md §5).

    Args:
        view: the view.

    Returns:
        The statement.
    """
    if view.kind == "latest":
        return (
            f"CREATE VIEW {view.name} AS\n"
            "WITH chosen AS (\n"
            "    SELECT file_id\n"
            "    FROM (\n"
            "        SELECT file_id,\n"
            "               row_number() OVER (PARTITION BY cluster\n"
            "                                  ORDER BY captured_at DESC, file_id DESC) AS newest\n"
            "        FROM meta.source_file\n"
            f"        WHERE source = {sql_literal(view.base.source)}\n"
            f"          AND {USABLE_FILE_CONDITION}\n"
            "    )\n"
            "    WHERE newest = 1\n"
            ")\n"
            "SELECT t.*\n"
            f"FROM {view.base.name} AS t\n"
            "JOIN chosen USING (file_id);"
        )
    partition = ", ".join(f"t.{column}" for column in view.key)
    return (
        f"CREATE VIEW {view.name} AS\n"
        "WITH ranked AS (\n"
        "    SELECT t.*,\n"
        f"           row_number() OVER (PARTITION BY {partition}\n"
        "                              ORDER BY t.captured_at DESC, t.file_id DESC) AS newest\n"
        f"    FROM {view.base.name} AS t\n"
        "    JOIN meta.source_file AS f USING (file_id)\n"
        f"    WHERE f.{USABLE_FILE_CONDITION.replace(' AND ', ' AND f.')}\n"
        ")\n"
        "SELECT * EXCLUDE (newest)\n"
        "FROM ranked\n"
        "WHERE newest = 1;"
    )


def view_catalog_sql(view: View, migration: str) -> str:
    """Write the ``meta.table_catalog`` row of one view.

    Args:
        view: the view.
        migration: the name of the migration that creates it.

    Returns:
        One ``INSERT`` statement. A view has no column catalog of its own: its columns are its
        base table's.
    """
    row = [
        view.name,
        True,
        view.base.source,
        view.grain,
        list(view.key),
        None,
        view.base.name,
        None,
        view.description,
        migration,
    ]
    return "INSERT INTO meta.table_catalog VALUES (" + ", ".join(map(sql_literal, row)) + ");"


def missing_views(connection: duckdb.DuckDBPyConnection, views: Sequence[View]) -> list[View]:
    """Find the declared views that a store does not have yet.

    Args:
        connection: a connection to a store at the current migrations.
        views: the declared views.

    Returns:
        The views with no row in ``duckdb_views()``.
    """
    existing = {
        f"{schema}.{name}"
        for schema, name in connection.execute(
            "SELECT schema_name, view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    }
    return [view for view in views if view.name not in existing]
