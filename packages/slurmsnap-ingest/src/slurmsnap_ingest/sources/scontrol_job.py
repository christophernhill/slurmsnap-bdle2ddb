"""The `scontrol-job` source: every job, with pending array tasks collapsed.

This is the first JSON source. Its design is plans/tables/core.scontrol_job.md. The
declarations below are the one home of the tables' columns (D-017); the design file points
here. The module knows the JSON paths of the ``jobs`` items and nothing about DuckDB.

The JSON reader (``bodies/jsondoc.py``) hands over the document and its items. ``flatten_json``
turns each item into path → value, with the wrappers and the lists kept whole. The common work
of parsing, children and issues is in ``sources/build.py``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import (
    DURATION,
    HET_JOB_ID_NONE,
    NAME,
    NO_ESTIMATE_AFTER,
    NO_ESTIMATE_START_OFFSET,
    NO_VAL,
    SIZE,
    TEXT,
    THREAD_SPEC_NONE,
    TIME,
    array_spec,
    dependency,
    epoch,
    json_number,
    json_value,
    json_word_list,
    minutes_s,
    size_bytes,
    state,
    text,
)
from slurmsnap_ingest.bodies.jsondoc import JsonDoc
from slurmsnap_ingest.columns import (
    ORD,
    Column,
    ListSource,
    RawOnly,
    Table,
    dependency_table,
    json_scalar_column,
    json_text_column,
    json_wrapper_column,
    node_list_table,
    partition_list_table,
    provenance_columns,
    single_partition,
    tres_list,
    tres_spec,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import flatten_json, rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "scontrol-job"

#: The data_parser versions these declarations were checked on (design §11). Another version is
#: read with the same declarations, and the file records ``data_parser_unknown``.
TESTED_DATA_PARSERS = frozenset({"data_parser/v0.0.45"})

#: The memory unit of a bare JSON number: MiB *(example: memory_per_node equals squeue MinMemory
#: for 4,188 plain jobs; design §5)*.
JSON_MEMORY_BARE_UNIT = "MiB"


def _time_column(
    name: str,
    path: str,
    description: str,
    *,
    null_means: str | None = "not set",
    zero_is_null: bool = True,
    no_estimate_after: Any = None,
    derive: Any = None,
) -> Column:
    """Declare a ``TIMESTAMP`` column read from a wrapper whose number is epoch seconds.

    Args:
        name: the column name.
        path: the JSON path of the wrapper.
        description: what the time is.
        null_means: the README §7 phrases, joined with ``or``.
        zero_is_null: ``0`` means "not set", as scontrol-job prints for a time it has not got.
        no_estimate_after: a time after this is a placeholder for an estimate Slurm does not
            have (``NO_ESTIMATE_AFTER``).
        derive: a function of the parsed row that replaces the value after every column is
            parsed.

    Returns:
        The column.
    """
    options: dict[str, Any] = {"zero_is_null": zero_is_null}
    if no_estimate_after is not None:
        options["no_estimate_after"] = no_estimate_after
    return json_wrapper_column(
        name,
        path,
        description,
        column_type="TIMESTAMP",
        unit="UTC",
        null_means=null_means,
        then=epoch,
        then_profile=TIME,
        then_options=options,
        derive=derive,
    )


def _memory_column(name: str, path: str, description: str) -> Column:
    """Declare a ``_bytes`` column read from a wrapper whose number is MiB.

    Args:
        name: the column name.
        path: the JSON path of the wrapper.
        description: what the memory is.

    Returns:
        The column, in bytes (D-003).
    """
    return json_wrapper_column(
        name,
        path,
        description,
        unit="bytes",
        then=size_bytes,
        then_profile=SIZE,
        then_options={"bare": JSON_MEMORY_BARE_UNIT},
    )


def _array_job_id(row: dict[str, Any], values: Mapping[str, Any]) -> int | None:
    """Give ``array_job_id`` for an array record, and NULL for a plain job (README §5).

    Slurm fills ``array_job_id`` on every record. For a plain job the value is a printing
    convention, not an array. A plain job has no task index and no task expression; whether
    Slurm writes ``0`` or the job's own id for it is TO VERIFY (design §12), and the column
    is NULL either way.

    Args:
        row: the parsed row, with ``array_task_id`` and ``array_task_range`` filled.
        values: the item's values, unused.

    Returns:
        The array's id, or None.
    """
    if row["array_task_id"] is None and row["array_task_range"] is None:
        return None
    return row["array_job_id"]


def _het_job_id(row: dict[str, Any], values: Mapping[str, Any]) -> int | None:
    """Give ``het_job_id`` for a heterogeneous component, and NULL otherwise.

    The wrapper is set on every record, with ``HET_JOB_ID_NONE`` for a job that is not
    heterogeneous *(example: every record)*. A leader id is never 0.

    Args:
        row: the parsed row, with ``het_job_id`` filled.
        values: the item's values, unused.

    Returns:
        The leader's id, or None.
    """
    return None if row["het_job_id"] == HET_JOB_ID_NONE else row["het_job_id"]


def _het_job_offset(row: dict[str, Any], values: Mapping[str, Any]) -> int | None:
    """Give ``het_job_offset`` for a heterogeneous component, and NULL otherwise.

    The offset is meaningful only with a leader. This runs after ``_het_job_id``, so it reads
    the derived value.

    Args:
        row: the parsed row, with ``het_job_id`` derived.
        values: the item's values, unused.

    Returns:
        The offset, or None.
    """
    return None if row["het_job_id"] is None else row["het_job_offset"]


def _job_ref(row: dict[str, Any], values: Mapping[str, Any]) -> str:
    """Build the job's printed identity without a step (README §5, D-020).

    ``N_k`` for a split-off array task, ``N+M`` for a heterogeneous component, and ``N`` for
    everything else. A collapsed array record gets ``N``, the same as its ``job_id``: the task
    expression changes as tasks split off, and a key must not. It lives in
    ``array_task_range`` and ``array_task_throttle`` instead.

    Args:
        row: the parsed row, with the identity columns parsed and derived.
        values: the item's values, unused.

    Returns:
        The identity.
    """
    if row["array_task_id"] is not None:
        return f"{row['array_job_id']}_{row['array_task_id']}"
    if row["het_job_id"] is not None:
        return f"{row['het_job_id']}+{row['het_job_offset']}"
    return str(row["job_id"])


def _start_at(row: dict[str, Any], values: Mapping[str, Any]) -> Any:
    """Turn a pending job's placeholder start time into NULL.

    A pending job with no estimate carries ``start_time`` = ``submit_time`` +
    ``NO_ESTIMATE_START_OFFSET`` (upstream C07 §6). That is not an estimate, so the column is
    NULL, "no estimate".

    Args:
        row: the parsed row, with ``submit_at`` and ``start_at`` filled.
        values: the item's values, unused.

    Returns:
        The start time, or None.
    """
    start_at, submit_at = row["start_at"], row["submit_at"]
    if start_at is None or submit_at is None:
        return start_at
    return None if start_at - submit_at == NO_ESTIMATE_START_OFFSET else start_at


def _cluster_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that the item's ``cluster`` equals the file's cluster (design §10).

    Args:
        values: the item's values.
        row: the parsed row, with the provenance ``cluster``.

    Returns:
        True when the two agree.
    """
    return values["cluster"] == row["cluster"]


def _step_job_id_matches(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check that the wrapper ``step_id.job_id`` equals ``job_id`` (design §10).

    Args:
        values: the item's values.
        row: the parsed row, with ``job_id``.

    Returns:
        True when the two agree. False when the value is not a wrapper.
    """
    try:
        return json_number(values["step_id.job_id"]).value == row["job_id"]
    except ValueError:
        return False


JOB = Table(
    name="core.scontrol_job",
    source=SOURCE_NAME,
    grain="one per job record (pending tasks collapsed)",
    key=("job_id",),
    position_column="item_no",
    description=(
        "One row per job record the controller reported, in any state. The pending tasks of an "
        "array that have not been split off are one collapsed record. This is the controller's "
        "own view: per-partition priorities, the per-node allocation, the hold flag and the "
        "submit line, which squeue does not print."
    ),
    columns=provenance_columns("item_no")
    + (
        # Identity (README §5). The derived columns run in declaration order, so job_ref comes
        # after the het columns it reads.
        json_scalar_column(
            "job_id",
            "BIGINT",
            "job_id",
            "The record's numeric id; the key. A split-off task has its own id, a collapsed "
            "record has the array's.",
            nullable=False,
        ),
        json_wrapper_column(
            "array_job_id",
            "array_job_id",
            "The array's id. NULL for a plain job.",
            null_means="not applicable",
            derive=_array_job_id,
        ),
        json_wrapper_column(
            "array_task_id",
            "array_task_id",
            "The task index. Unset for a plain job and for a collapsed record.",
        ),
        Column(
            "array_task_range",
            "VARCHAR",
            "A collapsed record's task expression without its throttle (4-11). Only a "
            "collapsed record has one.",
            source="array_task_string",
            source_kind="json_path",
            parse=text,
            profile=TEXT,
            then=array_spec,
            take="task_range",
            null_means="not set",
        ),
        Column(
            "array_task_throttle",
            "BIGINT",
            "The %N throttle of the task expression.",
            source="array_task_string",
            source_kind="json_path",
            parse=text,
            profile=TEXT,
            then=array_spec,
            take="throttle",
            null_means="not set",
        ),
        json_wrapper_column(
            "array_max_tasks",
            "array_max_tasks",
            "The array's running-task limit as Slurm keeps it, on every record of the array. "
            "0 when there is none, kept as printed (TO VERIFY, design §12).",
            unit="count",
        ),
        json_wrapper_column(
            "het_job_id",
            "het_job_id",
            "The heterogeneous job's leader id. NULL when the job is not heterogeneous.",
            null_means="not applicable",
            derive=_het_job_id,
        ),
        json_wrapper_column(
            "het_job_offset",
            "het_job_offset",
            "The heterogeneous component's offset. NULL with het_job_id.",
            null_means="not applicable",
            derive=_het_job_offset,
        ),
        json_text_column(
            "het_job_id_set_printed",
            "het_job_id_set",
            "The component id list, as printed.",
        ),
        Column(
            "job_ref",
            "VARCHAR",
            "The printed identity without a step: N for a plain job and for a collapsed array "
            "record (D-020), N_k for a split-off task, N+M for a heterogeneous component.",
            source_kind="derived",
            derive=_job_ref,
            nullable=False,
        ),
        json_text_column(
            "sluid",
            "step_id.sluid",
            "Slurm's unique job id.",
            profile=NAME,
            null_means="not in this file",
        ),
        # Who
        json_text_column(
            "user_name",
            "user_name",
            "The user's name.",
            profile=NAME,
            null_means="not in this file",
        ),
        json_scalar_column(
            "user_id", "BIGINT", "user_id", "The uid.", null_means="not in this file"
        ),
        json_text_column(
            "group_name",
            "group_name",
            "The group's name.",
            profile=NAME,
            null_means="not in this file",
        ),
        json_scalar_column(
            "group_id", "BIGINT", "group_id", "The gid.", null_means="not in this file"
        ),
        json_text_column(
            "account", "account", "The account name.", profile=NAME, null_means="not in this file"
        ),
        json_scalar_column(
            "assoc_id",
            "BIGINT",
            "association_id",
            "The association id (sacctmgr_assoc).",
            null_means="not in this file",
        ),
        json_text_column(
            "qos", "qos", "The QOS name.", profile=NAME, null_means="not in this file"
        ),
        json_text_column("wckey", "wckey", "The WCKey."),
        json_text_column(
            "job_name",
            "name",
            "The job's name. It can hold =, commas and spaces.",
            profile=NAME,
            null_means="not in this file",
            multiline=True,
        ),
        json_text_column("mcs_label", "mcs_label", "The MCS label."),
        json_text_column(
            "mail_user", "mail_user", "The mail recipient: a user name or an address."
        ),
        json_scalar_column(
            "mail_type",
            "VARCHAR[]",
            "mail_type",
            "The mail events: BEGIN, END, FAIL, REQUEUE, TIME=N%, ... [] when none.",
            null_means="not in this file",
        ),
        # Where
        json_text_column(
            "partition_printed",
            "partition",
            "The partition list as printed. Every name is a row of scontrol_job_partition.",
            profile=NAME,
            null_means="not in this file",
            paired_with="core.scontrol_job_partition",
        ),
        Column(
            "partition",
            "VARCHAR",
            "The one partition when exactly one is listed. NULL when several are.",
            source="partition",
            source_kind="json_path",
            parse=text,
            profile=NAME,
            derive=single_partition,
            null_means="not applicable",
        ),
        json_text_column("reservation", "resv_name", "The reservation the job runs in."),
        json_text_column(
            "alloc_node",
            "allocating_node",
            "The host the job was submitted from. The JSON has no session id.",
            profile=NAME,
            null_means="not in this file",
        ),
        json_text_column("batch_host", "batch_host", "The node that runs the batch script."),
        json_text_column(
            "nodes_printed",
            "nodes",
            "The allocated nodes as printed. Expanded in scontrol_job_node, kind alloc.",
            paired_with="core.scontrol_job_node",
        ),
        json_text_column(
            "req_nodes_printed",
            "required_nodes",
            "The required nodes as printed. Kind req in scontrol_job_node.",
            paired_with="core.scontrol_job_node",
        ),
        json_text_column(
            "exc_nodes_printed",
            "excluded_nodes",
            "The excluded nodes as printed. Kind exc in scontrol_job_node.",
            paired_with="core.scontrol_job_node",
        ),
        json_text_column(
            "sched_nodes_printed",
            "scheduled_nodes",
            "The backfill scheduler's planned nodes as printed. Kind sched in scontrol_job_node.",
            paired_with="core.scontrol_job_node",
        ),
        json_text_column(
            "failed_nodes_printed",
            "failed_node",
            "The node whose failure ended the job, as printed. Kind failed in scontrol_job_node.",
            paired_with="core.scontrol_job_node",
        ),
        json_text_column(
            "features", "features", "A constraint expression (&, |, [...]), kept whole."
        ),
        json_text_column("prefer", "prefer", "A preferred-feature expression, kept whole."),
        json_text_column("cluster_features", "cluster_features", "The cluster features required."),
        json_text_column(
            "batch_features", "batch_features", "The features required of the batch host."
        ),
        json_text_column("network", "network", "The network specification."),
        json_scalar_column(
            "req_switch_count",
            "BIGINT",
            "required_switches",
            "The number of switches requested.",
            unit="count",
            null_means="not in this file",
        ),
        json_scalar_column(
            "wait4switch_s",
            "BIGINT",
            "maximum_switch_wait_time",
            "How long to wait for the switches. Slurm keeps it in seconds (TO VERIFY, design §12).",
            unit="seconds",
            null_means="not in this file",
        ),
        json_scalar_column(
            "gres_detail",
            "VARCHAR[]",
            "gres_detail",
            "One printed GRES allocation per allocated node, in node order: gpu:1(IDX:0). [] "
            "when the job holds no GRES.",
            null_means="not in this file",
        ),
        # State and scheduling
        Column(
            "state",
            "VARCHAR",
            "The base state: the first word of job_state, for example PENDING.",
            source="job_state",
            source_kind="json_path",
            parse=state,
            take="base",
            null_means="not in this file",
        ),
        Column(
            "state_flags",
            "VARCHAR[]",
            "The state flags: the words of job_state after the first. [] when there is one word.",
            source="job_state",
            source_kind="json_path",
            parse=state,
            take="flags",
            null_means="not in this file",
        ),
        json_text_column(
            "reason", "state_reason", "The pending or failure reason code: Priority, Dependency."
        ),
        json_text_column(
            "state_description",
            "state_description",
            "The controller's free-text detail of the reason.",
            multiline=True,
        ),
        json_scalar_column(
            "is_held", "BOOLEAN", "hold", "Whether the job is held.", null_means="not in this file"
        ),
        json_wrapper_column(
            "priority", "priority", "The integer priority. 0 for a held job.", null_means="not set"
        ),
        json_scalar_column(
            "nice",
            "BIGINT",
            "nice",
            "The nice value. It can be negative.",
            null_means="not in this file",
        ),
        json_scalar_column(
            "restart_count",
            "BIGINT",
            "restart_cnt",
            "How many times the job was restarted.",
            unit="count",
            null_means="not in this file",
        ),
        json_scalar_column(
            "exit_code_status",
            "VARCHAR[]",
            "exit_code.status",
            "The exit status words: SUCCESS, ERROR, SIGNALED.",
            null_means="not in this file",
        ),
        json_wrapper_column(
            "exit_code", "exit_code.return_code", "The exit code. Unset for a signalled job."
        ),
        json_wrapper_column("exit_signal", "exit_code.signal.id", "The signal that ended the job."),
        json_text_column(
            "exit_signal_name",
            "exit_code.signal.name",
            "The signal's name: KILL, TERM, ... Slurm prints a number for a signal it has no "
            "name for.",
        ),
        json_scalar_column(
            "derived_exit_code_status",
            "VARCHAR[]",
            "derived_exit_code.status",
            "The derived exit status words: as exit_code_status, plus PENDING.",
            null_means="not in this file",
        ),
        json_wrapper_column(
            "derived_exit_code", "derived_exit_code.return_code", "The derived exit code."
        ),
        json_wrapper_column(
            "derived_exit_signal",
            "derived_exit_code.signal.id",
            "The derived exit signal.",
        ),
        json_text_column(
            "derived_exit_signal_name",
            "derived_exit_code.signal.name",
            "The derived exit signal's name.",
        ),
        json_scalar_column(
            "is_batch",
            "BOOLEAN",
            "batch_flag",
            "Whether the job is a batch job.",
            null_means="not in this file",
        ),
        json_scalar_column(
            "is_requeue_allowed",
            "BOOLEAN",
            "requeue",
            "Whether the job may be requeued.",
            null_means="not in this file",
        ),
        json_scalar_column(
            "is_reboot_requested",
            "BOOLEAN",
            "reboot",
            "Whether the job asked for a reboot.",
            null_means="not in this file",
        ),
        json_scalar_column(
            "is_contiguous",
            "BOOLEAN",
            "contiguous",
            "Whether the job asked for contiguous nodes.",
            null_means="not in this file",
        ),
        json_text_column("cron", "cron", "The crontab specification of an scrontab job."),
        json_scalar_column(
            "shared",
            "VARCHAR[]",
            "shared",
            "The oversubscribe modes as a list. [] when none.",
            null_means="not in this file",
        ),
        Column(
            "profile",
            "VARCHAR[]",
            "The acct_gather profile types: ENERGY, TASK, ... NOT_SET is a sentinel, so "
            "[NOT_SET] gives [].",
            source="profile",
            source_kind="json_path",
            parse=json_word_list,
            profile=TEXT,
            null_means="not in this file",
        ),
        json_scalar_column(
            "flags",
            "VARCHAR[]",
            "flags",
            "The controller's job flags: DEPENDENT, BACKFILL_ATTEMPTED, ...",
            null_means="not in this file",
        ),
        json_text_column(
            "dependency_printed",
            "dependency",
            "The dependency expression as printed. Items in scontrol_job_dependency.",
            paired_with="core.scontrol_job_dependency",
        ),
        Column(
            "is_dependency_any",
            "BOOLEAN",
            "True when the dependency items are joined by ? (any one suffices).",
            source="dependency",
            source_kind="json_path",
            parse=text,
            profile=TEXT,
            then=dependency,
            take="is_any",
            null_means="not set",
        ),
        json_wrapper_column(
            "billable_tres",
            "billable_tres",
            "The billing units of the allocation. Unset until the job starts.",
            column_type="DOUBLE",
            unit="count",
        ),
        # Times
        _time_column(
            "submit_at",
            "submit_time",
            "When the job was submitted.",
            null_means="not in this file",
            zero_is_null=False,
        ),
        _time_column("eligible_at", "eligible_time", "When the job became eligible. 0 when held."),
        _time_column("accrue_at", "accrue_time", "When the job began accruing age priority."),
        _time_column(
            "start_at",
            "start_time",
            "When the job started, or the scheduler's estimate for a pending job.",
            null_means="not set or no estimate",
            derive=_start_at,
        ),
        _time_column(
            "end_at",
            "end_time",
            "When the job ended, or the expected end of a running job.",
            null_means="not set or no estimate",
            no_estimate_after=NO_ESTIMATE_AFTER,
        ),
        _time_column("deadline_at", "deadline", "The job's deadline."),
        _time_column("preempt_at", "preempt_time", "When the job was preempted."),
        _time_column("preemptable_at", "preemptable_time", "When the job becomes preemptable."),
        _time_column("suspend_at", "suspend_time", "When the job was last suspended or resumed."),
        _time_column("resize_at", "resize_time", "When the job was last resized."),
        _time_column(
            "last_sched_eval_at",
            "last_sched_evaluation",
            "When the scheduler last evaluated the job.",
            null_means="not in this file",
            zero_is_null=False,
        ),
        json_wrapper_column(
            "pre_suspend_s",
            "pre_sus_time",
            "The run time before the last suspend: a duration, despite its name.",
            unit="seconds",
        ),
        json_wrapper_column(
            "time_limit_s",
            "time_limit",
            "The time limit. The JSON is minutes.",
            unit="seconds",
            null_means="unlimited",
            unlimited_column="time_limit_unlimited",
            then=minutes_s,
            then_profile=DURATION,
        ),
        unlimited_column("time_limit_s", "True when time_limit is infinite."),
        json_wrapper_column(
            "time_min_s",
            "time_minimum",
            "The --time-min limit. The JSON is minutes.",
            unit="seconds",
            null_means="unlimited",
            unlimited_column="time_min_unlimited",
            then=minutes_s,
            then_profile=DURATION,
        ),
        unlimited_column("time_min_s", "True when time_minimum is infinite."),
        json_wrapper_column(
            "delay_boot_s",
            "delay_boot",
            "How long to delay a reboot. Slurm keeps it in seconds (TO VERIFY, design §12).",
            unit="seconds",
        ),
        # Size and requests
        json_wrapper_column("cpu_count", "cpus", "The number of CPUs.", unit="count"),
        json_wrapper_column(
            "node_count",
            "node_count",
            "The number of nodes: requested for a pending job, allocated for a running one.",
            unit="count",
        ),
        json_wrapper_column("task_count", "tasks", "The number of tasks.", unit="count"),
        json_wrapper_column(
            "min_cpus_per_node",
            "minimum_cpus_per_node",
            "The minimum CPUs per node.",
            unit="count",
        ),
        json_wrapper_column(
            "max_cpus",
            "max_cpus",
            "The maximum CPUs. 0 means not set; kept as printed (TO VERIFY, design §12).",
            unit="count",
        ),
        json_wrapper_column(
            "max_nodes",
            "max_nodes",
            "The maximum nodes. 0 means not set; kept as printed (TO VERIFY, design §12).",
            unit="count",
        ),
        json_wrapper_column("cpus_per_task", "cpus_per_task", "The CPUs per task.", unit="count"),
        _memory_column(
            "memory_per_node_bytes",
            "memory_per_node",
            "The memory requested per node. Exactly one of this and memory_per_cpu_bytes is set.",
        ),
        _memory_column("memory_per_cpu_bytes", "memory_per_cpu", "The memory requested per CPU."),
        _memory_column(
            "min_tmp_disk_bytes",
            "minimum_tmp_disk_per_node",
            "The minimum temporary disk per node (TO VERIFY, design §12).",
        ),
        json_scalar_column(
            "sockets_per_board",
            "BIGINT",
            "sockets_per_board",
            "The sockets per board.",
            unit="count",
            null_means="not in this file",
        ),
        json_wrapper_column(
            "sockets_per_node", "sockets_per_node", "The sockets per node.", unit="count"
        ),
        json_wrapper_column(
            "cores_per_socket", "cores_per_socket", "The cores per socket.", unit="count"
        ),
        json_wrapper_column(
            "threads_per_core", "threads_per_core", "The threads per core.", unit="count"
        ),
        json_wrapper_column(
            "tasks_per_board", "tasks_per_board", "The tasks per board.", unit="count"
        ),
        json_wrapper_column(
            "tasks_per_core",
            "tasks_per_core",
            "The tasks per core.",
            unit="count",
            null_means="not set or unlimited",
            unlimited_column="tasks_per_core_unlimited",
        ),
        unlimited_column("tasks_per_core", "True when tasks_per_core is infinite."),
        json_wrapper_column(
            "tasks_per_node", "tasks_per_node", "The tasks per node.", unit="count"
        ),
        json_wrapper_column(
            "tasks_per_socket",
            "tasks_per_socket",
            "The tasks per socket.",
            unit="count",
            null_means="not set or unlimited",
            unlimited_column="tasks_per_socket_unlimited",
        ),
        unlimited_column("tasks_per_socket", "True when tasks_per_socket is infinite."),
        json_wrapper_column(
            "tasks_per_tres", "tasks_per_tres", "The tasks per TRES.", unit="count"
        ),
        json_scalar_column(
            "core_spec",
            "BIGINT",
            "core_spec",
            "The specialized cores. Its placeholder is TO VERIFY (design §12).",
            unit="count",
            null_means="placeholder",
            placeholders=NO_VAL,
        ),
        json_scalar_column(
            "thread_spec",
            "BIGINT",
            "thread_spec",
            "The specialized threads. 32766 means none.",
            unit="count",
            null_means="placeholder",
            placeholders=THREAD_SPEC_NONE,
        ),
        json_scalar_column(
            "segment_size",
            "BIGINT",
            "segment_size",
            "The segment size.",
            unit="count",
            null_means="not in this file",
        ),
        json_scalar_column(
            "job_size",
            "VARCHAR[]",
            "job_size_str",
            "The node-count expressions of a --nodes list. [] when none.",
            null_means="not in this file",
        ),
        json_wrapper_column(
            "cpu_frequency_min",
            "cpu_frequency_minimum",
            "Slurm's CPU frequency value, kept as it is (TO VERIFY, design §12).",
        ),
        json_wrapper_column(
            "cpu_frequency_max",
            "cpu_frequency_maximum",
            "Slurm's CPU frequency value, kept as it is (TO VERIFY, design §12).",
        ),
        json_wrapper_column(
            "cpu_frequency_governor",
            "cpu_frequency_governor",
            "Slurm's governor code, kept as it is (TO VERIFY, design §12).",
        ),
        json_scalar_column(
            "memory_update_delay",
            "BIGINT",
            "memory_update_delay",
            "Kept as printed. The meaning and unit are TO VERIFY (design §12).",
            null_means="not in this file",
        ),
        json_scalar_column(
            "memory_update_margin",
            "BIGINT",
            "memory_update_margin",
            "Kept as printed. The meaning and unit are TO VERIFY (design §12).",
            null_means="not in this file",
        ),
        json_text_column(
            "tres_req_printed",
            "tres_req_str",
            "The requested TRES as printed. Items in scontrol_job_tres, kind req.",
            profile=NAME,
            null_means="not in this file",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "tres_alloc_printed",
            "tres_alloc_str",
            "The allocated TRES as printed. Kind alloc.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "tres_per_job_printed",
            "tres_per_job",
            "The TRES per job as printed (gres/gpu:1). Kind per_job.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "tres_per_node_printed",
            "tres_per_node",
            "The TRES per node as printed. Kind per_node.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "tres_per_socket_printed",
            "tres_per_socket",
            "The TRES per socket as printed. Kind per_socket.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "tres_per_task_printed",
            "tres_per_task",
            "The TRES per task as printed (cpu=8). Kind per_task.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "cpus_per_tres_printed",
            "cpus_per_tres",
            "The CPUs per TRES as printed. Kind cpus_per_tres.",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column(
            "mem_per_tres_printed",
            "memory_per_tres",
            "The memory per TRES as printed. Kind mem_per_tres; values in MiB (TO VERIFY, "
            "design §12).",
            paired_with="core.scontrol_job_tres",
        ),
        json_text_column("tres_bind", "tres_bind", "A binding specification, kept whole."),
        json_text_column("tres_freq", "tres_freq", "A frequency specification, kept whole."),
        json_text_column("licenses_printed", "licenses", "The licenses requested: name:count,..."),
        json_text_column("licenses_alloc_printed", "licenses_allocated", "The licenses allocated."),
        # Allocation summary: job_resources is an object for a job that holds nodes and null
        # otherwise. The columns are optional, so the null object raises no missing_field.
        json_scalar_column(
            "allocation_select_type",
            "VARCHAR[]",
            "job_resources.select_type",
            "The select plugin's mode: CR_CORE_MEMORY, ...",
            null_means="not applicable",
            optional=True,
        ),
        json_scalar_column(
            "allocation_node_select_type",
            "VARCHAR[]",
            "job_resources.nodes.select_type",
            "The node selection mode: ONE_ROW, ...",
            null_means="not applicable",
            optional=True,
        ),
        json_scalar_column(
            "allocation_cpu_count",
            "BIGINT",
            "job_resources.cpus",
            "The CPUs allocated. Equals cpu_count for a running job.",
            unit="count",
            null_means="not applicable",
            optional=True,
        ),
        json_scalar_column(
            "allocation_node_count",
            "BIGINT",
            "job_resources.nodes.count",
            "The nodes allocated: the number of scontrol_job_allocation rows.",
            unit="count",
            null_means="not applicable",
            optional=True,
        ),
        json_text_column(
            "allocation_nodes_printed",
            "job_resources.nodes.list",
            "The allocation's hostlist. It can differ from nodes: a completing job holds "
            "resources with an empty nodes. The names are rows of scontrol_job_allocation.",
            null_means="not applicable",
            paired_with="core.scontrol_job_allocation",
            optional=True,
        ),
        json_scalar_column(
            "is_allocation_whole_node",
            "BOOLEAN",
            "job_resources.nodes.whole",
            "Whether whole nodes were allocated.",
            null_means="not applicable",
            optional=True,
        ),
        json_wrapper_column(
            "allocation_threads_per_core",
            "job_resources.threads_per_core",
            "The threads per core of the allocation.",
            unit="count",
            null_means="not applicable or not set",
            optional=True,
        ),
        # Paths and text
        json_text_column(
            "command",
            "command",
            "The script or command. Empty for an interactive job.",
            multiline=True,
        ),
        json_text_column(
            "work_dir",
            "current_working_directory",
            "The working directory.",
            null_means="not in this file",
            multiline=True,
        ),
        json_text_column(
            "submit_line",
            "submit_line",
            "The sbatch or salloc command line as typed. It can hold raw newlines.",
            multiline=True,
        ),
        json_text_column(
            "stdin_path", "standard_input", "Standard input as submitted.", multiline=True
        ),
        json_text_column(
            "stdout_path", "standard_output", "Standard output as submitted.", multiline=True
        ),
        json_text_column(
            "stderr_path", "standard_error", "Standard error as submitted.", multiline=True
        ),
        json_text_column(
            "stdin_expanded_path",
            "stdin_expanded",
            "Standard input with %j-style patterns expanded.",
            multiline=True,
        ),
        json_text_column(
            "stdout_expanded_path",
            "stdout_expanded",
            "Standard output with %j-style patterns expanded.",
            multiline=True,
        ),
        json_text_column(
            "stderr_expanded_path",
            "stderr_expanded",
            "Standard error with %j-style patterns expanded.",
            multiline=True,
        ),
        json_text_column("comment", "comment", "The user's comment.", multiline=True),
        json_text_column(
            "admin_comment", "admin_comment", "The administrator's comment.", multiline=True
        ),
        json_text_column(
            "system_comment", "system_comment", "The system's comment.", multiline=True
        ),
        json_text_column("extra", "extra", "The --extra string.", multiline=True),
        json_text_column("selinux_context", "selinux_context", "The SELinux context."),
        # Burst buffers, containers and federation
        json_text_column("burst_buffer", "burst_buffer", "The burst buffer specification."),
        json_text_column("burst_buffer_state", "burst_buffer_state", "The burst buffer state."),
        json_text_column("container", "container", "The container bundle path."),
        json_text_column("container_id", "container_id", "The container id."),
        json_text_column("container_type", "container_type", "The container type."),
        json_text_column("federation_origin", "federation_origin", "The federation origin."),
        json_text_column(
            "federation_siblings_active",
            "federation_siblings_active",
            "The active federation siblings.",
        ),
        json_text_column(
            "federation_siblings_viable",
            "federation_siblings_viable",
            "The viable federation siblings.",
        ),
    ),
    raw_only=(
        RawOnly(
            "cluster",
            "provenance",
            "Repeats the file's # cluster: line. Equality is an invariant (design §10).",
            check=_cluster_matches,
        ),
        RawOnly(
            "step_id.job_id",
            "duplicate",
            "A wrapper that repeats job_id. Equality is an invariant (design §10).",
            check=_step_job_id_matches,
        ),
        RawOnly(
            "step_id.step_het_component",
            "not meaningful",
            "A job record is not a step. Unset in every record (example).",
        ),
        RawOnly(
            "step_id.step_id",
            "not meaningful",
            "A job record is not a step. Its constant value is TO VERIFY (design §12).",
        ),
        RawOnly(
            "job_resources",
            "not meaningful",
            "The null object of a job that holds no nodes. The allocation columns are then "
            "NULL, and scontrol_job_allocation has no rows.",
        ),
    ),
)

JOB_PARTITION = partition_list_table(JOB, "partition", profile=NAME)

JOB_NODE = node_list_table(
    JOB,
    {
        "alloc": "nodes",
        "req": "required_nodes",
        "exc": "excluded_nodes",
        "sched": "scheduled_nodes",
        "failed": "failed_node",
    },
    profile=TEXT,
)

#: The TRES lists print in two forms (design §14): type=value lists through tres_list, and
#: request specs (gres/gpu:1) through tres_spec.
JOB_TRES = tres_table(
    JOB,
    {
        "alloc": ListSource("tres_alloc_str", tres_list, {"profile": TEXT}),
        "req": ListSource("tres_req_str", tres_list, {"profile": TEXT}),
        "per_job": ListSource("tres_per_job", tres_spec, {"profile": TEXT}),
        "per_node": ListSource("tres_per_node", tres_spec, {"profile": TEXT}),
        "per_socket": ListSource("tres_per_socket", tres_spec, {"profile": TEXT}),
        "per_task": ListSource("tres_per_task", tres_list, {"profile": TEXT}),
        "cpus_per_tres": ListSource("cpus_per_tres", tres_spec, {"profile": TEXT}),
        "mem_per_tres": ListSource("memory_per_tres", tres_spec, {"profile": TEXT}),
    },
)

JOB_DEPENDENCY = dependency_table(JOB, "dependency")

#: The parent's key, repeated on a child with its own columns (README §6).
PARENT_JOB_ID = Column(
    "job_id",
    "BIGINT",
    "The parent's key: the job record's id.",
    source_kind="derived",
    nullable=False,
)

PRIORITY_BY_PARTITION_PATH = "priority_by_partition"

JOB_PRIORITY_BY_PARTITION = Table(
    name="core.scontrol_job_priority_by_partition",
    source=SOURCE_NAME,
    grain="one per (job, partition) priority",
    key=("job_id", "partition"),
    position_column="item_no",
    description=(
        "One row per partition a pending job could run in, with the priority the controller "
        "computed for it. A job that lists several partitions has one priority per partition "
        "here, which is what the scheduler compares (design §14.1)."
    ),
    parent=JOB,
    lists={None: ListSource(PRIORITY_BY_PARTITION_PATH)},
    columns=provenance_columns("item_no")
    + (
        PARENT_JOB_ID,
        ORD,
        json_text_column(
            "partition",
            f"{PRIORITY_BY_PARTITION_PATH}[].partition",
            "The partition; the key with job_id.",
            profile=NAME,
            nullable=False,
        ),
        json_scalar_column(
            "priority",
            "BIGINT",
            f"{PRIORITY_BY_PARTITION_PATH}[].priority",
            "The integer priority in that partition.",
            null_means="not in this file",
        ),
    ),
)

ALLOCATION_PATH = "job_resources.nodes.allocation"


def _allocation_count_column(name: str, leaf: str, description: str) -> Column:
    """Declare a count column of the allocation child, read from an unwrapped integer.

    Args:
        name: the column name.
        leaf: the path inside an allocation item, for example ``cpus.count``.
        description: what the count is.

    Returns:
        The column.
    """
    return json_scalar_column(
        name,
        "BIGINT",
        f"{ALLOCATION_PATH}[].{leaf}",
        description,
        unit="count",
        null_means="not in this file",
    )


def _allocation_memory_column(name: str, leaf: str, description: str) -> Column:
    """Declare a ``_bytes`` column of the allocation child, read from an unwrapped MiB integer.

    The design reads the integer with ``size_bytes`` alone. That parser takes a string, so
    ``json_value`` reads the integer first and ``size_bytes`` converts its text.

    Args:
        name: the column name.
        leaf: the path inside an allocation item, for example ``memory.allocated``.
        description: what the memory is.

    Returns:
        The column, in bytes (D-003). The JSON is MiB (TO VERIFY, design §14.2 item 12).
    """
    return Column(
        name,
        "BIGINT",
        description,
        source=f"{ALLOCATION_PATH}[].{leaf}",
        source_kind="json_path",
        parse=json_value,
        then=size_bytes,
        then_profile=SIZE,
        then_options={"bare": JSON_MEMORY_BARE_UNIT},
        unit="bytes",
        null_means="not in this file",
    )


JOB_ALLOCATION = Table(
    name="core.scontrol_job_allocation",
    source=SOURCE_NAME,
    grain="one per allocated node",
    key=("job_id", "node_name"),
    position_column="item_no",
    description=(
        "One row per node a running job holds, with the CPUs and memory allocated and used on "
        "that node. The per-socket and per-core detail below it stays in raw.json_item "
        "(design §14.2)."
    ),
    parent=JOB,
    lists={None: ListSource(ALLOCATION_PATH)},
    columns=provenance_columns("item_no")
    + (
        PARENT_JOB_ID,
        ORD,
        json_text_column(
            "node_name",
            f"{ALLOCATION_PATH}[].name",
            "The node; the key with job_id.",
            profile=NAME,
            nullable=False,
        ),
        json_scalar_column(
            "node_index",
            "BIGINT",
            f"{ALLOCATION_PATH}[].index",
            "Slurm's index for the node. Within the allocation or the cluster's node table is "
            "TO VERIFY (design §14.2 item 12).",
            null_means="not in this file",
        ),
        _allocation_count_column("cpu_count", "cpus.count", "The CPUs allocated on the node."),
        _allocation_count_column(
            "cpu_used_count", "cpus.used", "The CPUs in use by the job's steps on the node."
        ),
        _allocation_memory_column(
            "memory_allocated_bytes", "memory.allocated", "The memory allocated on the node."
        ),
        _allocation_memory_column(
            "memory_used_bytes", "memory.used", "The memory in use on the node."
        ),
    ),
    raw_only=tuple(
        RawOnly(
            f"{ALLOCATION_PATH}[].{leaf}",
            "not meaningful",
            "The per-socket, per-core detail of an allocation: too fine for core until a "
            "downstream need appears (implementation-plan.md §7.9). raw.json_item keeps it.",
        )
        for leaf in (
            "sockets",
            "sockets[].index",
            "sockets[].cores",
            "sockets[].cores[].index",
            "sockets[].cores[].status",
        )
    ),
)

TABLES = (
    JOB,
    JOB_PARTITION,
    JOB_NODE,
    JOB_TRES,
    JOB_DEPENDENCY,
    JOB_PRIORITY_BY_PARTITION,
    JOB_ALLOCATION,
)


def rows(context: FileContext, doc: JsonDoc) -> Iterator[TableRow]:
    """Turn the file's ``jobs`` items into ``core`` rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        doc: the JSON reader's document, with its items.

    Yields:
        ``(table name, row)`` pairs for the seven tables.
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
        context.issues.append(Issue("empty_collection", "the jobs collection is empty"))
    mappings = ((item_no, flatten_json(item)) for item_no, item in enumerate(doc.items, 1))
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME,
    format="json",
    tables=TABLES,
    rows=rows,
    tested_data_parsers=TESTED_DATA_PARSERS,
)
