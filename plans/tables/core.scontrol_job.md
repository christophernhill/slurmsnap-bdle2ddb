# core.scontrol_job

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per job record that `scontrol show job` reported, in any state, with the pending tasks
of an array that have not been split off collapsed into one record. This is the controller's
own view of each job: the fields squeue does not print (the per-partition priorities, the
per-node allocation, the GRES indices, the hold flag, the state description, the submit line,
whether memory was requested per node or per CPU), with typed values. Downstream uses it to
explain what a running job holds and what a pending job asked for, and joins it to squeue,
sacct and sprio by job identity (§4).

## 2. Sources

- **Source:** `scontrol-job`, json format. The collection is `jobs`; one item per row.
- **Paths:** all 167 leaf paths of the items *(example)*. The document without its items
  (`meta`, `errors`, `warnings`, and the scalars `last_backfill` and `last_update`) goes to
  `raw.json_doc` (`raw.md`); `meta.plugin.data_parser` also goes to `meta.source_file`
  (`meta.md`). Neither is this table's concern.
- **Upstream:** `../../../scripts/snapshot-plans/C07-scontrol-show-job.md` (the command, the
  pitfalls: wrappers, placeholder times, collapsed arrays) and
  `../../../scripts/snapshot-plans/C01-scontrol-json-list.md` (why the body names its own
  data_parser and the header does not).
- **Child tables filled from the same item** (§14):
  - `core.scontrol_job_partition` (`partition`);
  - `core.scontrol_job_node` (`nodes`, `required_nodes`, `excluded_nodes`, `scheduled_nodes`,
    `failed_node`);
  - `core.scontrol_job_tres` (`tres_alloc_str`, `tres_req_str`, `tres_per_job`, `tres_per_node`,
    `tres_per_socket`, `tres_per_task`, `cpus_per_tres`, `memory_per_tres`);
  - `core.scontrol_job_dependency` (`dependency`);
  - `core.scontrol_job_priority_by_partition` (`priority_by_partition[]`);
  - `core.scontrol_job_allocation` (`job_resources.nodes.allocation[]`).

## 3. Grain and keys

- **One row per:** item of `jobs`: a plain job, a split-off array task, a heterogeneous job
  component, or one collapsed record for the pending tasks of an array that have not been
  split off *(example: 11,048 records, 264 of them collapsed)*.
- **Key within a file:** `job_id`. *(example: 11,048 distinct values in 11,048 records.)*
- **Also unique:** `job_ref` (D-020 makes it `job_id` as text for every record that is not a
  split-off task or a heterogeneous component) and `sluid`, one per job record. Both are
  expected unique and are measured in the Stage-2 consistency pass.
- **Key across the store:** (`file_id`, `job_id`).

## 4. Relationships

- **Children:** the six tables of §14, on (`file_id`, `job_id`).
- **The array join rule (D-020).** A collapsed array record has `job_ref` = `job_id` = the
  array's id, `array_task_id` NULL, and its task expression in `array_task_range` and
  `array_task_throttle`. squeue and sacct expand the same pending tasks to one row each, with
  `job_ref` `N_k`. So **to find a pending task's array record, join squeue's or sacct's
  `array_job_id` to `scontrol_job.job_id`, not `job_ref` to `job_ref`.** `job_ref` to `job_ref`
  matches only plain jobs, split-off tasks and heterogeneous components.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `squeue_job` | `cluster`, `job_id` = `squeue_job.job_id` | 1:n: one collapsed record, many pending task rows; 1:1 otherwise *(example: every one of squeue's 11,048 distinct `JobId`s is a `job_id` here; 15,798 squeue rows to 11,048 records)* |
  | `squeue_job`, `sacct_job` | `cluster`, `job_ref` | 1:1 for plain jobs, split-off tasks and heterogeneous components; never matches a collapsed record's tasks (the rule above) |
  | `sacct_job` | `cluster`, `array_job_id` = `sacct_job.array_job_id` | 1:n for the tasks of a collapsed record |
  | `sprio_priority` | `cluster`, `job_id` | 1:n, one sprio row per partition. `scontrol_job_priority_by_partition` carries the same per-partition priority from the controller; the two can be cross-checked |
  | `sacctmgr_assoc` | `cluster`, `assoc_id` | n:1 |
  | `sacctmgr_qos` | `cluster`, `qos` = `sacctmgr_qos.qos` | n:1 |
  | `scontrol_reservation` | `cluster`, `reservation` | n:1 |
  | `scontrol_node` | `cluster`, `node_name`, through `scontrol_job_allocation` or `scontrol_job_node` | n:n |
  | `scontrol_partition` | `cluster`, `partition`, through `scontrol_job_partition` | n:n |

  Join on (`file_id`) pairs of the same bundle, or on `captured_at` windows: the files of one
  bundle are captured seconds apart (AGENTS.md §3.1), and upstream runs this source on the
  squeue timer so the two can be paired (C07 §9).

## 5. Columns

**Owned by the code since milestone M3a (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/scontrol_job.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-14 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions. Where the declarations depart from the Stage-2 column table, the module's
docstrings say why.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `time_limit_unlimited` (`BOOLEAN`) | `time_limit_s` |
| `time_min_unlimited` (`BOOLEAN`) | `time_min_s` |
| `tasks_per_core_unlimited` (`BOOLEAN`) | `tasks_per_core` *(example: true in 11,004 records)* |
| `tasks_per_socket_unlimited` (`BOOLEAN`) | `tasks_per_socket` *(example: true in 10,998 records)* |
| `partition_printed` | `partition`, and `scontrol_job_partition` |
| `dependency_printed` | `is_dependency_any`, and `scontrol_job_dependency` |
| `nodes_printed`, `req_nodes_printed`, `exc_nodes_printed`, `sched_nodes_printed`, `failed_nodes_printed` | `scontrol_job_node`, by `kind` |
| `allocation_nodes_printed` | `scontrol_job_allocation` |
| `tres_req_printed`, `tres_alloc_printed`, `tres_per_job_printed`, `tres_per_node_printed`, `tres_per_socket_printed`, `tres_per_task_printed`, `cpus_per_tres_printed`, `mem_per_tres_printed` | `scontrol_job_tres`, by `kind` |
| `het_job_id_set_printed` | `het_job_id`, `het_job_offset` |

Every other wrapper column has no `_unlimited` column, because Slurm has no unlimited value
for it; an `infinite: true` there follows README §7 (an `unparsed_value` issue, §8), and a
paired column is then added as a minor change.

## 7. Raw-only fields

| Path | Reason | Evidence *(example)* |
|---|---|---|
| `cluster` | provenance: repeats the file's `# cluster:` | a name in every one of 11,048 records; equality is an invariant (§10) |
| `step_id.job_id` | duplicate of `job_id` | a set wrapper in every record; equality is an invariant |
| `step_id.step_het_component` | not meaningful: a job record is not a step | unset in every record |
| `step_id.step_id` | not meaningful: a job record is not a step | one token class in every record; its constant value is TO VERIFY (§12) |
| `job_resources` | the `null` object: not a value. The `job_resources.*` columns are then NULL, `not applicable`, and `scontrol_job_allocation` has no rows | `null` in 5,953 records, an object in 5,095 |
| `job_resources.nodes.allocation[].sockets` | the per-socket, per-core detail of an allocation: a list of objects per node, too fine for `core` until a downstream need appears (`../implementation-plan.md` §7.9). `raw.json_item` keeps it | up to 8 sockets per node, 12,689 in all |
| `job_resources.nodes.allocation[].sockets[].index` | as above | 12,689 values |
| `job_resources.nodes.allocation[].sockets[].cores` | as above | up to 96 cores per socket |
| `job_resources.nodes.allocation[].sockets[].cores[].index` | as above | 427,400 values |
| `job_resources.nodes.allocation[].sockets[].cores[].status` | as above; `UNALLOCATED`, `ALLOCATED`, `IN_USE` | 427,400 lists, at most 2 items |

All 167 inventory paths are accounted for: 157 map to the columns above or to the children of
§14 (the two list paths `priority_by_partition[]` and `job_resources.nodes.allocation[]` among
them, as the lists their child tables explode), and these 10 are raw-only.

## 8. Issues

| Code | When |
|---|---|
| `data_parser_unknown` | the document's `meta.plugin.data_parser` is not in `tested_data_parsers` (§11). The newest mapping is used |
| `json_errors` | the document's `errors` or `warnings` is not empty (raised by the JSON body reader) |
| `empty_collection` | `jobs` is empty. Severity warning: an idle cluster holds no jobs |
| `unmapped_field` | an item has a path that neither §5, §14 nor §7 names (a newer data_parser). It stays in `raw.json_item` |
| `missing_field` | a path named in §5 or §14 is missing from an item; its column is NULL, `not in this file`. Not raised for the `optional` allocation-summary columns when `job_resources` is `null` (§5, §7) |
| `unparsed_value` | a value doesn't match its parser: a wrapper whose `number` isn't an integer, an unknown `job_state` base word, a TRES string or hostlist that doesn't parse, an `infinite: true` on a wrapper without an `_unlimited` column (README §7). The column is NULL; `raw.json_item` keeps the item |
| `unknown_tres_type` | a TRES type in one of the eight TRES strings that the unit rule doesn't cover (`shapes/tres_table.md`) |
| `duplicate_mismatch` | `step_id.job_id` ≠ `job_id` in an item |
| `provenance_mismatch` | the item's `cluster` ≠ the file's cluster |
| `key_conflict` | `job_id` repeats within one file; the later item goes to `raw` only |

## 9. Example

Two synthetic items:
- a running plain job, with its allocation on one node;
- a collapsed pending array record in two partitions, with a throttle, a dependency on the
  first job, a per-partition priority for each partition, and the two placeholder times of a
  pending job that has no estimate.

Wrappers are written out in full. Paths the example is not about are left out of the items.

```json
{
  "input": {
    "source": "scontrol-job",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"job_id": 1001, "name": "sim", "user_name": "alice", "user_id": 1001,
       "group_name": "staff", "group_id": 100, "account": "acct_a", "qos": "normal",
       "association_id": 11, "cluster": "demo", "partition": "cpu",
       "array_job_id": {"set": true, "infinite": false, "number": 0},
       "array_task_id": {"set": false, "infinite": false, "number": 0},
       "array_task_string": "",
       "array_max_tasks": {"set": true, "infinite": false, "number": 0},
       "het_job_id": {"set": true, "infinite": false, "number": 0},
       "het_job_offset": {"set": true, "infinite": false, "number": 0},
       "job_state": ["RUNNING"], "state_reason": "None", "state_description": "",
       "hold": false, "nodes": "n001", "batch_host": "n001", "dependency": "",
       "submit_time": {"set": true, "infinite": false, "number": 1799990000},
       "start_time": {"set": true, "infinite": false, "number": 1800000060},
       "end_time": {"set": true, "infinite": false, "number": 1800003660},
       "time_limit": {"set": true, "infinite": false, "number": 60},
       "cpus": {"set": true, "infinite": false, "number": 2},
       "node_count": {"set": true, "infinite": false, "number": 1},
       "tasks": {"set": true, "infinite": false, "number": 1},
       "tasks_per_core": {"set": true, "infinite": true, "number": 0},
       "memory_per_node": {"set": true, "infinite": false, "number": 4096},
       "memory_per_cpu": {"set": false, "infinite": false, "number": 0},
       "thread_spec": 32766,
       "tres_req_str": "cpu=2,mem=4G,node=1,billing=2",
       "tres_alloc_str": "cpu=2,mem=4G,node=1,billing=2",
       "exit_code": {"status": ["SUCCESS"],
                     "return_code": {"set": true, "infinite": false, "number": 0},
                     "signal": {"id": {"set": false, "infinite": false, "number": 0},
                                "name": ""}},
       "priority": {"set": true, "infinite": false, "number": 12345},
       "priority_by_partition": [],
       "flags": ["JOB_WAS_RUNNING"], "profile": ["NOT_SET"], "mail_type": [],
       "job_resources": {
         "select_type": ["CR_CORE_MEMORY"], "cpus": 2,
         "threads_per_core": {"set": false, "infinite": false, "number": 0},
         "nodes": {"count": 1, "select_type": ["ONE_ROW"], "list": "n001", "whole": false,
                   "allocation": [
                     {"index": 0, "name": "n001",
                      "cpus": {"count": 2, "used": 2},
                      "memory": {"allocated": 4096, "used": 0},
                      "sockets": [{"index": 0, "cores": [
                        {"index": 0, "status": ["ALLOCATED"]},
                        {"index": 1, "status": ["ALLOCATED"]}]}]}]}}},
      {"job_id": 1002, "name": "sweep", "user_name": "bob", "user_id": 1002,
       "group_name": "staff", "group_id": 100, "account": "acct_b", "qos": "normal",
       "association_id": 12, "cluster": "demo", "partition": "cpu,gpu",
       "array_job_id": {"set": true, "infinite": false, "number": 1002},
       "array_task_id": {"set": false, "infinite": false, "number": 0},
       "array_task_string": "4-11%2",
       "array_max_tasks": {"set": true, "infinite": false, "number": 2},
       "het_job_id": {"set": true, "infinite": false, "number": 0},
       "het_job_offset": {"set": true, "infinite": false, "number": 0},
       "job_state": ["PENDING"], "state_reason": "Dependency", "state_description": "",
       "hold": false, "nodes": "", "batch_host": "",
       "dependency": "afterok:1001(unfulfilled)",
       "submit_time": {"set": true, "infinite": false, "number": 1799990000},
       "start_time": {"set": true, "infinite": false, "number": 1831526000},
       "end_time": {"set": true, "infinite": false, "number": 6100000000},
       "time_limit": {"set": true, "infinite": false, "number": 2880},
       "cpus": {"set": true, "infinite": false, "number": 1},
       "node_count": {"set": true, "infinite": false, "number": 1},
       "tasks": {"set": false, "infinite": false, "number": 0},
       "tasks_per_core": {"set": true, "infinite": true, "number": 0},
       "memory_per_node": {"set": false, "infinite": false, "number": 0},
       "memory_per_cpu": {"set": true, "infinite": false, "number": 500},
       "thread_spec": 32766,
       "tres_req_str": "cpu=1,mem=500M,node=1,billing=1", "tres_alloc_str": "",
       "tres_per_job": "gres/gpu:1",
       "priority": {"set": true, "infinite": false, "number": 9000},
       "priority_by_partition": [{"partition": "cpu", "priority": 9000},
                                 {"partition": "gpu", "priority": 8500}],
       "flags": ["DEPENDENT"], "profile": ["NOT_SET"], "mail_type": ["END", "FAIL"],
       "job_resources": null}
    ]
  },
  "expect": {
    "core.scontrol_job": [
      {"item_no": 1, "cluster": "demo", "job_ref": "1001", "job_id": 1001,
       "array_job_id": null, "array_task_id": null, "array_task_range": null,
       "array_task_throttle": null, "het_job_id": null, "user_name": "alice",
       "partition": "cpu", "partition_printed": "cpu", "nodes_printed": "n001",
       "state": "RUNNING", "state_flags": [], "reason": null, "state_description": null,
       "is_held": false, "submit_at": "2027-01-15T05:13:20Z",
       "start_at": "2027-01-15T08:01:00Z", "end_at": "2027-01-15T09:01:00Z",
       "time_limit_s": 3600, "time_limit_unlimited": false, "cpu_count": 2, "task_count": 1,
       "tasks_per_core": null, "tasks_per_core_unlimited": true,
       "memory_per_node_bytes": 4294967296, "memory_per_cpu_bytes": null,
       "thread_spec": null, "exit_code_status": ["SUCCESS"], "exit_code": 0,
       "exit_signal": null, "priority": 12345, "profile": [], "mail_type": [],
       "dependency_printed": null,
       "allocation_select_type": ["CR_CORE_MEMORY"], "allocation_cpu_count": 2,
       "allocation_node_count": 1, "allocation_nodes_printed": "n001",
       "is_allocation_whole_node": false, "allocation_threads_per_core": null},
      {"item_no": 2, "job_ref": "1002", "job_id": 1002, "array_job_id": 1002,
       "array_task_id": null, "array_task_range": "4-11", "array_task_throttle": 2,
       "array_max_tasks": 2, "user_name": "bob", "partition": null,
       "partition_printed": "cpu,gpu", "nodes_printed": null, "state": "PENDING",
       "reason": "Dependency", "start_at": null, "end_at": null, "time_limit_s": 172800,
       "task_count": null, "memory_per_node_bytes": null, "memory_per_cpu_bytes": 524288000,
       "dependency_printed": "afterok:1001(unfulfilled)", "is_dependency_any": false,
       "mail_type": ["END", "FAIL"], "allocation_cpu_count": null,
       "allocation_nodes_printed": null}
    ],
    "core.scontrol_job_partition": [
      {"job_id": 1001, "ord": 0, "partition": "cpu"},
      {"job_id": 1002, "ord": 0, "partition": "cpu"},
      {"job_id": 1002, "ord": 1, "partition": "gpu"}
    ],
    "core.scontrol_job_node": [
      {"job_id": 1001, "kind": "alloc", "ord": 0, "node_name": "n001"}
    ],
    "core.scontrol_job_tres": [
      {"job_id": 1001, "kind": "alloc", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 4294967296, "unit": "bytes", "printed": "mem=4G"},
      {"job_id": 1002, "kind": "per_job", "ord": 0, "tres_type": "gres", "tres_name": "gpu", "value": 1, "unit": "count", "printed": "gres/gpu:1"}
    ],
    "core.scontrol_job_dependency": [
      {"job_id": 1002, "ord": 0, "dep_type": "afterok", "target_job_ref": "1001", "target_job_id": 1001, "dep_state": "unfulfilled"}
    ],
    "core.scontrol_job_priority_by_partition": [
      {"job_id": 1002, "partition": "cpu", "ord": 0, "priority": 9000},
      {"job_id": 1002, "partition": "gpu", "ord": 1, "priority": 8500}
    ],
    "core.scontrol_job_allocation": [
      {"job_id": 1001, "node_name": "n001", "ord": 0, "cpu_count": 2}
    ]
  }
}
```

The other `alloc` and `req` TRES rows are left out to keep the block short, and §14.2 shows the
allocation row in full. The runnable cases, with every row, are in
`tests/reference_data/scontrol-job/` (D-018); this block is for the reader.

## 10. Invariants

- `job_id` is unique per file; so are `job_ref` and `sluid`.
- `job_ref` = `job_id` as text when `array_task_id` and `het_job_id` are NULL (D-020). That
  includes every collapsed record.
- `job_ref` = `array_job_id || '_' || array_task_id` when `array_task_id` is set.
- `array_task_range` is set exactly when the record is collapsed, and then `array_task_id` is
  NULL and `array_job_id` = `job_id` *(example: 264 records)*.
- `array_task_throttle` = `array_max_tasks` where `array_task_throttle` is set.
- `partition` is NULL exactly when `partition_printed` contains a comma; then
  `scontrol_job_partition` has at least two rows for the job *(example: 987 records)*.
- Exactly one of `memory_per_node_bytes` and `memory_per_cpu_bytes` is set *(example: 9,289 and
  1,759 records; the two sets are complementary)*.
- `state_flags` is `[]` or holds flag words only; `state` is never a flag word.
- `allocation_*` columns are NULL exactly when `job_resources` is `null`, and then
  `scontrol_job_allocation` has no rows for the job *(example: 5,953 records)*.
- `allocation_node_count` = the number of `scontrol_job_allocation` rows for the job
  *(example: 5,187 rows over 5,095 records)*.
- `allocation_cpu_count` = `cpu_count` where both are set, and = the sum of the child's
  `cpu_count` over the job's nodes.
- `raw` checks: the item's `cluster` = `cluster`; `step_id.job_id` = `job_id`.
- **Cross-source, on the same bundle** *(example)*:
  - every distinct `squeue_job.job_id` is a `job_id` here: 11,048 of 11,048;
  - `time_limit_s` = `squeue_job.time_limit_s` for the plain jobs in both: 4,786;
  - `memory_per_node_bytes` = `squeue_job.min_memory_bytes` for the plain jobs in both that
    requested memory per node: 4,188;
  - `task_count` is NULL in 6 records, the rows where squeue prints the `NumTasks` placeholder;
  - `scontrol_job_priority_by_partition.priority` = `sprio_priority`'s priority for the same
    (`job_id`, `partition`), measured in the Stage-2 consistency pass.
- **Counts on the example:**
  - records: 11,048;
  - collapsed records (`array_task_range` set): 264; `array_task_id` set: 5,998;
  - `state`: `PENDING` 5,941, `RUNNING` 4,877, `COMPLETED` 156, `FAILED` 25, `TIMEOUT` 24,
    `CANCELLED` 22, `OUT_OF_MEMORY` 2, `PREEMPTED` 1; `state_flags` non-empty: 34
    (`COMPLETING` 32, `RESV_DEL_HOLD` 2);
  - `reason` NULL: 6,357;
  - `partition` NULL: 987;
  - records with `job_resources`: 5,095; `scontrol_job_allocation` rows: 5,187;
  - records with a non-empty `priority_by_partition`: 1,644, at most 7 entries;
    `scontrol_job_priority_by_partition` rows: 4,049;
  - `tasks_per_core_unlimited`: 11,004; `tasks_per_socket_unlimited`: 10,998;
  - `thread_spec` NULL (placeholder): 11,048.

## 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*. The source module declares
`tested_data_parsers = ("data_parser/v0.0.45",)`; any other version is read with this mapping
and records `data_parser_unknown` (§8).

## 12. TO VERIFY

- **`thread_spec` and `core_spec` placeholders.** `32766` on every record is believed to be
  NO_VAL16 with the thread flag bit cleared (`../implementation-plan.md` §15). Settle it from
  the Slurm source: `slurm.h` (`NO_VAL16`, `CORE_SPEC_THREAD`) and the data_parser's job
  parser for `core_spec`/`thread_spec`. Then confirm which placeholder, if any, `core_spec`
  carries, and name it in `sentinels.py`.
- **Memory units.** `memory_per_node` as MiB is settled by the evidence (4,188 plain jobs equal
  squeue's `MinMemory`). Settle the rest the same way, on the example bundle:
  `memory_per_cpu` against squeue `MinMemory` on the 1,759 records that set it;
  `minimum_tmp_disk_per_node` against squeue `MinTmpDisk`; `memory_per_tres` against squeue
  `mem-per-tres`; and the allocation's `memory.allocated` summed over a job's nodes against
  the `mem` item of `tres_alloc_str`.
- **The placeholder times.** C07 §6 says a pending job with no estimate carries `start_time` =
  `submit_time` + 365 days and `end_time` in the year 2163. Measure `start_time − submit_time`
  over the pending records whose `start_time` is in range on the example: a spike at exactly
  365 days confirms the `derive` rule for `start_at`. For `end_at`, check `NO_ESTIMATE_AFTER`
  (`../implementation-plan.md` §5.1) against the distribution of out-of-range `end_time`
  values: every placeholder after it, no running job's `end_time` near it.
- **Heterogeneous jobs.** None in the example. On a cluster that runs them, confirm that
  `het_job_id` is `0` when the job is not heterogeneous, that `job_id` is the component's own
  id, and that `het_job_id` + `+` + `het_job_offset` is the `N+M` squeue prints
  (`../implementation-plan.md` §15).
- **`array_job_id` for a plain job:** `0` or the job's own id? Check the raw items of the 4,786
  plain jobs. The column is NULL either way; the answer decides whether the `derive` can be a
  plain zero rule.
- **`array_max_tasks` `0`:** confirm it means "no throttle", and that it equals the `%N` of
  `array_task_string` on the 264 collapsed records.
- **`max_cpus` and `max_nodes` `0`:** as in `core.squeue_job.md` §12; settle both tables at
  once.
- **`state_description` against squeue.** Compare it with `squeue_job.reason_printed` and
  `reason_detail` for the same jobs. If it always equals `reason_detail`, it should carry that
  shared name instead: a rename is a major change (AGENTS.md §3.2), so settle it before 1.0.
- **`gres_detail` alignment.** Confirm that item *i* describes the *i*-th node of the
  allocation. If so, a later minor change can put it on `scontrol_job_allocation`.
- **Seconds fields.** Confirm `delay_boot` and `maximum_switch_wait_time` are seconds by
  comparing with squeue's `DelayBoot` and `Wait4Switch` durations on the same jobs.
- **`cpu_frequency_*`, `memory_update_delay`, `memory_update_margin`:** meaning and unit, from
  the data_parser's openapi description for v0.0.45. All are unset or constant in the example.
- **`step_id.step_id`:** record its constant value, so that a change in a later release shows
  up.
- **The per-core detail** (`job_resources.nodes.allocation[].sockets[]…`). It stays raw-only
  until a downstream tool asks for core-level allocation; then a `scontrol_job_allocation_core`
  child is a minor change.
- **The start-time placeholder is matched exactly.** The module treats `start_time` as "no
  estimate" when it equals `submit_time` + `NO_ESTIMATE_START_OFFSET` (365 days, upstream C07
  §6). If Slurm's offset drifts by a second, the derive misses it and a far-future start is
  stored as a real time. Measure `start_time − submit_time` on the example's 4,698 out-of-range
  records. *(raised in M3a)*
- **`core_spec` placeholder.** The module uses `NO_VAL`; settle it from the Slurm source together
  with `thread_spec`. *(raised in M3a)*


**Seen on the Docker test cluster, Slurm 26.05.5, data_parser v0.0.45, 2026-11-19** (the user
approved the runs):

- **`array_job_id` is `0` on a plain job**, as `{"set": true, "infinite": false, "number": 0}`,
  with `array_task_id` `set: false`. So the derive rule can be a plain zero test.
- **Heterogeneous jobs:** component `50` has `het_job_id` 49, `het_job_offset` 1 and
  `het_job_id_set` `49-50`; component `49` has offset 0. A plain job has `het_job_id` `0` with
  `set: true`, `het_job_offset` `0`, and `het_job_id_set` `""`.
- **`batch_flag` is a JSON boolean** (`true`), not the counter squeue prints; `restart_cnt`
  holds the requeue count (`1` after one requeue).
- **`time_limit` of a job with no limit of its own** is `{"set": false, "infinite": true,
  "number": 0}`: both `set: false` and `infinite: true` at once. The wrapper rule reads
  `set: false` first and gives NULL; whether `time_limit_unlimited` should be true in this case
  is a question for the catalog.
- **`thread_spec` is `32766` and `core_spec` is `0`** on a plain job, which supports the
  `NO_VAL16` reading of `thread_spec` and says that `0` is the "no core spec" value.

## 13. Changes

- **1.0:** first version.

## 14. Children

Four children use a shape (`shapes/`); two have columns of their own and are specified below.
The `kind` → path map in the table is the one home of those values until `sources/scontrol_job.py`
exists (README §9, D-023); the row counts are measured in the Stage-2 consistency pass unless
the evidence already gives them.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.scontrol_job_partition` | partition list | `partition` | none | Stage 2 (at least 11,048 + 987) |
| `core.scontrol_job_node` | node list | `alloc` nodes, `req` required_nodes, `exc` excluded_nodes, `sched` scheduled_nodes, `failed` failed_node (`hostlist`) | none *(example: `failed_node` is empty in every record, so the `failed` kind has no rows)* | Stage 2 |
| `core.scontrol_job_tres` | TRES | `alloc` tres_alloc_str, `req` tres_req_str and `per_task` tres_per_task (`tres_list`); `per_job` tres_per_job, `per_node` tres_per_node, `per_socket` tres_per_socket, `cpus_per_tres` cpus_per_tres, `mem_per_tres` memory_per_tres (`tres_spec`) | `mem_per_tres` values are MiB (TO VERIFY, §12) | Stage 2 |
| `core.scontrol_job_dependency` | dependency list | `dependency` | none | Stage 2 (1,085 records have items) |

### 14.1 core.scontrol_job_priority_by_partition

#### 1. Purpose

One row per partition a pending job could run in, with the priority the controller computed
for it. squeue prints one priority per job; a job that lists several partitions has one per
partition here, which is what the scheduler compares. Downstream uses it to explain why a
multi-partition job is or isn't next in each of its partitions, and to cross-check sprio.

#### 2. Sources

- **Source:** `scontrol-job`, json format; the list `priority_by_partition[]` of each item.
- **Paths:** `priority_by_partition[]` (the list), `priority_by_partition[].partition`,
  `priority_by_partition[].priority`.
- **Upstream:** C07 §5 and §8, which name this list as the first reason to read this source.

#### 3. Grain and keys

- **One row per:** item of a job's `priority_by_partition`. An empty list gives no rows: the
  controller has computed no per-partition priority for the job *(example: 9,404 records)*.
- **Key within a file:** (`job_id`, `partition`). Also unique: (`job_id`, `ord`). *(example:
  4,049 rows from 1,644 records, at most 7 per job; uniqueness measured in the Stage-2
  consistency pass.)*
- **Key across the store:** (`file_id`, `job_id`, `partition`).

#### 4. Relationships

- **Parent:** `core.scontrol_job`, on (`file_id`, `job_id`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `scontrol_job` | `file_id`, `job_id` | n:1 |
  | `scontrol_job_partition` | `file_id`, `job_id`, `partition` | 1:1 where the controller has evaluated that partition |
  | `sprio_priority` | `cluster`, `job_id`, `partition` | 1:1 for eligible pending jobs: the same priority from two commands |
  | `scontrol_partition` | `cluster`, `partition` | n:1 |

#### 5. Columns

| Column | Type | Null? | Source field | Parser | Unit | NULL means | Notes |
|---|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | — | |
| `captured_at` | `TIMESTAMP` | no | provenance | — | UTC | — | |
| `cluster` | `VARCHAR` | yes | provenance | — | — | not set | |
| `item_no` | `BIGINT` | no | position | — | — | — | the parent job's 1-based position in `jobs` |
| `job_id` | `BIGINT` | no | `job_id` (of the parent item) | `json_value()` | — | — | parent key |
| `partition` | `VARCHAR` | no | `priority_by_partition[].partition` | `text(NAME)` | — | — | key |
| `ord` | `BIGINT` | no | position | — | — | — | 0-based position in the list |
| `priority` | `BIGINT` | no | `priority_by_partition[].priority` | `json_value()` | — | — | the integer priority in that partition; unwrapped in v0.0.45 |

#### 6. Paired columns

None.

#### 7. Raw-only fields

None. The three paths of §2 are all mapped.

#### 8. Issues

| Code | When |
|---|---|
| `missing_field` | an item of the list lacks `partition` or `priority` |
| `unparsed_value` | `priority` isn't an integer, or `partition` is empty. The item is skipped |
| `key_conflict` | (`job_id`, `partition`) repeats within one job's list |

#### 9. Example

The parent's example (§9) shows the two rows of job 1002. One case for the reader; the
runnable cases are in `tests/reference_data/scontrol-job/` (D-018).

```json
{
  "input": {
    "source": "scontrol-job",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"job_id": 1003, "partition": "cpu,gpu",
       "priority_by_partition": [{"partition": "cpu", "priority": 7000},
                                 {"partition": "gpu", "priority": 6500}]},
      {"job_id": 1004, "partition": "cpu", "priority_by_partition": []}
    ]
  },
  "expect": {
    "core.scontrol_job_priority_by_partition": [
      {"item_no": 1, "job_id": 1003, "partition": "cpu", "ord": 0, "priority": 7000},
      {"item_no": 1, "job_id": 1003, "partition": "gpu", "ord": 1, "priority": 6500}
    ]
  }
}
```

#### 10. Invariants

- (`job_id`, `partition`) is unique per file, and so is (`job_id`, `ord`).
- Every `job_id` exists in the same file's `core.scontrol_job`.
- Every `partition` of a job is in that job's `scontrol_job_partition` rows (TO VERIFY on the
  example, item 12).
- `priority` ≥ 0.
- **Counts on the example:** 4,049 rows; 1,644 jobs; at most 7 rows per job.

#### 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*.

#### 12. TO VERIFY

- **Partition membership.** Is every `partition` here also in the job's `partition` list?
  Expected yes; measure it on the example.
- **Which partition's priority does the parent's `priority` hold** when the list has several?
  Compare the parent's `priority` with these rows on the 1,644 records; record the answer in
  the parent's `priority` notes.
- **Agreement with sprio.** Compare `priority` with `sprio_priority`'s value for the same
  (`job_id`, `partition`) in the same bundle; the two files are captured seconds apart, so a
  small fraction may differ by an age increment.

#### 13. Changes

- **1.0:** first version.

### 14.2 core.scontrol_job_allocation

#### 1. Purpose

One row per node a running job holds, with the CPUs and memory allocated and used on that
node. This is the per-node detail squeue cannot print, and the thing to read for "what does
this job hold on this node" and, summed, "why does that node show as busy". The per-socket and
per-core detail below it stays in `raw.json_item` (parent §7).

#### 2. Sources

- **Source:** `scontrol-job`, json format; the list `job_resources.nodes.allocation[]` of each
  item that has a `job_resources` object.
- **Paths:** `job_resources.nodes.allocation[]` (the list) and its item paths `[].index`,
  `[].name`, `[].cpus.count`, `[].cpus.used`, `[].memory.allocated`, `[].memory.used`. The
  `[].sockets` subtree is raw-only (parent §7).
- **Upstream:** C07 §3, §5 and §8: `job_resources` is the second reason to read this source,
  and `-d` is left out because it changes neither the key set nor this list.

#### 3. Grain and keys

- **One row per:** item of a job's `job_resources.nodes.allocation`: one allocated node. A job
  without `job_resources` (pending, or finished and released) has no rows *(example: 5,953
  records)*.
- **Key within a file:** (`job_id`, `node_name`). Also unique: (`job_id`, `node_index`) and
  (`job_id`, `ord`). *(example: 5,187 rows from 5,095 records, at most 16 per job; uniqueness
  measured in the Stage-2 consistency pass.)*
- **Key across the store:** (`file_id`, `job_id`, `node_name`).

#### 4. Relationships

- **Parent:** `core.scontrol_job`, on (`file_id`, `job_id`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `scontrol_job` | `file_id`, `job_id` | n:1 |
  | `scontrol_node` | `cluster`, `node_name` | n:1; summing `cpu_count` and `memory_allocated_bytes` per node over the running jobs of one bundle approximates the node's `AllocTRES` |
  | `scontrol_job_node` | `file_id`, `job_id`, `node_name` where `kind = 'alloc'` | 1:1 where the job's `nodes` is set |
  | `squeue_job_node`, `sacct_job_node` | `cluster`, `job_ref`, `node_name` | 1:1 |

#### 5. Columns

| Column | Type | Null? | Source field | Parser | Unit | NULL means | Notes |
|---|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | — | |
| `captured_at` | `TIMESTAMP` | no | provenance | — | UTC | — | |
| `cluster` | `VARCHAR` | yes | provenance | — | — | not set | |
| `item_no` | `BIGINT` | no | position | — | — | — | the parent job's 1-based position in `jobs` |
| `job_id` | `BIGINT` | no | `job_id` (of the parent item) | `json_value()` | — | — | parent key |
| `node_name` | `VARCHAR` | no | `job_resources.nodes.allocation[].name` | `text(NAME)` | — | — | key |
| `ord` | `BIGINT` | no | position | — | — | — | 0-based position in the list |
| `node_index` | `BIGINT` | no | `job_resources.nodes.allocation[].index` | `json_value()` | — | — | Slurm's index for the node; whether it counts within the job's allocation or within the cluster's node table is TO VERIFY (item 12) |
| `cpu_count` | `BIGINT` | no | `job_resources.nodes.allocation[].cpus.count` | `json_value()` | count | — | CPUs allocated on the node |
| `cpu_used_count` | `BIGINT` | no | `job_resources.nodes.allocation[].cpus.used` | `json_value()` | count | — | CPUs in use by the job's steps on the node |
| `memory_allocated_bytes` | `BIGINT` | no | `job_resources.nodes.allocation[].memory.allocated` | `size_bytes(SIZE, bare=MiB)` | bytes | — | the JSON is MiB (TO VERIFY, item 12) |
| `memory_used_bytes` | `BIGINT` | no | `job_resources.nodes.allocation[].memory.used` | `size_bytes(SIZE, bare=MiB)` | bytes | — | as `memory_allocated_bytes` |

#### 6. Paired columns

None of its own. The parent's `allocation_nodes_printed` is the hostlist these rows expand.

#### 7. Raw-only fields

None of its own. The five `[].sockets…` paths under this list are listed in the parent's §7.

#### 8. Issues

| Code | When |
|---|---|
| `missing_field` | an item of the list lacks one of the six mapped paths |
| `unparsed_value` | a count isn't an integer, or `name` is empty. The item is skipped |
| `key_conflict` | (`job_id`, `node_name`) repeats within one job's list |

#### 9. Example

Job 1001 of the parent's example (§9), with its one allocated node. One case for the reader;
the runnable cases are in `tests/reference_data/scontrol-job/` (D-018).

```json
{
  "input": {
    "source": "scontrol-job",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"job_id": 1001, "nodes": "n001",
       "job_resources": {
         "select_type": ["CR_CORE_MEMORY"], "cpus": 2,
         "threads_per_core": {"set": false, "infinite": false, "number": 0},
         "nodes": {"count": 1, "select_type": ["ONE_ROW"], "list": "n001", "whole": false,
                   "allocation": [
                     {"index": 0, "name": "n001",
                      "cpus": {"count": 2, "used": 2},
                      "memory": {"allocated": 4096, "used": 0},
                      "sockets": [{"index": 0, "cores": [
                        {"index": 0, "status": ["ALLOCATED"]},
                        {"index": 1, "status": ["ALLOCATED"]}]}]}]}}}
    ]
  },
  "expect": {
    "core.scontrol_job_allocation": [
      {"item_no": 1, "job_id": 1001, "node_name": "n001", "ord": 0, "node_index": 0,
       "cpu_count": 2, "cpu_used_count": 2, "memory_allocated_bytes": 4294967296,
       "memory_used_bytes": 0}
    ]
  }
}
```

#### 10. Invariants

- (`job_id`, `node_name`) is unique per file; so are (`job_id`, `node_index`) and
  (`job_id`, `ord`).
- Every `job_id` exists in the same file's `core.scontrol_job`, with `allocation_node_count`
  equal to the number of rows here.
- The `node_name`s of a job re-compress to a hostlist that expands to the same names as the
  parent's `allocation_nodes_printed` (the `hostlist()` property test).
- `cpu_used_count` ≤ `cpu_count`; `memory_used_bytes` ≤ `memory_allocated_bytes`.
- The sum of `cpu_count` over a job's rows = the parent's `allocation_cpu_count`.
- **Counts on the example:** 5,187 rows; 5,095 jobs; at most 16 rows per job.

#### 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*.

#### 12. TO VERIFY

- **Memory unit.** Sum `memory.allocated` over a job's rows and compare with the `mem` item of
  the parent's `tres_alloc_str`, on the example: equality in MiB settles it.
- **`node_index`.** Within the job's allocation (0, 1, 2, …) or the cluster's node table?
  Check the distribution on the example: values above the job's node count mean the latter.
- **`cpus.used` and `memory.used`.** Confirm they count the job's running steps, and whether
  they are always `0` on a cluster without step accounting *(example: to be measured)*.

#### 13. Changes

- **1.0:** first version.
