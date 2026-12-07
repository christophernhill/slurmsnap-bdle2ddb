"""The `sacctmgr-qos` source: one JSON item per QOS known to slurmdbd.

The design is plans/tables/core.sacctmgr_qos.md. The ``Table`` declarations below are the one
home of the tables' columns (D-017); the design file points here. One parent, ``sacctmgr_qos``,
and two children: the QOS this one may preempt, and the TRES limits in the limit form of the
TRES shape, with their names from ``sources/sacctmgr_limits.py``.

Two notes that are easy to miss:

- A QOS may be named ``unlimited`` *(example)*. Name columns use the ``NAME`` profile, under
  which no word is a sentinel (D-015).
- QOS are global to slurmdbd, not per cluster. The ``cluster`` column is provenance only.
"""

from __future__ import annotations

from collections.abc import Iterator

from slurmsnap_common.values import DURATION, NAME, TEXT, minutes_s
from slurmsnap_ingest.bodies.jsondoc import JsonDoc
from slurmsnap_ingest.columns import (
    Column,
    Table,
    json_scalar_column,
    json_text_column,
    json_wrapper_column,
    name_list_table,
    provenance_columns,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import flatten_json, rows_from_mappings
from slurmsnap_ingest.sources.sacctmgr_limits import QOS_LIMIT_PATHS, limit_lists
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "sacctmgr-qos"

#: The data_parser versions these declarations were checked on (design §11).
TESTED_DATA_PARSERS = frozenset({"data_parser/v0.0.45"})


def limit_columns(
    name: str,
    path: str,
    description: str,
    *,
    column_type: str = "BIGINT",
    unit: str | None = "count",
    minutes: bool = False,
) -> tuple[Column, Column]:
    """Declare a wrapped number that Slurm can make infinite, with its ``_unlimited`` partner.

    Args:
        name: the column name, ending in ``_s`` for a time.
        path: the JSON path of the wrapper.
        description: what the number is, with Slurm's name for it.
        column_type: ``BIGINT`` or ``DOUBLE``.
        unit: ``count``, ``seconds``, ``factor``, ``fraction`` or None.
        minutes: the JSON number is minutes (a wall-clock limit); the column is seconds.

    Returns:
        The column and its ``BOOLEAN`` partner.
    """
    stem = name.removesuffix("_s")
    return (
        json_wrapper_column(
            name,
            path,
            description,
            column_type=column_type,
            unit="seconds" if minutes else unit,
            null_means="not set or unlimited",
            unlimited_column=f"{stem}_unlimited",
            then=minutes_s if minutes else None,
            then_profile=DURATION if minutes else None,
        ),
        unlimited_column(name, f"True when {path} is infinite."),
    )


QOS = Table(
    name="core.sacctmgr_qos",
    source=SOURCE_NAME,
    grain="one per QOS",
    key=("qos_id",),
    position_column="item_no",
    description=(
        "One row per QOS known to slurmdbd, with its priority, usage factor, flags, preemption "
        "settings and scalar limits as typed columns (D-009)."
    ),
    columns=provenance_columns("item_no")
    + (
        json_scalar_column("qos_id", "BIGINT", "id", "The QOS id; the key.", nullable=False),
        json_text_column(
            "qos",
            "name",
            "The QOS name: unique in a file, and the join key from the job tables. No word is a "
            "sentinel here; a QOS may be named unlimited.",
            profile=NAME,
            null_means="not in this file",
        ),
        json_text_column("description", "description", "Free text.", profile=TEXT),
        json_scalar_column(
            "flags",
            "VARCHAR[]",
            "flags",
            "Slurm's upper-case QOS flag words: PARTITION_TIME_LIMIT, DENY_LIMIT, ... An empty "
            "list is [].",
            null_means="not in this file",
        ),
        *limit_columns(
            "priority",
            "priority",
            "The QOS priority. sprio's qos_normalized is this divided by the largest priority "
            "in the file.",
            unit=None,
        ),
        *limit_columns(
            "usage_factor",
            "usage_factor",
            "UsageFactor: how much usage a job charges; 1.0 by default.",
            column_type="DOUBLE",
            unit="factor",
        ),
        *limit_columns(
            "usage_threshold",
            "usage_threshold",
            "UsageThreshold: the fair-share level below which jobs stop being scheduled. "
            "Slurm prints infinite when none is set.",
            column_type="DOUBLE",
            unit="fraction",
        ),
        *limit_columns(
            "limit_factor",
            "limits.factor",
            "LimitFactor: scales the association limits of jobs in this QOS. Slurm prints "
            "infinite when none is set.",
            column_type="DOUBLE",
            unit="factor",
        ),
        json_scalar_column(
            "grace_time_s",
            "BIGINT",
            "limits.grace_time",
            "GraceTime: the preemption grace time. The JSON number is seconds (design §12).",
            unit="seconds",
            null_means="not in this file",
        ),
        json_scalar_column(
            "preempt_mode",
            "VARCHAR[]",
            "preempt.mode",
            "Slurm's preemption mode words: DISABLED, REQUEUE, SUSPEND, ...",
            null_means="not in this file",
        ),
        *limit_columns(
            "preempt_exempt_time_s",
            "preempt.exempt_time",
            "PreemptExemptTime: how long a job runs before it may be preempted. The JSON number "
            "is seconds (design §12).",
            unit="seconds",
        ),
        *limit_columns(
            "grp_jobs", "limits.max.active_jobs.count", "GrpJobs: running jobs in the QOS."
        ),
        *limit_columns(
            "grp_jobs_accrue",
            "limits.max.active_jobs.accruing",
            "GrpJobsAccrue: jobs accruing age.",
        ),
        *limit_columns(
            "grp_submit_jobs", "limits.max.jobs.count", "GrpSubmitJobs: submitted jobs in the QOS."
        ),
        *limit_columns(
            "grp_wall_s",
            "limits.max.wall_clock.per.qos",
            "GrpWall: the wall-clock budget of the QOS. The JSON is minutes.",
            minutes=True,
        ),
        *limit_columns(
            "max_jobs_per_user",
            "limits.max.jobs.active_jobs.per.user",
            "MaxJobsPerUser: running jobs per user.",
        ),
        *limit_columns(
            "max_jobs_per_account",
            "limits.max.jobs.active_jobs.per.account",
            "MaxJobsPerAccount: running jobs per account.",
        ),
        *limit_columns(
            "max_submit_jobs_per_user",
            "limits.max.jobs.per.user",
            "MaxSubmitJobsPerUser: submitted jobs per user.",
        ),
        *limit_columns(
            "max_submit_jobs_per_account",
            "limits.max.jobs.per.account",
            "MaxSubmitJobsPerAccount: submitted jobs per account.",
        ),
        *limit_columns(
            "max_jobs_accrue_per_user",
            "limits.max.accruing.per.user",
            "MaxJobsAccruePerUser: jobs accruing age per user.",
        ),
        *limit_columns(
            "max_jobs_accrue_per_account",
            "limits.max.accruing.per.account",
            "MaxJobsAccruePerAccount: jobs accruing age per account.",
        ),
        *limit_columns(
            "max_wall_s",
            "limits.max.wall_clock.per.job",
            "MaxWall: the longest time limit of one job. The JSON is minutes.",
            minutes=True,
        ),
        *limit_columns(
            "min_priority_threshold",
            "limits.min.priority_threshold",
            "MinPrioThreshold. Slurm prints infinite when none is set.",
            unit=None,
        ),
    ),
)

# The JSON list is explicit: no ALL word and no negation. Each value names a qos of the file.
QOS_PREEMPT = name_list_table(
    QOS, "qos", {None: "preempt.list"}, profile=NAME, all_word=None, suffix="_preempt"
)
QOS_TRES_LIMIT = tres_table(QOS, limit_lists(QOS_LIMIT_PATHS), limit_variant=True)

TABLES = (QOS, QOS_PREEMPT, QOS_TRES_LIMIT)


def rows(context: FileContext, doc: JsonDoc) -> Iterator[TableRow]:
    """Turn the file's ``qos`` items into ``core`` rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        doc: the JSON reader's document, with its items.

    Yields:
        ``(table name, row)`` pairs for the three tables.
    """
    if doc.data_parser not in TESTED_DATA_PARSERS:
        context.issues.append(
            Issue(
                "data_parser_unknown",
                f"meta.plugin.data_parser is {doc.data_parser!r}; the declarations were "
                f"checked on {sorted(TESTED_DATA_PARSERS)}",
            )
        )
    if not doc.items and context.header.exit_status == 0:
        # every slurmdbd has at least the normal QOS
        context.issues.append(Issue("empty_collection", "the qos collection is empty"))
    mappings = ((item_no, flatten_json(item)) for item_no, item in enumerate(doc.items, 1))
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME,
    format="json",
    tables=TABLES,
    rows=rows,
    tested_data_parsers=TESTED_DATA_PARSERS,
)
