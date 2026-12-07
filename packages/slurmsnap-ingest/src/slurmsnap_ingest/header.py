"""Reader for the header block of a snapshot file.

The header is the ``# key: value`` lines up to and including ``# exit:`` (AGENTS.md §4.2,
upstream ``../scripts/AGENTS.md`` §4). Every header line starts with ``#``. The ``# command:``
line has an empty value. The ``#   …`` lines after it hold the shell text. The reader keeps that
text exactly and never parses it.

A body line can also start with ``#``. So the reader does not filter on ``#``. It stops at the
``# exit:`` line. If it meets a line that does not start with ``#`` first, the header is
malformed, and the reader stops there.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from slurmsnap_ingest.issues import Issue

#: The header keys the contract defines, in their order (AGENTS.md §4.2). Any other key is kept
#: and reported as ``unknown_header_key``.
CONTRACT_KEYS = (
    "captured",
    "host",
    "cluster",
    "slurm",
    "command",
    "format",
    "times",
    "separators",
    "window",
    "records",
    "names",
    "blanked",
    "translated",
    "warning",
    "exit",
)

#: A continuation line of ``# command:`` starts with ``#`` and three spaces.
CONTINUATION_PREFIX = "#   "


class HeaderError(Exception):
    """The header lacks something every file must have, so the file cannot be ingested."""


@dataclass(frozen=True)
class HeaderLine:
    """One header line, kept exactly and split into its key and value.

    Attributes:
        line_no: 1-based line number in the decompressed file.
        key: the key of ``# key: value``. None for a continuation line of ``# command:``.
        value: the text after ``# key: ``. For a continuation line, the line without ``#`` and
            the three spaces; ``''`` for ``# command:`` and for an empty ``# cluster:``.
        text: the line exactly, without its newline.
    """

    line_no: int
    key: str | None
    value: str
    text: str


@dataclass(frozen=True)
class Header:
    """The parsed header block.

    Attributes:
        lines: every header line, in order.
        captured: the ``# captured:`` time, in UTC.
        host: the ``# host:`` value.
        cluster: the ``# cluster:`` value, or None when the line was empty.
        slurm: the ``# slurm:`` value as printed, e.g. ``slurm 26.05.4``.
        command: the ``# command:`` continuation lines' values joined with newlines, verbatim.
        format: the ``# format:`` value: ``records``, ``text``, ``json``, or anything else.
        exit_status: the ``# exit:`` value. None when the header has no such line.
        extra: the source-specific and unknown keys with their values, in order.
        body_offset: the byte offset of the body in the decompressed file.
    """

    lines: tuple[HeaderLine, ...]
    captured: datetime
    host: str
    cluster: str | None
    slurm: str
    command: str
    format: str
    exit_status: int | None
    extra: dict[str, str] = field(default_factory=dict)
    body_offset: int = 0


def parse_header(data: bytes) -> tuple[Header, list[Issue]]:
    """Parse the header block at the start of a decompressed snapshot file.

    Args:
        data: the whole decompressed file.

    Returns:
        The header, and the issues met: ``malformed_header`` when the block ends without an
        ``# exit:`` line, ``unknown_header_key`` for each key outside the contract,
        ``nonzero_exit`` and ``header_warning`` as AGENTS.md §4.2 asks.

    Raises:
        HeaderError: there is no ``# captured:`` line, or its value is not a time, or a key
            every file must have (``host``, ``slurm``, ``format``) is missing.
    """
    lines: list[HeaderLine] = []
    issues: list[Issue] = []
    values: dict[str, str] = {}
    command_lines: list[str] = []
    in_command = False
    offset = 0
    line_no = 0
    ended_by_exit = False
    for raw_line in data.split(b"\n"):
        text = raw_line.decode("utf-8", errors="replace")
        if not text.startswith("#"):
            break
        line_no += 1
        offset += len(raw_line) + 1
        if in_command and text.startswith(CONTINUATION_PREFIX):
            value = text[len(CONTINUATION_PREFIX) :]
            command_lines.append(value)
            lines.append(HeaderLine(line_no, None, value, text))
            continue
        key, _, value = text[1:].partition(":")
        key = key.strip()
        value = value[1:] if value.startswith(" ") else value
        lines.append(HeaderLine(line_no, key, value, text))
        in_command = key == "command"
        if key not in CONTRACT_KEYS:
            issues.append(
                Issue(
                    "unknown_header_key",
                    f"header key {key!r} is not in the contract",
                    field=key,
                    position=line_no,
                )
            )
        values.setdefault(key, value)
        if key == "exit":
            ended_by_exit = True
            break
    if not ended_by_exit:
        issues.append(
            Issue(
                "malformed_header",
                f"no '# exit:' line; the header ends after line {line_no}",
                position=line_no,
            )
        )
    for required in ("captured", "host", "slurm", "format"):
        if required not in values:
            raise HeaderError(f"the header has no '# {required}:' line")
    exit_status = _exit_status(values.get("exit"))
    if exit_status not in (None, 0):
        issues.append(Issue("nonzero_exit", f"# exit: {exit_status}"))
    if "warning" in values:
        issues.append(Issue("header_warning", values["warning"]))
    extra = {
        key: value
        for key, value in values.items()
        if key not in ("captured", "host", "cluster", "slurm", "command", "format", "exit")
    }
    header = Header(
        lines=tuple(lines),
        captured=parse_captured(values["captured"]),
        host=values["host"],
        cluster=values.get("cluster") or None,
        slurm=values["slurm"],
        command="\n".join(command_lines),
        format=values["format"],
        exit_status=exit_status,
        extra=extra,
        body_offset=offset,
    )
    return header, issues


def parse_captured(value: str) -> datetime:
    """Parse a ``# captured:`` value.

    Args:
        value: ISO 8601 in UTC with a trailing ``Z``, e.g. ``2026-11-14T03:47:12Z``.

    Returns:
        The time, timezone-aware in UTC.

    Raises:
        HeaderError: the value is not such a time.
    """
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as err:
        raise HeaderError(f"'# captured: {value}' is not an ISO 8601 time") from err
    if parsed.tzinfo is None:
        raise HeaderError(f"'# captured: {value}' has no time zone; the contract uses Z")
    return parsed.astimezone(UTC)


def stamp_of(captured: datetime) -> str:
    """Format a capture time as the file-name stamp the contract derives from it.

    Args:
        captured: the ``# captured:`` time.

    Returns:
        ``YYYYMMDDTHHMMSSZ`` in UTC.
    """
    return captured.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _exit_status(value: str | None) -> int | None:
    """Read the ``# exit:`` value.

    Args:
        value: the text after ``# exit:``, or None when the line is absent.

    Returns:
        The status as an integer, or None when absent or not a number.
    """
    if value is None:
        return None
    try:
        return int(value.strip())
    except ValueError:
        return None
