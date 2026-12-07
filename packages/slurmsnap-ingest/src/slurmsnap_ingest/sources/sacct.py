"""The `sacct` source: the jobs, array tasks and steps active in a time window.

One records body fills two parent tables. A record whose ``JobID`` has no ``.`` is a job or an
array task, and goes to ``core.sacct_job``. A record whose ``JobID`` has a ``.`` is a step, and
goes to ``core.sacct_step`` (D-006, D-013). Each parent has its shape children. The step table
also has ``core.sacct_step_tres_usage``, which ``tres_usage_rows`` builds from the 16
``TRESUsage*`` fields.

The designs are plans/tables/core.sacct_job.md and plans/tables/core.sacct_step.md. The
declarations below are the one home of the columns (D-017). Where a declaration departs from
the design's Stage-2 column table, its comment says why.

This module knows sacct's fields and printed forms. It knows nothing about DuckDB.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import (
    DURATION,
    NAME,
    NUMBER,
    SIZE,
    TEXT,
    TIME,
    TresItem,
    ValueProfile,
    duration_s,
    epoch,
    exit_code,
    integer,
    job_ref,
    size_bytes,
    state,
    text,
    tres_list,
    word_list,
)
from slurmsnap_common.values.sizes import BareUnit
from slurmsnap_common.values.times import SECONDS_PER_MINUTE
from slurmsnap_ingest.bodies.records import RecordsBody
from slurmsnap_ingest.columns import (
    ORD,
    Column,
    ListSource,
    RawOnly,
    Table,
    child_leading_columns,
    node_list_table,
    partition_list_table,
    provenance_columns,
    single_partition,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import known_sources, rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "sacct"

#: sacct prints ``None assigned`` in ``NodeList`` when a job has no nodes yet *(example: 6,535
#: rows)*. It means "no nodes", like a sentinel (core.sacct_job.md §14).
NONE_ASSIGNED = TEXT.with_nulls("None assigned")

#: sacct prints ``Partition_Limit`` in ``Timelimit`` and ``TimelimitRaw`` when a job has no time
#: limit of its own *(example: 16 rows)*. The limit is the partition's. Here the column is "not
#: set" (core.sacct_job.md §12).
PARTITION_LIMIT = DURATION.with_nulls("Partition_Limit")

#: The options of the ``AllocTRES`` and ``ReqTRES`` lists (core.sacct_job.md §14).
TRES_LIST_OPTIONS = {"context": "alloc", "profile": TEXT}

#: ``gres`` usage types whose unit is not settled yet (core.sacct_step.md §12). They get
#: ``unit = 'unknown'`` and no ``unknown_tres_type`` issue, because the departure is declared.
UNSETTLED_GRES_USAGE = frozenset({"gpumem", "gpuutil"})

#: The 16 ``TRESUsage*`` fields are ``TRESUsage<Direction><Statistic>[Node|Task]``. The value
#: lists exist for every direction and statistic. The ``Node`` and ``Task`` lists exist only
#: for ``Max`` and ``Min``, the statistics that have an extreme (core.sacct_step.md §14.1).
USAGE_DIRECTIONS = {"In": "in", "Out": "out"}
USAGE_STATISTICS = {"Ave": "ave", "Max": "max", "Min": "min", "Tot": "tot"}
EXTREME_STATISTICS = frozenset({"max", "min"})
PARTNER_SUFFIXES = ("Node", "Task")

#: ``energy`` has no task, so a ``…Task`` list never holds it *(example: in no ``…Task`` list)*.
#: A missing ``…Task`` partner for ``energy`` is not a ``paired_list_mismatch``.
TRES_WITHOUT_TASK = frozenset({"energy"})


def usage_field(direction: str, statistic: str, suffix: str = "") -> str:
    """Spell one ``TRESUsage*`` field name.

    Args:
        direction: ``In`` or ``Out``, as printed.
        statistic: ``Ave``, ``Max``, ``Min`` or ``Tot``, as printed.
        suffix: ``Node``, ``Task``, or nothing for the value list.

    Returns:
        The field name, for example ``TRESUsageInMaxNode``.
    """
    return f"TRESUsage{direction}{statistic}{suffix}"


#: All 16 ``TRESUsage*`` fields. ``tres_usage_rows`` reads them; no column maps them.
USAGE_FIELDS = frozenset(
    usage_field(direction, statistic, suffix)
    for direction in USAGE_DIRECTIONS
    for statistic, short in USAGE_STATISTICS.items()
    for suffix in ("", *PARTNER_SUFFIXES)
    if suffix == "" or short in EXTREME_STATISTICS
)


# ----------------------------------------------------------------------------- column makers
# sacct has more than a hundred columns of a few kinds. Each maker writes one kind once. A
# column that may not be NULL has no "NULL means" phrase.


def integer_column(
    name: str,
    source: str,
    description: str,
    *,
    unit: str | None = None,
    null_means: str = "not set",
) -> Column:
    """Declare a ``BIGINT`` column read from a printed integer.

    Args:
        name: the column name.
        source: the header field.
        description: what the number is.
        unit: ``count``, ``seconds``, ``joules`` or None for an id.
        null_means: the phrases of plans/tables/README.md §7 for this column.

    Returns:
        The column.
    """
    return Column(
        name,
        "BIGINT",
        description,
        source=source,
        parse=integer,
        profile=NUMBER,
        unit=unit,
        null_means=null_means,
    )


def time_column(name: str, source: str, description: str, *, null_means: str = "not set") -> Column:
    """Declare a ``TIMESTAMP`` column read from epoch seconds.

    Args:
        name: the column name, with the ``_at`` suffix.
        source: the header field.
        description: which moment it is.
        null_means: the phrases of plans/tables/README.md §7 for this column.

    Returns:
        The column, in UTC.
    """
    return Column(
        name,
        "TIMESTAMP",
        description,
        source=source,
        parse=epoch,
        profile=TIME,
        unit="UTC",
        null_means=null_means,
    )


def duration_column(
    name: str,
    source: str,
    description: str,
    *,
    fractional: bool = False,
    profile: ValueProfile = DURATION,
    unlimited: str | None = None,
    null_means: str | None = None,
) -> Column:
    """Declare a column of seconds read from a printed ``[D-]H:MM:SS`` duration.

    Args:
        name: the column name, with the ``_s`` suffix.
        source: the header field.
        description: what the duration measures.
        fractional: the field prints ``MM:SS.fff`` (sacct's CPU times); the column is ``DOUBLE``.
        profile: which words mean NULL or unlimited.
        unlimited: the paired ``_unlimited`` column, when the field can print ``UNLIMITED``.
        null_means: the phrases of plans/tables/README.md §7 for this column. By default
            ``not set``, or ``not set, or unlimited`` when the field can be unlimited.

    Returns:
        The column.
    """
    if null_means is None:
        null_means = "not set or unlimited" if unlimited else "not set"
    return Column(
        name,
        "DOUBLE" if fractional else "BIGINT",
        description,
        source=source,
        parse=duration_s,
        profile=profile,
        unit="seconds",
        null_means=null_means,
        unlimited_column=unlimited,
    )


def size_column(
    name: str,
    source: str,
    description: str,
    *,
    bare: BareUnit = "B",
    null_means: str = "not set",
) -> Column:
    """Declare a ``BIGINT`` column of bytes read from a printed size.

    Args:
        name: the column name, with the ``_bytes`` suffix.
        source: the header field.
        description: what the size measures.
        bare: the unit of a number without a suffix. ``B`` for the usage fields, which sacct
            prints bare under ``--noconvert`` (core.sacct_step.md §5, "Usage").
        null_means: the phrases of plans/tables/README.md §7 for this column.

    Returns:
        The column.
    """
    return Column(
        name,
        "BIGINT",
        description,
        source=source,
        parse=size_bytes,
        profile=SIZE,
        parse_options={"bare": bare},
        unit="bytes",
        null_means=null_means,
    )


def text_column(
    name: str,
    source: str,
    description: str,
    *,
    profile: ValueProfile = TEXT,
    multiline: bool = False,
    paired_with: str | None = None,
    null_means: str = "not set",
) -> Column:
    """Declare a ``VARCHAR`` column that keeps the printed text.

    Args:
        name: the column name.
        source: the header field.
        description: what the text is.
        profile: which words mean NULL. ``NAME`` for names, under which only the empty string
            is NULL.
        multiline: the value may hold a raw newline (AGENTS.md §4.3).
        paired_with: the child table that holds the parsed form of a ``_printed`` column.
        null_means: the phrases of plans/tables/README.md §7 for this column.

    Returns:
        The column.
    """
    return Column(
        name,
        "VARCHAR",
        description,
        source=source,
        parse=text,
        profile=profile,
        null_means=null_means,
        paired_with=paired_with,
        multiline=multiline,
    )


def identity_column(
    name: str,
    column_type: str,
    source: str,
    take: str,
    description: str,
    *,
    nullable: bool = True,
    null_means: str | None = "not applicable",
) -> Column:
    """Declare one column of a job identity, read from ``JobID`` or ``JobIDRaw`` with ``job_ref``.

    Args:
        name: the column name, a shared name of plans/tables/README.md §4.
        column_type: ``VARCHAR`` or ``BIGINT``.
        source: ``JobID`` or ``JobIDRaw``.
        take: the field of the parsed ``JobRef`` to keep.
        description: what the part is.
        nullable: False for the key columns.
        null_means: the phrases of plans/tables/README.md §7 for this column, or None for a key.

    Returns:
        The column.
    """
    return Column(
        name,
        column_type,
        description,
        source=source,
        parse=job_ref,
        take=take,
        nullable=nullable,
        null_means=None if not nullable else null_means,
    )


# ----------------------------------------------------------------------------- shared columns


def shared_columns(parent_name: str) -> tuple[Column, ...]:
    """Declare the columns of the 31 fields that have a value on job rows and on step rows.

    Both parent tables use these, with the same names, so a job and its steps join and compare
    column for column (core.sacct_job.md §7, "Coverage").

    Args:
        parent_name: the parent table, for the names of the paired child tables.

    Returns:
        The columns, the key ``job_ref`` first.
    """
    return (
        identity_column(
            "job_ref",
            "VARCHAR",
            "JobID",
            "job_ref",
            "The printed identity without the step: N, N_k or N+M (D-006). The key.",
            nullable=False,
        ),
        identity_column(
            "job_id",
            "BIGINT",
            "JobIDRaw",
            "job_id",
            "The numeric id of the record. A pending task not yet split off has its array's id.",
            null_means="not in this file",
        ),
        identity_column(
            "array_job_id", "BIGINT", "JobID", "array_job_id", "The array's id, for an array task."
        ),
        identity_column(
            "array_task_id",
            "BIGINT",
            "JobID",
            "array_task_id",
            "The task index, for an array task.",
        ),
        identity_column(
            "het_job_id", "BIGINT", "JobID", "het_job_id", "The heterogeneous job's leader id."
        ),
        identity_column(
            "het_job_offset", "BIGINT", "JobID", "het_job_offset", "The heterogeneous component."
        ),
        text_column(
            "sluid",
            "SLUID",
            "Slurm's unique id string for the record.",
            profile=NAME,
            null_means="not in this file",
        ),
        text_column(
            "original_sluid",
            "OriginalSLUID",
            "The SLUID before any requeue.",
            profile=NAME,
            null_means="not in this file",
        ),
        integer_column(
            "database_index",
            "DBIndex",
            "slurmdbd's row id for the job record; shared by the job's steps and unsplit tasks.",
            null_means="not in this file",
        ),
        text_column(
            "job_name",
            "JobName",
            "The job's or step's name. User text, so no word is a sentinel.",
            profile=NAME,
            multiline=True,
            null_means="not in this file",
        ),
        text_column(
            "account",
            "Account",
            "The account charged.",
            profile=NAME,
            null_means="not in this file",
        ),
        integer_column("assoc_id", "AssocID", "The association id.", null_means="not in this file"),
        Column(
            "state",
            "VARCHAR",
            "The base state word: RUNNING, COMPLETED, CANCELLED, ... sacct prints no + flags.",
            source="State",
            parse=state,
            take="base",
            null_means="not in this file",
        ),
        Column(
            "cancelled_by_uid",
            "BIGINT",
            "The uid in CANCELLED by <uid>.",
            source="State",
            parse=state,
            take="cancelled_by_uid",
            null_means="not applicable",
        ),
        time_column(
            "submit_at",
            "Submit",
            "When the job was submitted, or the step created. Fixed for life (D-025).",
            null_means="not in this file",
        ),
        time_column(
            "eligible_at",
            "Eligible",
            "When the job became eligible to run.",
            null_means="not in this file",
        ),
        time_column("start_at", "Start", "When it started.", null_means="unknown or not set"),
        time_column("end_at", "End", "When it ended. Unknown while it runs.", null_means="unknown"),
        duration_column("elapsed_s", "Elapsed", "Wall time run.", null_means="not in this file"),
        duration_column(
            "suspended_s", "Suspended", "Time spent suspended.", null_means="not in this file"
        ),
        duration_column(
            "time_limit_s",
            "Timelimit",
            "The time limit. Partition_Limit means the partition's limit applies: NULL.",
            profile=PARTITION_LIMIT,
            unlimited="time_limit_unlimited",
        ),
        unlimited_column("time_limit_s", "True when Timelimit printed UNLIMITED."),
        duration_column(
            "cpu_time_s", "CPUTime", "Elapsed times allocated CPUs.", null_means="not in this file"
        ),
        duration_column(
            "total_cpu_s",
            "TotalCPU",
            "CPU time used, user plus system.",
            fractional=True,
            null_means="not in this file",
        ),
        duration_column(
            "user_cpu_s",
            "UserCPU",
            "CPU time used in user mode.",
            fractional=True,
            null_means="not in this file",
        ),
        duration_column(
            "system_cpu_s",
            "SystemCPU",
            "CPU time used in system mode.",
            fractional=True,
            null_means="not in this file",
        ),
        Column(
            "exit_code",
            "BIGINT",
            "The exit status, from code:signal.",
            source="ExitCode",
            parse=exit_code,
            take="code",
            null_means="not set",
        ),
        Column(
            "exit_signal",
            "BIGINT",
            "The signal that ended it, from code:signal. 0 when none.",
            source="ExitCode",
            parse=exit_code,
            take="signal",
            null_means="not set",
        ),
        integer_column(
            "alloc_cpu_count",
            "AllocCPUS",
            "CPUs allocated.",
            unit="count",
            null_means="not in this file",
        ),
        integer_column(
            "req_cpu_count",
            "ReqCPUS",
            "CPUs requested.",
            unit="count",
            null_means="not in this file",
        ),
        integer_column(
            "alloc_node_count",
            "AllocNodes",
            "Nodes allocated. 0 while pending.",
            unit="count",
            null_means="not in this file",
        ),
        integer_column(
            "req_node_count",
            "ReqNodes",
            "Nodes requested.",
            unit="count",
            null_means="not in this file",
        ),
        integer_column(
            "node_count",
            "NNodes",
            "Nodes: the allocated count once started, the requested count before.",
            unit="count",
            null_means="not in this file",
        ),
        text_column(
            "nodes_printed",
            "NodeList",
            "The hostlist as printed; expanded in the node child.",
            profile=NONE_ASSIGNED,
            paired_with=f"{parent_name}_node",
        ),
        text_column(
            "tres_alloc_printed",
            "AllocTRES",
            "The allocated TRES list as printed; items in the TRES child.",
            paired_with=f"{parent_name}_tres",
        ),
        integer_column(
            "consumed_energy_joules", "ConsumedEnergyRaw", "Energy consumed.", unit="joules"
        ),
        text_column("container", "Container", "The OCI container bundle path."),
        text_column(
            "submit_line",
            "SubmitLine",
            "The command line submitted. Holds raw newlines and blank lines.",
            multiline=True,
        ),
    )


# ----------------------------------------------------------------------------- raw-only fields


def integer_equals(printed: str, value: Any) -> bool:
    """Compare a printed integer with a parsed value, for the raw-only checks.

    Args:
        printed: the raw-only field's value.
        value: the column's value, or None.

    Returns:
        True when both are NULL, or both are the same number. False when the printed value is
        not an integer.
    """
    try:
        parsed = integer(printed, NUMBER)
    except ValueError:
        return False
    return parsed.value == value


def cluster_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``Cluster`` repeats the file's cluster.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    return text(values["Cluster"], NAME) == row["cluster"]


def ncpus_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``NCPUS`` equals ``AllocCPUS``, as sacct defines it.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    return integer_equals(values["NCPUS"], row["alloc_cpu_count"])


def cpu_time_raw_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``CPUTimeRAW`` is ``CPUTime`` in seconds.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    return integer_equals(values["CPUTimeRAW"], row["cpu_time_s"])


def elapsed_raw_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``ElapsedRaw`` is ``Elapsed`` in seconds.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    return integer_equals(values["ElapsedRaw"], row["elapsed_s"])


def time_limit_raw_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``TimelimitRaw`` is ``Timelimit`` in minutes.

    When ``TimelimitRaw`` is a word (``Partition_Limit``, ``UNLIMITED``) or empty, the two fields
    print the same word *(example: 16 of 16)*, and the column is NULL.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    printed = values["TimelimitRaw"]
    if printed.isdigit():
        return int(printed) * SECONDS_PER_MINUTE == row["time_limit_s"]
    return row["time_limit_s"] is None


def consumed_energy_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``ConsumedEnergy`` equals ``ConsumedEnergyRaw``, as it does under --noconvert.

    Args:
        values: the record's printed values.
        row: the parsed row.

    Returns:
        True when they agree.
    """
    return integer_equals(values["ConsumedEnergy"], row["consumed_energy_joules"])


#: The seven fields that stay in ``raw`` on both tables (core.sacct_job.md §7). A ``…Raw`` twin
#: is raw-only where the formatted field is lossless. The integer is the column instead where
#: the formatted twin can be scaled (``ConsumedEnergy``) or disagrees with it (``PlannedCPU``).
RAW_ONLY = (
    RawOnly("Cluster", "provenance", "Repeats the file's # cluster: line.", check=cluster_matches),
    RawOnly(
        "NCPUS",
        "duplicate",
        "sacct defines NCPUS as equivalent to AllocCPUS.",
        check=ncpus_matches,
    ),
    RawOnly(
        "CPUTimeRAW",
        "duplicate",
        "CPUTime in seconds; equal in every row of the example.",
        check=cpu_time_raw_matches,
    ),
    RawOnly(
        "ElapsedRaw",
        "duplicate",
        "Elapsed in seconds; equal in every row of the example.",
        check=elapsed_raw_matches,
    ),
    RawOnly(
        "TimelimitRaw",
        "duplicate",
        "Timelimit in minutes; equal times 60 in every numeric pair of the example.",
        check=time_limit_raw_matches,
    ),
    RawOnly(
        "ConsumedEnergy",
        "duplicate",
        "ConsumedEnergyRaw, scaled when not --noconvert; equal in every row of the example.",
        check=consumed_energy_matches,
    ),
    RawOnly(
        "PlannedCPU",
        "duplicate",
        "PlannedCPURAW as a duration. It differs in 385 rows of the example (core.sacct_job.md "
        "§12), so the integer is the column and this field is not checked.",
    ),
)


# ----------------------------------------------------------------------------- core.sacct_job

JOB_NAME = "core.sacct_job"

#: The 38 fields that have a value on job rows only (core.sacct_step.md §7).
JOB_ONLY_COLUMNS = (
    text_column(
        "user_name",
        "User",
        "The user who submitted the job.",
        profile=NAME,
        null_means="not in this file",
    ),
    integer_column("user_id", "UID", "The user's uid.", null_means="not in this file"),
    text_column(
        "group_name", "Group", "The user's group.", profile=NAME, null_means="not in this file"
    ),
    integer_column("group_id", "GID", "The group's gid.", null_means="not in this file"),
    text_column(
        "qos", "QOS", "The QOS the job ran under.", profile=NAME, null_means="not in this file"
    ),
    integer_column(
        "qos_id", "QOSRAW", "The QOS id; joins core.sacctmgr_qos.", null_means="not in this file"
    ),
    text_column("qos_requested", "QOSREQ", "The QOS asked for, when recorded."),
    text_column("wckey", "WCKey", "The WCKey."),
    integer_column("wckey_id", "WCKeyID", "The WCKey id.", null_means="not in this file"),
    text_column("mcs_label", "McsLabel", "The MCS label."),
    Column(
        "partition",
        "VARCHAR",
        "The partition, when exactly one is listed. NULL when a pending job lists several.",
        source="Partition",
        parse=text,
        profile=NAME,
        derive=single_partition,
        null_means="not applicable",
    ),
    text_column(
        "partition_printed",
        "Partition",
        "The partition list as printed; one row each in the partition child.",
        profile=NAME,
        paired_with=f"{JOB_NAME}_partition",
        null_means="not in this file",
    ),
    text_column("reservation", "Reservation", "The reservation used."),
    integer_column("reservation_id", "ReservationId", "The reservation's id."),
    text_column("req_reservation", "ReqReservation", "The reservation asked for."),
    text_column(
        "failed_nodes_printed",
        "FailedNode",
        "The node that failed, as printed; expanded in the node child.",
        paired_with=f"{JOB_NAME}_node",
    ),
    text_column(
        "features",
        "Constraints",
        "The constraint expression, kept whole; the same concept as squeue_job.features.",
        multiline=True,
    ),
    text_column("block_id", "BlockID", "The BlueGene block id, kept for the field."),
    text_column("reason", "Reason", "Why the job waits: the code only, or None."),
    Column(
        "flags",
        "VARCHAR[]",
        "The job flags, in printed order (SchedMain, StartReceived, ...).",
        source="Flags",
        # The design writes name_list(TEXT). word_list is the parser that gives a VARCHAR[]
        # (values/names.py); name_list gives names with negation flags, which flags never have.
        parse=word_list,
        profile=TEXT,
        null_means="not set",
    ),
    integer_column(
        "priority", "Priority", "The scheduling priority.", null_means="not in this file"
    ),
    integer_column(
        "restart_count",
        "Restarts",
        "How often the job was requeued.",
        unit="count",
        null_means="not in this file",
    ),
    Column(
        "derived_exit_code",
        "BIGINT",
        "The highest exit status of the job's steps, from code:signal.",
        source="DerivedExitCode",
        parse=exit_code,
        take="code",
        null_means="not in this file",
    ),
    Column(
        "derived_exit_signal",
        "BIGINT",
        "The signal part of DerivedExitCode.",
        source="DerivedExitCode",
        parse=exit_code,
        take="signal",
        null_means="not in this file",
    ),
    text_column(
        "exclusive",
        "Exclusive",
        "The exclusive word as printed: NO, or another word to verify.",
        profile=NAME,
        null_means="not in this file",
    ),
    text_column(
        "oversubscribe",
        "OverSubscribe",
        "The oversubscribe word as printed, as core.scontrol_partition.oversubscribe.",
        profile=NAME,
        null_means="not in this file",
    ),
    duration_column("planned_s", "Planned", "Time the job spent planned before it started."),
    integer_column(
        "planned_cpu_s",
        "PlannedCPURAW",
        "Planned time times allocated CPUs. The integer, not PlannedCPU (core.sacct_job.md §7).",
        unit="seconds",
        null_means="not in this file",
    ),
    size_column(
        "min_memory_bytes",
        "ReqMem",
        "Memory requested; the same concept as squeue_job.min_memory_bytes. Per node or per "
        "CPU: to verify.",
        # ReqMem always carries its M suffix *(example: 15,420 of 15,420)*; a bare number would
        # be MiB, as in squeue's MinMemory.
        bare="MiB",
        null_means="not in this file",
    ),
    text_column(
        "tres_req_printed",
        "ReqTRES",
        "The requested TRES list as printed; items in the TRES child.",
        profile=NAME,
        paired_with=f"{JOB_NAME}_tres",
        null_means="not in this file",
    ),
    text_column("licenses_printed", "Licenses", "The licenses as printed."),
    integer_column("segment_size", "SegmentSize", "The segment size.", unit="count"),
    text_column(
        "work_dir",
        "WorkDir",
        "The working directory. The last field (AGENTS.md §9).",
        multiline=True,
        null_means="not in this file",
    ),
    text_column("stdin_path", "StdIn", "The standard input path.", multiline=True),
    text_column(
        "stdout_path", "StdOut", "The standard output path, patterns unexpanded.", multiline=True
    ),
    text_column("stderr_path", "StdErr", "The standard error path.", multiline=True),
    text_column("comment", "Comment", "The job's comment.", multiline=True),
    text_column("admin_comment", "AdminComment", "The administrator's comment.", multiline=True),
    text_column("system_comment", "SystemComment", "The system's comment.", multiline=True),
    text_column("extra", "Extra", "The job's extra field.", multiline=True),
)

JOB = Table(
    name=JOB_NAME,
    source=SOURCE_NAME,
    grain="one per job or array-task row",
    key=("job_ref",),
    position_column="record_no",
    description=(
        "One row per job or array task that sacct reported for the file's window: who ran it, "
        "where, when, how it ended, and what it asked for and was given. Steps are in "
        "core.sacct_step."
    ),
    columns=provenance_columns("record_no") + shared_columns(JOB_NAME) + JOB_ONLY_COLUMNS,
    raw_only=RAW_ONLY,
)

JOB_PARTITION = partition_list_table(JOB, "Partition", profile=NAME)
JOB_NODE = node_list_table(
    JOB, {"alloc": "NodeList", "failed": "FailedNode"}, profile=NONE_ASSIGNED
)
JOB_TRES = tres_table(
    JOB,
    {
        "alloc": ListSource("AllocTRES", tres_list, TRES_LIST_OPTIONS),
        "req": ListSource("ReqTRES", tres_list, TRES_LIST_OPTIONS),
    },
)

JOB_TABLES = (JOB, JOB_PARTITION, JOB_NODE, JOB_TRES)


# ----------------------------------------------------------------------------- core.sacct_step

STEP_NAME = "core.sacct_step"

#: The 31 step-only fields that have a column (core.sacct_step.md §7). The 16 ``TRESUsage*``
#: fields go to ``core.sacct_step_tres_usage`` instead.
STEP_ONLY_COLUMNS = (
    identity_column(
        "step_name",
        "VARCHAR",
        "JobID",
        "step_name",
        "The step as printed after the dot: batch, extern, interactive, 0, ... (D-013).",
        nullable=False,
    ),
    identity_column(
        "step_id", "BIGINT", "JobID", "step_id", "The step number, for numbered steps only."
    ),
    text_column(
        "layout",
        "Layout",
        "The task layout word: Block, Cyclic, ... Unknown is NULL.",
        null_means="unknown",
    ),
    integer_column(
        "task_count", "NTasks", "Tasks in the step.", unit="count", null_means="not in this file"
    ),
    text_column(
        "req_cpu_freq_printed",
        "ReqCPUFreq",
        "The requested CPU frequency as printed; its unit is to verify.",
        null_means="unknown",
    ),
    text_column(
        "req_cpu_freq_min_printed",
        "ReqCPUFreqMin",
        "The requested minimum, as printed.",
        null_means="unknown",
    ),
    text_column(
        "req_cpu_freq_max_printed",
        "ReqCPUFreqMax",
        "The requested maximum, as printed.",
        null_means="unknown",
    ),
    text_column(
        "req_cpu_freq_gov_printed",
        "ReqCPUFreqGov",
        "The requested governor, printed as a number under --noconvert.",
        null_means="unknown",
    ),
    text_column(
        "ave_cpu_freq_printed",
        "AveCPUFreq",
        "The average CPU frequency as printed; its unit is to verify.",
    ),
    duration_column("ave_cpu_s", "AveCPU", "Average CPU time of the step's tasks."),
    duration_column("min_cpu_s", "MinCPU", "Least CPU time of one task."),
    text_column("min_cpu_node", "MinCPUNode", "The node of that task."),
    integer_column("min_cpu_task", "MinCPUTask", "That task's rank."),
    size_column("ave_rss_bytes", "AveRSS", "Average resident set size of the tasks."),
    size_column("max_rss_bytes", "MaxRSS", "Largest resident set size of one task."),
    text_column("max_rss_node", "MaxRSSNode", "The node of that task."),
    integer_column("max_rss_task", "MaxRSSTask", "That task's rank."),
    size_column("ave_vmem_bytes", "AveVMSize", "Average virtual memory size of the tasks."),
    size_column("max_vmem_bytes", "MaxVMSize", "Largest virtual memory size of one task."),
    text_column("max_vmem_node", "MaxVMSizeNode", "The node of that task."),
    integer_column("max_vmem_task", "MaxVMSizeTask", "That task's rank."),
    integer_column("ave_pages", "AvePages", "Average page faults of the tasks.", unit="count"),
    integer_column("max_pages", "MaxPages", "Most page faults of one task.", unit="count"),
    text_column("max_pages_node", "MaxPagesNode", "The node of that task."),
    integer_column("max_pages_task", "MaxPagesTask", "That task's rank."),
    size_column("ave_disk_read_bytes", "AveDiskRead", "Average bytes read by the tasks."),
    size_column("max_disk_read_bytes", "MaxDiskRead", "Most bytes read by one task."),
    text_column("max_disk_read_node", "MaxDiskReadNode", "The node of that task."),
    integer_column("max_disk_read_task", "MaxDiskReadTask", "That task's rank."),
    size_column("ave_disk_write_bytes", "AveDiskWrite", "Average bytes written by the tasks."),
    size_column("max_disk_write_bytes", "MaxDiskWrite", "Most bytes written by one task."),
    text_column("max_disk_write_node", "MaxDiskWriteNode", "The node of that task."),
    integer_column("max_disk_write_task", "MaxDiskWriteTask", "That task's rank."),
)

STEP = Table(
    name=STEP_NAME,
    source=SOURCE_NAME,
    grain="one per step row",
    key=("job_ref", "step_name"),
    position_column="record_no",
    description=(
        "One row per step that sacct reported: batch, extern, interactive and numbered steps, "
        "with their timing and the usage slurmdbd gathered. The job rows are in core.sacct_job."
    ),
    columns=provenance_columns("record_no") + shared_columns(STEP_NAME) + STEP_ONLY_COLUMNS,
    raw_only=RAW_ONLY,
)

STEP_NODE = node_list_table(STEP, {None: "NodeList"}, profile=NONE_ASSIGNED)
STEP_TRES = tres_table(STEP, {None: ListSource("AllocTRES", tres_list, TRES_LIST_OPTIONS)})

STEP_TRES_USAGE = Table(
    name=f"{STEP_NAME}_tres_usage",
    source=SOURCE_NAME,
    grain="one per TRES per direction and statistic",
    key=("job_ref", "step_name", "direction", "stat", "ord"),
    position_column="record_no",
    description=(
        "One row per TRES item, per direction and statistic, of one step's gathered usage: the "
        "16 TRESUsage* fields as one table, with the node and task of each extreme."
    ),
    parent=STEP,
    columns=child_leading_columns(STEP)
    + (
        Column(
            "direction",
            "VARCHAR",
            "in or out, from the field's name.",
            source_kind="derived",
            nullable=False,
            enum_values=tuple(USAGE_DIRECTIONS.values()),
        ),
        Column(
            "stat",
            "VARCHAR",
            "ave, max, min or tot, from the field's name.",
            source_kind="derived",
            nullable=False,
            enum_values=tuple(USAGE_STATISTICS.values()),
        ),
        ORD,
        Column(
            "tres_type",
            "VARCHAR",
            "cpu, mem, vmem, pages, fs, energy, gres, ... in lower case.",
            source_kind="derived",
            nullable=False,
        ),
        Column(
            "tres_name",
            "VARCHAR",
            "The part after the slash: disk, gpumem, gpuutil.",
            source_kind="derived",
            null_means="not set",
        ),
        Column(
            "value",
            "DOUBLE",
            "The amount, converted to unit.",
            source_kind="derived",
            unit="row",
            nullable=False,
        ),
        Column(
            "unit",
            "VARCHAR",
            "bytes for mem, vmem and fs; seconds for cpu; joules for energy; count for pages; "
            "unknown for gres/gpumem and gres/gpuutil until their unit is settled.",
            source_kind="derived",
            nullable=False,
            enum_values=("count", "bytes", "seconds", "joules", "unknown"),
        ),
        Column("printed", "VARCHAR", "The item as printed.", source_kind="derived", nullable=False),
        Column(
            "node_name",
            "VARCHAR",
            "The node of the extreme, for max and min. Not applicable for ave and tot.",
            source_kind="derived",
            null_means="not applicable or not set",
        ),
        Column(
            "task_id",
            "BIGINT",
            "The task rank of the extreme, for max and min. Not applicable for ave, tot and "
            "energy.",
            source_kind="derived",
            null_means="not applicable or not set",
        ),
    ),
)

STEP_TABLES = (STEP, STEP_NODE, STEP_TRES, STEP_TRES_USAGE)

#: Every field a declaration or ``tres_usage_rows`` accounts for. A record of either family holds
#: every field, so both calls of ``rows_from_mappings`` must know the whole set.
KNOWN_FIELDS = frozenset(known_sources(JOB_TABLES) | known_sources(STEP_TABLES) | USAGE_FIELDS)


# ----------------------------------------------------------------------------- usage rows


def tres_usage_rows(
    parent_row: dict[str, Any], values: Mapping[str, Any], position: int, context: FileContext
) -> Iterator[TableRow]:
    """Build the ``core.sacct_step_tres_usage`` rows of one step row.

    For each direction and statistic, the function reads the value list with
    ``tres_list(context="usage")``. For ``max`` and ``min`` it also reads the ``…Node`` and
    ``…Task`` lists with ``tres_list(context="text")``, and matches them to the value items by
    TRES type and name, never by position (core.sacct_step.md §14.1).

    Args:
        parent_row: the step row, for the leading columns.
        values: the record's printed values.
        position: the record number, for issues.
        context: where issues go.

    Yields:
        ``(table name, row)`` pairs, in field order and then in list order.
    """
    leading = {
        column.name: parent_row[column.name]
        for column in STEP_TRES_USAGE.columns
        if column.name in parent_row
    }
    for printed_direction, direction in USAGE_DIRECTIONS.items():
        for printed_statistic, statistic in USAGE_STATISTICS.items():
            field = usage_field(printed_direction, printed_statistic)
            items = usage_items(values, field, position, context)
            partners: dict[str, dict[tuple[str, str | None], str] | None] = {}
            if statistic in EXTREME_STATISTICS:
                partners = {
                    suffix: usage_partners(values, field + suffix, items, position, context)
                    for suffix in PARTNER_SUFFIXES
                }
            yield from usage_list_rows(
                leading, direction, statistic, field, items, partners, position, context
            )


def usage_items(
    values: Mapping[str, Any], field: str, position: int, context: FileContext
) -> list[TresItem]:
    """Read one ``TRESUsage*`` value list.

    Args:
        values: the record's printed values.
        field: the value list's field name.
        position: the record number, for issues.
        context: where an ``unparsed_value`` issue goes.

    Returns:
        The items. None for an empty or absent field, or for a list that does not parse.
    """
    printed = values.get(field, "")
    if printed == "":
        return []
    try:
        return tres_list(printed, context="usage")
    except ValueError as err:
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{field}: {err}",
                field=field,
                position=position,
                action="no usage rows for this list",
            )
        )
        return []


def usage_partners(
    values: Mapping[str, Any],
    field: str,
    items: list[TresItem],
    position: int,
    context: FileContext,
) -> dict[tuple[str, str | None], str] | None:
    """Read one ``…Node`` or ``…Task`` list and index it by TRES.

    An item whose TRES has no item in the value list is a ``paired_list_mismatch``. It is
    skipped, because there is no row to put it on.

    Args:
        values: the record's printed values.
        field: the ``…Node`` or ``…Task`` field name.
        items: the value list's items, which the partners must match.
        position: the record number, for issues.
        context: where issues go.

    Returns:
        (TRES type, TRES name) → the printed text, or None when the field is not in the file or
        does not parse. None tells the caller not to report missing partners.
    """
    if field not in values:
        return None
    printed = values[field]
    if printed == "":
        return {}
    try:
        partner_items = tres_list(printed, context="text")
    except ValueError as err:
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{field}: {err}",
                field=field,
                position=position,
                action="node_name or task_id NULL for this list",
            )
        )
        return None
    wanted = {(item.tres_type, item.tres_name) for item in items}
    partners: dict[tuple[str, str | None], str] = {}
    for item in partner_items:
        key = (item.tres_type, item.tres_name)
        if key not in wanted:
            context.issues.append(
                Issue(
                    "paired_list_mismatch",
                    f"{field}: {item.printed!r} has no item for its TRES in the value list",
                    field=field,
                    position=position,
                )
            )
            continue
        partners[key] = item.raw_value
    return partners


def usage_list_rows(
    leading: Mapping[str, Any],
    direction: str,
    statistic: str,
    field: str,
    items: list[TresItem],
    partners: Mapping[str, dict[tuple[str, str | None], str] | None],
    position: int,
    context: FileContext,
) -> Iterator[TableRow]:
    """Build the rows of one value list.

    Args:
        leading: the parent's provenance and key values.
        direction: ``in`` or ``out``.
        statistic: ``ave``, ``max``, ``min`` or ``tot``.
        field: the value list's field name, for issues.
        items: the value list's items.
        partners: ``Node`` and ``Task`` → the partner lists indexed by TRES, for ``max`` and
            ``min``. Empty for the other statistics.
        position: the record number, for issues.
        context: where issues go.

    Yields:
        ``(table name, row)`` pairs, one per item, in list order.
    """
    seen: set[tuple[str, str | None]] = set()
    for ord_, item in enumerate(items):
        key = (item.tres_type, item.tres_name)
        if key in seen:
            context.issues.append(
                Issue(
                    "key_conflict",
                    f"{field}: TRES {item.printed!r} repeats in the list",
                    field=field,
                    position=position,
                    action="later item skipped",
                )
            )
            continue
        seen.add(key)
        if item.value is None:
            context.issues.append(
                Issue(
                    "unparsed_value",
                    f"{field}: {item.printed!r} has no number",
                    field=field,
                    position=position,
                    action="item skipped",
                )
            )
            continue
        node_name = task_id = None
        if statistic in EXTREME_STATISTICS:
            node_name = partner_text(partners["Node"], key, field + "Node", position, context)
            task_text = partner_text(
                partners["Task"],
                key,
                field + "Task",
                position,
                context,
                required=item.tres_type not in TRES_WITHOUT_TASK,
            )
            task_id = task_rank(task_text, field + "Task", position, context)
        row: dict[str, Any] = dict(leading)
        row.update(
            direction=direction,
            stat=statistic,
            ord=ord_,
            tres_type=item.tres_type,
            tres_name=item.tres_name,
            value=item.value,
            unit=usage_unit(item, field, position, context),
            printed=item.printed,
            node_name=node_name,
            task_id=task_id,
        )
        yield STEP_TRES_USAGE.name, row


def partner_text(
    partners: dict[tuple[str, str | None], str] | None,
    key: tuple[str, str | None],
    field: str,
    position: int,
    context: FileContext,
    *,
    required: bool = True,
) -> str | None:
    """Find a value item's partner in a ``…Node`` or ``…Task`` list.

    Args:
        partners: the partner list indexed by TRES, or None when it is not in the file.
        key: the value item's (TRES type, TRES name).
        field: the partner field's name, for issues.
        position: the record number, for issues.
        context: where a ``paired_list_mismatch`` goes.
        required: whether a missing partner is a mismatch. False for ``energy`` in a ``…Task``
            list.

    Returns:
        The partner's printed text, or None.
    """
    if partners is None:
        return None
    found = partners.get(key)
    if found is None and required:
        tres = key[0] if key[1] is None else f"{key[0]}/{key[1]}"
        context.issues.append(
            Issue(
                "paired_list_mismatch",
                f"{field}: no item for {tres!r}, which the value list has",
                field=field,
                position=position,
                action="node_name or task_id NULL",
            )
        )
    return found


def task_rank(printed: str | None, field: str, position: int, context: FileContext) -> int | None:
    """Parse a ``…Task`` item's text as a task rank.

    Args:
        printed: the item's text, or None when there is none.
        field: the ``…Task`` field's name, for issues.
        position: the record number, for issues.
        context: where an ``unparsed_value`` issue goes.

    Returns:
        The rank, or None.
    """
    if printed is None:
        return None
    try:
        parsed = integer(printed, NUMBER)
    except ValueError as err:
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{field}: {err}",
                field=field,
                position=position,
                action="task_id NULL",
            )
        )
        return None
    return int(parsed.value) if parsed.value is not None else None


def usage_unit(item: TresItem, field: str, position: int, context: FileContext) -> str:
    """Give a usage item's unit, with the departures of core.sacct_step.md §14.1.

    Args:
        item: the parsed item.
        field: the value list's field name, for issues.
        position: the record number, for issues.
        context: where an ``unknown_tres_type`` issue goes.

    Returns:
        The unit word. ``unknown`` for the unsettled GPU usage types, without an issue.
    """
    if item.tres_type == "gres" and item.tres_name in UNSETTLED_GRES_USAGE:
        return "unknown"
    if item.unit == "unknown":
        context.issues.append(
            Issue(
                "unknown_tres_type",
                f"{field}: TRES type {item.tres_type!r}",
                field=field,
                position=position,
            )
        )
    return item.unit


# ----------------------------------------------------------------------------- the rows


def is_step_record(values: Mapping[str, Any]) -> bool:
    """Tell whether a record is a step row: its ``JobID`` has a ``.`` (D-006).

    Args:
        values: the record's printed values.

    Returns:
        True for ``N.batch``, ``N_k.extern``, ``N.0`` and the like.
    """
    return "." in values.get("JobID", "")


def report_absent_usage_fields(context: FileContext, header: tuple[str, ...]) -> None:
    """Report each ``TRESUsage*`` field the header row lacks, once per file.

    No column maps these fields, so the common ``missing_field`` check does not see them.

    Args:
        context: where the issues go.
        header: the header row's field names.
    """
    for field in sorted(USAGE_FIELDS - set(header)):
        context.issues.append(
            Issue("missing_field", f"{field!r} is missing from the header row", field=field)
        )


def rows(context: FileContext, body: RecordsBody) -> Iterator[TableRow]:
    """Turn the file's records into ``core`` rows: the job rows first, then the step rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        body: the records reader's output.

    Yields:
        ``(table name, row)`` pairs for the eight tables.
    """
    report_absent_usage_fields(context, body.header)
    records = [
        (record.record_no, dict(zip(body.header, record.fields, strict=True)))
        for record in body.records
    ]
    job_records = [(number, values) for number, values in records if not is_step_record(values)]
    step_records = [(number, values) for number, values in records if is_step_record(values)]
    yield from rows_from_mappings(JOB_TABLES, job_records, context, known_extra=KNOWN_FIELDS)
    yield from rows_from_mappings(
        STEP_TABLES, step_records, context, known_extra=KNOWN_FIELDS, extra_rows=tres_usage_rows
    )


SOURCE = Source(name=SOURCE_NAME, format="records", tables=JOB_TABLES + STEP_TABLES, rows=rows)
