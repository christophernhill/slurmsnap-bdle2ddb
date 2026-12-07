# views: `core.latest_<table>`, `core.sacct_job_dedup`, `core.sacct_step_dedup`

**Layer:** core (D-014) · **Added in schema version:** 1.0

The store has three kinds of view, all in schema `core`, next to the tables they read (D-014).
They are mechanical conveniences and never analysis (AGENTS.md §5.6): each one selects rows of
exactly one `core` table, adds no column, computes no value, and joins no other `core` table.
Downstream can always get the same rows from the table itself; the views save it the one
sub-query everybody writes.

**One rule, two uses.** Both kinds pick "the newest usable file", with the same two definitions
(`../implementation-plan.md` §9):

- **usable:** a `meta.source_file` row with `ingest_status IN ('ok', 'partial')` and
  `exit_status = 0`. A file whose transaction failed, or whose command exited non-zero
  (`nonzero_exit`), is skipped, and the view falls back to the newest file before it. A file
  with a `# warning:` line (`header_warning`) is usable; downstream reads the warning on
  `meta.source_file` if it cares (§12);
- **newest:** by `captured_at` descending, then `file_id` descending. `captured_at` is the file's
  `# captured:` time (AGENTS.md §4.2); the `file_id` tie-break makes the choice deterministic
  when two files carry the same stamp.

`latest_<table>` applies the rule once per cluster and takes every row of the file it picks.
The dedup views apply it once per job (or step) and take that one row. The two are different
questions: "what did the newest snapshot say" against "what is the newest thing said about each
job".

**Generated, not hand-written (D-017; owned by the code since M4, 2026-11-20).** The DDL comes
from `store/views.py`, which declares one `latest_` view per `Table` declaration and the two
dedup views, and writes them into the migration that creates their tables (migration 0007 for
the 45 views of schema version 1.6). The declarations are what fill `meta.table_catalog`, so
generating from them is the same as generating from the catalog (`../implementation-plan.md`
§9). The SQL in this file is illustrative, written for a reader, and is not the home of the DDL.
`meta.table_catalog` has one row per view as well (`../implementation-plan.md` §12.5), and
[`docs/schema.md`](../../docs/schema.md) lists every view.

**Cluster.** The `cluster` of a `core` row is the file's cluster after the fallback chain of
`../implementation-plan.md` §8.5, and every row of one file has the same value. The sketches
partition by the row's own `cluster`; a file whose cluster is NULL (`missing_cluster`) forms its
own group, so its rows are not lost and not mixed with any cluster's.

---

## core.latest_<table>

**Layer:** core · **Added in schema version:** 1.0

### 1. Purpose

For each `core` table, the rows from each cluster's newest usable file of that table's source.
`core.latest_squeue_job` is "the queue as of the last good snapshot", `core.latest_scontrol_node`
"the nodes as of the last good snapshot", and so on. Downstream uses them wherever it wants the
current picture without choosing a file.

### 2. Sources

Every `core` table in README §15, parents and children alike, each with its own view named
`core.latest_` + the table's name without its schema: `latest_squeue_job`,
`latest_squeue_job_tres`, `latest_scontrol_config`, … The source of a child table is its
parent's, so a parent's view and its children's views pick the same file.

A view reads its table and `meta.source_file` (for `source`, `ingest_status`, `exit_status`),
nothing else.

### 3. Grain and keys

- **One row per:** row of the table that belongs to the chosen file of its cluster.
- **Key:** the table's own key (README §15) plus `cluster`. Within one cluster the rows come from
  one file, so the within-file key is unique there; across clusters, `cluster` separates them.
- **Not a view of the latest bundle.** The files of one bundle are captured seconds apart
  (AGENTS.md §3.1), and an output directory holds files at different cadences
  (`../../../scripts/snapshot-plans/README.md`, "Cadence"), so each source's latest file is
  chosen on its own. Two `latest_` views of different sources can show files minutes apart; their
  `file_id` and `captured_at` say which.

### 4. Relationships

- The same joins as the table's (its file, §4), with one convenience: joining
  `latest_<parent>` to `latest_<parent>_<child>` on the parent's key and `cluster` is exact,
  because both views picked the same file. Add `file_id` to the join anyway when the query
  must be unambiguous; it is in both.
- Joining two `latest_` views of **different** sources (`latest_squeue_job` to
  `latest_sacct_job`) is downstream's join across files, and it decides whether the time gap
  between the two files matters. The view does not.
- **What the view does not do:** no join across files or sources, no filling of gaps (a cluster
  with no usable file has no rows), no interpretation of states, reasons or windows, and no
  change to any value.

### 5. Columns

The table's columns, all of them, unchanged and in the table's order; `file_id`, `captured_at`
and `cluster` included (README §6). The view adds nothing. Its catalog is the table's.

The rule, as SQL, for one table:

```sql
-- Illustrative. The real DDL is generated from meta.table_catalog for every core table
-- (../implementation-plan.md §9); the table name and the source are the only things that vary.
CREATE VIEW core.latest_squeue_job AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial')
          AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job AS t
JOIN chosen USING (file_id);
```

The `cluster` in the window is `meta.source_file`'s, which is the post-fallback value the `core`
rows carry (`meta.md`). For a child table the `WHERE source = …` names the parent's source.

### 6. Paired columns

The table's.

### 7. Raw-only fields

None.

### 8. Issues

A view raises none. Two issue codes decide what it shows (`../implementation-plan.md` §11):
`nonzero_exit` makes a file unusable (the file is still ingested; only the views skip it), and a
`failed` transaction has no rows to show. `malformed_record` makes a file `partial`, which is
still usable: the records that could be split are shown, and `raw.unsplittable_record` holds the
rest (`raw.md`).

### 9. Example

A store with three squeue files of cluster `demo` and one of cluster `other`:

| `file_id` | `cluster` | `captured_at` | `ingest_status` | `exit_status` | shown by `latest_squeue_job` |
|---|---|---|---|---|---|
| 1 | `demo` | 2027-01-15 08:00:00 | `ok` | 0 | no: older than 2 |
| 2 | `demo` | 2027-01-15 08:05:00 | `ok` | 0 | **yes** |
| 3 | `demo` | 2027-01-15 08:10:00 | `ok` | 1 | no: `exit_status` ≠ 0 |
| 4 | `other` | 2027-01-15 08:00:00 | `partial` | 0 | **yes** |

The view holds every `core.squeue_job` row of files 2 and 4, and every `latest_squeue_job_tres`
row comes from the same two files. This case is in `tests/store/`, built with `make_bundle`
(`../implementation-plan.md` §12.2), not in `tests/reference_data/`, because it needs several
files; README §14.3's one-file block form doesn't fit it, and this file says so as its one
refinement of the template.

### 10. Invariants

- The table's key plus `cluster` is unique in the view.
- The view's row count ≤ the table's; for each cluster, it equals the row count of exactly one
  file, or zero when the cluster has no usable file.
- Every row of the view is a row of the table, unchanged (`SELECT * EXCEPT` nothing).
- `latest_<parent>` and `latest_<parent>_<child>` have the same set of `file_id`s.
- A file with `exit_status` ≠ 0 or `ingest_status` = `failed` contributes no row to any view.
- On the example bundle, each view's row count equals its table's, since every source has one
  file, all usable (`../evidence/field-profiles.md`, "Bundle": every `# exit:` is 0).

### 11. Checked on

Slurm 26.05.4 *(example)*; DuckDB window functions, which M1 pins the version of.

### 12. TO VERIFY

- **`header_warning`.** Whether a file with a `# warning:` line should count as usable. Today it
  does; the first warning seen on a real bundle decides whether that was right.
- **View naming for long table names.** `latest_scontrol_job_priority_by_partition` is 46
  characters; DuckDB has no identifier limit that bites, but confirm the generated names against
  `slurmsnap_common.store`'s exported constants.

### 13. Changes

- **1.0:** first version: one view per `core` table of README §15. A new `core` table adds a
  view, a minor change (AGENTS.md §3.2).

### 14. Children

None. (A child table has its own `latest_` view, §2.)

---

## core.sacct_job_dedup

**Layer:** core · **Added in schema version:** 1.0

### 1. Purpose

One row per job across the overlapping windows of successive sacct files: for each
(`cluster`, `job_ref`, `submit_at`), the `core.sacct_job` row from the newest usable file that
holds it. sacct
runs with a time window (`# window:`), and the windows of successive files overlap
(AGENTS.md §4.3), so a job appears in several files as it runs and finishes; upstream expects
whatever reads the files to take the newest row per job (AGENTS.md §5.6). This view does that
and nothing more. Downstream uses it for anything "per job" over time.

### 2. Sources

`core.sacct_job` (`core.sacct_job.md`) and `meta.source_file`, for usability. Nothing else: not
`core.sacct_step`, not squeue, not the children.

### 3. Grain and keys

- **One row per:** (`cluster`, `job_ref`, `submit_at`).
- **Key:** (`cluster`, `job_ref`, `submit_at`) (D-025). `job_ref` is the printed `JobID` without
  a step: `N` or `N_k` (README §5; D-006), the key that stays the same when an array task is
  split off, which `JobIDRaw` does not.
- **`submit_at` in the key** (D-025) was chosen as a guard against job-id wrap in a store that
  kept every bundle. A store holds one bundle now (D-028), where the wrap cannot arise and a
  (`cluster`, `job_ref`) pair has one `submit_at`; the key stands as confirmed, and is harmless.

### 4. Relationships

- **To the job's children** (`sacct_job_partition`, `sacct_job_node`, `sacct_job_tres`): on
  (`file_id`, `job_ref`), taking `file_id` from the dedup row. That picks the children of the
  same file, so the join is exact. There are no `_dedup` views of the children; the row's
  `file_id` is what makes them unnecessary.
- **To `core.sacct_step_dedup`:** on (`cluster`, `job_ref`, `submit_at`). The step rows may
  come from a different file than the job row (§12), so add `file_id` to the join only if that
  is wanted.
- **To squeue and scontrol-job:** README §5's cross-source joins, on `cluster` and `job_ref`
  (or `array_job_id` to `scontrol_job.job_id` for a collapsed array record). Those are
  downstream's joins across sources; the view takes no part in them.
- **What the view does not do:** it does not merge a job's rows (the newest row is taken whole,
  the older ones are not consulted), does not compute anything from `start_at`, `end_at` or
  `state`, does not decide whether a job is finished, and does not reach into `raw`.

### 5. Columns

The columns of `core.sacct_job`, unchanged. The view adds nothing; `file_id` and `captured_at`
say which file each row came from.

The rule, as SQL:

```sql
-- Illustrative; the DDL is generated (../implementation-plan.md §9). The partition key is
-- the view's key, D-025.
CREATE VIEW core.sacct_job_dedup AS
WITH ranked AS (
    SELECT j.*,
           row_number() OVER (PARTITION BY j.cluster, j.job_ref, j.submit_at
                              ORDER BY j.captured_at DESC, j.file_id DESC) AS newest
    FROM core.sacct_job AS j
    JOIN meta.source_file AS f USING (file_id)
    WHERE f.ingest_status IN ('ok', 'partial')
      AND f.exit_status = 0
)
SELECT * EXCLUDE (newest)
FROM ranked
WHERE newest = 1;
```

"Newest usable file" here means the newest usable file **that holds the job**: a job that has
left the window stays in the view with its last row, which is the point. That differs from
`latest_sacct_job`, which shows only the jobs in the one newest file.

### 6. Paired columns

The table's.

### 7. Raw-only fields

None.

### 8. Issues

None raised. The same usability rule as `latest_<table>` §8 applies to the files it reads.

### 9. Example

Three usable sacct files of cluster `demo`, two jobs:

| `file_id` | `captured_at` | rows for `1001` | rows for `1002` |
|---|---|---|---|
| 1 | 2027-01-15 08:00:00 | `RUNNING` | — (not yet submitted) |
| 2 | 2027-01-15 08:05:00 | `COMPLETED` | `PENDING` |
| 3 | 2027-01-15 08:10:00 | — (left the window) | `RUNNING` |

`sacct_job_dedup` has two rows: job `1001` from file 2 (`COMPLETED`) and job `1002` from file 3
(`RUNNING`). `latest_sacct_job` would show only job `1002`. The case lives in `tests/store/`, as
in `latest_<table>` §9.

### 10. Invariants

- (`cluster`, `job_ref`, `submit_at`) is unique in the view.
- Row count ≤ `core.sacct_job`'s, and = the number of distinct (`cluster`, `job_ref`,
  `submit_at`) among usable files.
- Every row is a `core.sacct_job` row, unchanged.
- For every row, no usable file newer than its `file_id` (by `captured_at`, then `file_id`)
  holds the same (`cluster`, `job_ref`, `submit_at`).
- (`cluster`, `job_ref`) is unique too until a job id wraps *(example: (`JobID`, `Submit`) and
  `JobID` are both unique in the one file)*; a repeat of (`cluster`, `job_ref`) in the view is
  either a wrap or a requeue (§12).
- On the example bundle, which has one sacct file, the view equals `core.sacct_job`:
  one row per job or array-task row, their count being `core.sacct_job.md` §10's.

### 11. Checked on

Slurm 26.05.4 *(example)*; overlapping windows as `../../../scripts/snapshot-plans/README.md`,
"Cadence", describes them. No multi-file sacct capture has been measured yet (§12).

### 12. TO VERIFY

- **Job and step rows from different files.** sacct lists a job's steps with the job, so the
  newest file holding a job should hold its steps too, and `sacct_step_dedup` rows should then
  carry the same `file_id` as their job's dedup row. Check on the first multi-file capture; if
  it doesn't hold, say so in §4 rather than change the rule.
- **A job that reappears** after a requeue, with the same `JobID`: if `Submit` changes with it,
  the view shows the job twice, once per submission; if it doesn't, the newest row wins. Which
  happens is D-025's open question, settled by the requeue test in `core.sacct_job.md` §12,
  which needs the user's approval first.
- **Measured behaviour over many files:** the view's cost on a store with months of sacct files
  (a window over the whole table). If it is slow, the fix is a materialized form maintained by
  the writer, which would be a new decision, not a change to this rule.

### 13. Changes

- **1.0:** first version. Key (`cluster`, `job_ref`, `submit_at`) (D-025).

### 14. Children

None.

---

## core.sacct_step_dedup

**Layer:** core · **Added in schema version:** 1.0

### 1. Purpose

The step twin of `core.sacct_job_dedup`: for each (`cluster`, `job_ref`, `step_name`,
`submit_at`), the `core.sacct_step` row from the newest usable file that holds it. Downstream
uses it for anything "per step" over time, which is where sacct's usage numbers live
(`core.sacct_step.md`).

### 2. Sources

`core.sacct_step` (`core.sacct_step.md`) and `meta.source_file`. Nothing else.

### 3. Grain and keys

- **One row per:** (`cluster`, `job_ref`, `step_name`, `submit_at`).
- **Key:** (`cluster`, `job_ref`, `step_name`, `submit_at`) (D-025): the printed `JobID` of a
  step row, split at its `.` (D-006, D-013), plus the wrap guard. `step_name` is the text after
  the `.` (`batch`, `extern`, `0`, …); `step_id` is set only for numbered steps and is not part
  of the key.
- **Wrap guard:** `submit_at`, as `core.sacct_job_dedup` §3. A step row carries its job's
  `Submit`, so the guard is the same value on both views.

### 4. Relationships

- **To the step's children** (`sacct_step_node`, `sacct_step_tres`, `sacct_step_tres_usage`):
  on (`file_id`, `job_ref`, `step_name`), with `file_id` from the dedup row. No `_dedup` views of
  the children, for the reason in `core.sacct_job_dedup` §4.
- **To `core.sacct_job_dedup`:** on (`cluster`, `job_ref`, `submit_at`), n:1.
- **What the view does not do:** as `core.sacct_job_dedup` §4; in particular it does not sum
  steps into a job, does not compute efficiency, and does not pair a step with its job's row.

### 5. Columns

The columns of `core.sacct_step`, unchanged.

The rule, as SQL:

```sql
-- Illustrative; the DDL is generated (../implementation-plan.md §9).
CREATE VIEW core.sacct_step_dedup AS
WITH ranked AS (
    SELECT s.*,
           row_number() OVER (PARTITION BY s.cluster, s.job_ref, s.step_name, s.submit_at
                              ORDER BY s.captured_at DESC, s.file_id DESC) AS newest
    FROM core.sacct_step AS s
    JOIN meta.source_file AS f USING (file_id)
    WHERE f.ingest_status IN ('ok', 'partial')
      AND f.exit_status = 0
)
SELECT * EXCLUDE (newest)
FROM ranked
WHERE newest = 1;
```

### 6. Paired columns

The table's.

### 7. Raw-only fields

None.

### 8. Issues

None raised; usability as `latest_<table>` §8.

### 9. Example

With the files of `core.sacct_job_dedup` §9, job `1001`'s steps `batch` and `0` appear in files
1 and 2; the view takes both from file 2. Job `1002` has no step row until it runs, so its
`extern` step comes from file 3. Three rows. The case lives in `tests/store/`.

### 10. Invariants

- (`cluster`, `job_ref`, `step_name`, `submit_at`) is unique in the view.
- Row count ≤ `core.sacct_step`'s, and = the number of distinct keys among usable files.
- Every row is a `core.sacct_step` row, unchanged.
- Every row's (`cluster`, `job_ref`, `submit_at`) exists in `core.sacct_job_dedup` (a step
  without its job row would mean the two tables were split from one file inconsistently, which
  `core.sacct_step.md` §10 checks).
- On the example bundle, the view equals `core.sacct_step`.

### 11. Checked on

Slurm 26.05.4 *(example)*.

### 12. TO VERIFY

- The requeue and same-file questions, both in `core.sacct_job_dedup` §12.
- Whether a step's `step_name` can change between files (it is printed from the step id and
  should not); the first multi-file capture confirms.

### 13. Changes

- **1.0:** first version. Key (`cluster`, `job_ref`, `step_name`, `submit_at`) (D-025).

### 14. Children

None.
