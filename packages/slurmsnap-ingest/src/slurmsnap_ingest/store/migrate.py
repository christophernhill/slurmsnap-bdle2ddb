"""Applies the numbered migrations to a store, and records each in ``meta.schema_version``.

The DDL lives in ``migrations/NNNN_<slug>.sql`` (implementation-plan.md §8.2). The files are
numbered and checked in. Nobody edits a released file. Each file starts with two comment lines,
``-- version: M.m`` and ``-- note: …``. This module reads them to fill the version row.

Each file runs in one transaction. A file whose name is already in ``meta.schema_version`` is
skipped. A store whose major version differs from the code's is refused before anything runs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import duckdb

from slurmsnap_common.store import (
    SCHEMA_VERSION,
    SCHEMA_VERSION_TABLE,
    StoreVersionMismatchError,
    store_version,
)

MIGRATIONS_PACKAGE = "slurmsnap_ingest.store.migrations"
HEADER_LINE = re.compile(r"^-- (version|note): (.*)$")


class MigrationError(Exception):
    """A migration file is malformed: its header lacks the version, or its name is not numbered."""


@dataclass(frozen=True)
class Migration:
    """One migration file, read.

    Attributes:
        name: the file's base name without ``.sql``, e.g. ``0001_meta_and_raw``.
        major: the major version the store is at after this migration.
        minor: the minor version after it.
        note: the ``-- note:`` line, or None.
        sql: the whole file. The comments are harmless to DuckDB.
    """

    name: str
    major: int
    minor: int
    note: str | None
    sql: str


def load_migrations() -> list[Migration]:
    """Read every migration file shipped with the package, in name order.

    Returns:
        The migrations, sorted by their four-digit prefix.

    Raises:
        MigrationError: a file's name is not ``NNNN_<slug>.sql`` or its header has no version.
    """
    migrations: list[Migration] = []
    package = resources.files(MIGRATIONS_PACKAGE)
    for entry in sorted(package.iterdir(), key=lambda e: e.name):
        if not entry.name.endswith(".sql"):
            continue
        migrations.append(parse_migration(entry.name[: -len(".sql")], entry.read_text("utf-8")))
    return migrations


def parse_migration(name: str, sql: str) -> Migration:
    """Read a migration's header lines.

    Args:
        name: the file's base name without ``.sql``.
        sql: the file's content.

    Returns:
        The migration.

    Raises:
        MigrationError: the name is not numbered, or the header has no ``-- version:`` line.
    """
    if not re.match(r"^\d{4}_[a-z0-9_]+$", name):
        raise MigrationError(f"migration {name!r} is not named NNNN_<slug>")
    fields: dict[str, str] = {}
    for line in sql.splitlines():
        match = HEADER_LINE.match(line)
        if match:
            fields.setdefault(match.group(1), match.group(2).strip())
        elif not line.startswith("--") and line.strip():
            break
    if "version" not in fields:
        raise MigrationError(f"migration {name!r} has no '-- version:' line")
    major, _, minor = fields["version"].partition(".")
    try:
        return Migration(name, int(major), int(minor), fields.get("note"), sql)
    except ValueError as err:
        raise MigrationError(f"migration {name!r} has version {fields['version']!r}") from err


def apply_migrations(connection: duckdb.DuckDBPyConnection) -> list[str]:
    """Bring a store up to the code's schema version.

    An empty database gets every migration. A store that is already at some version gets only the
    migrations it lacks. That works only when its major version is the code's.

    Args:
        connection: an open read-write connection.

    Returns:
        The names of the migrations applied in this call, in order.

    Raises:
        StoreVersionMismatchError: the store's major version differs from the code's.
    """
    applied = _applied_names(connection)
    if applied:
        major, _ = store_version(connection)
        if major != SCHEMA_VERSION[0]:
            raise StoreVersionMismatchError(
                f"the store is at major version {major}, this code writes {SCHEMA_VERSION[0]}; "
                "rebuild the store with `slurmsnap-ingest rebuild`"
            )
    done: list[str] = []
    for migration in load_migrations():
        if migration.name in applied:
            continue
        connection.execute("BEGIN")
        try:
            connection.execute(migration.sql)
            connection.execute(
                f"INSERT INTO {SCHEMA_VERSION_TABLE} VALUES (?, ?, ?, ?, ?)",
                [
                    migration.major,
                    migration.minor,
                    migration.name,
                    datetime.now(UTC).replace(tzinfo=None),
                    migration.note,
                ],
            )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        done.append(migration.name)
    return done


def _applied_names(connection: duckdb.DuckDBPyConnection) -> set[str]:
    """List the migrations a store has recorded.

    Args:
        connection: an open connection.

    Returns:
        The names. Empty when the store has no ``meta.schema_version`` table yet.
    """
    try:
        rows = connection.execute(f"SELECT migration FROM {SCHEMA_VERSION_TABLE}").fetchall()
    except duckdb.CatalogException:
        return set()
    return {row[0] for row in rows}


def migration_path(name: str) -> Path:
    """Locate a migration file on disk, for messages and tests.

    Args:
        name: the migration's name without ``.sql``.

    Returns:
        The file's path.
    """
    return Path(str(resources.files(MIGRATIONS_PACKAGE).joinpath(f"{name}.sql")))
