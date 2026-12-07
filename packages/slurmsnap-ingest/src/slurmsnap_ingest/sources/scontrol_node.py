"""The `scontrol-node` source: one text object per node.

The design is plans/tables/core.scontrol_node.md. The ``Table`` declarations below are the one
home of the table's columns (D-017); the design file points here. One parent, ``scontrol_node``,
and four children: the partitions a node is in, its features, its TRES, and its GRES.

Three notes that are easy to miss:

- ``Gres``, ``AvailableFeatures`` and ``ActiveFeatures`` print ``(null)`` on some nodes
  *(example: 1,020 nodes and 1 node)*. Their children use the ``TEXT`` profile, so that
  ``(null)`` gives no rows instead of a feature or a GRES named ``(null)``.
- The bare memory numbers (``RealMemory``, ``AllocMem``, ``FreeMem``, ``TmpDisk``) are MiB
  (upstream C03 §5). The ``CfgTRES`` ``mem`` item carries an ``M`` suffix and equals
  ``RealMemory``; the integration test checks that on every node.
- ``State`` carries flags after ``+``. ``state`` is the base word, ``state_flags`` the rest,
  and ``state_printed`` the whole.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from slurmsnap_common.values import (
    LIMIT,
    NAME,
    NUMBER,
    SIZE,
    TEXT,
    TIME,
    ValueProfile,
    epoch,
    integer,
    real,
    reason,
    size_bytes,
    state,
    text,
    tres_list,
    tres_spec,
)
from slurmsnap_ingest.bodies.text import TextObject
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    Table,
    name_list_table,
    partition_list_table,
    provenance_columns,
    single_partition,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

#: The keys whose value is the rest of the line (AGENTS.md §4.4). Slurm has no option to report
#: this, so upstream and this module both hardcode it; this is its one home in the code.
FREE_TEXT_KEYS = frozenset({"OS", "Reason", "Comment", "Extra"})

SOURCE_NAME = "scontrol-node"

#: Node reasons are free text with an optional ``[user@epoch]`` tail.
NODE_REASON = {"mode": "node"}

#: Bare memory numbers in node text are MiB (upstream C03 §5).
BARE_MIB = {"bare": "MiB"}


def text_column(
    name: str,
    source: str,
    description: str,
    *,
    profile: ValueProfile = TEXT,
    null_means: str = "not set",
    optional: bool = False,
    paired_with: str | None = None,
) -> Column:
    """Declare a text column read from one key.

    Args:
        name: the column name.
        source: the text key.
        description: what the column holds.
        profile: ``TEXT`` for optional words, ``NAME`` where only the empty string is NULL.
        null_means: the NULL phrase.
        optional: Slurm prints the key only when it applies.
        paired_with: the column or child table this printed form pairs with.

    Returns:
        The column.
    """
    return Column(
        name,
        "VARCHAR",
        description,
        source=source,
        source_kind="text_key",
        parse=text,
        profile=profile,
        null_means=null_means,
        optional=optional,
        paired_with=paired_with,
    )


def count_column(name: str, source: str, description: str) -> Column:
    """Declare a count read from one key, always printed.

    Args:
        name: the column name.
        source: the text key.
        description: what is counted.

    Returns:
        A ``BIGINT`` column in ``count``.
    """
    return Column(
        name,
        "BIGINT",
        description,
        source=source,
        source_kind="text_key",
        parse=integer,
        profile=NUMBER,
        unit="count",
        null_means="not in this file",
    )


def memory_column(name: str, source: str, description: str, *, null_means: str) -> Column:
    """Declare a memory amount read from a bare-MiB key.

    Args:
        name: the column name, ending in ``_bytes``.
        source: the text key.
        description: what the amount is.
        null_means: the NULL phrase.

    Returns:
        A ``BIGINT`` column in bytes.
    """
    return Column(
        name,
        "BIGINT",
        description,
        source=source,
        source_kind="text_key",
        parse=size_bytes,
        profile=SIZE,
        parse_options=BARE_MIB,
        unit="bytes",
        null_means=null_means,
    )


def time_column(name: str, source: str, description: str, *, null_means: str) -> Column:
    """Declare a point in time read from an epoch-seconds key.

    Args:
        name: the column name, ending in ``_at``.
        source: the text key.
        description: what moment it is.
        null_means: the NULL phrase.

    Returns:
        A ``TIMESTAMP`` column in UTC.
    """
    return Column(
        name,
        "TIMESTAMP",
        description,
        source=source,
        source_kind="text_key",
        parse=epoch,
        profile=TIME,
        unit="UTC",
        null_means=null_means,
    )


def reason_part(name: str, column_type: str, description: str, take: str, **options: Any) -> Column:
    """Declare one part of the ``Reason`` value: its text, its user or its time.

    Args:
        name: the column name.
        column_type: ``VARCHAR`` or ``TIMESTAMP``.
        description: what the part is.
        take: the ``Reason`` field to keep.
        options: more ``Column`` arguments, such as ``unit``.

    Returns:
        The column. It is optional: Slurm prints ``Reason`` only on a drained or down node.
    """
    return Column(
        name,
        column_type,
        description,
        source="Reason",
        source_kind="text_key",
        parse=reason,
        profile=TEXT,
        parse_options=NODE_REASON,
        take=take,
        null_means="not set",
        optional=True,
        **options,
    )


NODE = Table(
    name="core.scontrol_node",
    source=SOURCE_NAME,
    grain="one per node",
    key=("node_name",),
    position_column="object_no",
    description=(
        "One row per node the controller knew at capture time: its hardware, its state and "
        "flags, why it is drained or down, what it has configured and allocated, and which "
        "partitions and reservation it belongs to."
    ),
    columns=provenance_columns("object_no")
    + (
        # Identity
        Column(
            "node_name",
            "VARCHAR",
            "The node's name; the key.",
            source="NodeName",
            source_kind="text_key",
            parse=text,
            profile=NAME,
            nullable=False,
        ),
        text_column(
            "node_addr",
            "NodeAddr",
            "The address slurmctld uses to reach the node.",
            profile=NAME,
            null_means="not in this file",
        ),
        text_column(
            "node_hostname",
            "NodeHostName",
            "The host name slurmd reports. It can differ from node_name, so both are kept.",
            profile=NAME,
            null_means="not in this file",
        ),
        text_column(
            "arch",
            "Arch",
            "The processor architecture slurmd reports. Absent while a node has never registered.",
            optional=True,
        ),
        text_column(
            "os",
            "OS",
            "The operating system string slurmd reports: the rest of its line. Absent while a "
            "node has never registered.",
            optional=True,
        ),
        text_column(
            "version",
            "Version",
            "The slurmd version. Absent while a node has never registered.",
            optional=True,
        ),
        text_column("owner", "Owner", "The user who owns the node, if any. N/A means none."),
        text_column("mcs_label", "MCS_label", "The node's MCS label. N/A means none."),
        # Hardware
        count_column("board_count", "Boards", "The number of boards."),
        count_column("socket_count", "Sockets", "The number of sockets."),
        count_column("cores_per_socket", "CoresPerSocket", "The number of cores per socket."),
        count_column("threads_per_core", "ThreadsPerCore", "The number of threads per core."),
        count_column("cpu_count", "CPUTot", "The number of CPUs."),
        count_column(
            "cpu_effective_count",
            "CPUEfctv",
            "The CPUs available to jobs: CPUTot less the specialized cores.",
        ),
        count_column("cpu_alloc_count", "CPUAlloc", "The CPUs allocated to jobs now."),
        Column(
            "cpu_load",
            "DOUBLE",
            "The load average slurmd reports. N/A while slurmd has not reported.",
            source="CPULoad",
            source_kind="text_key",
            parse=real,
            profile=NUMBER,
            null_means="not set",
        ),
        memory_column(
            "real_memory_bytes",
            "RealMemory",
            "The memory configured for jobs. Printed as bare MiB.",
            null_means="not in this file",
        ),
        memory_column(
            "alloc_memory_bytes",
            "AllocMem",
            "The memory allocated to jobs now. Printed as bare MiB.",
            null_means="not in this file",
        ),
        memory_column(
            "free_memory_bytes",
            "FreeMem",
            "The free memory slurmd reports. Printed as bare MiB; N/A while slurmd has not "
            "reported.",
            null_means="not set",
        ),
        memory_column(
            "tmp_disk_bytes",
            "TmpDisk",
            "The temporary disk space configured. Printed as bare MiB.",
            null_means="not in this file",
        ),
        Column(
            "weight",
            "BIGINT",
            "The scheduling weight. Slurm prefers nodes with a lower weight.",
            source="Weight",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "current_watts",
            "BIGINT",
            "The power draw now, in watts. 0 when no energy plugin reports.",
            source="CurrentWatts",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            unit="watts",
            null_means="not in this file",
        ),
        Column(
            "average_watts",
            "BIGINT",
            "The average power draw, in watts. 0 when no energy plugin reports.",
            source="AveWatts",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            unit="watts",
            null_means="not in this file",
        ),
        text_column(
            "restricted_cores_per_gpu_printed",
            "RestrictedCoresPerGPU",
            "Kept whole until its form is known (design §12).",
            optional=True,
        ),
        # State
        Column(
            "state",
            "VARCHAR",
            "The base state word: IDLE, MIXED, ALLOCATED, DOWN, UNKNOWN, ...",
            source="State",
            source_kind="text_key",
            parse=state,
            take="base",
            null_means="not in this file",
        ),
        Column(
            "state_flags",
            "VARCHAR[]",
            "The flag words after the base state, in printed order: DRAIN, PLANNED, RESERVED, "
            "NOT_RESPONDING, COMPLETING, REBOOT_REQUESTED, ... Empty when there are none.",
            source="State",
            source_kind="text_key",
            parse=state,
            take="flags",
            null_means="not in this file",
        ),
        text_column(
            "state_printed",
            "State",
            "The state as printed, for example MIXED+DRAIN.",
            profile=NAME,
            null_means="not in this file",
            paired_with="state",
        ),
        text_column(
            "next_state",
            "NextState",
            "The state the node takes after a reboot, when one is requested.",
            optional=True,
        ),
        reason_part(
            "reason",
            "VARCHAR",
            "Why the node is drained or down: the text before the [user@epoch] tail.",
            "text",
        ),
        reason_part(
            "reason_user", "VARCHAR", "Who set the reason. NULL when the tail is absent.", "user"
        ),
        reason_part(
            "reason_at",
            "TIMESTAMP",
            "When the reason was set. NULL when the tail is absent.",
            "at",
            unit="UTC",
        ),
        text_column(
            "reason_printed",
            "Reason",
            "The reason as printed, tail included.",
            optional=True,
            paired_with="reason",
        ),
        text_column(
            "reservation",
            "ReservationName",
            "The reservation the node is in, when it is in one.",
            optional=True,
        ),
        text_column(
            "comment",
            "Comment",
            "The admin's free-text comment: the rest of its line.",
            null_means="not set or not in this file",
            optional=True,
        ),
        text_column(
            "extra",
            "Extra",
            "The admin's free-text extra field: the rest of its line.",
            null_means="not set or not in this file",
            optional=True,
        ),
        # Times
        time_column("boot_at", "BootTime", "When the node booted.", null_means="not set"),
        time_column(
            "slurmd_start_at", "SlurmdStartTime", "When slurmd started.", null_means="not set"
        ),
        time_column(
            "last_busy_at",
            "LastBusyTime",
            "When the node last ran a job. Unknown while slurmd has not reported.",
            null_means="not set or unknown",
        ),
        time_column(
            "resume_after_at",
            "ResumeAfterTime",
            "When a down node is set to resume, if a time was given.",
            null_means="not set",
        ),
        Column(
            "suspend_time_s",
            "BIGINT",
            "The node's power-save idle time, in seconds as slurm.conf documents it.",
            source="SuspendTime",
            source_kind="text_key",
            parse=integer,
            profile=LIMIT,
            unit="seconds",
            null_means="unlimited",
            unlimited_column="suspend_time_unlimited",
        ),
        unlimited_column("suspend_time_s", "True when SuspendTime printed INFINITE."),
        # Lists kept as printed, each paired with a child table
        Column(
            "partition",
            "VARCHAR",
            "The one partition when exactly one is listed. NULL when several are.",
            source="Partitions",
            source_kind="text_key",
            parse=text,
            profile=NAME,
            derive=single_partition,
            null_means="not applicable",
        ),
        text_column(
            "partition_printed",
            "Partitions",
            "The partition list as printed; one row per name in the partition child.",
            profile=NAME,
            null_means="not in this file",
            paired_with="core.scontrol_node_partition",
        ),
        text_column(
            "available_features_printed",
            "AvailableFeatures",
            "The available features as printed; one row per name in the feature child, kind "
            "available.",
            paired_with="core.scontrol_node_feature",
        ),
        text_column(
            "active_features_printed",
            "ActiveFeatures",
            "The active features as printed; one row per name in the feature child, kind active.",
            paired_with="core.scontrol_node_feature",
        ),
        text_column(
            "cfg_tres_printed",
            "CfgTRES",
            "The configured TRES as printed; items in the TRES child, kind cfg.",
            paired_with="core.scontrol_node_tres",
        ),
        text_column(
            "alloc_tres_printed",
            "AllocTRES",
            "The allocated TRES as printed; items in the TRES child, kind alloc. Empty on an "
            "idle node.",
            paired_with="core.scontrol_node_tres",
        ),
        text_column(
            "gres_printed",
            "Gres",
            "The configured GRES as printed, for example gpu:4(S:0-1); items in the GRES child, "
            "kind cfg.",
            paired_with="core.scontrol_node_gres",
        ),
        text_column(
            "gres_used_printed",
            "GresUsed",
            "The GRES in use, as printed with scontrol -d; items in the GRES child, kind used.",
            null_means="not set or not in this file",
            optional=True,
            paired_with="core.scontrol_node_gres",
        ),
        text_column(
            "gres_drain_printed",
            "GresDrain",
            "The drained GRES as printed; items in the GRES child, kind drain.",
            null_means="not set or not in this file",
            optional=True,
            paired_with="core.scontrol_node_gres",
        ),
    ),
)

NODE_PARTITION = partition_list_table(NODE, "Partitions", profile=NAME)
# Features have no ALL word and no negation. TEXT, not NAME: one example node prints (null).
NODE_FEATURE = name_list_table(
    NODE,
    "feature",
    {"available": "AvailableFeatures", "active": "ActiveFeatures"},
    profile=TEXT,
    all_word=None,
)
NODE_TRES = tres_table(
    NODE,
    {
        "cfg": ListSource("CfgTRES", tres_list, {"profile": TEXT}),
        "alloc": ListSource("AllocTRES", tres_list, {"profile": TEXT}),
    },
)
# Gres is a request spec, gpu:4(S:0-1), not a type=value list. The socket or index part stays
# in printed only. GresUsed and GresDrain are printed only with scontrol -d or when set.
NODE_GRES = tres_table(
    NODE,
    {
        "cfg": ListSource("Gres", tres_spec, {"profile": TEXT}),
        "used": ListSource("GresUsed", tres_spec, {"profile": TEXT}),
        "drain": ListSource("GresDrain", tres_spec, {"profile": TEXT}),
    },
    suffix="_gres",
)

TABLES = (NODE, NODE_PARTITION, NODE_FEATURE, NODE_TRES, NODE_GRES)


def rows(context: FileContext, objects: list[TextObject]) -> Iterator[TableRow]:
    """Turn the file's node objects into ``core`` rows.

    Args:
        context: the file: ids, cluster, body, and where issues go.
        objects: the text reader's objects.

    Yields:
        ``(table name, row)`` pairs for the five tables.
    """
    if not objects and context.header.exit_status == 0:
        # A cluster always has nodes, so an empty body with exit 0 is a broken capture.
        context.issues.append(Issue("empty_collection", "no node objects"))
    mappings = ((obj.object_no, {pair.key: pair.value for pair in obj.pairs}) for obj in objects)
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME, format="text", free_text_keys=FREE_TEXT_KEYS, tables=TABLES, rows=rows
)
