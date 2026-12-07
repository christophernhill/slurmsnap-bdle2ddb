"""open_store() opens read-only, checks the major version, and names a locked store."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import duckdb
import pytest

from slurmsnap_common import store


def make_store(path: Path, major: int, minor: int = 0) -> None:
    con = duckdb.connect(str(path))
    con.execute(f"CREATE SCHEMA {store.META}")
    con.execute(
        f"CREATE TABLE {store.SCHEMA_VERSION_TABLE} "
        "(major INTEGER, minor INTEGER, migration VARCHAR, applied_at TIMESTAMP, note VARCHAR)"
    )
    con.execute(
        f"INSERT INTO {store.SCHEMA_VERSION_TABLE} VALUES (?, ?, '0001_test', now(), 'test')",
        [major, minor],
    )
    con.close()


def test_open_store_returns_a_read_only_connection_at_the_right_major_version(tmp_path: Path):
    path = tmp_path / "store.duckdb"
    make_store(path, store.SCHEMA_VERSION[0], 3)
    con = store.open_store(path)
    assert store.store_version(con) == (store.SCHEMA_VERSION[0], 3)
    with pytest.raises(duckdb.Error):
        con.execute("CREATE TABLE t (x INTEGER)")
    con.close()


def test_store_version_is_the_greatest_major_minor_pair(tmp_path: Path):
    path = tmp_path / "store.duckdb"
    make_store(path, store.SCHEMA_VERSION[0], 0)
    con = duckdb.connect(str(path))
    con.execute(f"INSERT INTO {store.SCHEMA_VERSION_TABLE} VALUES (1, 2, '0002', now(), '')")
    con.execute(f"INSERT INTO {store.SCHEMA_VERSION_TABLE} VALUES (1, 1, '0003', now(), '')")
    assert store.store_version(con) == (1, 2)
    con.close()


def test_a_different_major_version_is_refused_with_a_message_that_says_what_to_do(tmp_path: Path):
    path = tmp_path / "store.duckdb"
    make_store(path, store.SCHEMA_VERSION[0] + 1)
    with pytest.raises(store.StoreVersionMismatchError, match="rebuild"):
        store.open_store(path)


def test_a_file_without_the_version_table_is_not_a_store(tmp_path: Path):
    path = tmp_path / "other.duckdb"
    duckdb.connect(str(path)).close()
    with pytest.raises(store.StoreVersionMismatchError, match="not a slurmsnap store"):
        store.open_store(path)


def test_a_missing_file_is_not_created_by_a_read_only_open(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        store.open_store(tmp_path / "missing.duckdb")
    assert not (tmp_path / "missing.duckdb").exists()


def test_a_store_held_by_another_process_raises_store_locked_after_waiting(tmp_path: Path):
    path = tmp_path / "store.duckdb"
    make_store(path, store.SCHEMA_VERSION[0])
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import duckdb, sys, time; c = duckdb.connect(sys.argv[1]); print('held', flush=True); "
            "time.sleep(10)",
            str(path),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
        started = time.monotonic()
        with pytest.raises(store.StoreLockedError, match="locked by another process"):
            store.open_store(path, wait_seconds=0.6)
        assert time.monotonic() - started >= 0.5, "it waited before giving up"
    finally:
        holder.kill()
        holder.wait()
