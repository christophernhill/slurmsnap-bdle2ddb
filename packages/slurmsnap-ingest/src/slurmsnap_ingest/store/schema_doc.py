"""Renders the generated documents: ``docs/schema.md`` and ``docs/issues.md``.

The ``Table`` declarations are the one home of the ``core`` schema (D-017), the views come from
``store/views.py``, and the issue codes from ``issues.py``. This module writes them out as the
documents downstream reads. Nobody edits those documents by hand; a test regenerates each and
fails when the file is stale.
"""

from __future__ import annotations

from collections.abc import Sequence

from slurmsnap_ingest.columns import Column, Table
from slurmsnap_ingest.issues import ISSUE_CODES
from slurmsnap_ingest.store.views import View


def render_schema_doc(tables: Sequence[Table], views: Sequence[View]) -> str:
    """Render the schema document for the declared tables and views.

    Args:
        tables: the declared tables, in the order they should appear.
        views: the views, from ``store/views.py``.

    Returns:
        The document, as markdown.
    """
    parts = [
        "# The store's `core` schema",
        "",
        "Generated from the `Table` declarations in `slurmsnap_ingest/sources/` and the views in",
        "`slurmsnap_ingest/store/views.py` by",
        "`python -m slurmsnap_ingest.store.ddl --schema-doc docs/schema.md`. Do not edit by hand.",
        "",
        "Every `TIMESTAMP` holds UTC (D-016). Every `_s` column is seconds. Every `_bytes` column",
        'is bytes (D-003). NULL means what the "NULL means" column says (plans/tables/README.md',
        "§7). It is never a magic number. The design behind each table is its file in",
        "`plans/tables/`.",
        "",
        "## Tables",
        "",
        *render_table_index(tables),
    ]
    parts += ["", *render_views(views)]
    for table in tables:
        parts += ["", *render_table(table)]
    return "\n".join(parts) + "\n"


def render_table_index(tables: Sequence[Table]) -> list[str]:
    """Render the index of the tables: one row per table with its source, grain, key and parent.

    Args:
        tables: the tables.

    Returns:
        The markdown table's lines.
    """
    lines = [
        "| Table | Source | Grain | Key within a file | Shape | Parent |",
        "|---|---|---|---|---|---|",
    ]
    for table in tables:
        lines.append(
            f"| `{table.name}` | `{table.source}` | {table.grain} | "
            f"{', '.join(f'`{k}`' for k in table.key)} | {table.shape or '—'} | "
            f"{f'`{table.parent.name}`' if table.parent else '—'} |"
        )
    return lines


def render_views(views: Sequence[View]) -> list[str]:
    """Render the views section: the rule once, then one row per view.

    Args:
        views: the views.

    Returns:
        The section's lines.
    """
    lines = [
        "## Views",
        "",
        "A view selects rows of exactly one `core` table, adds no column and computes nothing",
        "(plans/tables/views.md). A file is *usable* when its `meta.source_file` row has",
        "`ingest_status` `ok` or `partial` and `exit_status` 0. The *newest* file is the one",
        "with the greatest `captured_at`, then the greatest `file_id`. `latest_<table>` takes",
        "every row of each cluster's newest usable file of the table's source. The dedup views",
        "take, for each key, the row from the newest usable file that holds it (D-025). Each",
        "view has the columns of its table, unchanged.",
        "",
        *render_view_index(views),
    ]
    return lines


def render_view_index(views: Sequence[View]) -> list[str]:
    """Render the index of the views: one row per view with its base table, grain and key.

    Args:
        views: the views.

    Returns:
        The markdown table's lines.
    """
    lines = ["| View | Reads | Grain | Key |", "|---|---|---|---|"]
    for view in views:
        lines.append(
            f"| `{view.name}` | `{view.base.name}` | {view.grain} | "
            f"{', '.join(f'`{k}`' for k in view.key)} |"
        )
    return lines


def render_issues_doc() -> str:
    """Render the issue-code document from ``issues.py``.

    Returns:
        The document, as markdown.
    """
    lines = [
        "# Issue codes",
        "",
        "Generated from `slurmsnap_ingest/issues.py` by",
        "`python -m slurmsnap_ingest.store.ddl --issues-doc docs/issues.md`. Do not edit by hand.",
        "",
        "Everything odd that the tool meets becomes one row of `meta.parse_issue`, with one of",
        "these codes, the file and position concerned, what was seen, and what the tool did",
        "(AGENTS.md §3.1). An `error` makes the file `partial`; a `warning` or `info` does not.",
        "The views skip a file whose command exited non-zero (`nonzero_exit`) and a file whose",
        "transaction failed (`ingest_failed`).",
        "",
    ]
    lines += render_issue_rows()
    return "\n".join(lines) + "\n"


def render_issue_rows() -> list[str]:
    """Render the issue-code table: the header rows, then one row per code of ``ISSUE_CODES``.

    Returns:
        The table's lines. Both generated documents use it.
    """
    lines = [
        "| Code | Severity | Raised by | When | Action |",
        "|---|---|---|---|---|",
    ]
    for code in ISSUE_CODES.values():
        lines.append(
            f"| `{code.code}` | {code.severity} | {code.raised_by} | {code.when} | {code.action} |"
        )
    return lines


def render_table(table: Table) -> list[str]:
    """Render one table's section.

    Args:
        table: the table.

    Returns:
        The section's lines.
    """
    lines = [
        f"## `{table.name}`",
        "",
        table.description,
        "",
        f"- **Grain:** {table.grain}.",
        f"- **Key within a file:** `file_id` + {', '.join(f'`{k}`' for k in table.key)}.",
        f"- **Source:** `{table.source}`.",
    ]
    if table.parent:
        lines.append(f"- **Parent:** `{table.parent.name}`.")
    if table.shape:
        lines.append(f"- **Shape:** {table.shape} (`plans/tables/shapes/`).")
        kinds = [k for k in table.lists if k is not None]
        if kinds:
            lines.append(
                "- **Kinds:** "
                + ", ".join(f"`{k}` from `{table.lists[k].source}`" for k in kinds)
                + "."
            )
        else:
            (only,) = table.lists.values()
            lines.append(f"- **From:** `{only.source}`.")
    if table.raw_only:
        lines.append(
            "- **Raw-only fields:** "
            + ", ".join(f"`{r.source}` ({r.reason})" for r in table.raw_only)
            + "."
        )
    lines += [
        "",
        "| Column | Type | Null? | Source | Unit | NULL means | Description |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [render_column(column) for column in table.columns]
    return lines


def render_column(column: Column) -> str:
    """Render one column as a table row.

    Args:
        column: the column.

    Returns:
        The markdown row.
    """
    source = f"`{column.source}`" if column.source else column.source_kind
    description = column.description
    if column.enum_values:
        description += " Values: " + ", ".join(f"`{v}`" for v in column.enum_values) + "."
    if column.paired_with:
        description += f" Paired with `{column.paired_with}`."
    if column.optional:
        description += " Optional: printed only when set."
    if column.multiline:
        description += " May hold a newline."
    return (
        f"| `{column.name}` | `{column.type}` | {'yes' if column.nullable else 'no'} | {source} | "
        f"{column.unit or '—'} | {column.null_means or '—'} | {description} |"
    )
