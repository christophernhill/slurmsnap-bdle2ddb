"""Finds the snapshot files in a bundle: a directory, a tarball, or a single file.

A bundle is a named group of files and nothing more (AGENTS.md §3.1). This module lists the
files. It checks each name against the contract's pattern. It reads the compressed bytes and
identifies each file by their SHA-256 (AGENTS.md §4.1).

The module does not decompress a file at once. The writer calls ``SnapshotFile.decompress()``
inside the file's own transaction. So a corrupt file fails on its own, and the store records it.

Tarballs are untrusted input. The module streams the members in memory. It takes only regular
files whose base name matches the pattern. It never follows links (AGENTS.md §4.1, §7).
"""

from __future__ import annotations

import gzip
import hashlib
import re
import tarfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from slurmsnap_ingest.issues import Issue

#: The contract's file name: ``<source>-<YYYYMMDDTHHMMSSZ>.txt.gz``. The source may contain
#: ``-``, so the stamp is taken from the end (AGENTS.md §4.1).
FILE_NAME_PATTERN = re.compile(r"^(?P<source>[a-z][a-z0-9-]*)-(?P<stamp>\d{8}T\d{6}Z)\.txt\.gz$")

TARBALL_SUFFIXES = (".tgz", ".tar.gz")


@dataclass(frozen=True)
class SnapshotFile:
    """One snapshot file as found in a bundle, with its compressed bytes.

    Attributes:
        origin: where the bytes were read: a file path, or ``<archive>!<member>``.
        name: the base name, e.g. ``scontrol-node-20261114T034712Z.txt.gz``.
        source: the source part of the name, e.g. ``scontrol-node``.
        stamp: the stamp part of the name, e.g. ``20261114T034712Z``.
        sha256: the SHA-256 of the compressed bytes, as lowercase hex: the file's identity.
        compressed: the file's bytes as stored.
    """

    origin: str
    name: str
    source: str
    stamp: str
    sha256: str
    compressed: bytes

    def decompress(self) -> bytes:
        """Decompress the file.

        Returns:
            The decompressed bytes: the header block and the body.

        Raises:
            gzip.BadGzipFile: the bytes are not a gzip file.
            EOFError: the gzip stream is cut short.
        """
        return gzip.decompress(self.compressed)


def bundle_name(path: Path) -> str:
    """Derive a bundle's default name from its path (``meta.bundle.name``).

    Args:
        path: the directory, tarball or single file.

    Returns:
        The base name without ``.tgz``, ``.tar.gz`` or ``.txt.gz``.
    """
    name = path.name
    for suffix in (*TARBALL_SUFFIXES, ".txt.gz"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def find_files(path: Path) -> Iterator[SnapshotFile | Issue]:
    """List the snapshot files of a bundle, in name order.

    Args:
        path: a directory, a ``.tgz``/``.tar.gz`` tarball, or one ``*.txt.gz`` file.

    Yields:
        A ``SnapshotFile`` for every file whose name matches the pattern. An ``Issue``
        (``tmp_file`` or ``ignored_file``) for every other regular file.

    Raises:
        FileNotFoundError: the path does not exist.
        tarfile.ReadError: the path looks like a tarball but is not one.
    """
    if not path.exists():
        raise FileNotFoundError(f"no bundle at {path}")
    if path.is_dir():
        for child in sorted(path.iterdir()):
            if child.is_file() and not child.is_symlink():
                yield _classify(str(child), child.name, lambda c=child: c.read_bytes())
    elif path.name.endswith(TARBALL_SUFFIXES):
        yield from _tarball_files(path)
    else:
        yield _classify(str(path), path.name, path.read_bytes)


def _tarball_files(path: Path) -> Iterator[SnapshotFile | Issue]:
    """Stream the regular files of a tarball, never extracting it to disk.

    Args:
        path: the ``.tgz`` or ``.tar.gz`` file.

    Yields:
        As ``find_files``. The origin of each file is ``<archive>!<member path>``.
    """
    with tarfile.open(path, "r:gz") as tar:
        members = sorted((m for m in tar.getmembers() if m.isfile()), key=lambda m: m.name)
        for member in members:
            stream = tar.extractfile(member)
            if stream is None:
                continue
            base_name = member.name.rsplit("/", 1)[-1]
            yield _classify(f"{path}!{member.name}", base_name, stream.read)


def _classify(origin: str, name: str, read: Callable[[], bytes]) -> SnapshotFile | Issue:
    """Turn one file into a ``SnapshotFile``, or into the issue that says why not.

    Args:
        origin: where the file is, for ``meta.source_file.origin``.
        name: the base name.
        read: a function that returns the file's bytes. Called only for a matching name.

    Returns:
        The snapshot file, or a ``tmp_file`` or ``ignored_file`` issue naming it.
    """
    if name.endswith(".tmp"):
        return Issue("tmp_file", f"{name}: a write in progress")
    match = FILE_NAME_PATTERN.match(name)
    if match is None:
        return Issue("ignored_file", f"{name}: the name does not match the snapshot pattern")
    compressed = read()
    return SnapshotFile(
        origin=origin,
        name=name,
        source=match.group("source"),
        stamp=match.group("stamp"),
        sha256=hashlib.sha256(compressed).hexdigest(),
        compressed=compressed,
    )
