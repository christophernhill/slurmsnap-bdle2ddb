"""The `sshare` source: one record per row of the fair-share tree.

The design is plans/tables/core.sshare_share.md. The ``Table`` declarations below are the one
home of the table's columns (D-017); the design file points here. One parent, ``sshare_share``,
and one TRES child for the three TRES-minutes strings.

Three notes that are easy to miss:

- The tree is the indentation: ``Account`` carries one leading space per level. ``depth``
  counts them and ``account`` is the name without them. The key is ``record_no``, the record's
  position, because the position is the tree order (D-026).
- ``parent_account`` is derived from the row order: the nearest earlier account row one level
  up. A user leaf has NULL, because its parent is its own ``account``. ``parent_accounts``
  does this over the yielded rows, after the row builder.
- ``LevelFS`` prints ``inf`` for a level with no usage. It is the one column with that
  unlimited word.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from slurmsnap_common.values import NAME, NUMBER, TEXT, ValueProfile, integer, real, text, tres_list
from slurmsnap_ingest.bodies.records import RecordsBody
from slurmsnap_ingest.columns import (
    Column,
    ListSource,
    RawOnly,
    Table,
    provenance_columns,
    tres_table,
    unlimited_column,
)
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import rows_from_mappings
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "sshare"

#: ``LevelFS`` is shares divided by usage at one level of the tree. Slurm prints it with ``%.6f``,
#: which gives ``inf`` when the usage is zero (design §12).
LEVEL_FS = NUMBER.with_unlimited("inf")


def stripped_name(value: str, profile: ValueProfile) -> str | None:
    """Read the account name without the indentation that shows its depth.

    Args:
        value: the ``Account`` field as printed, for example ``"  acct_a"``.
        profile: which words mean NULL (``NAME``).

    Returns:
        The name, or None for the empty string.

    Examples:
        ``stripped_name("  acct_a", NAME)`` → ``acct_a``
        ``stripped_name("root", NAME)`` → ``root``
    """
    return text(value.lstrip(" "), profile)


def depth_of(value: str, profile: ValueProfile) -> int | None:
    """Read the depth of a tree row: the number of leading spaces of ``Account``.

    Args:
        value: the ``Account`` field as printed.
        profile: which words mean NULL (``NAME``): an empty field has no depth.

    Returns:
        The depth, 0 for the root. None for the empty string.

    Examples:
        ``depth_of("root", NAME)`` → 0
        ``depth_of("  acct_a", NAME)`` → 2
    """
    if profile.is_null(value):
        return None
    return len(value) - len(value.lstrip(" "))


def cluster_matches_file(values: Mapping[str, Any], row: dict[str, Any]) -> bool:
    """Check the raw-only ``Cluster``: it repeats the file's ``# cluster:`` line.

    Args:
        values: the record's printed values.
        row: the parsed row, with ``cluster`` from the file.

    Returns:
        True when the field equals the file's cluster.
    """
    return values.get("Cluster") == row["cluster"]


def real_column(
    name: str,
    source: str,
    description: str,
    *,
    null_means: str = "not set",
    profile: ValueProfile = NUMBER,
    unlimited: str | None = None,
) -> Column:
    """Declare a ``DOUBLE`` column read from a decimal field.

    Args:
        name: the column name.
        source: the field name.
        description: what the fraction is.
        null_means: the NULL phrase.
        profile: which words mean NULL or unlimited.
        unlimited: the paired ``_unlimited`` column, when the field can print ``inf``.

    Returns:
        The column, in ``fraction``.
    """
    return Column(
        name,
        "DOUBLE",
        description,
        source=source,
        parse=real,
        profile=profile,
        unit="fraction",
        null_means=null_means,
        unlimited_column=unlimited,
    )


SHARE = Table(
    name="core.sshare_share",
    source=SOURCE_NAME,
    grain="one per tree row",
    key=("record_no",),
    position_column="record_no",
    description=(
        "One row per row of sshare's fair-share tree: an account at some depth, or a user "
        "association under an account, with its shares, its decayed usage and the fair-share "
        "factor derived from them. The key is the record's position, which is the tree order."
    ),
    columns=provenance_columns("record_no")
    + (
        Column(
            "assoc_id",
            "BIGINT",
            "The association id; unique in a file and the join to sacctmgr_assoc.assoc_id.",
            source="ID",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        Column(
            "account",
            "VARCHAR",
            "The account name, without the indentation that shows its depth.",
            source="Account",
            parse=stripped_name,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "depth",
            "BIGINT",
            "The row's depth in the tree: the number of leading spaces of Account. 0 is root.",
            source="Account",
            parse=depth_of,
            profile=NAME,
            null_means="not in this file",
        ),
        Column(
            "user_name",
            "VARCHAR",
            "The user of a user leaf. NULL on an account row.",
            source="User",
            parse=text,
            profile=NAME,
            null_means="not applicable",
        ),
        Column(
            "parent_account",
            "VARCHAR",
            "On an account row below the root: the account of the nearest earlier account row "
            "one level up. NULL on the root and on user leaves, whose parent is their account.",
            source_kind="derived",
            null_means="not applicable",
        ),
        Column(
            "partition",
            "VARCHAR",
            "The partition of a partition-specific association.",
            source="Partition",
            parse=text,
            profile=NAME,
            null_means="not set",
        ),
        Column(
            "shares_raw",
            "BIGINT",
            "The configured shares; as sacctmgr_assoc.shares_raw. Empty on the root.",
            source="RawShares",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not set",
        ),
        real_column(
            "shares_normalized",
            "NormShares",
            "The share of the parent's shares.",
            null_means="not in this file",
        ),
        Column(
            "usage_raw",
            "BIGINT",
            "Decayed accumulated usage, in the units Slurm keeps (billing TRES times seconds). "
            "Not a duration.",
            source="RawUsage",
            parse=integer,
            profile=NUMBER,
            null_means="not in this file",
        ),
        real_column("usage_normalized", "NormUsage", "The share of the cluster's usage."),
        real_column(
            "usage_effective",
            "EffectvUsage",
            "The usage charged at this level of the tree.",
            null_means="not in this file",
        ),
        real_column(
            "fair_share",
            "FairShare",
            "The fair-share factor sprio shows as %f. NULL on account rows under Fair Tree.",
            null_means="not applicable",
        ),
        real_column(
            "level_fair_share",
            "LevelFS",
            "Fair Tree's shares divided by usage at this level. inf when the usage is zero.",
            null_means="not set or unlimited",
            profile=LEVEL_FS,
            unlimited="level_fair_share_unlimited",
        ),
        unlimited_column("level_fair_share", "True when LevelFS printed inf: no usage."),
        Column(
            "grp_tres_mins_printed",
            "VARCHAR",
            "GrpTRESMins as printed; items in the TRES child, kind grp_tres_mins.",
            source="GrpTRESMins",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.sshare_share_tres",
        ),
        Column(
            "grp_tres_raw_printed",
            "VARCHAR",
            "GrpTRESRaw as printed; items in the TRES child, kind grp_tres_raw.",
            source="GrpTRESRaw",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.sshare_share_tres",
        ),
        Column(
            "tres_run_mins_printed",
            "VARCHAR",
            "TRESRunMins as printed; items in the TRES child, kind tres_run_mins.",
            source="TRESRunMins",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.sshare_share_tres",
        ),
    ),
    raw_only=(
        RawOnly(
            "Cluster",
            "provenance",
            "The cluster name, which the file's # cluster: line already gives.",
            check=cluster_matches_file,
        ),
    ),
)

# Every list is TRES-minutes, mem included (MiB-minutes, D-010). GrpTRESRaw's unit is to verify
# (design §12).
SHARE_TRES = tres_table(
    SHARE,
    {
        kind: ListSource(source, tres_list, {"profile": TEXT, "context": "minutes"})
        for kind, source in (
            ("grp_tres_mins", "GrpTRESMins"),
            ("grp_tres_raw", "GrpTRESRaw"),
            ("tres_run_mins", "TRESRunMins"),
        )
    },
)

TABLES = (SHARE, SHARE_TRES)


def parent_accounts(rows: Iterator[TableRow], context: FileContext) -> Iterator[TableRow]:
    """Fill ``parent_account`` from the row order, and check that the tree has no gaps.

    An account row's parent is the nearest earlier account row with ``depth`` one less. A
    stack of the account names by depth gives it. A user leaf gets NULL. A row whose depth
    grows by more than one, or an account row with no parent row, gets NULL and a ``tree_gap``
    issue.

    Args:
        rows: the builder's rows, parents before children, in record order.
        context: where ``tree_gap`` issues go.

    Yields:
        The same rows, with ``parent_account`` set on the parent rows.
    """
    stack: list[str] = []
    previous_depth = -1
    for table_name, row in rows:
        if table_name != SHARE.name:
            yield table_name, row
            continue
        depth, account, user = row["depth"], row["account"], row["user_name"]
        if depth is None or account is None:
            yield table_name, row
            continue
        if depth > previous_depth + 1:
            context.issues.append(
                Issue(
                    "tree_gap",
                    f"depth grows from {previous_depth} to {depth} at record {row['record_no']}",
                    position=row["record_no"],
                )
            )
        if user is None:
            if depth > 0:
                parent = stack[depth - 1] if len(stack) >= depth else None
                if parent is None:
                    context.issues.append(
                        Issue(
                            "tree_gap",
                            f"account {account!r} at depth {depth} has no account row one level up",
                            position=row["record_no"],
                        )
                    )
                row["parent_account"] = parent
            del stack[depth:]
            stack.append(account)
        previous_depth = depth
        yield table_name, row


def assoc_ids_unique(rows: Iterator[TableRow], context: FileContext) -> Iterator[TableRow]:
    """Report an ``assoc_id`` that repeats in one file. The rows stay: their key is the position.

    Args:
        rows: the builder's rows.
        context: where ``key_conflict`` issues go.

    Yields:
        The same rows.
    """
    seen: set[int] = set()
    for table_name, row in rows:
        if table_name == SHARE.name and row["assoc_id"] is not None:
            if row["assoc_id"] in seen:
                context.issues.append(
                    Issue(
                        "key_conflict",
                        f"assoc_id {row['assoc_id']} repeats at record {row['record_no']}",
                        position=row["record_no"],
                        action="kept: the key is record_no",
                    )
                )
            seen.add(row["assoc_id"])
        yield table_name, row


def rows(context: FileContext, body: RecordsBody) -> Iterator[TableRow]:
    """Turn the file's records into ``core`` rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        body: the records reader's output: the header row and the records.

    Yields:
        ``(table name, row)`` pairs for the two tables, in record order.
    """
    mappings = (
        (record.record_no, dict(zip(body.header, record.fields, strict=True)))
        for record in body.records
    )
    built = rows_from_mappings(TABLES, mappings, context)
    yield from assoc_ids_unique(parent_accounts(built, context), context)


SOURCE = Source(name=SOURCE_NAME, format="records", tables=TABLES, rows=rows)
