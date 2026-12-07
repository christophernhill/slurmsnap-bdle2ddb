"""The command-line tool: ``check``, ``ingest``, ``describe`` and ``rebuild``.

``check`` reads and parses every file of a bundle as ``ingest`` would. It uses a store in
memory, one per bundle, and writes nothing. ``ingest`` writes one bundle to the store named by
``--store``. It creates or migrates the store first. A store holds one bundle (D-028).
``describe`` opens a store read-only and says what it holds. ``rebuild`` drops ``core`` and
writes it again from ``raw`` and ``meta`` at the code's schema version (plan §8.6).

``check``, ``ingest`` and ``rebuild`` print one line per file. With ``--json`` they print one
JSON object per line instead; ``describe --json`` prints one object. The exit statuses are in
implementation-plan.md §10.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import TextIO

import duckdb

from slurmsnap_common.store import StoreLockedError, StoreVersionMismatchError, open_store
from slurmsnap_ingest.store.describe import describe_store, format_describe
from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.rebuild import rebuild_core
from slurmsnap_ingest.store.writer import BundleMismatchError, BundleReport, FileReport, Writer

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_USAGE = 2
EXIT_VERSION_MISMATCH = 3
EXIT_LOCKED = 4


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool.

    Args:
        argv: the command-line arguments without the program name; ``sys.argv[1:]`` by default.

    Returns:
        The exit status: 0 done with warnings and info only. 1 a failed or unsupported file, an
        error-severity issue, or an aborted run. 2 a usage error. 3 the store's schema version
        does not match the code's. 4 the store is locked by another process.
    """
    parser = build_parser()
    try:
        options = parser.parse_args(argv)
    except SystemExit as err:
        return int(err.code) if isinstance(err.code, int) else EXIT_USAGE
    if options.subcommand == "describe":
        return run_describe(options.store, sys.stdout, as_json=options.json)
    if options.subcommand == "rebuild":
        return run_rebuild(options.store, options, sys.stdout)
    missing = [str(bundle) for bundle in options.bundles if not bundle.exists()]
    if missing:
        parser.print_usage(sys.stderr)
        print(f"slurmsnap-ingest: error: no bundle at {', '.join(missing)}", file=sys.stderr)
        return EXIT_USAGE
    if options.bundle_name and len(options.bundles) > 1:
        parser.print_usage(sys.stderr)
        print(
            "slurmsnap-ingest: error: --bundle-name applies to one bundle; several were given",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if options.subcommand == "check":
        worst = EXIT_OK
        for bundle in options.bundles:
            worst = max(worst, run_ingest(":memory:", bundle, options, sys.stdout, write=False))
        return worst
    (bundle,) = options.bundles
    return run_ingest(options.store, bundle, options, sys.stdout, write=True)


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The parser, with the ``check``, ``ingest``, ``describe`` and ``rebuild`` subcommands.
    """
    parser = argparse.ArgumentParser(
        prog="slurmsnap-ingest",
        description="Convert Slurm snapshot bundles into a DuckDB store.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)
    check = subparsers.add_parser(
        "check", help="parse bundles against a store in memory; write nothing"
    )
    ingest = subparsers.add_parser("ingest", help="write one bundle into its store")
    ingest.add_argument("--store", required=True, type=Path, help="the DuckDB file to write")
    bundle_help = "a directory, a .tgz/.tar.gz, or a single *.txt.gz file"
    for sub in (check, ingest):
        sub.add_argument("--bundle-name", help="the bundle's name; its path's base name by default")
        sub.add_argument(
            "--json", action="store_true", help="one JSON object per file instead of text"
        )
    check.add_argument("bundles", nargs="+", type=Path, metavar="BUNDLE", help=bundle_help)
    ingest.add_argument("bundles", nargs=1, type=Path, metavar="BUNDLE", help=bundle_help)
    describe = subparsers.add_parser("describe", help="say what a store holds; write nothing")
    describe.add_argument("--store", required=True, type=Path, help="the DuckDB file to read")
    describe.add_argument("--json", action="store_true", help="one JSON object instead of text")
    rebuild = subparsers.add_parser(
        "rebuild", help="drop core and write it again from raw and meta at this code's version"
    )
    rebuild.add_argument("--store", required=True, type=Path, help="the DuckDB file to rebuild")
    rebuild.add_argument(
        "--json", action="store_true", help="one JSON object per file instead of text"
    )
    return parser


def run_describe(store: Path, out: TextIO, *, as_json: bool) -> int:
    """Open a store read-only and print what it holds.

    Args:
        store: the DuckDB file.
        out: where to print.
        as_json: one JSON object instead of text.

    Returns:
        The exit status: 0, 2 when there is no store at the path, 3 on a version mismatch, 4
        when the store is locked.
    """
    try:
        connection = open_store(store)
    except FileNotFoundError as err:
        print(f"slurmsnap-ingest: error: {err}", file=sys.stderr)
        return EXIT_USAGE
    except StoreVersionMismatchError as err:
        print(str(err), file=sys.stderr)
        return EXIT_VERSION_MISMATCH
    except StoreLockedError as err:
        print(str(err), file=sys.stderr)
        return EXIT_LOCKED
    try:
        info = describe_store(connection)
    finally:
        connection.close()
    if as_json:
        print(json.dumps(info), file=out)
    else:
        out.write(format_describe(info))
    return EXIT_OK


def run_rebuild(store: Path, options: argparse.Namespace, out: TextIO) -> int:
    """Drop ``core`` and write it again from ``raw`` and ``meta``.

    Args:
        store: the DuckDB file.
        options: the parsed arguments.
        out: where the report lines go.

    Returns:
        The exit status, as for ``ingest``.
    """
    if not store.exists():
        print(f"slurmsnap-ingest: error: no store at {store}", file=sys.stderr)
        return EXIT_USAGE
    try:
        connection = duckdb.connect(str(store))
    except duckdb.IOException as err:
        if "lock" in str(err).lower():
            print(f"{store} is locked by another process: {err}", file=sys.stderr)
            return EXIT_LOCKED
        raise
    try:
        apply_migrations(connection)
    except StoreVersionMismatchError as err:
        # a different major version is what rebuild is for: the core migrations are run again
        print(f"{err}; rebuilding core", file=sys.stderr)
    writer = Writer(
        connection,
        tool_version=tool_version(),
        subcommand="rebuild",
        arguments=options_as_typed(options),
    )
    writer.start_run()
    try:
        reports = rebuild_core(writer)
        for report in reports:
            if options.json:
                print(json.dumps(file_as_json(None, report)), file=out)
            else:
                print(file_as_text(report), file=out)
    except Exception:
        writer.abort_run()
        raise
    finally:
        outcome = writer.finish_run()
        connection.close()
    return EXIT_OK if outcome == "ok" else EXIT_ERRORS


def run_ingest(
    store: str | Path, bundle: Path, options: argparse.Namespace, out: TextIO, *, write: bool
) -> int:
    """Open the store, ingest one bundle, and report.

    Args:
        store: the DuckDB file, or ``:memory:`` for ``check``.
        bundle: the bundle to ingest.
        options: the parsed arguments.
        out: where the report lines go.
        write: whether this is ``ingest`` (recorded as such in ``meta.ingest_run``).

    Returns:
        The exit status.
    """
    try:
        connection = duckdb.connect(str(store))
    except duckdb.IOException as err:
        if "lock" in str(err).lower():
            print(f"{store} is locked by another process: {err}", file=sys.stderr)
            return EXIT_LOCKED
        raise
    try:
        apply_migrations(connection)
    except StoreVersionMismatchError as err:
        print(str(err), file=sys.stderr)
        return EXIT_VERSION_MISMATCH

    arguments = [argument for argument in (options_as_typed(options)) if argument]
    writer = Writer(
        connection,
        tool_version=tool_version(),
        subcommand="ingest" if write else "check",
        arguments=arguments,
    )
    writer.start_run()
    try:
        report = writer.ingest_bundle(bundle, options.bundle_name)
        print_report(report, out, as_json=options.json)
    except BundleMismatchError as err:
        print(f"slurmsnap-ingest: error: {err}", file=sys.stderr)
        writer.abort_run()
        return EXIT_USAGE
    except Exception:
        writer.abort_run()
        raise
    finally:
        outcome = writer.finish_run()
        connection.close()
    return EXIT_OK if outcome == "ok" else EXIT_ERRORS


def options_as_typed(options: argparse.Namespace) -> list[str]:
    """Rebuild the arguments after the subcommand, for ``meta.ingest_run.arguments``.

    Args:
        options: the parsed arguments.

    Returns:
        The arguments as a list, paths as the user typed them.
    """
    typed: list[str] = []
    if options.subcommand in ("ingest", "rebuild", "describe"):
        typed += ["--store", str(options.store)]
    if getattr(options, "bundle_name", None):
        typed += ["--bundle-name", options.bundle_name]
    if options.json:
        typed.append("--json")
    typed += [str(bundle) for bundle in getattr(options, "bundles", [])]
    return typed


def tool_version() -> str:
    """Read the installed package's version, for ``meta.ingest_run.tool_version``.

    Returns:
        The version string, or ``unknown`` when the package is not installed.
    """
    try:
        return metadata.version("slurmsnap-ingest")
    except metadata.PackageNotFoundError:
        return "unknown"


def print_report(report: BundleReport, out: TextIO, *, as_json: bool) -> None:
    """Print one line per file of a bundle, and one for the skipped files.

    Args:
        report: the bundle's report.
        out: where to print.
        as_json: one JSON object per line instead of text.
    """
    for file in report.files:
        if as_json:
            print(json.dumps(file_as_json(report, file)), file=out)
        else:
            print(file_as_text(file), file=out)
    if report.skipped and not as_json:
        skipped = ", ".join(f"{code}:{n}" for code, n in sorted(report.skipped.items()))
        print(f"skipped {report.name} {skipped}", file=out)
    elif report.skipped:
        print(json.dumps({"bundle": report.name, "skipped": dict(report.skipped)}), file=out)


def file_as_text(file: FileReport) -> str:
    """Format a file's report as one line: ``<status> <file> rows=<n> issues=<code>:<n>,…``.

    Args:
        file: the report.

    Returns:
        The line.
    """
    rows = sum(file.rows.values())
    issues = ",".join(f"{code}:{n}" for code, n in sorted(file.issues.items())) or "-"
    return f"{file.status} {file.name} rows={rows} issues={issues}"


def file_as_json(report: BundleReport | None, file: FileReport) -> dict[str, object]:
    """Lay out a file's report as a JSON object.

    Args:
        report: the bundle's report, for the bundle name. None for a rebuild, which has none.
        file: the file's report.

    Returns:
        The object with the bundle, file, status, id, rows per table and issues by code.
    """
    return {
        "bundle": report.name if report else None,
        "file": file.name,
        "status": file.status,
        "file_id": file.file_id,
        "rows": dict(file.rows),
        "issues": dict(file.issues),
    }


if __name__ == "__main__":
    sys.exit(main())
