# core.squeue_job

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per job or array task that squeue reported, in any state. This is the queue as the
controller saw it at capture time: who submitted what, where it runs or waits, why it waits,
and what it asked for. Downstream uses it for queue views, pending-reason breakdowns and
per-user or per-account load, and joins it to sprio, scontrol-job and sacct by job identity.

## 2. Sources

- **Source:** `squeue`, records format. One body record per row.
- **Fields:** all 119 fields of the header row *(example)*. squeue runs with `--array`, so
  pending array tasks are expanded, one row each.
- **Upstream:** `../../../scripts/squeue-snapshot.sh`'s header comment, and
  `../../../scripts/AGENTS.md` §4. There is no separate squeue design doc.
- **Child tables filled from the same record:**
  - `core.squeue_job_partition` (Partition);
  - `core.squeue_job_node` (NodeList, ReqNodes, ExcNodes, SchedNodes);
  - `core.squeue_job_tres` (tres-alloc, tres-per-job, tres-per-socket, tres-per-task,
    cpus-per-tres, mem-per-tres);
  - `core.squeue_job_dependency` (Dependency).

## 3. Grain and keys

- **One row per:** body record: a job, or one array task.
- **Key within a file:** `job_ref`, from `JobArrayId`. *(example: 15,798 distinct values in
  15,798 rows.)*
- **Not a key:** `job_id` *(example: 11,048 distinct values; the 359 pending tasks of one array
  share one `JobId`)*. Nor `sluid`: one per job record, 11,048 distinct.
- **Key across the store:** (`file_id`, `job_ref`).

## 4. Relationships

- **Children:** `squeue_job_partition`, `squeue_job_node`, `squeue_job_tres` and
  `squeue_job_dependency`, on (`file_id`, `job_ref`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sacct_job` | `cluster`, `job_ref` | 1:1 for a job that is in both. sacct also expands pending tasks to `N_k` |
  | `scontrol_job` | `cluster`, `job_id` | n:1 for pending tasks that haven't been split off: many squeue rows, one collapsed record |
  | `sprio_priority` | `cluster`, `job_id` | 1:n, one sprio row per partition. Only eligible pending jobs are in sprio |
  | `sacctmgr_assoc` | `cluster`, `assoc_id` | n:1 *(example: 15,798 of 15,798 found)* |
  | `sacctmgr_qos` | `cluster`, `qos` = `sacctmgr_qos.qos` | n:1 |
  | `scontrol_reservation` | `cluster`, `reservation` | n:1 |

  Join on (`file_id`) pairs of the same bundle, or on `captured_at` windows. The files of one
  bundle are captured seconds apart (AGENTS.md §3.1).

## 5. Columns

**Owned by the code since milestone M3a (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/squeue.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-14 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions. Where the declarations depart from the Stage-2 column table, the module's
docstrings say why.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `time_limit_unlimited` (`BOOLEAN`) | `time_limit_s` |
| `time_left_unlimited` (`BOOLEAN`) | `time_left_s` |
| `partition_printed` | `partition`, and `squeue_job_partition` |
| `reason_printed` | `reason`, `reason_detail` *multiline* |
| `dependency_printed` | `is_dependency_any`, and `squeue_job_dependency` |
| `nodes_printed`, `req_nodes_printed`, `exc_nodes_printed`, `sched_nodes_printed` | `squeue_job_node`, by `kind` |
| `tres_alloc_printed`, `tres_per_job_printed`, `tres_per_socket_printed`, `tres_per_task_printed`, `cpus_per_tres_printed`, `mem_per_tres_printed` | `squeue_job_tres`, by `kind` |

## 7. Raw-only fields

| Field | Reason | Evidence *(example)* |
|---|---|---|
| `Cluster` | provenance: repeats the file's `# cluster:` | equal in 15,798 of 15,798 rows |
| `cpus-per-task` | duplicate of `CPUsPerTask`, the same concept | equal in 15,798 of 15,798 rows |
| `SCT` | derivable: `Sockets:Cores:Threads` | holds in 15,798 of 15,798 rows |
| `StateCompact` | derivable: the abbreviation of `State` | one-to-one over all 10 states seen |

All 119 fields are accounted for: 115 map to the columns above or to child tables, and these 4
are raw-only.

## 8. Issues

| Code | When |
|---|---|
| `unmapped_field` | the header row has a field that this table doesn't know (a newer squeue) |
| `missing_field` | a field above is missing from the header row; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its parser, e.g. an unknown sentinel. The column is NULL; `raw.squeue` keeps the value |
| `duplicate_mismatch` | `cpus-per-task` ≠ `CPUsPerTask` in a row |
| `derivation_mismatch` | `SCT` or `StateCompact` disagrees with the fields it derives from |
| `provenance_mismatch` | `Cluster` ≠ the file's cluster |
| `key_conflict` | `job_ref` repeats within one file. The later row goes to raw only |

## 9. Example

Two synthetic records:
- a running plain job;
- a pending array task in two partitions. It hasn't been split off yet, so its `JobId` is the
  array's master id, and it waits on a dependency.

```json
{
  "input": {
    "source": "squeue",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [
      {"JobArrayId": "1001", "JobId": "1001", "ArrayJobId": "1001", "ArrayTaskId": "N/A",
       "UserName": "alice", "UserId": "1001", "Account": "acct_a", "QOS": "normal",
       "Partition": "cpu", "NodeList": "n001", "State": "RUNNING", "StateCompact": "R",
       "Reason": "None", "ReasonList": "n001", "SubmitTime": "1799990000",
       "StartTime": "1800000060", "EndTime": "1800003660", "TimeLimit": "1:00:00",
       "TimeUsed": "5:00", "TimeLeft": "55:00", "NumCPUs": "2", "NumTasks": "1",
       "MinMemory": "4G", "tres-alloc": "cpu=2,mem=4G,node=1,billing=2",
       "tres-per-job": "N/A", "Dependency": "(null)", "exit_code": "0:0",
       "CPUsPerTask": "2", "cpus-per-task": "2", "Sockets": "*", "Cores": "*",
       "Threads": "*", "SCT": "*:*:*", "Cluster": "demo"},
      {"JobArrayId": "1002_3", "JobId": "1002", "ArrayJobId": "1002", "ArrayTaskId": "3",
       "UserName": "bob", "UserId": "1002", "Account": "acct_b", "QOS": "normal",
       "Partition": "cpu,gpu", "NodeList": "", "State": "PENDING", "StateCompact": "PD",
       "Reason": "Dependency", "ReasonList": "(Dependency)", "SubmitTime": "1799990000",
       "StartTime": "N/A", "EndTime": "N/A", "TimeLimit": "2-00:00:00", "TimeUsed": "0:00",
       "TimeLeft": "INVALID", "NumCPUs": "1", "NumTasks": "4294967294", "MinMemory": "500M",
       "tres-alloc": "cpu=1,mem=500M,node=1,billing=1", "tres-per-job": "gres/gpu:1",
       "Dependency": "afterok:1001(unfulfilled)", "exit_code": "0:0",
       "CPUsPerTask": "1", "cpus-per-task": "1", "Sockets": "*", "Cores": "*",
       "Threads": "*", "SCT": "*:*:*", "Cluster": "demo"}
    ]
  },
  "expect": {
    "core.squeue_job": [
      {"record_no": 1, "cluster": "demo", "job_ref": "1001", "job_id": 1001,
       "array_job_id": null, "array_task_id": null, "user_name": "alice",
       "partition": "cpu", "partition_printed": "cpu", "nodes_printed": "n001",
       "state": "RUNNING", "reason": null, "reason_printed": null,
       "submit_at": "2027-01-15T05:13:20Z", "start_at": "2027-01-15T08:01:00Z",
       "end_at": "2027-01-15T09:01:00Z", "time_limit_s": 3600, "time_limit_unlimited": false,
       "time_used_s": 300, "time_left_s": 3300, "cpu_count": 2, "task_count": 1,
       "min_memory_bytes": 4294967296, "dependency_printed": null, "exit_code": 0,
       "exit_signal": 0, "sockets_per_node": null, "cpus_per_task": 2},
      {"record_no": 2, "job_ref": "1002_3", "job_id": 1002, "array_job_id": 1002,
       "array_task_id": 3, "user_name": "bob", "partition": null,
       "partition_printed": "cpu,gpu", "nodes_printed": null, "state": "PENDING",
       "reason": "Dependency", "reason_detail": null, "start_at": null, "end_at": null,
       "time_limit_s": 172800, "time_left_s": null, "time_left_unlimited": false,
       "task_count": null, "min_memory_bytes": 524288000,
       "dependency_printed": "afterok:1001(unfulfilled)", "is_dependency_any": false}
    ],
    "core.squeue_job_partition": [
      {"job_ref": "1001", "ord": 0, "partition": "cpu"},
      {"job_ref": "1002_3", "ord": 0, "partition": "cpu"},
      {"job_ref": "1002_3", "ord": 1, "partition": "gpu"}
    ],
    "core.squeue_job_node": [
      {"job_ref": "1001", "kind": "alloc", "ord": 0, "node_name": "n001"}
    ],
    "core.squeue_job_tres": [
      {"job_ref": "1001", "kind": "alloc", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 2, "unit": "count", "printed": "cpu=2"},
      {"job_ref": "1001", "kind": "alloc", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 4294967296, "unit": "bytes", "printed": "mem=4G"},
      {"job_ref": "1001", "kind": "alloc", "ord": 2, "tres_type": "node", "tres_name": null, "value": 1, "unit": "count", "printed": "node=1"},
      {"job_ref": "1001", "kind": "alloc", "ord": 3, "tres_type": "billing", "tres_name": null, "value": 2, "unit": "count", "printed": "billing=2"},
      {"job_ref": "1002_3", "kind": "per_job", "ord": 0, "tres_type": "gres", "tres_name": "gpu", "value": 1, "unit": "count", "printed": "gres/gpu:1"}
    ]
  }
}
```

The `1002_3` alloc TRES rows, and the dependency row, are left out to keep the block short. The
runnable cases, including those rows, are in `tests/reference_data/squeue/` (D-018); this block
is for the reader.
`core.squeue_job_dependency.md` gives the dependency row's columns.

## 10. Invariants

- `job_ref` is unique per file.
- `job_ref` = `job_id` when `array_task_id` and `het_job_id` are NULL.
- `job_ref` = `array_job_id || '_' || array_task_id` for array rows *(example: 11,012 of
  11,012)*.
- `array_job_id` is NULL exactly when `array_task_id` is NULL.
- `partition` is NULL exactly when `partition_printed` contains a comma. Then
  `squeue_job_partition` has at least two rows for the job.
- `raw` checks:
  - `cpus-per-task` = `CPUsPerTask`;
  - `SCT` = `Sockets:Cores:Threads`;
  - `StateCompact` maps one-to-one onto `State`;
  - `Cluster` = `cluster`.
- `assoc_id` is found in the same bundle's `sacctmgr_assoc` *(example: 15,798 of 15,798)*.
- **Counts on the example:**
  - rows: 15,798;
  - `state`: `PENDING` 10,660, `RUNNING` 4,877, `COMPLETED` 151, `COMPLETING` 33,
    `RESV_DEL_HOLD` 31, `FAILED` 23, `CANCELLED` 15, `TIMEOUT` 5, `OUT_OF_MEMORY` 2,
    `PREEMPTED` 1;
  - `partition` NULL: 1,413;
  - `task_count` NULL: 6;
  - `time_left_s` NULL: 24;
  - `array_task_id` set: 11,012.

## 11. Checked on

Slurm 26.05.4, the squeue field list of the example *(119 fields)*. squeue has no data_parser.

## 12. TO VERIFY

- **`MinMemory`:** per node or per CPU? squeue prints one number either way. Compare it with
  the same job's `scontrol_job.memory_per_node` / `memory_per_cpu` (the job JSON keeps them
  apart) on the example.
- **`mem-per-tres` units:** check them the same way, against `scontrol_job.memory_per_tres`.
- **`MaxCPUs`/`MaxNodes` = `0`:** does `0` mean "not set"? Check against the job JSON wrappers
  `max_cpus` and `max_nodes`.
- **`TimeLimit`:** can it print a word such as `Partition_Limit` when no limit was given? None
  in the example. If seen, map it to NULL with `not set`.
- **Licenses:** confirm the `name:count` form on a cluster that uses licenses. Then decide on a
  `squeue_job_license` child table.
- **`BatchFlag` beyond `0`/`1`: seen.** The example prints 0 on 106 rows, 1 on 15,624, and 2 to
  5 on 68 rows, every one of them with `Requeue=1`. The field is a counter, not a boolean.
  Since M3a the module keeps it as `batch_flag` (`BIGINT`, as printed) and derives `is_batch`
  as `batch_flag > 0`, which is Slurm's own test. The user accepted this on 2026-11-19. TO VERIFY
  against the Slurm source that the value counts the requeues. *(raised and settled in M3a)*
- **`AllocNodes` and `AllocSID`.** The declarations read them as the submitting host and session
  id, not as a hostlist. Confirm against the Slurm source. *(raised in M3a)*
- **`mem-per-tres` units.** `tres_spec` stores the counts as `count`; the design says the values
  are MiB per TRES. Settle with `scontrol_job.memory_per_tres`. *(raised in M3a)*


**Seen on the Docker test cluster, Slurm 26.05.5, 2026-11-19** (the user approved the runs):

- **`BatchFlag` did not count a requeue.** After one `scontrol requeue` of a running batch job,
  `scontrol show job` printed `Requeue=1 Restarts=1 BatchFlag=1`, and squeue `BatchFlag` stayed
  `1`. So the example's values 2 to 5 do not come from `scontrol requeue` of a running job;
  which requeue path increases the flag is still to read in the Slurm source. The user accepted
  `batch_flag` as printed plus `is_batch` on 2026-11-19.
- **Heterogeneous jobs:** `JobArrayId` prints `49+0` and `49+1`, `JobID` prints `49` and `50`,
  `HetJobId` `49`, `HetJobOffset` `0` and `1`, `HetJobIdSet` `49-50`. A plain job prints `N/A`
  in the three `HetJob*` columns.
- **`TimeLimit` prints `UNLIMITED`** for a job with no limit of its own in a partition whose
  `MaxTime` is `UNLIMITED`; sacct prints `Partition_Limit` for the same job. No other word was
  seen.
- **A pending array prints `54_[1-3]` in `JobArrayId`,** `54` in `JobID`, `54` in `ArrayJobId`
  and `1-3` in `ArrayTaskId`.
- **`Licenses` prints `(null)`** when a job asks for none. The cluster has no licenses, so the
  `name:count` form is still unseen.

## 13. Changes

- **1.0:** first version.

## 14. Children

All four children use a shape (`shapes/`), and none departs from it. The `kind` → field map
below is the one home of those values until `sources/squeue.py` exists; the row counts are
measured in the Stage-2 consistency pass.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.squeue_job_partition` | partition list | `Partition` | none | Stage 2 |
| `core.squeue_job_node` | node list | `alloc` NodeList, `req` ReqNodes, `exc` ExcNodes, `sched` SchedNodes | none | Stage 2 |
| `core.squeue_job_tres` | TRES | `alloc` tres-alloc and `per_task` tres-per-task (`tres_list`); `per_job` tres-per-job, `per_socket` tres-per-socket, `cpus_per_tres` cpus-per-tres, `mem_per_tres` mem-per-tres (`tres_spec`) | `mem_per_tres` values are MiB (TO VERIFY, §12) | Stage 2 |
| `core.squeue_job_dependency` | dependency list | `Dependency` | none | Stage 2 |
