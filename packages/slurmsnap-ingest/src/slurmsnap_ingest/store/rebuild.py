"""Rebuilds ``core`` from ``raw`` and ``meta``, for ``slurmsnap-ingest rebuild``.

``raw`` keeps every byte of every body, and ``meta.header_line`` every header line. So a file
can be put back together exactly as it was read (implementation-plan.md §8.6), and the body
readers and source modules can run on it as on a fresh file. That is what a rebuild does: it
drops ``core``, runs the ``core`` migrations again at the code's schema version, and rewrites
the ``core`` rows of every usable file. The ``meta.parse_issue`` rows the source modules raised
are written again under the rebuild's run; the reader and writer issues stay.

The same reconstruction serves the integration test that checks the ``raw`` round trip
(AGENTS.md §5.5).

One limit: a records file with an unsplittable stretch (``raw.unsplittable_record``) is put
back without that stretch, so its records are numbered without it. Such a stretch gives no
``core`` row anyway.
"""

from __future__ import annotations

import json

import duckdb

from slurmsnap_ingest.bodies.records import FIELD_SEPARATOR, RECORD_TERMINATOR
from slurmsnap_ingest.store.writer import FileReport, Writer, raw_column_name, raw_records_table


def rebuild_body(connection: duckdb.DuckDBPyConnection, file_id: int) -> bytes:
    """Put a file's body back together from ``raw`` and ``meta``.

    Args:
        connection: an open connection.
        file_id: the file.

    Returns:
        The body bytes: for a records file, the header row and the records with the contract's
        separators; for a text file, its lines; for a JSON file, the document with its items,
        written compactly.

    Raises:
        ValueError: the file has no ``meta.source_file`` row.
    """
    row = connection.execute(
        "SELECT source, format FROM meta.source_file WHERE file_id = ?", [file_id]
    ).fetchone()
    if row is None:
        raise ValueError(f"no file {file_id} in meta.source_file")
    source, body_format = row
    if body_format == "records":
        fields = [
            name
            for (name,) in connection.execute(
                "SELECT name FROM meta.source_field WHERE file_id = ? AND field_kind = 'field' "
                "ORDER BY position",
                [file_id],
            ).fetchall()
        ]
        columns = ", ".join(f'"{raw_column_name(field)}"' for field in fields)
        records = connection.execute(
            f"SELECT {columns} FROM {raw_records_table(source)} "
            "WHERE file_id = ? ORDER BY record_no",
            [file_id],
        ).fetchall()
        rows = [fields, *records]
        return b"".join(
            FIELD_SEPARATOR.join(value.encode("utf-8") for value in values) + RECORD_TERMINATOR
            for values in rows
        )
    if body_format == "text":
        lines = connection.execute(
            "SELECT line FROM raw.text_line WHERE file_id = ? ORDER BY line_no", [file_id]
        ).fetchall()
        return "".join(f"{line}\n" for (line,) in lines).encode("utf-8")
    document_row = connection.execute(
        "SELECT collection, document FROM raw.json_doc WHERE file_id = ?", [file_id]
    ).fetchone()
    if document_row is None:
        return b""
    collection, document = document_row
    rebuilt = json.loads(document)
    rebuilt[collection] = [
        json.loads(item)
        for (item,) in connection.execute(
            "SELECT item FROM raw.json_item WHERE file_id = ? ORDER BY item_no", [file_id]
        ).fetchall()
    ]
    return json.dumps(rebuilt, separators=(",", ":")).encode("utf-8")


def rebuild_file(connection: duckdb.DuckDBPyConnection, file_id: int) -> bytes:
    """Put a whole decompressed file back together: its header lines, then its body.

    Args:
        connection: an open connection.
        file_id: the file.

    Returns:
        The bytes ``parse_header`` and the body readers take.
    """
    header = "".join(
        f"{text}\n"
        for (text,) in connection.execute(
            "SELECT text FROM meta.header_line WHERE file_id = ? ORDER BY line_no", [file_id]
        ).fetchall()
    )
    return header.encode("utf-8") + rebuild_body(connection, file_id)


def rebuild_core(writer: Writer) -> list[FileReport]:
    """Drop and recreate ``core``, then rewrite the ``core`` rows of every usable file.

    Args:
        writer: the writer of this run, with the connection to the store.

    Returns:
        One report per file rewritten, in ``file_id`` order.
    """
    writer.reset_core()
    file_ids = [
        int(file_id)
        for (file_id,) in writer.connection.execute(
            "SELECT file_id FROM meta.source_file WHERE ingest_status IN ('ok', 'partial') "
            "ORDER BY file_id"
        ).fetchall()
    ]
    reports: list[FileReport] = []
    for file_id in file_ids:
        reports.append(writer.rewrite_core(file_id, rebuild_file(writer.connection, file_id)))
    return reports
