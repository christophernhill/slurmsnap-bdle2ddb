# The slurmsnap store: what it holds and how to read it

This document describes a slurmsnap store at schema version **1.7**. It is
generated from the code that writes the store and from hand-written parts, by
`uv run python -m slurmsnap_ingest.store.ddl --store-contents docs/STORE_CONTENTS.md`. Do not edit it by hand; it travels with the store.

The store is a DuckDB file that holds one snapshot of one Slurm cluster: the output of eleven
Slurm commands, captured seconds apart, parsed once into typed tables. This document is for the
people and tools that read the store. It assumes you know Slurm and SQL. It does not assume you
know the project that wrote the store, and you do not need its code to use the store.

DuckDB can tell you the tables, columns and types. This document tells you the rest: what a row
is, how the sources relate, which columns join them, what the numbers and NULLs mean, which views
to read first, how far to trust a file, and what you must not do with the data. Appendix A lists
every `core` table and column; Appendix C every `meta` and `raw` table.

## 1. What this store is

**One file holds one snapshot bundle.** A bundle is a set of snapshot files written on a Slurm
login node by a set of small scripts, one per Slurm command: `squeue`, `sprio`, `sshare`,
`sacct`, `scontrol show node`, `scontrol show partition`, `scontrol show reservation`,
`scontrol show config`, `scontrol show job`, `sacctmgr show assoc` and `sacctmgr show qos`. Each
file is one run of one command at one moment. The files of a bundle are captured seconds apart,
not at the same instant. A bundle may also lack a source, and a directory filled over time may
hold several files of one source.

**Every row knows its file.** Each `core` row starts with `file_id`, `captured_at` and `cluster`,
copied from the file it came from. `file_id` points to `meta.source_file`, which has the file's
command, capture time, exit status and ingest status. When you compare rows from two sources,
compare their `captured_at` values too: a job can start between the squeue capture and the sacct
capture.

**Nothing is merged across bundles.** A store never holds two snapshots. To compare two
snapshots, open two stores: `ATTACH 'other.duckdb' AS other (READ_ONLY);` and join across them.
That comparison, and everything else that interprets the data, is the reader's work. The store
only makes the printed values typed and joinable.

**Three words this document uses.** A *source* is one of the eleven commands, named as in the file
names: `squeue`, `scontrol-node`, `sacctmgr-qos`, and so on. The *grain* of a table is what one
row is. The *printed form* of a value is the text Slurm wrote; the store keeps it next to the
typed value wherever parsing could lose something.

## 2. Opening the store

Open the store **read-only**. Three ways work:

- the DuckDB command-line client: `duckdb -readonly example.duckdb`;
- any DuckDB binding, for example Python: `duckdb.connect("example.duckdb", read_only=True)`;
- the Python package `slurmsnap-common`, when it was shipped with the store:
  `from slurmsnap_common.store import open_store; con = open_store("example.duckdb")`. It opens
  read-only, waits a short time if an ingest holds the write lock, and refuses a store whose
  major version differs from the one it knows.

Why read-only: the tool that writes a store holds its write lock while it works, and a second
writer would corrupt the file. A reader needs no lock.

**Check the version first.** `meta.schema_version` has one row per migration applied to the
store; the greatest (`major`, `minor`) pair is the store's version. The major number is the
contract: a table or column is never renamed, removed or retyped within one major version. A
greater minor number only adds tables, columns or views. So a tool written for `1.x` reads any
`1.y` store, and must refuse a `2.x` store.

| Name | Value |
|---|---|
| schema version | `1.7`: major `1` is the contract |
| schemas | `meta`, `raw`, `core` |
| version table | `meta.schema_version`, one row per applied migration |
| view of a table's newest file | `core.latest_<table>` |
| dedup views | `core.sacct_job_dedup`, `core.sacct_step_dedup` |
| `open_store()` errors | `StoreVersionMismatchError`, `StoreLockedError` |

The version check, in SQL:

```sql
SELECT major, minor FROM meta.schema_version ORDER BY major DESC, minor DESC LIMIT 1;
-- major must be 1; a greater minor only adds tables or columns
```

**Where the meanings are.** `meta.table_catalog` and `meta.column_catalog` describe every `core`
table, view and column: grain, key, source field, unit, what NULL means, the paired column. The
`meta` and `raw` tables carry their meanings as DuckDB comments:
`SELECT column_name, comment FROM duckdb_columns() WHERE schema_name = 'meta' AND table_name = 'source_file'`.
Section 8 says more; Appendices A and C list it all.

## 3. The three schemas

| Schema | Holds | Read it for |
|---|---|---|
| `core` | typed, regularized tables: one or more per source, with child tables for lists, and the views | everything a tool normally needs |
| `meta` | the bundle, the files, every header line, the ingest runs, every issue the ingest met, and the catalogs of `core` | provenance, trust, and the schema at run time |
| `raw` | every value of every file exactly as Slurm printed it, as text or JSON | audits, and re-deriving a value the typed columns do not have |

**The boundary.** The store knows how Slurm *prints* a value and nothing about what the value
*means* for scheduling. `1-03:52:54` became 100374 seconds; `MIXED+DRAIN` became the state
`MIXED` with the flag `DRAIN`; `cpu=2,mem=4G,gres/gpu:l40s=1` became three rows with a type, a
name, a number and a unit. Why a job pends, whether a node is really unavailable, how efficient a
job was: those are the reader's conclusions to draw, from `core`. The store draws none.

**Stability.** `core` and `meta` are the contract: their names, types and meanings are versioned
as section 2 says. `raw` is lossless but its column set follows the input: a `raw.<source>` table
has one text column per field the Slurm command printed, and a later file can add a column.
Depend on `core` and `meta`; use `raw` only to look behind a typed value.

## 4. How to read `core`

**Names.** A table is `<source>_<entity>`: `squeue_job`, `scontrol_node`, `sacctmgr_qos`. A child
table is `<parent>_<child>`: `squeue_job_tres`, `scontrol_node_partition`. Column names are
snake_case, and the same thing has the same name in every table (section 5). Two short names
appear in every child table: `kind`, which says which source field a row came from, and `ord`,
the row's 0-based position in the printed list.

**Provenance columns.** Every row starts with `file_id` (the file, see `meta.source_file`),
`captured_at` (that file's capture time, UTC), `cluster` (that file's cluster), and a position
column that places the row in the file's body: `record_no` for a records source (squeue, sprio,
sshare, sacct), `object_no` for a text source (the `scontrol show` commands), `item_no` for a JSON
source (scontrol job, sacctmgr). The position traces a row back to `raw`. A child row repeats its
parent's position column and key columns, then `kind` where it has one, then `ord`.

**Suffixes say the unit.** A column's suffix fixes its type and meaning:

| Suffix | Type | Meaning |
|---|---|---|
| `_at` | `TIMESTAMP` | A point in time, UTC. |
| `_s` | `BIGINT` or `DOUBLE` | A duration in seconds; DOUBLE when it has a fraction. |
| `_bytes` | `BIGINT` | An amount of memory or disk, in bytes. |
| `_count` | `BIGINT` | A count, where the bare noun would be ambiguous. |
| `_joules` | `BIGINT` | Energy, in joules. |
| `_watts` | `BIGINT` | Power, in watts. |
| `_unlimited` | `BOOLEAN` | A paired column: true when the value is unlimited, and the value column is NULL. |
| `_printed` | `VARCHAR` | A paired column: the value exactly as Slurm printed it. |

Times are `TIMESTAMP` values that hold UTC with no zone attached. Read them as UTC; do not let a
client convert them as local time. Durations are seconds. Memory and disk are bytes, 1024-based:
Slurm's `4G` is 4294967296. Counts are `BIGINT`, fractions `DOUBLE`. `_id` columns are usually
numbers, but a few ids are strings Slurm prints, such as a container id.

**Units in the catalog.** `meta.column_catalog.unit` names each numeric column's unit. These are
in use:

| `unit` in the catalog | Columns | Meaning |
|---|---|---|
| `count` | 96 | a number of things |
| `UTC` | 79 | a `TIMESTAMP` holding a UTC time with no zone |
| `seconds` | 45 | a duration |
| `bytes` | 25 | memory or disk, 1024-based |
| `row` | 12 | each row carries its own `unit` column |
| `fraction` | 6 | a value in [0, 1] |
| `joules` | 2 | energy |
| `watts` | 2 | power |
| `factor` | 2 | a multiplier |

A TRES row's `unit` is one of: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`.

**NULL has one of these meanings, and never another.** The catalog's `null_means` says which
apply to a column:

| `null_means` phrase | When a value is NULL for this reason |
|---|---|
| `not set` | Slurm printed a sentinel word or an empty value, or a JSON wrapper had set: false. |
| `unlimited` | Slurm printed UNLIMITED or INFINITE, or a JSON wrapper had infinite: true. The _unlimited paired column is then true. |
| `not applicable` | The field does not apply to this row, for example a step-only field on a job row. |
| `unknown` | Slurm printed Unknown, for example the End of a running job in sacct. |
| `no estimate` | Slurm printed a placeholder time for an estimate it does not have. |
| `not in this file` | The field is missing from this file's header row, text object or JSON item. Every column read from a source field can be NULL for this reason. |
| `placeholder` | Slurm printed a NO_VAL-style number that means no value. |
| `any` | Slurm printed *: no constraint. |
| `blanked` | sprio's # blanked: header line lists the specifier: the column was emptied after a crash (issue blanked_field). |

A column that can be NULL for several reasons joins the phrases with `or`.

NULL is never zero and never "unlimited". A value Slurm printed as `UNLIMITED` or `INFINITE` is
NULL with its paired `<column>_unlimited` set to true. A value Slurm did not set is NULL with the
paired column false. The paired column is itself NULL only when the field was not in the file.
No column holds a magic number such as 4294967294 to mean "no value"; such placeholders became
NULL.

**Paired columns.** `<column>_unlimited` belongs to `<column>`, as above. `<column>_printed`
holds the value exactly as Slurm printed it, next to the parsed form, wherever parsing loses
something: states, reasons, hostlists, TRES lists, time limits with words in them. When a parsed
column puzzles you, read its `_printed` partner.

**Lists.** A small enumeration that nothing joins on is a `VARCHAR[]`: `state_flags`, `flags`,
`preempt_mode`. Use DuckDB's list functions, such as `list_contains(state_flags, 'DRAIN')` or
`unnest(flags)`. Anything that a query joins or filters on is a child table instead: TRES items,
nodes of a hostlist, partitions of a list, features, access lists, QOS lists, dependencies,
limits. An empty JSON list is stored as `[]`, not NULL.

**Child-table shapes.** Five child layouts recur. Each child starts with its parent's provenance
and key columns, then:

- *TRES table* (`<parent>_tres`, `_gres`, `_tres_limit`): `kind`, `ord`, `tres_type` (`cpu`,
  `mem`, `node`, `billing`, `gres`, `license`, …), `tres_name` (`gpu`, `gpu:a100`; NULL when
  the type has no name), `tres_id` (JSON sources only), `value` (a `DOUBLE`), `unit`, `printed`.
  Memory is converted to bytes; everything else is a count unless `unit` says otherwise. The
  `_tres_limit` form (sacctmgr) has `limit_name` and `json_path` instead of `kind`.
- *node list* (`<parent>_node`): `kind` where the parent has several hostlists, `ord`,
  `node_name`. A hostlist such as `n[1004,2003-2004]` is expanded one node per row, zero
  padding kept.
- *name list* (`_access`, `_feature`, `_qos`, `_preempt`): `kind`, `ord`, the name column, and
  `negated` (true for a `-name` entry in a reservation's access list). A list printed as `ALL`
  gives no rows and sets the parent's `is_<kind>_all` to true.
- *partition list* (`<parent>_partition`): `ord`, `partition`. The parent's `partition` column
  is NULL when the row listed several partitions; the child has them all.
- *dependency list* (`<parent>_dependency`): `ord`, `dep_type`, the target job, `dep_state`,
  `printed`.

| Shape | Child table | `kind` values (source field) |
|---|---|---|
| tres | `core.squeue_job_tres` | `alloc` (tres-alloc), `per_task` (tres-per-task), `per_job` (tres-per-job), `per_socket` (tres-per-socket), `cpus_per_tres` (cpus-per-tres), `mem_per_tres` (mem-per-tres) |
| tres | `core.sshare_share_tres` | `grp_tres_mins` (GrpTRESMins), `grp_tres_raw` (GrpTRESRaw), `tres_run_mins` (TRESRunMins) |
| tres | `core.sacct_job_tres` | `alloc` (AllocTRES), `req` (ReqTRES) |
| tres | `core.sacct_step_tres` | one list (AllocTRES) |
| tres | `core.scontrol_node_tres` | `cfg` (CfgTRES), `alloc` (AllocTRES) |
| tres | `core.scontrol_node_gres` | `cfg` (Gres), `used` (GresUsed), `drain` (GresDrain) |
| tres | `core.scontrol_partition_tres` | `tres` (TRES), `billing_weight` (TRESBillingWeights) |
| tres | `core.scontrol_reservation_tres` | one list (TRES) |
| tres | `core.scontrol_job_tres` | `alloc` (tres_alloc_str), `req` (tres_req_str), `per_job` (tres_per_job), `per_node` (tres_per_node), `per_socket` (tres_per_socket), `per_task` (tres_per_task), `cpus_per_tres` (cpus_per_tres), `mem_per_tres` (memory_per_tres) |
| tres | `core.sacctmgr_assoc_tres_limit` | `GrpTRES` (max.tres.total), `GrpTRESMins` (max.tres.group.minutes), `GrpTRESRunMins` (max.tres.group.active), `MaxTRESPerJob` (max.tres.per.job), `MaxTRESPerNode` (max.tres.per.node), `MaxTRESMinsPerJob` (max.tres.minutes.per.job), `MaxTRESRunMins` (max.tres.minutes.total) |
| tres | `core.sacctmgr_qos_tres_limit` | `GrpTRES` (limits.max.tres.total), `GrpTRESMins` (limits.max.tres.minutes.total), `GrpTRESRunMins` (limits.max.tres.minutes.per.qos), `MaxTRESPerJob` (limits.max.tres.per.job), `MaxTRESPerNode` (limits.max.tres.per.node), `MaxTRESPerUser` (limits.max.tres.per.user), `MaxTRESPerAccount` (limits.max.tres.per.account), `MaxTRESMinsPerJob` (limits.max.tres.minutes.per.job), `MaxTRESRunMinsPerUser` (limits.max.tres.minutes.per.user), `MaxTRESRunMinsPerAccount` (limits.max.tres.minutes.per.account), `MinTRESPerJob` (limits.min.tres.per.job) |
| node_list | `core.squeue_job_node` | `alloc` (NodeList), `req` (ReqNodes), `exc` (ExcNodes), `sched` (SchedNodes) |
| node_list | `core.sacct_job_node` | `alloc` (NodeList), `failed` (FailedNode) |
| node_list | `core.sacct_step_node` | one list (NodeList) |
| node_list | `core.scontrol_partition_node` | one list (Nodes) |
| node_list | `core.scontrol_reservation_node` | one list (Nodes) |
| node_list | `core.scontrol_job_node` | `alloc` (nodes), `req` (required_nodes), `exc` (excluded_nodes), `sched` (scheduled_nodes), `failed` (failed_node) |
| name_list | `core.scontrol_node_feature` | `available` (AvailableFeatures), `active` (ActiveFeatures) |
| name_list | `core.scontrol_partition_access` | `allow_account` (AllowAccounts), `allow_group` (AllowGroups), `allow_qos` (AllowQos), `deny_account` (DenyAccounts), `deny_qos` (DenyQos), `alloc_node` (AllocNodes) |
| name_list | `core.scontrol_reservation_access` | `user` (Users), `account` (Accounts), `group` (Groups) |
| name_list | `core.sacctmgr_assoc_qos` | one list (qos) |
| name_list | `core.sacctmgr_qos_preempt` | one list (preempt.list) |
| partition_list | `core.squeue_job_partition` | one list (Partition) |
| partition_list | `core.sacct_job_partition` | one list (Partition) |
| partition_list | `core.scontrol_node_partition` | one list (Partitions) |
| partition_list | `core.scontrol_job_partition` | one list (partition) |
| dependency | `core.squeue_job_dependency` | one list (Dependency) |
| dependency | `core.scontrol_job_dependency` | one list (dependency) |

## 5. One entity, several sources

The same job appears in squeue, scontrol-job, sprio and sacct, each at its own grain. The same
node appears in scontrol-node and in the node lists of partitions, reservations and jobs. The
sources are never merged into one table. Instead, every table uses the same identity columns,
parsed the same way, so that you join them yourself. Always join on `cluster` as well, and on
`file_id` when both sides come from the same source.

**Jobs.** The key column is `job_ref`: the job's printed identity without a step. It is `N` for a
plain job, `N_k` for an array task, `N+M` for a heterogeneous component. It is the same string in
squeue, sacct and scontrol-job, so it joins them. `job_id` is the numeric id of the record Slurm
holds, and it is *not* unique in squeue: the pending tasks of an array that have not started yet
share their array's id. Four rules follow:

- squeue prints one row per job or array task, expanded (`N_k`); its key is `job_ref`.
- scontrol-job prints one record per job, and keeps the pending tasks of an array in **one**
  collapsed record whose `job_ref` is the array's id `N`, with the task expression in
  `array_task_range` (such as `0-29`) and `array_task_throttle` (the `%2` part). To find the record
  that describes a pending task, join the task's `array_job_id` to `scontrol_job.job_id`.
- sprio prints one row per eligible pending job **per partition**, keyed on (`job_id`,
  `partition`). It has no array task index, so join it on `job_id`.
- sacct prints one row per job, array task and step. Job rows are in `sacct_job` (key
  `job_ref`); step rows are in `sacct_step` (key `job_ref`, `step_name`). `step_name` is the text
  after the dot (`batch`, `extern`, `interactive`, `0`); `step_id` is set for numbered steps only.

`array_job_id` is NULL for a job outside an array, even though squeue prints the job's own id
there. `het_job_id` and `het_job_offset` are NULL for a plain job; no heterogeneous job has been
seen in a real bundle yet, so treat those columns as untested.

**Nodes.** `node_name` everywhere: `scontrol_node.node_name`, and the node lists
`scontrol_partition_node`, `scontrol_reservation_node`, `squeue_job_node`, `scontrol_job_node`,
`sacct_job_node`, `sacct_step_node`, `scontrol_job_allocation`.

**Partitions.** `partition` holds one name. When a job or a node lists several partitions,
`partition` is NULL, `partition_printed` has the list as printed, and the `<parent>_partition`
child has one row per name. A join on `partition` is therefore never wrong, only incomplete; use
the child when a job may list several.

**Accounts, users and associations.** `account` and `user_name` are names; `user_id` and
`group_id` are the numeric ids. `assoc_id` is the association id, the join between
`sacctmgr_assoc`, `sshare_share`, `squeue_job` and `sacct_job`. In sshare, `account` is the name
without the indentation that shows its depth in the tree.

**QOS.** `qos` is a name and `qos_id` the id. Jobs, partitions and associations name a QOS; join
`sacctmgr_qos` on `qos`. QOS are not per cluster in Slurm, so `sacctmgr_qos.cluster` is only the
provenance of the file.

**Reservations.** `reservation` everywhere: `scontrol_reservation`, `scontrol_node`,
`squeue_job`, `sacct_job`, `scontrol_job`.

The shared columns, with their types and the number of tables that have each:

| Column | Type | Meaning | Tables |
|---|---|---|---|
| `cluster` | `VARCHAR` | The cluster name, from the file's # cluster: line. | 43 |
| `job_ref` | `VARCHAR` | The job's printed identity without a step: N, N_k for an array task, N+M for a heterogeneous component. Equal to job_id as text when array_task_id and het_job_id are NULL. The join key for jobs across squeue, sacct and scontrol-job. | 14 |
| `job_id` | `BIGINT` | The numeric id of the job record Slurm holds. | 11 |
| `array_job_id` | `BIGINT` | The array's master id. NULL for a job that is not in an array. | 4 |
| `array_task_id` | `BIGINT` | The task index. NULL for a job outside an array, and for a collapsed array record. | 4 |
| `array_task_range` | `VARCHAR` | A collapsed array record's task expression without the throttle, 4-11. | 1 |
| `array_task_throttle` | `BIGINT` | The %N throttle of an array expression. | 1 |
| `het_job_id` | `BIGINT` | The heterogeneous job's leader id. NULL for a plain job. | 4 |
| `het_job_offset` | `BIGINT` | The heterogeneous component's offset. NULL for a plain job. | 4 |
| `step_id` | `BIGINT` | The step number, for numbered steps only. | 1 |
| `step_name` | `VARCHAR` | The step as printed after the dot: batch, extern, interactive, 0, ... | 4 |
| `sluid` | `VARCHAR` | Slurm's unique job id string, one per job record. | 5 |
| `job_name` | `VARCHAR` | The job's name. | 4 |
| `user_name` | `VARCHAR` | The user's name. | 6 |
| `user_id` | `BIGINT` | The user's uid. | 3 |
| `group_name` | `VARCHAR` | The group's name. | 3 |
| `group_id` | `BIGINT` | The group's gid. | 3 |
| `account` | `VARCHAR` | The account name. In sshare, without the indentation that shows its depth. | 7 |
| `assoc_id` | `BIGINT` | The association id. | 8 |
| `partition` | `VARCHAR` | One partition name. NULL when a row lists several; the list is in partition_printed and in the row's partition child table. | 17 |
| `qos` | `VARCHAR` | One QOS name. | 8 |
| `qos_id` | `BIGINT` | The QOS id. | 4 |
| `node_name` | `VARCHAR` | One node name. | 13 |
| `reservation` | `VARCHAR` | One reservation name. | 8 |
| `wckey` | `VARCHAR` | The WCKey. | 3 |
| `state` | `VARCHAR` | The base state word, upper case: PENDING, MIXED, ... | 7 |
| `state_flags` | `VARCHAR[]` | The state flags: the + parts after the base word, upper case. | 2 |
| `state_printed` | `VARCHAR` | The state as printed. | 1 |

The parent tables and their keys within a file (with `file_id`, each key is the primary key):

| Table | Source | One row per | Key within a file |
|---|---|---|---|
| `core.squeue_job` | `squeue` | one per job or array task | `job_ref` |
| `core.sprio_priority` | `sprio` | one per eligible pending job per partition | `job_id`, `partition` |
| `core.sshare_share` | `sshare` | one per tree row | `record_no` |
| `core.sacct_job` | `sacct` | one per job or array-task row | `job_ref` |
| `core.sacct_step` | `sacct` | one per step row | `job_ref`, `step_name` |
| `core.scontrol_node` | `scontrol-node` | one per node | `node_name` |
| `core.scontrol_partition` | `scontrol-partition` | one per partition | `partition` |
| `core.scontrol_reservation` | `scontrol-reservation` | one per reservation | `reservation` |
| `core.scontrol_config` | `scontrol-config` | one per setting or status line | `section`, `key` |
| `core.scontrol_job` | `scontrol-job` | one per job record (pending tasks collapsed) | `job_id` |
| `core.sacctmgr_assoc` | `sacctmgr-assoc` | one per association | `assoc_id` |
| `core.sacctmgr_qos` | `sacctmgr-qos` | one per QOS | `qos_id` |

## 6. The sources

One subsection per source: what the command captured, what one row is, and what you must know to
read it. Appendix A has every column.

**`squeue`** (`squeue_job` and children). Every job and array task in every state, one row each,
with the pending tasks of an array expanded. The key is `job_ref`. `state` is one upper-case word
(`PENDING`, `RUNNING`, …); squeue prints no flags. `reason` is the pending reason code
(`Priority`, `Resources`, `Dependency`, …) and `reason_detail` the text after it. `batch_flag` is
Slurm's counter as printed (0, 1, or more after some requeues) and `is_batch` is `batch_flag > 0`.
`time_limit_s` is NULL with `time_limit_unlimited` true for an unlimited job. Children: `_tres`
(kinds `alloc`, `per_job`, `per_socket`, `per_task`, `cpus_per_tres`, `mem_per_tres`, see the
catalog), `_node` (kinds `alloc`, `req`, `exc`, `sched`), `_partition`, `_dependency`.

**`scontrol-job`** (`scontrol_job` and children). The controller's JSON record of every job,
pending array tasks collapsed (section 5). The key is `job_id`. `state` and `state_flags` come
from the JSON state list. Times that Slurm prints as placeholders for an estimate it does not
have (a pending job's start a year ahead, an end in 2163) are NULL with the meaning `no estimate`.
`time_limit_s` and `time_min_s` were minutes in the JSON and are seconds here; `memory_per_node_bytes`
and `memory_per_cpu_bytes` were MiB and are bytes. `thread_spec` is NULL where the JSON held the
placeholder 32766. Children: `_tres`, `_node`, `_partition`, `_dependency`,
`_priority_by_partition` (one row per partition a pending job listed, with that partition's
priority) and `_allocation` (one row per allocated node with its CPUs and memory).

**`sprio`** (`sprio_priority`). One row per eligible pending job per partition; a job that is
held, waiting on a dependency or a begin time, or not pending, has no row. The key is (`job_id`,
`partition`). Each priority factor has two columns: `<factor>_weighted`, the integer added into
`priority`, and `<factor>_normalized`, the same factor as a fraction in [0, 1]: `age`, `assoc`,
`fair_share`, `job_size`, `partition`, `qos`, plus `site_weighted` and `nice`. `priority` is the
same number squeue and scontrol-job print. The weights the scheduler applied are not in sprio;
read the `PriorityWeight*` rows of `scontrol_config`.

**`sshare`** (`sshare_share`, `sshare_share_tres`). The fair-share tree, one row per account at
some depth or per user under an account, in Slurm's tree order. The key is `record_no`, the row's
position, because the position is the tree order. `depth` counts the levels (0 is `root`), and
`parent_account` names the account one level up for an account row; a user row has NULL there,
because its parent is its own `account`. `user_name` is NULL on an account row. `fair_share` is the
factor sprio shows; under Fair Tree it is NULL on account rows. `level_fair_share` is NULL with
`level_fair_share_unlimited` true where Slurm printed `inf` (no usage). `usage_raw` is in the
units Slurm keeps, not a duration. The TRES child holds `GrpTRESMins`, `GrpTRESRaw` and
`TRESRunMins` as rows with `unit` `tres_minutes`.

**`sacct`** (`sacct_job`, `sacct_step` and children). Jobs, array tasks and steps that were active
in a time window (`# window:` in the file's header, see `meta.header_line`). Job rows and step
rows are split into two tables by the shape of the printed `JobID`. Successive sacct files have
overlapping windows, so the same job appears in several files as it runs and finishes; the views
`sacct_job_dedup` and `sacct_step_dedup` (section 7) keep one row per job or step. Usage columns
(`max_rss_bytes`, `total_cpu_s`, …) are on step rows only; the `TRESUsage*` lists are the child
`sacct_step_tres_usage`, one row per (`direction`, `stat`, TRES). sacct ran with `--noconvert`, so
its bare memory numbers were bytes. `state` can be `CANCELLED` with `cancelled_by_uid` set.
`time_limit_s` is NULL where sacct printed `Partition_Limit`, which means the partition's limit
applied. Children of the job: `_tres` (`req`, `alloc`), `_node`, `_partition`; of the step:
`_tres`, `_node`, `_tres_usage`.

**`scontrol-node`** (`scontrol_node` and children). One row per node. The key is `node_name`.
`state` is the base word and `state_flags` the `+` parts (`DRAIN`, `PLANNED`, `RESERVED`,
`NOT_RESPONDING`, …). A drained or down node has `reason`, `reason_user` and `reason_at` split
from Slurm's `Reason` text, and `reason_printed` whole. Memory columns were bare MiB and are bytes.
`cpu_effective_count` is the CPUs available to jobs. Children: `_tres` (kinds `cfg` and `alloc`,
from `CfgTRES` and `AllocTRES`), `_gres` (kinds `cfg`, `used`, `drain`, from the `Gres` lines;
`printed` keeps the socket part such as `(S:0-1)`), `_feature` (kinds `available`, `active`),
`_partition`.

**`scontrol-partition`** (`scontrol_partition` and children). One row per partition, including
hidden ones. The key is `partition`. Limits that Slurm prints as `UNLIMITED` are NULL with their
`_unlimited` partner true: `max_time_s`, `max_nodes`, `max_cpus_per_node`, the `*_mem_per_*`
columns. Slurm prints one of each pair `DefMemPerNode`/`DefMemPerCPU` and
`MaxMemPerNode`/`MaxMemPerCPU`, so one of each pair is NULL. The access lists `AllowAccounts`,
`AllowGroups`, `AllowQos`, `DenyAccounts`, `DenyQos` and `AllocNodes` are the child `_access` by
`kind`, and a list printed as `ALL` sets `is_<kind>_all`. Children: `_node` (the `Nodes`
hostlist), `_tres` (kinds `tres` and `billing_weight`), `_access`.

**`scontrol-reservation`** (`scontrol_reservation` and children). One row per reservation. The
key is `reservation`. `start_at`, `end_at` and `duration_s` describe the window; `flags` is a
list. Children: `_node`, `_tres`, `_access` (kinds `user`, `account`, `group`, with `negated` for a
`-name` entry).

**`scontrol-config`** (`scontrol_config`). The controller's configuration in long form: one row
per setting, keyed on (`section`, `key`). `section` is `main`, a plugin heading such as
`Cgroup Support Configuration`, or `status` for the `as_of` row and the controller status lines.
`value_printed` is the value as printed, with `(null)`, `none` and `UNLIMITED` kept as words. For a
few keys one typed column is filled: `value_int`, `value_s`, `value_bool`, `value_bytes` or
`value_at`; `meta.column_catalog` says which. Every other key has `value_printed` only.

**`sacctmgr-assoc`** (`sacctmgr_assoc` and children). One row per association of this cluster's
accounting tree. The key is `assoc_id`. An account association has `user_name` NULL and
`parent_account` set (NULL on the root); a user association has `user_name` set and
`parent_account` NULL. Scalar limits (`grp_jobs`, `max_submit_jobs`, `max_wall_s`, …) are columns
with `_unlimited` partners; `priority` and `min_priority_threshold` are "unlimited" when Slurm has
none set. Children: `_qos` (the allowed QOS, one per row) and `_tres_limit` (the TRES limits, with
Slurm's `limit_name` such as `GrpTRES` or `MaxTRESMinsPerJob` and the `json_path` they came from).

**`sacctmgr-qos`** (`sacctmgr_qos` and children). One row per QOS known to the accounting
database; they are not per cluster. The key is `qos_id`, and `qos` is unique too. Note that a QOS
may be named `unlimited`: no word is a sentinel in a name column. Scalar limits are columns with
`_unlimited` partners; `preempt_mode` and `flags` are lists; `grace_time_s` and
`preempt_exempt_time_s` are seconds. Children: `_preempt` (the QOS this one may preempt) and
`_tres_limit`, with the same `limit_name` vocabulary as the association limits.

The tables of each source, with their grain, key, shape and `kind` values:

**`squeue`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.squeue_job` | one per job or array task | `job_ref` | — | — |
| `core.squeue_job_partition` | one per listed partition | `job_ref`, `ord` | partition_list | — |
| `core.squeue_job_node` | one per node per kind | `job_ref`, `kind`, `ord` | node_list | `alloc`, `req`, `exc`, `sched` |
| `core.squeue_job_tres` | one per TRES item per kind | `job_ref`, `kind`, `ord` | tres | `alloc`, `per_task`, `per_job`, `per_socket`, `cpus_per_tres`, `mem_per_tres` |
| `core.squeue_job_dependency` | one per dependency item | `job_ref`, `ord` | dependency | — |

**`sprio`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.sprio_priority` | one per eligible pending job per partition | `job_id`, `partition` | — | — |

**`sshare`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.sshare_share` | one per tree row | `record_no` | — | — |
| `core.sshare_share_tres` | one per TRES item per kind | `record_no`, `kind`, `ord` | tres | `grp_tres_mins`, `grp_tres_raw`, `tres_run_mins` |

**`sacct`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.sacct_job` | one per job or array-task row | `job_ref` | — | — |
| `core.sacct_job_partition` | one per listed partition | `job_ref`, `ord` | partition_list | — |
| `core.sacct_job_node` | one per node per kind | `job_ref`, `kind`, `ord` | node_list | `alloc`, `failed` |
| `core.sacct_job_tres` | one per TRES item per kind | `job_ref`, `kind`, `ord` | tres | `alloc`, `req` |
| `core.sacct_step` | one per step row | `job_ref`, `step_name` | — | — |
| `core.sacct_step_node` | one per node | `job_ref`, `step_name`, `ord` | node_list | — |
| `core.sacct_step_tres` | one per TRES item | `job_ref`, `step_name`, `ord` | tres | — |
| `core.sacct_step_tres_usage` | one per TRES per direction and statistic | `job_ref`, `step_name`, `direction`, `stat`, `ord` | — | — |

**`scontrol-node`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.scontrol_node` | one per node | `node_name` | — | — |
| `core.scontrol_node_partition` | one per listed partition | `node_name`, `ord` | partition_list | — |
| `core.scontrol_node_feature` | one per name per kind | `node_name`, `kind`, `ord` | name_list | `available`, `active` |
| `core.scontrol_node_tres` | one per TRES item per kind | `node_name`, `kind`, `ord` | tres | `cfg`, `alloc` |
| `core.scontrol_node_gres` | one per TRES item per kind | `node_name`, `kind`, `ord` | tres | `cfg`, `used`, `drain` |

**`scontrol-partition`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.scontrol_partition` | one per partition | `partition` | — | — |
| `core.scontrol_partition_node` | one per node | `partition`, `ord` | node_list | — |
| `core.scontrol_partition_tres` | one per TRES item per kind | `partition`, `kind`, `ord` | tres | `tres`, `billing_weight` |
| `core.scontrol_partition_access` | one per name per kind | `partition`, `kind`, `ord` | name_list | `allow_account`, `allow_group`, `allow_qos`, `deny_account`, `deny_qos`, `alloc_node` |

**`scontrol-reservation`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.scontrol_reservation` | one per reservation | `reservation` | — | — |
| `core.scontrol_reservation_node` | one per node | `reservation`, `ord` | node_list | — |
| `core.scontrol_reservation_tres` | one per TRES item | `reservation`, `ord` | tres | — |
| `core.scontrol_reservation_access` | one per name per kind | `reservation`, `kind`, `ord` | name_list | `user`, `account`, `group` |

**`scontrol-config`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.scontrol_config` | one per setting or status line | `section`, `key` | — | — |

**`scontrol-job`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.scontrol_job` | one per job record (pending tasks collapsed) | `job_id` | — | — |
| `core.scontrol_job_partition` | one per listed partition | `job_id`, `ord` | partition_list | — |
| `core.scontrol_job_node` | one per node per kind | `job_id`, `kind`, `ord` | node_list | `alloc`, `req`, `exc`, `sched`, `failed` |
| `core.scontrol_job_tres` | one per TRES item per kind | `job_id`, `kind`, `ord` | tres | `alloc`, `req`, `per_job`, `per_node`, `per_socket`, `per_task`, `cpus_per_tres`, `mem_per_tres` |
| `core.scontrol_job_dependency` | one per dependency item | `job_id`, `ord` | dependency | — |
| `core.scontrol_job_priority_by_partition` | one per (job, partition) priority | `job_id`, `partition` | — | — |
| `core.scontrol_job_allocation` | one per allocated node | `job_id`, `node_name` | — | — |

**`sacctmgr-assoc`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.sacctmgr_assoc` | one per association | `assoc_id` | — | — |
| `core.sacctmgr_assoc_qos` | one per name | `assoc_id`, `ord` | name_list | — |
| `core.sacctmgr_assoc_tres_limit` | one per TRES item | `assoc_id`, `limit_name`, `ord` | tres | `GrpTRES`, `GrpTRESMins`, `GrpTRESRunMins`, `MaxTRESPerJob`, `MaxTRESPerNode`, `MaxTRESMinsPerJob`, `MaxTRESRunMins` |

**`sacctmgr-qos`**

| Table | One row per | Key within a file | Shape | `kind` values |
|---|---|---|---|---|
| `core.sacctmgr_qos` | one per QOS | `qos_id` | — | — |
| `core.sacctmgr_qos_preempt` | one per name | `qos_id`, `ord` | name_list | — |
| `core.sacctmgr_qos_tres_limit` | one per TRES item | `qos_id`, `limit_name`, `ord` | tres | `GrpTRES`, `GrpTRESMins`, `GrpTRESRunMins`, `MaxTRESPerJob`, `MaxTRESPerNode`, `MaxTRESPerUser`, `MaxTRESPerAccount`, `MaxTRESMinsPerJob`, `MaxTRESRunMinsPerUser`, `MaxTRESRunMinsPerAccount`, `MinTRESPerJob` |

## 7. The views and the usable-file rule

A view selects rows of exactly one `core` table. It adds no column and computes nothing. You can
always get the same rows from the table; the views save you the one sub-query every tool writes.

**Usable and newest.** A file is *usable* when its `meta.source_file` row has `ingest_status`
`ok` or `partial` and `exit_status` 0. A file whose Slurm command exited non-zero, or whose
transaction failed, is skipped. A file with a `# warning:` line is usable. The *newest* file is
the one with the greatest `captured_at`, then the greatest `file_id` when two carry the same
stamp.

**`core.latest_<table>`**, one per `core` table. It holds every row of each cluster's newest
usable file of that table's source. `latest_squeue_job` is the queue as of the last good squeue
snapshot; `latest_scontrol_node` the nodes as of the last good node snapshot. A child's view picks
the same file as its parent's view, so `latest_squeue_job` and `latest_squeue_job_tres` join
exactly on `file_id` and `job_ref`. Two `latest_` views of *different* sources can show files
captured minutes apart; their `file_id` and `captured_at` say which. In a store built from one
bundle, every `latest_` view equals its table.

**`core.sacct_job_dedup` and `core.sacct_step_dedup`.** sacct windows overlap, so a job appears
in several files. These views keep, for each (`cluster`, `job_ref`, `submit_at`) or (`cluster`,
`job_ref`, `step_name`, `submit_at`), the row from the newest usable file that holds it. A job
that has left the window stays in the view with its last row; `latest_sacct_job` would show
only the jobs in the one newest file. To reach a dedup row's children, join on its `file_id`:
`sacct_job_tres` and the others have no `_dedup` view of their own, and the row's `file_id`
picks the right file. One thing to know: a requeued job gets a new `Submit` time, so it appears
twice in the dedup view, once per submission (section 14).

| View | Reads | Grain | Key |
|---|---|---|---|
| `core.latest_squeue_job` | `core.squeue_job` | one per job or array task, from each cluster's newest usable file | `job_ref`, `cluster` |
| `core.latest_squeue_job_partition` | `core.squeue_job_partition` | one per listed partition, from each cluster's newest usable file | `job_ref`, `ord`, `cluster` |
| `core.latest_squeue_job_node` | `core.squeue_job_node` | one per node per kind, from each cluster's newest usable file | `job_ref`, `kind`, `ord`, `cluster` |
| `core.latest_squeue_job_tres` | `core.squeue_job_tres` | one per TRES item per kind, from each cluster's newest usable file | `job_ref`, `kind`, `ord`, `cluster` |
| `core.latest_squeue_job_dependency` | `core.squeue_job_dependency` | one per dependency item, from each cluster's newest usable file | `job_ref`, `ord`, `cluster` |
| `core.latest_sprio_priority` | `core.sprio_priority` | one per eligible pending job per partition, from each cluster's newest usable file | `job_id`, `partition`, `cluster` |
| `core.latest_sshare_share` | `core.sshare_share` | one per tree row, from each cluster's newest usable file | `record_no`, `cluster` |
| `core.latest_sshare_share_tres` | `core.sshare_share_tres` | one per TRES item per kind, from each cluster's newest usable file | `record_no`, `kind`, `ord`, `cluster` |
| `core.latest_sacct_job` | `core.sacct_job` | one per job or array-task row, from each cluster's newest usable file | `job_ref`, `cluster` |
| `core.latest_sacct_job_partition` | `core.sacct_job_partition` | one per listed partition, from each cluster's newest usable file | `job_ref`, `ord`, `cluster` |
| `core.latest_sacct_job_node` | `core.sacct_job_node` | one per node per kind, from each cluster's newest usable file | `job_ref`, `kind`, `ord`, `cluster` |
| `core.latest_sacct_job_tres` | `core.sacct_job_tres` | one per TRES item per kind, from each cluster's newest usable file | `job_ref`, `kind`, `ord`, `cluster` |
| `core.latest_sacct_step` | `core.sacct_step` | one per step row, from each cluster's newest usable file | `job_ref`, `step_name`, `cluster` |
| `core.latest_sacct_step_node` | `core.sacct_step_node` | one per node, from each cluster's newest usable file | `job_ref`, `step_name`, `ord`, `cluster` |
| `core.latest_sacct_step_tres` | `core.sacct_step_tres` | one per TRES item, from each cluster's newest usable file | `job_ref`, `step_name`, `ord`, `cluster` |
| `core.latest_sacct_step_tres_usage` | `core.sacct_step_tres_usage` | one per TRES per direction and statistic, from each cluster's newest usable file | `job_ref`, `step_name`, `direction`, `stat`, `ord`, `cluster` |
| `core.latest_scontrol_node` | `core.scontrol_node` | one per node, from each cluster's newest usable file | `node_name`, `cluster` |
| `core.latest_scontrol_node_partition` | `core.scontrol_node_partition` | one per listed partition, from each cluster's newest usable file | `node_name`, `ord`, `cluster` |
| `core.latest_scontrol_node_feature` | `core.scontrol_node_feature` | one per name per kind, from each cluster's newest usable file | `node_name`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_node_tres` | `core.scontrol_node_tres` | one per TRES item per kind, from each cluster's newest usable file | `node_name`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_node_gres` | `core.scontrol_node_gres` | one per TRES item per kind, from each cluster's newest usable file | `node_name`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_partition` | `core.scontrol_partition` | one per partition, from each cluster's newest usable file | `partition`, `cluster` |
| `core.latest_scontrol_partition_node` | `core.scontrol_partition_node` | one per node, from each cluster's newest usable file | `partition`, `ord`, `cluster` |
| `core.latest_scontrol_partition_tres` | `core.scontrol_partition_tres` | one per TRES item per kind, from each cluster's newest usable file | `partition`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_partition_access` | `core.scontrol_partition_access` | one per name per kind, from each cluster's newest usable file | `partition`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_reservation` | `core.scontrol_reservation` | one per reservation, from each cluster's newest usable file | `reservation`, `cluster` |
| `core.latest_scontrol_reservation_node` | `core.scontrol_reservation_node` | one per node, from each cluster's newest usable file | `reservation`, `ord`, `cluster` |
| `core.latest_scontrol_reservation_tres` | `core.scontrol_reservation_tres` | one per TRES item, from each cluster's newest usable file | `reservation`, `ord`, `cluster` |
| `core.latest_scontrol_reservation_access` | `core.scontrol_reservation_access` | one per name per kind, from each cluster's newest usable file | `reservation`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_config` | `core.scontrol_config` | one per setting or status line, from each cluster's newest usable file | `section`, `key`, `cluster` |
| `core.latest_scontrol_job` | `core.scontrol_job` | one per job record (pending tasks collapsed), from each cluster's newest usable file | `job_id`, `cluster` |
| `core.latest_scontrol_job_partition` | `core.scontrol_job_partition` | one per listed partition, from each cluster's newest usable file | `job_id`, `ord`, `cluster` |
| `core.latest_scontrol_job_node` | `core.scontrol_job_node` | one per node per kind, from each cluster's newest usable file | `job_id`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_job_tres` | `core.scontrol_job_tres` | one per TRES item per kind, from each cluster's newest usable file | `job_id`, `kind`, `ord`, `cluster` |
| `core.latest_scontrol_job_dependency` | `core.scontrol_job_dependency` | one per dependency item, from each cluster's newest usable file | `job_id`, `ord`, `cluster` |
| `core.latest_scontrol_job_priority_by_partition` | `core.scontrol_job_priority_by_partition` | one per (job, partition) priority, from each cluster's newest usable file | `job_id`, `partition`, `cluster` |
| `core.latest_scontrol_job_allocation` | `core.scontrol_job_allocation` | one per allocated node, from each cluster's newest usable file | `job_id`, `node_name`, `cluster` |
| `core.latest_sacctmgr_assoc` | `core.sacctmgr_assoc` | one per association, from each cluster's newest usable file | `assoc_id`, `cluster` |
| `core.latest_sacctmgr_assoc_qos` | `core.sacctmgr_assoc_qos` | one per name, from each cluster's newest usable file | `assoc_id`, `ord`, `cluster` |
| `core.latest_sacctmgr_assoc_tres_limit` | `core.sacctmgr_assoc_tres_limit` | one per TRES item, from each cluster's newest usable file | `assoc_id`, `limit_name`, `ord`, `cluster` |
| `core.latest_sacctmgr_qos` | `core.sacctmgr_qos` | one per QOS, from each cluster's newest usable file | `qos_id`, `cluster` |
| `core.latest_sacctmgr_qos_preempt` | `core.sacctmgr_qos_preempt` | one per name, from each cluster's newest usable file | `qos_id`, `ord`, `cluster` |
| `core.latest_sacctmgr_qos_tres_limit` | `core.sacctmgr_qos_tres_limit` | one per TRES item, from each cluster's newest usable file | `qos_id`, `limit_name`, `ord`, `cluster` |
| `core.sacct_job_dedup` | `core.sacct_job` | one per job across overlapping sacct windows | `cluster`, `job_ref`, `submit_at` |
| `core.sacct_step_dedup` | `core.sacct_step` | one per step across overlapping sacct windows | `cluster`, `job_ref`, `step_name`, `submit_at` |

## 8. `meta`: provenance, trust and the catalogs

`meta` says where every row came from and how far to trust it. Appendix C lists its tables and
columns with their meanings; this section says how to use them.

**The bundle and its files.** `meta.bundle` has the one bundle of the store: its name, where it
was read from, and the first and last `captured_at` of its files. `meta.bundle_file` links it to
its files. `meta.source_file` has one row per file: `source`, `captured_at`, `cluster`, the Slurm
version, the `command` that produced the body (text, never run), `format`, `exit_status`, the
`# warning:` line if any, `item_count` (records, objects or items the body held) and
`ingest_status`. `meta.header_line` keeps every header line of every file exactly, including the
source-specific ones: sacct's `# window:`, sprio's `# names:` and `# blanked:`.

**Trust.** Read `ingest_status`, `exit_status` and `warning` before you trust a file. `ok` means
the whole file loaded. `partial` means it loaded with at least one error-severity issue: a record
that could not be split, a row with no key. `failed` means the transaction was rolled back and
the file has no `core` rows. `unsupported` means the body format was unknown. `meta.parse_issue`
has one row for every oddity the ingest met, with a `code`, a `severity`, the file and position,
what was seen (`detail`) and what the tool did (`action`). Section 10 lists the codes. A store
with no issue is the normal case for a healthy capture.

**The cluster.** `meta.source_file.cluster` is the file's `# cluster:` line, or, when that line
was empty, the name the ingest found in the body or the JSON. Every `core` row copies it. Rows of
a file with no cluster at all have NULL there and form their own group in the views.

**The catalogs.** `meta.table_catalog` has one row per `core` table and view: `grain`,
`key_columns`, `parent_table` (a child's parent, or a view's base table), `shape`, `source`,
`is_view`. `meta.column_catalog` has one row per `core` column: `data_type`, `is_nullable`,
`source_kind` and `source_field` (the Slurm field the column was read from, exactly as Slurm
names it), `unit`, `null_means`, `paired_with`, `enum_values` (the fixed set of values for `kind`
and the like), `is_optional` (Slurm prints the field only when it applies) and `description`. A
tool can read the catalogs instead of hard-coding the schema, and should: a new minor version adds
columns the tool has not seen. For the `meta` and `raw` tables themselves, the same facts are
DuckDB comments: `duckdb_tables().comment` and `duckdb_columns().comment`.

**Runs.** `meta.ingest_run` records every run that wrote the store: when, which tool version, the
arguments, and the outcome. A `rebuild` run drops and rewrites `core` from `raw` and `meta`; the
`meta.parse_issue` rows that the parsers raised then belong to that run.

## 9. `raw`: what it holds and when to touch it

`raw` holds every value of every body as Slurm printed it. With `meta`, it can rebuild each file
byte for byte; that is what the `rebuild` command does. A tool reads `raw` for two reasons only:
to audit a typed value against the text it came from, and to reach a field that `core` does not
map yet. A tool never parses `raw` to get a value that a `core` column already holds.

**Records sources** (squeue, sprio, sshare, sacct): one table per source, `raw.squeue`,
`raw.sprio`, `raw.sshare`, `raw.sacct`. Each has `file_id`, `record_no`, and one `VARCHAR` column
per field of the command's header row, named exactly as Slurm names the field and so quoted in
SQL: `"JobArrayId"`, `"cpus-per-task"`, `"CPUsPerTask"`. DuckDB compares identifiers without
case, so sprio's format specifiers, which differ only by case, carry a suffix: `%A` is the column
`"%A_upper"` and `%a` is `"%a_lower"`. `meta.source_field` has each file's field names in their
printed order, with sprio's titles. In these tables NULL means the field was not in that file's
header row, and the empty string means Slurm printed nothing. A field that first appears in a
later file adds a column; nothing is ever renamed or dropped.

**Text sources** (scontrol node, partition, reservation, config): `raw.text_line` has every
body line exactly (`file_id`, `line_no`, `line`), and `raw.text_kv` the parsed `Key=Value` pairs
(`object_no`, `object_kind`, `object_name`, `key`, `value`, and for config the `section`).

**JSON sources** (scontrol job, sacctmgr assoc and qos): `raw.json_doc` has the document without
its collection, as `JSON`; `raw.json_item` has every item of the collection, whole, with its
`item_no`. DuckDB's JSON functions read them: `item->>'$.job_id'`.

**`raw.unsplittable_record`** holds the stretches of a records body that could not be split into
whole records, as text, with the record numbers they would have taken. A healthy file has none.

## 10. Issue codes and what they mean for trust

Every oddity the ingest met is one row of `meta.parse_issue`, with one of the codes below. An
`error` makes the file `partial`; a `warning` or `info` does not change the file's status. The
views skip a file whose command exited non-zero (`nonzero_exit`) and a file whose transaction
failed (`ingest_failed`); every other file is usable.

Before you trust a file, look at its issues. The ones that matter most to a reader:

- `missing_field`: a field the schema knows was absent from the file, so its column is NULL in
  every row (`not in this file`). A different Slurm release, or a site option.
- `unparsed_value`: a value did not match its column's parser and is NULL; `raw` keeps the text.
- `missing_key` and `key_conflict`: a row had no key or repeated one; it is in `raw` only.
- `blanked_field`: sprio's snapshot script emptied a column after sprio crashed on it.
- `unmapped_field`: Slurm printed a field the schema does not map; it is in `raw` only.
- `nonzero_exit` and `header_warning`: the Slurm command complained; the file is still here.
- `empty_collection`: a source that should have items had none, such as an idle cluster's job
  list or a failed accounting query.

| Code | Severity | Raised by | When | Action |
|---|---|---|---|---|
| `ignored_file` | info | bundle | a file name doesn't match the pattern | skipped |
| `tmp_file` | info | bundle | a *.tmp file (a write in progress) | skipped |
| `duplicate_file` | info | writer | the file's SHA-256 is already in the store | linked to the bundle only |
| `ingest_failed` | error | writer | an exception while writing the file | rolled back; the file is failed and is retried next time |
| `stamp_mismatch` | warning | header | the file-name stamp differs from # captured: | # captured: is used |
| `malformed_header` | error | header | a line that doesn't start with # comes before any # exit: line | header cut there |
| `unknown_header_key` | info | header | a header key not in the contract | kept in meta.header_line |
| `missing_cluster` | warning | writer | no cluster from any fallback | cluster NULL |
| `nonzero_exit` | warning | header | # exit: is not 0 | ingested; the views skip the file |
| `header_warning` | warning | header | a # warning: line | ingested |
| `unsupported_format` | error | reader | an unknown # format:, or a JSON body without exactly one collection | meta only |
| `unknown_source` | info | writer | no source module for the source | meta and raw only |
| `record_resplit` | warning | records | the terminators disagree with the separator count | record re-split |
| `malformed_record` | error | records | a stretch can't be split into whole records | kept whole in raw.unsplittable_record |
| `suspect_record` | warning | records | a newline in a field that may not hold one | values kept |
| `stray_line` | warning | text | a token or line that continues the previous value | appended to that value |
| `duplicate_key` | warning | text | a key repeats in one object | last value in core; both in raw |
| `json_errors` | warning | json | errors or warnings is not empty | kept in raw.json_doc |
| `data_parser_unknown` | info | source module | a data_parser version the module wasn't checked on | newest mapping used |
| `empty_collection` | warning | source module | no items where the source expects some: an idle cluster, or an upstream failure | no core rows |
| `unmapped_field` | info | source module | a field, key or JSON path no table maps and no raw-only line lists | kept in raw |
| `missing_field` | warning | source module | a mapped field, key or path is missing from the file or item | column NULL (not in this file) |
| `blanked_field` | warning | source module | sprio # blanked: lists the specifier | column NULL |
| `unparsed_value` | warning | source module | a value doesn't match its column's parser | column NULL; raw keeps it |
| `unknown_tres_type` | info | source module | a TRES type not covered by the unit rule | unit = 'unknown' |
| `duplicate_mismatch` | warning | source module | a duplicate field differs from its partner | the mapped field wins |
| `derivation_mismatch` | warning | source module | a derivable field disagrees with its derivation | kept in raw |
| `provenance_mismatch` | warning | source module | a source's Cluster field differs from the file's cluster | the provenance cluster wins |
| `key_conflict` | error | source module | a table key repeats within one file | later row kept in raw only |
| `missing_key` | error | source module | a key column of a core row is NULL: its field is missing or did not parse | row kept in raw only |
| `tree_gap` | warning | source module | sshare: a row's depth grows by more than one, or an account row has no parent row | parent_account NULL |
| `paired_list_mismatch` | warning | source module | sacct TRESUsage*: a Node/Task item has no value item for its TRES, or the reverse | the unmatched item is skipped |

## 11. What a tool that reads the store must and must not do

**Do**

- Depend on `core` and `meta` only: the table, column and view names, their types, and the
  catalogs. Read the catalogs for units and NULL meanings instead of hard-coding them.
- Check the major schema version when you open a store, and refuse a different one.
- Open the store read-only.
- Filter on `cluster` and on `captured_at` or `file_id`. Start from the `latest_` views unless
  you want history within the bundle.
- Join sources on the shared columns of section 5, and add `cluster` to every cross-source join.
- Read NULL as the catalog's `null_means` says. Check the `_unlimited` partner before you
  compare a limit.
- Treat `TIMESTAMP` values as UTC.

**Do not**

- Do not parse `raw`, a `_printed` column or a `command` to get a value that a typed column
  already holds. If a value you need is only in `raw`, that is a gap to report, not a reason to
  write a parser.
- Do not merge the sources into one job table or one node table. They were captured at different
  moments and at different grains; keep them apart and join them.
- Do not read NULL as zero, as "unlimited" or as "unknown"; it is whichever the catalog says.
- Do not compare `job_id` across squeue and scontrol-job for array tasks; use `job_ref`, or
  `array_job_id` to the collapsed record.
- Do not convert a `TIMESTAMP` as local time, and do not add a zone to it.
- Do not write to the store. The ingest tool owns it.
- Do not ship the example store, or any store built from a real cluster, outside the project:
  it holds real user names, paths and command lines.

## 12. Recipes

Worked queries that show the keys, the views and the conventions in use. Every recipe runs as it
is against any store at this schema version, and a test runs each one against the example store.
They are mechanical: they join and select, and draw no conclusion about the cluster.

### 1. The queue now

How many jobs are in each state in the newest squeue snapshot?

```sql
SELECT state, count(*) AS jobs
FROM core.latest_squeue_job
GROUP BY state
ORDER BY jobs DESC
```

`core.latest_squeue_job` holds the rows of each cluster's newest usable squeue file, so no file has to be chosen by hand. `state` is the base word; squeue prints no flags.

### 2. Pending jobs by partition and reason

How many jobs wait in each partition, and for which reason?

```sql
SELECT p.partition, j.reason, count(*) AS jobs
FROM core.latest_squeue_job AS j
JOIN core.latest_squeue_job_partition AS p USING (file_id, job_ref)
WHERE j.state = 'PENDING'
GROUP BY p.partition, j.reason
ORDER BY jobs DESC, p.partition, j.reason
```

A pending job may list several partitions. Then `j.partition` is NULL and the child table `squeue_job_partition` has one row per listed partition, so the join counts the job once per partition. The join on `file_id` and `job_ref` is the child's key.

### 3. One job in three sources

What do squeue, scontrol and sacct each say about the same running job?

```sql
WITH one_job AS (
    SELECT job_ref
    FROM core.latest_squeue_job
    WHERE state = 'RUNNING' AND array_task_id IS NULL
    ORDER BY job_id
    LIMIT 1
)
SELECT 'squeue' AS source, q.file_id, q.captured_at, q.job_ref, q.state, q.partition
FROM core.latest_squeue_job AS q JOIN one_job USING (job_ref)
UNION ALL
SELECT 'scontrol-job', c.file_id, c.captured_at, c.job_ref, c.state, c.partition
FROM core.latest_scontrol_job AS c JOIN one_job USING (job_ref)
UNION ALL
SELECT 'sacct', s.file_id, s.captured_at, s.job_ref, s.state, s.partition
FROM core.sacct_job_dedup AS s JOIN one_job USING (job_ref)
ORDER BY captured_at
```

`job_ref` is the same printed identity in the three sources, so it is the join key for a job or an expanded array task. Each row carries its own file's `captured_at`: the three files were captured seconds apart, and the states can differ. Replace the `one_job` clause with your own `job_ref`.

### 4. An array: its pending tasks and its collapsed record

How do the pending tasks of one array appear in squeue and in scontrol-job?

```sql
WITH biggest AS (
    SELECT array_job_id
    FROM core.latest_squeue_job
    WHERE state = 'PENDING' AND array_task_id IS NOT NULL
    GROUP BY array_job_id
    ORDER BY count(*) DESC, array_job_id
    LIMIT 1
)
SELECT 'squeue task' AS row_kind, q.job_ref, q.array_task_id,
       NULL AS array_task_range, NULL AS array_task_throttle, q.state
FROM core.latest_squeue_job AS q JOIN biggest USING (array_job_id)
UNION ALL
SELECT 'scontrol-job record', c.job_ref, c.array_task_id,
       c.array_task_range, c.array_task_throttle, c.state
FROM core.latest_scontrol_job AS c JOIN biggest ON c.job_id = biggest.array_job_id
ORDER BY row_kind, array_task_id
```

squeue prints one row per pending task, `N_k`. scontrol-job keeps the tasks that have not started in one record whose `job_ref` is the array's id `N`, with the task expression in `array_task_range` and `array_task_throttle`. To find that record from a task row, join the task's `array_job_id` to `scontrol_job.job_id`, not `job_ref` to `job_ref`.

### 5. A job's priority factors, per partition

Where does each pending job's priority come from, in each partition it listed?

```sql
SELECT s.job_id, s.partition,
       s.priority AS sprio_priority, b.priority AS scontrol_priority,
       s.age_weighted, s.fair_share_weighted, s.job_size_weighted,
       s.partition_weighted, s.qos_weighted, s.assoc_weighted, s.site_weighted, s.nice
FROM core.latest_sprio_priority AS s
JOIN core.latest_scontrol_job_priority_by_partition AS b USING (job_id, partition)
ORDER BY s.priority DESC, s.job_id, s.partition
```

sprio has one row per eligible pending job per partition, keyed on (`job_id`, `partition`); it has no array task index, so it joins on `job_id`. The `_weighted` columns are the integers added up into `priority`; the `_normalized` columns are the same factors as fractions. scontrol-job's per-partition priority is the same number.

### 6. The priority weights

Which weights did the scheduler apply to the priority factors?

```sql
SELECT key, value_printed, value_int
FROM core.latest_scontrol_config
WHERE section = 'main' AND key LIKE 'PriorityWeight%'
ORDER BY key
```

`core.scontrol_config` is in long form: one row per setting, keyed on (`section`, `key`), with the value as printed in `value_printed` and, for a few keys, one typed column filled. `PriorityWeightTRES` prints `(null)` when unset, so its `value_int` is NULL while `value_printed` keeps the word.

### 7. A node's configured and allocated resources

How many CPUs, how much memory and how many GPUs does each node have, and how much of that is allocated?

```sql
SELECT n.node_name, n.state, n.state_flags,
       n.cpu_count, n.cpu_alloc_count, n.real_memory_bytes, n.alloc_memory_bytes,
       cfg.value AS gpus_configured, alloc.value AS gpus_allocated
FROM core.latest_scontrol_node AS n
LEFT JOIN core.latest_scontrol_node_tres AS cfg
  ON cfg.file_id = n.file_id AND cfg.node_name = n.node_name
 AND cfg.kind = 'cfg' AND cfg.tres_type = 'gres' AND cfg.tres_name = 'gpu'
LEFT JOIN core.latest_scontrol_node_tres AS alloc
  ON alloc.file_id = n.file_id AND alloc.node_name = n.node_name
 AND alloc.kind = 'alloc' AND alloc.tres_type = 'gres' AND alloc.tres_name = 'gpu'
ORDER BY n.node_name
```

CPU and memory totals are columns on the node row; memory is in bytes. The TRES child `scontrol_node_tres` has one row per TRES item with `kind` `cfg` (configured) or `alloc` (allocated), a `tres_type`, a `tres_name` (`gpu`, or a model such as `gpu:a100`), a `value` and its `unit`. A node without GPUs has no `gres` rows, hence the LEFT JOINs.

### 8. Nodes per partition, both ways

Do the partitions' node lists and the nodes' partition lists agree?

```sql
WITH from_partitions AS (
    SELECT partition, count(*) AS nodes_listed_by_partition
    FROM core.latest_scontrol_partition_node
    GROUP BY partition
), from_nodes AS (
    SELECT partition, count(*) AS nodes_naming_partition
    FROM core.latest_scontrol_node_partition
    GROUP BY partition
)
SELECT coalesce(p.partition, n.partition) AS partition,
       p.nodes_listed_by_partition, n.nodes_naming_partition
FROM from_partitions AS p
FULL JOIN from_nodes AS n USING (partition)
ORDER BY partition
```

Membership is stored from both sides: a partition's `Nodes` hostlist is expanded into `scontrol_partition_node`, one row per node, and a node's `Partitions` list into `scontrol_node_partition`, one row per partition. The two files were captured one second apart, so the counts should agree.

### 9. Drained nodes and their reasons

Which nodes are drained, by whom, since when, and why?

```sql
SELECT node_name, state, state_flags, reason, reason_user, reason_at, reason_printed
FROM core.latest_scontrol_node
WHERE list_contains(state_flags, 'DRAIN')
ORDER BY reason_at, node_name
```

A node state such as `MIXED+DRAIN` is split into the base word `state` and the list `state_flags`; `state_printed` keeps the whole. The `Reason` text is split into `reason`, `reason_user` and `reason_at`, and `reason_printed` keeps it as printed.

### 10. A user's association, shares and limits

Which association does a user run under, what are its shares and fair-share values, and which QOS with which limits may it use?

```sql
WITH one_user AS (
    SELECT user_name
    FROM core.latest_squeue_job
    WHERE user_name IS NOT NULL
    GROUP BY user_name
    ORDER BY count(*) DESC, user_name
    LIMIT 1
)
SELECT a.account, a.user_name, a.partition, a.assoc_id, a.shares_raw, a.default_qos,
       a.max_submit_jobs, a.max_submit_jobs_unlimited,
       a.grp_submit_jobs, a.grp_submit_jobs_unlimited,
       s.fair_share, s.usage_effective, s.level_fair_share, s.level_fair_share_unlimited,
       q.qos AS allowed_qos, l.max_wall_s, l.max_wall_unlimited,
       l.max_jobs_per_user, l.max_jobs_per_user_unlimited
FROM core.latest_sacctmgr_assoc AS a
JOIN one_user USING (user_name)
LEFT JOIN core.latest_sshare_share AS s
  ON s.cluster = a.cluster AND s.assoc_id = a.assoc_id
LEFT JOIN core.latest_sacctmgr_assoc_qos AS q
  ON q.file_id = a.file_id AND q.assoc_id = a.assoc_id
LEFT JOIN core.latest_sacctmgr_qos AS l ON l.qos = q.qos
ORDER BY a.account, a.partition, q.ord
```

`assoc_id` joins an association to its sshare row. A limit is a number with a paired `_unlimited` column: NULL with `_unlimited` true means no limit, never a large number. The allowed QOS are a child table, one row per QOS in `ord` order, and each name joins `sacctmgr_qos` on `qos`. QOS are not per cluster, so that join needs no `cluster`.

### 11. Steps with their measured memory

Which steps used the most memory, and where was the maximum measured?

```sql
SELECT s.job_ref, s.step_name, s.state, s.elapsed_s,
       s.max_rss_bytes, s.max_rss_node, s.max_rss_task,
       u.value AS mem_from_tres_usage, u.unit, u.node_name AS usage_node, u.task_id AS usage_task
FROM core.sacct_step_dedup AS s
LEFT JOIN core.sacct_step_tres_usage AS u
  ON u.file_id = s.file_id AND u.job_ref = s.job_ref AND u.step_name = s.step_name
 AND u.direction = 'in' AND u.stat = 'max' AND u.tres_type = 'mem'
WHERE s.max_rss_bytes IS NOT NULL
ORDER BY s.max_rss_bytes DESC, s.job_ref, s.step_name
LIMIT 20
```

Usage lives on step rows, never on job rows. `core.sacct_step_dedup` keeps one row per step across overlapping sacct windows, keyed on (`cluster`, `job_ref`, `step_name`, `submit_at`). The `TRESUsage*` lists are the child `sacct_step_tres_usage`, one row per (`direction`, `stat`, TRES); its `mem` value equals `max_rss_bytes`.

### 12. Reservations and their nodes

Which reservations exist, when do they hold, and how many nodes do they take?

```sql
SELECT r.reservation, r.state, r.start_at, r.end_at, r.duration_s, r.duration_unlimited,
       r.flags, r.node_count, count(n.node_name) AS nodes_in_child,
       r.partition, r.users_printed, r.accounts_printed
FROM core.latest_scontrol_reservation AS r
LEFT JOIN core.latest_scontrol_reservation_node AS n USING (file_id, reservation)
GROUP BY ALL
ORDER BY r.start_at, r.reservation
```

Times are `TIMESTAMP` columns in UTC and durations are seconds. `flags` is a `VARCHAR[]` of Slurm's flag words. The node list is expanded into a child table, so `node_count` and the child's row count agree. The access lists are kept as printed and also split into `scontrol_reservation_access`, with `negated` for a leading minus.

### 13. The files and their issues

Which files does the store hold, are they usable, and what did the ingest flag?

```sql
SELECT f.file_id, f.source, f.captured_at, f.cluster, f.ingest_status, f.exit_status,
       f.warning, f.item_count,
       count(i.issue_id) AS issues,
       list_sort(list(DISTINCT i.code) FILTER (WHERE i.code IS NOT NULL)) AS issue_codes
FROM meta.source_file AS f
LEFT JOIN meta.parse_issue AS i USING (file_id)
GROUP BY ALL
ORDER BY f.captured_at, f.file_id
```

`meta.source_file` is the file list and the trust record. A file is usable, and shown by the views, when `ingest_status` is `ok` or `partial` and `exit_status` is 0. `meta.parse_issue` holds every oddity the ingest met, with a code, a severity and what the tool did; an `error` makes the file `partial`.

### 14. Reading the catalog at run time

Which columns of a table carry a unit, and what does NULL mean in each?

```sql
SELECT column_name, data_type, unit, null_means, paired_with, source_field, description
FROM meta.column_catalog
WHERE table_name = 'core.squeue_job' AND unit IS NOT NULL
ORDER BY column_no
```

`meta.column_catalog` describes every `core` column: its type, its unit, what NULL means, the column it is paired with, and the Slurm field it was read from. A tool can read it instead of hard-coding the schema. `meta.table_catalog` does the same for tables and views: grain, key, parent, shape.

## 13. The example store

The store that travels with this document was built from one real bundle, captured on a
production cluster. It holds **real user names, uids, home paths, job names, comments and command
lines.** It is for development inside the project. Do not publish it, do not put it in version
control, and do not send its contents to an external service. A table of counts, as below, is
fine; a row of `squeue_job` is not.

What it holds, as the ingest tool's `describe` command reported it:

- **Bundle** `sq-20261113-test002`, status `ok`, 11 files captured from 2026-11-14T03:46:58Z to 2026-11-14T03:47:17Z.
- **Clusters:** `demo`.
- **Slurm versions:** `slurm 26.05.4`.
- **Issues:** none.

| Source | Files | Captured | Statuses |
|---|---|---|---|
| `sacct` | 1 | 2026-11-14T03:47:17Z to 2026-11-14T03:47:17Z | `ok` 1 |
| `sacctmgr-assoc` | 1 | 2026-11-14T03:47:14Z to 2026-11-14T03:47:14Z | `ok` 1 |
| `sacctmgr-qos` | 1 | 2026-11-14T03:47:16Z to 2026-11-14T03:47:16Z | `ok` 1 |
| `scontrol-config` | 1 | 2026-11-14T03:47:13Z to 2026-11-14T03:47:13Z | `ok` 1 |
| `scontrol-job` | 1 | 2026-11-14T03:46:59Z to 2026-11-14T03:46:59Z | `ok` 1 |
| `scontrol-node` | 1 | 2026-11-14T03:47:12Z to 2026-11-14T03:47:12Z | `ok` 1 |
| `scontrol-partition` | 1 | 2026-11-14T03:47:13Z to 2026-11-14T03:47:13Z | `ok` 1 |
| `scontrol-reservation` | 1 | 2026-11-14T03:47:13Z to 2026-11-14T03:47:13Z | `ok` 1 |
| `sprio` | 1 | 2026-11-14T03:47:09Z to 2026-11-14T03:47:09Z | `ok` 1 |
| `squeue` | 1 | 2026-11-14T03:46:58Z to 2026-11-14T03:46:58Z | `ok` 1 |
| `sshare` | 1 | 2026-11-14T03:47:09Z to 2026-11-14T03:47:09Z | `ok` 1 |

| Table | Rows |
|---|---|
| `core.sacct_job` | 15,420 |
| `core.sacct_job_node` | 9,011 |
| `core.sacct_job_partition` | 16,653 |
| `core.sacct_job_tres` | 105,906 |
| `core.sacct_step` | 24,897 |
| `core.sacct_step_node` | 25,124 |
| `core.sacct_step_tres` | 93,129 |
| `core.sacct_step_tres_usage` | 342,624 |
| `core.sacctmgr_assoc` | 11,717 |
| `core.sacctmgr_assoc_qos` | 15,903 |
| `core.sacctmgr_assoc_tres_limit` | 2 |
| `core.sacctmgr_qos` | 157 |
| `core.sacctmgr_qos_preempt` | 1 |
| `core.sacctmgr_qos_tres_limit` | 170 |
| `core.scontrol_config` | 237 |
| `core.scontrol_job` | 11,048 |
| `core.scontrol_job_allocation` | 5,187 |
| `core.scontrol_job_dependency` | 1,346 |
| `core.scontrol_job_node` | 194,582 |
| `core.scontrol_job_partition` | 12,325 |
| `core.scontrol_job_priority_by_partition` | 4,049 |
| `core.scontrol_job_tres` | 84,732 |
| `core.scontrol_node` | 1,317 |
| `core.scontrol_node_feature` | 5,374 |
| `core.scontrol_node_gres` | 298 |
| `core.scontrol_node_partition` | 4,880 |
| `core.scontrol_node_tres` | 6,603 |
| `core.scontrol_partition` | 157 |
| `core.scontrol_partition_access` | 633 |
| `core.scontrol_partition_node` | 4,880 |
| `core.scontrol_partition_tres` | 833 |
| `core.scontrol_reservation` | 21 |
| `core.scontrol_reservation_access` | 27 |
| `core.scontrol_reservation_node` | 1,350 |
| `core.scontrol_reservation_tres` | 21 |
| `core.sprio_priority` | 4,364 |
| `core.squeue_job` | 15,798 |
| `core.squeue_job_dependency` | 1,853 |
| `core.squeue_job_node` | 243,968 |
| `core.squeue_job_partition` | 17,930 |
| `core.squeue_job_tres` | 86,117 |
| `core.sshare_share` | 11,717 |
| `core.sshare_share_tres` | 867,058 |
| `raw.json_doc` | 3 |
| `raw.json_item` | 22,922 |
| `raw.sacct` | 40,317 |
| `raw.sprio` | 4,364 |
| `raw.squeue` | 15,798 |
| `raw.sshare` | 11,717 |
| `raw.text_kv` | 51,993 |
| `raw.text_line` | 23,575 |
| `raw.unsplittable_record` | 0 |

The bundle's eleven files were captured within twenty seconds of each other, one per source, and
every one loaded with no issue. So every `latest_` view equals its table, and the dedup views
equal `sacct_job` and `sacct_step`. A store built from a directory that collected files over time
would differ: several files per source, and the views would matter.

How it was made, for the record:

```bash
uv run slurmsnap-ingest ingest --store example.duckdb <bundle>.tgz
uv run slurmsnap-ingest describe --store example.duckdb --json
```

## 14. Known gaps and open questions

These are the places where the store's reading of Slurm's output is not yet confirmed, or where
Slurm's behaviour changes how the data should be read. A tool should know them.

- **A requeued job has a new `Submit` time.** Confirmed on a test cluster: after `scontrol
  requeue`, sacct's `Submit` is the time of the requeue. The dedup views key on `submit_at`, so a
  job requeued between two sacct windows of one bundle appears twice in `sacct_job_dedup`, once
  per submission. Whether the key should drop `submit_at` is an open decision.
- **`batch_flag` is a counter, not a boolean.** squeue prints 0 for a job without a script, 1
  for a batch job, and 2 to 5 on some requeued jobs. `is_batch` is `batch_flag > 0`. One
  `scontrol requeue` of a running job did not increase it on the test cluster; which path does is
  not known. The JSON of scontrol-job has a boolean `is_batch` and a `restart_count` instead.
- **Heterogeneous jobs are untested on real data.** The parsers read `N+M`, and the test cluster
  showed squeue printing `49+0`, `49+1` and sacct the same with `JobIDRaw` plain. No real bundle
  has held one; `het_job_id` and `het_job_offset` are NULL in the example store.
- **sacct's bare sizes are bytes** (`max_rss_bytes` and the others). This rests on one equality
  in the example: every step's `MaxRSS` equals the `mem` item of its `TRESUsageInMax`. No step
  with a known allocation has confirmed the absolute scale.
- **`sshare_share_tres` rows from `GrpTRESRaw` carry `unit` `tres_minutes`,** as the other two
  lists do. That unit is from Slurm's documentation, not from a measurement.
- **`scontrol_config` types a few keys only.** `PriorityWeightTRES` prints `(null)` on the
  example cluster and so has `value_int` NULL; a cluster that sets it prints a list such as
  `CPU=1000,Mem=...`, which stays in `value_printed`. Keys that print `UNLIMITED` have no typed
  column.
- **`tmp_disk_bytes`** of a node is read as bare MiB, as Slurm documents `TmpDisk`; every example
  node prints 0.
- **The CPU frequency fields of sacct steps** stay as printed (`req_cpu_freq_min_printed` and
  the others). The test cluster showed kHz with a decimal suffix, `1G` for 1,000,000 kHz, or the
  words `Low`, `Medium`, `High`, `Unknown`, and a governor word.
- **Placeholders that became NULL.** scontrol-job's `thread_spec` is 32766 on every job where
  no thread specialization is set, and `core_spec` is 0 then; squeue's `NumTasks` can print
  4294967294. All three are NULL with the meaning `placeholder`.
- **Partition QOS `N/A`** means no partition QOS and is NULL; a QOS named `N/A` could not be told
  apart. No such QOS exists on the example cluster.

## Appendix A. The `core` tables and views

Every `core` table, with its columns. The same facts are in `meta.table_catalog` and
`meta.column_catalog` at run time. "Source" is the Slurm field the column was read from, exactly
as Slurm names it; `provenance`, `position` and `derived` columns have no source field. A
"raw-only" field is one the store keeps in `raw` on purpose, because a column already carries the
same fact.

| Table | Source | Grain | Key within a file | Shape | Parent |
|---|---|---|---|---|---|
| `core.squeue_job` | `squeue` | one per job or array task | `job_ref` | — | — |
| `core.squeue_job_partition` | `squeue` | one per listed partition | `job_ref`, `ord` | partition_list | `core.squeue_job` |
| `core.squeue_job_node` | `squeue` | one per node per kind | `job_ref`, `kind`, `ord` | node_list | `core.squeue_job` |
| `core.squeue_job_tres` | `squeue` | one per TRES item per kind | `job_ref`, `kind`, `ord` | tres | `core.squeue_job` |
| `core.squeue_job_dependency` | `squeue` | one per dependency item | `job_ref`, `ord` | dependency | `core.squeue_job` |
| `core.sprio_priority` | `sprio` | one per eligible pending job per partition | `job_id`, `partition` | — | — |
| `core.sshare_share` | `sshare` | one per tree row | `record_no` | — | — |
| `core.sshare_share_tres` | `sshare` | one per TRES item per kind | `record_no`, `kind`, `ord` | tres | `core.sshare_share` |
| `core.sacct_job` | `sacct` | one per job or array-task row | `job_ref` | — | — |
| `core.sacct_job_partition` | `sacct` | one per listed partition | `job_ref`, `ord` | partition_list | `core.sacct_job` |
| `core.sacct_job_node` | `sacct` | one per node per kind | `job_ref`, `kind`, `ord` | node_list | `core.sacct_job` |
| `core.sacct_job_tres` | `sacct` | one per TRES item per kind | `job_ref`, `kind`, `ord` | tres | `core.sacct_job` |
| `core.sacct_step` | `sacct` | one per step row | `job_ref`, `step_name` | — | — |
| `core.sacct_step_node` | `sacct` | one per node | `job_ref`, `step_name`, `ord` | node_list | `core.sacct_step` |
| `core.sacct_step_tres` | `sacct` | one per TRES item | `job_ref`, `step_name`, `ord` | tres | `core.sacct_step` |
| `core.sacct_step_tres_usage` | `sacct` | one per TRES per direction and statistic | `job_ref`, `step_name`, `direction`, `stat`, `ord` | — | `core.sacct_step` |
| `core.scontrol_node` | `scontrol-node` | one per node | `node_name` | — | — |
| `core.scontrol_node_partition` | `scontrol-node` | one per listed partition | `node_name`, `ord` | partition_list | `core.scontrol_node` |
| `core.scontrol_node_feature` | `scontrol-node` | one per name per kind | `node_name`, `kind`, `ord` | name_list | `core.scontrol_node` |
| `core.scontrol_node_tres` | `scontrol-node` | one per TRES item per kind | `node_name`, `kind`, `ord` | tres | `core.scontrol_node` |
| `core.scontrol_node_gres` | `scontrol-node` | one per TRES item per kind | `node_name`, `kind`, `ord` | tres | `core.scontrol_node` |
| `core.scontrol_partition` | `scontrol-partition` | one per partition | `partition` | — | — |
| `core.scontrol_partition_node` | `scontrol-partition` | one per node | `partition`, `ord` | node_list | `core.scontrol_partition` |
| `core.scontrol_partition_tres` | `scontrol-partition` | one per TRES item per kind | `partition`, `kind`, `ord` | tres | `core.scontrol_partition` |
| `core.scontrol_partition_access` | `scontrol-partition` | one per name per kind | `partition`, `kind`, `ord` | name_list | `core.scontrol_partition` |
| `core.scontrol_reservation` | `scontrol-reservation` | one per reservation | `reservation` | — | — |
| `core.scontrol_reservation_node` | `scontrol-reservation` | one per node | `reservation`, `ord` | node_list | `core.scontrol_reservation` |
| `core.scontrol_reservation_tres` | `scontrol-reservation` | one per TRES item | `reservation`, `ord` | tres | `core.scontrol_reservation` |
| `core.scontrol_reservation_access` | `scontrol-reservation` | one per name per kind | `reservation`, `kind`, `ord` | name_list | `core.scontrol_reservation` |
| `core.scontrol_config` | `scontrol-config` | one per setting or status line | `section`, `key` | — | — |
| `core.scontrol_job` | `scontrol-job` | one per job record (pending tasks collapsed) | `job_id` | — | — |
| `core.scontrol_job_partition` | `scontrol-job` | one per listed partition | `job_id`, `ord` | partition_list | `core.scontrol_job` |
| `core.scontrol_job_node` | `scontrol-job` | one per node per kind | `job_id`, `kind`, `ord` | node_list | `core.scontrol_job` |
| `core.scontrol_job_tres` | `scontrol-job` | one per TRES item per kind | `job_id`, `kind`, `ord` | tres | `core.scontrol_job` |
| `core.scontrol_job_dependency` | `scontrol-job` | one per dependency item | `job_id`, `ord` | dependency | `core.scontrol_job` |
| `core.scontrol_job_priority_by_partition` | `scontrol-job` | one per (job, partition) priority | `job_id`, `partition` | — | `core.scontrol_job` |
| `core.scontrol_job_allocation` | `scontrol-job` | one per allocated node | `job_id`, `node_name` | — | `core.scontrol_job` |
| `core.sacctmgr_assoc` | `sacctmgr-assoc` | one per association | `assoc_id` | — | — |
| `core.sacctmgr_assoc_qos` | `sacctmgr-assoc` | one per name | `assoc_id`, `ord` | name_list | `core.sacctmgr_assoc` |
| `core.sacctmgr_assoc_tres_limit` | `sacctmgr-assoc` | one per TRES item | `assoc_id`, `limit_name`, `ord` | tres | `core.sacctmgr_assoc` |
| `core.sacctmgr_qos` | `sacctmgr-qos` | one per QOS | `qos_id` | — | — |
| `core.sacctmgr_qos_preempt` | `sacctmgr-qos` | one per name | `qos_id`, `ord` | name_list | `core.sacctmgr_qos` |
| `core.sacctmgr_qos_tres_limit` | `sacctmgr-qos` | one per TRES item | `qos_id`, `limit_name`, `ord` | tres | `core.sacctmgr_qos` |

### `core.squeue_job`

One row per job or array task that squeue reported, in any state: who submitted it, where it runs or waits, why it waits, and what it asked for.

- **Grain:** one per job or array task.
- **Key within a file:** `file_id` + `job_ref`.
- **Source:** `squeue`.
- **Raw-only fields:** `Cluster` (provenance), `cpus-per-task` (duplicate), `SCT` (derivable), `StateCompact` (derivable).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | `JobArrayId` | — | — | The printed identity, N or N_k; the key. |
| `job_id` | `BIGINT` | yes | `JobId` | — | not in this file | The numeric id of the record. Pending tasks not yet split off share the array's id. |
| `array_job_id` | `BIGINT` | yes | `ArrayJobId` | — | not applicable | The array's master id. NULL for a job that is not in an array. |
| `array_task_id` | `BIGINT` | yes | `ArrayTaskId` | — | not applicable | The task index. |
| `het_job_id` | `BIGINT` | yes | `HetJobId` | — | not applicable | The heterogeneous job's leader id. |
| `het_job_offset` | `BIGINT` | yes | `HetJobOffset` | — | not applicable | The heterogeneous component's offset. |
| `het_job_id_set_printed` | `VARCHAR` | yes | `HetJobIdSet` | — | not set | The ids of the heterogeneous job's components, kept as printed. |
| `sluid` | `VARCHAR` | yes | `SLUID` | — | not in this file | Slurm's unique job id string, one per job record. |
| `job_name` | `VARCHAR` | yes | `Name` | — | not in this file | The job's name. May hold a newline. |
| `user_name` | `VARCHAR` | yes | `UserName` | — | not in this file | The submitting user's name. |
| `user_id` | `BIGINT` | yes | `UserId` | — | not in this file | The submitting user's uid. |
| `group_name` | `VARCHAR` | yes | `GroupName` | — | not in this file | The submitting group's name. |
| `group_id` | `BIGINT` | yes | `GroupId` | — | not in this file | The submitting group's gid. |
| `account` | `VARCHAR` | yes | `Account` | — | not in this file | The account the job is charged to. |
| `assoc_id` | `BIGINT` | yes | `AssocId` | — | not in this file | The association id; joins core.sacctmgr_assoc. |
| `qos` | `VARCHAR` | yes | `QOS` | — | not in this file | The QOS name. |
| `wckey` | `VARCHAR` | yes | `WCKey` | — | not set | The WCKey. |
| `mcs_label` | `VARCHAR` | yes | `MCSLabel` | — | not set | The MCS label. |
| `partition` | `VARCHAR` | yes | `Partition` | — | not applicable | The one partition when exactly one is listed. NULL when several are. |
| `partition_printed` | `VARCHAR` | yes | `Partition` | — | not in this file | The partition list as printed; one row per name in the partition child. Paired with `core.squeue_job_partition`. |
| `nodes_printed` | `VARCHAR` | yes | `NodeList` | — | not set | The allocated nodes as a hostlist; expanded in the node child, kind alloc. Paired with `core.squeue_job_node`. |
| `req_nodes_printed` | `VARCHAR` | yes | `ReqNodes` | — | not set | The required nodes as a hostlist; expanded in the node child, kind req. Paired with `core.squeue_job_node`. |
| `exc_nodes_printed` | `VARCHAR` | yes | `ExcNodes` | — | not set | The excluded nodes as a hostlist; expanded in the node child, kind exc. Paired with `core.squeue_job_node`. |
| `sched_nodes_printed` | `VARCHAR` | yes | `SchedNodes` | — | not set | The nodes the scheduler plans to use; expanded in the node child, kind sched. Paired with `core.squeue_job_node`. |
| `batch_host` | `VARCHAR` | yes | `BatchHost` | — | not set | The node that runs the batch script. |
| `alloc_node` | `VARCHAR` | yes | `AllocNodes` | — | not in this file | The host the job was submitted from (squeue AllocNodes). |
| `alloc_sid` | `BIGINT` | yes | `AllocSID` | — | not in this file | The submitting session's id (squeue AllocSID). |
| `reservation` | `VARCHAR` | yes | `Reservation` | — | not set | The reservation the job runs in or asked for. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | The state word, upper case: PENDING, RUNNING, COMPLETED, ... squeue prints one word, so there is no state_flags and no state_printed. |
| `reason` | `VARCHAR` | yes | `Reason` | — | not set | The pending reason code: Priority, Dependency, Resources, ... |
| `reason_detail` | `VARCHAR` | yes | `Reason` | — | not set | The text after the reason code, when Slurm adds one. |
| `reason_printed` | `VARCHAR` | yes | `Reason` | — | not set | The reason as printed. Paired with `reason`. May hold a newline. |
| `reason_list_printed` | `VARCHAR` | yes | `ReasonList` | — | not set | squeue ReasonList: the reason in parentheses for a pending job, the nodes for a running one. Kept as printed. |
| `exit_code` | `BIGINT` | yes | `exit_code` | — | not set | The exit status, from exit_code before the colon. |
| `exit_signal` | `BIGINT` | yes | `exit_code` | — | not set | The signal that ended the job, from exit_code after the colon. 0 for none. |
| `derived_exit_code` | `BIGINT` | yes | `DerivedEC` | — | not set | The highest exit status over the job's steps, from DerivedEC before the colon. |
| `derived_exit_signal` | `BIGINT` | yes | `DerivedEC` | — | not set | The signal of the derived exit code, from DerivedEC after the colon. |
| `batch_flag` | `BIGINT` | yes | `BatchFlag` | — | not in this file | Slurm's batch flag as printed: 0 for a job without a script, 1 for a batch job, and more for a batch job that was requeued (example: 2 to 5, each on a job with Requeue=1). TO VERIFY that the value counts the requeues. |
| `is_batch` | `BOOLEAN` | yes | derived | — | not in this file | True when batch_flag is not 0, which is how Slurm itself tells a batch job. |
| `is_requeue_allowed` | `BOOLEAN` | yes | `Requeue` | — | not in this file | True when the job may be requeued after a failure (Requeue). |
| `is_reboot_requested` | `BOOLEAN` | yes | `Reboot` | — | not in this file | True when the nodes are rebooted before the job starts (Reboot). |
| `is_contiguous` | `BOOLEAN` | yes | `Contiguous` | — | not in this file | True when the job asked for contiguous nodes. |
| `is_cron` | `BOOLEAN` | yes | `CronJob` | — | not in this file | True for a job that scrontab submitted (CronJob). |
| `exclusive` | `VARCHAR` | yes | `Exclusive` | — | not in this file | The exclusive mode word as printed: NO, YES, USER, MCS or TOPO. |
| `oversubscribe` | `VARCHAR` | yes | `OverSubscribe` | — | not in this file | The oversubscribe word as printed, as core.scontrol_partition.oversubscribe. |
| `restart_count` | `BIGINT` | yes | `RestartCnt` | count | not in this file | How many times the job was restarted. |
| `priority` | `BIGINT` | yes | `PriorityLong` | — | not in this file | The job's priority (PriorityLong), as core.sprio_priority.priority. |
| `priority_normalized` | `DOUBLE` | yes | `Priority` | — | not in this file | The priority normalized to 0..1 (Priority), as sprio's priority_normalized. |
| `nice` | `BIGINT` | yes | `Nice` | — | not in this file | The nice adjustment, signed. |
| `submit_at` | `TIMESTAMP` | yes | `SubmitTime` | UTC | not in this file | When the job was submitted. |
| `eligible_at` | `TIMESTAMP` | yes | `EligibleTime` | UTC | not set | When the job became eligible to run. |
| `accrue_at` | `TIMESTAMP` | yes | `AccrueTime` | UTC | not set | When the job started to accrue age priority. |
| `start_at` | `TIMESTAMP` | yes | `StartTime` | UTC | not set | When the job started, or is expected to start. |
| `end_at` | `TIMESTAMP` | yes | `EndTime` | UTC | not set | When the job ended, or is expected to end. |
| `deadline_at` | `TIMESTAMP` | yes | `Deadline` | UTC | not set | The deadline the job asked for. |
| `preempt_at` | `TIMESTAMP` | yes | `PreemptTime` | UTC | not set | When the job was preempted. |
| `resize_at` | `TIMESTAMP` | yes | `ResizeTime` | UTC | not set | When the job was last resized. |
| `last_sched_eval_at` | `TIMESTAMP` | yes | `LastSchedEval` | UTC | not in this file | When the scheduler last evaluated the job. |
| `pending_s` | `BIGINT` | yes | `PendingTime` | seconds | not in this file | How long the job has been pending. squeue prints seconds. |
| `time_limit_s` | `BIGINT` | yes | `TimeLimit` | seconds | not set or unlimited | The wall-clock limit. |
| `time_limit_unlimited` | `BOOLEAN` | yes | derived | — | — | True when TimeLimit printed UNLIMITED. Paired with `time_limit_s`. |
| `time_left_s` | `BIGINT` | yes | `TimeLeft` | seconds | not set or unlimited | The time left before the limit. squeue prints INVALID for some jobs: NULL. |
| `time_left_unlimited` | `BOOLEAN` | yes | derived | — | — | True when TimeLeft printed UNLIMITED. Paired with `time_left_s`. |
| `time_used_s` | `BIGINT` | yes | `TimeUsed` | seconds | not in this file | The wall-clock time used so far. |
| `time_min_s` | `BIGINT` | yes | `MinTime` | seconds | not in this file | The minimum time limit the job accepts (MinTime), as core.scontrol_job.time_min_s. |
| `delay_boot_s` | `BIGINT` | yes | `DelayBoot` | seconds | not in this file | How long the job may wait for a node reboot. |
| `wait4switch_s` | `BIGINT` | yes | `Wait4Switch` | seconds | not in this file | How long the job may wait for its switch count (Wait4Switch). |
| `cpu_count` | `BIGINT` | yes | `NumCPUs` | count | not in this file | The CPUs allocated or requested (NumCPUs). |
| `node_count` | `BIGINT` | yes | `NumNodes` | count | not in this file | The nodes allocated or requested (NumNodes). |
| `task_count` | `BIGINT` | yes | `NumTasks` | count | not set or placeholder | The tasks requested (NumTasks). Slurm prints a placeholder when none was given. |
| `min_cpus_per_node` | `BIGINT` | yes | `MinCPUs` | count | not in this file | The minimum CPUs per node the job asked for (MinCPUs). |
| `max_cpus` | `BIGINT` | yes | `MaxCPUs` | count | not in this file | The maximum CPUs the job accepts (MaxCPUs). Whether 0 means not set is TO VERIFY. |
| `max_nodes` | `BIGINT` | yes | `MaxNodes` | count | not in this file | The maximum nodes the job accepts (MaxNodes). Whether 0 means not set is TO VERIFY. |
| `min_memory_bytes` | `BIGINT` | yes | `MinMemory` | bytes | not in this file | The memory the job asked for (MinMemory). Per node or per CPU is TO VERIFY. A bare number is MiB. |
| `min_tmp_disk_bytes` | `BIGINT` | yes | `MinTmpDisk` | bytes | not in this file | The temporary disk the job asked for per node (MinTmpDisk). A bare number is MiB. |
| `cpus_per_task` | `BIGINT` | yes | `CPUsPerTask` | count | not in this file | CPUs per task (CPUsPerTask). cpus-per-task is the same value and stays raw-only. |
| `sockets_per_node` | `BIGINT` | yes | `Sockets` | count | any or not set | Sockets per node the job asked for (Sockets). * means any. |
| `cores_per_socket` | `BIGINT` | yes | `Cores` | count | any or not set | Cores per socket the job asked for (Cores). * means any. |
| `threads_per_core` | `BIGINT` | yes | `Threads` | count | any or not set | Threads per core the job asked for (Threads). * means any. |
| `boards_per_node` | `BIGINT` | yes | `BoardsPerNode` | count | not in this file | Boards per node the job asked for. |
| `sockets_per_board` | `BIGINT` | yes | `SPerBoard` | count | not in this file | Sockets per board the job asked for (SPerBoard). |
| `tasks_per_board` | `BIGINT` | yes | `NTPerBoard` | count | not in this file | Tasks per board the job asked for (NTPerBoard). |
| `tasks_per_core` | `BIGINT` | yes | `NTPerCore` | count | not set | Tasks per core the job asked for (NTPerCore). |
| `tasks_per_node` | `BIGINT` | yes | `NTPerNode` | count | not in this file | Tasks per node the job asked for (NTPerNode). |
| `tasks_per_socket` | `BIGINT` | yes | `NTPerSocket` | count | not set | Tasks per socket the job asked for (NTPerSocket). |
| `core_spec` | `BIGINT` | yes | `CoreSpec` | count | not set | The specialized cores the job asked for (CoreSpec). |
| `req_switch_count` | `BIGINT` | yes | `ReqSwitch` | count | not in this file | The maximum number of switches the job accepts (ReqSwitch). |
| `segment_size` | `BIGINT` | yes | `SegmentSize` | count | not set | The topology segment size the job asked for (SegmentSize). |
| `network` | `VARCHAR` | yes | `Network` | — | not set | The network specification. |
| `features` | `VARCHAR` | yes | `Feature` | — | not set | The constraint expression (Feature), kept whole. |
| `prefer` | `VARCHAR` | yes | `Prefer` | — | not set | The soft constraint expression (Prefer), kept whole. |
| `cluster_features` | `VARCHAR` | yes | `ClusterFeature` | — | not set | The federation cluster constraint (ClusterFeature), kept whole. |
| `licenses_printed` | `VARCHAR` | yes | `Licenses` | — | not set | The licenses requested, name:count,... kept whole. |
| `licenses_alloc_printed` | `VARCHAR` | yes | `LicensesAlloc` | — | not set | The licenses allocated, kept whole. |
| `profile` | `VARCHAR[]` | yes | `Profile` | — | not set | The accounting-gather profile words (Profile). |
| `tres_alloc_printed` | `VARCHAR` | yes | `tres-alloc` | — | not in this file | The allocated TRES list as printed; items in the TRES child, kind alloc. Paired with `core.squeue_job_tres`. |
| `tres_per_job_printed` | `VARCHAR` | yes | `tres-per-job` | — | not set | The per-job TRES request as printed; items in the TRES child, kind per_job. Paired with `core.squeue_job_tres`. |
| `tres_per_socket_printed` | `VARCHAR` | yes | `tres-per-socket` | — | not set | The per-socket TRES request as printed; items in the TRES child, kind per_socket. Paired with `core.squeue_job_tres`. |
| `tres_per_task_printed` | `VARCHAR` | yes | `tres-per-task` | — | not set | The per-task TRES request as printed; items in the TRES child, kind per_task. Paired with `core.squeue_job_tres`. |
| `cpus_per_tres_printed` | `VARCHAR` | yes | `cpus-per-tres` | — | not set | CPUs per TRES as printed; items in the TRES child, kind cpus_per_tres. Paired with `core.squeue_job_tres`. |
| `mem_per_tres_printed` | `VARCHAR` | yes | `mem-per-tres` | — | not set | Memory per TRES as printed; items in the TRES child, kind mem_per_tres. Paired with `core.squeue_job_tres`. |
| `tres_bind` | `VARCHAR` | yes | `tres-bind` | — | not set | The TRES binding specification, kept whole. |
| `tres_freq` | `VARCHAR` | yes | `tres-freq` | — | not set | The TRES frequency specification, kept whole. |
| `dependency_printed` | `VARCHAR` | yes | `Dependency` | — | not set | The dependency expression as printed; items in the dependency child. Paired with `core.squeue_job_dependency`. |
| `is_dependency_any` | `BOOLEAN` | yes | `Dependency` | — | not set | True when any one dependency item suffices (joined by ?). False for all (,). |
| `command` | `VARCHAR` | yes | `Command` | — | not set | The command or script the job runs. May hold a newline. |
| `work_dir` | `VARCHAR` | yes | `WorkDir` | — | not in this file | The working directory. May hold a newline. |
| `stdin_path` | `VARCHAR` | yes | `StdIn` | — | not set | The path standard input is read from (StdIn). May hold a newline. |
| `stdout_path` | `VARCHAR` | yes | `StdOut` | — | not set | The path standard output is written to (StdOut). May hold a newline. |
| `stderr_path` | `VARCHAR` | yes | `StdErr` | — | not set | The path standard error is written to (StdErr). May hold a newline. |
| `comment` | `VARCHAR` | yes | `Comment` | — | not set | The user's comment. May hold a newline. |
| `admin_comment` | `VARCHAR` | yes | `admin_comment` | — | not set | The administrator's comment. May hold a newline. |
| `system_comment` | `VARCHAR` | yes | `system_comment` | — | not set | The system's comment. May hold a newline. |
| `burst_buffer` | `VARCHAR` | yes | `BurstBuffer` | — | not set | The burst buffer specification, as printed. |
| `burst_buffer_state` | `VARCHAR` | yes | `BurstBufferState` | — | not set | The burst buffer state, as printed. |
| `container` | `VARCHAR` | yes | `Container` | — | not set | The OCI container bundle path. |
| `container_id` | `VARCHAR` | yes | `ContainerId` | — | not set | The OCI container id. |
| `container_type` | `VARCHAR` | yes | `ContainerType` | — | not set | The OCI container type. |
| `federation_origin` | `VARCHAR` | yes | `Origin` | — | not applicable | The federation cluster the job was submitted to. |
| `federation_origin_raw` | `VARCHAR` | yes | `OriginRaw` | — | not applicable | The origin as a raw cluster id (OriginRaw). |
| `federation_siblings_active` | `VARCHAR` | yes | `SiblingsActive` | — | not applicable | The federation clusters where the job is active. |
| `federation_siblings_active_raw` | `VARCHAR` | yes | `SiblingsActiveRaw` | — | not applicable | The active siblings as raw cluster ids (SiblingsActiveRaw). |
| `federation_siblings_viable` | `VARCHAR` | yes | `SiblingsViable` | — | not applicable | The federation clusters where the job could run. |
| `federation_siblings_viable_raw` | `VARCHAR` | yes | `SiblingsViableRaw` | — | not applicable | The viable siblings as raw cluster ids (SiblingsViableRaw). |

### `core.squeue_job_partition`

One row per partition in a core.squeue_job row's list.

- **Grain:** one per listed partition.
- **Key within a file:** `file_id` + `job_ref`, `ord`.
- **Source:** `squeue`.
- **Parent:** `core.squeue_job`.
- **Shape:** partition_list (`plans/tables/shapes/`).
- **From:** `Partition`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity, N or N_k; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `partition` | `VARCHAR` | no | derived | — | — | One partition name. |

### `core.squeue_job_node`

One row per node of a core.squeue_job row's hostlist.

- **Grain:** one per node per kind.
- **Key within a file:** `file_id` + `job_ref`, `kind`, `ord`.
- **Source:** `squeue`.
- **Parent:** `core.squeue_job`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `NodeList`, `req` from `ReqNodes`, `exc` from `ExcNodes`, `sched` from `SchedNodes`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity, N or N_k; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: NodeList, req: ReqNodes, exc: ExcNodes, sched: SchedNodes. Values: `alloc`, `req`, `exc`, `sched`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.squeue_job_tres`

One row per TRES item of a core.squeue_job row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `job_ref`, `kind`, `ord`.
- **Source:** `squeue`.
- **Parent:** `core.squeue_job`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `tres-alloc`, `per_task` from `tres-per-task`, `per_job` from `tres-per-job`, `per_socket` from `tres-per-socket`, `cpus_per_tres` from `cpus-per-tres`, `mem_per_tres` from `mem-per-tres`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity, N or N_k; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: tres-alloc, per_task: tres-per-task, per_job: tres-per-job, per_socket: tres-per-socket, cpus_per_tres: cpus-per-tres, mem_per_tres: mem-per-tres. Values: `alloc`, `per_task`, `per_job`, `per_socket`, `cpus_per_tres`, `mem_per_tres`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.squeue_job_dependency`

One row per item of a core.squeue_job row's dependency expression.

- **Grain:** one per dependency item.
- **Key within a file:** `file_id` + `job_ref`, `ord`.
- **Source:** `squeue`.
- **Parent:** `core.squeue_job`.
- **Shape:** dependency (`plans/tables/shapes/`).
- **From:** `Dependency`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity, N or N_k; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `dep_type` | `VARCHAR` | no | derived | — | — | after, afterany, afterok, afternotok, aftercorr, singleton, ... |
| `target_job_ref` | `VARCHAR` | yes | derived | — | not applicable | The target's printed identity. NULL for singleton. |
| `target_job_id` | `BIGINT` | yes | derived | — | not applicable | The target's numeric job id. |
| `target_array_task_id` | `BIGINT` | yes | derived | — | not set | The target's task index, when one is given. |
| `target_all_tasks` | `BOOLEAN` | no | derived | — | — | True for N_*: every task of the array. |
| `delay_s` | `BIGINT` | yes | derived | seconds | not set | The +minutes delay of after, in seconds. |
| `dep_state` | `VARCHAR` | yes | derived | — | not set | unfulfilled, fulfilled or failed. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed. |

### `core.sprio_priority`

One row per eligible pending job per partition: the job's priority and each factor the multifactor plugin added to it, weighted and normalized, as sprio printed them.

- **Grain:** one per eligible pending job per partition.
- **Key within a file:** `file_id` + `job_id`, `partition`.
- **Source:** `sprio`.
- **Raw-only fields:** `%c` (provenance).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_id` | `BIGINT` | no | `%i` | — | — | The job record's id; part of the key. An array whose pending tasks are not split off has one row per partition under the master id. From %i (JOBID). |
| `partition` | `VARCHAR` | no | `%r` | — | — | One partition name; part of the key. A multi-partition job has one row per partition. From %r (PARTITION). |
| `sluid` | `VARCHAR` | yes | `%s` | — | not in this file or blanked | Slurm's unique id of the job record, one per job. From %s (SLUID). |
| `user_name` | `VARCHAR` | yes | `%u` | — | not in this file or blanked | The job's user. From %u (USER). |
| `account` | `VARCHAR` | yes | `%o` | — | not in this file or blanked | The job's account. From %o (ACCOUNT). |
| `qos` | `VARCHAR` | yes | `%n` | — | not in this file or blanked | The job's QOS name. The QOS factor is qos_weighted. From %n (QOSNAME). |
| `priority` | `BIGINT` | yes | `%Y` | — | not in this file or blanked | The job's priority in this partition: the sum of the weighted factors less nice. The same number as squeue_job.priority. From %Y (PRIORITY). |
| `priority_normalized` | `DOUBLE` | yes | `%y` | — | not in this file or blanked | The priority normalized, as squeue_job.priority_normalized. From %y (PRIORITY). |
| `nice` | `BIGINT` | yes | `%N` | — | not in this file or blanked | The nice value, signed; subtracted from the sum of the factors. From %N (NICE). |
| `age_weighted` | `BIGINT` | yes | `%A` | — | not in this file or blanked | The age factor, weighted: the integer added to the priority. From %A (AGE). |
| `age_normalized` | `DOUBLE` | yes | `%a` | — | not in this file or blanked | The age factor, normalized: a fraction in [0, 1]. From %a (AGE). |
| `assoc_weighted` | `BIGINT` | yes | `%B` | — | not in this file or blanked | The association factor, weighted: the integer added to the priority. From %B (ASSOC). |
| `assoc_normalized` | `DOUBLE` | yes | `%b` | — | not in this file or blanked | The association factor, normalized: a fraction in [0, 1]. From %b (ASSOC). |
| `fair_share_weighted` | `BIGINT` | yes | `%F` | — | not in this file or blanked | The fair-share factor, weighted: the integer added to the priority. From %F (FAIRSHARE). |
| `fair_share_normalized` | `DOUBLE` | yes | `%f` | — | not in this file or blanked | The fair-share factor, normalized: a fraction in [0, 1]. From %f (FAIRSHARE). |
| `job_size_weighted` | `BIGINT` | yes | `%J` | — | not in this file or blanked | The job-size factor, weighted: the integer added to the priority. From %J (JOBSIZE). |
| `job_size_normalized` | `DOUBLE` | yes | `%j` | — | not in this file or blanked | The job-size factor, normalized: a fraction in [0, 1]. From %j (JOBSIZE). |
| `partition_weighted` | `BIGINT` | yes | `%P` | — | not in this file or blanked | The partition factor of the partition in partition, weighted: the integer added to the priority. From %P (PARTITION). |
| `partition_normalized` | `DOUBLE` | yes | `%p` | — | not in this file or blanked | The partition factor of the partition in partition, normalized: a fraction in [0, 1]. From %p (PARTITION). |
| `qos_weighted` | `BIGINT` | yes | `%Q` | — | not in this file or blanked | The QOS factor, weighted: the integer added to the priority. From %Q (QOS). |
| `qos_normalized` | `DOUBLE` | yes | `%q` | — | not in this file or blanked | The QOS factor, normalized: a fraction in [0, 1]. From %q (QOS). |
| `site_weighted` | `BIGINT` | yes | `%S` | — | not in this file or blanked | The site factor. sprio has no normalized form of it. From %S (SITE). |
| `tres_weighted_printed` | `VARCHAR` | yes | `%T` | — | not set | The weighted TRES factors as printed, kept whole until a bundle shows their form (design §12). From %T (TRES). |
| `tres_normalized_printed` | `VARCHAR` | yes | `%t` | — | not set | The normalized TRES factors as printed, kept whole until a bundle shows their form (design §12). From %t (TRES). |

### `core.sshare_share`

One row per row of sshare's fair-share tree: an account at some depth, or a user association under an account, with its shares, its decayed usage and the fair-share factor derived from them. The key is the record's position, which is the tree order.

- **Grain:** one per tree row.
- **Key within a file:** `file_id` + `record_no`.
- **Source:** `sshare`.
- **Raw-only fields:** `Cluster` (provenance).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `assoc_id` | `BIGINT` | yes | `ID` | — | not in this file | The association id; unique in a file and the join to sacctmgr_assoc.assoc_id. |
| `account` | `VARCHAR` | yes | `Account` | — | not in this file | The account name, without the indentation that shows its depth. |
| `depth` | `BIGINT` | yes | `Account` | — | not in this file | The row's depth in the tree: the number of leading spaces of Account. 0 is root. |
| `user_name` | `VARCHAR` | yes | `User` | — | not applicable | The user of a user leaf. NULL on an account row. |
| `parent_account` | `VARCHAR` | yes | derived | — | not applicable | On an account row below the root: the account of the nearest earlier account row one level up. NULL on the root and on user leaves, whose parent is their account. |
| `partition` | `VARCHAR` | yes | `Partition` | — | not set | The partition of a partition-specific association. |
| `shares_raw` | `BIGINT` | yes | `RawShares` | count | not set | The configured shares; as sacctmgr_assoc.shares_raw. Empty on the root. |
| `shares_normalized` | `DOUBLE` | yes | `NormShares` | fraction | not in this file | The share of the parent's shares. |
| `usage_raw` | `BIGINT` | yes | `RawUsage` | — | not in this file | Decayed accumulated usage, in the units Slurm keeps (billing TRES times seconds). Not a duration. |
| `usage_normalized` | `DOUBLE` | yes | `NormUsage` | fraction | not set | The share of the cluster's usage. |
| `usage_effective` | `DOUBLE` | yes | `EffectvUsage` | fraction | not in this file | The usage charged at this level of the tree. |
| `fair_share` | `DOUBLE` | yes | `FairShare` | fraction | not applicable | The fair-share factor sprio shows as %f. NULL on account rows under Fair Tree. |
| `level_fair_share` | `DOUBLE` | yes | `LevelFS` | fraction | not set or unlimited | Fair Tree's shares divided by usage at this level. inf when the usage is zero. |
| `level_fair_share_unlimited` | `BOOLEAN` | yes | derived | — | — | True when LevelFS printed inf: no usage. Paired with `level_fair_share`. |
| `grp_tres_mins_printed` | `VARCHAR` | yes | `GrpTRESMins` | — | not set | GrpTRESMins as printed; items in the TRES child, kind grp_tres_mins. Paired with `core.sshare_share_tres`. |
| `grp_tres_raw_printed` | `VARCHAR` | yes | `GrpTRESRaw` | — | not set | GrpTRESRaw as printed; items in the TRES child, kind grp_tres_raw. Paired with `core.sshare_share_tres`. |
| `tres_run_mins_printed` | `VARCHAR` | yes | `TRESRunMins` | — | not set | TRESRunMins as printed; items in the TRES child, kind tres_run_mins. Paired with `core.sshare_share_tres`. |

### `core.sshare_share_tres`

One row per TRES item of a core.sshare_share row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `record_no`, `kind`, `ord`.
- **Source:** `sshare`.
- **Parent:** `core.sshare_share`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `grp_tres_mins` from `GrpTRESMins`, `grp_tres_raw` from `GrpTRESRaw`, `tres_run_mins` from `TRESRunMins`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: grp_tres_mins: GrpTRESMins, grp_tres_raw: GrpTRESRaw, tres_run_mins: TRESRunMins. Values: `grp_tres_mins`, `grp_tres_raw`, `tres_run_mins`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.sacct_job`

One row per job or array task that sacct reported for the file's window: who ran it, where, when, how it ended, and what it asked for and was given. Steps are in core.sacct_step.

- **Grain:** one per job or array-task row.
- **Key within a file:** `file_id` + `job_ref`.
- **Source:** `sacct`.
- **Raw-only fields:** `Cluster` (provenance), `NCPUS` (duplicate), `CPUTimeRAW` (duplicate), `ElapsedRaw` (duplicate), `TimelimitRaw` (duplicate), `ConsumedEnergy` (duplicate), `PlannedCPU` (duplicate).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | `JobID` | — | — | The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `job_id` | `BIGINT` | yes | `JobIDRaw` | — | not in this file | The numeric id of the record. A pending task not yet split off has its array's id. |
| `array_job_id` | `BIGINT` | yes | `JobID` | — | not applicable | The array's id, for an array task. |
| `array_task_id` | `BIGINT` | yes | `JobID` | — | not applicable | The task index, for an array task. |
| `het_job_id` | `BIGINT` | yes | `JobID` | — | not applicable | The heterogeneous job's leader id. |
| `het_job_offset` | `BIGINT` | yes | `JobID` | — | not applicable | The heterogeneous component. |
| `sluid` | `VARCHAR` | yes | `SLUID` | — | not in this file | Slurm's unique id string for the record. |
| `original_sluid` | `VARCHAR` | yes | `OriginalSLUID` | — | not in this file | The SLUID before any requeue. |
| `database_index` | `BIGINT` | yes | `DBIndex` | — | not in this file | slurmdbd's row id for the job record; shared by the job's steps and unsplit tasks. |
| `job_name` | `VARCHAR` | yes | `JobName` | — | not in this file | The job's or step's name. User text, so no word is a sentinel. May hold a newline. |
| `account` | `VARCHAR` | yes | `Account` | — | not in this file | The account charged. |
| `assoc_id` | `BIGINT` | yes | `AssocID` | — | not in this file | The association id. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | The base state word: RUNNING, COMPLETED, CANCELLED, ... sacct prints no + flags. |
| `cancelled_by_uid` | `BIGINT` | yes | `State` | — | not applicable | The uid in CANCELLED by <uid>. |
| `submit_at` | `TIMESTAMP` | yes | `Submit` | UTC | not in this file | When the job was submitted, or the step created. Fixed for life (D-025). |
| `eligible_at` | `TIMESTAMP` | yes | `Eligible` | UTC | not in this file | When the job became eligible to run. |
| `start_at` | `TIMESTAMP` | yes | `Start` | UTC | unknown or not set | When it started. |
| `end_at` | `TIMESTAMP` | yes | `End` | UTC | unknown | When it ended. Unknown while it runs. |
| `elapsed_s` | `BIGINT` | yes | `Elapsed` | seconds | not in this file | Wall time run. |
| `suspended_s` | `BIGINT` | yes | `Suspended` | seconds | not in this file | Time spent suspended. |
| `time_limit_s` | `BIGINT` | yes | `Timelimit` | seconds | not set or unlimited | The time limit. Partition_Limit means the partition's limit applies: NULL. |
| `time_limit_unlimited` | `BOOLEAN` | yes | derived | — | — | True when Timelimit printed UNLIMITED. Paired with `time_limit_s`. |
| `cpu_time_s` | `BIGINT` | yes | `CPUTime` | seconds | not in this file | Elapsed times allocated CPUs. |
| `total_cpu_s` | `DOUBLE` | yes | `TotalCPU` | seconds | not in this file | CPU time used, user plus system. |
| `user_cpu_s` | `DOUBLE` | yes | `UserCPU` | seconds | not in this file | CPU time used in user mode. |
| `system_cpu_s` | `DOUBLE` | yes | `SystemCPU` | seconds | not in this file | CPU time used in system mode. |
| `exit_code` | `BIGINT` | yes | `ExitCode` | — | not set | The exit status, from code:signal. |
| `exit_signal` | `BIGINT` | yes | `ExitCode` | — | not set | The signal that ended it, from code:signal. 0 when none. |
| `alloc_cpu_count` | `BIGINT` | yes | `AllocCPUS` | count | not in this file | CPUs allocated. |
| `req_cpu_count` | `BIGINT` | yes | `ReqCPUS` | count | not in this file | CPUs requested. |
| `alloc_node_count` | `BIGINT` | yes | `AllocNodes` | count | not in this file | Nodes allocated. 0 while pending. |
| `req_node_count` | `BIGINT` | yes | `ReqNodes` | count | not in this file | Nodes requested. |
| `node_count` | `BIGINT` | yes | `NNodes` | count | not in this file | Nodes: the allocated count once started, the requested count before. |
| `nodes_printed` | `VARCHAR` | yes | `NodeList` | — | not set | The hostlist as printed; expanded in the node child. Paired with `core.sacct_job_node`. |
| `tres_alloc_printed` | `VARCHAR` | yes | `AllocTRES` | — | not set | The allocated TRES list as printed; items in the TRES child. Paired with `core.sacct_job_tres`. |
| `consumed_energy_joules` | `BIGINT` | yes | `ConsumedEnergyRaw` | joules | not set | Energy consumed. |
| `container` | `VARCHAR` | yes | `Container` | — | not set | The OCI container bundle path. |
| `submit_line` | `VARCHAR` | yes | `SubmitLine` | — | not set | The command line submitted. Holds raw newlines and blank lines. May hold a newline. |
| `user_name` | `VARCHAR` | yes | `User` | — | not in this file | The user who submitted the job. |
| `user_id` | `BIGINT` | yes | `UID` | — | not in this file | The user's uid. |
| `group_name` | `VARCHAR` | yes | `Group` | — | not in this file | The user's group. |
| `group_id` | `BIGINT` | yes | `GID` | — | not in this file | The group's gid. |
| `qos` | `VARCHAR` | yes | `QOS` | — | not in this file | The QOS the job ran under. |
| `qos_id` | `BIGINT` | yes | `QOSRAW` | — | not in this file | The QOS id; joins core.sacctmgr_qos. |
| `qos_requested` | `VARCHAR` | yes | `QOSREQ` | — | not set | The QOS asked for, when recorded. |
| `wckey` | `VARCHAR` | yes | `WCKey` | — | not set | The WCKey. |
| `wckey_id` | `BIGINT` | yes | `WCKeyID` | — | not in this file | The WCKey id. |
| `mcs_label` | `VARCHAR` | yes | `McsLabel` | — | not set | The MCS label. |
| `partition` | `VARCHAR` | yes | `Partition` | — | not applicable | The partition, when exactly one is listed. NULL when a pending job lists several. |
| `partition_printed` | `VARCHAR` | yes | `Partition` | — | not in this file | The partition list as printed; one row each in the partition child. Paired with `core.sacct_job_partition`. |
| `reservation` | `VARCHAR` | yes | `Reservation` | — | not set | The reservation used. |
| `reservation_id` | `BIGINT` | yes | `ReservationId` | — | not set | The reservation's id. |
| `req_reservation` | `VARCHAR` | yes | `ReqReservation` | — | not set | The reservation asked for. |
| `failed_nodes_printed` | `VARCHAR` | yes | `FailedNode` | — | not set | The node that failed, as printed; expanded in the node child. Paired with `core.sacct_job_node`. |
| `features` | `VARCHAR` | yes | `Constraints` | — | not set | The constraint expression, kept whole; the same concept as squeue_job.features. May hold a newline. |
| `block_id` | `VARCHAR` | yes | `BlockID` | — | not set | The BlueGene block id, kept for the field. |
| `reason` | `VARCHAR` | yes | `Reason` | — | not set | Why the job waits: the code only, or None. |
| `flags` | `VARCHAR[]` | yes | `Flags` | — | not set | The job flags, in printed order (SchedMain, StartReceived, ...). |
| `priority` | `BIGINT` | yes | `Priority` | — | not in this file | The scheduling priority. |
| `restart_count` | `BIGINT` | yes | `Restarts` | count | not in this file | How often the job was requeued. |
| `derived_exit_code` | `BIGINT` | yes | `DerivedExitCode` | — | not in this file | The highest exit status of the job's steps, from code:signal. |
| `derived_exit_signal` | `BIGINT` | yes | `DerivedExitCode` | — | not in this file | The signal part of DerivedExitCode. |
| `exclusive` | `VARCHAR` | yes | `Exclusive` | — | not in this file | The exclusive word as printed: NO, or another word to verify. |
| `oversubscribe` | `VARCHAR` | yes | `OverSubscribe` | — | not in this file | The oversubscribe word as printed, as core.scontrol_partition.oversubscribe. |
| `planned_s` | `BIGINT` | yes | `Planned` | seconds | not set | Time the job spent planned before it started. |
| `planned_cpu_s` | `BIGINT` | yes | `PlannedCPURAW` | seconds | not in this file | Planned time times allocated CPUs. The integer, not PlannedCPU (core.sacct_job.md §7). |
| `min_memory_bytes` | `BIGINT` | yes | `ReqMem` | bytes | not in this file | Memory requested; the same concept as squeue_job.min_memory_bytes. Per node or per CPU: to verify. |
| `tres_req_printed` | `VARCHAR` | yes | `ReqTRES` | — | not in this file | The requested TRES list as printed; items in the TRES child. Paired with `core.sacct_job_tres`. |
| `licenses_printed` | `VARCHAR` | yes | `Licenses` | — | not set | The licenses as printed. |
| `segment_size` | `BIGINT` | yes | `SegmentSize` | count | not set | The segment size. |
| `work_dir` | `VARCHAR` | yes | `WorkDir` | — | not in this file | The working directory. The last field (AGENTS.md §9). May hold a newline. |
| `stdin_path` | `VARCHAR` | yes | `StdIn` | — | not set | The standard input path. May hold a newline. |
| `stdout_path` | `VARCHAR` | yes | `StdOut` | — | not set | The standard output path, patterns unexpanded. May hold a newline. |
| `stderr_path` | `VARCHAR` | yes | `StdErr` | — | not set | The standard error path. May hold a newline. |
| `comment` | `VARCHAR` | yes | `Comment` | — | not set | The job's comment. May hold a newline. |
| `admin_comment` | `VARCHAR` | yes | `AdminComment` | — | not set | The administrator's comment. May hold a newline. |
| `system_comment` | `VARCHAR` | yes | `SystemComment` | — | not set | The system's comment. May hold a newline. |
| `extra` | `VARCHAR` | yes | `Extra` | — | not set | The job's extra field. May hold a newline. |

### `core.sacct_job_partition`

One row per partition in a core.sacct_job row's list.

- **Grain:** one per listed partition.
- **Key within a file:** `file_id` + `job_ref`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_job`.
- **Shape:** partition_list (`plans/tables/shapes/`).
- **From:** `Partition`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `partition` | `VARCHAR` | no | derived | — | — | One partition name. |

### `core.sacct_job_node`

One row per node of a core.sacct_job row's hostlist.

- **Grain:** one per node per kind.
- **Key within a file:** `file_id` + `job_ref`, `kind`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_job`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `NodeList`, `failed` from `FailedNode`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: NodeList, failed: FailedNode. Values: `alloc`, `failed`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.sacct_job_tres`

One row per TRES item of a core.sacct_job row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `job_ref`, `kind`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_job`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `AllocTRES`, `req` from `ReqTRES`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: AllocTRES, req: ReqTRES. Values: `alloc`, `req`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.sacct_step`

One row per step that sacct reported: batch, extern, interactive and numbered steps, with their timing and the usage slurmdbd gathered. The job rows are in core.sacct_job.

- **Grain:** one per step row.
- **Key within a file:** `file_id` + `job_ref`, `step_name`.
- **Source:** `sacct`.
- **Raw-only fields:** `Cluster` (provenance), `NCPUS` (duplicate), `CPUTimeRAW` (duplicate), `ElapsedRaw` (duplicate), `TimelimitRaw` (duplicate), `ConsumedEnergy` (duplicate), `PlannedCPU` (duplicate).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | `JobID` | — | — | The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `job_id` | `BIGINT` | yes | `JobIDRaw` | — | not in this file | The numeric id of the record. A pending task not yet split off has its array's id. |
| `array_job_id` | `BIGINT` | yes | `JobID` | — | not applicable | The array's id, for an array task. |
| `array_task_id` | `BIGINT` | yes | `JobID` | — | not applicable | The task index, for an array task. |
| `het_job_id` | `BIGINT` | yes | `JobID` | — | not applicable | The heterogeneous job's leader id. |
| `het_job_offset` | `BIGINT` | yes | `JobID` | — | not applicable | The heterogeneous component. |
| `sluid` | `VARCHAR` | yes | `SLUID` | — | not in this file | Slurm's unique id string for the record. |
| `original_sluid` | `VARCHAR` | yes | `OriginalSLUID` | — | not in this file | The SLUID before any requeue. |
| `database_index` | `BIGINT` | yes | `DBIndex` | — | not in this file | slurmdbd's row id for the job record; shared by the job's steps and unsplit tasks. |
| `job_name` | `VARCHAR` | yes | `JobName` | — | not in this file | The job's or step's name. User text, so no word is a sentinel. May hold a newline. |
| `account` | `VARCHAR` | yes | `Account` | — | not in this file | The account charged. |
| `assoc_id` | `BIGINT` | yes | `AssocID` | — | not in this file | The association id. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | The base state word: RUNNING, COMPLETED, CANCELLED, ... sacct prints no + flags. |
| `cancelled_by_uid` | `BIGINT` | yes | `State` | — | not applicable | The uid in CANCELLED by <uid>. |
| `submit_at` | `TIMESTAMP` | yes | `Submit` | UTC | not in this file | When the job was submitted, or the step created. Fixed for life (D-025). |
| `eligible_at` | `TIMESTAMP` | yes | `Eligible` | UTC | not in this file | When the job became eligible to run. |
| `start_at` | `TIMESTAMP` | yes | `Start` | UTC | unknown or not set | When it started. |
| `end_at` | `TIMESTAMP` | yes | `End` | UTC | unknown | When it ended. Unknown while it runs. |
| `elapsed_s` | `BIGINT` | yes | `Elapsed` | seconds | not in this file | Wall time run. |
| `suspended_s` | `BIGINT` | yes | `Suspended` | seconds | not in this file | Time spent suspended. |
| `time_limit_s` | `BIGINT` | yes | `Timelimit` | seconds | not set or unlimited | The time limit. Partition_Limit means the partition's limit applies: NULL. |
| `time_limit_unlimited` | `BOOLEAN` | yes | derived | — | — | True when Timelimit printed UNLIMITED. Paired with `time_limit_s`. |
| `cpu_time_s` | `BIGINT` | yes | `CPUTime` | seconds | not in this file | Elapsed times allocated CPUs. |
| `total_cpu_s` | `DOUBLE` | yes | `TotalCPU` | seconds | not in this file | CPU time used, user plus system. |
| `user_cpu_s` | `DOUBLE` | yes | `UserCPU` | seconds | not in this file | CPU time used in user mode. |
| `system_cpu_s` | `DOUBLE` | yes | `SystemCPU` | seconds | not in this file | CPU time used in system mode. |
| `exit_code` | `BIGINT` | yes | `ExitCode` | — | not set | The exit status, from code:signal. |
| `exit_signal` | `BIGINT` | yes | `ExitCode` | — | not set | The signal that ended it, from code:signal. 0 when none. |
| `alloc_cpu_count` | `BIGINT` | yes | `AllocCPUS` | count | not in this file | CPUs allocated. |
| `req_cpu_count` | `BIGINT` | yes | `ReqCPUS` | count | not in this file | CPUs requested. |
| `alloc_node_count` | `BIGINT` | yes | `AllocNodes` | count | not in this file | Nodes allocated. 0 while pending. |
| `req_node_count` | `BIGINT` | yes | `ReqNodes` | count | not in this file | Nodes requested. |
| `node_count` | `BIGINT` | yes | `NNodes` | count | not in this file | Nodes: the allocated count once started, the requested count before. |
| `nodes_printed` | `VARCHAR` | yes | `NodeList` | — | not set | The hostlist as printed; expanded in the node child. Paired with `core.sacct_step_node`. |
| `tres_alloc_printed` | `VARCHAR` | yes | `AllocTRES` | — | not set | The allocated TRES list as printed; items in the TRES child. Paired with `core.sacct_step_tres`. |
| `consumed_energy_joules` | `BIGINT` | yes | `ConsumedEnergyRaw` | joules | not set | Energy consumed. |
| `container` | `VARCHAR` | yes | `Container` | — | not set | The OCI container bundle path. |
| `submit_line` | `VARCHAR` | yes | `SubmitLine` | — | not set | The command line submitted. Holds raw newlines and blank lines. May hold a newline. |
| `step_name` | `VARCHAR` | no | `JobID` | — | — | The step as printed after the dot: batch, extern, interactive, 0, ... (D-013). |
| `step_id` | `BIGINT` | yes | `JobID` | — | not applicable | The step number, for numbered steps only. |
| `layout` | `VARCHAR` | yes | `Layout` | — | unknown | The task layout word: Block, Cyclic, ... Unknown is NULL. |
| `task_count` | `BIGINT` | yes | `NTasks` | count | not in this file | Tasks in the step. |
| `req_cpu_freq_printed` | `VARCHAR` | yes | `ReqCPUFreq` | — | unknown | The requested CPU frequency as printed; its unit is to verify. |
| `req_cpu_freq_min_printed` | `VARCHAR` | yes | `ReqCPUFreqMin` | — | unknown | The requested minimum, as printed. |
| `req_cpu_freq_max_printed` | `VARCHAR` | yes | `ReqCPUFreqMax` | — | unknown | The requested maximum, as printed. |
| `req_cpu_freq_gov_printed` | `VARCHAR` | yes | `ReqCPUFreqGov` | — | unknown | The requested governor, printed as a number under --noconvert. |
| `ave_cpu_freq_printed` | `VARCHAR` | yes | `AveCPUFreq` | — | not set | The average CPU frequency as printed; its unit is to verify. |
| `ave_cpu_s` | `BIGINT` | yes | `AveCPU` | seconds | not set | Average CPU time of the step's tasks. |
| `min_cpu_s` | `BIGINT` | yes | `MinCPU` | seconds | not set | Least CPU time of one task. |
| `min_cpu_node` | `VARCHAR` | yes | `MinCPUNode` | — | not set | The node of that task. |
| `min_cpu_task` | `BIGINT` | yes | `MinCPUTask` | — | not set | That task's rank. |
| `ave_rss_bytes` | `BIGINT` | yes | `AveRSS` | bytes | not set | Average resident set size of the tasks. |
| `max_rss_bytes` | `BIGINT` | yes | `MaxRSS` | bytes | not set | Largest resident set size of one task. |
| `max_rss_node` | `VARCHAR` | yes | `MaxRSSNode` | — | not set | The node of that task. |
| `max_rss_task` | `BIGINT` | yes | `MaxRSSTask` | — | not set | That task's rank. |
| `ave_vmem_bytes` | `BIGINT` | yes | `AveVMSize` | bytes | not set | Average virtual memory size of the tasks. |
| `max_vmem_bytes` | `BIGINT` | yes | `MaxVMSize` | bytes | not set | Largest virtual memory size of one task. |
| `max_vmem_node` | `VARCHAR` | yes | `MaxVMSizeNode` | — | not set | The node of that task. |
| `max_vmem_task` | `BIGINT` | yes | `MaxVMSizeTask` | — | not set | That task's rank. |
| `ave_pages` | `BIGINT` | yes | `AvePages` | count | not set | Average page faults of the tasks. |
| `max_pages` | `BIGINT` | yes | `MaxPages` | count | not set | Most page faults of one task. |
| `max_pages_node` | `VARCHAR` | yes | `MaxPagesNode` | — | not set | The node of that task. |
| `max_pages_task` | `BIGINT` | yes | `MaxPagesTask` | — | not set | That task's rank. |
| `ave_disk_read_bytes` | `BIGINT` | yes | `AveDiskRead` | bytes | not set | Average bytes read by the tasks. |
| `max_disk_read_bytes` | `BIGINT` | yes | `MaxDiskRead` | bytes | not set | Most bytes read by one task. |
| `max_disk_read_node` | `VARCHAR` | yes | `MaxDiskReadNode` | — | not set | The node of that task. |
| `max_disk_read_task` | `BIGINT` | yes | `MaxDiskReadTask` | — | not set | That task's rank. |
| `ave_disk_write_bytes` | `BIGINT` | yes | `AveDiskWrite` | bytes | not set | Average bytes written by the tasks. |
| `max_disk_write_bytes` | `BIGINT` | yes | `MaxDiskWrite` | bytes | not set | Most bytes written by one task. |
| `max_disk_write_node` | `VARCHAR` | yes | `MaxDiskWriteNode` | — | not set | The node of that task. |
| `max_disk_write_task` | `BIGINT` | yes | `MaxDiskWriteTask` | — | not set | That task's rank. |

### `core.sacct_step_node`

One row per node of a core.sacct_step row's hostlist.

- **Grain:** one per node.
- **Key within a file:** `file_id` + `job_ref`, `step_name`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_step`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **From:** `NodeList`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `step_name` | `VARCHAR` | no | derived | — | — | The parent's key: The step as printed after the dot: batch, extern, interactive, 0, ... (D-013). |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.sacct_step_tres`

One row per TRES item of a core.sacct_step row (D-008).

- **Grain:** one per TRES item.
- **Key within a file:** `file_id` + `job_ref`, `step_name`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_step`.
- **Shape:** tres (`plans/tables/shapes/`).
- **From:** `AllocTRES`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `step_name` | `VARCHAR` | no | derived | — | — | The parent's key: The step as printed after the dot: batch, extern, interactive, 0, ... (D-013). |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.sacct_step_tres_usage`

One row per TRES item, per direction and statistic, of one step's gathered usage: the 16 TRESUsage* fields as one table, with the node and task of each extreme.

- **Grain:** one per TRES per direction and statistic.
- **Key within a file:** `file_id` + `job_ref`, `step_name`, `direction`, `stat`, `ord`.
- **Source:** `sacct`.
- **Parent:** `core.sacct_step`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `record_no` | `BIGINT` | no | position | — | — | 1-based record number in the body, counted after re-splitting. It traces back to raw. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The parent's key: The printed identity without the step: N, N_k or N+M (D-006). The key. |
| `step_name` | `VARCHAR` | no | derived | — | — | The parent's key: The step as printed after the dot: batch, extern, interactive, 0, ... (D-013). |
| `direction` | `VARCHAR` | no | derived | — | — | in or out, from the field's name. Values: `in`, `out`. |
| `stat` | `VARCHAR` | no | derived | — | — | ave, max, min or tot, from the field's name. Values: `ave`, `max`, `min`, `tot`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, vmem, pages, fs, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: disk, gpumem, gpuutil. |
| `value` | `DOUBLE` | no | derived | row | — | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | bytes for mem, vmem and fs; seconds for cpu; joules for energy; count for pages; unknown for gres/gpumem and gres/gpuutil until their unit is settled. Values: `count`, `bytes`, `seconds`, `joules`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed. |
| `node_name` | `VARCHAR` | yes | derived | — | not applicable or not set | The node of the extreme, for max and min. Not applicable for ave and tot. |
| `task_id` | `BIGINT` | yes | derived | — | not applicable or not set | The task rank of the extreme, for max and min. Not applicable for ave, tot and energy. |

### `core.scontrol_node`

One row per node the controller knew at capture time: its hardware, its state and flags, why it is drained or down, what it has configured and allocated, and which partitions and reservation it belongs to.

- **Grain:** one per node.
- **Key within a file:** `file_id` + `node_name`.
- **Source:** `scontrol-node`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `node_name` | `VARCHAR` | no | `NodeName` | — | — | The node's name; the key. |
| `node_addr` | `VARCHAR` | yes | `NodeAddr` | — | not in this file | The address slurmctld uses to reach the node. |
| `node_hostname` | `VARCHAR` | yes | `NodeHostName` | — | not in this file | The host name slurmd reports. It can differ from node_name, so both are kept. |
| `arch` | `VARCHAR` | yes | `Arch` | — | not set | The processor architecture slurmd reports. Absent while a node has never registered. Optional: printed only when set. |
| `os` | `VARCHAR` | yes | `OS` | — | not set | The operating system string slurmd reports: the rest of its line. Absent while a node has never registered. Optional: printed only when set. |
| `version` | `VARCHAR` | yes | `Version` | — | not set | The slurmd version. Absent while a node has never registered. Optional: printed only when set. |
| `owner` | `VARCHAR` | yes | `Owner` | — | not set | The user who owns the node, if any. N/A means none. |
| `mcs_label` | `VARCHAR` | yes | `MCS_label` | — | not set | The node's MCS label. N/A means none. |
| `board_count` | `BIGINT` | yes | `Boards` | count | not in this file | The number of boards. |
| `socket_count` | `BIGINT` | yes | `Sockets` | count | not in this file | The number of sockets. |
| `cores_per_socket` | `BIGINT` | yes | `CoresPerSocket` | count | not in this file | The number of cores per socket. |
| `threads_per_core` | `BIGINT` | yes | `ThreadsPerCore` | count | not in this file | The number of threads per core. |
| `cpu_count` | `BIGINT` | yes | `CPUTot` | count | not in this file | The number of CPUs. |
| `cpu_effective_count` | `BIGINT` | yes | `CPUEfctv` | count | not in this file | The CPUs available to jobs: CPUTot less the specialized cores. |
| `cpu_alloc_count` | `BIGINT` | yes | `CPUAlloc` | count | not in this file | The CPUs allocated to jobs now. |
| `cpu_load` | `DOUBLE` | yes | `CPULoad` | — | not set | The load average slurmd reports. N/A while slurmd has not reported. |
| `real_memory_bytes` | `BIGINT` | yes | `RealMemory` | bytes | not in this file | The memory configured for jobs. Printed as bare MiB. |
| `alloc_memory_bytes` | `BIGINT` | yes | `AllocMem` | bytes | not in this file | The memory allocated to jobs now. Printed as bare MiB. |
| `free_memory_bytes` | `BIGINT` | yes | `FreeMem` | bytes | not set | The free memory slurmd reports. Printed as bare MiB; N/A while slurmd has not reported. |
| `tmp_disk_bytes` | `BIGINT` | yes | `TmpDisk` | bytes | not in this file | The temporary disk space configured. Printed as bare MiB. |
| `weight` | `BIGINT` | yes | `Weight` | — | not in this file | The scheduling weight. Slurm prefers nodes with a lower weight. |
| `current_watts` | `BIGINT` | yes | `CurrentWatts` | watts | not in this file | The power draw now, in watts. 0 when no energy plugin reports. |
| `average_watts` | `BIGINT` | yes | `AveWatts` | watts | not in this file | The average power draw, in watts. 0 when no energy plugin reports. |
| `restricted_cores_per_gpu_printed` | `VARCHAR` | yes | `RestrictedCoresPerGPU` | — | not set | Kept whole until its form is known (design §12). Optional: printed only when set. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | The base state word: IDLE, MIXED, ALLOCATED, DOWN, UNKNOWN, ... |
| `state_flags` | `VARCHAR[]` | yes | `State` | — | not in this file | The flag words after the base state, in printed order: DRAIN, PLANNED, RESERVED, NOT_RESPONDING, COMPLETING, REBOOT_REQUESTED, ... Empty when there are none. |
| `state_printed` | `VARCHAR` | yes | `State` | — | not in this file | The state as printed, for example MIXED+DRAIN. Paired with `state`. |
| `next_state` | `VARCHAR` | yes | `NextState` | — | not set | The state the node takes after a reboot, when one is requested. Optional: printed only when set. |
| `reason` | `VARCHAR` | yes | `Reason` | — | not set | Why the node is drained or down: the text before the [user@epoch] tail. Optional: printed only when set. |
| `reason_user` | `VARCHAR` | yes | `Reason` | — | not set | Who set the reason. NULL when the tail is absent. Optional: printed only when set. |
| `reason_at` | `TIMESTAMP` | yes | `Reason` | UTC | not set | When the reason was set. NULL when the tail is absent. Optional: printed only when set. |
| `reason_printed` | `VARCHAR` | yes | `Reason` | — | not set | The reason as printed, tail included. Paired with `reason`. Optional: printed only when set. |
| `reservation` | `VARCHAR` | yes | `ReservationName` | — | not set | The reservation the node is in, when it is in one. Optional: printed only when set. |
| `comment` | `VARCHAR` | yes | `Comment` | — | not set or not in this file | The admin's free-text comment: the rest of its line. Optional: printed only when set. |
| `extra` | `VARCHAR` | yes | `Extra` | — | not set or not in this file | The admin's free-text extra field: the rest of its line. Optional: printed only when set. |
| `boot_at` | `TIMESTAMP` | yes | `BootTime` | UTC | not set | When the node booted. |
| `slurmd_start_at` | `TIMESTAMP` | yes | `SlurmdStartTime` | UTC | not set | When slurmd started. |
| `last_busy_at` | `TIMESTAMP` | yes | `LastBusyTime` | UTC | not set or unknown | When the node last ran a job. Unknown while slurmd has not reported. |
| `resume_after_at` | `TIMESTAMP` | yes | `ResumeAfterTime` | UTC | not set | When a down node is set to resume, if a time was given. |
| `suspend_time_s` | `BIGINT` | yes | `SuspendTime` | seconds | unlimited | The node's power-save idle time, in seconds as slurm.conf documents it. |
| `suspend_time_unlimited` | `BOOLEAN` | yes | derived | — | — | True when SuspendTime printed INFINITE. Paired with `suspend_time_s`. |
| `partition` | `VARCHAR` | yes | `Partitions` | — | not applicable | The one partition when exactly one is listed. NULL when several are. |
| `partition_printed` | `VARCHAR` | yes | `Partitions` | — | not in this file | The partition list as printed; one row per name in the partition child. Paired with `core.scontrol_node_partition`. |
| `available_features_printed` | `VARCHAR` | yes | `AvailableFeatures` | — | not set | The available features as printed; one row per name in the feature child, kind available. Paired with `core.scontrol_node_feature`. |
| `active_features_printed` | `VARCHAR` | yes | `ActiveFeatures` | — | not set | The active features as printed; one row per name in the feature child, kind active. Paired with `core.scontrol_node_feature`. |
| `cfg_tres_printed` | `VARCHAR` | yes | `CfgTRES` | — | not set | The configured TRES as printed; items in the TRES child, kind cfg. Paired with `core.scontrol_node_tres`. |
| `alloc_tres_printed` | `VARCHAR` | yes | `AllocTRES` | — | not set | The allocated TRES as printed; items in the TRES child, kind alloc. Empty on an idle node. Paired with `core.scontrol_node_tres`. |
| `gres_printed` | `VARCHAR` | yes | `Gres` | — | not set | The configured GRES as printed, for example gpu:4(S:0-1); items in the GRES child, kind cfg. Paired with `core.scontrol_node_gres`. |
| `gres_used_printed` | `VARCHAR` | yes | `GresUsed` | — | not set or not in this file | The GRES in use, as printed with scontrol -d; items in the GRES child, kind used. Paired with `core.scontrol_node_gres`. Optional: printed only when set. |
| `gres_drain_printed` | `VARCHAR` | yes | `GresDrain` | — | not set or not in this file | The drained GRES as printed; items in the GRES child, kind drain. Paired with `core.scontrol_node_gres`. Optional: printed only when set. |

### `core.scontrol_node_partition`

One row per partition in a core.scontrol_node row's list.

- **Grain:** one per listed partition.
- **Key within a file:** `file_id` + `node_name`, `ord`.
- **Source:** `scontrol-node`.
- **Parent:** `core.scontrol_node`.
- **Shape:** partition_list (`plans/tables/shapes/`).
- **From:** `Partitions`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `node_name` | `VARCHAR` | no | derived | — | — | The parent's key: The node's name; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `partition` | `VARCHAR` | no | derived | — | — | One partition name. |

### `core.scontrol_node_feature`

One row per name in a core.scontrol_node row's list.

- **Grain:** one per name per kind.
- **Key within a file:** `file_id` + `node_name`, `kind`, `ord`.
- **Source:** `scontrol-node`.
- **Parent:** `core.scontrol_node`.
- **Shape:** name_list (`plans/tables/shapes/`).
- **Kinds:** `available` from `AvailableFeatures`, `active` from `ActiveFeatures`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `node_name` | `VARCHAR` | no | derived | — | — | The parent's key: The node's name; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: available: AvailableFeatures, active: ActiveFeatures. Values: `available`, `active`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `feature` | `VARCHAR` | no | derived | — | — | The name, without its negation mark. |
| `negated` | `BOOLEAN` | no | derived | — | — | Always false: this source has no negation. |

### `core.scontrol_node_tres`

One row per TRES item of a core.scontrol_node row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `node_name`, `kind`, `ord`.
- **Source:** `scontrol-node`.
- **Parent:** `core.scontrol_node`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `cfg` from `CfgTRES`, `alloc` from `AllocTRES`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `node_name` | `VARCHAR` | no | derived | — | — | The parent's key: The node's name; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: cfg: CfgTRES, alloc: AllocTRES. Values: `cfg`, `alloc`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.scontrol_node_gres`

One row per TRES item of a core.scontrol_node row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `node_name`, `kind`, `ord`.
- **Source:** `scontrol-node`.
- **Parent:** `core.scontrol_node`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `cfg` from `Gres`, `used` from `GresUsed`, `drain` from `GresDrain`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `node_name` | `VARCHAR` | no | derived | — | — | The parent's key: The node's name; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: cfg: Gres, used: GresUsed, drain: GresDrain. Values: `cfg`, `used`, `drain`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.scontrol_partition`

One row per partition the controller knew at capture time: its limits, defaults, priority settings, state, and which nodes, accounts, groups and QOS it admits.

- **Grain:** one per partition.
- **Key within a file:** `file_id` + `partition`.
- **Source:** `scontrol-partition`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `partition` | `VARCHAR` | no | `PartitionName` | — | — | The partition's name; the key. Names are case-sensitive. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | UP, DOWN, DRAIN or INACTIVE, one word. Values: `UP`, `DOWN`, `DRAIN`, `INACTIVE`. |
| `is_default` | `BOOLEAN` | yes | `Default` | — | not in this file | This is the cluster's default partition. |
| `is_hidden` | `BOOLEAN` | yes | `Hidden` | — | not in this file | The partition is hidden from ordinary users. |
| `alternate` | `VARCHAR` | yes | `Alternate` | — | not set or not in this file | The partition jobs move to when this one is down. Optional: printed only when set. |
| `qos` | `VARCHAR` | yes | `QoS` | — | not set | The partition QOS. N/A means none. |
| `allow_accounts_printed` | `VARCHAR` | yes | `AllowAccounts` | — | not set or not in this file | AllowAccounts as printed. ALL, or one row per name in the access child, kind allow_account. Paired with `core.scontrol_partition_access`. Optional: printed only when set. |
| `is_allow_account_all` | `BOOLEAN` | yes | `AllowAccounts` | — | not set or not in this file | True when AllowAccounts printed ALL, false when it listed names. Optional: printed only when set. |
| `allow_groups_printed` | `VARCHAR` | yes | `AllowGroups` | — | not set | AllowGroups as printed. ALL, or one row per name in the access child, kind allow_group. Paired with `core.scontrol_partition_access`. |
| `is_allow_group_all` | `BOOLEAN` | yes | `AllowGroups` | — | not set | True when AllowGroups printed ALL, false when it listed names. |
| `allow_qos_printed` | `VARCHAR` | yes | `AllowQos` | — | not set or not in this file | AllowQos as printed. ALL, or one row per name in the access child, kind allow_qos. Paired with `core.scontrol_partition_access`. Optional: printed only when set. |
| `is_allow_qos_all` | `BOOLEAN` | yes | `AllowQos` | — | not set or not in this file | True when AllowQos printed ALL, false when it listed names. Optional: printed only when set. |
| `deny_accounts_printed` | `VARCHAR` | yes | `DenyAccounts` | — | not set or not in this file | DenyAccounts as printed. ALL, or one row per name in the access child, kind deny_account. Paired with `core.scontrol_partition_access`. Optional: printed only when set. |
| `is_deny_account_all` | `BOOLEAN` | yes | `DenyAccounts` | — | not set or not in this file | True when DenyAccounts printed ALL, false when it listed names. Optional: printed only when set. |
| `deny_qos_printed` | `VARCHAR` | yes | `DenyQos` | — | not set or not in this file | DenyQos as printed. ALL, or one row per name in the access child, kind deny_qos. Paired with `core.scontrol_partition_access`. Optional: printed only when set. |
| `is_deny_qos_all` | `BOOLEAN` | yes | `DenyQos` | — | not set or not in this file | True when DenyQos printed ALL, false when it listed names. Optional: printed only when set. |
| `alloc_nodes_printed` | `VARCHAR` | yes | `AllocNodes` | — | not set | AllocNodes as printed. ALL, or one row per name in the access child, kind alloc_node. Paired with `core.scontrol_partition_access`. |
| `is_alloc_node_all` | `BOOLEAN` | yes | `AllocNodes` | — | not set | True when AllocNodes printed ALL, false when it listed names. |
| `is_root_only` | `BOOLEAN` | yes | `RootOnly` | — | not in this file | Only root may submit to the partition. |
| `is_root_jobs_disabled` | `BOOLEAN` | yes | `DisableRootJobs` | — | not in this file | Root may not run jobs in the partition. |
| `is_reservation_required` | `BOOLEAN` | yes | `ReqResv` | — | not in this file | Jobs must name a reservation to run here. |
| `max_time_s` | `BIGINT` | yes | `MaxTime` | seconds | unlimited | The longest time limit a job may ask for. |
| `max_time_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxTime printed UNLIMITED. Paired with `max_time_s`. |
| `default_time_s` | `BIGINT` | yes | `DefaultTime` | seconds | not set or unlimited | The time limit of a job that asks for none. NONE means MaxTime applies. |
| `default_time_unlimited` | `BOOLEAN` | yes | derived | — | — | True when DefaultTime printed UNLIMITED. Paired with `default_time_s`. |
| `over_time_limit_s` | `BIGINT` | yes | `OverTimeLimit` | seconds | not set or unlimited | How long a job may run past its limit. Printed in minutes, as slurm.conf documents it; NONE when unset. |
| `over_time_limit_unlimited` | `BOOLEAN` | yes | derived | — | — | True when OverTimeLimit printed UNLIMITED. Paired with `over_time_limit_s`. |
| `grace_time_s` | `BIGINT` | yes | `GraceTime` | seconds | not in this file | The preemption grace time, in seconds as slurm.conf documents it. |
| `min_nodes` | `BIGINT` | yes | `MinNodes` | count | not in this file | The fewest nodes a job may ask for. |
| `max_nodes` | `BIGINT` | yes | `MaxNodes` | count | unlimited | The most nodes a job may ask for. |
| `max_nodes_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxNodes printed UNLIMITED. Paired with `max_nodes`. |
| `max_cpus_per_node` | `BIGINT` | yes | `MaxCPUsPerNode` | count | unlimited | The most CPUs a job may take on one node. |
| `max_cpus_per_node_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxCPUsPerNode printed UNLIMITED. Paired with `max_cpus_per_node`. |
| `max_cpus_per_socket` | `BIGINT` | yes | `MaxCPUsPerSocket` | count | unlimited | The most CPUs a job may take on one socket. |
| `max_cpus_per_socket_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxCPUsPerSocket printed UNLIMITED. Paired with `max_cpus_per_socket`. |
| `def_mem_per_node_bytes` | `BIGINT` | yes | `DefMemPerNode` | bytes | not set or unlimited or not in this file | The default memory per node. Printed unless DefMemPerCPU is. Optional: printed only when set. |
| `def_mem_per_node_unlimited` | `BOOLEAN` | yes | derived | — | — | True when DefMemPerNode printed UNLIMITED. Paired with `def_mem_per_node_bytes`. |
| `def_mem_per_cpu_bytes` | `BIGINT` | yes | `DefMemPerCPU` | bytes | not set or unlimited or not in this file | The default memory per CPU. Printed unless DefMemPerNode is. Optional: printed only when set. |
| `def_mem_per_cpu_unlimited` | `BOOLEAN` | yes | derived | — | — | True when DefMemPerCPU printed UNLIMITED. Paired with `def_mem_per_cpu_bytes`. |
| `max_mem_per_node_bytes` | `BIGINT` | yes | `MaxMemPerNode` | bytes | not set or unlimited or not in this file | The most memory per node. Printed unless MaxMemPerCPU is. Optional: printed only when set. |
| `max_mem_per_node_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxMemPerNode printed UNLIMITED. Paired with `max_mem_per_node_bytes`. |
| `max_mem_per_cpu_bytes` | `BIGINT` | yes | `MaxMemPerCPU` | bytes | not set or unlimited or not in this file | The most memory per CPU. Printed unless MaxMemPerNode is. Optional: printed only when set. |
| `max_mem_per_cpu_unlimited` | `BOOLEAN` | yes | derived | — | — | True when MaxMemPerCPU printed UNLIMITED. Paired with `max_mem_per_cpu_bytes`. |
| `job_defaults_printed` | `VARCHAR` | yes | `JobDefaults` | — | not set | key=value pairs such as DefCpuPerGPU=..., kept whole (design §12). |
| `priority_job_factor` | `BIGINT` | yes | `PriorityJobFactor` | — | not in this file | The partition factor. sprio scales it by the maximum over partitions and PriorityWeightPartition. |
| `priority_tier` | `BIGINT` | yes | `PriorityTier` | — | not in this file | The priority tier. Slurm schedules a higher tier before a lower one. |
| `preempt_mode` | `VARCHAR[]` | yes | `PreemptMode` | — | not in this file | Slurm's preemption mode words, usually one: OFF, REQUEUE, SUSPEND, GANG, ... |
| `oversubscribe` | `VARCHAR` | yes | `OverSubscribe` | — | not in this file | The oversubscribe setting as printed: NO, YES:4, FORCE:2, EXCLUSIVE. |
| `is_exclusive` | `BOOLEAN` | yes | `Exclusive` | — | not in this file | Jobs get whole nodes. |
| `is_least_loaded_nodes` | `BOOLEAN` | yes | `LLN` | — | not in this file | Slurm allocates the least loaded nodes first. |
| `select_type_parameters` | `VARCHAR[]` | yes | `SelectTypeParameters` | — | not set | The partition's override of SelectTypeParameters, such as CR_CORE_MEMORY. NONE means no override. |
| `node_count` | `BIGINT` | yes | `TotalNodes` | count | not in this file | The number of nodes in the partition. |
| `cpu_count` | `BIGINT` | yes | `TotalCPUs` | count | not in this file | The number of CPUs in the partition. |
| `nodes_printed` | `VARCHAR` | yes | `Nodes` | — | not set | The hostlist as printed; expanded in the node child. (null) on a partition with no nodes. Paired with `core.scontrol_partition_node`. |
| `node_sets_printed` | `VARCHAR` | yes | `NodeSets` | — | not set | The nodeset names the partition is defined from, kept whole. Optional: printed only when set. |
| `tres_printed` | `VARCHAR` | yes | `TRES` | — | not set | The partition's TRES as printed; items in the TRES child, kind tres. (null) on a partition with no nodes. Paired with `core.scontrol_partition_tres`. |
| `tres_billing_weights_printed` | `VARCHAR` | yes | `TRESBillingWeights` | — | not set or not in this file | The billing weights as printed, for example CPU=1.0,Mem=0.25G; items in the TRES child, kind billing_weight. Paired with `core.scontrol_partition_tres`. Optional: printed only when set. |

### `core.scontrol_partition_node`

One row per node of a core.scontrol_partition row's hostlist.

- **Grain:** one per node.
- **Key within a file:** `file_id` + `partition`, `ord`.
- **Source:** `scontrol-partition`.
- **Parent:** `core.scontrol_partition`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **From:** `Nodes`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `partition` | `VARCHAR` | no | derived | — | — | The parent's key: The partition's name; the key. Names are case-sensitive. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.scontrol_partition_tres`

One row per TRES item of a core.scontrol_partition row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `partition`, `kind`, `ord`.
- **Source:** `scontrol-partition`.
- **Parent:** `core.scontrol_partition`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `tres` from `TRES`, `billing_weight` from `TRESBillingWeights`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `partition` | `VARCHAR` | no | derived | — | — | The parent's key: The partition's name; the key. Names are case-sensitive. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: tres: TRES, billing_weight: TRESBillingWeights. Values: `tres`, `billing_weight`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.scontrol_partition_access`

One row per name in a core.scontrol_partition row's list.

- **Grain:** one per name per kind.
- **Key within a file:** `file_id` + `partition`, `kind`, `ord`.
- **Source:** `scontrol-partition`.
- **Parent:** `core.scontrol_partition`.
- **Shape:** name_list (`plans/tables/shapes/`).
- **Kinds:** `allow_account` from `AllowAccounts`, `allow_group` from `AllowGroups`, `allow_qos` from `AllowQos`, `deny_account` from `DenyAccounts`, `deny_qos` from `DenyQos`, `alloc_node` from `AllocNodes`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `partition` | `VARCHAR` | no | derived | — | — | The parent's key: The partition's name; the key. Names are case-sensitive. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: allow_account: AllowAccounts, allow_group: AllowGroups, allow_qos: AllowQos, deny_account: DenyAccounts, deny_qos: DenyQos, alloc_node: AllocNodes. Values: `allow_account`, `allow_group`, `allow_qos`, `deny_account`, `deny_qos`, `alloc_node`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `name` | `VARCHAR` | no | derived | — | — | The name, without its negation mark. |
| `negated` | `BOOLEAN` | no | derived | — | — | Always false: this source has no negation. |

### `core.scontrol_reservation`

One row per reservation the controller knew at capture time: when it holds, which nodes and TRES it holds, who may use it, and whether it is active.

- **Grain:** one per reservation.
- **Key within a file:** `file_id` + `reservation`.
- **Source:** `scontrol-reservation`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `reservation` | `VARCHAR` | no | `ReservationName` | — | — | The reservation's name; the key. |
| `start_at` | `TIMESTAMP` | yes | `StartTime` | UTC | not in this file | When the reservation starts. |
| `end_at` | `TIMESTAMP` | yes | `EndTime` | UTC | not in this file | When the reservation ends. |
| `duration_s` | `BIGINT` | yes | `Duration` | seconds | unlimited | The reservation's length. |
| `duration_unlimited` | `BOOLEAN` | yes | derived | — | — | True when Duration printed UNLIMITED. Paired with `duration_s`. |
| `state` | `VARCHAR` | yes | `State` | — | not in this file | ACTIVE or INACTIVE, as printed. Values: `ACTIVE`, `INACTIVE`. |
| `nodes_printed` | `VARCHAR` | yes | `Nodes` | — | not set | The hostlist as printed; expanded in the node child. Paired with `core.scontrol_reservation_node`. |
| `node_count` | `BIGINT` | yes | `NodeCnt` | count | not in this file | The number of nodes. |
| `core_count` | `BIGINT` | yes | `CoreCnt` | count | not in this file | The number of cores. |
| `tres_printed` | `VARCHAR` | yes | `TRES` | — | not set | The TRES list as printed; items in the TRES child. Paired with `core.scontrol_reservation_tres`. |
| `features` | `VARCHAR` | yes | `Features` | — | not set | A constraint expression, kept whole. |
| `partition` | `VARCHAR` | yes | `PartitionName` | — | not set | The one partition the reservation is tied to. |
| `allowed_partitions_printed` | `VARCHAR` | yes | `AllowedPartitions` | — | not set | Kept whole; its form is to verify. |
| `licenses_printed` | `VARCHAR` | yes | `Licenses` | — | not set | name:count,... kept whole. |
| `burst_buffer` | `VARCHAR` | yes | `BurstBuffer` | — | not set | The burst buffer spec, as printed. |
| `flags` | `VARCHAR[]` | yes | `Flags` | — | not set | The flag words, in printed order. |
| `max_start_delay_printed` | `VARCHAR` | yes | `MaxStartDelay` | — | not set | Kept as printed until its form is known. |
| `users_printed` | `VARCHAR` | yes | `Users` | — | not set | The user list as printed; names in the access child. Paired with `core.scontrol_reservation_access`. |
| `accounts_printed` | `VARCHAR` | yes | `Accounts` | — | not set | The account list as printed; names in the access child. Paired with `core.scontrol_reservation_access`. |
| `groups_printed` | `VARCHAR` | yes | `Groups` | — | not set | The group list as printed; names in the access child. Paired with `core.scontrol_reservation_access`. |
| `qos_printed` | `VARCHAR` | yes | `QOS` | — | not set | Kept whole; probably a list, its form is to verify. |
| `comment` | `VARCHAR` | yes | `Comment` | — | not set or not in this file | The free-text comment. Optional: printed only when set. |

### `core.scontrol_reservation_node`

One row per node of a core.scontrol_reservation row's hostlist.

- **Grain:** one per node.
- **Key within a file:** `file_id` + `reservation`, `ord`.
- **Source:** `scontrol-reservation`.
- **Parent:** `core.scontrol_reservation`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **From:** `Nodes`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `reservation` | `VARCHAR` | no | derived | — | — | The parent's key: The reservation's name; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.scontrol_reservation_tres`

One row per TRES item of a core.scontrol_reservation row (D-008).

- **Grain:** one per TRES item.
- **Key within a file:** `file_id` + `reservation`, `ord`.
- **Source:** `scontrol-reservation`.
- **Parent:** `core.scontrol_reservation`.
- **Shape:** tres (`plans/tables/shapes/`).
- **From:** `TRES`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `reservation` | `VARCHAR` | no | derived | — | — | The parent's key: The reservation's name; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.scontrol_reservation_access`

One row per name in a core.scontrol_reservation row's list.

- **Grain:** one per name per kind.
- **Key within a file:** `file_id` + `reservation`, `kind`, `ord`.
- **Source:** `scontrol-reservation`.
- **Parent:** `core.scontrol_reservation`.
- **Shape:** name_list (`plans/tables/shapes/`).
- **Kinds:** `user` from `Users`, `account` from `Accounts`, `group` from `Groups`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `reservation` | `VARCHAR` | no | derived | — | — | The parent's key: The reservation's name; the key. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: user: Users, account: Accounts, group: Groups. Values: `user`, `account`, `group`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `name` | `VARCHAR` | no | derived | — | — | The name, without its negation mark. |
| `negated` | `BOOLEAN` | no | derived | — | — | True for a -name entry. |

### `core.scontrol_config`

One row per setting of the controller's configuration, in long form: (section, key) and the printed value, plus typed columns for the keys downstream reads often. The as of line and the status lines are rows of the status section.

- **Grain:** one per setting or status line.
- **Key within a file:** `file_id` + `section`, `key`.
- **Source:** `scontrol-config`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `object_no` | `BIGINT` | no | position | — | — | 1-based object number in the body. It traces back to raw. |
| `line_no` | `BIGINT` | no | position | — | — | The body line the row came from. It traces to raw.text_line and raw.text_kv. |
| `section` | `VARCHAR` | no | derived | — | — | main, a heading without its colon (Cgroup Support Configuration), or status; part of the key. |
| `key` | `VARCHAR` | no | derived | — | — | The setting's key as printed, [0] suffixes included; part of the key. For a status row: as_of, or the line's first word (Slurmctld(primary)). |
| `value_printed` | `VARCHAR` | yes | derived | — | not set | The value as printed, after the = and its padding; only the empty string is NULL, so (null), none and UNLIMITED stay as printed. For a status row, the rest of the line after the first word; for as_of, the epoch digits. |
| `value_int` | `BIGINT` | yes | derived | — | not set or not applicable | The value as an integer, for the TYPED_KEYS whose form is an integer (PriorityWeightAge). |
| `value_s` | `BIGINT` | yes | derived | seconds | not set or not applicable | The value in seconds, for the TYPED_KEYS whose form is a duration: [D-]HH:MM:SS (PriorityMaxAge), N sec (MinJobAge) or N min. |
| `value_bool` | `BOOLEAN` | yes | derived | — | not set or not applicable | The value as a boolean, for the yes/no TYPED_KEYS (PriorityFavorSmall). |
| `value_bytes` | `BIGINT` | yes | derived | bytes | not set or not applicable | The value in bytes, for the TYPED_KEYS printed as bare MiB (DefMemPerCPU). |
| `value_at` | `TIMESTAMP` | yes | derived | UTC | not set or not applicable | The value as a time, for the TYPED_KEYS printed as epoch seconds: the as_of row and BOOT_TIME. |

### `core.scontrol_job`

One row per job record the controller reported, in any state. The pending tasks of an array that have not been split off are one collapsed record. This is the controller's own view: per-partition priorities, the per-node allocation, the hold flag and the submit line, which squeue does not print.

- **Grain:** one per job record (pending tasks collapsed).
- **Key within a file:** `file_id` + `job_id`.
- **Source:** `scontrol-job`.
- **Raw-only fields:** `cluster` (provenance), `step_id.job_id` (duplicate), `step_id.step_het_component` (not meaningful), `step_id.step_id` (not meaningful), `job_resources` (not meaningful).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | `job_id` | — | — | The record's numeric id; the key. A split-off task has its own id, a collapsed record has the array's. |
| `array_job_id` | `BIGINT` | yes | `array_job_id` | — | not applicable | The array's id. NULL for a plain job. |
| `array_task_id` | `BIGINT` | yes | `array_task_id` | — | not set | The task index. Unset for a plain job and for a collapsed record. |
| `array_task_range` | `VARCHAR` | yes | `array_task_string` | — | not set | A collapsed record's task expression without its throttle (4-11). Only a collapsed record has one. |
| `array_task_throttle` | `BIGINT` | yes | `array_task_string` | — | not set | The %N throttle of the task expression. |
| `array_max_tasks` | `BIGINT` | yes | `array_max_tasks` | count | not set | The array's running-task limit as Slurm keeps it, on every record of the array. 0 when there is none, kept as printed (TO VERIFY, design §12). |
| `het_job_id` | `BIGINT` | yes | `het_job_id` | — | not applicable | The heterogeneous job's leader id. NULL when the job is not heterogeneous. |
| `het_job_offset` | `BIGINT` | yes | `het_job_offset` | — | not applicable | The heterogeneous component's offset. NULL with het_job_id. |
| `het_job_id_set_printed` | `VARCHAR` | yes | `het_job_id_set` | — | not set | The component id list, as printed. |
| `job_ref` | `VARCHAR` | no | derived | — | — | The printed identity without a step: N for a plain job and for a collapsed array record (D-020), N_k for a split-off task, N+M for a heterogeneous component. |
| `sluid` | `VARCHAR` | yes | `step_id.sluid` | — | not in this file | Slurm's unique job id. |
| `user_name` | `VARCHAR` | yes | `user_name` | — | not in this file | The user's name. |
| `user_id` | `BIGINT` | yes | `user_id` | — | not in this file | The uid. |
| `group_name` | `VARCHAR` | yes | `group_name` | — | not in this file | The group's name. |
| `group_id` | `BIGINT` | yes | `group_id` | — | not in this file | The gid. |
| `account` | `VARCHAR` | yes | `account` | — | not in this file | The account name. |
| `assoc_id` | `BIGINT` | yes | `association_id` | — | not in this file | The association id (sacctmgr_assoc). |
| `qos` | `VARCHAR` | yes | `qos` | — | not in this file | The QOS name. |
| `wckey` | `VARCHAR` | yes | `wckey` | — | not set | The WCKey. |
| `job_name` | `VARCHAR` | yes | `name` | — | not in this file | The job's name. It can hold =, commas and spaces. May hold a newline. |
| `mcs_label` | `VARCHAR` | yes | `mcs_label` | — | not set | The MCS label. |
| `mail_user` | `VARCHAR` | yes | `mail_user` | — | not set | The mail recipient: a user name or an address. |
| `mail_type` | `VARCHAR[]` | yes | `mail_type` | — | not in this file | The mail events: BEGIN, END, FAIL, REQUEUE, TIME=N%, ... [] when none. |
| `partition_printed` | `VARCHAR` | yes | `partition` | — | not in this file | The partition list as printed. Every name is a row of scontrol_job_partition. Paired with `core.scontrol_job_partition`. |
| `partition` | `VARCHAR` | yes | `partition` | — | not applicable | The one partition when exactly one is listed. NULL when several are. |
| `reservation` | `VARCHAR` | yes | `resv_name` | — | not set | The reservation the job runs in. |
| `alloc_node` | `VARCHAR` | yes | `allocating_node` | — | not in this file | The host the job was submitted from. The JSON has no session id. |
| `batch_host` | `VARCHAR` | yes | `batch_host` | — | not set | The node that runs the batch script. |
| `nodes_printed` | `VARCHAR` | yes | `nodes` | — | not set | The allocated nodes as printed. Expanded in scontrol_job_node, kind alloc. Paired with `core.scontrol_job_node`. |
| `req_nodes_printed` | `VARCHAR` | yes | `required_nodes` | — | not set | The required nodes as printed. Kind req in scontrol_job_node. Paired with `core.scontrol_job_node`. |
| `exc_nodes_printed` | `VARCHAR` | yes | `excluded_nodes` | — | not set | The excluded nodes as printed. Kind exc in scontrol_job_node. Paired with `core.scontrol_job_node`. |
| `sched_nodes_printed` | `VARCHAR` | yes | `scheduled_nodes` | — | not set | The backfill scheduler's planned nodes as printed. Kind sched in scontrol_job_node. Paired with `core.scontrol_job_node`. |
| `failed_nodes_printed` | `VARCHAR` | yes | `failed_node` | — | not set | The node whose failure ended the job, as printed. Kind failed in scontrol_job_node. Paired with `core.scontrol_job_node`. |
| `features` | `VARCHAR` | yes | `features` | — | not set | A constraint expression (&, |, [...]), kept whole. |
| `prefer` | `VARCHAR` | yes | `prefer` | — | not set | A preferred-feature expression, kept whole. |
| `cluster_features` | `VARCHAR` | yes | `cluster_features` | — | not set | The cluster features required. |
| `batch_features` | `VARCHAR` | yes | `batch_features` | — | not set | The features required of the batch host. |
| `network` | `VARCHAR` | yes | `network` | — | not set | The network specification. |
| `req_switch_count` | `BIGINT` | yes | `required_switches` | count | not in this file | The number of switches requested. |
| `wait4switch_s` | `BIGINT` | yes | `maximum_switch_wait_time` | seconds | not in this file | How long to wait for the switches. Slurm keeps it in seconds (TO VERIFY, design §12). |
| `gres_detail` | `VARCHAR[]` | yes | `gres_detail` | — | not in this file | One printed GRES allocation per allocated node, in node order: gpu:1(IDX:0). [] when the job holds no GRES. |
| `state` | `VARCHAR` | yes | `job_state` | — | not in this file | The base state: the first word of job_state, for example PENDING. |
| `state_flags` | `VARCHAR[]` | yes | `job_state` | — | not in this file | The state flags: the words of job_state after the first. [] when there is one word. |
| `reason` | `VARCHAR` | yes | `state_reason` | — | not set | The pending or failure reason code: Priority, Dependency. |
| `state_description` | `VARCHAR` | yes | `state_description` | — | not set | The controller's free-text detail of the reason. May hold a newline. |
| `is_held` | `BOOLEAN` | yes | `hold` | — | not in this file | Whether the job is held. |
| `priority` | `BIGINT` | yes | `priority` | — | not set | The integer priority. 0 for a held job. |
| `nice` | `BIGINT` | yes | `nice` | — | not in this file | The nice value. It can be negative. |
| `restart_count` | `BIGINT` | yes | `restart_cnt` | count | not in this file | How many times the job was restarted. |
| `exit_code_status` | `VARCHAR[]` | yes | `exit_code.status` | — | not in this file | The exit status words: SUCCESS, ERROR, SIGNALED. |
| `exit_code` | `BIGINT` | yes | `exit_code.return_code` | — | not set | The exit code. Unset for a signalled job. |
| `exit_signal` | `BIGINT` | yes | `exit_code.signal.id` | — | not set | The signal that ended the job. |
| `exit_signal_name` | `VARCHAR` | yes | `exit_code.signal.name` | — | not set | The signal's name: KILL, TERM, ... Slurm prints a number for a signal it has no name for. |
| `derived_exit_code_status` | `VARCHAR[]` | yes | `derived_exit_code.status` | — | not in this file | The derived exit status words: as exit_code_status, plus PENDING. |
| `derived_exit_code` | `BIGINT` | yes | `derived_exit_code.return_code` | — | not set | The derived exit code. |
| `derived_exit_signal` | `BIGINT` | yes | `derived_exit_code.signal.id` | — | not set | The derived exit signal. |
| `derived_exit_signal_name` | `VARCHAR` | yes | `derived_exit_code.signal.name` | — | not set | The derived exit signal's name. |
| `is_batch` | `BOOLEAN` | yes | `batch_flag` | — | not in this file | Whether the job is a batch job. |
| `is_requeue_allowed` | `BOOLEAN` | yes | `requeue` | — | not in this file | Whether the job may be requeued. |
| `is_reboot_requested` | `BOOLEAN` | yes | `reboot` | — | not in this file | Whether the job asked for a reboot. |
| `is_contiguous` | `BOOLEAN` | yes | `contiguous` | — | not in this file | Whether the job asked for contiguous nodes. |
| `cron` | `VARCHAR` | yes | `cron` | — | not set | The crontab specification of an scrontab job. |
| `shared` | `VARCHAR[]` | yes | `shared` | — | not in this file | The oversubscribe modes as a list. [] when none. |
| `profile` | `VARCHAR[]` | yes | `profile` | — | not in this file | The acct_gather profile types: ENERGY, TASK, ... NOT_SET is a sentinel, so [NOT_SET] gives []. |
| `flags` | `VARCHAR[]` | yes | `flags` | — | not in this file | The controller's job flags: DEPENDENT, BACKFILL_ATTEMPTED, ... |
| `dependency_printed` | `VARCHAR` | yes | `dependency` | — | not set | The dependency expression as printed. Items in scontrol_job_dependency. Paired with `core.scontrol_job_dependency`. |
| `is_dependency_any` | `BOOLEAN` | yes | `dependency` | — | not set | True when the dependency items are joined by ? (any one suffices). |
| `billable_tres` | `DOUBLE` | yes | `billable_tres` | count | not set | The billing units of the allocation. Unset until the job starts. |
| `submit_at` | `TIMESTAMP` | yes | `submit_time` | UTC | not in this file | When the job was submitted. |
| `eligible_at` | `TIMESTAMP` | yes | `eligible_time` | UTC | not set | When the job became eligible. 0 when held. |
| `accrue_at` | `TIMESTAMP` | yes | `accrue_time` | UTC | not set | When the job began accruing age priority. |
| `start_at` | `TIMESTAMP` | yes | `start_time` | UTC | not set or no estimate | When the job started, or the scheduler's estimate for a pending job. |
| `end_at` | `TIMESTAMP` | yes | `end_time` | UTC | not set or no estimate | When the job ended, or the expected end of a running job. |
| `deadline_at` | `TIMESTAMP` | yes | `deadline` | UTC | not set | The job's deadline. |
| `preempt_at` | `TIMESTAMP` | yes | `preempt_time` | UTC | not set | When the job was preempted. |
| `preemptable_at` | `TIMESTAMP` | yes | `preemptable_time` | UTC | not set | When the job becomes preemptable. |
| `suspend_at` | `TIMESTAMP` | yes | `suspend_time` | UTC | not set | When the job was last suspended or resumed. |
| `resize_at` | `TIMESTAMP` | yes | `resize_time` | UTC | not set | When the job was last resized. |
| `last_sched_eval_at` | `TIMESTAMP` | yes | `last_sched_evaluation` | UTC | not in this file | When the scheduler last evaluated the job. |
| `pre_suspend_s` | `BIGINT` | yes | `pre_sus_time` | seconds | not set | The run time before the last suspend: a duration, despite its name. |
| `time_limit_s` | `BIGINT` | yes | `time_limit` | seconds | unlimited | The time limit. The JSON is minutes. |
| `time_limit_unlimited` | `BOOLEAN` | yes | derived | — | — | True when time_limit is infinite. Paired with `time_limit_s`. |
| `time_min_s` | `BIGINT` | yes | `time_minimum` | seconds | unlimited | The --time-min limit. The JSON is minutes. |
| `time_min_unlimited` | `BOOLEAN` | yes | derived | — | — | True when time_minimum is infinite. Paired with `time_min_s`. |
| `delay_boot_s` | `BIGINT` | yes | `delay_boot` | seconds | not set | How long to delay a reboot. Slurm keeps it in seconds (TO VERIFY, design §12). |
| `cpu_count` | `BIGINT` | yes | `cpus` | count | not set | The number of CPUs. |
| `node_count` | `BIGINT` | yes | `node_count` | count | not set | The number of nodes: requested for a pending job, allocated for a running one. |
| `task_count` | `BIGINT` | yes | `tasks` | count | not set | The number of tasks. |
| `min_cpus_per_node` | `BIGINT` | yes | `minimum_cpus_per_node` | count | not set | The minimum CPUs per node. |
| `max_cpus` | `BIGINT` | yes | `max_cpus` | count | not set | The maximum CPUs. 0 means not set; kept as printed (TO VERIFY, design §12). |
| `max_nodes` | `BIGINT` | yes | `max_nodes` | count | not set | The maximum nodes. 0 means not set; kept as printed (TO VERIFY, design §12). |
| `cpus_per_task` | `BIGINT` | yes | `cpus_per_task` | count | not set | The CPUs per task. |
| `memory_per_node_bytes` | `BIGINT` | yes | `memory_per_node` | bytes | not set | The memory requested per node. Exactly one of this and memory_per_cpu_bytes is set. |
| `memory_per_cpu_bytes` | `BIGINT` | yes | `memory_per_cpu` | bytes | not set | The memory requested per CPU. |
| `min_tmp_disk_bytes` | `BIGINT` | yes | `minimum_tmp_disk_per_node` | bytes | not set | The minimum temporary disk per node (TO VERIFY, design §12). |
| `sockets_per_board` | `BIGINT` | yes | `sockets_per_board` | count | not in this file | The sockets per board. |
| `sockets_per_node` | `BIGINT` | yes | `sockets_per_node` | count | not set | The sockets per node. |
| `cores_per_socket` | `BIGINT` | yes | `cores_per_socket` | count | not set | The cores per socket. |
| `threads_per_core` | `BIGINT` | yes | `threads_per_core` | count | not set | The threads per core. |
| `tasks_per_board` | `BIGINT` | yes | `tasks_per_board` | count | not set | The tasks per board. |
| `tasks_per_core` | `BIGINT` | yes | `tasks_per_core` | count | not set or unlimited | The tasks per core. |
| `tasks_per_core_unlimited` | `BOOLEAN` | yes | derived | — | — | True when tasks_per_core is infinite. Paired with `tasks_per_core`. |
| `tasks_per_node` | `BIGINT` | yes | `tasks_per_node` | count | not set | The tasks per node. |
| `tasks_per_socket` | `BIGINT` | yes | `tasks_per_socket` | count | not set or unlimited | The tasks per socket. |
| `tasks_per_socket_unlimited` | `BOOLEAN` | yes | derived | — | — | True when tasks_per_socket is infinite. Paired with `tasks_per_socket`. |
| `tasks_per_tres` | `BIGINT` | yes | `tasks_per_tres` | count | not set | The tasks per TRES. |
| `core_spec` | `BIGINT` | yes | `core_spec` | count | placeholder | The specialized cores. Its placeholder is TO VERIFY (design §12). |
| `thread_spec` | `BIGINT` | yes | `thread_spec` | count | placeholder | The specialized threads. 32766 means none. |
| `segment_size` | `BIGINT` | yes | `segment_size` | count | not in this file | The segment size. |
| `job_size` | `VARCHAR[]` | yes | `job_size_str` | — | not in this file | The node-count expressions of a --nodes list. [] when none. |
| `cpu_frequency_min` | `BIGINT` | yes | `cpu_frequency_minimum` | — | not set | Slurm's CPU frequency value, kept as it is (TO VERIFY, design §12). |
| `cpu_frequency_max` | `BIGINT` | yes | `cpu_frequency_maximum` | — | not set | Slurm's CPU frequency value, kept as it is (TO VERIFY, design §12). |
| `cpu_frequency_governor` | `BIGINT` | yes | `cpu_frequency_governor` | — | not set | Slurm's governor code, kept as it is (TO VERIFY, design §12). |
| `memory_update_delay` | `BIGINT` | yes | `memory_update_delay` | — | not in this file | Kept as printed. The meaning and unit are TO VERIFY (design §12). |
| `memory_update_margin` | `BIGINT` | yes | `memory_update_margin` | — | not in this file | Kept as printed. The meaning and unit are TO VERIFY (design §12). |
| `tres_req_printed` | `VARCHAR` | yes | `tres_req_str` | — | not in this file | The requested TRES as printed. Items in scontrol_job_tres, kind req. Paired with `core.scontrol_job_tres`. |
| `tres_alloc_printed` | `VARCHAR` | yes | `tres_alloc_str` | — | not set | The allocated TRES as printed. Kind alloc. Paired with `core.scontrol_job_tres`. |
| `tres_per_job_printed` | `VARCHAR` | yes | `tres_per_job` | — | not set | The TRES per job as printed (gres/gpu:1). Kind per_job. Paired with `core.scontrol_job_tres`. |
| `tres_per_node_printed` | `VARCHAR` | yes | `tres_per_node` | — | not set | The TRES per node as printed. Kind per_node. Paired with `core.scontrol_job_tres`. |
| `tres_per_socket_printed` | `VARCHAR` | yes | `tres_per_socket` | — | not set | The TRES per socket as printed. Kind per_socket. Paired with `core.scontrol_job_tres`. |
| `tres_per_task_printed` | `VARCHAR` | yes | `tres_per_task` | — | not set | The TRES per task as printed (cpu=8). Kind per_task. Paired with `core.scontrol_job_tres`. |
| `cpus_per_tres_printed` | `VARCHAR` | yes | `cpus_per_tres` | — | not set | The CPUs per TRES as printed. Kind cpus_per_tres. Paired with `core.scontrol_job_tres`. |
| `mem_per_tres_printed` | `VARCHAR` | yes | `memory_per_tres` | — | not set | The memory per TRES as printed. Kind mem_per_tres; values in MiB (TO VERIFY, design §12). Paired with `core.scontrol_job_tres`. |
| `tres_bind` | `VARCHAR` | yes | `tres_bind` | — | not set | A binding specification, kept whole. |
| `tres_freq` | `VARCHAR` | yes | `tres_freq` | — | not set | A frequency specification, kept whole. |
| `licenses_printed` | `VARCHAR` | yes | `licenses` | — | not set | The licenses requested: name:count,... |
| `licenses_alloc_printed` | `VARCHAR` | yes | `licenses_allocated` | — | not set | The licenses allocated. |
| `allocation_select_type` | `VARCHAR[]` | yes | `job_resources.select_type` | — | not applicable | The select plugin's mode: CR_CORE_MEMORY, ... Optional: printed only when set. |
| `allocation_node_select_type` | `VARCHAR[]` | yes | `job_resources.nodes.select_type` | — | not applicable | The node selection mode: ONE_ROW, ... Optional: printed only when set. |
| `allocation_cpu_count` | `BIGINT` | yes | `job_resources.cpus` | count | not applicable | The CPUs allocated. Equals cpu_count for a running job. Optional: printed only when set. |
| `allocation_node_count` | `BIGINT` | yes | `job_resources.nodes.count` | count | not applicable | The nodes allocated: the number of scontrol_job_allocation rows. Optional: printed only when set. |
| `allocation_nodes_printed` | `VARCHAR` | yes | `job_resources.nodes.list` | — | not applicable | The allocation's hostlist. It can differ from nodes: a completing job holds resources with an empty nodes. The names are rows of scontrol_job_allocation. Paired with `core.scontrol_job_allocation`. Optional: printed only when set. |
| `is_allocation_whole_node` | `BOOLEAN` | yes | `job_resources.nodes.whole` | — | not applicable | Whether whole nodes were allocated. Optional: printed only when set. |
| `allocation_threads_per_core` | `BIGINT` | yes | `job_resources.threads_per_core` | count | not applicable or not set | The threads per core of the allocation. Optional: printed only when set. |
| `command` | `VARCHAR` | yes | `command` | — | not set | The script or command. Empty for an interactive job. May hold a newline. |
| `work_dir` | `VARCHAR` | yes | `current_working_directory` | — | not in this file | The working directory. May hold a newline. |
| `submit_line` | `VARCHAR` | yes | `submit_line` | — | not set | The sbatch or salloc command line as typed. It can hold raw newlines. May hold a newline. |
| `stdin_path` | `VARCHAR` | yes | `standard_input` | — | not set | Standard input as submitted. May hold a newline. |
| `stdout_path` | `VARCHAR` | yes | `standard_output` | — | not set | Standard output as submitted. May hold a newline. |
| `stderr_path` | `VARCHAR` | yes | `standard_error` | — | not set | Standard error as submitted. May hold a newline. |
| `stdin_expanded_path` | `VARCHAR` | yes | `stdin_expanded` | — | not set | Standard input with %j-style patterns expanded. May hold a newline. |
| `stdout_expanded_path` | `VARCHAR` | yes | `stdout_expanded` | — | not set | Standard output with %j-style patterns expanded. May hold a newline. |
| `stderr_expanded_path` | `VARCHAR` | yes | `stderr_expanded` | — | not set | Standard error with %j-style patterns expanded. May hold a newline. |
| `comment` | `VARCHAR` | yes | `comment` | — | not set | The user's comment. May hold a newline. |
| `admin_comment` | `VARCHAR` | yes | `admin_comment` | — | not set | The administrator's comment. May hold a newline. |
| `system_comment` | `VARCHAR` | yes | `system_comment` | — | not set | The system's comment. May hold a newline. |
| `extra` | `VARCHAR` | yes | `extra` | — | not set | The --extra string. May hold a newline. |
| `selinux_context` | `VARCHAR` | yes | `selinux_context` | — | not set | The SELinux context. |
| `burst_buffer` | `VARCHAR` | yes | `burst_buffer` | — | not set | The burst buffer specification. |
| `burst_buffer_state` | `VARCHAR` | yes | `burst_buffer_state` | — | not set | The burst buffer state. |
| `container` | `VARCHAR` | yes | `container` | — | not set | The container bundle path. |
| `container_id` | `VARCHAR` | yes | `container_id` | — | not set | The container id. |
| `container_type` | `VARCHAR` | yes | `container_type` | — | not set | The container type. |
| `federation_origin` | `VARCHAR` | yes | `federation_origin` | — | not set | The federation origin. |
| `federation_siblings_active` | `VARCHAR` | yes | `federation_siblings_active` | — | not set | The active federation siblings. |
| `federation_siblings_viable` | `VARCHAR` | yes | `federation_siblings_viable` | — | not set | The viable federation siblings. |

### `core.scontrol_job_partition`

One row per partition in a core.scontrol_job row's list.

- **Grain:** one per listed partition.
- **Key within a file:** `file_id` + `job_id`, `ord`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.
- **Shape:** partition_list (`plans/tables/shapes/`).
- **From:** `partition`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: The record's numeric id; the key. A split-off task has its own id, a collapsed record has the array's. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `partition` | `VARCHAR` | no | derived | — | — | One partition name. |

### `core.scontrol_job_node`

One row per node of a core.scontrol_job row's hostlist.

- **Grain:** one per node per kind.
- **Key within a file:** `file_id` + `job_id`, `kind`, `ord`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.
- **Shape:** node_list (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `nodes`, `req` from `required_nodes`, `exc` from `excluded_nodes`, `sched` from `scheduled_nodes`, `failed` from `failed_node`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: The record's numeric id; the key. A split-off task has its own id, a collapsed record has the array's. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: nodes, req: required_nodes, exc: excluded_nodes, sched: scheduled_nodes, failed: failed_node. Values: `alloc`, `req`, `exc`, `sched`, `failed`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | derived | — | — | One node name, expanded from the hostlist. |

### `core.scontrol_job_tres`

One row per TRES item of a core.scontrol_job row (D-008).

- **Grain:** one per TRES item per kind.
- **Key within a file:** `file_id` + `job_id`, `kind`, `ord`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `alloc` from `tres_alloc_str`, `req` from `tres_req_str`, `per_job` from `tres_per_job`, `per_node` from `tres_per_node`, `per_socket` from `tres_per_socket`, `per_task` from `tres_per_task`, `cpus_per_tres` from `cpus_per_tres`, `mem_per_tres` from `memory_per_tres`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: The record's numeric id; the key. A split-off task has its own id, a collapsed record has the array's. |
| `kind` | `VARCHAR` | no | derived | — | — | Which source field the row came from: alloc: tres_alloc_str, req: tres_req_str, per_job: tres_per_job, per_node: tres_per_node, per_socket: tres_per_socket, per_task: tres_per_task, cpus_per_tres: cpus_per_tres, mem_per_tres: memory_per_tres. Values: `alloc`, `req`, `per_job`, `per_node`, `per_socket`, `per_task`, `cpus_per_tres`, `mem_per_tres`. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.scontrol_job_dependency`

One row per item of a core.scontrol_job row's dependency expression.

- **Grain:** one per dependency item.
- **Key within a file:** `file_id` + `job_id`, `ord`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.
- **Shape:** dependency (`plans/tables/shapes/`).
- **From:** `dependency`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: The record's numeric id; the key. A split-off task has its own id, a collapsed record has the array's. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `dep_type` | `VARCHAR` | no | derived | — | — | after, afterany, afterok, afternotok, aftercorr, singleton, ... |
| `target_job_ref` | `VARCHAR` | yes | derived | — | not applicable | The target's printed identity. NULL for singleton. |
| `target_job_id` | `BIGINT` | yes | derived | — | not applicable | The target's numeric job id. |
| `target_array_task_id` | `BIGINT` | yes | derived | — | not set | The target's task index, when one is given. |
| `target_all_tasks` | `BOOLEAN` | no | derived | — | — | True for N_*: every task of the array. |
| `delay_s` | `BIGINT` | yes | derived | seconds | not set | The +minutes delay of after, in seconds. |
| `dep_state` | `VARCHAR` | yes | derived | — | not set | unfulfilled, fulfilled or failed. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed. |

### `core.scontrol_job_priority_by_partition`

One row per partition a pending job could run in, with the priority the controller computed for it. A job that lists several partitions has one priority per partition here, which is what the scheduler compares (design §14.1).

- **Grain:** one per (job, partition) priority.
- **Key within a file:** `file_id` + `job_id`, `partition`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: the job record's id. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `partition` | `VARCHAR` | no | `priority_by_partition[].partition` | — | — | The partition; the key with job_id. |
| `priority` | `BIGINT` | yes | `priority_by_partition[].priority` | — | not in this file | The integer priority in that partition. |

### `core.scontrol_job_allocation`

One row per node a running job holds, with the CPUs and memory allocated and used on that node. The per-socket and per-core detail below it stays in raw.json_item (design §14.2).

- **Grain:** one per allocated node.
- **Key within a file:** `file_id` + `job_id`, `node_name`.
- **Source:** `scontrol-job`.
- **Parent:** `core.scontrol_job`.
- **Raw-only fields:** `job_resources.nodes.allocation[].sockets` (not meaningful), `job_resources.nodes.allocation[].sockets[].index` (not meaningful), `job_resources.nodes.allocation[].sockets[].cores` (not meaningful), `job_resources.nodes.allocation[].sockets[].cores[].index` (not meaningful), `job_resources.nodes.allocation[].sockets[].cores[].status` (not meaningful).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `job_id` | `BIGINT` | no | derived | — | — | The parent's key: the job record's id. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `node_name` | `VARCHAR` | no | `job_resources.nodes.allocation[].name` | — | — | The node; the key with job_id. |
| `node_index` | `BIGINT` | yes | `job_resources.nodes.allocation[].index` | — | not in this file | Slurm's index for the node. Within the allocation or the cluster's node table is TO VERIFY (design §14.2 item 12). |
| `cpu_count` | `BIGINT` | yes | `job_resources.nodes.allocation[].cpus.count` | count | not in this file | The CPUs allocated on the node. |
| `cpu_used_count` | `BIGINT` | yes | `job_resources.nodes.allocation[].cpus.used` | count | not in this file | The CPUs in use by the job's steps on the node. |
| `memory_allocated_bytes` | `BIGINT` | yes | `job_resources.nodes.allocation[].memory.allocated` | bytes | not in this file | The memory allocated on the node. |
| `memory_used_bytes` | `BIGINT` | yes | `job_resources.nodes.allocation[].memory.used` | bytes | not in this file | The memory in use on the node. |

### `core.sacctmgr_assoc`

One row per association of this cluster's accounting tree: an account under its parent, or a user under an account, optionally for one partition, with its shares, priority, default QOS and scalar limits (D-009).

- **Grain:** one per association.
- **Key within a file:** `file_id` + `assoc_id`.
- **Source:** `sacctmgr-assoc`.
- **Raw-only fields:** `cluster` (provenance), `accounting` (not meaningful).

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `assoc_id` | `BIGINT` | no | `id` | — | — | The association id; the key. |
| `account` | `VARCHAR` | yes | `account` | — | not in this file | The account. |
| `user_name` | `VARCHAR` | yes | `user` | — | not applicable | The user of a user association. NULL on an account association. |
| `partition` | `VARCHAR` | yes | `partition` | — | not set | The partition of a partition-specific association. |
| `parent_account` | `VARCHAR` | yes | `parent_account` | — | not applicable | The parent of an account association below the root. NULL on the root and on user associations, whose parent is their account. |
| `lineage` | `VARCHAR` | yes | `lineage` | — | not in this file | The path from the root as Slurm prints it, kept whole. |
| `is_default` | `BOOLEAN` | yes | `is_default` | — | not in this file | The user's default association. |
| `shares_raw` | `BIGINT` | yes | `shares_raw` | count | not in this file | The configured shares; as sshare_share.shares_raw. |
| `priority` | `BIGINT` | yes | `priority` | — | not set or unlimited | The association's priority for PriorityWeightAssoc. Slurm prints infinite when none is set. |
| `priority_unlimited` | `BOOLEAN` | yes | derived | — | — | True when priority is infinite: none set. Paired with `priority`. |
| `default_qos` | `VARCHAR` | yes | `default.qos` | — | not set | The default QOS. The allowed list is the QOS child. |
| `comment` | `VARCHAR` | yes | `comment` | — | not set | Free text. May hold a newline. |
| `flags` | `VARCHAR[]` | yes | `flags` | — | not in this file | Slurm's association flag words. An empty list is []. |
| `grp_jobs` | `BIGINT` | yes | `max.jobs.active` | count | not set or unlimited | GrpJobs: running jobs in the subtree. |
| `grp_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.active is infinite: no limit. Paired with `grp_jobs`. |
| `grp_jobs_accrue` | `BIGINT` | yes | `max.jobs.accruing` | count | not set or unlimited | GrpJobsAccrue: jobs accruing age. |
| `grp_jobs_accrue_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.accruing is infinite: no limit. Paired with `grp_jobs_accrue`. |
| `grp_submit_jobs` | `BIGINT` | yes | `max.jobs.total` | count | not set or unlimited | GrpSubmitJobs per upstream C12: submitted jobs in the subtree. The example's counts look like a per-user limit (design §12). |
| `grp_submit_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.total is infinite: no limit. Paired with `grp_submit_jobs`. |
| `grp_wall_s` | `BIGINT` | yes | `max.per.account.wall_clock` | seconds | not set or unlimited | GrpWall: the wall-clock budget of the subtree. The JSON is minutes. |
| `grp_wall_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.per.account.wall_clock is infinite: no limit. Paired with `grp_wall_s`. |
| `max_jobs` | `BIGINT` | yes | `max.jobs.per.count` | count | not set or unlimited | MaxJobs: running jobs per user. |
| `max_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.per.count is infinite: no limit. Paired with `max_jobs`. |
| `max_jobs_accrue` | `BIGINT` | yes | `max.jobs.per.accruing` | count | not set or unlimited | MaxJobsAccrue: jobs accruing age per user. |
| `max_jobs_accrue_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.per.accruing is infinite: no limit. Paired with `max_jobs_accrue`. |
| `max_submit_jobs` | `BIGINT` | yes | `max.jobs.per.submitted` | count | not set or unlimited | MaxSubmitJobs: submitted jobs per user. |
| `max_submit_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.per.submitted is infinite: no limit. Paired with `max_submit_jobs`. |
| `max_wall_s` | `BIGINT` | yes | `max.jobs.per.wall_clock` | seconds | not set or unlimited | MaxWall: the longest time limit of one job. The JSON is minutes. |
| `max_wall_unlimited` | `BOOLEAN` | yes | derived | — | — | True when max.jobs.per.wall_clock is infinite: no limit. Paired with `max_wall_s`. |
| `min_priority_threshold` | `BIGINT` | yes | `min.priority_threshold` | count | not set or unlimited | MinPrioThreshold. Slurm prints infinite when none is set. |
| `min_priority_threshold_unlimited` | `BOOLEAN` | yes | derived | — | — | True when min.priority_threshold is infinite: no limit. Paired with `min_priority_threshold`. |

### `core.sacctmgr_assoc_qos`

One row per name in a core.sacctmgr_assoc row's list.

- **Grain:** one per name.
- **Key within a file:** `file_id` + `assoc_id`, `ord`.
- **Source:** `sacctmgr-assoc`.
- **Parent:** `core.sacctmgr_assoc`.
- **Shape:** name_list (`plans/tables/shapes/`).
- **From:** `qos`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `assoc_id` | `BIGINT` | no | derived | — | — | The parent's key: The association id; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `qos` | `VARCHAR` | no | derived | — | — | The name, without its negation mark. |
| `negated` | `BOOLEAN` | no | derived | — | — | Always false: this source has no negation. |

### `core.sacctmgr_assoc_tres_limit`

One row per TRES item of a core.sacctmgr_assoc row (D-008).

- **Grain:** one per TRES item.
- **Key within a file:** `file_id` + `assoc_id`, `limit_name`, `ord`.
- **Source:** `sacctmgr-assoc`.
- **Parent:** `core.sacctmgr_assoc`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `GrpTRES` from `max.tres.total`, `GrpTRESMins` from `max.tres.group.minutes`, `GrpTRESRunMins` from `max.tres.group.active`, `MaxTRESPerJob` from `max.tres.per.job`, `MaxTRESPerNode` from `max.tres.per.node`, `MaxTRESMinsPerJob` from `max.tres.minutes.per.job`, `MaxTRESRunMins` from `max.tres.minutes.total`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `assoc_id` | `BIGINT` | no | derived | — | — | The parent's key: The association id; the key. |
| `limit_name` | `VARCHAR` | no | derived | — | — | Slurm's name for the limit, from the path map. |
| `json_path` | `VARCHAR` | no | derived | — | — | The JSON list the item came from. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

### `core.sacctmgr_qos`

One row per QOS known to slurmdbd, with its priority, usage factor, flags, preemption settings and scalar limits as typed columns (D-009).

- **Grain:** one per QOS.
- **Key within a file:** `file_id` + `qos_id`.
- **Source:** `sacctmgr-qos`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `qos_id` | `BIGINT` | no | `id` | — | — | The QOS id; the key. |
| `qos` | `VARCHAR` | yes | `name` | — | not in this file | The QOS name: unique in a file, and the join key from the job tables. No word is a sentinel here; a QOS may be named unlimited. |
| `description` | `VARCHAR` | yes | `description` | — | not set | Free text. |
| `flags` | `VARCHAR[]` | yes | `flags` | — | not in this file | Slurm's upper-case QOS flag words: PARTITION_TIME_LIMIT, DENY_LIMIT, ... An empty list is []. |
| `priority` | `BIGINT` | yes | `priority` | — | not set or unlimited | The QOS priority. sprio's qos_normalized is this divided by the largest priority in the file. |
| `priority_unlimited` | `BOOLEAN` | yes | derived | — | — | True when priority is infinite. Paired with `priority`. |
| `usage_factor` | `DOUBLE` | yes | `usage_factor` | factor | not set or unlimited | UsageFactor: how much usage a job charges; 1.0 by default. |
| `usage_factor_unlimited` | `BOOLEAN` | yes | derived | — | — | True when usage_factor is infinite. Paired with `usage_factor`. |
| `usage_threshold` | `DOUBLE` | yes | `usage_threshold` | fraction | not set or unlimited | UsageThreshold: the fair-share level below which jobs stop being scheduled. Slurm prints infinite when none is set. |
| `usage_threshold_unlimited` | `BOOLEAN` | yes | derived | — | — | True when usage_threshold is infinite. Paired with `usage_threshold`. |
| `limit_factor` | `DOUBLE` | yes | `limits.factor` | factor | not set or unlimited | LimitFactor: scales the association limits of jobs in this QOS. Slurm prints infinite when none is set. |
| `limit_factor_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.factor is infinite. Paired with `limit_factor`. |
| `grace_time_s` | `BIGINT` | yes | `limits.grace_time` | seconds | not in this file | GraceTime: the preemption grace time. The JSON number is seconds (design §12). |
| `preempt_mode` | `VARCHAR[]` | yes | `preempt.mode` | — | not in this file | Slurm's preemption mode words: DISABLED, REQUEUE, SUSPEND, ... |
| `preempt_exempt_time_s` | `BIGINT` | yes | `preempt.exempt_time` | seconds | not set or unlimited | PreemptExemptTime: how long a job runs before it may be preempted. The JSON number is seconds (design §12). |
| `preempt_exempt_time_unlimited` | `BOOLEAN` | yes | derived | — | — | True when preempt.exempt_time is infinite. Paired with `preempt_exempt_time_s`. |
| `grp_jobs` | `BIGINT` | yes | `limits.max.active_jobs.count` | count | not set or unlimited | GrpJobs: running jobs in the QOS. |
| `grp_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.active_jobs.count is infinite. Paired with `grp_jobs`. |
| `grp_jobs_accrue` | `BIGINT` | yes | `limits.max.active_jobs.accruing` | count | not set or unlimited | GrpJobsAccrue: jobs accruing age. |
| `grp_jobs_accrue_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.active_jobs.accruing is infinite. Paired with `grp_jobs_accrue`. |
| `grp_submit_jobs` | `BIGINT` | yes | `limits.max.jobs.count` | count | not set or unlimited | GrpSubmitJobs: submitted jobs in the QOS. |
| `grp_submit_jobs_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.jobs.count is infinite. Paired with `grp_submit_jobs`. |
| `grp_wall_s` | `BIGINT` | yes | `limits.max.wall_clock.per.qos` | seconds | not set or unlimited | GrpWall: the wall-clock budget of the QOS. The JSON is minutes. |
| `grp_wall_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.wall_clock.per.qos is infinite. Paired with `grp_wall_s`. |
| `max_jobs_per_user` | `BIGINT` | yes | `limits.max.jobs.active_jobs.per.user` | count | not set or unlimited | MaxJobsPerUser: running jobs per user. |
| `max_jobs_per_user_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.jobs.active_jobs.per.user is infinite. Paired with `max_jobs_per_user`. |
| `max_jobs_per_account` | `BIGINT` | yes | `limits.max.jobs.active_jobs.per.account` | count | not set or unlimited | MaxJobsPerAccount: running jobs per account. |
| `max_jobs_per_account_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.jobs.active_jobs.per.account is infinite. Paired with `max_jobs_per_account`. |
| `max_submit_jobs_per_user` | `BIGINT` | yes | `limits.max.jobs.per.user` | count | not set or unlimited | MaxSubmitJobsPerUser: submitted jobs per user. |
| `max_submit_jobs_per_user_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.jobs.per.user is infinite. Paired with `max_submit_jobs_per_user`. |
| `max_submit_jobs_per_account` | `BIGINT` | yes | `limits.max.jobs.per.account` | count | not set or unlimited | MaxSubmitJobsPerAccount: submitted jobs per account. |
| `max_submit_jobs_per_account_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.jobs.per.account is infinite. Paired with `max_submit_jobs_per_account`. |
| `max_jobs_accrue_per_user` | `BIGINT` | yes | `limits.max.accruing.per.user` | count | not set or unlimited | MaxJobsAccruePerUser: jobs accruing age per user. |
| `max_jobs_accrue_per_user_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.accruing.per.user is infinite. Paired with `max_jobs_accrue_per_user`. |
| `max_jobs_accrue_per_account` | `BIGINT` | yes | `limits.max.accruing.per.account` | count | not set or unlimited | MaxJobsAccruePerAccount: jobs accruing age per account. |
| `max_jobs_accrue_per_account_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.accruing.per.account is infinite. Paired with `max_jobs_accrue_per_account`. |
| `max_wall_s` | `BIGINT` | yes | `limits.max.wall_clock.per.job` | seconds | not set or unlimited | MaxWall: the longest time limit of one job. The JSON is minutes. |
| `max_wall_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.max.wall_clock.per.job is infinite. Paired with `max_wall_s`. |
| `min_priority_threshold` | `BIGINT` | yes | `limits.min.priority_threshold` | — | not set or unlimited | MinPrioThreshold. Slurm prints infinite when none is set. |
| `min_priority_threshold_unlimited` | `BOOLEAN` | yes | derived | — | — | True when limits.min.priority_threshold is infinite. Paired with `min_priority_threshold`. |

### `core.sacctmgr_qos_preempt`

One row per name in a core.sacctmgr_qos row's list.

- **Grain:** one per name.
- **Key within a file:** `file_id` + `qos_id`, `ord`.
- **Source:** `sacctmgr-qos`.
- **Parent:** `core.sacctmgr_qos`.
- **Shape:** name_list (`plans/tables/shapes/`).
- **From:** `preempt.list`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `qos_id` | `BIGINT` | no | derived | — | — | The parent's key: The QOS id; the key. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `qos` | `VARCHAR` | no | derived | — | — | The name, without its negation mark. |
| `negated` | `BOOLEAN` | no | derived | — | — | Always false: this source has no negation. |

### `core.sacctmgr_qos_tres_limit`

One row per TRES item of a core.sacctmgr_qos row (D-008).

- **Grain:** one per TRES item.
- **Key within a file:** `file_id` + `qos_id`, `limit_name`, `ord`.
- **Source:** `sacctmgr-qos`.
- **Parent:** `core.sacctmgr_qos`.
- **Shape:** tres (`plans/tables/shapes/`).
- **Kinds:** `GrpTRES` from `limits.max.tres.total`, `GrpTRESMins` from `limits.max.tres.minutes.total`, `GrpTRESRunMins` from `limits.max.tres.minutes.per.qos`, `MaxTRESPerJob` from `limits.max.tres.per.job`, `MaxTRESPerNode` from `limits.max.tres.per.node`, `MaxTRESPerUser` from `limits.max.tres.per.user`, `MaxTRESPerAccount` from `limits.max.tres.per.account`, `MaxTRESMinsPerJob` from `limits.max.tres.minutes.per.job`, `MaxTRESRunMinsPerUser` from `limits.max.tres.minutes.per.user`, `MaxTRESRunMinsPerAccount` from `limits.max.tres.minutes.per.account`, `MinTRESPerJob` from `limits.min.tres.per.job`.

| Column | Type | Null? | Source | Unit | NULL means | Description |
|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | The snapshot file (meta.source_file). |
| `captured_at` | `TIMESTAMP` | no | provenance | UTC | — | The file's capture time, copied from meta.source_file. |
| `cluster` | `VARCHAR` | yes | provenance | — | not set | The file's cluster, copied from meta.source_file. |
| `item_no` | `BIGINT` | no | position | — | — | 1-based item number in the collection. It traces back to raw. |
| `qos_id` | `BIGINT` | no | derived | — | — | The parent's key: The QOS id; the key. |
| `limit_name` | `VARCHAR` | no | derived | — | — | Slurm's name for the limit, from the path map. |
| `json_path` | `VARCHAR` | no | derived | — | — | The JSON list the item came from. |
| `ord` | `BIGINT` | no | position | — | — | 0-based position in the printed list. |
| `tres_type` | `VARCHAR` | no | derived | — | — | cpu, mem, node, billing, energy, gres, ... in lower case. |
| `tres_name` | `VARCHAR` | yes | derived | — | not set | The part after the slash: gpu, gpu:a100, disk. |
| `tres_id` | `BIGINT` | yes | derived | — | not applicable | Slurm's TRES id. JSON items only. |
| `value` | `DOUBLE` | yes | derived | row | not set | The amount, converted to unit. |
| `unit` | `VARCHAR` | no | derived | — | — | count, bytes, seconds, joules, tres_minutes, weight or unknown. Values: `count`, `bytes`, `seconds`, `joules`, `tres_minutes`, `weight`, `unknown`. |
| `printed` | `VARCHAR` | no | derived | — | — | The item as printed, or type[/name]=count for a JSON item. |

## Appendix C. The `meta` and `raw` tables

Every fixed `meta` and `raw` table, with its columns and their meanings, read from the comments
the store carries (`duckdb_tables().comment`, `duckdb_columns().comment`). The `raw.<source>`
records tables are not fixed: each has `file_id`, `record_no`, and one `VARCHAR` column per field
of the command's header row (section 9).

### `raw.json_doc`

A json body's top-level object with the collection removed: meta, errors, warnings and the scalars.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `collection` | `VARCHAR` | no | The top-level key that held the items and was removed from document: jobs, associations or qos. |
| `document` | `JSON` | no | The top-level JSON object without the collection: meta, errors, warnings and any other key, as Slurm wrote them. |

### `raw.json_item`

Every item of a json body's collection, whole (D-005).

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `item_no` | `BIGINT` | no | The 1-based position in the collection list. |
| `collection` | `VARCHAR` | no | The collection's name, as raw.json_doc.collection; repeated so that a query on items needs no join. |
| `item` | `JSON` | no | The item, whole, every path and every {set, infinite, number} wrapper as Slurm wrote it. |

### `raw.text_kv`

The Key=Value pairs of a text body by the text parse rule; object_kind is config and section is set for the config source.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `line_no` | `BIGINT` | no | The raw.text_line the pair was read from. |
| `ord` | `BIGINT` | no | The pair's 0-based position on its line. |
| `object_no` | `BIGINT` | no | The 1-based object number in the body. Always 1 for a config file. |
| `object_kind` | `VARCHAR` | no | The object's start key: NodeName, PartitionName or ReservationName; config for a config file. |
| `object_name` | `VARCHAR` | yes | The start key's value: the node, partition or reservation name. NULL for config. |
| `section` | `VARCHAR` | yes | For config only: main for the settings before any heading, else the heading line without its trailing colon. NULL for the other text sources. |
| `key` | `VARCHAR` | no | The key as printed: AllocNode:Sid, CPUs/Task, PriorityWeightAge. |
| `value` | `VARCHAR` | no | The value as printed, with trailing spaces stripped. Empty when the key had nothing after its =. |

### `raw.text_line`

Every line of a text body exactly, without its newline; the lossless form of the scontrol text sources.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `line_no` | `BIGINT` | no | The 1-based line number in the body. |
| `line` | `VARCHAR` | no | The line without its newline, otherwise untouched: trailing spaces kept, empty for a blank line. |

### `raw.unsplittable_record`

A stretch of a records body that could not be split into whole records, kept exactly; it takes record numbers record_no to record_no_last.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `record_no` | `BIGINT` | no | The first record number the stretch takes in the file's sequence. |
| `record_no_last` | `BIGINT` | no | The last record number the stretch takes. Equal to record_no for one cut-short record. |
| `text` | `VARCHAR` | no | The stretch exactly as the body holds it, separators and terminators included. |

### `meta.bundle`

One row per bundle read: a named group of snapshot files from one directory, archive or file; status ingesting, ok or partial.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `bundle_id` | `BIGINT` | no | The bundle's id; the key. |
| `name` | `VARCHAR` | no | The bundle's name: the directory's or archive's base name without .tgz or .tar.gz, or the one file's name without .txt.gz, unless --bundle-name gave another. |
| `origin` | `VARCHAR` | no | The directory, archive or file path as given on the command line. |
| `first_captured_at` | `TIMESTAMP` | yes | The earliest captured_at of the bundle's files, UTC. NULL while no file is linked. |
| `last_captured_at` | `TIMESTAMP` | yes | The latest captured_at of the bundle's files, UTC. NULL while no file is linked. |
| `status` | `VARCHAR` | no | ingesting while a run reads the bundle; then ok, or partial when one of its files is failed. Recomputed at the end of every run that touches the bundle. |

### `meta.bundle_file`

The link between a bundle and a file; a file first written by one bundle is only linked by later ones.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `bundle_id` | `BIGINT` | no | The bundle. |
| `file_id` | `BIGINT` | no | The file. A file read again in a later run is linked once per bundle, not written again. |
| `run_id` | `BIGINT` | no | The run that made the link. |

### `meta.column_catalog`

One row per core column, generated from the Column declarations: source field, unit, what NULL means, description, the migration that added it.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `table_name` | `VARCHAR` | no | The core table, schema-qualified: core.squeue_job. |
| `column_name` | `VARCHAR` | no | The column. |
| `column_no` | `BIGINT` | no | The column's 1-based position in the table. The provenance columns come first. |
| `data_type` | `VARCHAR` | no | The column's type, as duckdb_columns() names it: BIGINT, DOUBLE, BOOLEAN, TIMESTAMP, VARCHAR or VARCHAR[]. |
| `is_nullable` | `BOOLEAN` | no | Whether the column may be NULL. Only provenance, position, key and shape columns are NOT NULL. |
| `source_kind` | `VARCHAR` | no | Where the value comes from: field (a records header name), text_key, json_path, provenance (copied from the file), position, or derived (computed from other columns or a list item). |
| `source_field` | `VARCHAR` | yes | The header field, text key or JSON path the column reads, exactly as Slurm prints it. NULL for a provenance, position or derived column. |
| `unit` | `VARCHAR` | yes | What the number counts: seconds, bytes, count, UTC for a time, watts, joules, fraction, factor, or row when each row carries its own unit column. NULL for names and words. |
| `null_means` | `VARCHAR` | yes | What NULL means in this column: one or more fixed phrases joined with or, such as not set, unlimited, not applicable, unknown, no estimate, not in this file, placeholder, any, blanked. |
| `description` | `VARCHAR` | no | What the column holds, in one or two sentences. |
| `is_multiline` | `BOOLEAN` | no | Whether the value may hold a raw newline, so a client must not assume one line. |
| `is_optional` | `BOOLEAN` | no | Whether Slurm prints the source field only when it applies, so its absence is not a missing_field issue. |
| `paired_with` | `VARCHAR` | yes | For an _unlimited or _printed column, the column or child table it belongs to. NULL otherwise. |
| `enum_values` | `VARCHAR[]` | yes | The fixed set of values the column takes, for kind, direction, stat, limit_name and the like. NULL when the values are open. |
| `migration` | `VARCHAR` | no | The migration that added the column, and so its schema version. |

### `meta.header_line`

Every header line of a file, exactly and in order; key is NULL for the continuation lines of # command:.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `line_no` | `BIGINT` | no | The 1-based line number in the decompressed file. The header starts at line 1. |
| `key` | `VARCHAR` | yes | The key of a # key: value line. NULL for a continuation line of # command:. |
| `value` | `VARCHAR` | no | The text after # key: . Empty for # command: and for an empty # cluster:. For a continuation line, the shell text without the # and the three spaces before it. |
| `text` | `VARCHAR` | no | The line exactly as written, without its newline. |

### `meta.ingest_run`

One row per run of the tool that opened the store for writing: when, which code, with what arguments, how it ended (running, ok, errors, aborted).

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `run_id` | `BIGINT` | no | The run's id; the key. Every file, issue and bundle link records the run that wrote it. |
| `started_at` | `TIMESTAMP` | no | When the store was opened for writing, UTC. |
| `finished_at` | `TIMESTAMP` | yes | When the run ended, UTC. NULL while it runs, and left NULL when the process died. |
| `tool_version` | `VARCHAR` | no | The version of the slurmsnap-ingest package that ran. |
| `subcommand` | `VARCHAR` | no | The command that ran: ingest, check or rebuild. |
| `arguments` | `VARCHAR` | no | The command-line arguments after the subcommand, shell-quoted and joined by one space, so that the line can be pasted. |
| `outcome` | `VARCHAR` | no | running while the run is on; then ok, errors (a failed or unsupported file, or an error-severity issue) or aborted (an exception stopped the run). A row left at running means the process died. |

### `meta.parse_issue`

Everything odd the tool met, one row each, with the code of slurmsnap_ingest.issues; file_id is NULL for ignored_file and tmp_file.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `issue_id` | `BIGINT` | no | The issue's id; the key. |
| `run_id` | `BIGINT` | no | The run that raised the issue. |
| `bundle_id` | `BIGINT` | yes | The bundle being read. NULL when none was, as in a rebuild. |
| `file_id` | `BIGINT` | yes | The file concerned. NULL for ignored_file and tmp_file, whose file name is in detail. |
| `position` | `BIGINT` | yes | The line number for a bundle or header issue; otherwise the record, object or item number, as in raw. NULL for a whole-file issue. |
| `field` | `VARCHAR` | yes | The field name, text key or JSON path concerned, when one is. |
| `severity` | `VARCHAR` | no | info, warning or error. An error makes the file partial. |
| `code` | `VARCHAR` | no | The issue code, one of the fixed set the tool documents. |
| `detail` | `VARCHAR` | no | What was seen, with the evidence: a count, a name, the shape of the offending value. It may quote input. |
| `action` | `VARCHAR` | no | What the tool did about it: set NULL, kept whole in raw, re-split, no core rows, and so on. |

### `meta.schema_version`

One row per migration applied to this store; the greatest (major, minor) is the store's schema version.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `major` | `BIGINT` | no | The major schema version after this migration. A different major means a different contract. |
| `minor` | `BIGINT` | no | The minor schema version after this migration. A minor change adds tables or columns. |
| `migration` | `VARCHAR` | no | The migration file's base name without .sql, for example 0001_meta_and_raw. |
| `applied_at` | `TIMESTAMP` | no | When the migration was applied to this store, UTC. |
| `note` | `VARCHAR` | yes | One line on what the migration did. NULL when the migration says nothing. |

### `meta.source_field`

The fields (records header row), text keys or JSON leaf paths each file had, with their positions; title is sprio's # names: title.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file. |
| `field_kind` | `VARCHAR` | no | field for a name in a records file's header row, text_key for a key of a text object or config setting, json_path for a leaf path of a JSON item. |
| `name` | `VARCHAR` | no | The field name, key or path exactly as Slurm printed it, for example cpus-per-task, %A, AllocNode:Sid or limits.max.tres.per.user[]. |
| `position` | `BIGINT` | no | 1-based: the field's place in the header row, or the order of first appearance in the body for keys and paths. |
| `title` | `VARCHAR` | yes | For sprio, the title of the format specifier from the # names: line, for example AGE for %A. NULL for every other source. |

### `meta.source_file`

One row per snapshot file read, identified by the SHA-256 of its compressed bytes; the join target of every core and raw row's file_id.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `file_id` | `BIGINT` | no | The file's id; the key. Every core and raw row carries it. |
| `run_id` | `BIGINT` | no | The run that wrote the row. |
| `file_name` | `VARCHAR` | no | The file's base name, <source>-<stamp>.txt.gz. |
| `origin` | `VARCHAR` | no | Where the bytes were read: a directory path, <archive>!<member>, or a file path. |
| `source` | `VARCHAR` | no | The Slurm command the file holds, from the file name: squeue, sprio, sshare, sacct, scontrol-node, scontrol-partition, scontrol-reservation, scontrol-config, scontrol-job, sacctmgr-assoc or sacctmgr-qos. |
| `stamp` | `VARCHAR` | no | The time stamp in the file name, YYYYMMDDTHHMMSSZ. captured_at is authoritative; a difference is a stamp_mismatch issue. |
| `captured_at` | `TIMESTAMP` | yes | When the command ran, UTC, from the file's # captured: line. Every core row copies it. NULL only on a failed file whose header could not be read. |
| `host` | `VARCHAR` | yes | The host the snapshot script ran on, from # host:. |
| `cluster` | `VARCHAR` | yes | The cluster after the fallback rule (implementation-plan.md §8.5); the printed # cluster: line is in header_line. |
| `slurm_version` | `VARCHAR` | yes | The Slurm version as printed in # slurm:, for example slurm 26.05.4. |
| `command` | `VARCHAR` | yes | The command line that produced the body, verbatim, continuation lines joined by newlines. Never parsed or run. |
| `format` | `VARCHAR` | yes | The body format from # format:: records, text or json. Another word makes the file unsupported. |
| `data_parser` | `VARCHAR` | yes | For a JSON file, the document's meta.plugin.data_parser, for example data_parser/v0.0.45. The JSON layout changes between versions. NULL otherwise. |
| `exit_status` | `BIGINT` | yes | The Slurm command's exit status from # exit:. Non-zero gives a nonzero_exit issue and the views skip the file. NULL when the header had no # exit: line. |
| `warning` | `VARCHAR` | yes | The # warning: line's text when the snapshot script printed one, else NULL. The file is still used; the reader decides what to trust. |
| `sha256` | `VARCHAR` | no | The SHA-256 of the compressed file, 64 lower-case hex characters; the file's identity. The same bytes are never ingested twice. |
| `compressed_bytes` | `BIGINT` | no | The file's size as stored, in bytes. |
| `decompressed_bytes` | `BIGINT` | no | The size of header and body together, in bytes. |
| `item_count` | `BIGINT` | yes | Records, objects (1 for config) or items the body reader produced; NULL when no body was read. |
| `ingest_status` | `VARCHAR` | no | ok, partial (error issues), unsupported (unknown # format:) or failed (rolled back, ingest_failed). The header columns are NULL only on a failed file whose header could not be read. |

### `meta.table_catalog`

One row per core table or view: grain, key, parent, source, shape, and the migration that created it.

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `table_name` | `VARCHAR` | no | The core table or view, schema-qualified: core.squeue_job, core.latest_squeue_job. |
| `is_view` | `BOOLEAN` | no | True for a view: latest_<table> or a dedup view. A view has the columns of its base table. |
| `source` | `VARCHAR` | yes | The source whose files fill the table: squeue, scontrol-node, and so on. For a view, its base table's source. |
| `grain` | `VARCHAR` | no | What one row is, in a few words. |
| `key_columns` | `VARCHAR[]` | no | The columns that are unique within one file, in order. With file_id they form the primary key. For a view, the columns unique in the view. |
| `position_column` | `VARCHAR` | yes | The column that places a row in its file's body: record_no, object_no or item_no. It traces back to raw. NULL for a view. |
| `parent_table` | `VARCHAR` | yes | For a child table, its parent; for a view, its base table. NULL for a parent table. |
| `shape` | `VARCHAR` | yes | For a child table built from a shared shape: tres, node_list, name_list, partition_list or dependency. NULL for a table whose columns are its own. |
| `description` | `VARCHAR` | no | What the table holds, in one or two sentences. |
| `migration` | `VARCHAR` | no | The migration that created the table or view. |
