"""Builds synthetic snapshot files and bundles for tests. Tests make their input only here.

The files obey the upstream file contract (``../scripts/AGENTS.md`` §4, summarized in
``AGENTS.md`` §4). A file has a header block of ``# key: value`` lines that ends with
``# exit:``, then a body in one of the three formats.

Nothing here comes from a real bundle. The synthetic names are in ``plans/tables/README.md``
§13.

Three body builders make the bytes after the header. ``make_snapshot`` adds the header and
compresses the result. ``make_bundle`` puts several files into a directory or a tarball.
"""

from __future__ import annotations

import gzip
import io
import json
import tarfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

#: The records separators of the contract: TAB + 0x1f between fields, 0x1e + newline after a record.
FIELD_SEPARATOR = b"\t\x1f"
RECORD_TERMINATOR = b"\x1e\n"

#: The header keys every file has, in the contract's order, before the source-specific keys.
COMMON_HEADER_KEYS = ("captured", "host", "cluster", "slurm", "command", "format")

#: Defaults that match the synthetic vocabulary; a test overrides what it is about.
DEFAULT_CAPTURED = "2027-01-15T08:00:00Z"
DEFAULT_HOST = "login-demo"
DEFAULT_CLUSTER = "demo"
DEFAULT_SLURM = "slurm 26.05.4"
DEFAULT_DATA_PARSER = "data_parser/v0.0.45"


def records_body(
    fields: Sequence[str], records: Iterable[Mapping[str, str] | Sequence[str]]
) -> bytes:
    """Build the body of a records file: the header row, then one record per item.

    Values may contain newlines. Nothing is escaped, because the separators never occur in Slurm
    output.

    Args:
        fields: the header row's field names, in order.
        records: the records. A mapping takes its values by field name. Fields it leaves out are
            empty strings, as in the reference data (``plans/tables/README.md`` §14.3). A sequence
            must hold exactly one value per field.

    Returns:
        The body bytes. Every record ends with the terminator, the header row included.

    Raises:
        ValueError: a mapping names a field that is not in the header row, or a sequence has the
            wrong number of values.
    """
    rows: list[Sequence[str]] = []
    for record in records:
        if isinstance(record, Mapping):
            unknown = set(record) - set(fields)
            if unknown:
                raise ValueError(f"record has fields not in the header row: {sorted(unknown)}")
            rows.append([record.get(field, "") for field in fields])
        else:
            if len(record) != len(fields):
                raise ValueError(f"record has {len(record)} values for {len(fields)} fields")
            rows.append(list(record))
    out = bytearray()
    for row in [list(fields), *rows]:
        out += FIELD_SEPARATOR.join(value.encode("utf-8") for value in row) + RECORD_TERMINATOR
    return bytes(out)


def text_body(lines: Iterable[str]) -> bytes:
    """Build the body of a text file.

    Args:
        lines: the body lines, exactly as scontrol would print them, without their newlines.

    Returns:
        The lines joined, each ending with a newline. Trailing spaces are kept.
    """
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def json_body(
    collection: str,
    items: Sequence[object],
    *,
    document: Mapping[str, object] | None = None,
    data_parser: str = DEFAULT_DATA_PARSER,
    cluster: str = DEFAULT_CLUSTER,
) -> bytes:
    """Build the body of a json file: one compact document with the collection and its metadata.

    Args:
        collection: the top-level key of the item list: ``"jobs"``, ``"associations"`` or
            ``"qos"``.
        items: the collection's items.
        document: other top-level keys (for jobs, ``last_backfill`` and ``last_update``). The
            ``meta``, ``errors`` and ``warnings`` keys get the usual shape unless given here.
        data_parser: the ``meta.plugin.data_parser`` value.
        cluster: the ``meta.slurm.cluster`` value.

    Returns:
        One line of compact JSON, with a trailing newline, as ``SLURM_JSON=compact`` prints it.
    """
    top: dict[str, object] = {
        "meta": {
            "plugin": {
                "type": "openapi/slurmctld",
                "name": "Slurm OpenAPI slurmctld",
                "data_parser": data_parser,
            },
            "client": {"source": "slurmsnap test", "user": "alice", "group": "staff"},
            "slurm": {
                "version": {"major": "26", "micro": "4", "minor": "05"},
                "release": "26.05.4",
                "cluster": cluster,
            },
        },
        "errors": [],
        "warnings": [],
    }
    if document:
        top.update(document)
    top[collection] = list(items)
    return (json.dumps(top, separators=(",", ":")) + "\n").encode("utf-8")


def make_snapshot(
    source: str,
    body_format: str,
    body: bytes,
    *,
    captured: str = DEFAULT_CAPTURED,
    host: str = DEFAULT_HOST,
    cluster: str | None = DEFAULT_CLUSTER,
    slurm: str = DEFAULT_SLURM,
    command: str | None = None,
    extra_header: Sequence[tuple[str, str]] = (),
    exit_status: int = 0,
    warning: str | None = None,
    raw_header: str | None = None,
) -> bytes:
    """Build a gzipped snapshot file: the header block for ``source``, then ``body``.

    Args:
        source: the source name, e.g. ``"squeue"``. It also decides the default command.
        body_format: ``"records"``, ``"text"`` or ``"json"``, or anything else to make an
            unsupported file.
        body: the bytes after the header, from one of the body builders.
        captured: the ``# captured:`` value, ISO 8601 in UTC with a ``Z``.
        host: the ``# host:`` value.
        cluster: the ``# cluster:`` value; ``None`` writes the line with an empty value, as
            upstream does when its lookup failed.
        slurm: the ``# slurm:`` value.
        command: the command text, written as ``#   `` continuation lines after the empty
            ``# command:`` line, one per line of the text. The default is a plausible command
            for the source.
        extra_header: the source-specific ``(key, value)`` lines, in order, after ``# format:``.
        exit_status: the ``# exit:`` value.
        warning: adds a ``# warning:`` line before ``# exit:``.
        raw_header: replaces the whole generated header block with this text, for tests of
            malformed headers. It is written exactly as given.

    Returns:
        The gzipped file content, as it would sit in a bundle.
    """
    if raw_header is None:
        lines = [
            f"# captured: {captured}",
            f"# host: {host}",
            f"# cluster: {cluster or ''}",
            f"# slurm: {slurm}",
            "# command:",
            *[f"#   {part}" for part in (command or default_command(source)).split("\n")],
            f"# format: {body_format}",
            *[f"# {key}: {value}" for key, value in extra_header],
        ]
        if warning is not None:
            lines.append(f"# warning: {warning}")
        lines.append(f"# exit: {exit_status}")
        header = "".join(f"{line}\n" for line in lines)
    else:
        header = raw_header
    return gzip.compress(header.encode("utf-8") + body, mtime=0)


def default_command(source: str) -> str:
    """Build a plausible command line for a source, for the header's ``# command:`` block.

    Args:
        source: the source name, e.g. ``"scontrol-node"``.

    Returns:
        A command line in the upstream style, with the environment variables upstream sets.
    """
    program = source.split("-")[0]
    return f"SLURM_TIME_FORMAT=%s SLURM_JSON=compact {program} --all show {source.split('-')[-1]}"


def snapshot_name(source: str, captured: str = DEFAULT_CAPTURED) -> str:
    """Derive the file name the contract gives a source captured at a time.

    Args:
        source: the source name.
        captured: the ``# captured:`` value, ISO 8601 in UTC with a ``Z``.

    Returns:
        ``<source>-<YYYYMMDDTHHMMSSZ>.txt.gz``.
    """
    stamp = datetime.fromisoformat(captured.replace("Z", "+00:00")).astimezone(UTC)
    return f"{source}-{stamp.strftime('%Y%m%dT%H%M%SZ')}.txt.gz"


def make_bundle(directory: Path, files: Mapping[str, bytes], *, as_tgz: bool = False) -> Path:
    """Write snapshot files into a bundle: a directory, or a ``.tgz`` of one.

    Args:
        directory: where to write. Created if needed. With ``as_tgz`` the tarball is written
            next to it as ``<directory>.tgz`` and its members sit under the directory's name.
        files: file name → gzipped content, as ``make_snapshot`` returns it.
        as_tgz: write a tarball instead of a directory.

    Returns:
        The path to ingest: the directory, or the tarball.
    """
    if not as_tgz:
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (directory / name).write_bytes(content)
        return directory
    tarball = directory.with_suffix(".tgz")
    with tarfile.open(tarball, "w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(f"{directory.name}/{name}")
            info.size = len(content)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(content))
    return tarball
