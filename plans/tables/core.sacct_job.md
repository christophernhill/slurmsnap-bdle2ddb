# core.sacct_job

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per job or array-task row that sacct reported for the file's time window: the
accounting record of a job, with its identity, who ran it, where, when, how it ended and what
it asked for and was given. The step rows of the same file go to `core.sacct_step`. Downstream
uses this table for recent history (jobs that left squeue before the next snapshot), array
progress, and as the job side of the per-step usage in `core.sacct_step`, and joins it to
squeue, scontrol-job and sprio by job identity.

## 2. Sources

- **Source:** `sacct`, records format. One body record per row **whose `JobID` has no `.`**
  (plan §7.4). A record with a `.` is a step and goes to `core.sacct_step`; the split is made
  by `job_ref()` in `sources/sacct.py`.
- **Fields:** sacct is run with `--array`, `--noconvert`, `--allusers`, `--local` and no
  `--allocations`, so pending array tasks are expanded and step rows are kept
  (`../../../scripts/snapshot-plans/C11-sacct-array-tasks.md` §3). This table maps the fields
  that have a value on job rows (§5, §7); the step-only fields are in `core.sacct_step.md`.
  Together the two files account for all 123 fields of the header row *(example)*, §7.
- **Header:** `# window:` gives the time window of the query. It is kept on `meta.source_file`
  (plan §7.4), not copied here. The windows of successive files overlap; §4 and §12 cover
  deduplication.
- **Body traps:** this is the file that `record_resplit`, `malformed_record` and
  `suspect_record` were designed for (AGENTS.md §4.3, §9; plan §6.3). `WorkDir` is the last
  field, so a newline in it can't be caught by counting separators; `Account`, the first
  field, is where it shows.
- **Upstream:** `../../../scripts/snapshot-plans/C11-sacct-array-tasks.md`, and AGENTS.md §4.3
  (the sacct bullets) and §9.
- **Child tables filled from the same record:**
  - `core.sacct_job_partition` (Partition; D-012);
  - `core.sacct_job_node` (NodeList, FailedNode);
  - `core.sacct_job_tres` (AllocTRES, ReqTRES).

## 3. Grain and keys

- **One row per:** body record whose `JobID` has no step suffix: a job, or one array task
  (pending tasks are expanded to `N_k` by `--array`).
- **Key within a file:** `job_ref`, from `JobID` (D-006). *(example: `JobID` has 40,317
  distinct values in 40,317 records, steps included, so it is unique among the job rows too.)*
- **Not a key:** `job_id` (from `JobIDRaw`) *(example: 36,518 distinct values; 115 values
  repeat, because all the pending tasks of one array that haven't been split off share the
  array's id)*. Nor `database_index` *(example: 11,621 distinct values; a job's steps and its
  unsplit tasks share one)*.
- **Key across the store:** (`file_id`, `job_ref`).
- **Key across overlapping windows** (the dedup view, `views.md`): (`cluster`, `job_ref`,
  `submit_at`), D-025, settled in §12. *(example: (`JobID`, `Submit`) is unique, 40,317 of
  40,317.)*

## 4. Relationships

- **Children:** `sacct_job_partition`, `sacct_job_node` and `sacct_job_tres`, on (`file_id`,
  `job_ref`).
- **Steps:** `core.sacct_step` rows of the same file, on (`file_id`, `job_ref`); 1:n. A step
  row carries no user, group, QOS or partition: those are read from this table.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `squeue_job` | `cluster`, `job_ref` | 1:1 for a job in both. Both expand pending tasks to `N_k`. A held job that was never eligible is in squeue but not in sacct (C11 §5) |
  | `scontrol_job` | `cluster`, `job_id` | n:1 for pending tasks that haven't been split off: they share the array's id, which is the collapsed record's `job_id`. For a pending task, README §5 and D-020 say: join `array_job_id` to `scontrol_job.job_id`; it reaches the same record |
  | `sprio_priority` | `cluster`, `job_id` | 1:n, one sprio row per partition; only eligible pending jobs are in sprio |
  | `sacctmgr_assoc` | `cluster`, `assoc_id` | n:1 |
  | `sacctmgr_qos` | `cluster`, `qos_id` | n:1; sacct prints the QOS id (`QOSRAW`), so this join is numeric |
  | `scontrol_reservation` | `cluster`, `reservation` | n:1 |

  Join on (`file_id`) pairs of the same bundle, or on `captured_at` windows (AGENTS.md §3.1).
- **Views:** `core.latest_sacct_job` and `core.sacct_job_dedup` (`views.md`, plan §9). The
  dedup key is D-025, settled in §12.

## 5. Columns

**Owned by the code since milestone M3a (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sacct.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-14 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions. Where the declarations depart from the Stage-2 column table, the module's
docstrings say why.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `time_limit_unlimited` (`BOOLEAN`) | `time_limit_s` |
| `partition_printed` | `partition`, and `sacct_job_partition` |
| `nodes_printed`, `failed_nodes_printed` | `sacct_job_node`, by `kind` |
| `tres_alloc_printed`, `tres_req_printed` | `sacct_job_tres`, by `kind` |

`licenses_printed` has no parsed partner yet (its TO VERIFY is in `core.squeue_job.md` §12).

## 7. Raw-only fields

The sacct family's raw-only fields are listed here, once; `core.sacct_step.md` §7 points here.

**The rule for the `…Raw`/`…RAW` twins.** Where a value is printed both as a duration and as
a bare integer, the column takes the duration (`duration_s` is lossless on `[D-]H:MM:SS`) and
the integer is raw-only, as plan §7.4 says. The column takes the integer instead where the
formatted twin can be scaled (`ConsumedEnergy`, which `--noconvert` happens to leave equal) or
disagrees with it (`PlannedCPU`, 385 rows).

| Field | Reason | Evidence *(example)* |
|---|---|---|
| `Cluster` | provenance: repeats the file's `# cluster:` | one token in every row; equality checked by `provenance_mismatch` |
| `NCPUS` | duplicate of `AllocCPUS` by sacct's own definition ("equivalent to AllocCPUS") | both integers in every row; equality measured in the consistency pass, and re-checked by `duplicate_mismatch` |
| `CPUTimeRAW` | duplicate of `CPUTime`, in seconds | equal to the parsed duration in 40,317 of 40,317 |
| `ElapsedRaw` | duplicate of `Elapsed`, in seconds | equal in 40,317 of 40,317 |
| `TimelimitRaw` | duplicate of `Timelimit`, in minutes | equal × 60 in 15,431 of 15,431 numeric pairs; the 16 word values are the same word in both |
| `ConsumedEnergy` | duplicate of `ConsumedEnergyRaw`, scaled when not `--noconvert` | equal as strings in 40,317 of 40,317 |
| `PlannedCPU` | duplicate of `PlannedCPURAW`, as a duration | equal to the raw seconds in 15,035 of 15,420 job rows; 385 differ (TO VERIFY §12) |

**Fields mapped only in `core.sacct_step.md`** (empty on every job row; 47 fields): `NTasks`,
`Layout`, `ReqCPUFreq`, `ReqCPUFreqMin`, `ReqCPUFreqMax`, `ReqCPUFreqGov`, the 7 `Ave*` fields
(`AveCPU`, `AveCPUFreq`, `AveDiskRead`, `AveDiskWrite`, `AvePages`, `AveRSS`, `AveVMSize`), the
18 `Max*`/`Min*` fields (`MaxDiskRead`, `MaxDiskWrite`, `MaxPages`, `MaxRSS`, `MaxVMSize` and
`MinCPU`, each with its `…Node` and `…Task`), and the 16 `TRESUsage*` fields. *(example:
`NTasks` is set in 24,897 rows and empty in 15,420; `User`, `UID`, `GID`, `Group`, `QOS` and
`Priority` are the reverse. So the file has 15,420 job rows and 24,897 step rows, and the
`Ave*`/`Max*`/`Min*`/`TRESUsage*` fields are set in at most 13,978 rows. Whether any of those
is a job row is TO VERIFY §12.)*

**Coverage.** Of the 123 fields: 31 are mapped in both tables (the columns above whose
field also has a value on step rows: `Account`, `AllocCPUS`, `AllocNodes`, `AllocTRES`,
`AssocID`, `ConsumedEnergyRaw`, `Container`, `CPUTime`, `DBIndex`, `Elapsed`, `Eligible`,
`End`, `ExitCode`, `JobID`, `JobIDRaw`, `JobName`, `NNodes`, `NodeList`, `OriginalSLUID`,
`ReqCPUS`, `ReqNodes`, `SLUID`, `Start`, `State`, `Submit`, `SubmitLine`, `Suspended`,
`SystemCPU`, `Timelimit`, `TotalCPU`, `UserCPU`); 38 only here (the rest of §5); 47 only in
`core.sacct_step.md`; 7 raw-only. 31 + 38 + 47 + 7 = 123. `ReqTRES` and `FailedNode` are job
attributes and are mapped only here: *(example: `ReqTRES` is set in 15,420 rows, every job row,
and empty in all 24,897 step rows; `FailedNode` is empty in every row)*. `Timelimit` and
`SubmitLine` are set on some step rows *(example: 15,447 and 22,612 rows, more than the 15,420
job rows)*.

## 8. Issues

| Code | When |
|---|---|
| `record_resplit`, `malformed_record`, `suspect_record` | raised by the records reader (plan §6.3), on this source more than any other (AGENTS.md §9) |
| `unmapped_field` | the header row has a field that neither this table, `core.sacct_step`, nor §7 knows (a newer sacct) |
| `missing_field` | a field above is missing from the header row; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its parser: an unknown word in `Timelimit` or `Planned`, a hostlist with an unbalanced bracket. The column is NULL; `raw.sacct` keeps the value |
| `duplicate_mismatch` | a §7 twin differs from its column's field in a row: `NCPUS`, `CPUTimeRAW`, `ElapsedRaw`, `TimelimitRaw`, `ConsumedEnergy`, `PlannedCPU` |
| `provenance_mismatch` | `Cluster` ≠ the file's cluster |
| `unknown_tres_type` | a TRES type in `AllocTRES` or `ReqTRES` that the unit rule doesn't cover |
| `key_conflict` | `job_ref` repeats among the job rows of one file. The later row goes to raw only |

## 9. Example

Three synthetic records: a plain job that ran and was cancelled by another user, a pending
array task in two partitions that hasn't been split off (so its `JobIDRaw` is the array's id),
and the first job's batch step, which goes to `core.sacct_step` and not here.

```json
{
  "input": {
    "source": "sacct",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [
      {"JobID": "1001", "JobIDRaw": "1001", "JobName": "run_a", "User": "alice", "UID": "1001",
       "Group": "staff", "GID": "100", "Account": "acct_a", "AssocID": "11", "QOS": "normal",
       "QOSRAW": "1", "QOSREQ": "normal", "Partition": "cpu", "State": "CANCELLED by 1002",
       "Reason": "None", "Flags": "SchedMain", "Priority": "1500", "Submit": "1799990000",
       "Eligible": "1799990000", "Start": "1800000060", "End": "1800003660",
       "Elapsed": "01:00:00", "ElapsedRaw": "3600", "Timelimit": "01:00:00",
       "TimelimitRaw": "60", "Suspended": "00:00:00", "Planned": "00:00:10",
       "PlannedCPU": "00:00:20", "PlannedCPURAW": "20", "CPUTime": "02:00:00",
       "CPUTimeRAW": "7200", "TotalCPU": "59:30.123", "UserCPU": "50:00.100",
       "SystemCPU": "09:30.023", "ExitCode": "0:15", "DerivedExitCode": "0:0",
       "AllocCPUS": "2", "NCPUS": "2", "ReqCPUS": "2", "AllocNodes": "1", "NNodes": "1",
       "ReqNodes": "1", "NodeList": "n001", "ReqMem": "4096M",
       "AllocTRES": "cpu=2,mem=4G,node=1,billing=2", "ReqTRES": "cpu=2,mem=4G,node=1,billing=2",
       "ConsumedEnergy": "0", "ConsumedEnergyRaw": "0", "Exclusive": "NO",
       "OverSubscribe": "NO", "Restarts": "0", "WCKeyID": "0", "DBIndex": "501",
       "SLUID": "sluid-1001", "OriginalSLUID": "sluid-1001", "WorkDir": "/home/alice",
       "SubmitLine": "sbatch run_a.sh", "Cluster": "demo"},
      {"JobID": "1002_3", "JobIDRaw": "1002", "JobName": "run_b", "User": "bob", "UID": "1002",
       "Group": "staff", "GID": "100", "Account": "acct_b", "AssocID": "12", "QOS": "normal",
       "QOSRAW": "1", "Partition": "cpu,gpu", "State": "PENDING", "Reason": "Priority",
       "Priority": "900", "Submit": "1799990000", "Eligible": "1799990000", "Start": "Unknown",
       "End": "Unknown", "Elapsed": "00:00:00", "ElapsedRaw": "0", "Timelimit": "2-00:00:00",
       "TimelimitRaw": "2880", "Suspended": "00:00:00", "Planned": "00:00:00",
       "PlannedCPU": "00:00:00", "PlannedCPURAW": "0", "CPUTime": "00:00:00",
       "CPUTimeRAW": "0", "TotalCPU": "00:00:00", "UserCPU": "00:00:00",
       "SystemCPU": "00:00:00", "ExitCode": "0:0", "DerivedExitCode": "0:0",
       "AllocCPUS": "0", "NCPUS": "0", "ReqCPUS": "1", "AllocNodes": "0", "NNodes": "1",
       "ReqNodes": "1", "NodeList": "None assigned", "ReqMem": "500M", "AllocTRES": "",
       "ReqTRES": "cpu=1,mem=500M,node=1,billing=1", "Exclusive": "NO", "OverSubscribe": "NO",
       "Restarts": "0", "WCKeyID": "0", "DBIndex": "502", "SLUID": "sluid-1002",
       "OriginalSLUID": "sluid-1002", "WorkDir": "/home/bob", "Cluster": "demo"},
      {"JobID": "1001.batch", "JobIDRaw": "1001.batch", "JobName": "batch",
       "Account": "acct_a", "AssocID": "11", "State": "CANCELLED", "NTasks": "1",
       "Submit": "1800000060", "Eligible": "1800000060", "Start": "1800000060",
       "End": "1800003660", "Elapsed": "01:00:00", "ElapsedRaw": "3600",
       "AllocCPUS": "2", "NCPUS": "2", "NNodes": "1", "NodeList": "n001", "DBIndex": "501",
       "SLUID": "sluid-1001", "OriginalSLUID": "sluid-1001", "Cluster": "demo"}
    ]
  },
  "expect": {
    "core.sacct_job": [
      {"record_no": 1, "cluster": "demo", "job_ref": "1001", "job_id": 1001,
       "array_job_id": null, "array_task_id": null, "user_name": "alice", "qos": "normal",
       "qos_id": 1, "qos_requested": "normal", "partition": "cpu", "partition_printed": "cpu",
       "nodes_printed": "n001", "state": "CANCELLED", "cancelled_by_uid": 1002,
       "reason": null, "flags": ["SchedMain"], "submit_at": "2027-01-15T05:13:20Z",
       "start_at": "2027-01-15T08:01:00Z", "end_at": "2027-01-15T09:01:00Z",
       "elapsed_s": 3600, "time_limit_s": 3600, "time_limit_unlimited": false,
       "planned_s": 10, "planned_cpu_s": 20, "cpu_time_s": 7200, "total_cpu_s": 3570.123,
       "user_cpu_s": 3000.1, "system_cpu_s": 570.023, "exit_code": 0, "exit_signal": 15,
       "alloc_cpu_count": 2, "min_memory_bytes": 4294967296, "consumed_energy_joules": 0,
       "tres_alloc_printed": "cpu=2,mem=4G,node=1,billing=2", "database_index": 501},
      {"record_no": 2, "job_ref": "1002_3", "job_id": 1002, "array_job_id": 1002,
       "array_task_id": 3, "user_name": "bob", "partition": null,
       "partition_printed": "cpu,gpu", "nodes_printed": null, "state": "PENDING",
       "cancelled_by_uid": null, "reason": "Priority", "flags": null, "start_at": null,
       "end_at": null, "time_limit_s": 172800, "alloc_cpu_count": 0, "alloc_node_count": 0,
       "node_count": 1, "min_memory_bytes": 524288000, "tres_alloc_printed": null,
       "consumed_energy_joules": null}
    ],
    "core.sacct_job_partition": [
      {"job_ref": "1001", "ord": 0, "partition": "cpu"},
      {"job_ref": "1002_3", "ord": 0, "partition": "cpu"},
      {"job_ref": "1002_3", "ord": 1, "partition": "gpu"}
    ],
    "core.sacct_job_node": [
      {"job_ref": "1001", "kind": "alloc", "ord": 0, "node_name": "n001"}
    ],
    "core.sacct_job_tres": [
      {"job_ref": "1001", "kind": "alloc", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 4294967296, "unit": "bytes", "printed": "mem=4G"},
      {"job_ref": "1002_3", "kind": "req", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 1, "unit": "count", "printed": "cpu=1"}
    ]
  }
}
```

Record 3 produces a `core.sacct_step` row and no `core.sacct_job` row; `core.sacct_step.md` §9
shows the step side. The other TRES rows are left out to keep the block short. The runnable
cases, including every child row, are in `tests/reference_data/sacct/` (D-018); this block is
for the reader.

## 10. Invariants

- `job_ref` is unique per file among the job rows, and no `job_ref` here has a `.`.
- `job_ref` = `job_id` as text when `array_task_id` and `het_job_id` are NULL *(example:
  `JobID` = `JobIDRaw` in every plain-job row)*.
- `job_ref` = `array_job_id || '_' || array_task_id` for array rows.
- `array_job_id` is NULL exactly when `array_task_id` is NULL.
- `partition` is NULL exactly when `partition_printed` contains a comma; then
  `sacct_job_partition` has at least two rows for the job *(example: 643 rows)*.
- `nodes_printed` is NULL exactly when `tres_alloc_printed` is NULL *(example: 6,535 and
  6,535)*.
- `cpu_time_s` = `elapsed_s × alloc_cpu_count` *(measured in the consistency pass)*.
- `raw` checks, each a `duplicate_mismatch` or `provenance_mismatch` when it fails:
  - `Cluster` = `cluster`;
  - `NCPUS` = `AllocCPUS`;
  - `CPUTimeRAW` = `cpu_time_s`; `ElapsedRaw` = `elapsed_s`; `TimelimitRaw × 60` =
    `time_limit_s` where both are numbers;
  - `ConsumedEnergy` = `ConsumedEnergyRaw`;
  - `PlannedCPU` parsed = `planned_cpu_s` *(example: fails in 385 rows; §12)*.
- Every field that §7 lists as mapped only in `core.sacct_step.md` is empty in every job row
  *(measured in the consistency pass; §12)*.
- `assoc_id` is found in the same bundle's `sacctmgr_assoc`, and `qos_id` in its
  `sacctmgr_qos` *(measured in the consistency pass)*.
- The dedup view has one row per (`cluster`, `job_ref`, `submit_at`) (D-025, §12).
- **Counts on the example** (the whole file has 40,317 records; the split is inferred from
  `NTasks` and `User`, §7, and confirmed in the consistency pass):
  - rows: 15,420;
  - `state`, over all 40,317 records, steps included: `RUNNING` 15,769, `COMPLETED` 12,995,
    `PENDING` 5,851, `CANCELLED` 4,254 (3,749 of them with `cancelled_by_uid`), `FAILED`
    1,097, `TIMEOUT` 258, `OUT_OF_MEMORY` 85, `PREEMPTED` 7, `REQUEUED` 1; the per-table
    split is measured in the consistency pass;
  - `partition` NULL: 643;
  - `start_at` NULL: 5,851 unknown + 684 not set, over all records;
  - `reservation` set: 60;
  - `qos_requested` set: 4,469.

## 11. Checked on

Slurm 26.05.4, the sacct field list of the example *(123 fields)*; upstream verified the same
123 on 26.05.5 (C11 §3). sacct has no data_parser.

## 12. TO VERIFY

- **Job-id wrap and the dedup key (plan §15; D-006; decided as D-025; moot since D-028, a store
  holds one bundle, where no wrap can arise; the key stands as confirmed).**
  - **Settled:** `core.sacct_job_dedup` keeps one row per (`cluster`, `job_ref`,
    `submit_at`), taken from the newest usable file; `core.sacct_step_dedup` adds `step_name`
    (D-025). `submit_at` is the wrap guard: it is printed on every row *(example: 40,317 epoch
    values of 40,317)*, it is fixed at submission, and it does not change when a task is split
    off or a job starts. Two jobs that share a wrapped id are at least `MaxJobId` submissions
    apart and never share a submit second. `views.md`, plan §9 and README §15 carry the key.
  - **Not chosen:** `database_index`, because a job's unsplit tasks share one and the value
    changes when a task is split off (a new slurmdbd record), so one task would appear twice;
    `sluid`, because the evidence doesn't show whether unsplit tasks share one. Measure the
    distinct `SLUID` count among job rows on the example; if it is one per record and stable
    across a split, it is the simpler guard and a later decision can switch to it.
  - **Still open (D-025, "Open"):** that `Submit` survives a requeue. If it doesn't, the dedup
    view shows a requeued job once per run. A Docker test (requeue a job, capture before and
    after) settles it and needs the user's approval.
- **The 16 `Timelimit` words.** The evidence shows a mixed-case word that is neither a number
  nor a sentinel, in 16 rows, the same in `TimelimitRaw`. Slurm prints `Partition_Limit` for
  a job without a limit of its own; confirm it on the example (count `Timelimit` values among
  job rows that match no duration), then settle whether the word belongs in the `DURATION`
  profile for every column or stays this column's departure.
- **`PlannedCPU` ≠ `PlannedCPURAW` in 385 rows.** Both print the same quantity. Compare the
  385 pairs on the example: if the duration form is capped or wrapped for large values, the
  integer is right and the rule in §7 stands; if the integer is wrong, swap them and change
  §7.
- **`ReqMem`:** per node or per CPU? sacct prints one number since 21.08. Compare it with the
  same job's `scontrol_job.memory_per_node` / `memory_per_cpu` on the example, as
  `core.squeue_job.md` §12 does for `MinMemory`.
- **Job-only and step-only fields.** §7 classes 38 fields as job-only and 47 as step-only
  from the evidence's empty counts and Slurm's definitions. Confirm on the example that every
  job-only field is empty in every row whose `JobID` has a `.`, and the reverse. In particular,
  `TRESUsageInAve` and `TRESUsageInTot` are set in 13,978 rows where the `Max`/`Min` forms are
  set in at most 10,048: if any of the extra rows is a job row, `sacct_step_tres_usage` gets a
  job-side twin (a second call of the same function, `core.sacct_step.md` §14.1).
- **`Exclusive`:** the 38 rows with an upper-case word other than `NO` *(example)*. List the
  distinct words on the example and record them in the catalog description.
- **`missing_field` for the 16 `TRESUsage*` fields** is raised once per file by the module, not
  once per record, because no column maps them and the framework cannot see them. *(settled in
  M3a)*
- **`paired_list_mismatch`** keeps a `max`/`min` value row whose `…Node` or `…Task` partner is
  missing, with the partner NULL, and raises the issue. An item in a `…Node`/`…Task` list with no
  value item is skipped. *(settled in M3a)*
- **The column set was rebuilt once.** The coordinator removed this file's §5 before the module
  was written, then recovered the Stage-2 table from the worker's transcript and reconciled the
  module to it. Differences the module keeps on purpose are listed in its docstrings. *(M3a)*


**Seen on the Docker test cluster, Slurm 26.05.5, 2026-11-19** (the user approved the runs):

- **`Submit` does not survive a requeue.** A running batch job (`sbatch --requeue`) had `Submit`
  1795139861. After `scontrol requeue`, sacct showed one row for the job with `Submit`
  1795139886, the time of the requeue, `Eligible` later still, `Start` `Unknown` and state
  `PENDING`. So within one bundle, a job requeued between two sacct windows appears twice in
  the dedup views keyed on (`cluster`, `job_ref`, `submit_at`) (D-025), once per run. The
  decision stands until the user weighs this; `job_ref` alone would merge two different jobs
  only after a job-id wrap, which D-028 makes moot within one bundle.
- **`Timelimit` prints `Partition_Limit`** for a job with no limit of its own, in `Timelimit`
  and `TimelimitRaw` alike. The same job prints `UNLIMITED` in squeue and `infinite: true` in
  the job JSON, because the partition's `MaxTime` is `UNLIMITED`. After the requeue above the
  job's `Timelimit` changed from `UNLIMITED` to `Partition_Limit`. The module maps the word to
  NULL (`PARTITION_LIMIT` profile).
- **`Exclusive` prints `NODE`** on a job submitted with `--exclusive`, and `NO` otherwise.
- **Heterogeneous jobs print `49+0`, `49+1`, `49+0.batch`, `49+1.0` in `JobID`,** and the plain
  ids `49`, `50`, `49.batch`, `50.0` in `JobIDRaw`. `job_ref()` reads the `+` form.
- **A pending array prints `54_[1-3]` in `JobID`** and `54` in `JobIDRaw`; `job_ref()` reads
  the bracket form (D-020).

## 13. Changes

- **1.0:** first version.

## 14. Children

All three children use a shape (`shapes/`). The `kind` → field map below is the one home of
those values until `sources/sacct.py` exists (README §9, D-023); the row counts are measured in
the Stage-2 consistency pass. The step-side children in `core.sacct_step.md` §14 use the same
`alloc` field and parser, so one expanded node list or TRES list reads the same in both; the
`req` and `failed` lists are job attributes and exist only here (§7).

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.sacct_job_partition` | partition list | `Partition` | none | at least 15,420: every job row lists one partition, 643 list several (up to 7) |
| `core.sacct_job_node` | node list | `alloc` NodeList, `failed` FailedNode (`hostlist()`) | `None assigned` in NodeList gives no rows, like a sentinel (§5) *(example: 6,535 rows)*; `failed` has no rows in the example | Stage 2 |
| `core.sacct_job_tres` | TRES | `alloc` AllocTRES, `req` ReqTRES (`tres_list(context="alloc")`) | none: `--noconvert` keeps the `M`/`G` suffixes, and a bare `mem` would be MiB by the shape's rule | Stage 2; `alloc` from 15,420 − 6,535 job rows and `req` from 15,420 |
