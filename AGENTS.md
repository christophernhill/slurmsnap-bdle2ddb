# AGENTS.md: conv-to-duckdb-and-meta/

Instructions for anyone, human or agent, working in this directory. Read it all before changing
anything. [README.md](README.md) is the short overview.

## 1. What this directory is

The root of the Python code that **converts Slurm snapshot bundles into a DuckDB store**.

- **Input:** snapshot bundles written by the upstream bash scripts in `../scripts/`. A sample is
  `../example-output-bundles/sq-20261113-test002.tgz`.
- **Output:** one DuckDB database with three schemas:
  - `meta`: provenance and self-description;
  - `raw`: every value exactly as Slurm printed it;
  - `core`: typed, regularized tables.
- **Purpose: do all the parsing once, here.** This project handles every field split, unit
  suffix, sentinel word, hostlist range, state flag and Slurm id format. The downstream analysis
  and exploration tools (not written yet) then work with typed columns and keys, and never
  parse Slurm text.

This project is **one consumer** of the upstream material, and there may be others. Nothing
upstream is shaped for this project, and nothing here may rely on upstream internals.

## 2. Scope

**In scope:**
- finding and reading bundles (directories, tarballs, single files), and checking them against
  the file contract (§4);
- the store: the `meta`, `raw` and `core` schemas, their DDL, migrations, version and
  documentation (§5);
- the value parsers for Slurm's printed forms (§4.7);
- the ingest command-line tool and its tests;
- the small shared library (§3.3).

**Out of scope.** Don't do these here:
- **producing snapshots:** running Slurm commands, editing `../scripts/`, changing the file
  contract, regenerating or editing bundles;
- **analysis:** why jobs pend, explaining priorities, limit checks, efficiency (seff-style)
  numbers, usage trends, forecasts;
- **presentation:** TUIs, web pages, reports, plots;
- **other repositories** (`../slurmview-core`, `../slurmview-collect`, …): don't edit or import
  them.

**The boundary test:** does the work need to know how Slurm *prints* a value, or what the value
*means* for scheduling? Printing belongs here. Meaning belongs downstream.

| Here (printing) | Downstream (meaning) |
|---|---|
| `1-03:52:54` → 100374 seconds | CPU efficiency = TotalCPU / (Elapsed × AllocCPUS) |
| `MIXED+DRAIN` → state `MIXED`, flags `[DRAIN]` | "this node is unavailable because …" |
| `Not responding [slurm@1794626024]` → text, user, time | grouping nodes by failure cause |
| `cpu=2,mem=4G,gres/gpu:l40s=1` → one row per TRES, memory in bytes | "this job is held back by its QOS GrpTRES" |
| `CANCELLED by 165532` → state `CANCELLED`, `cancelled_by_uid` 165532 | who cancels the most jobs |
| sacct rows from overlapping windows → the newest row per job or step | throughput per day |

When in doubt, add keys and types, not conclusions.

## 3. Coupling rules

### 3.1 Upstream: a strict consumer

- **The input is the file contract, not the scripts.** Read `../scripts/` and
  `../example-output-bundles/` to learn the contract (§8 says what to read). Never depend on
  them:
  - package code never refers to `../scripts` or `../example-output-bundles`, never imports or
    runs a script, and never runs a Slurm command. It must run on a laptop without Slurm;
  - only tests touch the example bundle, and only through an environment variable (§6.3).
- **Discover, don't assume.** Upstream asks Slurm for its field lists at run time, so the set of
  fields changes with the Slurm release and the site. Read each file's own header row,
  `# names:` line, `# slurm:` version and JSON `meta`. Then:
  - an **unknown field** stays in `raw`, with an `unmapped_field` issue (severity info). It is not
    an error;
  - a **known field that is missing** gives a NULL `core` column for that file, with a
    `missing_field` issue;
  - an **unknown source** (from a new upstream script) gets its header into `meta`, and its body
    into `raw` if the format is one of the three. It gets no `core` tables until it has a
    source module;
  - an **unknown `# format:`** gets the file recorded as `unsupported`, and nothing else;
  - an **unknown header key** is kept in `meta.header_line`, in order.
- **Never repair input in place, and never ask for a format change to suit this reader.** When a
  file breaks the contract, record it in `meta.parse_issue` and tell the user, with evidence.
  The user owns upstream. §9 lists the known cases.
- **The unit of ingest is the file, not the bundle.**
  - The files of one bundle are captured seconds apart (from 03:46:58 to 03:47:17 UTC in the
    example). Every `core` row carries its own file's `captured_at`.
  - An output directory filled by timers holds many files per source, written at different
    cadences (`../scripts/snapshot-plans/README.md`, "Cadence"). A bundle may also lack some
    sources.
  - A bundle is a named group of files, nothing more.

### 3.2 Downstream: the store is the contract

- Downstream tools depend on the store and nothing else: schema, table and column names, types,
  keys, `meta.column_catalog` and `meta.schema_version`. The one document they also get is
  `docs/STORE_CONTENTS.md`, assembled from the code and the parts in `docs/store_contents/`
  (D-030); it is part of the contract and is regenerated with the schema. Not on Python objects, not on the
  column set of `raw`, not on the snapshot files.
- Design for any SQL client. Don't shape tables for one planned tool.
- **Versioning:** `meta.schema_version` holds `major.minor`.
  - Adding a table or a column is a minor change.
  - Renaming, removing or retyping a column, or changing its meaning or unit, is a major change
    and gets an entry in `docs/decisions.md`.
  - Downstream checks the major version when it opens the store.
- The common joins must be trivial: by job, node, partition, account, user, QOS, reservation,
  file and time.

### 3.3 The shared library

`slurmsnap-common` (D-001) is the only part that downstream may import. It has two
parts:
- `values`: pure functions for Slurm's printed forms (§4.7). They use the standard library only,
  with no I/O and no DuckDB. Downstream rarely needs them, but sometimes does, e.g. to expand a
  hostlist that a user typed into a filter;
- `store`: the store contract as code. It holds the schema version and the schema and table
  names, and provides `open_store(path)`, which opens the store read-only and checks the major
  version.

Keep it small, and move code into it only for a concrete downstream use. It never imports
`slurmsnap-ingest`. Everything else stays in `slurmsnap-ingest`: bundle reading, body readers,
source modules, the writer and the CLI.

### 3.4 How much context to carry

You don't need upstream's design history or downstream's plans. Read:
- always: `docs/engineering-standards.md` (how work is done here; binding, D-022), this file,
  then the contract (§8);
- when working on the store or a source module: `plans/tables/README.md` (the conventions), and the
  parent-table files you touch, not all of them;
- when writing or changing one source's module: that source's doc in
  `../scripts/snapshot-plans/`, and no other;
- the bash scripts: only when the contract leaves a case unclear.

`../slurmview-core/docs/slurm-commands/` has notes on each command's output, useful as
background only. The `slurmview-core` parsers were written for a different capture format (the
per-job `capture-raw.sh`), so don't copy their assumptions.

## 4. Reading the input

Facts marked *(example)* were measured on `sq-20261113-test002` as recaptured with the fixed
scripts (Slurm 26.05.4, captured 2026-11-14 at 03:47 UTC). If the bundle is replaced again,
re-measure them. The counts and the printed forms are real. The names of the cluster, the
hosts, the nodes and the partitions are not: the documents show them in the synthetic
vocabulary of `tests/reference_data/README.md` (cluster `demo`, nodes `n001`, …; partitions
`cpu`, `gpu`), as the user asked on 2026-12-07. Keep it so in new text.

### 4.1 Files and bundles

- A bundle is a directory, or a `.tgz`/`.tar.gz` of one. A single file can also be ingested.
- File names are `<source>-<YYYYMMDDTHHMMSSZ>.txt.gz`. The source may contain `-`
  (`scontrol-node`, `sacctmgr-assoc`), so take the stamp from the end:
  `^(?P<source>[a-z][a-z0-9-]*)-(?P<stamp>\d{8}T\d{6}Z)\.txt\.gz$`.
- A `*.tmp` file is a write still in progress: skip it and record it. Record any other file
  that doesn't match the pattern as `ignored`.
- `# captured:` is authoritative. The stamp is derived from it; check that the two agree.
- A file's identity is the SHA-256 of its bytes. Ingesting a file that is already in the store
  does nothing: re-running the ingest of a bundle writes nothing new (D-028).
- The sources today:

| Source | Format | Content |
|---|---|---|
| `squeue` | records | every job and array task, in every state |
| `sprio` | records | priority factors: one row per eligible pending job per partition |
| `sshare` | records | the fair-share tree of accounts and users |
| `sacct` | records | the jobs, array tasks and steps active in a time window |
| `scontrol-node`, `scontrol-partition`, `scontrol-reservation` | text | one object per node, partition or reservation |
| `scontrol-config` | text | the controller's configuration |
| `scontrol-job` | json | every job, with pending array tasks collapsed |
| `sacctmgr-assoc`, `sacctmgr-qos` | json | this cluster's associations; every QOS |

- **Tarballs are untrusted.** Stream their members with `tarfile` and read them in memory;
  never extract them to disk. Take only regular files whose base name matches the pattern, and
  never follow links.

### 4.2 The header block

- The header is the lines **up to and including the first `# exit:` line**, as the upstream
  contract defines it. Every one of them must start with `#`. If a line that doesn't start with
  `#` comes before any `# exit:` line, record a `malformed_header` issue and take the header as
  ending just before that line.
- **Never drop `#` lines from the rest of the file.** Body lines can start with `#`: *(example)*
  3 lines inside sacct `SubmitLine` values do. So never filter the whole file with
  `grep -v '^#'`; upstream's own docs now warn against it too.
- Each line is `# key: value`. `# command:` has an empty value and is followed by `#   …`
  continuation lines of shell text, wrapped with backslashes and quoted with `$'…'`. Store the
  command verbatim, with its continuation lines joined by newlines. Don't parse it.
- The keys come in this order: `captured`, `host`, `cluster`, `slurm`, `command`, `format`,
  then the source-specific keys (today `times`, `separators`, `window`, `records`, `names`,
  `blanked`, `translated` and `warning`), then `exit`. Keep every line, in order, including
  unknown keys.
- `# cluster:` can be empty when upstream's lookup failed.
- A non-zero `# exit:` or a `# warning:` line doesn't stop the ingest. Store both on
  `meta.source_file`; downstream decides what to trust.

### 4.3 Body: records (squeue, sprio, sshare, sacct)

- The first record is the header row of field names. Records end with `\x1e\n`, and fields are
  separated by `\t\x1f`.
- **Values can contain raw newlines** *(example: 1,244 sacct `SubmitLine` values do, and
  8 of their lines are blank)*.
  Never split on a newline alone.
- **Check every record's field count against the header row.** The separators are
  authoritative:
  - when a record has the wrong count, re-split that stretch of the body by counting separators
    (a line without a separator, blank lines included, contributes none), and record a
    `record_resplit` issue for each record affected;
  - a record that still doesn't fit is kept whole, as text, in `raw.unsplittable_record`, with
    a `malformed_record` issue. Never drop it silently, and never pad or truncate it;
  - sacct files written before the upstream fix of 2026-11-13 need this (§9). The current
    example bundle was written after the fix, so only a synthetic test file exercises the
    re-split;
  - always run the check. Don't make it depend on the capture date or the script version: the
    header doesn't name a script version, and sites install fixes at different times. On a
    correct file it never fires.
- **A newline inside the last field can't be caught by counting** (sacct's last field is
  `WorkDir`; §9). The first line of the value already completes the record, and the rest becomes
  a stray first line of the next record, whose count is still right. So also check that no field
  that can never hold a newline contains one; the first field (sacct `Account`) is the one that
  shows this case. Record a `suspect_record` issue and keep the values as they are. Don't move
  text between records.
- The field names are Slurm's own spellings, and they mix conventions. squeue has
  `admin_comment`, `cpus-per-task`, `CPUsPerTask` and `tres-alloc` side by side, and mechanical
  snake_case would collide: `cpus-per-task` and `CPUsPerTask` both become `cpus_per_task`. So
  `core` names come from an explicit map per source, never from a mechanical rule. `raw` keeps
  the exact names.
- **sprio:**
  - The header row holds format specifiers (`%A`, `%a`, …), which are case-sensitive.
    `# names:` gives each specifier's title (`%A=AGE %a=AGE`).
  - For the priority factors, uppercase is the weighted value and lowercase the normalized one:
    `%A` → `age_weighted`, `%a` → `age_normalized`.
  - The other letters are plain values. Titles are not unique: `%P` and `%p` are the partition
    factor, while `%r` (also titled `PARTITION`) is the partition name. So key the map by
    specifier, never by title.
  - The letters listed on `# blanked:` were blanked after a crash. They are NULL in that file,
    with an issue.
  - A job has one row per partition *(example: 437 jobs have more than one row)*.
- **sshare:**
  - `Account` keeps the tree indentation as leading spaces, one per level. Store `depth` and the
    stripped name.
  - A row with an empty `User` is an account; a row with a `User` is a user leaf.
  - Parents follow from the row order (pre-order), so keep `row_no` and derive
    `parent_account`.
  - `# translated:` records that upstream turned sshare's `|` into the separator.
- **sacct:**
  - The rows are jobs, array tasks and steps. Their `JobID` shapes are `N`, `N_N`, `N.batch`,
    `N.extern`, `N.interactive`, `N.N`, `N_N.batch`, and so on.
  - `# window:` gives the time window. The windows of successive files overlap; §5.6 covers
    deduplication.

### 4.4 Body: text (scontrol node, partition, reservation)

Implement the "Text parse rule" in `../scripts/snapshot-plans/README.md`. In short:
1. Objects are separated by blank lines. Each starts with an unindented `NodeName=`,
   `PartitionName=` or `ReservationName=` line.
2. Continuation lines are indented by three spaces.
3. If a line's *first* key is a free-text key, the rest of the line is its value. The free-text
   keys are `OS`, `Reason`, `Comment` and `Extra` for nodes, and `Comment` for reservations.
   Upstream hardcodes this list because Slurm has no option to report it; keep it in one place
   here too.
4. Otherwise, split the line on runs of spaces. Each token is `Key=Value`, split at the first
   `=`. Keys can contain `:` and `/` (`AllocNode:Sid`, `CPUs/Task`).
5. A line that is neither indented nor an object start continues the previous value.
6. Times are epoch seconds, except the words `None`, `Unknown`, `N/A` and `INFINITE`. Durations
   are `[D-]HH:MM:SS`.

Also:
- Lines can end in spaces (`NodeName=n001 Arch=x86_64 CoresPerSocket=16 `).
- A file with no reservations has the single line `No reservations in the system`. That means
  zero objects, not an error.

### 4.5 Body: text (scontrol config)

Config is one object, and it doesn't use the node layout:
- the first line is `Configuration data as of <epoch>`;
- the other lines are `Key = Value`, with spaces padding the `=`;
- a line ending in `:` (e.g. `Cgroup Support Configuration:`) starts a named section. Sections
  can reuse key names, so key each value by (`section`, `key`);
- status lines at the end (e.g. `Slurmctld(primary) at n001 is UP`) are kept as status rows;
- values can carry units or be lists (`0 sec`, `associations,limits,qos`). Always keep the
  string. Add parsed columns only for the keys that need them, such as the `PriorityWeight*`
  keys.

### 4.6 Body: json (scontrol job, sacctmgr assoc, sacctmgr qos)

- Strip the header block, then parse the rest as one document. At the top level are:
  - the collection: `jobs`, `associations` or `qos`;
  - `meta`, which has `plugin.data_parser` (e.g. `data_parser/v0.0.45`), `slurm.release`,
    `slurm.cluster` and `client`;
  - `errors` and `warnings`;
  - for jobs, also the scalars `last_backfill` and `last_update`.
- Store each file's data_parser version. The JSON layout changes between versions, so source
  modules map the paths they know and record the keys that are unknown or missing.
- Most numbers come wrapped as `{"set": …, "infinite": …, "number": …}`:
  - `set: false` gives NULL;
  - `infinite: true` gives NULL, plus `<column>_unlimited = true` (D-007);
  - otherwise the value is the number.

  Never store a wrapper's placeholder `0` as a value.
- Enum lists (`job_state: ["RUNNING"]`, `flags: […]`) become `VARCHAR[]`, plus a base-state
  column where one applies.
- A nested object is flattened into columns when it is one-to-one (`exit_code.status`,
  `exit_code.return_code`, …). It goes into a child table when it is one-to-many
  (`priority_by_partition`, `job_resources.nodes.allocation`, association limits).
- Units differ from the text and records forms: JSON `time_limit` is in minutes and
  `memory_per_node` in MiB, while squeue prints `TimeLimit` as `D-HH:MM:SS` and `MinMemory` as
  `16G`. Convert all of them to the `core` units (§5.3). *(example: a job with `time_limit` 2880
  shows in squeue as `TimeLimit` `2-00:00:00`, and its `memory_per_node` 32768 as `MinMemory`
  `32G`.)*
- Integer fields can hold Slurm's NO_VAL-style placeholders: e.g. `thread_spec: 32766`, which
  means no thread spec and *(example)* is the value on every job. Map each placeholder
  explicitly and record it in the catalog.

### 4.7 Value shapes

Records and text values are strings, and so are many JSON values. The parsers in
`slurmsnap_common.values` turn them into `core` values. Shapes seen *(example)*:

| Kind | Examples | `core` form |
|---|---|---|
| sentinels | `(null)`, `N/A`, `n/a`, `NA`, `None`, `NONE`, `Unknown`, `NotSet`, empty | NULL. The catalog says what NULL means for each column |
| unlimited | `UNLIMITED`, `INFINITE` | NULL, plus `<column>_unlimited = true` |
| wildcard | `*` (squeue `Cores`, `Sockets`, `Threads`; `*:*:*` for `SCT`) | NULL, documented as "any" |
| times | `1794424651`, or a sentinel word | `TIMESTAMP`, always UTC (D-016) |
| durations | `0:00` (M:SS), `10:00:00`, `3-00:00:00`; sacct CPU times as `MM:SS.fff` | `BIGINT` seconds (`DOUBLE` when fractional) |
| memory | `16G`, `4G`, `12288M`, `62.50G`, `2T`; bare `248000` in node text (MiB) | `BIGINT` bytes |
| TRES | `cpu=2,mem=4G,node=1,billing=2,gres/gpu:l40s=1` | a child table of type, name and count; memory in bytes |
| hostlists | `n[1004,2003-2004],n3001-c1`, `n[001-002]` (zero padding matters) | the string, plus a child table of node names |
| job ids | `28680572`, `28680702_121`, `28680572.batch`, `28680702_121.extern`, `N.interactive`; heterogeneous jobs `N+M` (none in the example) | `job_id`, `array_job_id`, `array_task_id`, `het_job_id`, `het_job_offset`, `step_id`, `step_name` |
| exit codes | `0:0` | `exit_code`, `exit_signal` |
| booleans | `YES`/`NO`, `Yes`/`No`, `0`/`1` | `BOOLEAN` |
| states | `MIXED+PLANNED`, `DOWN+DRAIN+NOT_RESPONDING`, `CANCELLED by 165532`, `CA` | a base state, a `VARCHAR[]` of flags, extra columns where needed (`cancelled_by_uid`); keep the original |
| reasons | `Not responding [slurm@1794626024]` | text, user and time; keep the original |

The unit of a bare number depends on the field, and on the command's flags (sacct runs with
`--noconvert`). Establish it for each field, check it against a job whose values you know, and
record it in the catalog. Don't guess.

### 4.8 One entity, several sources

The same job appears in squeue, `scontrol-job`, sprio and sacct, each at a different
granularity:
- **squeue:** one row per job or array task. *(example: 15,798 rows but only 11,048 distinct
  `JobId`s, because the 359 pending tasks of array 28998033 share one `JobId`.)* The unique key
  is `JobArrayId`: `28998033_1`, or `28705244` for a plain job;
- **scontrol-job:** one record per job, with pending array tasks collapsed into one record
  (`array_task_string`) *(example: 11,048 records)*;
- **sprio:** one row per job and partition;
- **sacct:** one row per job, array task and step.

Don't merge the sources into one table. Give every `core` table the same id columns, parsed the
same way, so that downstream can join them. Each `core` table states its key (§5.4), and the
tests check that the key is unique in each file.

## 5. The store

### 5.1 Layout

One DuckDB file holds **one** snapshot bundle (D-028 in `docs/decisions.md`). Each snapshot is
its own entity; nothing is merged across bundles here. Comparing two snapshots is downstream's
work, with two stores attached.

The full specification is in `plans/`: one file per parent table, with its children inside
(D-023), indexed in `plans/tables/README.md` §15. That index also freezes the conventions every file follows. This
section is the summary.

| Schema | Holds | Contract |
|---|---|---|
| `meta` | provenance, issues, the catalog, the version | stable: downstream may rely on it |
| `raw` | every input value as text, exactly as printed | lossless; its column set follows the input |
| `core` | typed, regularized tables | stable and versioned: what downstream reads |

### 5.2 `meta`

| Table | One row per |
|---|---|
| `schema_version` | applied migration: the version, when it was applied, a note |
| `ingest_run` | run of the tool: start, end, tool version, arguments, outcome |
| `bundle` | bundle: name, origin path, first and last `captured_at` |
| `bundle_file` | link between a bundle and a file |
| `source_file` | file: `file_id`, file name, source, stamp, `captured_at`, host, cluster, Slurm version, command, format, data_parser version, exit status, warning, SHA-256, sizes, record or object count, ingest status |
| `header_line` | header line: `file_id`, position, key, value |
| `source_field` | field in a records file's header row: `file_id`, position, name, title (from sprio's `# names:`) |
| `parse_issue` | issue: `file_id`, record or line number, severity, code, detail, action taken |
| `column_catalog` | `core` column: table, column, type, source, source field (a header name, JSON path or text key), unit, what NULL means, description, the version that added it |
| `table_catalog` | `core` table or view: grain, key columns, parent table, source |

`source_field` also covers text keys and JSON paths, with a `field_kind` column.

The issue codes form one enumeration in the code, and each is documented in `docs/issues.md`.

### 5.3 Conventions for `core`

- **Names:** snake_case, taken from the explicit map for each source.
  - Tables are named `<source>_<entity>` (`squeue_job`, `scontrol_node`, `sacctmgr_assoc`), and
    child tables `<parent>_<child>` (`scontrol_node_tres`).
  - The same concept has the same column name in every table: `cluster`, `job_id`,
    `array_job_id`, `array_task_id`, `step_id`, `user_name`, `user_id`, `account`, `partition`,
    `qos`, `node_name`, `reservation`.
- **Provenance on every row:** `file_id` (→ `meta.source_file`), plus copies of `captured_at`
  and `cluster`, because nearly every query filters on them.
- **Units and suffixes** (the suffix table, the shared columns and the NULL phrases live once,
  in `slurmsnap_ingest/columns.py`, which checks every declaration against them):
  - times: `TIMESTAMP` holding UTC, suffix `_at` (`submit_at`); D-016;
  - durations: `BIGINT` seconds, suffix `_s` (`time_limit_s`);
  - memory: `BIGINT` bytes, suffix `_bytes` (`min_memory_bytes`);
  - counts: `BIGINT`; fractions: `DOUBLE`.
- **NULL** means not set, not applicable or not present. Only provenance, position, key and
  shape columns are `NOT NULL`: a column read from a source field can always be NULL, because
  the field can be absent from a file (D-029). Never use magic numbers. "Unlimited"
  or "infinite" gets its own `BOOLEAN` column next to the value; it is never a large number.
- **Lists:** use `VARCHAR[]` for small enumerations that nothing joins on (flags, state flags).
  Anything that is joined or filtered on gets a child table: TRES, nodes, partitions, features,
  QOS lists, limits.
- **Keep the printed form** next to the parsed one wherever parsing loses information: states,
  reasons, hostlists, TRES strings.
- **One declarative field map per source.** For each source field it gives the column, type,
  parser, unit, what NULL means, and a description. The DDL, the loader, `meta.column_catalog`
  and `docs/schema.md` are all generated from it, so they cannot drift apart.

### 5.4 `core` tables

There are 43 `core` tables: one or more parents per source, plus child tables for TRES, nodes,
partitions, features, access lists, dependencies and limits. They are listed, with their grain
and key, in `plans/tables/README.md` §15. That index is the one list; change it there, and
record each change in `docs/decisions.md`.

The parent keys within a file:

| Source | Parent table | Key |
|---|---|---|
| squeue | `squeue_job` | `job_ref` (from `JobArrayId`) |
| scontrol-job | `scontrol_job` | `job_id` |
| sprio | `sprio_priority` | (`job_id`, `partition`) |
| sshare | `sshare_share` | `record_no`; also `assoc_id` (from `ID`) |
| sacct | `sacct_job`, `sacct_step` | `job_ref`; (`job_ref`, `step_name`), both from `JobID` (D-006) |
| scontrol-node | `scontrol_node` | `node_name` |
| scontrol-partition | `scontrol_partition` | `partition` |
| scontrol-reservation | `scontrol_reservation` | `reservation` |
| scontrol-config | `scontrol_config` | (`section`, `key`) |
| sacctmgr-assoc | `sacctmgr_assoc` | `assoc_id` |
| sacctmgr-qos | `sacctmgr_qos` | `qos_id` |

### 5.5 `raw`

- **records:** one table per source, named `raw.<source>` (e.g. `raw.sacct`).
  - Every field is a `VARCHAR` column named as in the header row, quoted (`"cpus-per-task"`).
    DuckDB compares identifiers case-insensitively even when quoted, so sprio's `%A`/`%a` pairs
    get `_upper`/`_lower` by the letter's case (`"%A_upper"`, `"%a_lower"`; D-024). Each row also
    has `file_id` and `record_no`.
  - A field that first appears in a later file adds a column.
  - NULL means the field wasn't in that file's header row; `''` means Slurm printed nothing.
- **text:**
  - `raw.text_line` keeps every line exactly: `file_id`, line number, the line;
  - `raw.text_kv` holds the parsed pairs: `file_id`, object number, object kind, object name,
    section, line number, key, value.
- **json:**
  - `raw.json_doc` holds `file_id` and the document without its collection;
  - `raw.json_item` holds `file_id`, the collection, the item number, and the item as `JSON`.
- **`raw.unsplittable_record`:** the records that could not be split (§4.3), as text.
- **Round trip:** `raw` and `meta` together can rebuild every value of every body. A test checks
  this (§6.3).

### 5.6 Views

Views are mechanical conveniences only, never analysis:
- `latest_<table>`: the rows from the newest file of that source, per cluster;
- `sacct_job_dedup`, `sacct_step_dedup`: one row per (`cluster`, `JobID`, `Submit`) across
  overlapping windows within one bundle, taken from the newest file (D-025). Upstream's "Cadence"
  section expects whatever reads the files to do this.

### 5.7 Writing

- Write each file in its own transaction, so that a bad file doesn't block the others and an
  interrupted run can be resumed. A bundle with a failed file is marked partial.
- Load in bulk: build column batches with pyarrow and insert them whole. No row-by-row
  `INSERT`.
- Holding one file in memory at a time is fine *(example: the largest body, scontrol-job, is
  82.6 MB, and the whole bundle is about 175 MB decompressed)*. Never load every file at once.
- The DDL lives in numbered migrations. The writer applies them and sets
  `meta.schema_version`.
- Downstream opens the store read-only. Hold it open for writing no longer than an ingest takes.

## 6. Code layout, toolchain and tests

### 6.1 Layout

```
pyproject.toml                       uv workspace root; ruff, pyright and pytest settings
packages/slurmsnap-common/src/slurmsnap_common/
  values/                            sentinels, times, durations, sizes, tres, hostlist,
                                     jobid, exitcode, states
  store.py                           schema version, names, open_store() (read-only, checks version)
packages/slurmsnap-ingest/src/slurmsnap_ingest/
  bundle.py                          find files in a directory, tarball or single file;
                                     name, stamp, SHA-256
  header.py                          the leading header block → ordered (key, value) pairs
  bodies/records.py, text.py, jsondoc.py
                                     readers for the three formats; no source or field names
  columns.py                         Column, Table, the shared columns, the shape functions
  sources/<source>.py                one per source: its Table declarations and any
                                     source-specific logic; SOURCES, a dictionary by name
  sources/sacctmgr_limits.py         the JSON path → limit-name map both sacctmgr modules use
  store/                             migrations, DDL generation (ddl.py, literals.py), the views
                                     (views.py), the writer, describe.py, rebuild.py, recipes.py
                                     (the handover document's worked queries), and schema_doc.py
                                     and store_contents_doc.py for the generated documents
  issues.py                          the issue codes
  cli.py                             check | ingest | describe | rebuild
tests/                               values, bodies, sources, store and integration tests;
                                     make_snapshot.py; reference_data/<source>/<case>.json
tools/                               profile_bundle.py: measures a bundle, writes the evidence file;
                                     check_docstrings.py: the docstring check
docs/                                engineering-standards.md, decisions.md; schema.md, issues.md
                                     and STORE_CONTENTS.md (generated); store_contents/ holds the
                                     hand-written parts of STORE_CONTENTS.md and example_store.json
plans/                               the design input: implementation-plan.md, the evidence, and
                                     one file per parent table, children inside (tables/)
```

Dependencies run one way: bundle → header → body reader → source module → writer.
- The body readers know the three formats, and nothing about sources.
- The source modules know Slurm's fields and print forms, and nothing about DuckDB.
- Only the writer and `store.py` touch DuckDB.

### 6.2 Toolchain

- Python ≥ 3.11 with uv, as in the sibling repositories, with the same ruff settings (line
  length 100) and pyright.
- Runtime dependencies are `duckdb` and `pyarrow`; `slurmsnap_common.values` uses the standard
  library only. Add any other dependency only with a reason in `docs/decisions.md`.
- The checks: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest`.

### 6.3 Tests

- **Values:** table-driven tests for every shape in §4.7. Add property tests (hypothesis) where
  a printer exists, e.g. compressing and expanding hostlists.
- **Body readers:** small synthetic files, made by `tests/make_snapshot.py`
  (`make_snapshot(source, format, extra_header, body)`). Cover the traps:
  - a newline inside a value, and a blank line inside a value;
  - a records body as written before the sacct fix (a terminator placed late), and one as
    written after it;
  - a newline inside the last field (§4.3: a `suspect_record` issue, values kept);
  - a body line that starts with `#`, and a header with no `# exit:` line;
  - an empty reservation file;
  - a non-zero `# exit:`, and a `# warning:` line;
  - an unknown header key, an unknown field, an unknown source;
  - a `.tmp` file;
  - a cut-short last record.
- **Source modules:** a few synthetic rows per source, including sentinels and every unit form,
  as case files in `tests/reference_data/<source>/` (D-018).
- **Integration:** the example bundle, from `$SLURMSNAP_EXAMPLE_BUNDLE` (default
  `../example-output-bundles/sq-20261113-test002.tgz`); skipped when it is absent. Assert
  invariants, not values:
  - the counts per file;
  - key uniqueness;
  - the `raw` round trip;
  - no re-split, unsplittable or suspect records: the bundle was captured after the sacct fix;
  - every `core` column in the catalog.

  The expected counts *(example)*:

| File | Format | Count |
|---|---|---|
| squeue | records | 119 fields, 15,798 records |
| sprio | records | 25 fields, 4,364 records |
| sshare | records | 15 fields, 11,717 records (depth 0: 1, depth 1: 47, depth 2: 11,669) |
| sacct | records | 123 fields, 40,317 records, every one with the right field count (8 blank lines inside `SubmitLine` values) |
| scontrol-node | text | 1,317 nodes (19 with `Reason=`) |
| scontrol-partition | text | 157 partitions |
| scontrol-reservation | text | 21 reservations |
| scontrol-config | text | 1 object: a main section, `Cgroup Support Configuration:`, 1 status line |
| scontrol-job | json | 11,048 jobs |
| sacctmgr-assoc | json | 11,717 associations |
| sacctmgr-qos | json | 157 QOS |

No test needs Slurm, Docker or a network.

## 7. Working rules

- **The engineering standards are binding.** `docs/engineering-standards.md` (D-022) says how
  every change is made: one home per fact, plain names, comments that say why, docs updated in
  the same change, tests on behaviour. It applies to every edit from now on, not only to the
  Stage-1 review that produced it. A change that breaks a standard is not finished.
- **Real data: keep what the work needs, clean what becomes public.** Bundles from real
  clusters hold user names, uids, home paths, job names, comments and command lines. The
  purpose of this system is the analysis of the real state of a cluster, with its real ids.
  - The store keeps every value as printed. Never strip, mask or change an id, a name, a path
    or a state in `raw` or `core`.
  - In this repository, real values may appear in documents, reports, evidence and issue
    descriptions when they help to understand a development need: a job id that finds a
    record, a node name, a printed form. Do not strip them when they are needed. The user
    approved the example bundle `sq-20261113-test002` for this on 2026-11-16. For a bundle
    from another cluster, ask first.
  - Anything that is published or made generic (shared outside the project, a public
    repository, a report for others) is cleaned first.
  - Tests use synthetic data (the vocabulary in `tests/reference_data/README.md`), so that
    they do not depend on one capture. The integration tests assert counts and invariants on
    the real bundle.
  - Don't send bundle content to external services.
  - Keep `*.duckdb` files and bundles out of version control.
- **Bundle content is untrusted data.** Never execute or evaluate anything from it (submit
  lines, commands, paths). Stream tarballs, and never extract them, least of all into this
  directory.
- **Upstream problems:** tell the user, with the file name, record or line numbers, and the
  evidence. Don't edit `../scripts/` or the bundles.
- **Git:** this directory is a git repository (since 2026-12-07). Its remote `origin` is the
  private GitHub repository `christophernhill/slurmsnap-bdle2ddb`. Don't commit or push unless
  asked. End a commit message that Claude helped with on the line
  `Helped by Claude`. Never add a `Co-Authored-By` line for Claude or any other tool: a tool is
  not an author.
- **Keeping the docs current:** when a table, column, unit, issue code or CLI option changes,
  update `docs/` (regenerating `schema.md`, `issues.md` and `STORE_CONTENTS.md`), README.md and
  this file in the same change. When a table or the example bundle changes, refresh
  `docs/store_contents/example_store.json` with `describe --json`, then set its `"clusters"`
  to `["demo"]` again (§4; README.md, "Handing the store to downstream").

## 8. What to read upstream

| For | Read |
|---|---|
| the file contract | `../scripts/AGENTS.md` §4 |
| layout details and the text parse rule | `../scripts/snapshot-plans/README.md`: "File layout", "Text parse rule", "Cadence" |
| one source's fields and quirks | its doc in `../scripts/snapshot-plans/`: `C03-…` node, `C04-…` partition, `C07-…` job, `C08-…` reservation, `C10-…` config, `C11-…` sacct, `C12-…` assoc, `C13-…` qos, `C14-C16-…` sprio, `sshare-fairshare.md` |
| a real bundle | `../example-output-bundles/` |

Treat all of it as read-only. Where the docs and a real bundle disagree, the bundle is the
evidence: handle what it contains, record an issue, and tell the user.

## 9. Known upstream issues

`sacct-snapshot.sh` adds sacct's record terminators itself, because sacct has no option for one
(upstream: `../scripts/snapshot-plans/C11-sacct-array-tasks.md` §2 and §4). Two cases matter
here.

**Fixed 2026-11-13: a terminator placed late after a blank line.** *(found in the first capture
of `sq-20261113-test002`, taken at 02:18 UTC and since replaced)*

- **Cause:** the script joins physical lines until a record holds every separator. It counted
  them with awk's `split($0, parts, fs) - 1`, which gives −1 for an empty line. So when a
  `SubmitLine` contained a blank line, its record swallowed the start of the next one.
- **In that capture:** 38,943 terminators, 12 records with the wrong field count, and 38,954
  records of exactly 123 fields once the body was re-split by counting separators.
- **The fix:** upstream now adds a line's separators only when it has any (`if (n > 1)`). The
  current example bundle was captured with the fixed script: its sacct file has 8 blank lines
  inside `SubmitLine` values, and all 40,317 of its records have 123 fields.
- **Here:** files written before the fix may still exist elsewhere, and nothing in their header
  marks them as such. So the re-split in §4.3 stays and always runs, and a synthetic test file
  covers it (§6.3), since the example no longer does.

**Still open, and not fixable upstream: a newline inside the last field.**

- Counting separators can't see a newline in the last field of the sorted field list (`WorkDir`,
  on 26.05.4 and 26.05.5). The value's first line already completes the record. The rest of the
  value becomes a stray first line of the next record, whose field count is still right.
- Only a working directory whose path contains a newline can cause it. The example has none.
- **Here:** detect it, record it as a `suspect_record` (§4.3), and leave the values as they are.

## 10. Decisions

Decisions are recorded in `docs/decisions.md`, one entry each, and are never edited after they
are confirmed; a new entry supersedes an old one. The five that were open here were settled with
the user on 2026-11-13:

1. **Names (D-001):** `slurmsnap-common`, `slurmsnap-ingest`, and the CLI `slurmsnap-ingest`.
2. **Store topology (D-002, superseded by D-028):** one DuckDB file per snapshot bundle; nothing
   is merged across bundles.
3. **Memory unit (D-003):** bytes.
4. **The shared library (D-004):** a workspace member in this repository.
5. **`raw.json_item` (D-005):** every JSON item is kept. The store's growth is measured in
   milestone 1 before this is relied on (`plans/implementation-plan.md` §13).

Later entries settle the sacct key (D-006), the suffixes (D-007), the TRES tables (D-008) and the
limits (D-009). D-010 to D-014 came from Stage 1. D-015 to D-023 came from applying the
Stage-1 review (`plans/PLANS_REVIEW_2026-11-14.md`): value profiles, `TIMESTAMP`, schema
ownership, reference data, shapes written once, the collapsed-array key, vocabulary, the
engineering standards, and one table file per parent table. The user confirmed D-010 to D-023
on 2026-11-14; D-011 and D-019 are superseded.

## 11. First milestones

`plans/implementation-plan.md` §14 expands these into milestones M0–M4, each with done-criteria.

1. The workspace scaffold; the bundle and header readers and the three body readers; `meta` and
   `raw` for every source; `check` and `ingest`; the integration invariants for `meta` and `raw`.
2. `slurmsnap_common.values`, fully tested.
3. `core`, one source at a time:
   1. scontrol-reservation first: small enough to read in full, and it touches every shape but
      one, so the declarations, the writer and the catalog are proven before the wide sources;
   2. the job sources: squeue, scontrol-job and sacct;
   3. then node and partition;
   4. then sprio, sshare, assoc, qos and config.
4. The generated `docs/schema.md`, the views in §5.6, and `describe`.
