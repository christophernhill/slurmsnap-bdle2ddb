"""The `sacctmgr-assoc` source: one JSON item per association of this cluster.

The design is plans/tables/core.sacctmgr_assoc.md. The ``Table`` declarations below are the
one home of the tables' columns (D-017); the design file points here. One parent,
``sacctmgr_assoc``, and two children: the allowed QOS, and the TRES limits in the limit form of
the TRES shape, with their names from ``sources/sacctmgr_limits.py``.

Two notes that are easy to miss:

- The scalar limits are wrapped numbers. ``infinite: true`` gives NULL and a true
  ``_unlimited`` partner (D-007). For ``priority`` and ``min_priority_threshold`` Slurm's
  INFINITE means "none set", which the catalog description says (design §12).
- The query upstream runs is scoped to the file's cluster, so an empty ``associations`` list is
  an upstream failure, not an empty tree.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import DURATION, NAME, TEXT, minutes_s
from slurmsnap_ingest.bodies.jsondoc import JsonDoc
from slurmsnap_ingest.columns import (
    Column,
    RawOnly,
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
from slurmsnap_ingest.sources.sacctmgr_limits import ASSOC_LIMIT_PATHS, limit_lists
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "sacctmgr-assoc"

#: The data_parser versions these declarations were checked on (design §11).
TESTED_DATA_PARSERS = frozenset({"data_parser/v0.0.45"})


def limit_columns(
    name: str, path: str, description: str, *, minutes: bool = False
) -> tuple[Column, Column]:
    """Declare a scalar limit read from a wrapper, with its ``_unlimited`` partner (D-009).

    Args:
        name: the column name, ending in ``_s`` for a wall-clock limit.
        path: the JSON path of the wrapper.
        description: what is limited, with Slurm's name for the limit.
        minutes: the JSON number is minutes (a wall-clock limit); the column is seconds.

    Returns:
        The ``BIGINT`` column and its ``BOOLEAN`` partner.
    """
    stem = name.removesuffix("_s")
    return (
        json_wrapper_column(
            name,
            path,
            description,
            unit="seconds" if minutes else "count",
            null_means="not set or unlimited",
            unlimited_column=f"{stem}_unlimited",
            then=minutes_s if minutes else None,
            then_profile=DURATION if minutes else None,
        ),
        unlimited_column(name, f"True when {path} is infinite: no limit."),
    )


def cluster_matches_file(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check the raw-only ``cluster``: the query is scoped to the file's cluster.

    Args:
        values: the item's flattened values.
        row: the parsed row, with ``cluster`` from the file.

    Returns:
        True when the item's cluster equals the file's.
    """
    return values.get("cluster") == row["cluster"]


ASSOC = Table(
    name="core.sacctmgr_assoc",
    source=SOURCE_NAME,
    grain="one per association",
    key=("assoc_id",),
    position_column="item_no",
    description=(
        "One row per association of this cluster's accounting tree: an account under its "
        "parent, or a user under an account, optionally for one partition, with its shares, "
        "priority, default QOS and scalar limits (D-009)."
    ),
    columns=provenance_columns("item_no")
    + (
        json_scalar_column(
            "assoc_id", "BIGINT", "id", "The association id; the key.", nullable=False
        ),
        json_text_column(
            "account", "account", "The account.", profile=NAME, null_means="not in this file"
        ),
        json_text_column(
            "user_name",
            "user",
            "The user of a user association. NULL on an account association.",
            profile=NAME,
            null_means="not applicable",
        ),
        json_text_column(
            "partition",
            "partition",
            "The partition of a partition-specific association.",
            profile=NAME,
        ),
        json_text_column(
            "parent_account",
            "parent_account",
            "The parent of an account association below the root. NULL on the root and on "
            "user associations, whose parent is their account.",
            profile=NAME,
            null_means="not applicable",
        ),
        json_text_column(
            "lineage",
            "lineage",
            "The path from the root as Slurm prints it, kept whole.",
            profile=NAME,
            null_means="not in this file",
        ),
        json_scalar_column(
            "is_default",
            "BOOLEAN",
            "is_default",
            "The user's default association.",
            null_means="not in this file",
        ),
        json_scalar_column(
            "shares_raw",
            "BIGINT",
            "shares_raw",
            "The configured shares; as sshare_share.shares_raw.",
            unit="count",
            null_means="not in this file",
        ),
        json_wrapper_column(
            "priority",
            "priority",
            "The association's priority for PriorityWeightAssoc. Slurm prints infinite when "
            "none is set.",
            null_means="not set or unlimited",
            unlimited_column="priority_unlimited",
        ),
        unlimited_column("priority", "True when priority is infinite: none set."),
        json_text_column(
            "default_qos", "default.qos", "The default QOS. The allowed list is the QOS child."
        ),
        json_text_column("comment", "comment", "Free text.", profile=TEXT, multiline=True),
        json_scalar_column(
            "flags",
            "VARCHAR[]",
            "flags",
            "Slurm's association flag words. An empty list is [].",
            null_means="not in this file",
        ),
        *limit_columns("grp_jobs", "max.jobs.active", "GrpJobs: running jobs in the subtree."),
        *limit_columns("grp_jobs_accrue", "max.jobs.accruing", "GrpJobsAccrue: jobs accruing age."),
        *limit_columns(
            "grp_submit_jobs",
            "max.jobs.total",
            "GrpSubmitJobs per upstream C12: submitted jobs in the subtree. The example's "
            "counts look like a per-user limit (design §12).",
        ),
        *limit_columns(
            "grp_wall_s",
            "max.per.account.wall_clock",
            "GrpWall: the wall-clock budget of the subtree. The JSON is minutes.",
            minutes=True,
        ),
        *limit_columns("max_jobs", "max.jobs.per.count", "MaxJobs: running jobs per user."),
        *limit_columns(
            "max_jobs_accrue", "max.jobs.per.accruing", "MaxJobsAccrue: jobs accruing age per user."
        ),
        *limit_columns(
            "max_submit_jobs", "max.jobs.per.submitted", "MaxSubmitJobs: submitted jobs per user."
        ),
        *limit_columns(
            "max_wall_s",
            "max.jobs.per.wall_clock",
            "MaxWall: the longest time limit of one job. The JSON is minutes.",
            minutes=True,
        ),
        *limit_columns(
            "min_priority_threshold",
            "min.priority_threshold",
            "MinPrioThreshold. Slurm prints infinite when none is set.",
        ),
    ),
    raw_only=(
        RawOnly(
            "cluster",
            "provenance",
            "The cluster, which the file's # cluster: line already gives: the query is scoped "
            "to it.",
            check=cluster_matches_file,
        ),
        RawOnly(
            "accounting",
            "not meaningful",
            "Per-period usage records that sacctmgr returns only with a usage option upstream "
            "does not pass; an empty list in every example item. Usage comes from sshare.",
        ),
    ),
)

# The JSON list is explicit: no ALL word and no negation.
ASSOC_QOS = name_list_table(ASSOC, "qos", {None: "qos"}, profile=NAME, all_word=None)
ASSOC_TRES_LIMIT = tres_table(ASSOC, limit_lists(ASSOC_LIMIT_PATHS), limit_variant=True)

TABLES = (ASSOC, ASSOC_QOS, ASSOC_TRES_LIMIT)


def rows(context: FileContext, doc: JsonDoc) -> Iterator[TableRow]:
    """Turn the file's ``associations`` items into ``core`` rows.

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
        # the query is scoped to the file's cluster, so nothing matched it (upstream C12 §3)
        context.issues.append(
            Issue("empty_collection", "the associations collection is empty: no cluster matched")
        )
    mappings = ((item_no, flatten_json(item)) for item_no, item in enumerate(doc.items, 1))
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME,
    format="json",
    tables=TABLES,
    rows=rows,
    tested_data_parsers=TESTED_DATA_PARSERS,
)
