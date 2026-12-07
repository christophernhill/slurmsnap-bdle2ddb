"""The `scontrol-config` source: the controller's configuration, one row per setting.

The design is plans/tables/core.scontrol_config.md. The ``Table`` declaration below is the one
home of the table's columns (D-017); the design file points here.

The table is in long form: (``section``, ``key``) → ``value_printed``. Every setting of the
body is a row, so there is no per-key map and no ``unmapped_field``. The ``as of`` line and
each status line are rows too, in the ``status`` section. The typed columns ``value_int``,
``value_s``, ``value_bool``, ``value_bytes`` and ``value_at`` are filled for the keys in
``TYPED_KEYS``, one dictionary, and NULL for every other key. Adding a key is a one-line change
there (implementation-plan.md §7.8).

The config body reader (``bodies/text.py``) gives the settings by section with their line
numbers. Nothing here goes through the row builder: the rows are built directly, because each
row comes from one line, not from one object with many keys.
"""

from __future__ import annotations

from collections.abc import Iterator

from slurmsnap_common.values import (
    NUMBER,
    SIZE,
    TIME,
    config_boolean,
    config_seconds,
    epoch,
    integer,
    size_bytes,
)
from slurmsnap_ingest.bodies.text import ConfigBody
from slurmsnap_ingest.columns import Column, Table, provenance_columns
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.build import build_row, parse_value
from slurmsnap_ingest.sources.source import FileContext, Source, TableRow

SOURCE_NAME = "scontrol-config"

#: The section of the ``as of`` row and the status rows.
STATUS_SECTION = "status"

#: The key of the ``Configuration data as of <epoch>`` row (D-012).
AS_OF_KEY = "as_of"

#: The words a config value prints for "unset" (upstream C10 §5). A typed key that prints one
#: has NULL typed columns; ``value_printed`` keeps the word.
CONFIG_NULL_WORDS = frozenset({"", "(null)", "none", "NONE", "N/A"})

#: The keys whose value is checked against the file's header (``provenance_mismatch``).
CLUSTER_NAME_KEY = "ClusterName"
SLURM_VERSION_KEY = "SLURM_VERSION"

#: Key → the typed column its value fills. The keys downstream reads often, by their printed
#: form (design §12). Each typed column has one parser, declared on the column below.
TYPED_KEYS: dict[str, str] = {
    "PriorityWeightAge": "value_int",
    "PriorityWeightAssoc": "value_int",
    "PriorityWeightFairShare": "value_int",
    "PriorityWeightJobSize": "value_int",
    "PriorityWeightPartition": "value_int",
    "PriorityWeightQOS": "value_int",
    "PriorityDecayHalfLife": "value_s",
    "PriorityMaxAge": "value_s",
    "MinJobAge": "value_s",
    "PriorityFavorSmall": "value_bool",
    "DefMemPerCPU": "value_bytes",
    "BOOT_TIME": "value_at",
    AS_OF_KEY: "value_at",
}

#: The typed columns, in the table's order.
TYPED_COLUMNS = (
    Column(
        "value_int",
        "BIGINT",
        "The value as an integer, for the TYPED_KEYS whose form is an integer (PriorityWeightAge).",
        source_kind="derived",
        parse=integer,
        profile=NUMBER,
        null_means="not set or not applicable",
    ),
    Column(
        "value_s",
        "BIGINT",
        "The value in seconds, for the TYPED_KEYS whose form is a duration: [D-]HH:MM:SS "
        "(PriorityMaxAge), N sec (MinJobAge) or N min.",
        source_kind="derived",
        parse=config_seconds,
        unit="seconds",
        null_means="not set or not applicable",
    ),
    Column(
        "value_bool",
        "BOOLEAN",
        "The value as a boolean, for the yes/no TYPED_KEYS (PriorityFavorSmall).",
        source_kind="derived",
        parse=config_boolean,
        null_means="not set or not applicable",
    ),
    Column(
        "value_bytes",
        "BIGINT",
        "The value in bytes, for the TYPED_KEYS printed as bare MiB (DefMemPerCPU).",
        source_kind="derived",
        parse=size_bytes,
        profile=SIZE,
        parse_options={"bare": "MiB"},
        unit="bytes",
        null_means="not set or not applicable",
    ),
    Column(
        "value_at",
        "TIMESTAMP",
        "The value as a time, for the TYPED_KEYS printed as epoch seconds: the as_of row and "
        "BOOT_TIME.",
        source_kind="derived",
        parse=epoch,
        profile=TIME,
        unit="UTC",
        null_means="not set or not applicable",
    ),
)

CONFIG = Table(
    name="core.scontrol_config",
    source=SOURCE_NAME,
    grain="one per setting or status line",
    key=("section", "key"),
    position_column="object_no",
    description=(
        "One row per setting of the controller's configuration, in long form: (section, key) "
        "and the printed value, plus typed columns for the keys downstream reads often. The "
        "as of line and the status lines are rows of the status section."
    ),
    columns=provenance_columns("object_no")
    + (
        Column(
            "line_no",
            "BIGINT",
            "The body line the row came from. It traces to raw.text_line and raw.text_kv.",
            source_kind="position",
            nullable=False,
        ),
        Column(
            "section",
            "VARCHAR",
            "main, a heading without its colon (Cgroup Support Configuration), or status; "
            "part of the key.",
            source_kind="derived",
            nullable=False,
        ),
        Column(
            "key",
            "VARCHAR",
            "The setting's key as printed, [0] suffixes included; part of the key. For a status "
            "row: as_of, or the line's first word (Slurmctld(primary)).",
            source_kind="derived",
            nullable=False,
        ),
        Column(
            "value_printed",
            "VARCHAR",
            "The value as printed, after the = and its padding; only the empty string is NULL, "
            "so (null), none and UNLIMITED stay as printed. For a status row, the rest of the "
            "line after the first word; for as_of, the epoch digits.",
            source_kind="derived",
            parse=None,
            null_means="not set",
        ),
        *TYPED_COLUMNS,
    ),
)

TABLES = (CONFIG,)


def config_row(
    context: FileContext, line_no: int, section: str, key: str, value: str
) -> dict[str, object]:
    """Build one row of the long form, with its typed column when ``TYPED_KEYS`` names one.

    Args:
        context: the file: ids, cluster, and where an ``unparsed_value`` issue goes.
        line_no: the body line.
        section: the row's section.
        key: the row's key.
        value: the value as printed.

    Returns:
        The row, every column present.
    """
    row = build_row(CONFIG, {}, 1, context)
    row.update(line_no=line_no, section=section, key=key, value_printed=value or None)
    typed_name = TYPED_KEYS.get(key)
    if typed_name is not None and value not in CONFIG_NULL_WORDS:
        column = CONFIG.column(typed_name)
        # the issue names the key, not the typed column, so that the reader finds the line
        typed = Column(
            key,
            column.type,
            column.description,
            source=key,
            parse=column.parse,
            profile=column.profile,
            parse_options=column.parse_options,
        )
        row[typed_name], _ = parse_value(typed, value, line_no, context)
    return row


def rows(context: FileContext, body: ConfigBody) -> Iterator[TableRow]:
    """Turn the file's config body into ``core`` rows.

    Args:
        context: the file: ids, cluster, header, and where issues go.
        body: the config reader's output: the as-of epoch, the settings and the status lines.

    Yields:
        ``(table name, row)`` pairs, in line order: the as of row, the settings, the status rows.
    """
    if not body.settings and context.header.exit_status == 0:
        context.issues.append(Issue("empty_collection", "no settings in the config body"))
    seen: set[tuple[str, str]] = set()
    rows_by_key: dict[tuple[str, str], dict[str, object]] = {}
    if body.as_of is not None:
        rows_by_key[(STATUS_SECTION, AS_OF_KEY)] = config_row(
            context, 1, STATUS_SECTION, AS_OF_KEY, str(body.as_of)
        )
    for section, line_no, key, value in body.settings:
        if (section, key) in seen:
            context.issues.append(
                Issue(
                    "duplicate_key",
                    f"{key!r} repeats in section {section!r} at line {line_no}",
                    field=key,
                    position=line_no,
                    action="the last value wins",
                )
            )
        seen.add((section, key))
        rows_by_key[(section, key)] = config_row(context, line_no, section, key, value)
    for line_no, line in body.status:
        key, _, rest = line.partition(" ")
        if (STATUS_SECTION, key) in rows_by_key:
            context.issues.append(
                Issue(
                    "duplicate_key",
                    f"status line {key!r} repeats at line {line_no}",
                    field=key,
                    position=line_no,
                    action="the last value wins",
                )
            )
        rows_by_key[(STATUS_SECTION, key)] = config_row(context, line_no, STATUS_SECTION, key, rest)
    check_provenance(context, rows_by_key)
    for row in rows_by_key.values():
        yield CONFIG.name, row


def check_provenance(
    context: FileContext, rows_by_key: dict[tuple[str, str], dict[str, object]]
) -> None:
    """Compare ClusterName and SLURM_VERSION with the file's header (``provenance_mismatch``).

    Args:
        context: the file, with its cluster and its header.
        rows_by_key: the built rows.
    """
    cluster_row = rows_by_key.get(("main", CLUSTER_NAME_KEY))
    if cluster_row is not None and context.cluster is not None:
        printed = cluster_row["value_printed"]
        if printed != context.cluster:
            context.issues.append(
                Issue(
                    "provenance_mismatch",
                    f"ClusterName is {printed!r}; the file's cluster is {context.cluster!r}",
                    field=CLUSTER_NAME_KEY,
                    position=int(str(cluster_row["line_no"])),
                )
            )
    version_row = rows_by_key.get(("main", SLURM_VERSION_KEY))
    if version_row is not None:
        printed = version_row["value_printed"]
        header_version = context.header.slurm.split()[-1] if context.header.slurm else None
        if header_version and printed != header_version:
            context.issues.append(
                Issue(
                    "provenance_mismatch",
                    f"SLURM_VERSION is {printed!r}; the header says {header_version!r}",
                    field=SLURM_VERSION_KEY,
                    position=int(str(version_row["line_no"])),
                )
            )


SOURCE = Source(name=SOURCE_NAME, format="text", tables=TABLES, rows=rows)
