"""Writes a snapshot bundle into its store. One transaction per file. Every oddity recorded.

What happens to one file is implementation-plan.md §2.3. The store mechanics are §8. In short:

- A file is identified by its SHA-256 and written once.
- Its header goes to ``meta``. Its body goes to ``raw``, in bulk. Its issues go to
  ``meta.parse_issue``.
- An exception rolls the file back. A second, small transaction then records the file as
  ``failed``. So a failure is visible, and the next ingest retries the file.
- A bundle is a named group of files, linked through ``meta.bundle_file``. A run of the tool
  is a row of ``meta.ingest_run``.
- A store holds one bundle (D-028). The same bundle again writes nothing. A different bundle
  is refused.

This module and ``slurmsnap_common.store`` are the only ones that import DuckDB. The ``core``
rows arrive with the source modules in milestone M3. In M1 every known source goes to ``meta``
and ``raw`` only.
"""

from __future__ import annotations

import json
import re
import shlex
import traceback
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow

from slurmsnap_ingest.bodies.jsondoc import JsonDoc, read_json
from slurmsnap_ingest.bodies.records import RecordsBody, read_records
from slurmsnap_ingest.bodies.text import ConfigBody, TextObject, read_config, read_text
from slurmsnap_ingest.bundle import SnapshotFile, bundle_name, find_files
from slurmsnap_ingest.columns import Table
from slurmsnap_ingest.header import Header, parse_header, stamp_of
from slurmsnap_ingest.issues import ISSUE_CODES, Issue
from slurmsnap_ingest.sources import FORMATS, SOURCES
from slurmsnap_ingest.sources.source import FileContext, Source
from slurmsnap_ingest.store.migrate import apply_migrations, load_migrations

#: The source whose text body uses the config layout rather than objects (AGENTS.md §4.5).
CONFIG_SOURCE = "scontrol-config"

#: The issue codes a rebuild writes again: the ones the source modules raise.
SOURCE_MODULE_CODES = [
    code.code for code in ISSUE_CODES.values() if code.raised_by == "source module"
]
CONFIG_OBJECT_KIND = "config"

#: A config setting's name in ``meta.source_field``: ``<section>/<key>``.
CONFIG_FIELD_NAME = "{section}/{key}"

#: How many rows go into one Arrow block before it is inserted. Measured in M1 on the example
#: bundle: the whole body of the largest file fits in memory, so one block per table per file
#: is the simplest correct choice; the constant exists so that a smaller block is one change.
ROW_BLOCK_SIZE = 500_000

#: The one-letter-after-percent rule for ``raw`` column names (D-024): DuckDB compares
#: identifiers case-insensitively even when quoted, so sprio's ``%A`` and ``%a`` get a suffix.
PERCENT_LETTER = re.compile(r"^%([A-Za-z])$")


@dataclass
class FileReport:
    """What ``ingest_file`` did with one file, for the command's output.

    Attributes:
        name: the file's base name.
        status: ``ok``, ``partial``, ``unsupported``, ``failed`` or ``duplicate``.
        file_id: the file's id in ``meta.source_file``.
        rows: table name → rows written to ``raw``.
        issues: issue code → how many were raised for this file.
    """

    name: str
    status: str
    file_id: int
    rows: dict[str, int] = field(default_factory=dict)
    issues: Counter[str] = field(default_factory=Counter)


@dataclass
class BundleReport:
    """What ``ingest_bundle`` did with one bundle.

    Attributes:
        name: the bundle's name.
        origin: the path as given.
        bundle_id: the bundle's id in ``meta.bundle``.
        files: one report per snapshot file, in name order.
        skipped: issue code → how many files were skipped (``tmp_file``, ``ignored_file``).
    """

    name: str
    origin: str
    bundle_id: int
    files: list[FileReport] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)


class BundleMismatchError(Exception):
    """The store already holds a different bundle. A store holds one (D-028)."""


class Writer:
    """Writes bundles and files into one open store, for one run of the tool.

    Use it like this::

        writer = Writer(connection, tool_version="0.1.0", subcommand="ingest", arguments=[...])
        writer.start_run()
        try:
            report = writer.ingest_bundle(Path("bundle.tgz"))
        finally:
            writer.finish_run()

    Attributes:
        connection: the read-write connection. The migrations must have been applied.
        run_id: the ``meta.ingest_run`` id. ``start_run`` sets it.
    """

    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        *,
        tool_version: str,
        subcommand: str,
        arguments: Sequence[str],
    ) -> None:
        """Prepare a writer for one run.

        Args:
            connection: the read-write connection, already migrated.
            tool_version: the ``slurmsnap-ingest`` package version, for ``meta.ingest_run``.
            subcommand: ``ingest`` or ``rebuild``.
            arguments: the command-line arguments after the subcommand, as typed.
        """
        self.connection = connection
        self.run_id: int = 0
        self._tool_version = tool_version
        self._subcommand = subcommand
        self._arguments = " ".join(shlex.quote(argument) for argument in arguments)
        self._aborted = False

    # ------------------------------------------------------------------ runs

    def start_run(self) -> int:
        """Record the start of the run in ``meta.ingest_run``.

        Returns:
            The new ``run_id``.
        """
        self.run_id = self._next_id("meta.seq_run_id")
        self._run(
            "INSERT INTO meta.ingest_run VALUES (?, ?, NULL, ?, ?, ?, 'running')",
            [self.run_id, _now(), self._tool_version, self._subcommand, self._arguments],
        )
        return self.run_id

    def abort_run(self) -> None:
        """Mark the run as aborted: an exception escaped the per-file handling."""
        self._aborted = True

    def finish_run(self) -> str:
        """Record the end of the run and its outcome.

        Returns:
            The outcome: ``ok``, ``errors`` (a failed or unsupported file, or an error-severity
            issue in this run) or ``aborted``.
        """
        if self._aborted:
            outcome = "aborted"
        else:
            (bad,) = self._one(
                "SELECT (SELECT count(*) FROM meta.source_file WHERE run_id = ? "
                "   AND ingest_status IN ('failed', 'unsupported')) "
                " + (SELECT count(*) FROM meta.parse_issue "
                "    WHERE run_id = ? AND severity = 'error')",
                [self.run_id, self.run_id],
            ) or (0,)
            outcome = "errors" if bad else "ok"
        self._run(
            "UPDATE meta.ingest_run SET finished_at = ?, outcome = ? WHERE run_id = ?",
            [_now(), outcome, self.run_id],
        )
        return outcome

    # ------------------------------------------------------------------ bundles

    def ingest_bundle(self, path: Path, name: str | None = None) -> BundleReport:
        """Ingest every snapshot file of a bundle.

        Args:
            path: a directory, a tarball, or a single snapshot file.
            name: the bundle's name. The path's base name without its suffix by default.

        Returns:
            One report per file, and the files skipped.

        Raises:
            FileNotFoundError: the path does not exist.
            BundleMismatchError: the store already holds a different bundle.
        """
        name = name or bundle_name(path)
        bundle_id = self._find_or_create_bundle(name, str(path))
        report = BundleReport(name, str(path), bundle_id)
        for found in find_files(path):
            if isinstance(found, Issue):
                self._insert_issues([found], bundle_id=bundle_id, file_id=None)
                report.skipped[found.code] += 1
            else:
                report.files.append(self.ingest_file(found, bundle_id))
        self._finish_bundle(bundle_id)
        return report

    def _find_or_create_bundle(self, name: str, origin: str) -> int:
        """Find the bundle row for (name, origin), or create it.

        Args:
            name: the bundle's name.
            origin: the path as given.

        Returns:
            The ``bundle_id``, with the row's status set to ``ingesting``.

        Raises:
            BundleMismatchError: the store already holds a different bundle.
        """
        row = self._one(
            "SELECT bundle_id FROM meta.bundle WHERE name = ? AND origin = ?", [name, origin]
        )
        if row is None:
            other = self._one("SELECT name, origin FROM meta.bundle LIMIT 1")
            if other is not None:
                raise BundleMismatchError(
                    f"the store already holds bundle {other[0]!r} from {other[1]}; a store holds "
                    f"one bundle (D-028), so {name!r} needs its own"
                )
            bundle_id = self._next_id("meta.seq_bundle_id")
            self._run(
                "INSERT INTO meta.bundle VALUES (?, ?, ?, NULL, NULL, 'ingesting')",
                [bundle_id, name, origin],
            )
            return bundle_id
        self._run("UPDATE meta.bundle SET status = 'ingesting' WHERE bundle_id = ?", [row[0]])
        return int(row[0])

    def _finish_bundle(self, bundle_id: int) -> None:
        """Recompute a bundle's capture window and status from its linked files.

        Args:
            bundle_id: the bundle.
        """
        self._run(
            """
            UPDATE meta.bundle SET
                first_captured_at = (SELECT min(f.captured_at) FROM meta.bundle_file bf
                                     JOIN meta.source_file f USING (file_id)
                                     WHERE bf.bundle_id = meta.bundle.bundle_id),
                last_captured_at = (SELECT max(f.captured_at) FROM meta.bundle_file bf
                                    JOIN meta.source_file f USING (file_id)
                                    WHERE bf.bundle_id = meta.bundle.bundle_id),
                status = CASE WHEN EXISTS (SELECT 1 FROM meta.bundle_file bf
                                           JOIN meta.source_file f USING (file_id)
                                           WHERE bf.bundle_id = meta.bundle.bundle_id
                                             AND f.ingest_status = 'failed')
                              THEN 'partial' ELSE 'ok' END
            WHERE bundle_id = ?
            """,
            [bundle_id],
        )

    # ------------------------------------------------------------------ files

    def ingest_file(self, snapshot: SnapshotFile, bundle_id: int) -> FileReport:
        """Write one snapshot file in its own transaction (implementation-plan.md §2.3).

        A file that is already in the store is only linked to the bundle, with a
        ``duplicate_file`` issue. A file whose last attempt failed is retried under the same
        ``file_id``, when the same bytes come again. A corrected file has new bytes. So it is a
        new file, and the failed row stays as the record of the attempt.

        Any exception rolls the transaction back. A second transaction then records the file as
        ``failed`` with an ``ingest_failed`` issue. The exception is not raised again.

        Args:
            snapshot: the file, with its compressed bytes.
            bundle_id: the bundle it arrived in.

        Returns:
            The report for the command's output.
        """
        existing = self._one(
            "SELECT file_id, ingest_status FROM meta.source_file WHERE sha256 = ?",
            [snapshot.sha256],
        )
        if existing is not None and existing[1] != "failed":
            return self._link_duplicate(snapshot, int(existing[0]), bundle_id)
        file_id = int(existing[0]) if existing is not None else self._next_id("meta.seq_file_id")

        self._run("BEGIN")
        try:
            if existing is not None:
                self._forget_failed_attempt(file_id)
            report = self._write_file(snapshot, file_id, bundle_id)
            self._run("COMMIT")
            return report
        except Exception as err:  # every failure must land in the store, whatever it is
            self._run("ROLLBACK")
            return self._record_failure(snapshot, file_id, bundle_id, err, existing is not None)

    def _link_duplicate(self, snapshot: SnapshotFile, file_id: int, bundle_id: int) -> FileReport:
        """Link a file the store already holds to this bundle, and record the duplicate.

        Args:
            snapshot: the file.
            file_id: its existing id.
            bundle_id: the bundle it arrived in now.

        Returns:
            A report with status ``duplicate``.
        """
        self._run("BEGIN")
        self._link_bundle_file(bundle_id, file_id)
        issue = Issue(
            "duplicate_file", f"{snapshot.name} is already in the store as file {file_id}"
        )
        self._insert_issues([issue], bundle_id=bundle_id, file_id=file_id)
        self._run("COMMIT")
        return FileReport(snapshot.name, "duplicate", file_id, issues=Counter({issue.code: 1}))

    def _forget_failed_attempt(self, file_id: int) -> None:
        """Remove what a failed attempt left behind, before retrying the file.

        Args:
            file_id: the file's id, which the retry keeps.
        """
        for table in (
            "meta.header_line",
            "meta.source_field",
            "meta.parse_issue",
            "meta.source_file",
        ):
            self._run(f"DELETE FROM {table} WHERE file_id = ?", [file_id])

    def _write_file(self, snapshot: SnapshotFile, file_id: int, bundle_id: int) -> FileReport:
        """Write a file's header, body and issues, inside the caller's transaction.

        Args:
            snapshot: the file.
            file_id: its id.
            bundle_id: the bundle it arrived in.

        Returns:
            The report.
        """
        data = snapshot.decompress()
        header, issues = parse_header(data)
        if stamp_of(header.captured) != snapshot.stamp:
            issues.append(
                Issue(
                    "stamp_mismatch",
                    f"the file name says {snapshot.stamp}, # captured: says "
                    f"{stamp_of(header.captured)}",
                )
            )
        self._insert_header_lines(file_id, header)

        report = FileReport(snapshot.name, "ok", file_id)
        body = data[header.body_offset :]
        cluster = header.cluster
        data_parser: str | None = None
        item_count: int | None = None
        reader_output: Any = None
        if header.format not in FORMATS:
            issues.append(
                Issue("unsupported_format", f"# format: {header.format!r} is not one of {FORMATS}")
            )
            report.status = "unsupported"
        elif header.format == "records":
            declared = SOURCES.get(snapshot.source)
            records = read_records(
                body, declared.multiline_fields() if declared is not None else None
            )
            issues.extend(records.issues)
            item_count = len(records.records)
            cluster = cluster or _cluster_from_records(records)
            self._write_records(file_id, snapshot.source, records, header, report)
            reader_output = records
        elif header.format == "text":
            item_count, reader_output = self._write_text(
                file_id, snapshot.source, body, issues, report
            )
        else:
            doc, json_issues = read_json(body)
            issues.extend(json_issues)
            data_parser = doc.data_parser
            if doc.collection is not None:
                item_count = len(doc.items)
                cluster = cluster or _cluster_from_json(doc)
                self._write_json(file_id, doc, report)
                reader_output = doc
            else:
                report.status = "unsupported"

        if report.status != "unsupported" and cluster is None:
            issues.append(
                Issue("missing_cluster", "no cluster from the header, the JSON or a Cluster field")
            )
        source = SOURCES.get(snapshot.source)
        if source is None:
            issues.append(Issue("unknown_source", f"no source module for {snapshot.source!r}"))
        elif source.rows is not None and reader_output is not None:
            context = FileContext(file_id, header.captured, cluster, header, body)
            self._write_core(source.tables, source.rows(context, reader_output), report)
            issues.extend(context.issues)

        if report.status == "ok" and any(issue.severity == "error" for issue in issues):
            report.status = "partial"
        self._insert_source_file(
            snapshot, file_id, len(data), header, cluster, data_parser, item_count, report.status
        )
        self._insert_issues(issues, bundle_id=bundle_id, file_id=file_id)
        self._link_bundle_file(bundle_id, file_id)
        report.issues = Counter(issue.code for issue in issues)
        return report

    def _record_failure(
        self, snapshot: SnapshotFile, file_id: int, bundle_id: int, err: Exception, retried: bool
    ) -> FileReport:
        """Record a file whose ingest raised, in a second transaction.

        Args:
            snapshot: the file.
            file_id: its id.
            bundle_id: the bundle it arrived in.
            err: what was raised.
            retried: whether a failed row for this file already existed.

        Returns:
            A report with status ``failed``.
        """
        header: Header | None = None
        decompressed = 0
        try:
            data = snapshot.decompress()
            decompressed = len(data)
            header, _ = parse_header(data)
        except Exception:  # the first failure is the one recorded; this is best effort
            pass
        detail = f"{type(err).__name__}: {err}"
        self._run("BEGIN")
        if retried:
            self._forget_failed_attempt(file_id)
        self._insert_source_file(
            snapshot, file_id, decompressed, header, None, None, None, "failed"
        )
        issue = Issue("ingest_failed", detail)
        self._insert_issues([issue], bundle_id=bundle_id, file_id=file_id)
        self._link_bundle_file(bundle_id, file_id)
        self._run("COMMIT")
        traceback.clear_frames(err.__traceback__)
        return FileReport(snapshot.name, "failed", file_id, issues=Counter({issue.code: 1}))

    # ------------------------------------------------------------------ rebuild

    def reset_core(self) -> None:
        """Drop ``core`` and create it again at the code's schema version (plan §8.6).

        The first migration creates ``meta`` and ``raw``; every later one builds ``core``. So the
        later migrations are forgotten and applied again. The catalog rows of ``core`` go with
        the schema.
        """
        first = load_migrations()[0].name
        self._run("BEGIN")
        try:
            self._run("DROP SCHEMA core CASCADE")
            self._run("CREATE SCHEMA core")
            self._run("DELETE FROM meta.column_catalog WHERE table_name LIKE 'core.%'")
            self._run("DELETE FROM meta.table_catalog WHERE table_name LIKE 'core.%'")
            self._run("DELETE FROM meta.schema_version WHERE migration != ?", [first])
            self._run("COMMIT")
        except Exception:
            self._run("ROLLBACK")
            raise
        apply_migrations(self.connection)

    def rewrite_core(self, file_id: int, data: bytes) -> FileReport:
        """Write a file's ``core`` rows again from its reconstructed bytes, in one transaction.

        The source module's earlier issues for the file are deleted and the new ones written
        under this run. The header and reader issues stay, as does the file's status.

        Args:
            file_id: the file.
            data: the decompressed file as ``store/rebuild.py`` puts it back together.

        Returns:
            The report. Status ``failed`` when an exception was raised; it is recorded as an
            ``ingest_failed`` issue and the transaction is rolled back.

        Raises:
            ValueError: the file has no ``meta.source_file`` row.
        """
        row = self._one(
            "SELECT file_name, source, cluster, format, ingest_status FROM meta.source_file "
            "WHERE file_id = ?",
            [file_id],
        )
        if row is None:
            raise ValueError(f"no file {file_id} in meta.source_file")
        name, source_name, cluster, body_format, status = row
        report = FileReport(name, status, file_id)
        source = SOURCES.get(source_name)
        if source is None or source.rows is None or body_format not in FORMATS:
            return report
        bundle_row = self._one(
            "SELECT bundle_id FROM meta.bundle_file WHERE file_id = ? ORDER BY bundle_id LIMIT 1",
            [file_id],
        )
        bundle_id = int(bundle_row[0]) if bundle_row else None
        self._run("BEGIN")
        try:
            header, _ = parse_header(data)
            body = data[header.body_offset :]
            reader_output = self._read_body(body_format, source, body)
            self._run(
                "DELETE FROM meta.parse_issue WHERE file_id = ? AND code IN "
                "(SELECT unnest(?::VARCHAR[]))",
                [file_id, SOURCE_MODULE_CODES],
            )
            context = FileContext(file_id, header.captured, cluster, header, body)
            self._write_core(source.tables, source.rows(context, reader_output), report)
            self._insert_issues(context.issues, bundle_id=bundle_id, file_id=file_id)
            report.issues = Counter(issue.code for issue in context.issues)
            self._run("COMMIT")
        except Exception as err:  # the failure lands in the store, as for an ingest
            self._run("ROLLBACK")
            issue = Issue("ingest_failed", f"rebuild: {type(err).__name__}: {err}")
            self._run("BEGIN")
            self._insert_issues([issue], bundle_id=bundle_id, file_id=file_id)
            self._run("COMMIT")
            traceback.clear_frames(err.__traceback__)
            return FileReport(name, "failed", file_id, issues=Counter({issue.code: 1}))
        return report

    def _read_body(self, body_format: str, source: Source, body: bytes) -> Any:
        """Run the body reader of a format, as ``_write_file`` does, without writing ``raw``.

        Args:
            body_format: ``records``, ``text`` or ``json``.
            source: the file's source.
            body: the body bytes.

        Returns:
            The reader's output for the source module.
        """
        if body_format == "records":
            return read_records(body, source.multiline_fields())
        if body_format == "text":
            text = body.decode("utf-8")
            if source.name == CONFIG_SOURCE:
                config, _ = read_config(text)
                return config
            objects, _ = read_text(text, source.free_text_keys)
            return objects
        doc, _ = read_json(body)
        return doc

    # ------------------------------------------------------------------ meta rows

    def _insert_source_file(
        self,
        snapshot: SnapshotFile,
        file_id: int,
        decompressed_bytes: int,
        header: Header | None,
        cluster: str | None,
        data_parser: str | None,
        item_count: int | None,
        status: str,
    ) -> None:
        """Insert the file's ``meta.source_file`` row.

        Args:
            snapshot: the file.
            file_id: its id.
            decompressed_bytes: the size of header and body together. 0 when unknown.
            header: the parsed header, or None when it could not be parsed (a failed file).
            cluster: the cluster after the fallback rule.
            data_parser: the JSON document's data_parser version, for JSON files.
            item_count: records, objects or items. None when no body was read.
            status: ``ok``, ``partial``, ``unsupported`` or ``failed``.
        """
        self._run(
            "INSERT INTO meta.source_file VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                file_id,
                self.run_id,
                snapshot.name,
                snapshot.origin,
                snapshot.source,
                snapshot.stamp,
                _naive_utc(header.captured) if header else None,
                header.host if header else None,
                cluster,
                header.slurm if header else None,
                header.command if header else None,
                header.format if header else None,
                data_parser,
                header.exit_status if header else None,
                header.extra.get("warning") if header else None,
                snapshot.sha256,
                len(snapshot.compressed),
                decompressed_bytes,
                item_count,
                status,
            ],
        )

    def _insert_header_lines(self, file_id: int, header: Header) -> None:
        """Insert every header line of a file.

        Args:
            file_id: the file.
            header: its parsed header.
        """
        self._insert_block(
            "meta.header_line",
            {
                "file_id": [file_id] * len(header.lines),
                "line_no": [line.line_no for line in header.lines],
                "key": [line.key for line in header.lines],
                "value": [line.value for line in header.lines],
                "text": [line.text for line in header.lines],
            },
        )

    def _insert_source_fields(
        self, file_id: int, kind: str, names: Sequence[str], titles: dict[str, str] | None = None
    ) -> None:
        """Insert the fields, keys or paths a file had.

        Args:
            file_id: the file.
            kind: ``field``, ``text_key`` or ``json_path``.
            names: the names, in order of position.
            titles: sprio's specifier → title map, when the header had ``# names:``.
        """
        self._insert_block(
            "meta.source_field",
            {
                "file_id": [file_id] * len(names),
                "field_kind": [kind] * len(names),
                "name": list(names),
                "position": list(range(1, len(names) + 1)),
                "title": [titles.get(name) if titles else None for name in names],
            },
        )

    def _insert_issues(
        self, issues: Iterable[Issue], *, bundle_id: int | None, file_id: int | None
    ) -> None:
        """Insert issues into ``meta.parse_issue``.

        Args:
            issues: the issues.
            bundle_id: the bundle being read, or None.
            file_id: the file concerned, or None for the bundle-stage issues.
        """
        rows = list(issues)
        if not rows:
            return
        ids = [self._next_id("meta.seq_issue_id") for _ in rows]
        self._insert_block(
            "meta.parse_issue",
            {
                "issue_id": ids,
                "run_id": [self.run_id] * len(rows),
                "bundle_id": [bundle_id] * len(rows),
                "file_id": [file_id] * len(rows),
                "position": [issue.position for issue in rows],
                "field": [issue.field for issue in rows],
                "severity": [issue.severity for issue in rows],
                "code": [issue.code for issue in rows],
                "detail": [issue.detail for issue in rows],
                "action": [issue.action for issue in rows],
            },
        )

    def _link_bundle_file(self, bundle_id: int, file_id: int) -> None:
        """Link a file to a bundle, once.

        Args:
            bundle_id: the bundle.
            file_id: the file.
        """
        self._run(
            "INSERT INTO meta.bundle_file SELECT ?, ?, ? WHERE NOT EXISTS "
            "(SELECT 1 FROM meta.bundle_file WHERE bundle_id = ? AND file_id = ?)",
            [bundle_id, file_id, self.run_id, bundle_id, file_id],
        )

    # ------------------------------------------------------------------ raw rows

    def _write_records(
        self, file_id: int, source: str, records: RecordsBody, header: Header, report: FileReport
    ) -> None:
        """Write a records body to ``raw.<source>`` and ``raw.unsplittable_record``.

        Args:
            file_id: the file.
            source: the source name. The table is ``raw.<source>`` with ``-`` as ``_``.
            records: the body, read.
            header: the file's header, for sprio's ``# names:`` titles.
            report: where the row counts are added.
        """
        table = raw_records_table(source)
        self._ensure_records_table(table, records.header)
        columns: dict[str, list[Any]] = {
            "file_id": [file_id] * len(records.records),
            "record_no": [record.record_no for record in records.records],
        }
        for position, name in enumerate(records.header):
            columns[raw_column_name(name)] = [record.fields[position] for record in records.records]
        report.rows[table] = self._insert_block(table, columns)
        if records.unsplittable:
            report.rows["raw.unsplittable_record"] = self._insert_block(
                "raw.unsplittable_record",
                {
                    "file_id": [file_id] * len(records.unsplittable),
                    "record_no": [stretch.record_no for stretch in records.unsplittable],
                    "record_no_last": [stretch.record_no_last for stretch in records.unsplittable],
                    "text": [stretch.text for stretch in records.unsplittable],
                },
            )
        self._insert_source_fields(file_id, "field", records.header, _titles(header))

    def _ensure_records_table(self, table: str, fields: Sequence[str]) -> None:
        """Create ``raw.<source>`` from a header row, or add the columns it lacks.

        Args:
            table: the table name.
            fields: the header row's field names.
        """
        existing = self._existing_columns(table)
        wanted = [raw_column_name(name) for name in fields]
        if existing is None:
            columns = ", ".join(f'"{column}" VARCHAR' for column in wanted)
            self._run(
                f"CREATE TABLE {table} (file_id BIGINT NOT NULL, record_no BIGINT NOT NULL, "
                f"{columns}, PRIMARY KEY (file_id, record_no))"
            )
            return
        for column in wanted:
            if column.lower() not in existing:
                self._run(f'ALTER TABLE {table} ADD COLUMN "{column}" VARCHAR')

    def _existing_columns(self, table: str) -> set[str] | None:
        """List a table's columns, lower-cased as DuckDB compares them.

        Args:
            table: a schema-qualified table name.

        Returns:
            The column names, or None when the table does not exist.
        """
        schema, name = table.split(".", 1)
        rows = self._run(
            "SELECT column_name FROM duckdb_columns() WHERE schema_name = ? AND table_name = ?",
            [schema, name],
        )
        return {row[0].lower() for row in rows} if rows else None

    def _write_text(
        self, file_id: int, source: str, body: bytes, issues: list[Issue], report: FileReport
    ) -> tuple[int, Any]:
        """Write a text body to ``raw.text_line`` and ``raw.text_kv``.

        Args:
            file_id: the file.
            source: the source name. The config source uses the config layout.
            body: the body bytes.
            issues: where the reader's issues are appended.
            report: where the row counts are added.

        Returns:
            The object count (1 for config), and the reader's output for the source module: the
            objects, or the ``ConfigBody``.
        """
        text = body.decode("utf-8")
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        report.rows["raw.text_line"] = self._insert_block(
            "raw.text_line",
            {
                "file_id": [file_id] * len(lines),
                "line_no": list(range(1, len(lines) + 1)),
                "line": lines,
            },
        )
        if source == CONFIG_SOURCE:
            config, config_issues = read_config(text)
            issues.extend(config_issues)
            pairs = _config_pairs(config)
            names = [CONFIG_FIELD_NAME.format(section=s, key=k) for s, _, k, _ in config.settings]
            count = 1
            reader_output: Any = config
        else:
            objects, text_issues = read_text(
                text, SOURCES[source].free_text_keys if source in SOURCES else frozenset()
            )
            issues.extend(text_issues)
            pairs = _object_pairs(objects)
            names = list(dict.fromkeys(pair.key for obj in objects for pair in obj.pairs))
            count = len(objects)
            reader_output = objects
        report.rows["raw.text_kv"] = self._insert_block(
            "raw.text_kv", {"file_id": [file_id] * len(pairs["key"]), **pairs}
        )
        self._insert_source_fields(file_id, "text_key", list(dict.fromkeys(names)))
        return count, reader_output

    def _write_core(
        self,
        tables: Sequence[Table],
        rows: Iterable[tuple[str, dict[str, Any]]],
        report: FileReport,
    ) -> None:
        """Write the ``core`` rows a source module produced, one block per table.

        Args:
            tables: the source's declared tables, for the column order.
            rows: ``(table name, row)`` pairs from the source module.
            report: where the row counts are added.
        """
        by_table: dict[str, list[dict[str, Any]]] = {table.name: [] for table in tables}
        for table_name, row in rows:
            by_table[table_name].append(row)
        for table in tables:
            collected = by_table[table.name]
            columns = {c.name: [row.get(c.name) for row in collected] for c in table.columns}
            report.rows[table.name] = self._insert_block(table.name, columns)

    def _write_json(self, file_id: int, doc: JsonDoc, report: FileReport) -> None:
        """Write a json body to ``raw.json_doc`` and ``raw.json_item``.

        Args:
            file_id: the file.
            doc: the document, read; ``doc.collection`` is set.
            report: where the row counts are added.
        """
        collection = doc.collection or ""
        self._run(
            "INSERT INTO raw.json_doc VALUES (?, ?, ?::JSON)",
            [file_id, collection, json.dumps(doc.document, separators=(",", ":"))],
        )
        report.rows["raw.json_doc"] = 1
        report.rows["raw.json_item"] = self._insert_block(
            "raw.json_item",
            {
                "file_id": [file_id] * len(doc.items),
                "item_no": list(range(1, len(doc.items) + 1)),
                "collection": [collection] * len(doc.items),
                "item": [json.dumps(item, separators=(",", ":")) for item in doc.items],
            },
            json_columns=("item",),
        )
        self._insert_source_fields(file_id, "json_path", doc.leaf_paths)

    # ------------------------------------------------------------------ helpers

    def _insert_block(
        self, table: str, columns: dict[str, list[Any]], json_columns: Sequence[str] = ()
    ) -> int:
        """Insert rows into a table in bulk, through an Arrow table (implementation-plan.md §8.4).

        Args:
            table: the schema-qualified table name.
            columns: column name → values. Every list has the same length.
            json_columns: the columns whose strings are JSON and need a cast on insert.

        Returns:
            The number of rows inserted.
        """
        if not columns:
            return 0
        total = len(next(iter(columns.values())))
        if total == 0:
            return 0
        names = list(columns)
        for start in range(0, total, ROW_BLOCK_SIZE):
            block = pyarrow.table(
                {
                    name: pyarrow.array(values[start : start + ROW_BLOCK_SIZE])
                    for name, values in columns.items()
                }
            )
            self.connection.register("row_block", block)
            selected = ", ".join(
                f'"{name}"::JSON AS "{name}"' if name in json_columns else f'"{name}"'
                for name in names
            )
            self._run(f"INSERT INTO {table} BY NAME SELECT {selected} FROM row_block")
            self.connection.unregister("row_block")
        return total

    def _run(self, sql: str, parameters: Sequence[Any] | None = None) -> list[tuple[Any, ...]]:
        """Execute one statement and read its whole result.

        DuckDB keeps a statement's result open until it is read. It refuses other work on the
        connection while the result is open. So every statement goes through here.

        Args:
            sql: the statement.
            parameters: its positional parameters.

        Returns:
            The rows it returned. Empty for DDL and for transaction control.
        """
        return self.connection.execute(sql, parameters).fetchall()

    def _one(self, sql: str, parameters: Sequence[Any] | None = None) -> tuple[Any, ...] | None:
        """Execute one statement and return its first row.

        Args:
            sql: the statement.
            parameters: its positional parameters.

        Returns:
            The first row, or None when there is none.
        """
        rows = self._run(sql, parameters)
        return rows[0] if rows else None

    def _next_id(self, sequence: str) -> int:
        """Draw the next value of a sequence.

        Args:
            sequence: the schema-qualified sequence name.

        Returns:
            The value.
        """
        row = self._one(f"SELECT nextval('{sequence}')")
        return int(row[0]) if row else 0


def raw_records_table(source: str) -> str:
    """Name the ``raw`` table of a records source.

    Args:
        source: the source name, e.g. ``sacct``.

    Returns:
        ``raw.<source>`` with ``-`` written as ``_``.
    """
    return f"raw.{source.replace('-', '_')}"


def raw_column_name(field_name: str) -> str:
    """Name the ``raw`` column of a records field (D-024).

    Args:
        field_name: the field as the header row spells it.

    Returns:
        The field name unchanged, except that ``%`` followed by one letter gets ``_upper`` or
        ``_lower`` by the letter's case (``%A`` → ``%A_upper``), because DuckDB compares
        identifiers case-insensitively even when quoted.
    """
    match = PERCENT_LETTER.match(field_name)
    if match is None:
        return field_name
    return field_name + ("_upper" if match.group(1).isupper() else "_lower")


def _titles(header: Header) -> dict[str, str] | None:
    """Read sprio's ``# names:`` line into specifier → title.

    Args:
        header: the file's header.

    Returns:
        The map, or None when the header has no ``# names:`` line.
    """
    names = header.extra.get("names")
    if names is None:
        return None
    titles: dict[str, str] = {}
    for token in names.split():
        specifier, _, title = token.partition("=")
        if specifier and title:
            titles[specifier] = title
    return titles


def _object_pairs(objects: list[TextObject]) -> dict[str, list[Any]]:
    """Lay out text objects' pairs as ``raw.text_kv`` columns.

    Args:
        objects: the objects read.

    Returns:
        Column name → values, without ``file_id``.
    """
    pairs = [(obj, pair) for obj in objects for pair in obj.pairs]
    return {
        "line_no": [pair.line_no for _, pair in pairs],
        "ord": [pair.ord for _, pair in pairs],
        "object_no": [obj.object_no for obj, _ in pairs],
        "object_kind": [obj.kind for obj, _ in pairs],
        "object_name": [obj.name for obj, _ in pairs],
        "section": [None] * len(pairs),
        "key": [pair.key for _, pair in pairs],
        "value": [pair.value for _, pair in pairs],
    }


def _config_pairs(config: ConfigBody) -> dict[str, list[Any]]:
    """Lay out a config body's settings as ``raw.text_kv`` columns.

    Args:
        config: the config body read.

    Returns:
        Column name → values, without ``file_id``: object 1 of kind ``config``, with sections.
    """
    settings = config.settings
    return {
        "line_no": [line_no for _, line_no, _, _ in settings],
        "ord": [0] * len(settings),
        "object_no": [1] * len(settings),
        "object_kind": [CONFIG_OBJECT_KIND] * len(settings),
        "object_name": [None] * len(settings),
        "section": [section for section, _, _, _ in settings],
        "key": [key for _, _, key, _ in settings],
        "value": [value for _, _, _, value in settings],
    }


def _cluster_from_records(records: RecordsBody) -> str | None:
    """The cluster fallback for records sources: the first non-empty ``Cluster`` field.

    Args:
        records: the body read.

    Returns:
        The value, or None when there is no ``Cluster`` field or it is empty throughout.
    """
    if "Cluster" not in records.header:
        return None
    position = records.header.index("Cluster")
    return next((r.fields[position] for r in records.records if r.fields[position]), None)


def _cluster_from_json(doc: JsonDoc) -> str | None:
    """The cluster fallback for JSON sources: ``meta.slurm.cluster``.

    Args:
        doc: the document read.

    Returns:
        The value, or None when the path is missing.
    """
    meta = doc.document.get("meta")
    slurm = meta.get("slurm") if isinstance(meta, dict) else None
    value = slurm.get("cluster") if isinstance(slurm, dict) else None
    return value if isinstance(value, str) and value else None


def _now() -> datetime:
    """The tool's clock, as a naive UTC timestamp for a ``TIMESTAMP`` column (D-016).

    Returns:
        Now, in UTC, without a time zone.
    """
    return _naive_utc(datetime.now(UTC))


def _naive_utc(moment: datetime) -> datetime:
    """Strip the time zone from a UTC time, for a ``TIMESTAMP`` column holding UTC (D-016).

    Args:
        moment: a timezone-aware time.

    Returns:
        The same instant in UTC, naive.
    """
    return moment.astimezone(UTC).replace(tzinfo=None)


__all__ = [
    "BundleMismatchError",
    "BundleReport",
    "FileReport",
    "Writer",
    "raw_column_name",
    "raw_records_table",
]
