"""Turns a file's body into ``core`` rows, driven by the ``Table`` declarations.

A source module declares its tables. This module does the common work for every source. It looks
up each column's source field, calls the parser, fills the paired ``_unlimited`` column, and
records a value that does not parse. It builds the child rows of the five shapes, and the rows
of a child with its own columns. It checks the file's keys against the declarations and reports
the ones nobody knows (``unmapped_field``) and the ones that are missing (``missing_field``). It
runs the raw-only checks and the derived columns.

Every source gives each object as a mapping of source name to value. A text object maps key to
printed value. A record maps field name to printed value. A JSON item is flattened first, with
``flatten_json``, into path to value; a wrapper and a list are values of their own.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any

from slurmsnap_common.values import ValueOrUnlimited
from slurmsnap_common.values.dependency import dependency
from slurmsnap_common.values.hostlist import hostlist
from slurmsnap_common.values.names import NameList, name_list
from slurmsnap_common.values.tres import TresItem
from slurmsnap_ingest.bodies.jsondoc import is_wrapper
from slurmsnap_ingest.columns import Column, ListSource, RawOnly, Table
from slurmsnap_ingest.issues import Issue
from slurmsnap_ingest.sources.source import FileContext, TableRow


class Missing:
    """The marker for a source field that the object does not have."""


MISSING = Missing()

#: The issue a failed raw-only check raises, by the reason the field is raw-only.
MISMATCH_CODES = {
    "duplicate": "duplicate_mismatch",
    "derivable": "derivation_mismatch",
    "provenance": "provenance_mismatch",
}

#: A function that adds rows for one object beyond the declared children, such as sacct's
#: TRES usage rows. It gets the parent row, the object's values, the position and the context.
ExtraRows = Callable[[dict[str, Any], Mapping[str, Any], int, FileContext], Iterator[TableRow]]


def rows_from_mappings(
    tables: tuple[Table, ...],
    objects: Iterable[tuple[int, Mapping[str, Any]]],
    context: FileContext,
    *,
    known_extra: frozenset[str] = frozenset(),
    extra_rows: ExtraRows | None = None,
) -> Iterator[TableRow]:
    """Build the rows of a parent table and its children from objects given as mappings.

    Args:
        tables: the source's tables, the parent first, then its children.
        objects: ``(position, values)`` per object: its 1-based position in the body (the
            record, object or item number), and source field → value. The caller gives the
            position, because sacct splits one record stream into two parents.
        context: the file: ids, cluster, and where issues go.
        known_extra: source fields that are not unknown, though no table here maps them. sacct
            passes its step fields when it builds job rows, and the reverse.
        extra_rows: a function that adds rows for each object, beyond the declared children.

    Yields:
        ``(table name, row)`` pairs, the parent row before its children's rows. A row whose key
        is NULL or repeats is not yielded; ``missing_key`` or ``key_conflict`` says so.
    """
    parent, children = tables[0], tables[1:]
    known = known_sources(tables) | known_extra
    reported_unknown: set[str] = set()
    seen_keys: set[tuple[Any, ...]] = set()
    for position, values in objects:
        _report_unknown(values, known, reported_unknown, parent.name, position, context)
        row = build_row(parent, values, position, context)
        if not _key_accepted(parent, row, seen_keys, position, context):
            continue
        yield parent.name, row
        for child in children:
            yield from child_rows(child, row, values, position, context, reported_unknown)
        if extra_rows is not None:
            yield from extra_rows(row, values, position, context)


def build_row(
    table: Table, values: Mapping[str, Any], position: int, context: FileContext
) -> dict[str, Any]:
    """Build one parent row from an object's values.

    Args:
        table: the parent table.
        values: source field → value.
        position: the object's 1-based position in the body.
        context: the file: ids, cluster, and where issues go.

    Returns:
        Column name → value, every column present.
    """
    row: dict[str, Any] = {
        "file_id": context.file_id,
        "captured_at": _naive_utc(context.captured_at),
        "cluster": context.cluster,
        table.position_column: position,
    }
    _fill_columns(table, row, values, position, context)
    for raw_only in table.raw_only:
        _check_raw_only(raw_only, values, row, position, context)
    return row


def _fill_columns(
    table: Table,
    row: dict[str, Any],
    values: Mapping[str, Any],
    position: int,
    context: FileContext,
) -> None:
    """Parse every declared column into the row, then apply the derived columns.

    Args:
        table: the table.
        row: the row being built. The leading columns are already in it.
        values: source field → value.
        position: the object's position, for issues.
        context: where issues go.
    """
    for column in table.columns:
        if column.name in row or column.source is None:
            row.setdefault(column.name, None)
            continue
        printed = values.get(column.source, MISSING)
        if isinstance(printed, Missing):
            row[column.name] = None
            if not column.optional:
                context.issues.append(
                    Issue(
                        "missing_field",
                        f"{column.source!r} is missing from object {position}",
                        field=column.source,
                        position=position,
                    )
                )
            continue
        parsed, unlimited = parse_value(column, printed, position, context)
        row[column.name] = parsed
        if column.unlimited_column:
            row[column.unlimited_column] = unlimited
    for column in table.columns:
        if column.derive is not None:
            row[column.name] = column.derive(row, values)


def parse_value(
    column: Column, printed: Any, position: int, context: FileContext
) -> tuple[Any, bool | None]:
    """Parse one value for one column.

    Args:
        column: the column, with its parser, profile and options.
        printed: the value as printed, or the JSON value.
        position: the object's position, for the issue.
        context: where an ``unparsed_value`` issue goes.

    Returns:
        The value, or None, and the "unlimited" flag when the parser gives one.
    """
    if column.parse is None:
        return (printed if printed != "" else None), None
    try:
        result = _call(column.parse, printed, column.profile, column.parse_options)
        unlimited: bool | None = None
        if isinstance(result, ValueOrUnlimited):
            result, unlimited = result.value, result.unlimited
        if column.then is not None and result is not None:
            result = _call(column.then, str(result), column.then_profile, column.then_options)
            if isinstance(result, ValueOrUnlimited):
                result, unlimited = result.value, (unlimited or result.unlimited)
    except ValueError as err:
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{column.source}: {err}",
                field=column.source,
                position=position,
                action="set NULL",
            )
        )
        return None, False if column.unlimited_column else None
    if unlimited and column.unlimited_column is None:
        # README §7: "unlimited" on a column with no paired column is never a silent NULL.
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{column.source}: printed as unlimited, but the column has no _unlimited partner",
                field=column.source,
                position=position,
                action="set NULL",
            )
        )
        return None, None
    if column.take is not None:
        result = getattr(result, column.take) if result is not None else None
    if isinstance(result, datetime) and result.tzinfo is not None:
        # A TIMESTAMP column holds UTC without a zone (D-016). An aware datetime would be
        # converted to local time on the way in.
        result = _naive_utc(result)
    return result, unlimited


def _call(parse: Callable[..., Any], value: Any, profile: Any, options: Mapping[str, Any]) -> Any:
    """Call a parser with the value, the profile when there is one, and the options.

    Args:
        parse: the parser.
        value: the value.
        profile: the profile, or None for parsers that take none.
        options: keyword arguments.

    Returns:
        What the parser returns.
    """
    if profile is not None:
        return parse(value, profile, **options)
    return parse(value, **options)


def _check_raw_only(
    raw_only: RawOnly,
    values: Mapping[str, Any],
    row: dict[str, Any],
    position: int,
    context: FileContext,
) -> None:
    """Run one raw-only field's check and report a disagreement.

    Args:
        raw_only: the raw-only field.
        values: the object's values.
        row: the parsed row.
        position: the object's position.
        context: where the mismatch issue goes.
    """
    if raw_only.check is None or raw_only.source not in values:
        return
    if not raw_only.check(values, row):
        context.issues.append(
            Issue(
                MISMATCH_CODES.get(raw_only.reason, "derivation_mismatch"),
                f"{raw_only.source!r} disagrees with the field it is {raw_only.reason} of",
                field=raw_only.source,
                position=position,
            )
        )


def child_rows(
    child: Table,
    parent_row: Mapping[str, Any],
    values: Mapping[str, Any],
    position: int,
    context: FileContext,
    reported_unknown: set[str] | None = None,
) -> Iterator[TableRow]:
    """Build the rows of one child for one parent row.

    Args:
        child: the child table: a shape child, or a child with its own columns and one list.
        parent_row: the parent's row, for the leading columns.
        values: the object's source field → value.
        position: the object's position, for issues.
        context: where issues go.
        reported_unknown: the unknown keys already reported for this file, for a child with
            its own columns.

    Yields:
        ``(table name, row)`` pairs, in list order.
    """
    leading = _leading_values(child, parent_row)
    for kind, source in child.lists.items():
        printed = values.get(source.source, MISSING)
        profile = source.parse_options.get("profile")
        if isinstance(printed, Missing) or printed == "" or printed is None:
            continue
        if profile is not None and isinstance(printed, str) and profile.is_null(printed):
            continue
        if child.shape is None:
            yield from _object_list_rows(
                child, leading, source, printed, position, context, reported_unknown or set()
            )
            continue
        try:
            items = _list_items(child, source, printed)
        except ValueError as err:
            context.issues.append(
                Issue(
                    "unparsed_value",
                    f"{source.source}: {err}",
                    field=source.source,
                    position=position,
                    action="no child rows",
                )
            )
            continue
        for ord_, item in enumerate(items):
            row = dict(leading)
            if child.limit_variant:
                # the sacctmgr form: the list's limit name and path instead of a kind
                row["limit_name"] = kind
                row["json_path"] = source.source
            elif child.has_kind:
                row["kind"] = kind
            row["ord"] = ord_
            row.update(item)
            if child.shape == "tres" and item.get("unit") == "unknown":
                context.issues.append(
                    Issue(
                        "unknown_tres_type",
                        f"{source.source}: TRES type {item['tres_type']!r}",
                        field=source.source,
                        position=position,
                    )
                )
            yield child.name, row


def _leading_values(child: Table, parent_row: Mapping[str, Any]) -> dict[str, Any]:
    """Take a child row's leading values from its parent: the provenance and the parent's key.

    Only those columns are copied. A child column that happens to share a name with another
    parent column, such as ``cpu_count`` on an allocation child, keeps its own value.

    Args:
        child: the child table.
        parent_row: the parent's row.

    Returns:
        Column name → value for ``file_id``, ``captured_at``, ``cluster``, the position column
        and the parent's key columns.
    """
    parent = child.parent
    names = ["file_id", "captured_at", "cluster", child.position_column]
    if parent is not None:
        names += list(parent.key)
    return {name: parent_row[name] for name in names if name in parent_row}


def _object_list_rows(
    child: Table,
    leading: Mapping[str, Any],
    source: ListSource,
    items: Any,
    position: int,
    context: FileContext,
    reported_unknown: set[str],
) -> Iterator[TableRow]:
    """Build the rows of a child with its own columns from a JSON list of objects.

    Args:
        child: the child table.
        leading: the parent's provenance and key values.
        source: the list's path.
        items: the list, as the parent's flattened values hold it.
        position: the parent's position, for issues.
        context: where issues go.
        reported_unknown: the unknown paths already reported for this file.

    Yields:
        ``(table name, row)`` pairs, one per item.
    """
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        context.issues.append(
            Issue(
                "unparsed_value",
                f"{source.source}: not a list of objects",
                field=source.source,
                position=position,
                action="no child rows",
            )
        )
        return
    prefix = source.source + "[]."
    known = {c.source for c in child.columns if c.source} | {r.source for r in child.raw_only}
    seen_keys: set[tuple[Any, ...]] = set()
    for ord_, item in enumerate(items):
        item_values = flatten_json(item, prefix)
        _report_unknown(item_values, known, reported_unknown, child.name, position, context)
        row: dict[str, Any] = dict(leading)
        row["ord"] = ord_
        _fill_columns(child, row, item_values, position, context)
        if not _key_accepted(child, row, seen_keys, position, context):
            continue
        yield child.name, row


def _key_accepted(
    table: Table,
    row: Mapping[str, Any],
    seen_keys: set[tuple[Any, ...]],
    position: int,
    context: FileContext,
) -> bool:
    """Tell whether a row's key is complete and new in this file, and record it when not.

    The key columns are the only ``NOT NULL`` columns a source fills (D-029). A row with a NULL
    key part would fail the file's transaction, and a repeated key would break the primary
    key. Both rows stay in ``raw``; neither reaches ``core``.

    Args:
        table: the table whose key is checked.
        row: the built row.
        seen_keys: the keys accepted so far in this file; updated in place.
        position: the object's position, for the issue.
        context: where a ``missing_key`` or ``key_conflict`` issue goes.

    Returns:
        True when the row can be written.
    """
    key = tuple(row[name] for name in table.key)
    if any(part is None for part in key):
        context.issues.append(
            Issue(
                "missing_key",
                f"{table.name} key {table.key!r} is {key!r} in object {position}",
                position=position,
            )
        )
        return False
    if key in seen_keys:
        context.issues.append(
            Issue(
                "key_conflict",
                f"{table.name} key {key!r} repeats in this file",
                position=position,
            )
        )
        return False
    seen_keys.add(key)
    return True


def _report_unknown(
    values: Mapping[str, Any],
    known: set[str],
    reported: set[str],
    table_name: str,
    position: int,
    context: FileContext,
) -> None:
    """Report each source field no declaration knows, once per file.

    Args:
        values: the object's source field → value.
        known: the fields the declarations account for.
        reported: the fields already reported for this file; updated in place.
        table_name: the table whose declarations were checked, for the message.
        position: the object's position.
        context: where the issue goes.
    """
    for name in values:
        if name not in known and name not in reported:
            reported.add(name)
            context.issues.append(
                Issue(
                    "unmapped_field",
                    f"field {name!r} is not declared by {table_name}",
                    field=name,
                    position=position,
                )
            )


def _list_items(child: Table, source: ListSource, printed: str) -> list[dict[str, Any]]:
    """Parse one printed list into the item columns of its shape.

    Args:
        child: the child table.
        source: the list's source field and parser.
        printed: the list as printed.

    Returns:
        One mapping of item columns per item.

    Raises:
        ValueError: the list does not parse.
    """
    options = {k: v for k, v in source.parse_options.items() if k != "profile"}
    if child.shape == "tres":
        if source.parse is None:
            raise ValueError("a TRES child needs a parser")
        tres_items: list[TresItem] = source.parse(printed, **options)
        return [
            {
                "tres_type": i.tres_type,
                "tres_name": i.tres_name,
                "tres_id": i.tres_id,
                "value": i.value,
                "unit": i.unit,
                "printed": i.printed,
            }
            for i in tres_items
        ]
    if child.shape == "node_list":
        return [{"node_name": name} for name in hostlist(printed)]
    if child.shape == "name_list":
        column = child.value_column or "name"
        if isinstance(printed, list):
            # a JSON list of strings is already split, and has no ALL word and no negation
            return [{column: str(name), "negated": False} for name in printed]
        names: NameList = name_list(printed, **source.parse_options)
        return [{column: n.name, "negated": n.negated} for n in names.names]
    if child.shape == "partition_list":
        return [{"partition": part} for part in printed.split(",")]
    if child.shape == "dependency":
        items = dependency(printed).items
        return [
            {
                "dep_type": i.dep_type,
                "target_job_ref": i.target_job_ref,
                "target_job_id": i.target_job_id,
                "target_array_task_id": i.target_array_task_id,
                "target_all_tasks": i.target_all_tasks,
                "delay_s": i.delay_s,
                "dep_state": i.dep_state,
                "printed": i.printed,
            }
            for i in items
        ]
    raise ValueError(f"shape {child.shape!r} has no list builder")


def flatten_json(item: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten a JSON item into path → value, with the paths of implementation-plan.md §4.2.

    A ``{set, infinite, number}`` wrapper is one value. A list is one value, so a child table
    can read a list of objects from its path. An object is walked, with ``.`` between the keys.

    Args:
        item: the JSON object.
        prefix: the path of the item, for the items of a list: ``allocation[].``.

    Returns:
        Path → value.

    Examples:
        ``flatten_json({"a": {"b": 1}, "c": [1, 2]})`` → ``{"a.b": 1, "c": [1, 2]}``
    """
    out: dict[str, Any] = {}
    for key, value in item.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict) and value and not is_wrapper(value):
            out.update(flatten_json(value, path + "."))
        else:
            out[path] = value
    return out


def known_sources(tables: tuple[Table, ...]) -> set[str]:
    """Collect every source field the declarations account for.

    Args:
        tables: the parent and its children.

    Returns:
        The column sources, the raw-only sources and the child list sources.
    """
    known: set[str] = set()
    for table in tables:
        known.update(c.source for c in table.columns if c.source)
        known.update(r.source for r in table.raw_only)
        known.update(s.source for s in table.lists.values())
    return known


def _naive_utc(moment: datetime) -> datetime:
    """Strip the time zone from a UTC time, for a ``TIMESTAMP`` holding UTC (D-016).

    Args:
        moment: a time with a time zone.

    Returns:
        The same instant, naive, in UTC.
    """
    return moment.astimezone(UTC).replace(tzinfo=None)
