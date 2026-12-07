"""Reads a store's ``meta`` schema for ``slurmsnap-ingest describe``.

The command says what a store holds: the schema version, the bundle, the files per source with
their capture window, the issue totals by code, and the row count of every table. It reads
``meta`` and the table counts, and writes nothing. The CLI prints the result as text or as JSON.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import duckdb

from slurmsnap_common.store import store_version


def describe_store(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Collect what a store holds.

    Args:
        connection: an open connection, read-only is enough.

    Returns:
        A mapping with ``schema_version``, ``clusters`` and ``slurm_versions`` (the distinct
        values over the files), ``bundles``, ``files`` (one entry per source), ``issues``
        (code → count) and ``rows`` (table → count, for every ``raw`` and ``core`` table).
        Times are ISO 8601 strings in UTC.
    """
    major, minor = store_version(connection)
    clusters = [
        cluster
        for (cluster,) in connection.execute(
            "SELECT DISTINCT cluster FROM meta.source_file WHERE cluster IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    slurm_versions = [
        version
        for (version,) in connection.execute(
            "SELECT DISTINCT slurm_version FROM meta.source_file WHERE slurm_version IS NOT NULL "
            "ORDER BY 1"
        ).fetchall()
    ]
    bundles = [
        {
            "name": name,
            "origin": origin,
            "status": status,
            "first_captured_at": _iso(first),
            "last_captured_at": _iso(last),
            "files": files,
        }
        for name, origin, status, first, last, files in connection.execute(
            "SELECT b.name, b.origin, b.status, b.first_captured_at, b.last_captured_at, "
            "(SELECT count(*) FROM meta.bundle_file bf WHERE bf.bundle_id = b.bundle_id) "
            "FROM meta.bundle b ORDER BY b.bundle_id"
        ).fetchall()
    ]
    files = [
        {
            "source": source,
            "files": count,
            "first_captured_at": _iso(first),
            "last_captured_at": _iso(last),
            "statuses": dict(
                connection.execute(
                    "SELECT ingest_status, count(*) FROM meta.source_file WHERE source = ? "
                    "GROUP BY 1 ORDER BY 1",
                    [source],
                ).fetchall()
            ),
        }
        for source, count, first, last in connection.execute(
            "SELECT source, count(*), min(captured_at), max(captured_at) FROM meta.source_file "
            "GROUP BY 1 ORDER BY 1"
        ).fetchall()
    ]
    issues = dict(
        connection.execute(
            "SELECT code, count(*) FROM meta.parse_issue GROUP BY 1 ORDER BY 1"
        ).fetchall()
    )
    tables = [
        f"{schema}.{name}"
        for schema, name in connection.execute(
            "SELECT schema_name, table_name FROM duckdb_tables() "
            "WHERE schema_name IN ('raw', 'core') ORDER BY 1, 2"
        ).fetchall()
    ]
    rows = {
        table: int((connection.execute(f"SELECT count(*) FROM {table}").fetchone() or (0,))[0])
        for table in tables
    }
    return {
        "schema_version": f"{major}.{minor}",
        "clusters": clusters,
        "slurm_versions": slurm_versions,
        "bundles": bundles,
        "files": files,
        "issues": issues,
        "rows": rows,
    }


def format_describe(info: dict[str, Any]) -> str:
    """Lay out ``describe_store``'s result as text, one fact per line.

    Args:
        info: the mapping ``describe_store`` returns.

    Returns:
        The text, ending with a newline.
    """
    lines = [
        f"schema version {info['schema_version']}",
        "clusters " + (",".join(info["clusters"]) or "-"),
        "slurm versions " + (",".join(info["slurm_versions"]) or "-"),
    ]
    for bundle in info["bundles"]:
        lines.append(
            f"bundle {bundle['name']} {bundle['status']} files={bundle['files']} "
            f"captured={bundle['first_captured_at']}..{bundle['last_captured_at']} "
            f"origin={bundle['origin']}"
        )
    for entry in info["files"]:
        statuses = ",".join(f"{status}:{n}" for status, n in entry["statuses"].items())
        lines.append(
            f"source {entry['source']} files={entry['files']} "
            f"captured={entry['first_captured_at']}..{entry['last_captured_at']} {statuses}"
        )
    issues = ",".join(f"{code}:{n}" for code, n in info["issues"].items()) or "-"
    lines.append(f"issues {issues}")
    for table, count in info["rows"].items():
        lines.append(f"rows {table} {count}")
    return "\n".join(lines) + "\n"


def _iso(moment: datetime | None) -> str | None:
    """Write a UTC time as ISO 8601 with a ``Z``.

    Args:
        moment: the time, naive UTC as the store holds it, or None.

    Returns:
        The string, or None.
    """
    return None if moment is None else moment.isoformat(timespec="seconds") + "Z"
