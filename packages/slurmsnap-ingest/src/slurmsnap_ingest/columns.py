"""The ``Column`` and ``Table`` declarations, the shared columns, and the shape functions.

A source module is mostly declarations. One ``Column`` describes one ``core`` column: its name,
its type, the source field it comes from, the parser, the profile, the unit, and what NULL
means. One ``Table`` groups the columns with the table's grain and key. These declarations are
the one home of the schema (D-017). The DDL, the catalog rows and ``docs/schema.md`` are
generated from them (implementation-plan.md §4.3).

Five child-table shapes recur (``plans/tables/shapes/``, D-023). Each is one function here that
builds the child ``Table`` from its parent and its source fields. The call site in the source
module is the one home of the ``kind`` values.

This module imports no DuckDB. ``store/ddl.py`` turns these declarations into SQL.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from slurmsnap_common.values import TEXT, ValueProfile, json_number, json_value, text
from slurmsnap_common.values.hostlist import hostlist
from slurmsnap_common.values.names import name_list
from slurmsnap_common.values.tres import json_tres, tres_list, tres_spec

#: The types a ``core`` column may have (plans/tables/README.md §2).
TYPES = ("BIGINT", "DOUBLE", "BOOLEAN", "TIMESTAMP", "VARCHAR", "VARCHAR[]")

#: Where a column's value comes from (``meta.column_catalog.source_kind``).
SOURCE_KINDS = ("field", "text_key", "json_path", "provenance", "position", "derived")

#: The shapes, by the name ``meta.table_catalog.shape`` records.
SHAPES = ("tres", "node_list", "name_list", "partition_list", "dependency")

#: What NULL means in a ``core`` column: the phrase → when it applies. A column's ``null_means``
#: is one or more of these phrases joined with ``or``, and nothing else, so that the catalog can be
#: searched. This dictionary is the one home of the phrases (plans/tables/README.md §7 points here).
NULL_PHRASES: dict[str, str] = {
    "not set": (
        "Slurm printed a sentinel word or an empty value, or a JSON wrapper had set: false."
    ),
    "unlimited": (
        "Slurm printed UNLIMITED or INFINITE, or a JSON wrapper had infinite: true. The "
        "_unlimited paired column is then true."
    ),
    "not applicable": (
        "The field does not apply to this row, for example a step-only field on a job row."
    ),
    "unknown": "Slurm printed Unknown, for example the End of a running job in sacct.",
    "no estimate": "Slurm printed a placeholder time for an estimate it does not have.",
    "not in this file": (
        "The field is missing from this file's header row, text object or JSON item. Every "
        "column read from a source field can be NULL for this reason."
    ),
    "placeholder": "Slurm printed a NO_VAL-style number that means no value.",
    "any": "Slurm printed *: no constraint.",
    "blanked": (
        "sprio's # blanked: header line lists the specifier: the column was emptied after a "
        "crash (issue blanked_field)."
    ),
}

#: The word that joins several phrases in ``Column.null_means``.
NULL_PHRASE_JOINER = " or "


@dataclass(frozen=True)
class SharedColumn:
    """A column name that means the same thing in every table that has it.

    Attributes:
        type: the one type the column has everywhere.
        meaning: what the column holds, in one sentence.
    """

    type: str
    meaning: str


#: The shared columns (plans/tables/README.md §4 points here). The same concept has the same name
#: and type in every table. ``Table`` rejects a column with one of these names and another type.
SHARED_COLUMNS: dict[str, SharedColumn] = {
    "cluster": SharedColumn("VARCHAR", "The cluster name, from the file's # cluster: line."),
    "job_ref": SharedColumn(
        "VARCHAR",
        "The job's printed identity without a step: N, N_k for an array task, N+M for a "
        "heterogeneous component. Equal to job_id as text when array_task_id and het_job_id "
        "are NULL. The join key for jobs across squeue, sacct and scontrol-job.",
    ),
    "job_id": SharedColumn("BIGINT", "The numeric id of the job record Slurm holds."),
    "array_job_id": SharedColumn(
        "BIGINT", "The array's master id. NULL for a job that is not in an array."
    ),
    "array_task_id": SharedColumn(
        "BIGINT",
        "The task index. NULL for a job outside an array, and for a collapsed array record.",
    ),
    "array_task_range": SharedColumn(
        "VARCHAR", "A collapsed array record's task expression without the throttle, 4-11."
    ),
    "array_task_throttle": SharedColumn("BIGINT", "The %N throttle of an array expression."),
    "het_job_id": SharedColumn(
        "BIGINT", "The heterogeneous job's leader id. NULL for a plain job."
    ),
    "het_job_offset": SharedColumn(
        "BIGINT", "The heterogeneous component's offset. NULL for a plain job."
    ),
    "step_id": SharedColumn("BIGINT", "The step number, for numbered steps only."),
    "step_name": SharedColumn(
        "VARCHAR", "The step as printed after the dot: batch, extern, interactive, 0, ..."
    ),
    "sluid": SharedColumn("VARCHAR", "Slurm's unique job id string, one per job record."),
    "job_name": SharedColumn("VARCHAR", "The job's name."),
    "user_name": SharedColumn("VARCHAR", "The user's name."),
    "user_id": SharedColumn("BIGINT", "The user's uid."),
    "group_name": SharedColumn("VARCHAR", "The group's name."),
    "group_id": SharedColumn("BIGINT", "The group's gid."),
    "account": SharedColumn(
        "VARCHAR", "The account name. In sshare, without the indentation that shows its depth."
    ),
    "assoc_id": SharedColumn("BIGINT", "The association id."),
    "partition": SharedColumn(
        "VARCHAR",
        "One partition name. NULL when a row lists several; the list is in partition_printed "
        "and in the row's partition child table.",
    ),
    "qos": SharedColumn("VARCHAR", "One QOS name."),
    "qos_id": SharedColumn("BIGINT", "The QOS id."),
    "node_name": SharedColumn("VARCHAR", "One node name."),
    "reservation": SharedColumn("VARCHAR", "One reservation name."),
    "wckey": SharedColumn("VARCHAR", "The WCKey."),
    "state": SharedColumn("VARCHAR", "The base state word, upper case: PENDING, MIXED, ..."),
    "state_flags": SharedColumn(
        "VARCHAR[]", "The state flags: the + parts after the base word, upper case."
    ),
    "state_printed": SharedColumn("VARCHAR", "The state as printed."),
}

#: Column suffixes with a fixed meaning and type (plans/tables/README.md §3 points here): suffix →
#: the allowed types and the meaning. ``Column`` rejects a suffixed column of another type. ``_id``
#: is not here: a few ids are strings Slurm prints (container_id, block_id).
SUFFIX_TYPES: dict[str, tuple[tuple[str, ...], str]] = {
    "_at": (("TIMESTAMP",), "A point in time, UTC."),
    "_s": (("BIGINT", "DOUBLE"), "A duration in seconds; DOUBLE when it has a fraction."),
    "_bytes": (("BIGINT",), "An amount of memory or disk, in bytes."),
    "_count": (("BIGINT",), "A count, where the bare noun would be ambiguous."),
    "_joules": (("BIGINT",), "Energy, in joules."),
    "_watts": (("BIGINT",), "Power, in watts."),
    "_unlimited": (
        ("BOOLEAN",),
        "A paired column: true when the value is unlimited, and the value column is NULL.",
    ),
    "_printed": (("VARCHAR",), "A paired column: the value exactly as Slurm printed it."),
}

#: A parser from ``slurmsnap_common.values``: the value first, then the profile when the
#: parser takes one, then its options.
Parser = Callable[..., Any]


@dataclass(frozen=True)
class Column:
    """One ``core`` column.

    Attributes:
        name: the column name, snake_case.
        type: one of ``TYPES``.
        description: one or two sentences, for the catalog and the schema document.
        source: the header field, text key or JSON path the value comes from. None for a
            provenance, position or derived column.
        source_kind: one of ``SOURCE_KINDS``. ``field``, ``text_key`` or ``json_path`` when
            ``source`` is set.
        parse: the parser function, or None when the value is copied as it is.
        profile: which words mean NULL or unlimited. None for parsers that take no profile.
        parse_options: keyword arguments for the parser, such as ``{"bare": "MiB"}``.
        take: when the parser returns a record, the field of the record to keep.
        then: a second parser for the first parser's value, as text. JSON numbers come wrapped,
            so ``json_number`` first and then ``epoch`` or ``size_bytes``.
        then_profile: the second parser's profile.
        then_options: the second parser's keyword arguments.
        derive: a function of the parsed row and the printed values that gives this column's
            value after every other column is parsed. For a value that depends on another
            column, such as ``array_job_id`` being NULL for a plain job.
        unit: ``seconds``, ``bytes``, ``count``, ``watts``, ``UTC``, ``row``, or None.
        null_means: the phrases of plans/tables/README.md §7, joined with ``or``.
        nullable: whether the column may be NULL. False only for provenance, position, key
            and shape columns: a column read from a source field can always be NULL, because
            the field can be absent from a file (D-029). ``Table`` checks this.
        unlimited_column: the paired ``_unlimited`` column this column's parse also fills.
        paired_with: for a paired column, the column it belongs to.
        multiline: the printed value may hold a raw newline.
        optional: Slurm prints the field only when set. Its absence is not a ``missing_field``.
        enum_values: the fixed set of values, for ``kind`` and the like. None when open.
    """

    name: str
    type: str
    description: str
    source: str | None = None
    source_kind: str = "field"
    parse: Parser | None = None
    profile: ValueProfile | None = None
    parse_options: Mapping[str, Any] = field(default_factory=dict)
    take: str | None = None
    then: Parser | None = None
    then_profile: ValueProfile | None = None
    then_options: Mapping[str, Any] = field(default_factory=dict)
    derive: Callable[[dict[str, Any], Mapping[str, Any]], Any] | None = None
    unit: str | None = None
    null_means: str | None = None
    nullable: bool = True
    unlimited_column: str | None = None
    paired_with: str | None = None
    multiline: bool = False
    optional: bool = False
    enum_values: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        """Check the type, the source kind, the NULL phrases and the suffix.

        Raises:
            ValueError: the type or the source kind is not one of the allowed words; a phrase of
                ``null_means`` is not in ``NULL_PHRASES``; or the name ends in a suffix of
                ``SUFFIX_TYPES`` and the type is not one the suffix allows.
        """
        if self.type not in TYPES:
            raise ValueError(f"column {self.name}: type {self.type!r} is not one of {TYPES}")
        if self.source_kind not in SOURCE_KINDS:
            raise ValueError(f"column {self.name}: source kind {self.source_kind!r} is unknown")
        if self.null_means is not None:
            for phrase in self.null_means.split(NULL_PHRASE_JOINER):
                if phrase not in NULL_PHRASES:
                    raise ValueError(
                        f"column {self.name}: null_means phrase {phrase!r} is not one of "
                        f"{sorted(NULL_PHRASES)}"
                    )
        for suffix, (types, _) in SUFFIX_TYPES.items():
            if self.name.endswith(suffix) and self.type not in types:
                raise ValueError(
                    f"column {self.name}: a {suffix} column is {' or '.join(types)}, "
                    f"not {self.type}"
                )


@dataclass(frozen=True)
class RawOnly:
    """A source field that stays in ``raw`` on purpose (plans/tables/README.md §12).

    Attributes:
        source: the field, key or path.
        reason: ``duplicate``, ``derivable``, ``provenance`` or ``not meaningful``.
        description: why, in one sentence, with the evidence.
        check: a function of the printed values and the parsed row that returns True when the
            raw-only field agrees with what it duplicates or derives from. A False result
            raises ``duplicate_mismatch``, ``derivation_mismatch`` or ``provenance_mismatch``
            by the reason.
    """

    source: str
    reason: str
    description: str
    check: Callable[[Mapping[str, Any], dict[str, Any]], bool] | None = None


@dataclass(frozen=True)
class ListSource:
    """One list a shape child is filled from.

    Attributes:
        source: the field, key or path that holds the list.
        parse: the parser for the list, when the shape allows a choice (TRES).
        parse_options: keyword arguments for the parser.
    """

    source: str
    parse: Parser | None = None
    parse_options: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Table:
    """One ``core`` table.

    Attributes:
        name: schema-qualified, for example ``core.scontrol_reservation``.
        source: the source whose files fill the table.
        grain: what one row is, in the words of plans/tables/README.md §15.
        key: the key within a file, after ``file_id``.
        position_column: ``record_no``, ``object_no`` or ``item_no``.
        columns: every column, provenance columns first.
        description: one or two sentences: the table file's §1.
        parent: the parent table, for a child.
        raw_only: the source fields that stay in ``raw`` on purpose.
        shape: one of ``SHAPES`` for a child built by a shape function, else None.
        lists: for a child, ``kind`` → the list it comes from. The key None means one list and
            no ``kind`` column. A child with its own columns and no shape has one list of
            objects; its columns name their paths inside an item.
        value_column: for a name list, the name of the column that holds the name.
        limit_variant: for a TRES child in the sacctmgr form: ``lists`` is keyed by
            ``limit_name``, and each row records the list's ``json_path``.
    """

    name: str
    source: str
    grain: str
    key: tuple[str, ...]
    position_column: str
    columns: tuple[Column, ...]
    description: str
    parent: Table | None = None
    raw_only: tuple[RawOnly, ...] = ()
    shape: str | None = None
    lists: Mapping[str | None, ListSource] = field(default_factory=dict)
    value_column: str | None = None
    limit_variant: bool = False

    def __post_init__(self) -> None:
        """Check the NOT NULL rule and that a shared column keeps its shared type.

        A file can lack a known field (AGENTS.md §3.1), and a value can fail to parse. Both
        give NULL and an issue, and the file must still load. A NOT NULL constraint on such a
        column would fail the whole file instead (D-029). A key column is the exception: a
        file whose rows have no key cannot be loaded at all.

        Raises:
            ValueError: a column with a source is declared ``nullable=False`` and is not in
                the key; or a column has a name from ``SHARED_COLUMNS`` and another type.
        """
        for column in self.columns:
            if not column.nullable and column.source is not None and column.name not in self.key:
                raise ValueError(
                    f"{self.name}.{column.name} reads {column.source!r} and is NOT NULL, but a "
                    "source field can be absent from a file; only key columns may be NOT NULL "
                    "(D-029)"
                )
            shared = SHARED_COLUMNS.get(column.name)
            if shared is not None and column.type != shared.type:
                raise ValueError(
                    f"{self.name}.{column.name} is {column.type}, but the shared column "
                    f"{column.name} is {shared.type} in every table"
                )

    def column(self, name: str) -> Column:
        """Find a column by name.

        Args:
            name: the column name.

        Returns:
            The column.

        Raises:
            KeyError: no column has that name.
        """
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(f"{self.name} has no column {name!r}")

    @property
    def key_columns(self) -> tuple[Column, ...]:
        """The key columns, in key order.

        Returns:
            The columns named by ``key``.
        """
        return tuple(self.column(name) for name in self.key)

    @property
    def has_kind(self) -> bool:
        """Whether a shape child has a ``kind`` column.

        Returns:
            True when the child is filled from several lists.
        """
        return self.shape is not None and None not in self.lists


def provenance_columns(position_column: str) -> tuple[Column, ...]:
    """The columns every ``core`` row starts with (plans/tables/README.md §6).

    Args:
        position_column: ``record_no``, ``object_no`` or ``item_no``.

    Returns:
        ``file_id``, ``captured_at``, ``cluster`` and the position column.
    """
    positions = {
        "record_no": "1-based record number in the body, counted after re-splitting.",
        "object_no": "1-based object number in the body.",
        "item_no": "1-based item number in the collection.",
    }
    return (
        Column(
            "file_id",
            "BIGINT",
            "The snapshot file (meta.source_file).",
            source_kind="provenance",
            nullable=False,
        ),
        Column(
            "captured_at",
            "TIMESTAMP",
            "The file's capture time, copied from meta.source_file.",
            source_kind="provenance",
            unit="UTC",
            nullable=False,
        ),
        Column(
            "cluster",
            "VARCHAR",
            "The file's cluster, copied from meta.source_file.",
            source_kind="provenance",
            null_means="not set",
        ),
        Column(
            position_column,
            "BIGINT",
            positions[position_column] + " It traces back to raw.",
            source_kind="position",
            nullable=False,
        ),
    )


def unlimited_column(for_column: str, description: str) -> Column:
    """The paired ``_unlimited`` column of a value that Slurm can print as unlimited (D-007).

    Args:
        for_column: the value column's name, for example ``duration_s``.
        description: what "unlimited" means here.

    Returns:
        A ``BOOLEAN`` column named ``<for_column without its suffix>_unlimited``.
    """
    stem = for_column.rsplit("_", 1)[0] if for_column.endswith(("_s", "_bytes")) else for_column
    return Column(
        f"{stem}_unlimited", "BOOLEAN", description, source_kind="derived", paired_with=for_column
    )


def child_leading_columns(parent: Table) -> tuple[Column, ...]:
    """The leading columns of a child: the parent's provenance and key columns.

    Args:
        parent: the parent table.

    Returns:
        ``file_id``, ``captured_at``, ``cluster``, the position column, then the parent's key.
    """
    provenance = provenance_columns(parent.position_column)
    leading_names = {column.name for column in provenance}
    return provenance + tuple(
        Column(
            column.name,
            column.type,
            f"The parent's key: {column.description}",
            source_kind="derived",
            nullable=False,
        )
        for column in parent.key_columns
        # sshare's key is its position column, which the provenance already carries
        if column.name not in leading_names
    )


def _kind_column(lists: Mapping[str | None, ListSource]) -> tuple[Column, ...]:
    """The ``kind`` column of a child filled from several lists, or nothing.

    Args:
        lists: ``kind`` → list source.

    Returns:
        One column, or none when the child has one list.
    """
    if None in lists:
        return ()
    kinds = tuple(kind for kind in lists if kind is not None)
    sources = ", ".join(f"{kind}: {lists[kind].source}" for kind in kinds)
    return (
        Column(
            "kind",
            "VARCHAR",
            f"Which source field the row came from: {sources}.",
            source_kind="derived",
            nullable=False,
            enum_values=kinds,
        ),
    )


ORD = Column(
    "ord", "BIGINT", "0-based position in the printed list.", source_kind="position", nullable=False
)


def tres_table(
    parent: Table,
    lists: Mapping[str | None, ListSource],
    *,
    limit_variant: bool = False,
    suffix: str | None = None,
) -> Table:
    """Build a TRES child table (``plans/tables/shapes/tres_table.md``, D-008).

    Args:
        parent: the parent table.
        lists: ``kind`` → the TRES list it comes from, with ``tres_list``, ``tres_spec`` or
            ``json_tres`` as the parser. The key None means one list and no ``kind``.
        limit_variant: the sacctmgr form, with ``limit_name`` and ``json_path`` instead of
            ``kind``.
        suffix: the child's name after the parent's, when a parent has a second TRES child
            (``_gres`` for a node's ``Gres`` lists). The default is ``_tres``, or
            ``_tres_limit`` for the limit variant.

    Returns:
        The child table, named ``<parent><suffix>``.
    """
    if suffix is None:
        suffix = "_tres_limit" if limit_variant else "_tres"
    kind_columns: tuple[Column, ...]
    if limit_variant:
        kind_columns = (
            Column(
                "limit_name",
                "VARCHAR",
                "Slurm's name for the limit, from the path map.",
                source_kind="derived",
                nullable=False,
            ),
            Column(
                "json_path",
                "VARCHAR",
                "The JSON list the item came from.",
                source_kind="derived",
                nullable=False,
            ),
        )
    else:
        kind_columns = _kind_column(lists)
    columns = (
        child_leading_columns(parent)
        + kind_columns
        + (
            ORD,
            Column(
                "tres_type",
                "VARCHAR",
                "cpu, mem, node, billing, energy, gres, ... in lower case.",
                source_kind="derived",
                nullable=False,
            ),
            Column(
                "tres_name",
                "VARCHAR",
                "The part after the slash: gpu, gpu:a100, disk.",
                source_kind="derived",
                null_means="not set",
            ),
            Column(
                "tres_id",
                "BIGINT",
                "Slurm's TRES id. JSON items only.",
                source_kind="derived",
                null_means="not applicable",
            ),
            Column(
                "value",
                "DOUBLE",
                "The amount, converted to unit.",
                source_kind="derived",
                unit="row",
                null_means="not set",
            ),
            Column(
                "unit",
                "VARCHAR",
                "count, bytes, seconds, joules, tres_minutes, weight or unknown.",
                source_kind="derived",
                nullable=False,
                enum_values=(
                    "count",
                    "bytes",
                    "seconds",
                    "joules",
                    "tres_minutes",
                    "weight",
                    "unknown",
                ),
            ),
            Column(
                "printed",
                "VARCHAR",
                "The item as printed, or type[/name]=count for a JSON item.",
                source_kind="derived",
                nullable=False,
            ),
        )
    )
    key_tail = (
        ("limit_name", "ord")
        if limit_variant
        else (("kind", "ord") if None not in lists else ("ord",))
    )
    return Table(
        name=parent.name + suffix,
        source=parent.source,
        grain="one per TRES item"
        + (" per kind" if None not in lists and not limit_variant else ""),
        key=parent.key + key_tail,
        position_column=parent.position_column,
        columns=columns,
        description=f"One row per TRES item of a {parent.name} row (D-008).",
        parent=parent,
        shape="tres",
        lists=lists,
        limit_variant=limit_variant,
    )


def node_list_table(
    parent: Table, lists: Mapping[str | None, str], *, profile: ValueProfile = TEXT
) -> Table:
    """Build a node-list child table (``plans/tables/shapes/node_list_table.md``).

    Args:
        parent: the parent table.
        lists: ``kind`` → the hostlist field. The key None means one list and no ``kind``.
        profile: which printed words mean "no nodes" and give no rows. sacct prints
            ``None assigned``, which its module adds to ``TEXT``.

    Returns:
        The child table, named ``<parent>_node``.
    """
    sources = {
        kind: ListSource(source, hostlist, {"profile": profile}) for kind, source in lists.items()
    }
    columns = (
        child_leading_columns(parent)
        + _kind_column(sources)
        + (
            ORD,
            Column(
                "node_name",
                "VARCHAR",
                "One node name, expanded from the hostlist.",
                source_kind="derived",
                nullable=False,
            ),
        )
    )
    return Table(
        name=parent.name + "_node",
        source=parent.source,
        grain="one per node" + (" per kind" if None not in lists else ""),
        key=parent.key + (("kind", "ord") if None not in lists else ("ord",)),
        position_column=parent.position_column,
        columns=columns,
        description=f"One row per node of a {parent.name} row's hostlist.",
        parent=parent,
        shape="node_list",
        lists=sources,
    )


def name_list_table(
    parent: Table,
    value_column: str,
    lists: Mapping[str | None, str],
    *,
    profile: ValueProfile,
    all_word: str | None = "ALL",
    negation: str | None = None,
    suffix: str | None = None,
) -> Table:
    """Build a name-list child table (``plans/tables/shapes/name_list_table.md``).

    Args:
        parent: the parent table.
        value_column: the name of the column that holds the name: ``qos``, ``feature`` or
            ``name``.
        lists: ``kind`` → the list field. The key None means one list and no ``kind``. A JSON
            source names the path of a list of strings.
        profile: which words mean NULL for the list.
        all_word: the word that means "everyone", or None when the source has none.
        negation: the prefix that negates an entry, or None when the source has none.
        suffix: the child's name after the parent's, when the value column does not give it
            (``_preempt`` for the QOS a QOS may preempt).

    Returns:
        The child table, named ``<parent><suffix>``: ``_access``, ``_feature`` or ``_qos`` by
        the value column, unless ``suffix`` says otherwise.
    """
    suffixes = {"name": "_access", "feature": "_feature", "qos": "_qos"}
    if suffix is None:
        suffix = suffixes.get(value_column, f"_{value_column}")
    options = {"all_word": all_word, "negation": negation}
    sources = {
        kind: ListSource(source, name_list, {"profile": profile, **options})
        for kind, source in lists.items()
    }
    columns = (
        child_leading_columns(parent)
        + _kind_column(sources)
        + (
            ORD,
            Column(
                value_column,
                "VARCHAR",
                "The name, without its negation mark.",
                source_kind="derived",
                nullable=False,
            ),
            Column(
                "negated",
                "BOOLEAN",
                "True for a -name entry."
                if negation
                else "Always false: this source has no negation.",
                source_kind="derived",
                nullable=False,
            ),
        )
    )
    return Table(
        name=parent.name + suffix,
        source=parent.source,
        grain="one per name" + (" per kind" if None not in lists else ""),
        key=parent.key + (("kind", "ord") if None not in lists else ("ord",)),
        position_column=parent.position_column,
        columns=columns,
        description=f"One row per name in a {parent.name} row's list.",
        parent=parent,
        shape="name_list",
        lists=sources,
        value_column=value_column,
    )


def partition_list_table(parent: Table, source: str, *, profile: ValueProfile = TEXT) -> Table:
    """Build a partition-list child table (``plans/tables/shapes/partition_list_table.md``).

    Args:
        parent: the parent table.
        source: the field that holds the comma-separated partitions.
        profile: which printed words mean "no partition" and give no rows.

    Returns:
        The child table, named ``<parent>_partition``.
    """
    columns = child_leading_columns(parent) + (
        ORD,
        Column(
            "partition", "VARCHAR", "One partition name.", source_kind="derived", nullable=False
        ),
    )
    return Table(
        name=parent.name + "_partition",
        source=parent.source,
        grain="one per listed partition",
        key=parent.key + ("ord",),
        position_column=parent.position_column,
        columns=columns,
        description=f"One row per partition in a {parent.name} row's list.",
        parent=parent,
        shape="partition_list",
        lists={None: ListSource(source, None, {"profile": profile})},
    )


def json_text_column(
    name: str,
    path: str,
    description: str,
    *,
    profile: ValueProfile = TEXT,
    nullable: bool = True,
    null_means: str | None = "not set",
    multiline: bool = False,
    paired_with: str | None = None,
    optional: bool = False,
) -> Column:
    """Declare a ``VARCHAR`` column read from a JSON string with ``text``.

    Args:
        name: the column name.
        path: the JSON path.
        description: what the column holds.
        profile: which words mean NULL. ``NAME`` for keys and joins, ``TEXT`` otherwise.
        nullable: False only for a key column.
        null_means: the plans/tables/README.md §7 phrase. Ignored for a key column.
        multiline: the value may hold a raw newline.
        paired_with: the child table or column this printed form belongs to.
        optional: Slurm prints the path only when set.

    Returns:
        The column.
    """
    return Column(
        name,
        "VARCHAR",
        description,
        source=path,
        source_kind="json_path",
        parse=text,
        profile=profile,
        nullable=nullable,
        null_means=null_means if nullable else None,
        multiline=multiline,
        paired_with=paired_with,
        optional=optional,
    )


def json_wrapper_column(
    name: str,
    path: str,
    description: str,
    *,
    column_type: str = "BIGINT",
    unit: str | None = None,
    null_means: str | None = "not set",
    unlimited_column: str | None = None,
    then: Parser | None = None,
    then_profile: ValueProfile | None = None,
    then_options: Mapping[str, Any] | None = None,
    derive: Any = None,
    optional: bool = False,
) -> Column:
    """Declare a column read from a ``{set, infinite, number}`` wrapper with ``json_number``.

    Args:
        name: the column name.
        path: the JSON path of the wrapper.
        description: what the column holds.
        column_type: ``BIGINT``, ``DOUBLE`` or ``TIMESTAMP``.
        unit: ``seconds``, ``bytes``, ``count``, ``UTC`` or None.
        null_means: the plans/tables/README.md §7 phrases, joined with ``or``.
        unlimited_column: the paired ``_unlimited`` column, for a value Slurm can make infinite.
        then: a second parser for the wrapper's number, as text (``epoch``, ``minutes_s``).
        then_profile: the second parser's profile.
        then_options: the second parser's keyword arguments.
        derive: a function of the parsed row that replaces the value after every column is
            parsed, for a rule that reads another column.
        optional: Slurm prints the path only when set.

    Returns:
        The column.
    """
    return Column(
        name,
        column_type,
        description,
        source=path,
        source_kind="json_path",
        parse=json_number,
        then=then,
        then_profile=then_profile,
        then_options=then_options or {},
        derive=derive,
        unit=unit,
        null_means=null_means,
        unlimited_column=unlimited_column,
        optional=optional,
    )


def json_scalar_column(
    name: str,
    column_type: str,
    path: str,
    description: str,
    *,
    unit: str | None = None,
    nullable: bool = True,
    null_means: str | None = None,
    placeholders: frozenset[int] = frozenset(),
    optional: bool = False,
) -> Column:
    """Declare a column read from an unwrapped JSON scalar or list with ``json_value``.

    Args:
        name: the column name.
        column_type: ``BIGINT``, ``DOUBLE``, ``BOOLEAN`` or ``VARCHAR[]``.
        path: the JSON path.
        description: what the column holds.
        unit: ``seconds``, ``count`` or None.
        nullable: False only for a key column, which every item has.
        null_means: the plans/tables/README.md §7 phrase, or None for a key column.
        placeholders: NO_VAL-style numbers that mean "not set".
        optional: Slurm prints the path only when set.

    Returns:
        The column.
    """
    return Column(
        name,
        column_type,
        description,
        source=path,
        source_kind="json_path",
        parse=json_value,
        parse_options={"placeholders": placeholders} if placeholders else {},
        unit=unit,
        null_means=null_means,
        nullable=nullable,
        optional=optional,
    )


def single_partition(row: dict[str, Any], values: Mapping[str, Any]) -> str | None:
    """Give the one partition when exactly one is listed, and NULL for a list.

    A pending job may list several partitions, and a node belongs to several. Then the shared
    ``partition`` column is NULL, so that a join on it is never wrong. ``partition_printed``
    keeps the list, and the partition-list child has one row per name
    (plans/tables/README.md §5). This is the ``derive`` of every ``partition`` column that
    pairs with a partition-list child.

    Args:
        row: the parsed row, with ``partition_printed`` already filled.
        values: the object's printed values. Not used.

    Returns:
        The name when the printed value has no comma, else None.
    """
    printed = row.get("partition_printed")
    if printed is None or "," in printed:
        return None
    return printed


def dependency_table(parent: Table, source: str, *, profile: ValueProfile = TEXT) -> Table:
    """Build a dependency child table (``plans/tables/shapes/dependency_table.md``).

    Args:
        parent: the parent table.
        source: the field that holds the dependency expression.
        profile: which printed words mean "no dependency" and give no rows.

    Returns:
        The child table, named ``<parent>_dependency``.
    """
    columns = child_leading_columns(parent) + (
        ORD,
        Column(
            "dep_type",
            "VARCHAR",
            "after, afterany, afterok, afternotok, aftercorr, singleton, ...",
            source_kind="derived",
            nullable=False,
        ),
        Column(
            "target_job_ref",
            "VARCHAR",
            "The target's printed identity. NULL for singleton.",
            source_kind="derived",
            null_means="not applicable",
        ),
        Column(
            "target_job_id",
            "BIGINT",
            "The target's numeric job id.",
            source_kind="derived",
            null_means="not applicable",
        ),
        Column(
            "target_array_task_id",
            "BIGINT",
            "The target's task index, when one is given.",
            source_kind="derived",
            null_means="not set",
        ),
        Column(
            "target_all_tasks",
            "BOOLEAN",
            "True for N_*: every task of the array.",
            source_kind="derived",
            nullable=False,
        ),
        Column(
            "delay_s",
            "BIGINT",
            "The +minutes delay of after, in seconds.",
            source_kind="derived",
            unit="seconds",
            null_means="not set",
        ),
        Column(
            "dep_state",
            "VARCHAR",
            "unfulfilled, fulfilled or failed.",
            source_kind="derived",
            null_means="not set",
        ),
        Column("printed", "VARCHAR", "The item as printed.", source_kind="derived", nullable=False),
    )
    return Table(
        name=parent.name + "_dependency",
        source=parent.source,
        grain="one per dependency item",
        key=parent.key + ("ord",),
        position_column=parent.position_column,
        columns=columns,
        description=f"One row per item of a {parent.name} row's dependency expression.",
        parent=parent,
        shape="dependency",
        lists={None: ListSource(source, None, {"profile": profile})},
    )


__all__ = [
    "NULL_PHRASES",
    "NULL_PHRASE_JOINER",
    "ORD",
    "SHAPES",
    "SHARED_COLUMNS",
    "SOURCE_KINDS",
    "SUFFIX_TYPES",
    "TYPES",
    "Column",
    "ListSource",
    "Parser",
    "RawOnly",
    "SharedColumn",
    "Table",
    "child_leading_columns",
    "dependency_table",
    "json_scalar_column",
    "json_text_column",
    "json_tres",
    "json_wrapper_column",
    "name_list_table",
    "node_list_table",
    "partition_list_table",
    "provenance_columns",
    "single_partition",
    "tres_list",
    "tres_spec",
    "tres_table",
    "unlimited_column",
]
