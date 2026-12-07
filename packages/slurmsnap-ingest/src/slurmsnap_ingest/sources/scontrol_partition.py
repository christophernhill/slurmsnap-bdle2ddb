"""The `scontrol-partition` source: one text object per partition.

The design is plans/tables/core.scontrol_partition.md. The ``Table`` declarations below are the
one home of the table's columns (D-017); the design file points here. One parent,
``scontrol_partition``, and three children: its nodes, its TRES and billing weights, and its
access lists.

Three notes that are easy to miss:

- Slurm prints one of each pair ``DefMemPerNode``/``DefMemPerCPU`` and
  ``MaxMemPerNode``/``MaxMemPerCPU``, never both, so all four columns are optional. The bare
  numbers are MiB, as slurm.conf documents them.
- ``Nodes`` and ``TRES`` print ``(null)`` on a partition with no nodes (seen on the Docker test
  cluster, 2026-11-19). Both children use the ``TEXT`` profile, so ``(null)`` gives no rows.
- An access list that prints ``ALL`` gives no child rows and sets the parent's ``is_<kind>_all``
  column (``plans/tables/shapes/name_list_table.md``). Slurm prints ``AllowAccounts`` or
  ``DenyAccounts``, and ``AllowQos`` or ``DenyQos``, never both of a pair, so those four lists
  are optional.
"""

from __future__ import annotations

from collections.abc import Iterator

from slurmsnap_common.values import (
    DURATION,
    LIMIT,
    NAME,
    NUMBER,
    SIZE,
    TEXT,
    ValueProfile,
    boolean,
    duration_s,
    integer,
    minutes_s,
    name_list,
    size_bytes,
    text,
    tres_list,
    word_list,
)
from slurmsnap_ingest.bodies.text import TextObject
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    Table,
    name_list_table,
    node_list_table,
    provenance_columns,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

#: Partition objects have no free-text keys (plans/evidence/field-profiles.md).
FREE_TEXT_KEYS: frozenset[str] = frozenset()

SOURCE_NAME = "scontrol-partition"

#: Partition booleans print upper-case words.
YES_NO = {"true_words": frozenset({"YES"}), "false_words": frozenset({"NO"})}

#: Bare memory numbers in partition text are MiB, as slurm.conf documents them.
BARE_MIB = {"bare": "MiB"}

#: The access lists: ``kind`` → key. The ``is_<kind>_all`` columns and the access child both
#: come from this map, so the kinds are written once.
ACCESS_LISTS: dict[str | None, str] = {
    "allow_account": "AllowAccounts",
    "allow_group": "AllowGroups",
    "allow_qos": "AllowQos",
    "deny_account": "DenyAccounts",
    "deny_qos": "DenyQos",
    "alloc_node": "AllocNodes",
}

#: Slurm prints AllowAccounts or DenyAccounts, and AllowQos or DenyQos, never both of a pair
#: (upstream C04 §4). So the absence of any one of the four is not a ``missing_field``.
OPTIONAL_ACCESS_LISTS = frozenset({"allow_account", "allow_qos", "deny_account", "deny_qos"})


def text_column(
    name: str,
    source: str,
    description: str,
    *,
    profile: ValueProfile = TEXT,
    null_means: str = "not set",
    optional: bool = False,
    paired_with: str | None = None,
    enum_values: tuple[str, ...] | None = None,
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
        enum_values: the fixed set of words, when there is one.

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
        enum_values=enum_values,
    )


def boolean_column(name: str, source: str, description: str) -> Column:
    """Declare a YES/NO flag read from one key.

    Args:
        name: the column name, a question such as ``is_default``.
        source: the text key.
        description: what YES means.

    Returns:
        A ``BOOLEAN`` column. Another word than YES or NO is an ``unparsed_value``.
    """
    return Column(
        name,
        "BOOLEAN",
        description,
        source=source,
        source_kind="text_key",
        parse=boolean,
        parse_options=YES_NO,
        null_means="not in this file",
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


def limit_columns(name: str, source: str, description: str) -> tuple[Column, Column]:
    """Declare a count that Slurm can print as UNLIMITED, with its ``_unlimited`` partner.

    Args:
        name: the column name.
        source: the text key.
        description: what is limited.

    Returns:
        The ``BIGINT`` column and its ``BOOLEAN`` partner.
    """
    return (
        Column(
            name,
            "BIGINT",
            description,
            source=source,
            source_kind="text_key",
            parse=integer,
            profile=LIMIT,
            unit="count",
            null_means="unlimited",
            unlimited_column=f"{name}_unlimited",
        ),
        unlimited_column(name, f"True when {source} printed UNLIMITED."),
    )


def memory_limit_columns(name: str, source: str, description: str) -> tuple[Column, Column]:
    """Declare a memory limit or default in bare MiB, with its ``_unlimited`` partner.

    Slurm prints one of each per-node and per-CPU pair, so the column is optional.

    Args:
        name: the column name, ending in ``_bytes``.
        source: the text key.
        description: what the amount is.

    Returns:
        The ``BIGINT`` column in bytes and its ``BOOLEAN`` partner.
    """
    stem = name.removesuffix("_bytes")
    return (
        Column(
            name,
            "BIGINT",
            description,
            source=source,
            source_kind="text_key",
            parse=size_bytes,
            profile=SIZE,
            parse_options=BARE_MIB,
            unit="bytes",
            null_means="not set or unlimited or not in this file",
            unlimited_column=f"{stem}_unlimited",
            optional=True,
        ),
        unlimited_column(name, f"True when {source} printed UNLIMITED."),
    )


def access_columns(kind: str) -> tuple[Column, Column]:
    """Declare the printed form and the ALL flag of one access list.

    Args:
        kind: the list's ``kind`` in ``ACCESS_LISTS``.

    Returns:
        The ``<list>_printed`` column and the ``is_<kind>_all`` column.
    """
    source = ACCESS_LISTS[kind]
    optional = kind in OPTIONAL_ACCESS_LISTS
    null_means = "not set or not in this file" if optional else "not set"
    printed_name = {
        "allow_account": "allow_accounts_printed",
        "allow_group": "allow_groups_printed",
        "allow_qos": "allow_qos_printed",
        "deny_account": "deny_accounts_printed",
        "deny_qos": "deny_qos_printed",
        "alloc_node": "alloc_nodes_printed",
    }[kind]
    return (
        text_column(
            printed_name,
            source,
            f"{source} as printed. ALL, or one row per name in the access child, kind {kind}.",
            null_means=null_means,
            optional=optional,
            paired_with="core.scontrol_partition_access",
        ),
        Column(
            f"is_{kind}_all",
            "BOOLEAN",
            f"True when {source} printed ALL, false when it listed names.",
            source=source,
            source_kind="text_key",
            parse=name_list,
            profile=NAME,
            take="is_all",
            null_means=null_means,
            optional=optional,
        ),
    )


PARTITION = Table(
    name="core.scontrol_partition",
    source=SOURCE_NAME,
    grain="one per partition",
    key=("partition",),
    position_column="object_no",
    description=(
        "One row per partition the controller knew at capture time: its limits, defaults, "
        "priority settings, state, and which nodes, accounts, groups and QOS it admits."
    ),
    columns=provenance_columns("object_no")
    + (
        # Identity and state
        Column(
            "partition",
            "VARCHAR",
            "The partition's name; the key. Names are case-sensitive.",
            source="PartitionName",
            source_kind="text_key",
            parse=text,
            profile=NAME,
            nullable=False,
        ),
        text_column(
            "state",
            "State",
            "UP, DOWN, DRAIN or INACTIVE, one word.",
            profile=NAME,
            null_means="not in this file",
            enum_values=("UP", "DOWN", "DRAIN", "INACTIVE"),
        ),
        boolean_column("is_default", "Default", "This is the cluster's default partition."),
        boolean_column("is_hidden", "Hidden", "The partition is hidden from ordinary users."),
        text_column(
            "alternate",
            "Alternate",
            "The partition jobs move to when this one is down.",
            null_means="not set or not in this file",
            optional=True,
        ),
        text_column("qos", "QoS", "The partition QOS. N/A means none."),
        # Access
        *access_columns("allow_account"),
        *access_columns("allow_group"),
        *access_columns("allow_qos"),
        *access_columns("deny_account"),
        *access_columns("deny_qos"),
        *access_columns("alloc_node"),
        boolean_column("is_root_only", "RootOnly", "Only root may submit to the partition."),
        boolean_column(
            "is_root_jobs_disabled", "DisableRootJobs", "Root may not run jobs in the partition."
        ),
        boolean_column(
            "is_reservation_required", "ReqResv", "Jobs must name a reservation to run here."
        ),
        # Limits and defaults
        Column(
            "max_time_s",
            "BIGINT",
            "The longest time limit a job may ask for.",
            source="MaxTime",
            source_kind="text_key",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="unlimited",
            unlimited_column="max_time_unlimited",
        ),
        unlimited_column("max_time_s", "True when MaxTime printed UNLIMITED."),
        Column(
            "default_time_s",
            "BIGINT",
            "The time limit of a job that asks for none. NONE means MaxTime applies.",
            source="DefaultTime",
            source_kind="text_key",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="not set or unlimited",
            unlimited_column="default_time_unlimited",
        ),
        unlimited_column("default_time_s", "True when DefaultTime printed UNLIMITED."),
        Column(
            "over_time_limit_s",
            "BIGINT",
            "How long a job may run past its limit. Printed in minutes, as slurm.conf "
            "documents it; NONE when unset.",
            source="OverTimeLimit",
            source_kind="text_key",
            parse=minutes_s,
            profile=DURATION,
            unit="seconds",
            null_means="not set or unlimited",
            unlimited_column="over_time_limit_unlimited",
        ),
        unlimited_column("over_time_limit_s", "True when OverTimeLimit printed UNLIMITED."),
        Column(
            "grace_time_s",
            "BIGINT",
            "The preemption grace time, in seconds as slurm.conf documents it.",
            source="GraceTime",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            unit="seconds",
            null_means="not in this file",
        ),
        count_column("min_nodes", "MinNodes", "The fewest nodes a job may ask for."),
        *limit_columns("max_nodes", "MaxNodes", "The most nodes a job may ask for."),
        *limit_columns(
            "max_cpus_per_node", "MaxCPUsPerNode", "The most CPUs a job may take on one node."
        ),
        *limit_columns(
            "max_cpus_per_socket",
            "MaxCPUsPerSocket",
            "The most CPUs a job may take on one socket.",
        ),
        *memory_limit_columns(
            "def_mem_per_node_bytes",
            "DefMemPerNode",
            "The default memory per node. Printed unless DefMemPerCPU is.",
        ),
        *memory_limit_columns(
            "def_mem_per_cpu_bytes",
            "DefMemPerCPU",
            "The default memory per CPU. Printed unless DefMemPerNode is.",
        ),
        *memory_limit_columns(
            "max_mem_per_node_bytes",
            "MaxMemPerNode",
            "The most memory per node. Printed unless MaxMemPerCPU is.",
        ),
        *memory_limit_columns(
            "max_mem_per_cpu_bytes",
            "MaxMemPerCPU",
            "The most memory per CPU. Printed unless MaxMemPerNode is.",
        ),
        text_column(
            "job_defaults_printed",
            "JobDefaults",
            "key=value pairs such as DefCpuPerGPU=..., kept whole (design §12).",
        ),
        # Scheduling
        Column(
            "priority_job_factor",
            "BIGINT",
            "The partition factor. sprio scales it by the maximum over partitions and "
            "PriorityWeightPartition.",
            source="PriorityJobFactor",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "priority_tier",
            "BIGINT",
            "The priority tier. Slurm schedules a higher tier before a lower one.",
            source="PriorityTier",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "preempt_mode",
            "VARCHAR[]",
            "Slurm's preemption mode words, usually one: OFF, REQUEUE, SUSPEND, GANG, ...",
            source="PreemptMode",
            source_kind="text_key",
            parse=word_list,
            profile=NAME,
            null_means="not in this file",
        ),
        text_column(
            "oversubscribe",
            "OverSubscribe",
            "The oversubscribe setting as printed: NO, YES:4, FORCE:2, EXCLUSIVE.",
            profile=NAME,
            null_means="not in this file",
        ),
        boolean_column("is_exclusive", "Exclusive", "Jobs get whole nodes."),
        boolean_column(
            "is_least_loaded_nodes", "LLN", "Slurm allocates the least loaded nodes first."
        ),
        Column(
            "select_type_parameters",
            "VARCHAR[]",
            "The partition's override of SelectTypeParameters, such as CR_CORE_MEMORY. NONE "
            "means no override.",
            source="SelectTypeParameters",
            source_kind="text_key",
            parse=word_list,
            profile=TEXT,
            null_means="not set",
        ),
        # Size
        count_column("node_count", "TotalNodes", "The number of nodes in the partition."),
        count_column("cpu_count", "TotalCPUs", "The number of CPUs in the partition."),
        text_column(
            "nodes_printed",
            "Nodes",
            "The hostlist as printed; expanded in the node child. (null) on a partition with "
            "no nodes.",
            paired_with="core.scontrol_partition_node",
        ),
        text_column(
            "node_sets_printed",
            "NodeSets",
            "The nodeset names the partition is defined from, kept whole.",
            optional=True,
        ),
        text_column(
            "tres_printed",
            "TRES",
            "The partition's TRES as printed; items in the TRES child, kind tres. (null) on a "
            "partition with no nodes.",
            paired_with="core.scontrol_partition_tres",
        ),
        text_column(
            "tres_billing_weights_printed",
            "TRESBillingWeights",
            "The billing weights as printed, for example CPU=1.0,Mem=0.25G; items in the TRES "
            "child, kind billing_weight.",
            null_means="not set or not in this file",
            optional=True,
            paired_with="core.scontrol_partition_tres",
        ),
    ),
)

PARTITION_NODE = node_list_table(PARTITION, {None: "Nodes"})
PARTITION_TRES = tres_table(
    PARTITION,
    {
        "tres": ListSource("TRES", tres_list, {"profile": TEXT}),
        "billing_weight": ListSource(
            "TRESBillingWeights", tres_list, {"profile": TEXT, "context": "billing_weight"}
        ),
    },
)
# Partition lists print ALL for everyone and have no negation.
PARTITION_ACCESS = name_list_table(PARTITION, "name", ACCESS_LISTS, profile=NAME)

TABLES = (PARTITION, PARTITION_NODE, PARTITION_TRES, PARTITION_ACCESS)


def rows(context: FileContext, objects: list[TextObject]) -> Iterator[TableRow]:
    """Turn the file's partition objects into ``core`` rows.

    Args:
        context: the file: ids, cluster, body, and where issues go.
        objects: the text reader's objects.

    Yields:
        ``(table name, row)`` pairs for the four tables.
    """
    if not objects and context.header.exit_status == 0:
        # A cluster always has a partition, so an empty body with exit 0 is a broken capture.
        context.issues.append(Issue("empty_collection", "no partition objects"))
    mappings = ((obj.object_no, {pair.key: pair.value for pair in obj.pairs}) for obj in objects)
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME, format="text", free_text_keys=FREE_TEXT_KEYS, tables=TABLES, rows=rows
)
