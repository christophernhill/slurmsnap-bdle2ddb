"""The `squeue` source: one record per job or array task, in every state.

The design is plans/tables/core.squeue_job.md. The declarations below are the one home of the
table's columns (D-017); the design file points here. The module owns the field map of the 119
squeue fields: each is a ``Column`` source, a ``RawOnly`` source, or the source of a child
table. It owns the one-to-one map from a job's ``State`` word to Slurm's compact code, which
the ``StateCompact`` raw-only check uses. It knows nothing about DuckDB.

The declarations follow the Stage-2 column table of the design, transcribed on 2026-11-14.
Each column's description names the squeue field it comes from, so the map can be checked
against ``squeue --helpformat``.

The ``dependency`` parser takes no profile, and squeue prints ``(null)`` for a job without
dependencies, with the ``TEXT`` profile for squeue's ``(null)``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import (
    DURATION,
    NAME,
    NO_VAL,
    NUMBER,
    SIZE,
    TEXT,
    TIME,
    boolean,
    dependency,
    duration_s,
    epoch,
    exit_code,
    integer,
    job_ref,
    real,
    reason,
    size_bytes,
    state,
    text,
    tres_list,
    tres_spec,
    word_list,
)
from slurmsnap_ingest.bodies.records import RecordsBody
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    RawOnly,
    Table,
    dependency_table,
    node_list_table,
    partition_list_table,
    provenance_columns,
    single_partition,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.sources.build import rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "squeue"

#: squeue prints ``1`` and ``0`` for its flag fields (``Requeue``, ``Reboot``, ``Contiguous``).
DIGIT_BOOLEAN = {"true_words": frozenset({"1"}), "false_words": frozenset({"0"})}

#: squeue prints ``Yes`` and ``No`` for ``CronJob``.
WORD_BOOLEAN = {"true_words": frozenset({"Yes"}), "false_words": frozenset({"No"})}

#: Slurm's compact code for each job state word, as ``job_state_string_compact`` prints it. The
#: map is one-to-one, so ``StateCompact`` is derivable from ``State`` and stays raw-only
#: (plans/tables/README.md §12). A word outside the map fails the check and raises
#: ``derivation_mismatch``, which is the right outcome for a state this module has not seen.
STATE_COMPACT = {
    "PENDING": "PD",
    "RUNNING": "R",
    "SUSPENDED": "S",
    "COMPLETED": "CD",
    "CANCELLED": "CA",
    "FAILED": "F",
    "TIMEOUT": "TO",
    "NODE_FAIL": "NF",
    "PREEMPTED": "PR",
    "BOOT_FAIL": "BF",
    "DEADLINE": "DL",
    "OUT_OF_MEMORY": "OOM",
    "COMPLETING": "CG",
    "CONFIGURING": "CF",
    "RESIZING": "RS",
    "REQUEUED": "RQ",
    "REQUEUE_FED": "RF",
    "REQUEUE_HOLD": "RH",
    "RESV_DEL_HOLD": "RD",
    "REVOKED": "RV",
    "SIGNALING": "SI",
    "SPECIAL_EXIT": "SE",
    "STAGE_OUT": "SO",
    "STOPPED": "ST",
}


def array_job_id_or_null(row: dict[str, Any], values: Mapping[str, Any]) -> int | None:
    """Give ``array_job_id`` for an array task, and NULL for a plain job.

    squeue prints ``ArrayJobId`` equal to ``JobId`` for a plain job. That is a printing
    convention, not an array (plans/tables/README.md §5). The row belongs to an array exactly
    when ``ArrayTaskId`` is a number.

    Args:
        row: the parsed row, with ``array_job_id`` and ``array_task_id`` already filled.
        values: the record's printed values. Not used.

    Returns:
        The parsed ``array_job_id`` when ``array_task_id`` is set, else None.
    """
    if row.get("array_task_id") is None:
        return None
    return row.get("array_job_id")


def batch_job_from_flag(row: dict[str, Any], values: Mapping[str, Any]) -> bool | None:
    """Tell whether the job is a batch job, from ``batch_flag``.

    squeue prints ``BatchFlag`` as a number, not as a yes or no: 0 for a job without a script,
    1 for a batch job, and a larger number for a batch job that was requeued. Slurm tests
    the flag against 0, and so does this function.

    Args:
        row: the parsed row, with ``batch_flag`` already filled.
        values: the record's printed values. Not used.

    Returns:
        True when ``batch_flag`` is above 0, False when it is 0, None when it is NULL.
    """
    flag = row.get("batch_flag")
    if flag is None:
        return None
    return flag > 0


def cluster_matches_file(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that the record's ``Cluster`` field repeats the file's cluster.

    Args:
        values: the record's printed values.
        row: the parsed row, with the provenance ``cluster``.

    Returns:
        True when the two agree. An empty ``Cluster`` agrees with a NULL cluster.
    """
    return text(values["Cluster"], NAME) == row.get("cluster")


def cpus_per_task_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``cpus-per-task`` prints the same value as ``CPUsPerTask``.

    Args:
        values: the record's printed values.
        row: the parsed row. Not used.

    Returns:
        True when the two printed values are equal.
    """
    return values["cpus-per-task"] == values.get("CPUsPerTask")


def sct_matches_sockets_cores_threads(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``SCT`` is ``Sockets``, ``Cores`` and ``Threads`` joined by colons.

    Args:
        values: the record's printed values.
        row: the parsed row. Not used.

    Returns:
        True when the printed ``SCT`` equals the joined values.
    """
    parts = (values.get("Sockets"), values.get("Cores"), values.get("Threads"))
    if any(part is None for part in parts):
        return False
    return values["SCT"] == ":".join(str(part) for part in parts)


def state_compact_matches_state(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that ``StateCompact`` is the compact code of ``State``.

    Args:
        values: the record's printed values.
        row: the parsed row. Not used.

    Returns:
        True when ``STATE_COMPACT`` maps the printed ``State`` to the printed ``StateCompact``.
    """
    return STATE_COMPACT.get(values.get("State", "")) == values["StateCompact"]


JOB = Table(
    name="core.squeue_job",
    source=SOURCE_NAME,
    grain="one per job or array task",
    key=("job_ref",),
    position_column="record_no",
    description=(
        "One row per job or array task that squeue reported, in any state: who submitted it, "
        "where it runs or waits, why it waits, and what it asked for."
    ),
    raw_only=(
        RawOnly(
            "Cluster",
            "provenance",
            "Repeats the file's # cluster: line (equal in 15,798 of 15,798 rows).",
            check=cluster_matches_file,
        ),
        RawOnly(
            "cpus-per-task",
            "duplicate",
            "The same concept as CPUsPerTask (equal in 15,798 of 15,798 rows).",
            check=cpus_per_task_matches,
        ),
        RawOnly(
            "SCT",
            "derivable",
            "Sockets:Cores:Threads joined (holds in 15,798 of 15,798 rows).",
            check=sct_matches_sockets_cores_threads,
        ),
        RawOnly(
            "StateCompact",
            "derivable",
            "The compact code of State, one-to-one over the 10 states seen.",
            check=state_compact_matches_state,
        ),
    ),
    columns=provenance_columns("record_no")
    + (
        # Identity (plans/tables/README.md §5)
        Column(
            "job_ref",
            "VARCHAR",
            "The printed identity, N or N_k; the key.",
            source="JobArrayId",
            parse=job_ref,
            take="job_ref",
            nullable=False,
        ),
        Column(
            "job_id",
            "BIGINT",
            "The numeric id of the record. Pending tasks not yet split off share the array's id.",
            source="JobId",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "array_job_id",
            "BIGINT",
            "The array's master id. NULL for a job that is not in an array.",
            source="ArrayJobId",
            parse=integer,
            profile=NUMBER,
            derive=array_job_id_or_null,
            null_means="not applicable",
        ),
        Column(
            "array_task_id",
            "BIGINT",
            "The task index.",
            source="ArrayTaskId",
            parse=integer,
            profile=NUMBER,
            null_means="not applicable",
        ),
        Column(
            "het_job_id",
            "BIGINT",
            "The heterogeneous job's leader id.",
            source="HetJobId",
            parse=integer,
            profile=NUMBER,
            null_means="not applicable",
        ),
        Column(
            "het_job_offset",
            "BIGINT",
            "The heterogeneous component's offset.",
            source="HetJobOffset",
            parse=integer,
            profile=NUMBER,
            null_means="not applicable",
        ),
        Column(
            "het_job_id_set_printed",
            "VARCHAR",
            "The ids of the heterogeneous job's components, kept as printed.",
            source="HetJobIdSet",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "sluid",
            "VARCHAR",
            "Slurm's unique job id string, one per job record.",
            source="SLUID",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "job_name",
            "VARCHAR",
            "The job's name.",
            source="Name",
            parse=text,
            profile=NAME,
            null_means="not in this file",
            multiline=True,
        ),
        # Who
        Column(
            "user_name",
            "VARCHAR",
            "The submitting user's name.",
            source="UserName",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "user_id",
            "BIGINT",
            "The submitting user's uid.",
            source="UserId",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "group_name",
            "VARCHAR",
            "The submitting group's name.",
            source="GroupName",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "group_id",
            "BIGINT",
            "The submitting group's gid.",
            source="GroupId",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "account",
            "VARCHAR",
            "The account the job is charged to.",
            source="Account",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "assoc_id",
            "BIGINT",
            "The association id; joins core.sacctmgr_assoc.",
            source="AssocId",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "qos",
            "VARCHAR",
            "The QOS name.",
            source="QOS",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "wckey",
            "VARCHAR",
            "The WCKey.",
            source="WCKey",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "mcs_label",
            "VARCHAR",
            "The MCS label.",
            source="MCSLabel",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        # Where
        Column(
            "partition",
            "VARCHAR",
            "The one partition when exactly one is listed. NULL when several are.",
            source="Partition",
            parse=text,
            profile=NAME,
            derive=single_partition,
            null_means="not applicable",
        ),
        Column(
            "partition_printed",
            "VARCHAR",
            "The partition list as printed; one row per name in the partition child.",
            source="Partition",
            parse=text,
            profile=NAME,
            null_means="not in this file",
            paired_with="core.squeue_job_partition",
        ),
        Column(
            "nodes_printed",
            "VARCHAR",
            "The allocated nodes as a hostlist; expanded in the node child, kind alloc.",
            source="NodeList",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_node",
        ),
        Column(
            "req_nodes_printed",
            "VARCHAR",
            "The required nodes as a hostlist; expanded in the node child, kind req.",
            source="ReqNodes",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_node",
        ),
        Column(
            "exc_nodes_printed",
            "VARCHAR",
            "The excluded nodes as a hostlist; expanded in the node child, kind exc.",
            source="ExcNodes",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_node",
        ),
        Column(
            "sched_nodes_printed",
            "VARCHAR",
            "The nodes the scheduler plans to use; expanded in the node child, kind sched.",
            source="SchedNodes",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_node",
        ),
        Column(
            "batch_host",
            "VARCHAR",
            "The node that runs the batch script.",
            source="BatchHost",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "alloc_node",
            "VARCHAR",
            "The host the job was submitted from (squeue AllocNodes).",
            source="AllocNodes",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "alloc_sid",
            "BIGINT",
            "The submitting session's id (squeue AllocSID).",
            source="AllocSID",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "reservation",
            "VARCHAR",
            "The reservation the job runs in or asked for.",
            source="Reservation",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        # State and reason
        Column(
            "state",
            "VARCHAR",
            "The state word, upper case: PENDING, RUNNING, COMPLETED, ... squeue prints one "
            "word, so there is no state_flags and no state_printed.",
            source="State",
            parse=state,
            take="base",
            null_means="not in this file",
        ),
        Column(
            "reason",
            "VARCHAR",
            "The pending reason code: Priority, Dependency, Resources, ...",
            source="Reason",
            parse=reason,
            profile=TEXT,
            parse_options={"mode": "job"},
            take="code",
            null_means="not set",
        ),
        Column(
            "reason_detail",
            "VARCHAR",
            "The text after the reason code, when Slurm adds one.",
            source="Reason",
            parse=reason,
            profile=TEXT,
            parse_options={"mode": "job"},
            take="detail",
            null_means="not set",
        ),
        Column(
            "reason_printed",
            "VARCHAR",
            "The reason as printed.",
            source="Reason",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="reason",
            multiline=True,
        ),
        Column(
            "reason_list_printed",
            "VARCHAR",
            "squeue ReasonList: the reason in parentheses for a pending job, the nodes for a "
            "running one. Kept as printed.",
            source="ReasonList",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "exit_code",
            "BIGINT",
            "The exit status, from exit_code before the colon.",
            source="exit_code",
            parse=exit_code,
            take="code",
            null_means="not set",
        ),
        Column(
            "exit_signal",
            "BIGINT",
            "The signal that ended the job, from exit_code after the colon. 0 for none.",
            source="exit_code",
            parse=exit_code,
            take="signal",
            null_means="not set",
        ),
        Column(
            "derived_exit_code",
            "BIGINT",
            "The highest exit status over the job's steps, from DerivedEC before the colon.",
            source="DerivedEC",
            parse=exit_code,
            take="code",
            null_means="not set",
        ),
        Column(
            "derived_exit_signal",
            "BIGINT",
            "The signal of the derived exit code, from DerivedEC after the colon.",
            source="DerivedEC",
            parse=exit_code,
            take="signal",
            null_means="not set",
        ),
        Column(
            "batch_flag",
            "BIGINT",
            "Slurm's batch flag as printed: 0 for a job without a script, 1 for a batch job, "
            "and more for a batch job that was requeued (example: 2 to 5, each on a job with "
            "Requeue=1). TO VERIFY that the value counts the requeues.",
            source="BatchFlag",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "is_batch",
            "BOOLEAN",
            "True when batch_flag is not 0, which is how Slurm itself tells a batch job.",
            source_kind="derived",
            derive=batch_job_from_flag,
            null_means="not in this file",
        ),
        Column(
            "is_requeue_allowed",
            "BOOLEAN",
            "True when the job may be requeued after a failure (Requeue).",
            source="Requeue",
            parse=boolean,
            parse_options=DIGIT_BOOLEAN,
            null_means="not in this file",
        ),
        Column(
            "is_reboot_requested",
            "BOOLEAN",
            "True when the nodes are rebooted before the job starts (Reboot).",
            source="Reboot",
            parse=boolean,
            parse_options=DIGIT_BOOLEAN,
            null_means="not in this file",
        ),
        Column(
            "is_contiguous",
            "BOOLEAN",
            "True when the job asked for contiguous nodes.",
            source="Contiguous",
            parse=boolean,
            parse_options=DIGIT_BOOLEAN,
            null_means="not in this file",
        ),
        Column(
            "is_cron",
            "BOOLEAN",
            "True for a job that scrontab submitted (CronJob).",
            source="CronJob",
            parse=boolean,
            parse_options=WORD_BOOLEAN,
            null_means="not in this file",
        ),
        Column(
            "exclusive",
            "VARCHAR",
            "The exclusive mode word as printed: NO, YES, USER, MCS or TOPO.",
            source="Exclusive",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "oversubscribe",
            "VARCHAR",
            "The oversubscribe word as printed, as core.scontrol_partition.oversubscribe.",
            source="OverSubscribe",
            parse=text,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "restart_count",
            "BIGINT",
            "How many times the job was restarted.",
            source="RestartCnt",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        # Priority
        Column(
            "priority",
            "BIGINT",
            "The job's priority (PriorityLong), as core.sprio_priority.priority.",
            source="PriorityLong",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "priority_normalized",
            "DOUBLE",
            "The priority normalized to 0..1 (Priority), as sprio's priority_normalized.",
            source="Priority",
            parse=real,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "nice",
            "BIGINT",
            "The nice adjustment, signed.",
            source="Nice",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        # Times
        Column(
            "submit_at",
            "TIMESTAMP",
            "When the job was submitted.",
            source="SubmitTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not in this file",
        ),
        Column(
            "eligible_at",
            "TIMESTAMP",
            "When the job became eligible to run.",
            source="EligibleTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "accrue_at",
            "TIMESTAMP",
            "When the job started to accrue age priority.",
            source="AccrueTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "start_at",
            "TIMESTAMP",
            "When the job started, or is expected to start.",
            source="StartTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "end_at",
            "TIMESTAMP",
            "When the job ended, or is expected to end.",
            source="EndTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "deadline_at",
            "TIMESTAMP",
            "The deadline the job asked for.",
            source="Deadline",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "preempt_at",
            "TIMESTAMP",
            "When the job was preempted.",
            source="PreemptTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "resize_at",
            "TIMESTAMP",
            "When the job was last resized.",
            source="ResizeTime",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not set",
        ),
        Column(
            "last_sched_eval_at",
            "TIMESTAMP",
            "When the scheduler last evaluated the job.",
            source="LastSchedEval",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not in this file",
        ),
        Column(
            "pending_s",
            "BIGINT",
            "How long the job has been pending. squeue prints seconds.",
            source="PendingTime",
            parse=integer,
            profile=NUMBER,
            unit="seconds",
            null_means="not in this file",
        ),
        Column(
            "time_limit_s",
            "BIGINT",
            "The wall-clock limit.",
            source="TimeLimit",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not set or unlimited",
            unlimited_column="time_limit_unlimited",
        ),
        unlimited_column("time_limit_s", "True when TimeLimit printed UNLIMITED."),
        Column(
            "time_left_s",
            "BIGINT",
            "The time left before the limit. squeue prints INVALID for some jobs: NULL.",
            source="TimeLeft",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not set or unlimited",
            unlimited_column="time_left_unlimited",
        ),
        unlimited_column("time_left_s", "True when TimeLeft printed UNLIMITED."),
        Column(
            "time_used_s",
            "BIGINT",
            "The wall-clock time used so far.",
            source="TimeUsed",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not in this file",
        ),
        Column(
            "time_min_s",
            "BIGINT",
            "The minimum time limit the job accepts (MinTime), as core.scontrol_job.time_min_s.",
            source="MinTime",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not in this file",
        ),
        Column(
            "delay_boot_s",
            "BIGINT",
            "How long the job may wait for a node reboot.",
            source="DelayBoot",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not in this file",
        ),
        Column(
            "wait4switch_s",
            "BIGINT",
            "How long the job may wait for its switch count (Wait4Switch).",
            source="Wait4Switch",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not in this file",
        ),
        # Size and layout
        Column(
            "cpu_count",
            "BIGINT",
            "The CPUs allocated or requested (NumCPUs).",
            source="NumCPUs",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "node_count",
            "BIGINT",
            "The nodes allocated or requested (NumNodes).",
            source="NumNodes",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "task_count",
            "BIGINT",
            "The tasks requested (NumTasks). Slurm prints a placeholder when none was given.",
            source="NumTasks",
            parse=integer,
            profile=NUMBER,
            parse_options={"placeholders": NO_VAL},
            unit="count",
            null_means="not set or placeholder",
        ),
        Column(
            "min_cpus_per_node",
            "BIGINT",
            "The minimum CPUs per node the job asked for (MinCPUs).",
            source="MinCPUs",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "max_cpus",
            "BIGINT",
            "The maximum CPUs the job accepts (MaxCPUs). Whether 0 means not set is TO VERIFY.",
            source="MaxCPUs",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "max_nodes",
            "BIGINT",
            "The maximum nodes the job accepts (MaxNodes). Whether 0 means not set is TO VERIFY.",
            source="MaxNodes",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "min_memory_bytes",
            "BIGINT",
            "The memory the job asked for (MinMemory). Per node or per CPU is TO VERIFY. A bare "
            "number is MiB.",
            source="MinMemory",
            parse=size_bytes,
            profile=SIZE,
            parse_options={"bare": "MiB"},
            unit="bytes",
            null_means="not in this file",
        ),
        Column(
            "min_tmp_disk_bytes",
            "BIGINT",
            "The temporary disk the job asked for per node (MinTmpDisk). A bare number is MiB.",
            source="MinTmpDisk",
            parse=size_bytes,
            profile=SIZE,
            parse_options={"bare": "MiB"},
            unit="bytes",
            null_means="not in this file",
        ),
        Column(
            "cpus_per_task",
            "BIGINT",
            "CPUs per task (CPUsPerTask). cpus-per-task is the same value and stays raw-only.",
            source="CPUsPerTask",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "sockets_per_node",
            "BIGINT",
            "Sockets per node the job asked for (Sockets). * means any.",
            source="Sockets",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="any or not set",
        ),
        Column(
            "cores_per_socket",
            "BIGINT",
            "Cores per socket the job asked for (Cores). * means any.",
            source="Cores",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="any or not set",
        ),
        Column(
            "threads_per_core",
            "BIGINT",
            "Threads per core the job asked for (Threads). * means any.",
            source="Threads",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="any or not set",
        ),
        Column(
            "boards_per_node",
            "BIGINT",
            "Boards per node the job asked for.",
            source="BoardsPerNode",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "sockets_per_board",
            "BIGINT",
            "Sockets per board the job asked for (SPerBoard).",
            source="SPerBoard",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "tasks_per_board",
            "BIGINT",
            "Tasks per board the job asked for (NTPerBoard).",
            source="NTPerBoard",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "tasks_per_core",
            "BIGINT",
            "Tasks per core the job asked for (NTPerCore).",
            source="NTPerCore",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not set",
        ),
        Column(
            "tasks_per_node",
            "BIGINT",
            "Tasks per node the job asked for (NTPerNode).",
            source="NTPerNode",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "tasks_per_socket",
            "BIGINT",
            "Tasks per socket the job asked for (NTPerSocket).",
            source="NTPerSocket",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not set",
        ),
        Column(
            "core_spec",
            "BIGINT",
            "The specialized cores the job asked for (CoreSpec).",
            source="CoreSpec",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not set",
        ),
        Column(
            "req_switch_count",
            "BIGINT",
            "The maximum number of switches the job accepts (ReqSwitch).",
            source="ReqSwitch",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "segment_size",
            "BIGINT",
            "The topology segment size the job asked for (SegmentSize).",
            source="SegmentSize",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not set",
        ),
        Column(
            "network",
            "VARCHAR",
            "The network specification.",
            source="Network",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "features",
            "VARCHAR",
            "The constraint expression (Feature), kept whole.",
            source="Feature",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "prefer",
            "VARCHAR",
            "The soft constraint expression (Prefer), kept whole.",
            source="Prefer",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "cluster_features",
            "VARCHAR",
            "The federation cluster constraint (ClusterFeature), kept whole.",
            source="ClusterFeature",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "licenses_printed",
            "VARCHAR",
            "The licenses requested, name:count,... kept whole.",
            source="Licenses",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "licenses_alloc_printed",
            "VARCHAR",
            "The licenses allocated, kept whole.",
            source="LicensesAlloc",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "profile",
            "VARCHAR[]",
            "The accounting-gather profile words (Profile).",
            source="Profile",
            parse=word_list,
            profile=TEXT,
            null_means="not set",
        ),
        # TRES
        Column(
            "tres_alloc_printed",
            "VARCHAR",
            "The allocated TRES list as printed; items in the TRES child, kind alloc.",
            source="tres-alloc",
            parse=text,
            profile=NAME,
            null_means="not in this file",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "tres_per_job_printed",
            "VARCHAR",
            "The per-job TRES request as printed; items in the TRES child, kind per_job.",
            source="tres-per-job",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "tres_per_socket_printed",
            "VARCHAR",
            "The per-socket TRES request as printed; items in the TRES child, kind per_socket.",
            source="tres-per-socket",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "tres_per_task_printed",
            "VARCHAR",
            "The per-task TRES request as printed; items in the TRES child, kind per_task.",
            source="tres-per-task",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "cpus_per_tres_printed",
            "VARCHAR",
            "CPUs per TRES as printed; items in the TRES child, kind cpus_per_tres.",
            source="cpus-per-tres",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "mem_per_tres_printed",
            "VARCHAR",
            "Memory per TRES as printed; items in the TRES child, kind mem_per_tres.",
            source="mem-per-tres",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_tres",
        ),
        Column(
            "tres_bind",
            "VARCHAR",
            "The TRES binding specification, kept whole.",
            source="tres-bind",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "tres_freq",
            "VARCHAR",
            "The TRES frequency specification, kept whole.",
            source="tres-freq",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        # Dependencies
        Column(
            "dependency_printed",
            "VARCHAR",
            "The dependency expression as printed; items in the dependency child.",
            source="Dependency",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.squeue_job_dependency",
        ),
        Column(
            "is_dependency_any",
            "BOOLEAN",
            "True when any one dependency item suffices (joined by ?). False for all (,).",
            source="Dependency",
            parse=dependency,
            take="is_any",
            profile=TEXT,
            null_means="not set",
        ),
        # Files and text
        Column(
            "command",
            "VARCHAR",
            "The command or script the job runs.",
            source="Command",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "work_dir",
            "VARCHAR",
            "The working directory.",
            source="WorkDir",
            parse=text,
            profile=TEXT,
            null_means="not in this file",
            multiline=True,
        ),
        Column(
            "stdin_path",
            "VARCHAR",
            "The path standard input is read from (StdIn).",
            source="StdIn",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "stdout_path",
            "VARCHAR",
            "The path standard output is written to (StdOut).",
            source="StdOut",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "stderr_path",
            "VARCHAR",
            "The path standard error is written to (StdErr).",
            source="StdErr",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "comment",
            "VARCHAR",
            "The user's comment.",
            source="Comment",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "admin_comment",
            "VARCHAR",
            "The administrator's comment.",
            source="admin_comment",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        Column(
            "system_comment",
            "VARCHAR",
            "The system's comment.",
            source="system_comment",
            parse=text,
            profile=TEXT,
            null_means="not set",
            multiline=True,
        ),
        # Burst buffers and containers
        Column(
            "burst_buffer",
            "VARCHAR",
            "The burst buffer specification, as printed.",
            source="BurstBuffer",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "burst_buffer_state",
            "VARCHAR",
            "The burst buffer state, as printed.",
            source="BurstBufferState",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "container",
            "VARCHAR",
            "The OCI container bundle path.",
            source="Container",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "container_id",
            "VARCHAR",
            "The OCI container id.",
            source="ContainerId",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "container_type",
            "VARCHAR",
            "The OCI container type.",
            source="ContainerType",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        # Federation. Origin and OriginRaw differ by definition, so both are kept
        # (plans/tables/README.md §12).
        Column(
            "federation_origin",
            "VARCHAR",
            "The federation cluster the job was submitted to.",
            source="Origin",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
        Column(
            "federation_origin_raw",
            "VARCHAR",
            "The origin as a raw cluster id (OriginRaw).",
            source="OriginRaw",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
        Column(
            "federation_siblings_active",
            "VARCHAR",
            "The federation clusters where the job is active.",
            source="SiblingsActive",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
        Column(
            "federation_siblings_active_raw",
            "VARCHAR",
            "The active siblings as raw cluster ids (SiblingsActiveRaw).",
            source="SiblingsActiveRaw",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
        Column(
            "federation_siblings_viable",
            "VARCHAR",
            "The federation clusters where the job could run.",
            source="SiblingsViable",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
        Column(
            "federation_siblings_viable_raw",
            "VARCHAR",
            "The viable siblings as raw cluster ids (SiblingsViableRaw).",
            source="SiblingsViableRaw",
            parse=text,
            profile=TEXT,
            null_means="not applicable",
        ),
    ),
)

JOB_PARTITION = partition_list_table(JOB, "Partition", profile=NAME)

JOB_NODE = node_list_table(
    JOB,
    {"alloc": "NodeList", "req": "ReqNodes", "exc": "ExcNodes", "sched": "SchedNodes"},
    profile=TEXT,
)

#: ``tres-alloc`` and ``tres-per-task`` print ``type=value`` lists; the four request fields
#: print the ``gres/gpu:1`` spec form (design §14). ``N/A`` is a ``TEXT`` null word, so it
#: gives no rows. ``mem-per-tres`` values are MiB per TRES, stored with unit count: TO VERIFY.
JOB_TRES = tres_table(
    JOB,
    {
        "alloc": ListSource("tres-alloc", tres_list, {"profile": TEXT}),
        "per_task": ListSource("tres-per-task", tres_list, {"profile": TEXT}),
        "per_job": ListSource("tres-per-job", tres_spec, {"profile": TEXT}),
        "per_socket": ListSource("tres-per-socket", tres_spec, {"profile": TEXT}),
        "cpus_per_tres": ListSource("cpus-per-tres", tres_spec, {"profile": TEXT}),
        "mem_per_tres": ListSource("mem-per-tres", tres_spec, {"profile": TEXT}),
    },
)

JOB_DEPENDENCY = dependency_table(JOB, "Dependency", profile=TEXT)

TABLES = (JOB, JOB_PARTITION, JOB_NODE, JOB_TRES, JOB_DEPENDENCY)


def rows(context: FileContext, body: RecordsBody) -> Iterator[TableRow]:
    """Turn the file's records into ``core`` rows.

    Args:
        context: the file: ids, cluster, body, and where issues go.
        body: the records reader's output: the header row and the records.

    Yields:
        ``(table name, row)`` pairs for the five tables.
    """
    mappings = (
        (record.record_no, dict(zip(body.header, record.fields, strict=True)))
        for record in body.records
    )
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(name=SOURCE_NAME, format="records", tables=TABLES, rows=rows)
