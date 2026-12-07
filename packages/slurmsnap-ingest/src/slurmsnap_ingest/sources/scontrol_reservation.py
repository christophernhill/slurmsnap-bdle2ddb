"""The `scontrol-reservation` source: one text object per reservation.

This is the first ``core`` source (milestone M3-zero). Its design is
plans/tables/core.scontrol_reservation.md. The declarations below are the one home of the
table's columns (D-017); the design file points here.
"""

from __future__ import annotations

from collections.abc import Iterator

from slurmsnap_common.values import (
    DURATION,
    NAME,
    NUMBER,
    TEXT,
    TIME,
    duration_s,
    epoch,
    integer,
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

#: The keys whose value is the rest of the line (AGENTS.md §4.4); the one home in the code.
FREE_TEXT_KEYS = frozenset({"Comment"})

#: The one-line body that means "no reservations" (upstream C08 §4). It is not an error.
EMPTY_BODY = "No reservations in the system"

SOURCE_NAME = "scontrol-reservation"

RESERVATION = Table(
    name="core.scontrol_reservation",
    source=SOURCE_NAME,
    grain="one per reservation",
    key=("reservation",),
    position_column="object_no",
    description=(
        "One row per reservation the controller knew at capture time: when it holds, which nodes "
        "and TRES it holds, who may use it, and whether it is active."
    ),
    columns=provenance_columns("object_no")
    + (
        Column(
            "reservation",
            "VARCHAR",
            "The reservation's name; the key.",
            source="ReservationName",
            source_kind="text_key",
            parse=text,
            profile=NAME,
            nullable=False,
        ),
        Column(
            "start_at",
            "TIMESTAMP",
            "When the reservation starts.",
            source="StartTime",
            source_kind="text_key",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not in this file",
        ),
        Column(
            "end_at",
            "TIMESTAMP",
            "When the reservation ends.",
            source="EndTime",
            source_kind="text_key",
            parse=epoch,
            profile=TIME,
            unit="UTC",
            null_means="not in this file",
        ),
        Column(
            "duration_s",
            "BIGINT",
            "The reservation's length.",
            source="Duration",
            source_kind="text_key",
            parse=duration_s,
            profile=DURATION,
            unit="seconds",
            null_means="unlimited",
            unlimited_column="duration_unlimited",
        ),
        unlimited_column("duration_s", "True when Duration printed UNLIMITED."),
        Column(
            "state",
            "VARCHAR",
            "ACTIVE or INACTIVE, as printed.",
            source="State",
            source_kind="text_key",
            parse=text,
            profile=NAME,
            null_means="not in this file",
            enum_values=("ACTIVE", "INACTIVE"),
        ),
        Column(
            "nodes_printed",
            "VARCHAR",
            "The hostlist as printed; expanded in the node child.",
            source="Nodes",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.scontrol_reservation_node",
        ),
        Column(
            "node_count",
            "BIGINT",
            "The number of nodes.",
            source="NodeCnt",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "core_count",
            "BIGINT",
            "The number of cores.",
            source="CoreCnt",
            source_kind="text_key",
            parse=integer,
            profile=NUMBER,
            unit="count",
            null_means="not in this file",
        ),
        Column(
            "tres_printed",
            "VARCHAR",
            "The TRES list as printed; items in the TRES child.",
            source="TRES",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.scontrol_reservation_tres",
        ),
        Column(
            "features",
            "VARCHAR",
            "A constraint expression, kept whole.",
            source="Features",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "partition",
            "VARCHAR",
            "The one partition the reservation is tied to.",
            source="PartitionName",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "allowed_partitions_printed",
            "VARCHAR",
            "Kept whole; its form is to verify.",
            source="AllowedPartitions",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "licenses_printed",
            "VARCHAR",
            "name:count,... kept whole.",
            source="Licenses",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "burst_buffer",
            "VARCHAR",
            "The burst buffer spec, as printed.",
            source="BurstBuffer",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "flags",
            "VARCHAR[]",
            "The flag words, in printed order.",
            source="Flags",
            source_kind="text_key",
            parse=word_list,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "max_start_delay_printed",
            "VARCHAR",
            "Kept as printed until its form is known.",
            source="MaxStartDelay",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "users_printed",
            "VARCHAR",
            "The user list as printed; names in the access child.",
            source="Users",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.scontrol_reservation_access",
        ),
        Column(
            "accounts_printed",
            "VARCHAR",
            "The account list as printed; names in the access child.",
            source="Accounts",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.scontrol_reservation_access",
        ),
        Column(
            "groups_printed",
            "VARCHAR",
            "The group list as printed; names in the access child.",
            source="Groups",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
            paired_with="core.scontrol_reservation_access",
        ),
        Column(
            "qos_printed",
            "VARCHAR",
            "Kept whole; probably a list, its form is to verify.",
            source="QOS",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set",
        ),
        Column(
            "comment",
            "VARCHAR",
            "The free-text comment.",
            source="Comment",
            source_kind="text_key",
            parse=text,
            profile=TEXT,
            null_means="not set or not in this file",
            optional=True,
        ),
    ),
)

RESERVATION_NODE = node_list_table(RESERVATION, {None: "Nodes"})
RESERVATION_TRES = tres_table(RESERVATION, {None: ListSource("TRES", tres_list)})
RESERVATION_ACCESS = name_list_table(
    RESERVATION,
    "name",
    {"user": "Users", "account": "Accounts", "group": "Groups"},
    profile=TEXT,
    all_word=None,  # reservation lists print (null) when unrestricted; there is no ALL word
    negation="-",
)

TABLES = (RESERVATION, RESERVATION_NODE, RESERVATION_TRES, RESERVATION_ACCESS)


def rows(context: FileContext, objects: list[TextObject]) -> Iterator[TableRow]:
    """Turn the file's reservation objects into ``core`` rows.

    Args:
        context: the file: ids, cluster, body, and where issues go.
        objects: the text reader's objects.

    Yields:
        ``(table name, row)`` pairs for the four tables.
    """
    if (
        not objects
        and context.body.strip() != EMPTY_BODY.encode()
        and context.header.exit_status == 0
    ):
        context.issues.append(
            Issue(
                "empty_collection",
                f"no reservation objects, and the body is not the {EMPTY_BODY!r} line",
            )
        )
    mappings = ((obj.object_no, {pair.key: pair.value for pair in obj.pairs}) for obj in objects)
    yield from rows_from_mappings(TABLES, mappings, context)


SOURCE = Source(
    name=SOURCE_NAME, format="text", free_text_keys=FREE_TEXT_KEYS, tables=TABLES, rows=rows
)
