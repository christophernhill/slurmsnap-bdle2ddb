"""Assembles ``docs/STORE_CONTENTS.md``, the document that travels with a store to downstream.

The downstream project has a store and this one document, not this repository. So the document
is self-contained, and every fact in it has one home: the hand-written prose parts in
``docs/store_contents/``, or code the renderer reads (the ``Table`` declarations, the views, the
issue codes, the recipes, the convention constants of ``columns.py``, the migrated store's
comments, and a committed ``describe --json`` output of the example store).

A part is a markdown file. Where it needs generated text it holds a marker line,
``<!-- generated: <name> -->``, alone on the line. The renderer replaces each marker with its
block, and refuses a marker it does not know, a block placed twice, or a block never placed.
Other HTML comments are notes for this repository's reader and are stripped.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb

from slurmsnap_common.store import (
    CORE,
    LATEST_VIEW_PREFIX,
    META,
    RAW,
    SACCT_JOB_DEDUP_VIEW,
    SACCT_STEP_DEDUP_VIEW,
    SCHEMA_VERSION,
    SCHEMA_VERSION_TABLE,
    StoreLockedError,
    StoreVersionMismatchError,
)
from slurmsnap_ingest.columns import (
    NULL_PHRASE_JOINER,
    NULL_PHRASES,
    SHAPES,
    SHARED_COLUMNS,
    SUFFIX_TYPES,
    Table,
)
from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.recipes import RECIPES
from slurmsnap_ingest.store.schema_doc import (
    render_issue_rows,
    render_table,
    render_table_index,
    render_view_index,
)
from slurmsnap_ingest.store.views import View

#: The directory of hand-written parts, next to the assembled document.
PARTS_DIR_NAME = "store_contents"

#: The committed ``describe --json`` output of the example store, in the parts directory.
EXAMPLE_STORE_JSON_NAME = "example_store.json"

#: The command that regenerates the document, printed in its preface.
REGENERATE_COMMAND = (
    "uv run python -m slurmsnap_ingest.store.ddl --store-contents docs/STORE_CONTENTS.md"
)

MARKER = re.compile(r"^<!-- generated: ([a-z_]+) -->$")
HTML_COMMENT = re.compile(r"^<!--.*-->$")


def render_store_contents(
    parts_dir: Path, example_store_json: Path, tables: Sequence[Table], views: Sequence[View]
) -> str:
    """Assemble the document from the parts and the generated blocks.

    Args:
        parts_dir: the directory of ``NN_*.md`` parts, read in name order.
        example_store_json: the ``describe --json`` output of the example store.
        tables: the declared ``core`` tables.
        views: the declared views.

    Returns:
        The document, as markdown.

    Raises:
        ValueError: a part holds a marker no block has, a block is placed twice, or a block is
            never placed.
    """
    blocks = generated_blocks(tables, views, example_store_json)
    used: set[str] = set()
    rendered = [replace_markers(part, blocks, used) for part in read_parts(parts_dir)]
    unused = sorted(set(blocks) - used)
    if unused:
        raise ValueError(f"generated blocks placed by no part: {unused}")
    return "\n\n".join(text.strip("\n") for text in rendered) + "\n"


def read_parts(parts_dir: Path) -> list[str]:
    """Read the hand-written parts in file-name order.

    Args:
        parts_dir: the directory.

    Returns:
        The parts' texts.

    Raises:
        ValueError: the directory has no ``.md`` file.
    """
    paths = sorted(parts_dir.glob("*.md"))
    if not paths:
        raise ValueError(f"no parts in {parts_dir}")
    return [path.read_text(encoding="utf-8") for path in paths]


def replace_markers(text: str, blocks: Mapping[str, Sequence[str]], used: set[str]) -> str:
    """Replace each marker line of a part with its block, and drop the repo-only comments.

    Args:
        text: the part.
        blocks: block name → lines.
        used: the names placed so far; updated in place.

    Returns:
        The part with its markers replaced.

    Raises:
        ValueError: a marker names no block, or names a block already placed.
    """
    out: list[str] = []
    for line in text.split("\n"):
        match = MARKER.match(line)
        if match:
            name = match.group(1)
            if name not in blocks:
                raise ValueError(f"no generated block named {name!r}")
            if name in used:
                raise ValueError(f"generated block {name!r} is placed twice")
            used.add(name)
            out.extend(blocks[name])
        elif HTML_COMMENT.match(line):
            continue
        else:
            out.append(line)
    return "\n".join(out)


def generated_blocks(
    tables: Sequence[Table], views: Sequence[View], example_store_json: Path
) -> dict[str, list[str]]:
    """Build every generated block.

    Args:
        tables: the declared ``core`` tables.
        views: the declared views.
        example_store_json: the ``describe --json`` output of the example store.

    Returns:
        Block name → lines.
    """
    renderers: dict[str, Callable[[], list[str]]] = {
        "preface": render_preface,
        "store_contract": render_store_contract,
        "suffixes": render_suffixes,
        "units": lambda: render_units(tables),
        "null_phrases": render_null_phrases,
        "shapes": lambda: render_shapes(tables),
        "shared_columns": lambda: render_shared_columns(tables),
        "parent_keys": lambda: render_parent_keys(tables),
        "tables_by_source": lambda: render_tables_by_source(tables),
        "views": lambda: render_view_index(views),
        "issue_codes": render_issue_rows,
        "recipes": render_recipes,
        "example_store": lambda: render_example_store(example_store_json),
        "core_schema": lambda: render_core_schema(tables),
        "meta_raw_reference": render_meta_raw_reference,
    }
    return {name: render() for name, render in renderers.items()}


def render_preface() -> list[str]:
    """Render the preface: what the document is and which schema version it describes.

    Returns:
        The lines.
    """
    major, minor = SCHEMA_VERSION
    return [
        f"This document describes a slurmsnap store at schema version **{major}.{minor}**. It is",
        "generated from the code that writes the store and from hand-written parts, by",
        f"`{REGENERATE_COMMAND}`. Do not edit it by hand; it travels with the store.",
    ]


def render_store_contract() -> list[str]:
    """Render the names and numbers a client needs to open a store.

    Returns:
        The lines: a table of the constants, then the version-check query.
    """
    major, minor = SCHEMA_VERSION
    rows = [
        ("schema version", f"`{major}.{minor}`: major `{major}` is the contract"),
        ("schemas", f"`{META}`, `{RAW}`, `{CORE}`"),
        ("version table", f"`{SCHEMA_VERSION_TABLE}`, one row per applied migration"),
        ("view of a table's newest file", f"`{CORE}.{LATEST_VIEW_PREFIX}<table>`"),
        ("dedup views", f"`{SACCT_JOB_DEDUP_VIEW}`, `{SACCT_STEP_DEDUP_VIEW}`"),
        (
            "`open_store()` errors",
            f"`{StoreVersionMismatchError.__name__}`, `{StoreLockedError.__name__}`",
        ),
    ]
    lines = ["| Name | Value |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows]
    lines += [
        "",
        "The version check, in SQL:",
        "",
        "```sql",
        f"SELECT major, minor FROM {SCHEMA_VERSION_TABLE} ORDER BY major DESC, minor DESC LIMIT 1;",
        f"-- major must be {major}; a greater minor only adds tables or columns",
        "```",
    ]
    return lines


def render_suffixes() -> list[str]:
    """Render the column suffixes with their types and meanings.

    Returns:
        The markdown table's lines.
    """
    lines = ["| Suffix | Type | Meaning |", "|---|---|---|"]
    for suffix, (types, meaning) in SUFFIX_TYPES.items():
        lines.append(f"| `{suffix}` | {' or '.join(f'`{t}`' for t in types)} | {meaning} |")
    return lines


def render_units(tables: Sequence[Table]) -> list[str]:
    """Render the units the ``core`` columns use, with how many columns use each.

    Args:
        tables: the declared tables.

    Returns:
        The markdown table's lines, then the TRES row units.
    """
    counts: dict[str, int] = {}
    for table in tables:
        for column in table.columns:
            if column.unit:
                counts[column.unit] = counts.get(column.unit, 0) + 1
    lines = ["| `unit` in the catalog | Columns | Meaning |", "|---|---|---|"]
    meanings = {
        "UTC": "a `TIMESTAMP` holding a UTC time with no zone",
        "seconds": "a duration",
        "bytes": "memory or disk, 1024-based",
        "count": "a number of things",
        "fraction": "a value in [0, 1]",
        "factor": "a multiplier",
        "joules": "energy",
        "watts": "power",
        "row": "each row carries its own `unit` column",
    }
    for unit, count in sorted(counts.items(), key=lambda item: -item[1]):
        lines.append(f"| `{unit}` | {count} | {meanings.get(unit, '')} |")
    tres_units = next(
        column.enum_values
        for table in tables
        for column in table.columns
        if table.shape == "tres" and column.name == "unit" and column.enum_values
    )
    lines += [
        "",
        "A TRES row's `unit` is one of: " + ", ".join(f"`{u}`" for u in tres_units) + ".",
    ]
    return lines


def render_null_phrases() -> list[str]:
    """Render the NULL phrases: what each means.

    Returns:
        The markdown table's lines.
    """
    lines = ["| `null_means` phrase | When a value is NULL for this reason |", "|---|---|"]
    lines += [f"| `{phrase}` | {when} |" for phrase, when in NULL_PHRASES.items()]
    lines.append("")
    lines.append(
        f"A column that can be NULL for several reasons joins the phrases with"
        f" `{NULL_PHRASE_JOINER.strip()}`."
    )
    return lines


def render_shapes(tables: Sequence[Table]) -> list[str]:
    """Render the child-table shapes: which tables use each, with their ``kind`` values.

    Args:
        tables: the declared tables.

    Returns:
        The markdown table's lines.
    """
    lines = ["| Shape | Child table | `kind` values (source field) |", "|---|---|---|"]
    for shape in SHAPES:
        for table in tables:
            if table.shape != shape:
                continue
            kinds = ", ".join(
                f"`{kind}` ({source.source})" if kind else f"one list ({source.source})"
                for kind, source in table.lists.items()
            )
            lines.append(f"| {shape} | `{table.name}` | {kinds} |")
    return lines


def render_shared_columns(tables: Sequence[Table]) -> list[str]:
    """Render the shared columns: name, type, meaning, and how many tables have each.

    Args:
        tables: the declared tables.

    Returns:
        The markdown table's lines.
    """
    lines = ["| Column | Type | Meaning | Tables |", "|---|---|---|---|"]
    for name, shared in SHARED_COLUMNS.items():
        count = sum(1 for table in tables if any(c.name == name for c in table.columns))
        lines.append(f"| `{name}` | `{shared.type}` | {shared.meaning} | {count} |")
    return lines


def render_parent_keys(tables: Sequence[Table]) -> list[str]:
    """Render the parent tables with their source, grain and key.

    Args:
        tables: the declared tables.

    Returns:
        The markdown table's lines.
    """
    lines = ["| Table | Source | One row per | Key within a file |", "|---|---|---|---|"]
    for table in tables:
        if table.parent is None:
            key = ", ".join(f"`{k}`" for k in table.key)
            lines.append(f"| `{table.name}` | `{table.source}` | {table.grain} | {key} |")
    return lines


def render_tables_by_source(tables: Sequence[Table]) -> list[str]:
    """Render, per source, its tables with grain, key, shape and kinds.

    Args:
        tables: the declared tables.

    Returns:
        The lines: one small table per source.
    """
    lines: list[str] = []
    for source in dict.fromkeys(table.source for table in tables):
        lines += [
            f"**`{source}`**",
            "",
            "| Table | One row per | Key within a file | Shape | `kind` values |",
            "|---|---|---|---|---|",
        ]
        for table in tables:
            if table.source != source:
                continue
            kinds = ", ".join(f"`{k}`" for k in table.lists if k) or "—"
            key = ", ".join(f"`{k}`" for k in table.key)
            lines.append(
                f"| `{table.name}` | {table.grain} | {key} | {table.shape or '—'} | {kinds} |"
            )
        lines.append("")
    return lines[:-1]


def render_recipes() -> list[str]:
    """Render the recipes: title, question, SQL and what it shows.

    Returns:
        The lines.
    """
    lines: list[str] = []
    for number, recipe in enumerate(RECIPES, 1):
        lines += [
            f"### {number}. {recipe.title}",
            "",
            recipe.question,
            "",
            "```sql",
            *recipe.sql.split("\n"),
            "```",
            "",
            recipe.shows,
            "",
        ]
    return lines[:-1]


def render_example_store(path: Path) -> list[str]:
    """Render what the example store holds, from the committed ``describe --json`` output.

    Args:
        path: the JSON file.

    Returns:
        The lines: the bundle, the clusters and Slurm versions, the files per source, the
        issues, and the row count of every table. The origin path and the schema version are
        left out: the first is local, the second is the preface's.
    """
    info: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    lines: list[str] = []
    for bundle in info["bundles"]:
        lines.append(
            f"- **Bundle** `{bundle['name']}`, status `{bundle['status']}`, {bundle['files']} "
            f"files captured from {bundle['first_captured_at']} to {bundle['last_captured_at']}."
        )
    lines.append("- **Clusters:** " + ", ".join(f"`{c}`" for c in info["clusters"]) + ".")
    lines.append(
        "- **Slurm versions:** " + ", ".join(f"`{v}`" for v in info["slurm_versions"]) + "."
    )
    issues = info["issues"]
    lines.append(
        "- **Issues:** "
        + (", ".join(f"`{code}` {n}" for code, n in issues.items()) if issues else "none")
        + "."
    )
    lines += ["", "| Source | Files | Captured | Statuses |", "|---|---|---|---|"]
    for entry in info["files"]:
        statuses = ", ".join(f"`{s}` {n}" for s, n in entry["statuses"].items())
        lines.append(
            f"| `{entry['source']}` | {entry['files']} | {entry['first_captured_at']} to "
            f"{entry['last_captured_at']} | {statuses} |"
        )
    lines += ["", "| Table | Rows |", "|---|---|"]
    lines += [f"| `{table}` | {count:,} |" for table, count in info["rows"].items()]
    return lines


def render_core_schema(tables: Sequence[Table]) -> list[str]:
    """Render the full ``core`` schema: the index, then one section per table.

    Args:
        tables: the declared tables.

    Returns:
        The lines.
    """
    lines = render_table_index(tables)
    for table in tables:
        lines += ["", *_demote(render_table(table))]
    return lines


def render_meta_raw_reference() -> list[str]:
    """Render every fixed ``meta`` and ``raw`` table from a migrated store's comments.

    Returns:
        The lines: per table, its comment, then its columns with type, nullability and comment.
    """
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    tables = connection.execute(
        "SELECT schema_name, table_name, comment FROM duckdb_tables() "
        "WHERE schema_name IN (?, ?) ORDER BY schema_name DESC, table_name",
        [META, RAW],
    ).fetchall()
    lines: list[str] = []
    for schema, name, comment in tables:
        columns = connection.execute(
            "SELECT column_name, data_type, is_nullable, comment FROM duckdb_columns() "
            "WHERE schema_name = ? AND table_name = ? ORDER BY column_index",
            [schema, name],
        ).fetchall()
        lines += [
            f"### `{schema}.{name}`",
            "",
            comment or "",
            "",
            "| Column | Type | Null? | Meaning |",
            "|---|---|---|---|",
        ]
        for column_name, data_type, nullable, column_comment in columns:
            lines.append(
                f"| `{column_name}` | `{data_type}` | {'yes' if nullable else 'no'} | "
                f"{column_comment or ''} |"
            )
        lines.append("")
    connection.close()
    return lines[:-1]


def _demote(lines: Iterable[str]) -> list[str]:
    """Push a section's headings one level down, so a table section sits under an appendix.

    Args:
        lines: the section's lines.

    Returns:
        The lines, with ``## `` headings turned into ``### ``.
    """
    return [f"#{line}" if line.startswith("## ") else line for line in lines]
