# meta

> Since migration 0008 (schema 1.7, 2026-11-20) every column of these tables carries its
> meaning as a DuckDB comment, read back by `docs/STORE_CONTENTS.md` Appendix C. The column
> tables below are the design; the comments are what a client reads.

**Layer:** meta · **Added in schema version:** 1.0

The `meta` schema is the store's provenance and self-description: which runs of the tool read
which bundles, which snapshot files came out of them, what each file's header said, which
fields, keys and paths each file had, what was odd about it, and what every `core` table and
column means. It holds no Slurm value. `AGENTS.md` §5.1–§5.2 is the specification; this file
gives each table its columns, keys, invariants and example.

- **Written by** the ingest tool only: `bundle.py`, `header.py`, the body readers and the
  writer fill the per-run tables; the migrations fill `schema_version`, `column_catalog` and
  `table_catalog` (`../implementation-plan.md` §2.3, §4.3, §8.2).
- **Read by** downstream through `open_store()` (`../implementation-plan.md` §8.9), by the
  `describe` command, and by the views, which choose each cluster's newest usable file from
  `source_file` (`views.md`). `meta` is stable: downstream may rely on every column here
  (`AGENTS.md` §3.2).
- **Ids** (`run_id`, `bundle_id`, `file_id`, `issue_id`) are `BIGINT`s from DuckDB sequences,
  assigned on insert and never reused (`../implementation-plan.md` §8.1).
- **Times** are `TIMESTAMP` holding UTC, suffix `_at` (D-016). The ones copied from a header
  (`captured_at`) are the header's value; the ones the tool sets (`started_at`, `applied_at`)
  are its own clock, in UTC.
- **Types** come from README §2, names from README §3. The "Filled from" column of each column
  table names the code that sets the value: an interface field of `../implementation-plan.md`
  §3 (`SnapshotFile.sha256`, `Header.captured`), a header key (`# exit:`), the writer, or a
  migration.

The ten tables and their links:

```
ingest_run ─1:n─ bundle ─1:n─ bundle_file ─n:1─ source_file ─1:n─ header_line
    │                                               │        ─1:n─ source_field
    │                                               │        ─1:n─ parse_issue
    ├─1:n─ source_file (run_id: the run that wrote the file)
    └─1:n─ parse_issue (run_id; file_id is NULL for ignored_file and tmp_file)
                                                    ▲
                      every core and raw row ── file_id

schema_version ─1:n─ table_catalog ─1:n─ column_catalog
   (migration)                        (table_name)
```

The sections below follow README §14.1 once per table, without §14 (no `meta` table has
children). "Sources", "Paired columns" and "Raw-only fields" are "none" throughout, because
these tables are filled by the tool's own code, not by Slurm fields; they are kept so that
every table file has the same headings.

## meta.schema_version

### 1. Purpose

One row per migration applied to this store. The newest row is the store's version;
`open_store()` compares its `major` with the code's and refuses the store when they differ
(`../implementation-plan.md` §8.3, §8.9).

### 2. Sources

none

### 3. Grain and keys

- **One row per:** applied migration.
- **Key:** (`major`, `minor`): the `version` of README §15. `migration` is unique too, because
  every migration sets exactly one version.
- **Key across the store:** the same; this table has no `file_id`.

### 4. Relationships

- `column_catalog.migration` and `table_catalog.migration` → `migration`: the migration that
  added the column or table.
- The store's version is the row with the greatest (`major`, `minor`).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `major` | `BIGINT` | no | the migration | the major version after this migration (`AGENTS.md` §3.2) |
| `minor` | `BIGINT` | no | the migration | the minor version after this migration |
| `migration` | `VARCHAR` | no | the migration | the migration file's base name without `.sql`, e.g. `0001_create_schemas` (`../implementation-plan.md` §8.2) |
| `applied_at` | `TIMESTAMP` | no | the writer's clock, UTC | when the migration was applied to this store |
| `note` | `VARCHAR` | yes | the migration | one line on what the migration did; NULL when the migration says nothing |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

none. A version mismatch is not an issue in the store: the store is refused before anything
is written (`StoreVersionMismatch`, exit 3).

### 9. Example

A store on which two migrations have run. There is no snapshot input; the `expect` is what the
migrations insert.

```json
{
  "input": {"migrations": ["0001_create_schemas", "0002_core_scontrol_reservation"]},
  "expect": {
    "meta.schema_version": [
      {"major": 1, "minor": 0, "migration": "0001_create_schemas"},
      {"major": 1, "minor": 1, "migration": "0002_core_scontrol_reservation"}
    ]
  }
}
```

### 10. Invariants

- (`major`, `minor`) is unique; `migration` is unique.
- Rows ordered by `migration` are ordered by (`major`, `minor`), and (`major`, `minor`) never
  decreases.
- The greatest (`major`, `minor`) equals `slurmsnap_common.store.SCHEMA_VERSION` after
  `ingest` opens the store for writing.
- Applying every migration to an empty database gives one row per migration file
  (`../implementation-plan.md` §12.5).

### 11. Checked on

Not applicable: no Slurm input.

### 12. TO VERIFY

- README §15 names this table's key `version`. This file reads that as (`major`, `minor`). The
  consistency pass settles the index's wording.

### 13. Changes

- **1.0:** first version.

## meta.ingest_run

### 1. Purpose

One row per run of `slurmsnap-ingest ingest` or `rebuild` on this store: when it started and
finished, which code ran, with what arguments, and how it ended. Every file and issue the run
wrote points back to it, so "what did last night's run do" is one join.

### 2. Sources

none

### 3. Grain and keys

- **One row per:** run of the tool that opens the store for writing. `check` runs against an
  in-memory store and leaves nothing behind (`../implementation-plan.md` §10).
- **Key:** `run_id`.

### 4. Relationships

- `source_file.run_id`, `bundle_file.run_id` and `parse_issue.run_id` → `run_id`.
- **Counts per run are derived, not stored** (`../../docs/engineering-standards.md` §1):
  files by status from `source_file` grouped by `run_id` and `ingest_status`; duplicates,
  ignored and `.tmp` files from `parse_issue` grouped by `run_id` and `code`. `describe` makes
  these queries.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `run_id` | `BIGINT` | no | sequence `meta.seq_run_id` | key |
| `started_at` | `TIMESTAMP` | no | the writer's clock, UTC | when the store was opened for writing |
| `finished_at` | `TIMESTAMP` | yes | the writer's clock, UTC | when the run ended; NULL while it runs, and left NULL when the process died |
| `tool_version` | `VARCHAR` | no | the `slurmsnap-ingest` package version | the code that ran |
| `subcommand` | `VARCHAR` | no | the CLI | `ingest` or `rebuild` |
| `arguments` | `VARCHAR` | no | the CLI | the command-line arguments after the subcommand, shell-quoted and joined by one space, so that the line can be pasted. Paths appear as the user typed them |
| `outcome` | `VARCHAR` | no | the writer | `running` while the run is on; then `ok` (exit status 0), `errors` (a `failed` file, or error-severity issues) or `aborted` (an exception escaped the per-file handling; the run stopped early). `errors` and `aborted` both give exit status 1 (`../implementation-plan.md` §10). A row left at `running` means the process died |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

none of its own. The issues a run raises are in `parse_issue` with its `run_id`.

### 9. Example

```json
{
  "input": {"command": "slurmsnap-ingest ingest --store demo.duckdb /data/snapshots/demo-20270115.tgz"},
  "expect": {
    "meta.ingest_run": [
      {"run_id": 1, "subcommand": "ingest",
       "arguments": "--store demo.duckdb /data/snapshots/demo-20270115.tgz",
       "outcome": "ok"}
    ]
  }
}
```

### 10. Invariants

- `run_id` is unique.
- `finished_at` ≥ `started_at` when set; `finished_at` is NULL exactly when `outcome` is
  `running`, except for a run whose process died.
- `outcome` is `errors` exactly when a `source_file` of this run is `failed` or a
  `parse_issue` of this run has severity `error` (`../implementation-plan.md` §10).
- Running `ingest` twice on the same bundle adds a second row, and the second run writes no
  `source_file` row: only `bundle_file` links and `duplicate_file` issues
  (`../implementation-plan.md` §12.4).

### 11. Checked on

Not applicable.

### 12. TO VERIFY

none

### 13. Changes

- **1.0:** first version.

## meta.bundle

### 1. Purpose

One row per bundle the store has read: a named group of snapshot files from one directory or
archive (`AGENTS.md` §3.1, §4.1). Downstream uses it to pick the files captured together, and
`describe` lists it.

### 2. Sources

none

### 3. Grain and keys

- **One row per:** bundle, identified by (`name`, `origin`) (`../implementation-plan.md` §8.1).
  The same origin ingested again is the same bundle; the same name from another origin is
  another bundle.
- **Key:** `bundle_id`; (`name`, `origin`) is unique.

### 4. Relationships

- `bundle_file.bundle_id` → `bundle_id`; through it, the bundle's files in `source_file`.
- `parse_issue.bundle_id` → `bundle_id`, for the issues raised while reading this bundle,
  including the ones with no file (`ignored_file`, `tmp_file`).
- A store holds one bundle (D-028), so this table has one row; `bundle_file` links its files.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `bundle_id` | `BIGINT` | no | sequence `meta.seq_bundle_id` | key |
| `name` | `VARCHAR` | no | `--bundle-name`, else `bundle.py` | the bundle's name: the directory's or archive's base name without `.tgz` or `.tar.gz`; for a single file, the file's name without `.txt.gz` |
| `origin` | `VARCHAR` | no | `bundle.py` | the directory, archive or file path as given on the command line |
| `first_captured_at` | `TIMESTAMP` | yes | the writer, from `source_file.captured_at` | the earliest `captured_at` of the bundle's files, kept because `describe` and the views ask for it; NULL while no file is linked |
| `last_captured_at` | `TIMESTAMP` | yes | the writer | the latest `captured_at` of the bundle's files; NULL as above |
| `status` | `VARCHAR` | no | the writer | `ingesting` while a run reads the bundle; then `ok`, or `partial` when any of its files is `failed` (`AGENTS.md` §5.7). Recomputed at the end of every run that touches the bundle. A row left at `ingesting` means the process died |

The first and last times and the status restate facts that `source_file` holds, as
`AGENTS.md` §5.2 asks; the invariants in §10 keep them equal.

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

none of its own. `ignored_file` and `tmp_file` (`../implementation-plan.md` §6.1) are raised
while a bundle is listed and carry its `bundle_id`.

### 9. Example

An archive with two files, both ingested.

```json
{
  "input": {
    "bundle": {"origin": "/data/snapshots/demo-20270115.tgz",
               "files": ["squeue-20270115T080000Z.txt.gz", "sprio-20270115T080005Z.txt.gz"]}
  },
  "expect": {
    "meta.bundle": [
      {"bundle_id": 1, "name": "demo-20270115", "origin": "/data/snapshots/demo-20270115.tgz",
       "first_captured_at": "2027-01-15T08:00:00Z", "last_captured_at": "2027-01-15T08:00:05Z",
       "status": "ok"}
    ],
    "meta.bundle_file": [
      {"bundle_id": 1, "file_id": 1, "run_id": 1},
      {"bundle_id": 1, "file_id": 2, "run_id": 1}
    ]
  }
}
```

### 10. Invariants

- `bundle_id` is unique; (`name`, `origin`) is unique.
- `first_captured_at` and `last_captured_at` equal the minimum and maximum `captured_at` over
  the bundle's `source_file` rows, after every committed run.
- `status` is `partial` exactly when one of the bundle's files has `ingest_status = 'failed'`,
  after every committed run.
- Ingesting the example bundle gives one bundle with 11 files and the window
  2026-11-14T03:46:58Z to 03:47:17Z *(example)*.

### 11. Checked on

Not applicable.

### 12. TO VERIFY

- `--bundle-name` with several `BUNDLE` arguments is a usage error (settled in M1,
  `../implementation-plan.md` §10); one bundle per `BUNDLE` argument.
- A single `*.txt.gz` argument becomes a bundle of one file, named after the file. Whether a
  later ingest of that file's directory should fold it into the directory's bundle is open; as
  specified, the file is then linked to both.

### 13. Changes

- **1.0:** first version.

## meta.bundle_file

### 1. Purpose

The link between a bundle and a file. A store holds one bundle (D-028), so the link is 1:1 in
practice; the table stays because `meta` is the same for every store.

### 2. Sources

none

### 3. Grain and keys

- **One row per:** (bundle, file) pair.
- **Key:** (`bundle_id`, `file_id`).

### 4. Relationships

- `bundle_id` → `bundle.bundle_id`; `file_id` → `source_file.file_id`; `run_id` →
  `ingest_run.run_id`.
- Whether a link was made for a file that was already in the store is in `parse_issue`:
  code `duplicate_file`, with this `file_id` and `bundle_id`.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `bundle_id` | `BIGINT` | no | the writer | the bundle |
| `file_id` | `BIGINT` | no | the writer | the file |
| `run_id` | `BIGINT` | no | the writer | the run that made the link |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

| Code | When |
|---|---|
| `duplicate_file` | the file's SHA-256 is already in `source_file`; only this link is written (`../implementation-plan.md` §8.4) |

### 9. Example

See `meta.bundle` §9: the two links of a two-file bundle.

### 10. Invariants

- (`bundle_id`, `file_id`) is unique.
- Every `source_file` row has at least one link, except the rows a `rebuild` touches, which
  keep their existing links.
- Ingesting the same bundle twice adds no link and one `duplicate_file` issue per file
  (`../implementation-plan.md` §12.4). A different bundle is refused (D-028).

### 11. Checked on

Not applicable.

### 12. TO VERIFY

none

### 13. Changes

- **1.0:** first version.

## meta.source_file

### 1. Purpose

One row per snapshot file the store has read: its identity, the header values every file
has, its sizes and count, and how its ingest ended. Every `core` and `raw` row carries its
`file_id`, so this table is the join target of all provenance (README §6), and the views pick
each cluster's newest usable file from it (`../implementation-plan.md` §9).

### 2. Sources

none of Slurm's. The values come from the file's name and bytes (`bundle.py`), its header block
(`header.py`; `AGENTS.md` §4.2) and, for JSON files, the document's `meta.plugin.data_parser`
(`AGENTS.md` §4.6).

### 3. Grain and keys

- **One row per:** snapshot file, identified by the SHA-256 of its compressed bytes
  (`AGENTS.md` §4.1).
- **Key:** `file_id`; `sha256` is unique.

### 4. Relationships

- `run_id` → `ingest_run.run_id`: the run that wrote the row (or rewrote it, §12).
- `bundle_file.file_id`, `header_line.file_id`, `source_field.file_id`,
  `parse_issue.file_id` → `file_id`.
- Every `core` and `raw` table's `file_id` → `file_id`; the `core` rows copy `captured_at`
  and `cluster` from here (README §6).
- The `latest_<table>` views (`views.md`) partition on `cluster`, the post-fallback value, and
  choose the newest file with `ingest_status IN ('ok', 'partial')` and `exit_status = 0`.
- **Only the header keys every file has** become columns here: `captured`, `host`,
  `cluster`, `slurm`, `command`, `format`, `exit`, plus `warning`, which any script may write.
  The source-specific keys (`times`, `separators`, `window`, `records`, `names`, `blanked`,
  `translated`) and any unknown key stay in `header_line`, where a source module reads them
  (`core.sprio_priority.md` for `# names:` and `# blanked:`, `core.sacct_job.md` for
  `# window:`). This keeps `meta` source-agnostic (D-012).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | sequence `meta.seq_file_id` | key |
| `run_id` | `BIGINT` | no | the writer | the run that wrote the row |
| `file_name` | `VARCHAR` | no | `SnapshotFile.name` | the base name, `<source>-<stamp>.txt.gz` |
| `origin` | `VARCHAR` | no | `SnapshotFile.origin` | where the bytes were first read: a directory path, `<archive>!<member>`, or a file path |
| `source` | `VARCHAR` | no | `SnapshotFile.source` | the source part of the name: `squeue`, `scontrol-node`, … |
| `stamp` | `VARCHAR` | no | `SnapshotFile.stamp` | the stamp part of the name, `YYYYMMDDTHHMMSSZ`; checked against `captured_at` (`stamp_mismatch`) |
| `captured_at` | `TIMESTAMP` | yes | `Header.captured` (`# captured:`) | the capture time, UTC; authoritative over `stamp`. NULL only on a `failed` file whose header could not be read, as are the next header columns |
| `host` | `VARCHAR` | yes | `Header.host` (`# host:`) | the host the script ran on |
| `cluster` | `VARCHAR` | yes | the writer, by the fallback rule of `../implementation-plan.md` §8.5 | the cluster name. It differs from the `# cluster:` line only when that line was empty and a fallback supplied it; the printed line is in `header_line`. NULL after `missing_cluster` |
| `slurm_version` | `VARCHAR` | yes | `Header.slurm` (`# slurm:`) | the value as printed, e.g. `slurm 26.05.4` |
| `command` | `VARCHAR` | yes | `Header.command` (`# command:`) | the command line verbatim: the continuation lines' values (`header_line` §5) joined by `\n`. Never parsed or run. *multiline* |
| `format` | `VARCHAR` | yes | `Header.format` (`# format:`) | `records`, `text`, `json`, or whatever an unknown format printed (`unsupported_format`) |
| `data_parser` | `VARCHAR` | yes | `JsonDoc.data_parser` | the JSON document's `meta.plugin.data_parser`, e.g. `data_parser/v0.0.45`; NULL for a non-JSON file, or a JSON document without it |
| `exit_status` | `BIGINT` | yes | `Header.exit_status` (`# exit:`) | the Slurm command's exit status; NULL when the header has no `# exit:` line (`malformed_header`). Non-zero → `nonzero_exit` |
| `warning` | `VARCHAR` | yes | `Header.extra["warning"]` (`# warning:`) | the warning line's value; NULL when there is none. Present → `header_warning` |
| `sha256` | `VARCHAR` | no | `SnapshotFile.sha256` | the SHA-256 of the compressed bytes, 64 lowercase hex characters; unique |
| `compressed_bytes` | `BIGINT` | no | `SnapshotFile.compressed_size` | the file's size as stored |
| `decompressed_bytes` | `BIGINT` | no | `len(SnapshotFile.data)` | the size of header and body together |
| `item_count` | `BIGINT` | yes | the body reader | the body's units as the reader produced them: records (`raw.<source>` rows, after re-splitting, without the unsplittable stretches), objects (text; 1 for config) or items (`raw.json_item` rows). NULL when no body was read (`unsupported_format`, `failed`) |
| `ingest_status` | `VARCHAR` | no | the writer | `ok`; `partial` (committed, with error-severity issues); `unsupported` (an unknown `# format:`: `meta` only, `AGENTS.md` §3.1); `failed` (rolled back after an exception, recorded with `ingest_failed` in a second transaction). `ingesting` is set first and overwritten in the same transaction, so a committed store never shows it (`../implementation-plan.md` §2.3, §8.4) |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

The header and file-level codes of `../implementation-plan.md` §11, all with this `file_id`:

| Code | When |
|---|---|
| `stamp_mismatch` | `stamp` ≠ `captured_at` as a stamp; `captured_at` wins |
| `malformed_header` | a non-`#` line before any `# exit:`; `exit_status` NULL |
| `unknown_header_key` | a key not in the contract; kept in `header_line` |
| `missing_cluster` | `cluster` NULL after every fallback |
| `nonzero_exit` | `exit_status` ≠ 0; ingested, skipped by the views |
| `header_warning` | `warning` is set |
| `unsupported_format` | `format` unknown, or a JSON body without exactly one collection; `ingest_status` `unsupported`, `item_count` NULL |
| `ingest_failed` | an exception while writing the file; `ingest_status` `failed`, everything else rolled back |
| `unknown_source` | no source module for `source`; `meta` and `raw` only |
| `duplicate_file` | `sha256` seen before; no row is written (`bundle_file` §8) |

A file that `failed` gets a `source_file` row with whatever the stages before the failure
produced (at least name, source, stamp, sizes and `sha256`; the header columns when the header
parsed) and one `ingest_failed` issue, in a second transaction. The next ingest that meets the
file tries it again: the `file_id` is kept, and its `header_line`, `source_field` and
`parse_issue` rows are replaced (`../implementation-plan.md` §8.4).

### 9. Example

One synthetic records file with a warning.

```json
{
  "input": {
    "source": "sprio",
    "format": "records",
    "file_name": "sprio-20270115T080005Z.txt.gz",
    "header": {"captured": "2027-01-15T08:00:05Z", "host": "login-demo", "cluster": "demo",
               "slurm": "slurm 26.05.4", "exit": "0", "warning": "sprio printed nothing for %t"},
    "records": [{"%i": "1001", "%r": "cpu"}, {"%i": "1002", "%r": "cpu"}]
  },
  "expect": {
    "meta.source_file": [
      {"file_name": "sprio-20270115T080005Z.txt.gz", "source": "sprio",
       "stamp": "20270115T080005Z", "captured_at": "2027-01-15T08:00:05Z",
       "host": "login-demo", "cluster": "demo", "slurm_version": "slurm 26.05.4",
       "format": "records", "data_parser": null, "exit_status": 0,
       "warning": "sprio printed nothing for %t", "item_count": 2, "ingest_status": "ok"}
    ],
    "meta.parse_issue": [
      {"code": "header_warning", "severity": "warning", "position": null}
    ]
  }
}
```

The runnable cases are in `tests/reference_data/meta/` (D-018).

### 10. Invariants

- `file_id` is unique; `sha256` is unique.
- `file_name` = `source || '-' || stamp || '.txt.gz'`, and matches the pattern of `AGENTS.md`
  §4.1.
- `stamp` equals `captured_at` formatted as a stamp, or the file has a `stamp_mismatch` issue.
- `cluster` equals the `header_line` value for key `cluster`, or that value is empty.
- `exit_status` is NULL exactly when the file has a `malformed_header` issue; `exit_status` ≠ 0
  exactly when it has `nonzero_exit`; `warning` is set exactly when it has `header_warning`.
- `data_parser` is NULL for every non-JSON file.
- `item_count` equals the number of rows in `raw.<source>`, the number of distinct `object_no`
  in `raw.text_kv`, or the number of rows in `raw.json_item`, for this `file_id`.
- `ingest_status` is `partial` exactly when the file has an error-severity issue and is
  neither `unsupported` nor `failed`; `unsupported` exactly when it has `unsupported_format`;
  `failed` exactly when it has `ingest_failed`.
- A retried file keeps its `file_id`; its `run_id` and its `header_line`, `source_field` and
  `parse_issue` rows are those of the last run that wrote it.
- Every `core` row's `captured_at` and `cluster` equal this row's.
- **Counts on the example** *(example)*: 11 rows, one per source; every `exit_status` 0;
  `data_parser` `data_parser/v0.0.45` on the 3 JSON files; `item_count` as in the Bundle
  table of `../evidence/field-profiles.md`; every `ingest_status` `ok`.

### 11. Checked on

Slurm 26.05.4, data_parser/v0.0.45 *(example)*; the header keys of `../../../scripts/AGENTS.md`
§4.

### 12. TO VERIFY

- **`slurm_version` verbatim.** It keeps the leading word `slurm`. If downstream needs the bare
  version for comparison, a parsed column is a minor addition; nothing asks for it yet.

### 13. Changes

- **1.0:** first version.

## meta.header_line

### 1. Purpose

Every line of a file's header block, exactly, in order (`AGENTS.md` §4.2). It is the home of
the source-specific and unknown header keys, and together with `raw` it lets `rebuild` build a
`Header` again (`../implementation-plan.md` §8.6).

### 2. Sources

none of Slurm's; the header block, `../../../scripts/AGENTS.md` §4.

### 3. Grain and keys

- **One row per:** header line, including `# command:` and each of its continuation lines.
- **Key:** (`file_id`, `line_no`).

### 4. Relationships

- `file_id` → `source_file.file_id`.
- A source module reads its keys here: `WHERE file_id = ? AND key = 'names'`.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | the writer | the file |
| `line_no` | `BIGINT` | no | `HeaderLine.line_no` | 1-based line number in the decompressed file; the header starts at 1 |
| `key` | `VARCHAR` | yes | `HeaderLine.key` | the key of `# key: value`; NULL for a `#   …` continuation line of `# command:` |
| `value` | `VARCHAR` | no | `HeaderLine.value` | the text after `# key: `; `''` for `# command:` and for an empty `# cluster:`. For a continuation line, the line without the `#` and the three spaces the contract puts before the shell text |
| `text` | `VARCHAR` | no | `HeaderLine.text` | the line exactly, without its newline |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

| Code | When |
|---|---|
| `unknown_header_key` | `key` is not one of the contract's; the line is kept all the same |
| `malformed_header` | the header ends before a `# exit:` line; the rows stop at the last `#` line |

### 9. Example

The header of the `meta.source_file` example, with a two-line command.

```json
{
  "input": {
    "source": "sprio", "format": "records",
    "header": {"captured": "2027-01-15T08:00:05Z", "host": "login-demo", "cluster": "demo",
               "slurm": "slurm 26.05.4", "command": ["SLURM_TIME_FORMAT=%s \\", "sprio -h"],
               "exit": "0"},
    "records": []
  },
  "expect": {
    "meta.header_line": [
      {"line_no": 1, "key": "captured", "value": "2027-01-15T08:00:05Z",
       "text": "# captured: 2027-01-15T08:00:05Z"},
      {"line_no": 5, "key": "command", "value": "", "text": "# command:"},
      {"line_no": 6, "key": null, "value": "SLURM_TIME_FORMAT=%s \\",
       "text": "#   SLURM_TIME_FORMAT=%s \\"},
      {"line_no": 7, "key": null, "value": "sprio -h", "text": "#   sprio -h"},
      {"line_no": 8, "key": "format", "value": "records", "text": "# format: records"},
      {"line_no": 9, "key": "exit", "value": "0", "text": "# exit: 0"}
    ],
    "meta.source_file": [{"command": "SLURM_TIME_FORMAT=%s \\\nsprio -h"}]
  }
}
```

Lines 2–4 (`host`, `cluster`, `slurm`) are left out of the block.

### 10. Invariants

- (`file_id`, `line_no`) is unique, and the line numbers of one file run from 1 without gaps.
- Every `text` starts with `#`.
- `key` is NULL exactly for the lines that follow `# command:` up to the next keyed line.
- The last line of every file whose `exit_status` is set has `key = 'exit'`.
- `source_file.command` equals the NULL-key values of the file joined by `\n`.
- The typed columns of `source_file` equal the values here for keys `captured` (as a time),
  `host`, `slurm`, `format`, `exit` (as a number) and `warning`.
- **Counts on the example** *(example)*: every file has keys in the order of `AGENTS.md` §4.2.

### 11. Checked on

Slurm 26.05.4 *(example)*; the header keys of `../../../scripts/AGENTS.md` §4.

### 12. TO VERIFY

- Whether a continuation line can carry fewer than three spaces after `#`, which would change
  what `value` strips. Check the bash scripts' wrapping; `text` keeps the line whatever happens.
- `key`, `value` and `text` are unreserved words in DuckDB and need no quoting. M1 confirms it
  when the migration runs; if one does, the column is renamed before 1.0 is released.

### 13. Changes

- **1.0:** first version.

## meta.source_field

### 1. Purpose

Which fields, text keys or JSON paths each file had: the records header row, the keys seen in
the text objects, the leaf paths seen in the JSON items. It is how a reader discovers a new
Slurm release's fields (`AGENTS.md` §3.1, "Discover, don't assume"), and it gives sprio's
specifier titles.

### 2. Sources

none of Slurm's; the body readers.

### 3. Grain and keys

- **One row per:** distinct field, key or path, per file.
- **Key:** (`file_id`, `field_kind`, `name`).

### 4. Relationships

- `file_id` → `source_file.file_id`.
- (`field_kind`, `name`) matches `column_catalog` (`source_kind`, `source_field`) for the
  file's source, which tells whether a field reached `core`; the ones that did not have an
  `unmapped_field` issue, or a raw-only line in the source's table file.
- `raw.<source>` has a column per `name` of `field_kind = 'field'`.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | the writer | the file |
| `field_kind` | `VARCHAR` | no | the body reader | `field` (a records header-row name), `text_key` (a key of a text object or config setting) or `json_path` (a leaf path of a JSON item) |
| `name` | `VARCHAR` | no | `RecordsBody.header`; `TextPair.key`; the JSON reader | the name exactly as printed (`cpus-per-task`, `%A`, `AllocNode:Sid`), or the path in the notation of `../implementation-plan.md` §4.2 (`limits.max.tres.per.user[]`). For config, the form `core.scontrol_config.md` §5 uses for its source fields |
| `position` | `BIGINT` | no | the body reader | 1-based: the field's place in the header row; for keys and paths, the order of first appearance in the body |
| `title` | `VARCHAR` | yes | `Header.extra["names"]` (`# names:`) | sprio's title for the specifier (`%A` → `AGE`); NULL for every other source |

`name` is the field exactly as printed, even where the `raw` column is spelt differently
(sprio's `%A` becomes `"%A_upper"`, D-024); that spelling rule lives in the writer.

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

None of its own. The source module compares this table's content with its declarations and
raises `unmapped_field` and `missing_field`; `blanked_field` applies to sprio specifiers on
`# blanked:` (`../implementation-plan.md` §11).

### 9. Example

The `meta.header_line` example's file, with `# names: %i=JOBID %r=PARTITION`.

```json
{
  "input": {
    "source": "sprio", "format": "records",
    "header": {"captured": "2027-01-15T08:00:05Z", "cluster": "demo",
               "names": "%i=JOBID %r=PARTITION"},
    "records": [{"%i": "1001", "%r": "cpu"}]
  },
  "expect": {
    "meta.source_field": [
      {"field_kind": "field", "name": "%i", "position": 1, "title": "JOBID"},
      {"field_kind": "field", "name": "%r", "position": 2, "title": "PARTITION"}
    ]
  }
}
```

### 10. Invariants

- (`file_id`, `field_kind`, `name`) is unique; (`file_id`, `position`) is unique.
- A file has rows of one `field_kind`, matching its `format`.
- For a records file, the rows ordered by `position` are the header row, and each `name` is a
  column of `raw.<source>`.
- `title` is set exactly for sprio fields; the titles repeat (`PARTITION` three times), so they
  are never a key (`AGENTS.md` §4.3).
- **Counts on the example** *(example)*: 119 squeue, 25 sprio, 15 sshare and 123 sacct fields;
  39 node, 36 partition and 20 reservation keys; 167 job, 35 association and 51 QOS leaf paths.

### 11. Checked on

Slurm 26.05.4, data_parser/v0.0.45 *(example)*.

### 12. TO VERIFY

- **What a JSON leaf path is.** The evidence counts "leaf paths" as `tools/profile_bundle.py`
  defines them; whether a `{set, infinite, number}` wrapper is one leaf or three is settled
  there, and this table follows it.
- **Config keys** are written as `<section>/<key>` (`main/ClusterName`), the form the writer
  settled in M1; `core.scontrol_config.md` cites its source fields as (`section`, `key`) pairs,
  which is the same fact.
- Whether `position` for text keys and JSON paths is worth keeping, or should be NULL for them.

### 13. Changes

- **1.0:** first version.

## meta.parse_issue

### 1. Purpose

Everything odd that the tool met, one row each: a file name that didn't match, a header out of
contract, a record re-split, a value that didn't parse, a key that repeated. Nothing is silent
(`../../docs/engineering-standards.md` §4); this table is where it lands, and `describe` and
the exit status read it.

### 2. Sources

none of Slurm's; every stage of `../implementation-plan.md` §2.3.

### 3. Grain and keys

- **One row per:** issue raised.
- **Key:** `issue_id`.

### 4. Relationships

- `run_id` → `ingest_run.run_id`, always.
- `bundle_id` → `bundle.bundle_id`: the bundle being read; NULL for a `rebuild`.
- A `rebuild` deletes the source-module issues of every file and raises them again under its
  own `run_id`; the bundle, header, reader and writer issues stay (`../implementation-plan.md`
  §8.6).
- `file_id` → `source_file.file_id`; NULL for the issues raised before a file exists
  (`ignored_file`, `tmp_file`).
- `position` points into `raw`: `record_no`, `object_no` or `item_no` of the row concerned,
  or a line number for the bundle and header stages.
- `code` → the enumeration in `issues.py`, documented in `docs/issues.md`, which also says what
  `position` means for each code. Its home until then is `../implementation-plan.md` §11.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `issue_id` | `BIGINT` | no | sequence `meta.seq_issue_id` | key |
| `run_id` | `BIGINT` | no | the writer | the run that raised it |
| `bundle_id` | `BIGINT` | yes | the writer | the bundle being read; NULL when none was (`rebuild`) |
| `file_id` | `BIGINT` | yes | the writer | the file; NULL for `ignored_file` and `tmp_file`, whose name is in `detail` |
| `position` | `BIGINT` | yes | `Issue.position` | a line number for issues of the bundle and header stages; otherwise the body unit's number, as in `raw`. NULL for a whole-file issue |
| `field` | `VARCHAR` | yes | `Issue.field` | the field name, text key or JSON path concerned; NULL when none is |
| `severity` | `VARCHAR` | no | `Issue.severity` | `info`, `warning` or `error` |
| `code` | `VARCHAR` | no | `Issue.code` | one of the codes of `../implementation-plan.md` §11 |
| `detail` | `VARCHAR` | no | `Issue.detail` | what was seen, with the evidence: a count, a name, the offending value's shape. It may quote input, so it can hold real data; it never quotes a whole record |
| `action` | `VARCHAR` | no | `Issue.action` | what the code did: `re-split`, `kept whole in raw`, `set NULL`, … |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

Every code of `../implementation-plan.md` §11 lands here, and only those. Adding a code is a
change to `issues.py` and `docs/issues.md`, and a minor schema change.

### 9. Example

A bundle with a `.tmp` file and a records file whose stamp disagrees with `# captured:`.

```json
{
  "input": {
    "bundle": {"origin": "/data/snapshots/demo-20270115", "files": [
      "sprio-20270115T080005Z.txt.gz.tmp",
      {"file_name": "squeue-20270115T080001Z.txt.gz", "source": "squeue", "format": "records",
       "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"}, "records": []}
    ]}
  },
  "expect": {
    "meta.parse_issue": [
      {"run_id": 1, "bundle_id": 1, "file_id": null, "position": null, "field": null,
       "severity": "info", "code": "tmp_file", "action": "skipped"},
      {"run_id": 1, "bundle_id": 1, "file_id": 1, "position": null, "field": null,
       "severity": "warning", "code": "stamp_mismatch"}
    ]
  }
}
```

### 10. Invariants

- `issue_id` is unique.
- `file_id` is NULL exactly for `ignored_file` and `tmp_file`.
- `severity` and `action` agree with `code` as `issues.py` declares them.
- `position`, when set and the code is not from the bundle or header stage, exists in `raw` for
  that `file_id`.
- `source_file.ingest_status` is `partial`, `unsupported` or `failed` for every file with an
  `error` issue, and `ok` for no such file.
- **On the example** *(example)*: no `record_resplit`, `malformed_record`, `suspect_record`,
  `unmapped_field` or `unparsed_value` (`../implementation-plan.md` §12.4); a second ingest adds
  exactly 11 `duplicate_file` rows.

### 11. Checked on

Not applicable.

### 12. TO VERIFY

- **`detail` and real data.** A `detail` that quotes a value (an unknown sentinel, a key) puts
  that value into the store, which already holds it in `raw`. Fine for the store; the rule in
  `AGENTS.md` §7 applies to copying it out.

### 13. Changes

- **1.0:** first version.

## meta.column_catalog

### 1. Purpose

One row per `core` column: what it is, where it came from, its unit, what NULL means, and
when it was added. It is the store's own description of itself, generated from the `Column`
declarations by the migration that creates each table (D-017, `../implementation-plan.md`
§4.3), so it never drifts from the DDL. Downstream reads it to label, convert and explain.

### 2. Sources

none; the `Column` declarations (`../implementation-plan.md` §4.1).

### 3. Grain and keys

- **One row per:** `core` column.
- **Key:** (`table_name`, `column_name`); (`table_name`, `column_no`) is unique too.

### 4. Relationships

- `table_name` → `table_catalog.table_name`.
- `migration` → `schema_version.migration`.
- (`source_kind`, `source_field`) matches `source_field` (`field_kind`, `name`) for files of
  the table's source (`table_catalog.source`).
- `paired_with` → `column_name` of the same table.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `table_name` | `VARCHAR` | no | `Table.name` | the table, schema-qualified: `core.squeue_job` |
| `column_name` | `VARCHAR` | no | `Column.name` | the column |
| `column_no` | `BIGINT` | no | the declaration order | 1-based position in the table; provenance columns first (README §6) |
| `data_type` | `VARCHAR` | no | `Column.type` | the type, in the words of README §2; the same name `duckdb_columns()` uses |
| `is_nullable` | `BOOLEAN` | no | `Column.nullable` | whether the column may be NULL |
| `source_kind` | `VARCHAR` | no | the declaration | `field`, `text_key` or `json_path` when `source_field` is set; else `derived`, `provenance` or `position`, the words of README §14.1 |
| `source_field` | `VARCHAR` | yes | `Column.source` | the header name, text key or JSON path, exactly; NULL when `source_kind` is `derived`, `provenance` or `position` |
| `unit` | `VARCHAR` | yes | `Column.unit` | `seconds`, `bytes`, `count`, `UTC`, or `row` when the row carries a `unit` column (README §10); NULL for names and words |
| `null_means` | `VARCHAR` | yes | `Column.null_means` | the README §7 phrases, joined with `or`; NULL for a column that is never NULL |
| `description` | `VARCHAR` | no | `Column.description` | one or two sentences. For a `kind` column the generator appends the `kind` → source field map from the shape call site |
| `is_multiline` | `BOOLEAN` | no | `Column.multiline` | the value may hold a raw newline, so a client must not assume one line |
| `is_optional` | `BOOLEAN` | no | `Column.optional` | the source field may be absent from a file without a `missing_field` issue (`../implementation-plan.md` §4.1) |
| `paired_with` | `VARCHAR` | yes | `Column.paired`, inverted | for an `_unlimited` or `_printed` column, the column it belongs to (README §3); NULL otherwise |
| `enum_values` | `VARCHAR[]` | yes | the shape call site, or the declaration | the fixed set of values the column takes, for `kind`, `direction`, `stat`, `limit_name` and the like; NULL when the values are open |
| `migration` | `VARCHAR` | no | the migration | the migration that added the column, hence its schema version |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

none. The catalog is written by migrations, which raise on any error rather than record one.

### 9. Example

Two rows the migration for `core.squeue_job` and its node child would insert, from the columns
of `core.squeue_job.md` §5 and `shapes/node_list_table.md`.

```json
{
  "input": {"migrations": ["0003_core_squeue_job"]},
  "expect": {
    "meta.column_catalog": [
      {"table_name": "core.squeue_job", "column_name": "submit_at", "data_type": "TIMESTAMP",
       "is_nullable": false, "source_kind": "field", "source_field": "SubmitTime",
       "unit": "UTC", "null_means": null, "is_multiline": false, "paired_with": null,
       "enum_values": null, "migration": "0003_core_squeue_job"},
      {"table_name": "core.squeue_job_node", "column_name": "kind", "data_type": "VARCHAR",
       "is_nullable": false, "source_kind": "derived", "source_field": null,
       "enum_values": ["alloc", "req", "exc", "sched"], "migration": "0003_core_squeue_job"}
    ]
  }
}
```

### 10. Invariants

- (`table_name`, `column_name`) is unique; (`table_name`, `column_no`) is unique.
- Every column of every `core` table in `duckdb_columns()` has a row, with the same
  `data_type` and `is_nullable`, and every row has such a column
  (`../implementation-plan.md` §12.5).
- `source_field` is NULL exactly when `source_kind` is `derived`, `provenance` or `position`.
- `unit` is `UTC` for every `TIMESTAMP` column, `seconds` for every `_s` column and `bytes` for
  every `_bytes` column (README §3, D-016).
- `paired_with` is set exactly for columns named `*_unlimited` or `*_printed`, and names a
  column of the same table.
- `enum_values` is set for every column named `kind`, and lists the values of the parent file's
  §14.
- Every `null_means` phrase is one of README §7's.

### 11. Checked on

Not applicable.

### 12. TO VERIFY

- **Whether the `meta` and `raw` columns get rows too.** README §15 says `core`. Describing
  `meta` here would need `Table` declarations for the `meta` tables, which is how the
  migrations are generated anyway (`../implementation-plan.md` §8.2). Decide in M1; adding the
  rows later is a minor change.
- `enum_values` as `VARCHAR[]` bends README §2's "small enum lists that nothing joins on" from
  `core` values to catalog values. Same spirit; the consistency pass confirms the type.

### 13. Changes

- **1.0:** first version.

## meta.table_catalog

### 1. Purpose

One row per `core` table or view: its grain, key, parent, source and shape. With
`column_catalog` it is the whole schema, readable by any SQL client, and the views are
generated from it (`../implementation-plan.md` §9).

### 2. Sources

none; the `Table` declarations (`../implementation-plan.md` §4.1) and the view definitions
(`views.md`).

### 3. Grain and keys

- **One row per:** `core` table or view.
- **Key:** `table_name`.

### 4. Relationships

- `column_catalog.table_name` → `table_name`.
- `parent_table` → `table_name`: a child's parent, or a view's base table.
- `migration` → `schema_version.migration`.
- `source` matches `source_file.source` for the files whose rows the table holds.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `table_name` | `VARCHAR` | no | `Table.name` | schema-qualified: `core.squeue_job`, `core.latest_squeue_job` |
| `is_view` | `BOOLEAN` | no | the migration | true for the views of `views.md` |
| `source` | `VARCHAR` | yes | `Table.source` | the source whose files fill the table (`squeue`, `scontrol-node`); for a view, its base table's source. NULL for a view over several sources, should one be added |
| `grain` | `VARCHAR` | no | `Table.grain` | what one row is, in the words of README §15 |
| `key_columns` | `VARCHAR[]` | no | `Table.key` | the key within a file, in order; for a view, its key as `views.md` gives it |
| `position_column` | `VARCHAR` | yes | `Table.position_column` | `record_no`, `object_no` or `item_no`; NULL for a view |
| `parent_table` | `VARCHAR` | yes | `Table.parent` | the table this one depends on: a child's parent, a view's base table; NULL for a parent table |
| `shape` | `VARCHAR` | yes | the shape function | `tres`, `node_list`, `name_list`, `partition_list` or `dependency` for a child built by a shape function (`shapes/`); NULL for a table whose columns are its own |
| `description` | `VARCHAR` | no | the declaration | one or two sentences: the table file's §1 |
| `migration` | `VARCHAR` | no | the migration | the migration that created the table or view |

### 6. Paired columns

none

### 7. Raw-only fields

none

### 8. Issues

none

### 9. Example

```json
{
  "input": {"migrations": ["0003_core_squeue_job"]},
  "expect": {
    "meta.table_catalog": [
      {"table_name": "core.squeue_job", "is_view": false, "source": "squeue",
       "grain": "one per job or array task", "key_columns": ["job_ref"],
       "position_column": "record_no", "parent_table": null, "shape": null},
      {"table_name": "core.squeue_job_node", "is_view": false, "source": "squeue",
       "grain": "one per node per kind", "key_columns": ["job_ref", "kind", "ord"],
       "position_column": "record_no", "parent_table": "core.squeue_job", "shape": "node_list"}
    ]
  }
}
```

### 10. Invariants

- `table_name` is unique.
- Every `core` table and view in `duckdb_tables()` and `duckdb_views()` has a row, and every
  row has one (`../implementation-plan.md` §12.5).
- Every `key_columns` entry is a `column_name` of the table in `column_catalog`, and the key is
  unique within each file on the example bundle (`AGENTS.md` §4.8).
- `parent_table` is set exactly for child tables and views; `shape` is set only for child
  tables, and its word names a file in `shapes/`.
- `position_column` is NULL exactly when `is_view`.
- The rows agree with README §15: 43 tables and the views of `views.md`.

### 11. Checked on

Not applicable.

### 12. TO VERIFY

- `key_columns` as `VARCHAR[]`: the same bend as `column_catalog.enum_values` (§12 there).
- Whether a view's row should carry `source` at all, or leave it to `parent_table`. Kept here
  so that "which sources does the store describe" is one query over this table.

### 13. Changes

- **1.0:** first version.
