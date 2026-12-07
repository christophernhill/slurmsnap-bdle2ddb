# plans/tables/: the schema, one file per parent table

This directory specifies every table and view in the store (D-023): one markdown file per
**parent** `core` table, named `core.<table>.md`, with that parent's child tables inside it
(§14); `meta.md`, `raw.md` and `views.md` for those schemas; and the five shared child-table
shapes under `shapes/`. This README holds what all of them share:
- the conventions (§1–§13), **frozen** before Stage 2, so the table files can't drift apart;
- the template (§14);
- the index of every table and view, with the file each lives in (§15).

The status of this directory is in [`../README.md`](../README.md), the one place that carries
one. Two finished example tables show the full form:
- [`core.squeue_job.md`](core.squeue_job.md): a records source, the widest table, and the
  job-identity rules;
- [`core.sacctmgr_qos.md`](core.sacctmgr_qos.md) §14.1: a JSON source, a child of the TRES
  shape's limit variant, wrappers, TRES-minutes, and the home of the limit names. The parent's
  own sections are written in Stage 2.

**Precedence.**
- `../../docs/engineering-standards.md` says how every file here is written (D-022).
- `../../AGENTS.md` sets the rules of the project.
- This README makes them concrete for the schema.
- A shape file (`shapes/`) is the one home of its shape; a parent's §14 never restates it.
- A table file may refine this README only for its own table, and must say so in its notes.
- Changes to the conventions themselves go here first, then to `../../docs/decisions.md`.

Evidence comes from [`../evidence/field-profiles.md`](../evidence/field-profiles.md), measured on
the example bundle. Cite it as *(example)*.

## 1. How to write a table file

- **One file per parent table** (D-023), with the fourteen sections of the template (§14), in
  order, "none" where a section is empty. The parent's children live in its §14: one row per
  child that uses a shape, saying only what differs from the shape; one subsection with a full
  column table per child whose columns are its own. `meta.md`, `raw.md` and `views.md` use the
  same sections once per table, under a `##` heading per table.
- **Account for every source field exactly once** across the tables of one source. Each field
  is either a column's source field (in a parent or a child table), or a line in a "Raw-only
  fields" section. The coverage check (`../implementation-plan.md` §12.6) compares the files
  with the machine-readable inventory in the evidence file.
- **Cite parsers from §11 and profiles from §7 by name.** Don't invent new ones. If a field
  needs one that doesn't exist, add it to §11 in the consistency pass, and note that in the
  table file.
- **Use the project's words** (`../../docs/engineering-standards.md` §3.3): source module,
  paired column, `unsplittable_record`.
- **Never copy real data** (§13).
- **Say each thing once.** If you are about to copy a table or a rule from another file, point
  to it instead.

## 2. Types

Only these DuckDB types appear in `core` and `meta`:

| Type | Use for |
|---|---|
| `BIGINT` | every integer: ids, counts, seconds, bytes, positions |
| `DOUBLE` | fractions, factors, loads, normalized values, TRES values, durations with fractional seconds |
| `BOOLEAN` | yes/no values, and the `_unlimited` paired columns |
| `TIMESTAMP` | points in time, **always UTC** (D-016). The `_at` suffix, the catalog and `docs/schema.md` say so |
| `VARCHAR` | names, enum words, printed forms, free text |
| `VARCHAR[]` | small enum lists that nothing joins on (flags, state flags) |
| `JSON` | `raw.json_doc` and `raw.json_item` only |

Never used: `TIMESTAMPTZ`, `INTEGER`, `SMALLINT`, `HUGEINT`, `UBIGINT`, `DECIMAL`, `INTERVAL`,
`ENUM`, `STRUCT`, `MAP`. Narrow integer and DuckDB `ENUM` types make schema evolution and
placeholder handling harder. Nested types belong in `raw`.

`raw` tables are all `VARCHAR`, apart from their position columns (`../implementation-plan.md`
§8).

## 3. Names

- **snake_case** throughout, in SQL and in the Python that produces it. The same thing has the
  same name in both.
- **Tables:** `<source>_<entity>`. The source prefixes are `squeue_`, `sprio_`, `sshare_`,
  `sacct_`, `scontrol_` (node, partition, reservation, config, job) and `sacctmgr_`.
- **Child tables:** `<parent>_<child>`, e.g. `squeue_job_tres`, `sacctmgr_qos_tres_limit`.
- **Column suffixes:** fixed with their types and meanings in `SUFFIX_TYPES` of
  `slurmsnap_ingest/columns.py`, which rejects a suffixed column of another type. The table that
  stood here moved there on 2026-11-20 (D-030); `docs/STORE_CONTENTS.md` renders it.
- **Prefixes:** `is_` or `has_` for `BOOLEAN` columns that aren't paired columns.
- **Never** `_minutes`, `_mb`, `_kb` or `_ms`. Durations become seconds; memory becomes bytes.
  TRES values carry their unit per row (`shapes/tres_table.md`).
- **Short names allowed in every child table,** because downstream types them constantly:
  `ord` (0-based position in a list) and `kind` (which source field a row came from). They are
  the project's only abbreviations beyond Slurm's own.

## 4. Shared columns

The same concept has the same name and type in every table. If a column could have one of
these names, it must. The list, with each column's type and meaning, is `SHARED_COLUMNS` in
`slurmsnap_ingest/columns.py`; `Table` rejects a declaration that gives one of the names another
type, and `docs/STORE_CONTENTS.md` renders the list. The table that stood here moved there on
2026-11-20 (D-030).

## 5. Job identity

The four job sources print identity differently *(example)*:

| Source | Row grain | Printed id | Key within a file |
|---|---|---|---|
| squeue | one row per job or array task. Pending tasks are expanded | `JobArrayId`: `N`, or `N_k` | `job_ref` (from `JobArrayId`); unique, 15,798 of 15,798 |
| scontrol-job | one record per job. Pending tasks not yet split are **one** collapsed record, with `array_task_string` | `job_id`; `array_job_id`; `array_task_id` | `job_id`; unique, 11,048 of 11,048 |
| sprio | one row per eligible pending job **per partition** | `%i` (the job id) | (`job_id`, `partition`); unique, 4,364 of 4,364 |
| sacct | one row per job, array task and step. Pending tasks are expanded | `JobID`: `N`, `N_k`, `N.batch`, `N_k.extern`, `N.0`, … | (`job_ref`, `step_name`), from `JobID`; unique, 40,317 of 40,317 (D-006) |

**Rules:**
- `job_ref` is the printed identity without a step:
  - `N` for a plain job;
  - `N_k` for an array task;
  - `N` also for a collapsed array record, which only `scontrol-job` has (D-020). Its task
    expression goes to `array_task_range` and `array_task_throttle`, never into `job_ref`,
    because the expression changes as tasks split off and a key must not;
  - `N+M` for a heterogeneous job component.

  It is the same across squeue, sacct and scontrol-job, so it is the cross-source join key for
  jobs and expanded tasks. sprio has no array task index, so it joins on `job_id`.
- **To find a pending task's array record,** join squeue's or sacct's `array_job_id` to
  `scontrol_job.job_id`, not `job_ref` to `job_ref`. The collapsed record has the array's id,
  and the task rows carry it in `array_job_id`. `core.scontrol_job.md` repeats this where
  downstream will look.
- `job_id` is the numeric id of the record Slurm holds. A pending array task that hasn't been
  split off has its array's master id: *(example)* the 359 pending tasks of one array share one
  squeue `JobId`. So `job_id` is not unique per row in squeue.
- `array_job_id` is NULL unless the row belongs to an array. squeue prints `ArrayJobId` =
  `JobId` for plain jobs *(example: 4,786 of 4,786)*. That is a printing convention, not an
  array.
- `array_task_id` is a number. It is NULL for a collapsed record; the record's expression goes
  to `array_task_range` and `array_task_throttle` instead.
- **Steps** live only in sacct step rows: `step_name` always, `step_id` for numbered steps
  (D-013).
- **Multi-partition jobs.** A pending job may list several partitions *(example: 1,413 squeue,
  643 sacct, 987 scontrol-job values)*. The parent table has:
  - `partition`: the name when exactly one partition is listed, NULL when several;
  - `partition_printed`: the value as printed;
  - and a `<parent>_partition` child table (`shapes/partition_list_table.md`) with one row per
    listed partition, in order.

## 6. Provenance and position columns

Every `core` row starts with these columns, in this order:

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | the snapshot file (→ `meta.source_file`) |
| `captured_at` | `TIMESTAMP` | no | that file's `# captured:` time, UTC, copied because nearly every query filters on it |
| `cluster` | `VARCHAR` | yes | that file's cluster, copied (fallback rule: `../implementation-plan.md` §8.5) |
| `record_no`, `object_no` or `item_no` | `BIGINT` | no | the row's position in the body: 1-based record (records), object (text) or item (json) number. It traces back to `raw` |

Child rows repeat the parent's position column, then the parent's key columns, then `kind`
where the table has one (§9), then `ord` (`BIGINT`, the 0-based position in the parent's
list). The shape files give the rest.

A source field that repeats the provenance (the squeue and sacct `Cluster` fields, for
instance) is raw-only. An invariant checks that it equals `cluster`.

## 7. Values: NULL, unlimited, sentinels, placeholders, printed forms

- **NULL** means one of the phrases below. Each column's "NULL means" cell uses one or more of
  them (joined with "or"), so that the catalog can be searched; a column that needs a phrase
  not listed here adds it to this table first.

  The phrases, each with when it applies, are `NULL_PHRASES` in `slurmsnap_ingest/columns.py`:
  `not set`, `unlimited`, `not applicable`, `unknown`, `no estimate`, `not in this file`,
  `placeholder`, `any`, `blanked`. `Column` rejects any other phrase, and `docs/STORE_CONTENTS.md`
  renders the table. It moved there on 2026-11-20 (D-030).

- **Sentinel words come from value profiles** (D-015). The profiles (`NAME`, `TEXT`, `NUMBER`,
  `LIMIT`, `TIME`, `DURATION`, `SIZE`) and their words have one home:
  `slurmsnap_common/values/sentinels.py`, and until it exists `../implementation-plan.md` §5.1.
  A column cites its profile in its Parser cell: `text(TEXT)`, `epoch(TIME)`. A column that
  departs from its profile says how, in the same cell, e.g. `text(TEXT + {"n/a"})`; that is
  rare, and it is information. `PROFILE + {"word"}` adds a NULL word; `PROFILE + unlimited
  {"word"}` adds an unlimited word (sshare `LevelFS` prints `inf`). A name that is a key or a join
  (`account`, `qos`, `partition`, `node_name`, `user_name`) uses `NAME`, so that no word is ever a
  sentinel in it *(example: a QOS is named `unlimited`)*.
- **A column Slurm prints only when set is declared `optional`** (text sources: node `Reason`,
  `NextState`; partition `DenyAccounts`, …). NULL then means `not set` and raises no
  `missing_field`. `not in this file` applies only when the key is absent from every object of
  the file. The flag is on the `Column` (`../implementation-plan.md` §4.1).
- **Unlimited** never becomes a large number. The value is NULL and `<column>_unlimited` is
  true. The paired column is NULL only when the value is `not in this file`.
- **Placeholders:** the NO_VAL-style numbers (`4294967294`, `65534`, `32766`, …) are named
  constants next to the profiles, in the same file. An integer column that can hold one cites
  the constant: `integer(NUMBER, placeholders=NO_VAL)`. *(example: squeue `NumTasks` is
  `4294967294` in 6 rows, and job JSON `thread_spec` is `32766` on every job.)*
- **Printed forms:** keep `<column>_printed` wherever parsing loses information: states with
  extra text, reasons, hostlists, TRES strings, dependency lists, multi-partition lists. Don't
  keep one where parsing is lossless (times, durations, plain integers).
- **Empty strings** never reach `core`. A column is either a value or NULL.
- **An empty JSON list is stored as `[]`,** because Slurm reported an empty list; NULL in a list
  column means the path was absent (`not in this file`).
- **A JSON wrapper with `infinite: true` on a column that has no `_unlimited` paired column** is
  an `unparsed_value` issue, never a silent NULL. Only columns whose value can be unlimited get
  the paired column.
- **A parser's quirks are documented in the parser,** once. The note that squeue `exit_code`
  can look like `M:SS` lives in `exit_code()`'s docstring, not on every column that uses it.

## 8. Shared child shapes

Five child-table layouts recur. Each is written once, in [`shapes/`](shapes/README.md), with
its columns, key, rules, example, invariants and the function that builds it in code:

| Shape | File | Row |
|---|---|---|
| TRES table | `shapes/tres_table.md` | one TRES item of one source field; the limit variant has `limit_name` and `json_path` |
| node list | `shapes/node_list_table.md` | one node name from an expanded hostlist |
| name list | `shapes/name_list_table.md` | one name from a comma list; `negated`; `ALL` goes to the parent |
| partition list | `shapes/partition_list_table.md` | one partition from a comma list |
| dependency list | `shapes/dependency_table.md` | one dependency item |

A child table of one of these shapes is one row of its parent's §14. A child table whose
columns are its own (`sacct_step_tres_usage`, `scontrol_job_allocation`,
`scontrol_job_priority_by_partition`) is a subsection of its parent's §14 with a full column
table.

## 9. Kind values

`kind` says which source field a child row came from. Its one home is the parent file's §14
(D-023) until the code exists, then the shape function's call site in the parent's source
module, from which `docs/schema.md` lists it. Every parent file now has its §14, so this section
holds no values. Adding a value is a minor schema change (AGENTS.md §3.2); the consistency
check (`tools/check_plans.py`, until M4 deleted it) required each value to be snake_case and
unique within its table.

## 10. Units

**Column units** come from the suffix (§3): `_s` is seconds, `_bytes` is bytes, `_at` is UTC
time. A column without a suffix is a count, a fraction or a name; its catalog row says which.

**TRES rows carry their own `unit`.** The unit words and the unit rule per TRES type have one
home: [`shapes/tres_table.md`](shapes/tres_table.md), "Units". A parent's §14 states a unit only
where a child departs from that rule, with evidence. The sacct `TRESUsage*` units, and the GPU usage
types (`gres/gpumem`, `gres/gpuutil`), are TO VERIFY; `core.sacct_step.md` §14 settles them.

## 11. Parsers (cite these names)

These are the pure functions in `slurmsnap_common.values`. `../implementation-plan.md` §5 gives
their signatures, the input shapes each accepts, and their test cases. A table file cites a
parser by name with its profile and any other argument: `size_bytes(SIZE, bare=MiB)`.

| Parser | Turns | Into |
|---|---|---|
| `text(profile)` | a string | the string, or NULL for the profile's words |
| `integer(profile, placeholders=…)` | `-?\d+` | `BIGINT`, and the `_unlimited` flag when the profile has unlimited words (`LIMIT`) |
| `real(profile)` | a decimal | `DOUBLE`, and the `_unlimited` flag when the profile has unlimited words |
| `boolean(true_words, false_words)` | `YES`/`NO`, `Yes`/`No`, `true`/`false`, `1`/`0` | `BOOLEAN` |
| `epoch(profile)` | epoch seconds | `TIMESTAMP`, UTC |
| `duration_s(profile)` | `[D-]H:MM:SS[.fff]`, `M:SS[.fff]` | seconds, and the `_unlimited` flag |
| `minutes_s(profile)` | a number of minutes | seconds, and the `_unlimited` flag |
| `size_bytes(profile, bare=…)` | `N[.N][K\|M\|G\|T\|P]`, or a bare number in the given unit | bytes, and the `_unlimited` flag |
| `tres_list(context)` | `type[/name]=value,…` | TRES items (`shapes/tres_table.md`); contexts `alloc`, `usage`, `minutes`, `text`, `billing_weight` |
| `tres_spec(context)` | `type/name[:sub]:count,…` (`gres/gpu:l40s:1`, `gres/gpu:8`) | TRES items |
| `json_tres(context)` | a JSON list of `{type, name, id, count}` | TRES items |
| `hostlist()` | `n[001-003,7],m4` | node names, in order |
| `name_list(profile, all_word, negation)` | `a,b,-c` | names with `negated`, plus the ALL flag |
| `word_list(profile)` | `MAINT,SPEC_NODES` | a `VARCHAR[]` of words; an element may carry `=value` |
| `job_ref()` | `N`, `N_k`, `N_[1-5%2]`, `N+M`, each with an optional `.step` | the id columns of §4 |
| `array_spec()` | `1-5%2`, `1,3,7`, `0-99:3` | `array_task_range`, `array_task_throttle` |
| `exit_code()` | `code:signal` | two `BIGINT`s |
| `state()` | `MIXED+DRAIN`, `CANCELLED by 1001` | base, flags, extras (`cancelled_by_uid`), printed |
| `reason(profile, mode)` | `Code`, `Code, detail`, `text [user@epoch]` | text (without the `[user@epoch]` tail), code, detail (job mode), user, time (node mode), printed |
| `dependency()` | `afterok:N(unfulfilled),aftercorr:N_*(…)`, with `?` for "any" | dependency items, plus an any/all flag |
| `json_number(placeholders=…)` | a `{set, infinite, number}` wrapper | the value and its `_unlimited` flag; checks `infinite` before `set` |
| `json_value(placeholders=…)` | an unwrapped JSON scalar | the value, with placeholders mapped |
| `config_seconds(profile)` | a config duration: `N sec`, `N min`, `[D-]HH:MM:SS`, a bare number | seconds, with the `_unlimited` flag. The config module's `TYPED_KEYS` says which key gets which parser |
| `config_boolean()` | a config `yes`/`no` in any of Slurm's spellings | `BOOLEAN` |

A parser that yields several columns (`job_ref()`, `reason()`, `state()`, `exit_code()`)
returns a small record; a `Column` names the field it takes, e.g. `reason().detail`.

Logic that belongs to one source stays in that source's module, not in this list: sshare depth
and parent, the sprio specifier map, splitting sacct jobs from steps, the sacct `TRESUsage*`
pairing.

## 12. Duplicate and derivable fields

- **Same concept by definition** (squeue `cpus-per-task` and `CPUsPerTask`): one `core` column.
  The other field is raw-only, with its measured equality *(example: equal in 15,798 of
  15,798)*, and an invariant re-checks it.
- **Derivable display forms** (squeue `StateCompact` from `State`; `SCT` from `Sockets`,
  `Cores` and `Threads`): raw-only, if an invariant can check the derivation. *(example: both
  hold in every row.)*
- **Equal in the example, but different by definition** (`Origin` and `OriginRaw` when there is
  no federation): keep both.

## 13. Real data

- **Never copy values from a real bundle into these files:** no user, group, account, job,
  node, partition, reservation, QOS or host names; no paths, commands, comments or ids.
- **Never copy names from AGENTS.md's examples either.**
- Counts and value classes from the evidence file are fine.
- **Synthetic vocabulary for examples and test data:** `tests/reference_data/README.md` is
  its one home.

## 14. The template

### 14.1 The sections

One file per parent table. Keep every heading; write "none" for an empty section.

````markdown
# <schema>.<table>

**Layer:** core | meta | raw · **Added in schema version:** 1.0

## 1. Purpose
One or two sentences: what one row is, and what downstream uses the table for.

## 2. Sources
The source(s), the body format, the part of the body (fields, keys, paths), and the upstream doc
(`../../../scripts/snapshot-plans/…`).

## 3. Grain and keys
- **One row per:** …
- **Key within a file:** … (with the evidence: distinct values / rows *(example)*)
- **Key across the store:** `file_id` + the key above. For views: …

## 4. Relationships
The parent table and key, the FK targets, and the joins downstream will make (to which table,
on which columns, and when the join is not 1:1).

## 5. Columns
Provenance and position columns first (README §6), then the key, then the rest, grouped.
**Owned by this file until the table's source module exists; then replaced by a pointer to
`docs/schema.md` (D-017).**

| Column | Type | Null? | Source field | Parser | Unit | NULL means | Notes |
|---|---|---|---|---|---|---|---|

- **Null?:** `no` only for provenance, position, key and shape columns. Every column read from
  a source field is `yes`, because the field can be `not in this file` or fail to parse, and
  the file must still load (D-029). The `Table` declaration checks this.
- **Source field:** the exact header name, text key or JSON path, in backticks. Write `derived`
  for a value computed from other columns, `provenance` for §6 columns, `position` for
  positions.
- **Parser:** the §11 name with its §7 profile: `text(TEXT)`, `epoch(TIME)`.
- **Notes:** end with *multiline* for a column whose printed value may hold a raw newline
  (AGENTS.md §4.3). That becomes `multiline=True` on the `Column`, the one home of the fact.
- **Unit:** the column's unit, or "row" when the row carries a `unit` column.

## 6. Paired columns
Every `_unlimited` and `_printed` column, and the column it belongs to.

## 7. Raw-only fields
One line per source field this source family does not map, with the reason (duplicate,
derivable, provenance, or not meaningful) and its evidence. "None" if every field is mapped.

## 8. Issues
The issue codes (`../implementation-plan.md` §11) that this table's source module can raise,
and when.

## 9. Example
One synthetic case, in the block format of §14.3, and a link to the runnable cases in
`tests/reference_data/<source>/`.

## 10. Invariants
Checks the tests make: key uniqueness, equality with duplicates, derivations, value ranges, and
counts on the example bundle.

## 11. Checked on
The Slurm release and data_parser version the mapping was checked against, e.g. "26.05.4,
data_parser/v0.0.45 *(example)*".

## 12. TO VERIFY
Open questions, each with how it will be settled.

## 13. Changes
The schema version that added the table, and later changes.

## 14. Children
"none", or a table of the children that use a shape, then one subsection per child whose
columns are its own (§14.2).
````

### 14.2 Section 14, Children

The parent's children, in two parts. Never restate a shape column (`shapes/`).

1. **The children that use a shape:** one row each. This table is the one home of the child's
   `kind` values until the code exists.

   | Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
   |---|---|---|---|---|

   "Departs from the shape" is "none", or the departure with its evidence: a unit, a value
   column's name, a `negated` that is always false.
2. **The children with their own columns:** a subsection `### 14.n core.<child>` each, with
   headings `#### 1.` to `#### 13.` as in the parent: grain and key, relationships, the column
   table, paired columns, issues, one example, invariants, TO VERIFY. `core.sacctmgr_qos.md`
   §14.1 is the example.

### 14.3 The example block

Section 9, of a parent or of a child subsection, holds **one** fenced block tagged `json`, with this shape, and a link
to `tests/reference_data/<source>/` for the rest. The block is for the reader. The tests read
the directory and never the markdown (D-018).

```json
{
  "input": {
    "source": "squeue",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [{"JobArrayId": "1001", "JobId": "1001", "State": "RUNNING"}]
  },
  "expect": {
    "core.squeue_job": [{"job_ref": "1001", "job_id": 1001, "state": "RUNNING"}]
  }
}
```

- **records:** each record is an object of field → value. Fields left out are empty strings.
- **text:** `"lines": [...]`, the body's lines exactly.
- **json:** `"items": [...]`, the collection's items. JSON wrappers are written out in full.
- **expect:** the table names, each with a list of rows. Each row lists only the columns the
  example is about; the others aren't checked. Times are ISO strings with `Z`. A list column is
  a JSON array; NULL is `null`.

The same shape is used by the files in `tests/reference_data/`, one case per file, so an
inline example can be copied into a case file unchanged.

## 15. Index

One file per parent `core` table, with its children inside it (D-023); one file each for the
`meta` tables, the `raw` tables and the views. Stage 2 work is split into groups A–G
([`../README.md`](../README.md), "Stage 2"). The key column gives the key within one file. The
shape column names the shape a child uses; `—` means the table's columns are its own.

### meta: [meta.md](meta.md), group F

| Table | Source | Grain | Key |
|---|---|---|---|
| `meta.schema_version` | — | one per applied migration | `version` |
| `meta.ingest_run` | — | one per run of the tool | `run_id` |
| `meta.bundle` | — | one per bundle | `bundle_id` |
| `meta.bundle_file` | — | one per (bundle, file) link | (`bundle_id`, `file_id`) |
| `meta.source_file` | all | one per snapshot file | `file_id`; also `sha256` |
| `meta.header_line` | all | one per header line | (`file_id`, `line_no`) |
| `meta.source_field` | all | one per field, text key or JSON path, per file | (`file_id`, `field_kind`, `name`) |
| `meta.parse_issue` | all | one per issue | `issue_id` |
| `meta.column_catalog` | — | one per `core` column | (`table_name`, `column_name`) |
| `meta.table_catalog` | — | one per `core` table or view | `table_name` |

### raw: [raw.md](raw.md), group G

| Table | Source | Grain | Key |
|---|---|---|---|
| `raw.squeue` | squeue | one per record | (`file_id`, `record_no`) |
| `raw.sprio` | sprio | one per record | (`file_id`, `record_no`) |
| `raw.sshare` | sshare | one per record | (`file_id`, `record_no`) |
| `raw.sacct` | sacct | one per record | (`file_id`, `record_no`) |
| `raw.text_line` | text sources | one per body line | (`file_id`, `line_no`) |
| `raw.text_kv` | text sources | one per key/value pair | (`file_id`, `line_no`, `ord`) |
| `raw.json_doc` | json sources | one per file: the document without its items | `file_id` |
| `raw.json_item` | json sources | one per collection item | (`file_id`, `item_no`) |
| `raw.unsplittable_record` | records sources | one per record that can't be split into fields | (`file_id`, `record_no`) |

### core: one file per parent

| Table | Source | Grain | Key | Shape | File | Group |
|---|---|---|---|---|---|---|
| `core.squeue_job` | squeue | one per job or array task | `job_ref` | — | [core.squeue_job.md](core.squeue_job.md) | **1** |
| `core.squeue_job_partition` | squeue | one per listed partition | (`job_ref`, `ord`) | partition list | core.squeue_job.md §14 | **1** |
| `core.squeue_job_node` | squeue | one per node per kind | (`job_ref`, `kind`, `ord`) | node list | core.squeue_job.md §14 | **1** |
| `core.squeue_job_tres` | squeue | one per TRES item per kind | (`job_ref`, `kind`, `ord`) | TRES | core.squeue_job.md §14 | **1** |
| `core.squeue_job_dependency` | squeue | one per dependency item | (`job_ref`, `ord`) | dependency | core.squeue_job.md §14 | **1** |
| `core.sprio_priority` | sprio | one per job per partition | (`job_id`, `partition`) | — | [core.sprio_priority.md](core.sprio_priority.md) | A |
| `core.scontrol_job` | scontrol-job | one per job record (pending tasks collapsed) | `job_id` | — | [core.scontrol_job.md](core.scontrol_job.md) | B |
| `core.scontrol_job_partition` | scontrol-job | one per listed partition | (`job_id`, `ord`) | partition list | core.scontrol_job.md §14 | B |
| `core.scontrol_job_priority_by_partition` | scontrol-job | one per (job, partition) priority | (`job_id`, `partition`) | — | core.scontrol_job.md §14, own columns | B |
| `core.scontrol_job_node` | scontrol-job | one per node per kind | (`job_id`, `kind`, `ord`) | node list | core.scontrol_job.md §14 | B |
| `core.scontrol_job_allocation` | scontrol-job | one per allocated node | (`job_id`, `node_name`) | — | core.scontrol_job.md §14, own columns | B |
| `core.scontrol_job_tres` | scontrol-job | one per TRES item per kind | (`job_id`, `kind`, `ord`) | TRES | core.scontrol_job.md §14 | B |
| `core.scontrol_job_dependency` | scontrol-job | one per dependency item | (`job_id`, `ord`) | dependency | core.scontrol_job.md §14 | B |
| `core.sacct_job` | sacct | one per job or array-task row | `job_ref` | — | [core.sacct_job.md](core.sacct_job.md) | C |
| `core.sacct_job_partition` | sacct | one per listed partition | (`job_ref`, `ord`) | partition list | core.sacct_job.md §14 | C |
| `core.sacct_job_node` | sacct | one per node per kind | (`job_ref`, `kind`, `ord`) | node list | core.sacct_job.md §14 | C |
| `core.sacct_job_tres` | sacct | one per TRES item per kind | (`job_ref`, `kind`, `ord`) | TRES | core.sacct_job.md §14 | C |
| `core.sacct_step` | sacct | one per step row | (`job_ref`, `step_name`) | — | [core.sacct_step.md](core.sacct_step.md) | C |
| `core.sacct_step_node` | sacct | one per node | (`job_ref`, `step_name`, `ord`) | node list | core.sacct_step.md §14 | C |
| `core.sacct_step_tres` | sacct | one per TRES item | (`job_ref`, `step_name`, `ord`) | TRES | core.sacct_step.md §14 | C |
| `core.sacct_step_tres_usage` | sacct | one per TRES per direction and statistic | (`job_ref`, `step_name`, `direction`, `stat`, `ord`) | — | core.sacct_step.md §14, own columns | C |
| `core.scontrol_node` | scontrol-node | one per node | `node_name` | — | [core.scontrol_node.md](core.scontrol_node.md) | D |
| `core.scontrol_node_partition` | scontrol-node | one per listed partition | (`node_name`, `ord`) | partition list | core.scontrol_node.md §14 | D |
| `core.scontrol_node_feature` | scontrol-node | one per feature per kind | (`node_name`, `kind`, `ord`) | name list | core.scontrol_node.md §14 | D |
| `core.scontrol_node_tres` | scontrol-node | one per TRES item per kind | (`node_name`, `kind`, `ord`) | TRES | core.scontrol_node.md §14 | D |
| `core.scontrol_node_gres` | scontrol-node | one per GRES item per kind | (`node_name`, `kind`, `ord`) | TRES | core.scontrol_node.md §14 | D |
| `core.scontrol_partition` | scontrol-partition | one per partition | `partition` | — | [core.scontrol_partition.md](core.scontrol_partition.md) | D |
| `core.scontrol_partition_node` | scontrol-partition | one per node | (`partition`, `ord`) | node list | core.scontrol_partition.md §14 | D |
| `core.scontrol_partition_tres` | scontrol-partition | one per TRES item per kind | (`partition`, `kind`, `ord`) | TRES | core.scontrol_partition.md §14 | D |
| `core.scontrol_partition_access` | scontrol-partition | one per name per kind | (`partition`, `kind`, `ord`) | name list | core.scontrol_partition.md §14 | D |
| `core.scontrol_reservation` | scontrol-reservation | one per reservation | `reservation` | — | [core.scontrol_reservation.md](core.scontrol_reservation.md) | D |
| `core.scontrol_reservation_node` | scontrol-reservation | one per node | (`reservation`, `ord`) | node list | core.scontrol_reservation.md §14 | D |
| `core.scontrol_reservation_tres` | scontrol-reservation | one per TRES item | (`reservation`, `ord`) | TRES | core.scontrol_reservation.md §14 | D |
| `core.scontrol_reservation_access` | scontrol-reservation | one per name per kind | (`reservation`, `kind`, `ord`) | name list | core.scontrol_reservation.md §14 | D |
| `core.scontrol_config` | scontrol-config | one per setting or status line | (`section`, `key`) | — | [core.scontrol_config.md](core.scontrol_config.md) | D |
| `core.sshare_share` | sshare | one per tree row | `record_no`; also `assoc_id` | — | [core.sshare_share.md](core.sshare_share.md) | E |
| `core.sshare_share_tres` | sshare | one per TRES item per kind | (`record_no`, `kind`, `ord`) | TRES | core.sshare_share.md §14 | E |
| `core.sacctmgr_assoc` | sacctmgr-assoc | one per association | `assoc_id` | — | [core.sacctmgr_assoc.md](core.sacctmgr_assoc.md) | E |
| `core.sacctmgr_assoc_qos` | sacctmgr-assoc | one per allowed QOS | (`assoc_id`, `ord`) | name list | core.sacctmgr_assoc.md §14 | E |
| `core.sacctmgr_assoc_tres_limit` | sacctmgr-assoc | one per TRES limit item | (`assoc_id`, `limit_name`, `ord`) | TRES (limit) | core.sacctmgr_assoc.md §14 | E |
| `core.sacctmgr_qos` | sacctmgr-qos | one per QOS | `qos_id` | — | [core.sacctmgr_qos.md](core.sacctmgr_qos.md) | E (§14.1 done in **1**) |
| `core.sacctmgr_qos_tres_limit` | sacctmgr-qos | one per TRES limit item | (`qos_id`, `limit_name`, `ord`) | TRES (limit) | core.sacctmgr_qos.md §14.1 | **1** |
| `core.sacctmgr_qos_preempt` | sacctmgr-qos | one per QOS it may preempt | (`qos_id`, `ord`) | name list | core.sacctmgr_qos.md §14 | E |

Twelve `core` files. `core.sacctmgr_qos.md` §14.1 was written in full in Stage 1 as the example
of a shape child with the limit variant, and is the limit-name map's home until the code exists.

### views (schema `core`, D-014): [views.md](views.md), group G

| View | Reads | Grain | Key |
|---|---|---|---|
| `core.latest_<table>` (a family) | each `core` table | the rows from each cluster's newest usable file of that source | the table's key + `cluster` |
| `core.sacct_job_dedup` | `core.sacct_job` | one per job across overlapping windows | (`cluster`, `job_ref`, `submit_at`) (D-025) |
| `core.sacct_step_dedup` | `core.sacct_step` | one per step across overlapping windows | (`cluster`, `job_ref`, `step_name`, `submit_at`) (D-025) |
