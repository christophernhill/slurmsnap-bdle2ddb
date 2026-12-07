"""Reader for a records body: a header row of field names, then records of fields.

The layout is AGENTS.md §4.3. Fields are separated by TAB + 0x1f. Each record ends with
0x1e + newline. A value may contain a newline, so the reader never splits on a newline alone.

The separators decide. The reader checks every record's field count against the header row.
When the terminators do not agree with the separators, the reader splits the rest of the body
by counting separators (implementation-plan.md §6.3). The sacct files written before the fix
of 2026-11-13 need this. On a correct file the check never fires. The check always runs.

A newline inside the last field cannot be caught by counting (AGENTS.md §9). The stray text
lands in the first field of the next record. When the caller says which fields may hold a
newline, the reader reports a newline anywhere else as ``suspect_record``. The source modules
derive that set from their declarations. Until then, the check is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from slurmsnap_ingest.issues import Issue

FIELD_SEPARATOR = b"\t\x1f"
RECORD_TERMINATOR = b"\x1e\n"


class RecordsError(Exception):
    """The body is not a records body at all: no header row, or bytes that are not UTF-8."""


@dataclass(frozen=True)
class Record:
    """One record, split into its fields.

    Attributes:
        record_no: 1-based record number in the body, counted after re-splitting. The header
            row is not a record.
        fields: the values, exactly as printed, one per header-row field.
    """

    record_no: int
    fields: tuple[str, ...]


@dataclass(frozen=True)
class UnsplittableStretch:
    """A stretch of the body that could not be split into whole records (``malformed_record``).

    Attributes:
        record_no: the first record number the stretch takes in the body's sequence.
        record_no_last: the last one: the stretch covers that many terminated records.
        text: the stretch's bytes decoded, separators and terminators included.
    """

    record_no: int
    record_no_last: int
    text: str


@dataclass
class RecordsBody:
    """A records body, read.

    Attributes:
        header: the header row's field names, in order.
        records: the records that split into the right number of fields.
        unsplittable: the stretches that did not, for ``raw.unsplittable_record``.
        issues: ``record_resplit``, ``malformed_record`` and ``suspect_record`` issues.
    """

    header: tuple[str, ...]
    records: list[Record] = field(default_factory=list)
    unsplittable: list[UnsplittableStretch] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


def read_records(body: bytes, multiline_fields: frozenset[str] | None) -> RecordsBody:
    """Read a records body.

    Args:
        body: the bytes after the header block.
        multiline_fields: the names of the fields whose values may hold a newline, or None to
            skip the newline check.

    Returns:
        The header row, the records, the unsplittable stretches and the issues.

    Raises:
        RecordsError: the body has no terminated header row, or holds bytes that are not UTF-8.
    """
    header_bytes, terminator, rest = body.partition(RECORD_TERMINATOR)
    if not terminator:
        raise RecordsError("the body has no terminated header row")
    header = tuple(_decode(header_bytes, "the header row").split(FIELD_SEPARATOR.decode()))
    want = len(header) - 1
    result = RecordsBody(header=header)

    chunks = rest.split(RECORD_TERMINATOR)
    if chunks and chunks[-1] == b"":
        chunks.pop()  # the body ends with a terminator, as it should
    first_wrong = next(
        (i for i, chunk in enumerate(chunks) if chunk.count(FIELD_SEPARATOR) != want), None
    )
    if first_wrong is None:
        for number, chunk in enumerate(chunks, 1):
            result.records.append(Record(number, _fields(chunk, number)))
    else:
        for number, chunk in enumerate(chunks[:first_wrong], 1):
            result.records.append(Record(number, _fields(chunk, number)))
        _resplit(RECORD_TERMINATOR.join(chunks[first_wrong:]), want, first_wrong + 1, result)

    if multiline_fields is not None:
        _check_newlines(result, multiline_fields)
    return result


def _resplit(stretch: bytes, want: int, first_number: int, result: RecordsBody) -> None:
    """Split a stretch whose terminators cannot be trusted. Count separators instead.

    The function walks the physical lines. The terminator counts as a line break. A record ends on
    the line where its separator count reaches ``want``.

    When that line ends with the terminator byte, the byte is the terminator, and the function
    drops it. A terminator byte anywhere else was placed late by the writer. It stays inside the
    value, so that ``raw`` keeps every byte (D-026).

    Text at the end that never reaches ``want`` becomes one unsplittable stretch.

    Args:
        stretch: the bytes from the first wrong record to the end of the body, terminators
            included, without the final terminator.
        want: the separators a record must hold: the header row's field count minus one.
        first_number: the record number of the first record in the stretch.
        result: where records, stretches and issues are appended.
    """
    lines = stretch.split(b"\n")
    number = first_number
    current: list[bytes] = []
    count = 0
    for line in lines:
        current.append(line)
        count += line.count(FIELD_SEPARATOR)
        if count >= want:
            record_bytes = b"\n".join(current)
            if record_bytes.endswith(b"\x1e"):
                record_bytes = record_bytes[:-1]
            if count > want:
                # Cannot happen when every line adds at most the separators it holds; kept so
                # that a surprise is recorded rather than silently split.
                _add_unsplittable(result, number, record_bytes + RECORD_TERMINATOR)
            else:
                result.records.append(Record(number, _fields(record_bytes, number)))
                result.issues.append(
                    Issue(
                        "record_resplit",
                        f"record {number} was re-split by its separators; the terminators of "
                        "this file disagree with them",
                        position=number,
                    )
                )
            number += 1 + record_bytes.count(b"\x1e")
            current, count = [], 0
    if current and b"".join(current):
        _add_unsplittable(result, number, b"\n".join(current) + RECORD_TERMINATOR)


def _add_unsplittable(result: RecordsBody, number: int, text: bytes) -> None:
    """Record a stretch that could not be split, with the record numbers it occupies.

    Args:
        result: where the stretch and its issue are appended.
        number: the first record number the stretch takes.
        text: the stretch's bytes, terminators included.
    """
    covered = max(1, text.count(RECORD_TERMINATOR))
    result.unsplittable.append(
        UnsplittableStretch(number, number + covered - 1, _decode(text, f"record {number}"))
    )
    result.issues.append(
        Issue(
            "malformed_record",
            f"records {number} to {number + covered - 1} could not be split into "
            f"{len(result.header)} fields",
            position=number,
        )
    )


def _check_newlines(result: RecordsBody, multiline_fields: frozenset[str]) -> None:
    """Report a newline in a field that may not hold one (``suspect_record``).

    Args:
        result: the body read so far. Issues are appended to it.
        multiline_fields: the names of the fields whose values may hold a newline.
    """
    for record in result.records:
        for position, value in enumerate(record.fields):
            if "\n" in value and result.header[position] not in multiline_fields:
                result.issues.append(
                    Issue(
                        "suspect_record",
                        f"a newline in field {result.header[position]!r}, which cannot hold one; "
                        "a value of the previous record may have spilled over",
                        field=result.header[position],
                        position=record.record_no,
                    )
                )
                break


def _fields(chunk: bytes, number: int) -> tuple[str, ...]:
    """Split one record's bytes into its fields.

    Args:
        chunk: the record's bytes, without its terminator.
        number: the record number, for the error message.

    Returns:
        The field values.

    Raises:
        RecordsError: the bytes are not UTF-8.
    """
    return tuple(_decode(chunk, f"record {number}").split(FIELD_SEPARATOR.decode()))


def _decode(data: bytes, what: str) -> str:
    """Decode body bytes as UTF-8.

    Args:
        data: the bytes.
        what: what they are, for the error message.

    Returns:
        The text.

    Raises:
        RecordsError: the bytes are not valid UTF-8.
    """
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise RecordsError(f"{what} holds bytes that are not UTF-8: {err}") from err
