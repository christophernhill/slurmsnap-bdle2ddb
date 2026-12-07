"""The store contract as code: the schema version, the schema names, and ``open_store()``.

Downstream tools and the ingest tool share a few names. This module is their one home
(engineering-standards.md §1.1). It does not know what the tables hold. At run time,
``meta.table_catalog`` and ``meta.column_catalog`` describe the tables.

An ingest holds the write lock on the store. A read-only open fails while the lock is held.
So ``open_store()`` waits a short time, then raises ``StoreLockedError`` with a message that
says what to do (implementation-plan.md §8.7).
"""

from __future__ import annotations

import time
from pathlib import Path

import duckdb

#: The schema version this code writes and reads, as (major, minor). Downstream checks the major
#: version when it opens a store (AGENTS.md §3.2): a different major means a different contract.
SCHEMA_VERSION: tuple[int, int] = (1, 7)

#: The three schemas (AGENTS.md §5.1).
META = "meta"
RAW = "raw"
CORE = "core"

#: The table that records every applied migration and so the store's version.
SCHEMA_VERSION_TABLE = f"{META}.schema_version"

#: The views (AGENTS.md §5.6). Every ``core`` table ``core.<name>`` has a view
#: ``core.latest_<name>``: its rows from each cluster's newest usable file. The two dedup views
#: keep one row per job or step across overlapping sacct windows (D-025).
LATEST_VIEW_PREFIX = "latest_"
SACCT_JOB_DEDUP_VIEW = f"{CORE}.sacct_job_dedup"
SACCT_STEP_DEDUP_VIEW = f"{CORE}.sacct_step_dedup"

#: How long a read-only open waits for a writer to finish before giving up. Ingests are short
#: (implementation-plan.md §13); the value is confirmed by measurement in milestone M1.
DEFAULT_WAIT_SECONDS = 30.0

#: How long to wait between attempts while the store is locked.
RETRY_INTERVAL_SECONDS = 0.25


class StoreError(Exception):
    """Base class for the errors ``open_store()`` raises."""


class StoreLockedError(StoreError):
    """Another process holds the store's write lock and did not release it in time."""


class StoreVersionMismatchError(StoreError):
    """The store's major schema version differs from this code's, or the store has no version."""


def open_store(
    path: str | Path,
    *,
    read_only: bool = True,
    wait_seconds: float = DEFAULT_WAIT_SECONDS,
) -> duckdb.DuckDBPyConnection:
    """Open a slurmsnap store and check that its major schema version matches this code's.

    Args:
        path: the DuckDB file.
        read_only: open without the write lock (the default, and what downstream should use).
            Only the ingest tool opens for writing.
        wait_seconds: how long to retry while another process holds the write lock.

    Returns:
        An open DuckDB connection.

    Raises:
        StoreLockedError: the write lock was still held after ``wait_seconds``.
        StoreVersionMismatchError: the store's major version is not ``SCHEMA_VERSION[0]``, or
            the file has no ``meta.schema_version`` table and so is not a slurmsnap store.
        FileNotFoundError: ``read_only`` is set and the file does not exist.
    """
    path = Path(path)
    if read_only and not path.exists():
        raise FileNotFoundError(f"no store at {path}")
    connection = _connect_with_retry(path, read_only=read_only, wait_seconds=wait_seconds)
    try:
        check_major_version(connection)
    except StoreError:
        connection.close()
        raise
    return connection


def store_version(connection: duckdb.DuckDBPyConnection) -> tuple[int, int]:
    """Return the store's schema version.

    ``meta.schema_version`` has one row per applied migration. The version is the greatest
    (major, minor) pair in it.

    Args:
        connection: an open connection to the store.

    Returns:
        The (major, minor) pair.

    Raises:
        StoreVersionMismatchError: the table is missing, so the file is not a slurmsnap store. Or
            the table is empty, so no migration was applied.
    """
    try:
        row = connection.execute(
            f"SELECT major, minor FROM {SCHEMA_VERSION_TABLE} "
            "ORDER BY major DESC, minor DESC LIMIT 1"
        ).fetchone()
    except duckdb.CatalogException as err:
        raise StoreVersionMismatchError(
            f"the file has no {SCHEMA_VERSION_TABLE} table, so it is not a slurmsnap store"
        ) from err
    if row is None:
        raise StoreVersionMismatchError(
            f"{SCHEMA_VERSION_TABLE} is empty: no migration was applied"
        )
    major, minor = row
    return int(major), int(minor)


def check_major_version(connection: duckdb.DuckDBPyConnection) -> None:
    """Check that the store's major version is this code's.

    Args:
        connection: an open connection to the store.

    Raises:
        StoreVersionMismatchError: the major version differs, or the store has no version
            (see ``store_version``). The message names the rebuild command.
    """
    major, minor = store_version(connection)
    if major != SCHEMA_VERSION[0]:
        raise StoreVersionMismatchError(
            f"the store is at schema version {major}.{minor}, this code reads "
            f"{SCHEMA_VERSION[0]}.{SCHEMA_VERSION[1]}; rebuild the store with "
            "`slurmsnap-ingest rebuild` or use a matching release"
        )


def _connect_with_retry(
    path: Path, *, read_only: bool, wait_seconds: float
) -> duckdb.DuckDBPyConnection:
    """Connect to the DuckDB file, retrying while another process holds the write lock.

    Args:
        path: the DuckDB file.
        read_only: open without the write lock.
        wait_seconds: how long to keep retrying before giving up.

    Returns:
        An open DuckDB connection.

    Raises:
        StoreLockedError: the lock was still held after ``wait_seconds``.
        duckdb.IOException: any other I/O failure, unchanged.
    """
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            return duckdb.connect(str(path), read_only=read_only)
        except duckdb.IOException as err:
            if not _is_lock_error(err):
                raise
            if time.monotonic() >= deadline:
                raise StoreLockedError(
                    f"{path} is locked by another process (an ingest, most likely) and was still "
                    f"locked after {wait_seconds:g} s; try again when it has finished"
                ) from err
            time.sleep(RETRY_INTERVAL_SECONDS)


def _is_lock_error(err: duckdb.IOException) -> bool:
    """Tell whether a DuckDB I/O error says the file is locked by another process.

    Args:
        err: the exception DuckDB raised on connect.

    Returns:
        True when the message mentions a lock.
    """
    return "lock" in str(err).lower()
