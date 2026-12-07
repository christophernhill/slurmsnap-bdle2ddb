"""The `sprio` source: one record per eligible pending job per partition.

The design is plans/tables/core.sprio_priority.md. The ``Table`` declarations below are the
one home of the table's columns (D-017); the design file points here.

Three notes that are easy to miss:

- The header row holds sprio's format specifiers (``%A``, ``%a``, …), not titles, because the
  titles repeat: ``PARTITION`` names ``%P``, ``%p`` and ``%r``. So every column's source is a
  specifier, matched case-sensitively. For a priority factor, the upper-case letter is the
  weighted value and the lower-case letter the normalized one (AGENTS.md §4.3).
- ``# blanked:`` lists the specifiers upstream emptied after sprio crashed on them. Their
  columns are NULL in that file, with one ``blanked_field`` issue each. When a key specifier is
  blanked, the file gets no ``core`` rows.
- A body that is the header row alone means no eligible pending job. It is not an issue.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import NAME, NUMBER, TEXT, integer, real, text
from slurmsnap_ingest.bodies.records import RecordsBody
from slurmsnap_ingest.columns import Column, RawOnly, Table, provenance_columns
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "sprio"

#: The header key that lists the specifiers upstream blanked (upstream C14-C16 §3).
BLANKED_HEADER_KEY = "blanked"

#: A format specifier: a percent sign and one letter, matched case-sensitively.
SPECIFIER = re.compile(r"%[A-Za-z]")


def specifier_column(
    name: str, specifier: str, title: str, description: str, *, column_type: str = "VARCHAR"
) -> Column:
    """Declare a column read from one specifier.

    Args:
        name: the column name.
        specifier: the format specifier, ``%A``.
        title: the specifier's ``# names:`` title, for the description.
        description: what the column holds.
        column_type: ``VARCHAR`` (``text``), ``BIGINT`` (``integer``) or ``DOUBLE`` (``real``).

    Returns:
        The column.
    """
    parsers = {"VARCHAR": (text, NAME), "BIGINT": (integer, NUMBER), "DOUBLE": (real, NUMBER)}
    parse, profile = parsers[column_type]
    return Column(
        name,
        column_type,
        f"{description} From {specifier} ({title}).",
        source=specifier,
        parse=parse,
        profile=profile,
        null_means="not in this file or blanked",
    )


def factor_columns(stem: str, letter: str, title: str, description: str) -> tuple[Column, Column]:
    """Declare the weighted and the normalized column of one priority factor.

    Args:
        stem: the factor's name in full words, ``fair_share``.
        letter: the factor's letter in lower case, ``f``. The upper-case form is the weighted
            value.
        title: the ``# names:`` title the two specifiers share.
        description: what the factor is.

    Returns:
        ``<stem>_weighted`` (``BIGINT``) and ``<stem>_normalized`` (``DOUBLE``).
    """
    return (
        specifier_column(
            f"{stem}_weighted",
            f"%{letter.upper()}",
            title,
            f"{description}, weighted: the integer added to the priority.",
            column_type="BIGINT",
        ),
        specifier_column(
            f"{stem}_normalized",
            f"%{letter}",
            title,
            f"{description}, normalized: a fraction in [0, 1].",
            column_type="DOUBLE",
        ),
    )


def cluster_is_null_or_matches_file(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check the raw-only ``%c``: ``(null)`` on an unfederated cluster, or the file's cluster.

    Args:
        values: the record's printed values.
        row: the parsed row, with ``cluster`` from the file.

    Returns:
        True when the field agrees with the file.
    """
    printed = values.get("%c", "")
    return TEXT.is_null(printed) or printed == row["cluster"]


PRIORITY = Table(
    name="core.sprio_priority",
    source=SOURCE_NAME,
    grain="one per eligible pending job per partition",
    key=("job_id", "partition"),
    position_column="record_no",
    description=(
        "One row per eligible pending job per partition: the job's priority and each factor "
        "the multifactor plugin added to it, weighted and normalized, as sprio printed them."
    ),
    columns=provenance_columns("record_no")
    + (
        Column(
            "job_id",
            "BIGINT",
            "The job record's id; part of the key. An array whose pending tasks are not split "
            "off has one row per partition under the master id. From %i (JOBID).",
            source="%i",
            parse=integer,
            profile=NUMBER,
            nullable=False,
        ),
        Column(
            "partition",
            "VARCHAR",
            "One partition name; part of the key. A multi-partition job has one row per "
            "partition. From %r (PARTITION).",
            source="%r",
            parse=text,
            profile=NAME,
            nullable=False,
        ),
        specifier_column(
            "sluid", "%s", "SLUID", "Slurm's unique id of the job record, one per job."
        ),
        specifier_column("user_name", "%u", "USER", "The job's user."),
        specifier_column("account", "%o", "ACCOUNT", "The job's account."),
        specifier_column(
            "qos", "%n", "QOSNAME", "The job's QOS name. The QOS factor is qos_weighted."
        ),
        specifier_column(
            "priority",
            "%Y",
            "PRIORITY",
            "The job's priority in this partition: the sum of the weighted factors less nice. "
            "The same number as squeue_job.priority.",
            column_type="BIGINT",
        ),
        specifier_column(
            "priority_normalized",
            "%y",
            "PRIORITY",
            "The priority normalized, as squeue_job.priority_normalized.",
            column_type="DOUBLE",
        ),
        specifier_column(
            "nice",
            "%N",
            "NICE",
            "The nice value, signed; subtracted from the sum of the factors.",
            column_type="BIGINT",
        ),
        *factor_columns("age", "a", "AGE", "The age factor"),
        *factor_columns("assoc", "b", "ASSOC", "The association factor"),
        *factor_columns("fair_share", "f", "FAIRSHARE", "The fair-share factor"),
        *factor_columns("job_size", "j", "JOBSIZE", "The job-size factor"),
        *factor_columns(
            "partition", "p", "PARTITION", "The partition factor of the partition in partition"
        ),
        *factor_columns("qos", "q", "QOS", "The QOS factor"),
        specifier_column(
            "site_weighted",
            "%S",
            "SITE",
            "The site factor. sprio has no normalized form of it.",
            column_type="BIGINT",
        ),
        Column(
            "tres_weighted_printed",
            "VARCHAR",
            "The weighted TRES factors as printed, kept whole until a bundle shows their form "
            "(design §12). From %T (TRES).",
            source="%T",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "tres_normalized_printed",
            "VARCHAR",
            "The normalized TRES factors as printed, kept whole until a bundle shows their form "
            "(design §12). From %t (TRES).",
            source="%t",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
    ),
    raw_only=(
        RawOnly(
            "%c",
            "provenance",
            "The cluster name, which the file's # cluster: line already gives. sprio prints "
            "(null) for it on an unfederated cluster.",
            check=cluster_is_null_or_matches_file,
        ),
    ),
)

TABLES = (PRIORITY,)


def blanked_specifiers(context: FileContext) -> list[str]:
    """Read the specifiers that upstream blanked from the ``# blanked:`` header line.

    Args:
        context: the file, with its header.

    Returns:
        The specifiers, in the line's order. Empty when the header has no such line.
    """
    line = context.header.extra.get(BLANKED_HEADER_KEY, "")
    return SPECIFIER.findall(line.split("(")[0])


def rows(context: FileContext, body: RecordsBody) -> Iterator[TableRow]:
    """Turn the file's records into ``core`` rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        body: the records reader's output: the header row of specifiers and the records.

    Yields:
        ``(table name, row)`` pairs for the one table. Nothing when a key specifier is blanked.
    """
    blanked = [spec for spec in blanked_specifiers(context) if spec in body.header]
    key_blanked = False
    for specifier in blanked:
        column = next((c for c in PRIORITY.columns if c.source == specifier), None)
        if column is None:
            continue
        is_key = column.name in PRIORITY.key
        key_blanked = key_blanked or is_key
        context.issues.append(
            Issue(
                "blanked_field",
                f"{specifier} was blanked upstream; {column.name} is NULL in this file"
                + (": a key, so the file gets no core rows" if is_key else ""),
                field=specifier,
                action="no core rows" if is_key else "column NULL",
            )
        )
    if key_blanked:
        return
    mappings = (
        (
            record.record_no,
            {
                spec: ("" if spec in blanked else value)
                for spec, value in zip(body.header, record.fields, strict=True)
            },
        )
        for record in body.records
    )
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(name=SOURCE_NAME, format="records", tables=TABLES, rows=rows)
